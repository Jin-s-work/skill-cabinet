"""Offline project input adapter. Recorded scoring remains the single authority."""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
import sys
import uuid
from pathlib import Path
from .catalog import read_catalog, InputError
from . import recorded

COLUMNS = ['case_id','allowed','forbidden','none_reason','before','after']
VERSION_COLUMNS = COLUMNS + ['request_version']

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def atomic(path, value, mode=None):
    """Publish complete bytes with an exclusive hard link; never replace a winner."""
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:
            f.write(value); f.flush(); os.fsync(f.fileno())
        if mode is not None: os.chmod(tmp,mode)
        os.link(tmp,path)
    finally: os.unlink(tmp)
def dump(path,value): atomic(path,json.dumps(value,ensure_ascii=False,indent=2)+'\n')
def change_dir(root,name):
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}',name): raise InputError('change · 안전한 ID 필요')
    if (root/'changes').is_symlink(): raise InputError('changes · 링크 거부')
    p=root/'changes'/name
    if p.is_symlink(): raise InputError('change · 링크 거부')
    return p
def context(root):
    if Path(root).is_symlink(): raise InputError('project · 링크 거부')
    root=Path(root).resolve(); cfg=recorded.load(recorded.read(root/'project.json'),'project.json')
    catalog=cfg['catalog']
    if digest(catalog)!=cfg['catalog_fingerprint']: raise InputError('project.json.catalog · 지문 불일치')
    return root,cfg,catalog

def case_rows(path, choices):
    """Yield validated project labels. Selection validation belongs to comparison."""
    reader = csv.DictReader(io.StringIO(recorded.read(path)), strict=True)
    if reader.fieldnames not in (COLUMNS, VERSION_COLUMNS):
        raise InputError(f'{path.name}:1 · 고정 열 이름 확인')
    seen = set()
    for row in reader:
        loc = f'{path.name}:{reader.line_num}'
        if set(row) != set(reader.fieldnames) or any(value is None for value in row.values()):
            raise InputError(loc + ' · 열 개수 확인')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}', row['case_id']):
            raise InputError(loc + '.case_id · 안전한 ID 필요')
        version = row.get('request_version', '')
        if version and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,31}', version):
            raise InputError(loc + '.request_version · 1~32자의 공개 버전 ID 또는 빈칸 필요')
        if row['case_id'] in seen:
            raise InputError(loc + '.case_id · 중복 ID')
        label = dict(case_id=row['case_id'], allowed=row['allowed'].split('|'),
                     forbidden=row['forbidden'].split('|') if row['forbidden'] else [],
                     none_reason=row['none_reason'] or None)
        try:
            key, case = recorded.parse_label(label, choices)
        except InputError:
            raise InputError(loc + '.allowed/forbidden/none_reason · 카탈로그 라벨 확인') from None
        seen.add(key)
        yield loc, row, case
    if not seen:
        raise InputError(f'{path.name}:2 · 사례를 입력하세요')

def inputs(directory,catalog):
    for p in (directory, directory/'cases.csv',directory/'before-meta.json',directory/'after-meta.json',directory/'card.json'):
        if p.is_symlink(): raise InputError('project input · 링크 거부')
    cases={}; rows=[]; choices=set(catalog)|{'NONE'}
    for loc, r, case in case_rows(directory/'cases.csv', choices):
        for side in ('before','after'):
            if r[side] not in choices: raise InputError(loc+'.'+side+' · 미작성 또는 미등록 선택; NONE은 명시')
        cases[r['case_id']]=case; rows.append(r)
    runs=[]; metas=[]
    for side in ('before','after'):
        path=directory/(side+'-meta.json'); meta=recorded.load(recorded.read(path),side+'-meta.json')
        recorded.fields(meta,('schema_version','config','state'),side+'-meta.json')
        if meta['state']!='complete': raise InputError(side+'-meta.json.state · 완주 1회만 허용; JSON compare 사용')
        # Reuse the public recorded schema validator without inventing metadata.
        data=dict(meta,rows=[dict(case_id=r['case_id'],round_number=1,status='ok',selection=r[side]) for r in rows])
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'run.json'; p.write_text(json.dumps(data))
            try: run=recorded.run(p,choices)
            except InputError: raise InputError(side+'-meta.json.config · model/version/settings/schema_version 확인') from None
        metas.append(meta); runs.append(run)
    if not recorded.config_equal(runs[0].config,runs[1].config): raise InputError('before/after-meta.json.config · 모델·버전·설정 불일치')
    pairs=recorded.compare(cases,(1,),*runs,choices)
    return pairs,dict(rows=rows,metadata=metas)

