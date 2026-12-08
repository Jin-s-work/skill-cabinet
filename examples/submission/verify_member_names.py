"""Prepare synthetic source files or replay browser-selected ZIP names through the Parcel CLI."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[2] / 'skills/parcel/scripts'
SOURCES = {'review/notes.txt':'보고서 교정본 · 결론을 앞에 놓았다.\n',
           'talk/notes.txt':'발표 원고 · 토론은 마지막에 한다.\n',
           'spare/notes.txt':'선택하지 않은 초안\n'}
PACK = '꾸러미: ZIP 제출.zip; 내부경로: 심사/\n'
NOTICES = {
    'same-dir':'보고서 TXT 1개를 제출하세요.\n발표 TXT 1개를 제출하세요.\n'+PACK,
    'separate':'보고서 TXT 1개를 제출하세요.\n발표 TXT 1개를 제출하세요.\n발표 제출 경로: 별첨/\n'+PACK,
    'declared':'보고서 TXT 1개를 파일명 final.txt로 제출하세요.\n발표 TXT 1개를 제출하세요.\n'+PACK,
}


def save(path, obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf8')


def prepare(root):
    root.mkdir(parents=True)
    for name, text in SOURCES.items():
        path=root/'project'/name;path.parent.mkdir(parents=True)
        path.write_bytes(text.encode())
    for key, text in NOTICES.items():
        (root/(key+'.txt')).write_bytes(text.replace('\n','\r\n').encode())


def replay(root, downloads, out, scripts):
    out.mkdir(parents=True)
    records=json.loads((downloads/'browser.json').read_text())
    assert [r['width'] for r in records]==[390,1440]
    project=root/'project'
    def originals():
        return {p.relative_to(project).as_posix():p.read_bytes() for p in project.rglob('*') if p.is_file()}
    assert originals()=={p:t.encode() for p,t in SOURCES.items()}
    results=[]
    def run(tool,*args,code=0):
        p=subprocess.run([sys.executable,'-B',scripts/(tool+'.py'),*map(str,args)],text=True,capture_output=True)
        assert p.returncode==code,(args,p.stdout,p.stderr)
        return json.loads(p.stdout)
    for i,key in enumerate(NOTICES):
        d=out/key;d.mkdir()
        case=records[0]['cases'][i]
        assert records[1]['cases'][i]==case and case['notice']==key
        notice=root/(key+'.txt');digest=hashlib.sha256(notice.read_bytes()).hexdigest()
        assert case['sourceDigest']==digest
        req=run('requirements','propose','--input',notice);save(d/'req.json',req)
        state=d/'state.json'
        doc=run('candidates','scan','--state',state,'--requirements',d/'req.json','--root',project)
        ids=[row['id'] for row in doc['items']]
        assert ids==case['ids']
        for rid,source in zip(ids,case['sources']):
            run('candidates','choose','--state',state,'--id',rid,'--path',source,'--reason','원본 내용을 확인하고 선택')
        frozen=state.read_bytes()
        def options(names):
            return [v for rid,name in zip(ids,names) if name is not None for v in ('--member-name',rid,name)]
        target=d/'제출.zip'
        def plan(*extra,code=0):
            return run('bundle','plan','--state',state,'--output',target,*extra,code=code)
        for trial in case['blocked']:
            error=plan(*options(trial['names']),code=2)
            assert error['error']==trial['message'],(error,trial)
            assert [f['id'] for f in error['name_fields']]==trial['fields']
            assert not target.exists()
        if key=='declared':
            fixed=plan('--member-name',ids[0],'override.txt',code=2)
            assert 'final.txt' in fixed['error'] and fixed['name_fields'][0]['line']==1
        if key=='same-dir':
            assert 'ID' in plan('--member-name','unknown','bad.txt',code=2)['error']
            assert '두 번' in plan('--member-name',ids[0],'one.txt','--member-name',ids[0],'two.txt',code=2)['error']
        args=options(case['names'])
        planned=plan(*args)
        checked=run('bundle','check','--state',state,*args)
        assert planned['files']==checked['diagnostic']['files'] and planned['source_sha256']==digest
        assert [f['source'] for f in planned['files']]==case['sources']
        assert [f['member'] for f in planned['files']]==case['members']
        save(d/'plan.json',planned)
        approval=run('bundle','approve','--plan',d/'plan.json','--hash',planned['plan_sha256'],
                     '--reviewer','synthetic-qa','--reason','원본과 최종 ZIP 경로 확인')
        save(d/'approval.json',approval)
        if key=='same-dir':
            other=plan(*options(['다른 이름.txt',case['names'][1]]))
            save(d/'renamed-plan.json',other)
            refused=run('bundle','build','--plan',d/'renamed-plan.json','--approval',d/'approval.json',code=2)
            assert other['plan_sha256']!=planned['plan_sha256'] and not target.exists() and not refused['files_ready']
        run('bundle','build','--plan',d/'plan.json','--approval',d/'approval.json')
        evidence=[]
        with ZipFile(target) as local:
            assert local.namelist()==case['members'] and local.testzip() is None
            for f in planned['files']:
                data=(project/f['source']).read_bytes()
                assert local.read(f['member'])==data
                evidence.append({'source':f['source'],'member':f['member'],'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
            for row in records:
                with ZipFile(downloads/f"{row['width']}-{key}.zip") as web:
                    assert web.namelist()==local.namelist() and web.testzip() is None
                    assert all(web.read(n)==local.read(n) for n in local.namelist())
        assert frozen==state.read_bytes() and notice.read_bytes()==NOTICES[key].replace('\n','\r\n').encode()
        assert originals()=={p:t.encode() for p,t in SOURCES.items()}
        results.append({'case':key,'files':evidence,'notice_sha256':digest,'blocked':case['blocked']})
    save(out/'comparison.json',results)
    print('운영/브라우저 ZIP 6개와 로컬 ZIP 3개 · 경로/원본 바이트·보류 위치 일치 · 원본/안내/선택 상태 보존')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('fixture',type=Path);ap.add_argument('--downloads',type=Path)
    ap.add_argument('--new-output',type=Path);ap.add_argument('--scripts',type=Path,default=SCRIPTS)
    args=ap.parse_args()
    if args.downloads:
        if not args.new_output:ap.error('--new-output required with --downloads')
        replay(args.fixture.resolve(),args.downloads,args.new_output.resolve(),args.scripts)
    else:prepare(args.fixture)
