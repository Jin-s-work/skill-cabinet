"""Generate local synthetic inputs, or replay the browser record against the Parcel CLI."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[2] / 'skills/parcel/scripts'
BASE = '보고서 TXT 1개를 파일명 report.txt로 제출하세요.\n'
SOURCE = '최종/report.txt'


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


def prepare(root):
    root.mkdir(parents=True)
    for folder, text in [('최종', '편집 회의에서 고른 12월 교정본\n'), ('초안', '검토 전의 초안\n')]:
        target = root / 'project' / folder / 'report.txt'
        target.parent.mkdir(parents=True)
        target.write_text(text, encoding='utf8')
    cases = []
    def case(key, lines, name=None, prefix=None, result=None, member=None, error=None):
        notice = BASE + lines
        if key == 'prefix': notice = notice.replace('\n', '\r\n')
        (root / (key + '.txt')).write_bytes(notice.encode())
        cases.append(dict(id=key, notice=notice, name=name, prefix=prefix, result=result, member=member, error=error))
    case('name', '내부 경로: 심사/\n', name='검토.zip', result='검토.zip', member='심사/report.txt')
    case('prefix', '꾸러미: ZIP handoff.zip\n', prefix='자료/최종/', result='handoff.zip', member='자료/최종/report.txt')
    case('both', '', '보관.zip','묶음/자료/', '보관.zip', '묶음/자료/report.txt')
    case('root', 'ZIP으로 제출하세요.\n', '초록.zip', '.', '초록.zip', 'report.txt')
    case('complete','꾸러미: ZIP fixed.zip; 내부경로: final/\n',result='fixed.zip',member='final/report.txt')
    case('name-conflict','ZIP: fixed.zip\n내부 경로: final/\n',name='mine.zip',error=['ZIP 이름','2행','fixed.zip','mine.zip'])
    case('path-conflict','꾸러미: ZIP fixed.zip; 내부경로: final/\n',prefix='other/',error=['내부 경로','2행','final/','other/'])
    case('two-lines','내부 경로: a/\n내부 경로: b/\n',name='mine.zip',error=['2행','3행','a/','b/'])
    case('folder','꾸러미: FOLDER\n','mine.zip','.',error=['2행','FOLDER'])
    case('prohibited','ZIP 제출 금지\n','mine.zip','.',error=['2행','금지'])
    case('invalid','', 'mine.zip','../escape',error=['내부 경로','상위'])
    save(root / 'cases.json', cases)


def replay(root, downloads, out, scripts):
    out.mkdir(parents=True)
    project = root / 'project'
    rows = json.loads((downloads / 'browser.json').read_text())
    cases = json.loads((root / 'cases.json').read_text())
    assert {r['width'] for r in rows} == {390,1440}
    assert all(len(r['cases']) == len(cases) and not r['requests'] for r in rows)
    def run(tool, *args, code=0):
        p = subprocess.run([sys.executable, '-B', scripts / (tool + '.py'), *map(str,args)],
                           capture_output=True, text=True)
        assert p.returncode == code, (args, p.stdout, p.stderr)
        return json.loads(p.stdout)
    results = []
    for i,t in enumerate(cases):
        d = out / t['id']; d.mkdir()
        rec = [row['cases'][i] for row in rows]
        assert all(row['id'] == t['id'] and row['unchanged'] and row['file'] == SOURCE for row in rec)
        notice = root / (t['id'] + '.txt')
        original = notice.read_bytes()
        assert all(row['noticeSha256'] == hashlib.sha256(original).hexdigest() for row in rec)
        up = run('requirements','propose','--input',notice)
        save(d/'req.json',up)
        state = d/'state.json'
        doc = run('candidates','scan','--state',state,'--requirements',d/'req.json','--root',project)
        run('candidates','choose','--state',state,'--id',doc['items'][0]['id'],'--path',rec[0]['file'],'--reason','최종 폴더의 원문을 확인함')
        options = []
        for row in rec:
            assert row['name'] == (t['name'] or '') and row['prefix'] == (t['prefix'] or '')
        if rec[0]['name']: options += ['--zip-name',rec[0]['name']]
        if rec[0]['prefix']: options += ['--zip-root'] if rec[0]['prefix']=='.' else ['--zip-prefix',rec[0]['prefix']]
        zip_path = d / (t['result'] or 'blocked.zip')
        args = ['plan','--state',state,'--output',zip_path,*options]
        plan = run('bundle',*args,code=2 if t['error'] else 0)
        if t['error']:
            assert all(val in plan['error'] for val in t['error']) and all(row['status'] == plan['error'] for row in rec)
            assert not zip_path.exists()
            results.append({'id':t['id'],'blocked':plan['error']})
        else:
            assert plan['source_sha256'] == hashlib.sha256(original).hexdigest()
            save(d/'plan.json',plan)
            approval = run('bundle','approve','--plan',d/'plan.json','--hash',plan['plan_sha256'],'--reviewer','담당자','--reason','최종 경로와 선택 확인')
            save(d/'approval.json',approval)
            if t['id']=='both':
                changed={**plan,'packing_choices':{**plan['packing_choices'],'prefix':'다른곳/'}}
                save(d/'changed-plan.json',changed)
                refused=run('bundle','build','--plan',d/'changed-plan.json','--approval',d/'approval.json',code=2)
                assert '해시' in refused['error'] and not zip_path.exists()
            run('bundle','build','--plan',d/'plan.json','--approval',d/'approval.json')
            original_file=(project/SOURCE).read_bytes()
            assert original_file!=(project/'초안/report.txt').read_bytes()
            with ZipFile(zip_path) as local:
                for record,row in zip(rows,rec):
                    assert row['downloadName']==zip_path.name
                    with ZipFile(downloads / f"{record['width']}-{t['id']}.zip") as live:
                        assert local.testzip() is None and live.testzip() is None
                        assert live.namelist()==local.namelist()==[t['member']]
                        assert live.read(t['member'])==local.read(t['member'])==original_file
            results.append({'id':t['id'],'name':zip_path.name,'member':t['member'],'bytes':len(original_file),
                            'sha256':hashlib.sha256(original_file).hexdigest(),'notice_sha256':plan['source_sha256'],
                            'packing':plan['packing'],'widths':[r['width'] for r in rows]})
        assert original==notice.read_bytes()==t['notice'].encode()
    save(out/'comparison.json',results)
    print('성공 사례 5개 × 두 폭의 ZIP 경로·바이트 일치, 보류 6개 사유 일치, 원문 보존 및 변경 계획 차단')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture',type=Path)
    parser.add_argument('--downloads',type=Path)
    parser.add_argument('--new-output',type=Path)
    parser.add_argument('--scripts',type=Path,default=SCRIPTS)
    args=parser.parse_args()
    if args.downloads:
        if not args.new_output:parser.error('--new-output is required')
        replay(args.fixture.resolve(),args.downloads,args.new_output.resolve(),args.scripts)
    else:prepare(args.fixture)