def cli(argv):
    p=argparse.ArgumentParser(prog='whet-skills project'); sub=p.add_subparsers(dest='action',required=True)
    for action in ('init','compare'):
        s=sub.add_parser(action); s.add_argument('--dir',type=Path,required=True)
        if action == 'init':
            s.add_argument('--skills', type=Path, required=True)
            s.add_argument('--request-versions', action='store_true', help='선택적 request_version 열을 포함한 CSV 생성')
        else:
            s.add_argument('--change', required=True)
            s.add_argument('--requests-stdin', action='store_true', help='표준입력 JSONL의 요청을 메모리에서 지문화')
    s=sub.add_parser('next');s.add_argument('--dir',type=Path,required=True);s.add_argument('--from',dest='previous',required=True);s.add_argument('--change',required=True);s.add_argument('--skills',type=Path)
    s.add_argument('--request-versions', action='store_true', help='기존 프로젝트의 다음 CSV에 request_version 열 추가')
    s=sub.add_parser('export');s.add_argument('--dir',type=Path,required=True);s.add_argument('--change',required=True);s.add_argument('--out',type=Path,required=True)
    s.add_argument('--target')
    s.add_argument('--format',choices=('markdown','html','json'),default='markdown')
    s.add_argument('--synthetic-example',action='store_true',help='작업실 JSON을 사용자가 선언한 합성 예제로 표시')
    s=sub.add_parser('maintenance');s.add_argument('--dir',type=Path,required=True)
    for name in ('db','start','end','source','environment','collector'):
        s.add_argument('--'+name,required=True)
    s.add_argument('--evidence',type=Path)
    a=p.parse_args(argv)
    try:
        if a.action=='init':
            catalog=read_catalog(a.skills); root=a.dir.resolve()
            if root.exists() and any(root.iterdir()): raise InputError('project · 빈 디렉터리 필요; 기존 파일 보존')
            root.mkdir(parents=True,exist_ok=True)
            cfg=dict(schema_version=1,project_id=str(uuid.uuid4()),skills=os.path.relpath(a.skills.resolve(),root),catalog=catalog,catalog_fingerprint=digest(catalog))
            d=change_dir(root,'first'); d.mkdir(parents=True)
            atomic(d/'cases.csv',','.join(VERSION_COLUMNS if a.request_versions else COLUMNS)+'\n')
            for side in ('before','after'): dump(d/(side+'-meta.json'),dict(schema_version=1,config=dict(model='',version='',settings={}),state=''))
            dump(root/'project.json',cfg)
            print('빈 프로젝트 준비 · 사용자 기록 입력 필요'); return 0
        root,cfg,catalog=context(a.dir)
        if a.action=='maintenance':
            from .maintenance import inspect
            print(json.dumps(inspect(a),ensure_ascii=False));return 0
        from .project_repeat import compare_change,next_change,export_change
        if a.action=='compare':return compare_change(root,cfg,a.change,request_stream=sys.stdin.buffer if a.requests_stdin else None)
        if a.action=='next':return next_change(root,cfg,a.previous,a.change,a.skills,request_versions=a.request_versions)
        return export_change(root,cfg,a.change,a.out,a.target,a.format,a.synthetic_example)
    except (ValueError,OSError,KeyError,TypeError,csv.Error):
        exc=__import__('sys').exc_info()[1]
        detail=str(exc) if isinstance(exc,InputError) else '프로젝트 파일/구조 확인; 기존 카드 보존'
        print('진단 · '+detail+'\n종료코드 2',file=sys.stderr); return 2
