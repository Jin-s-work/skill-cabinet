"""Exercise Parcel's public synthetic folder, producing a ZIP and its inspection record."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / 'skills/parcel/scripts'


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def projection(state):
    items = []
    for row in state['items']:
        req = row['requirement']
        items.append({'name': req.get('filename') or req['subject'], 'status': row['status'],
                      'selected': (row.get('selection') or {}).get('path'),
                      'line': req['evidence'][0]['line'], 'candidates': [
                          {k: f[k] for k in ('path', 'title', 'cover', 'sha256', 'favorable', 'unfavorable')}
                          for f in row['candidates']]})
    return {'items': items, 'duplicates': state['same_name_different_content'],
            'files': sorted(f['path'] for f in state['files']), 'form_pending': bool(state['form_items'])}


def verify(out, refresh=False, browser=None):
    out.mkdir(parents=True, exist_ok=False)
    project = out / 'project'
    shutil.copytree(HERE / 'project', project)
    notice = out / 'notice.txt'
    shutil.copyfile(HERE / 'notice.txt', notice)
    state = out / 'state.json'
    target = out / 'archive.zip'

    def cli(tool, *args, code=0):
        p = subprocess.run([sys.executable, '-B', SCRIPTS / (tool + '.py'), *map(str, args)],
                           capture_output=True, text=True)
        assert p.returncode == code, (tool, args, p.stdout, p.stderr)
        return json.loads(p.stdout)

    requirements = cli('requirements', 'propose', '--input', notice)
    save(out / 'requirements.json', requirements)
    initial = cli('candidates', 'scan', '--root', project, '--state', state,
                  '--requirements', out / 'requirements.json')
    assert initial['same_name_different_content'] == [{'name': 'presentation.pdf', 'paths':
        ['round-a/presentation.pdf', 'round-b/presentation.pdf']}]
    rows = {i['requirement']['filename']: i for i in initial['items'] if i['requirement'].get('filename')}
    assert rows['members.csv']['status'] == 'missing' and all(i['selection'] is None for i in initial['items'])
    assert {c['title'] for c in rows['presentation.pdf']['candidates']} == {'River Study', 'Sky Archive'}

    def choose(name, path, reason):
        return cli('candidates', 'choose', '--state', state, '--id', rows[name]['id'], '--path', path, '--reason', reason)

    def plan(code):
        value = cli('bundle', 'plan', '--state', state, '--output', target, code=code)
        assert not target.exists()
        return value

    pine = browser['choice']['pdf'] if browser else 'round-a/presentation.pdf'
    if browser:
        assert browser['choice']['includeRoster'] is True
    cloud = 'round-b/presentation.pdf'
    choose('presentation.pdf', pine, '합성 QA · 안내의 Pine과 River Study 표지 대조')
    missing = plan(2)
    csv = 'members.csv'
    shutil.copyfile(HERE / 'additions' / csv, project / csv)
    rescanned = cli('candidates', 'rescan', '--state', state)
    assert next(i for i in rescanned['items'] if i['id'] == rows[csv]['id'])['selection'] is None
    unselected = plan(2)
    choose(csv, csv, '합성 QA · 보완한 Pine 명단의 열과 팀 확인')
    choose('presentation.pdf', cloud, '합성 반례 · 동명의 타 팀 자료를 선택')
    wrong_team = plan(2)
    assert '부적합' in wrong_team['error']
    choose('presentation.pdf', pine, '합성 QA · 최종 선택은 River Study, Team Pine')
    approved_plan = plan(0)
    assert [(f['source'], f['member']) for f in approved_plan['files']] == [
        (pine, 'final/presentation.pdf'), (csv, 'final/members.csv')]
    save(out / 'plan.json', approved_plan)
    approval = cli('bundle', 'approve', '--plan', out / 'plan.json', '--hash', approved_plan['plan_sha256'],
                   '--reviewer', 'synthetic-qa', '--reason', '합성 시험이 계획의 원문·두 소스·목적지와 멤버를 대조함')
    save(out / 'approval.json', approval)
    built = cli('bundle', 'build', '--approval', out / 'approval.json', '--plan', out / 'plan.json')
    checks = {}
    with ZipFile(target) as archive:
        assert archive.testzip() is None
        assert sorted(archive.namelist()) == ['final/members.csv', 'final/presentation.pdf']
        for f in approved_plan['files']:
            data = archive.read(f['member'])
            assert data == (project / f['source']).read_bytes() and sha(data) == f['sha256']
            checks[f['member']] = {'source': f['source'], 'bytes': len(data), 'sha256': sha(data)}
        assert archive.read('final/presentation.pdf') != (project / cloud).read_bytes()
    assert built['files_ready'] and not built['submission_complete'] and built['form_pending']
    if browser:
        assert browser['manifest'] == checks, '운영 목록과 ZIP 멤버·소스·크기·해시 불일치'
    example = {'notice': notice.read_text(), 'initial': projection(initial), 'supplemented': projection(rescanned),
               'zip': {key: approved_plan['packing'][key] for key in ('name', 'prefix')}}
    published = HERE / 'parcel-folder.json'
    if refresh:
        save(published, example)
    else:
        assert example == json.loads(published.read_text(encoding='utf8')), '공개 예시 검사 기록 불일치'
    save(out / 'parcel-folder.json', example)
    save(out / 'local-checks.json', {'missing': missing, 'no_selection': unselected, 'wrong_team': wrong_team,
         'archive': checks, 'files_ready': built['files_ready'], 'form_pending': bool(built['form_pending']),
         'submission_complete': built['submission_complete'], 'reviewer': approval['reviewer']})
    print('필수 누락·보완 후 미선택·타 팀 선택 차단, ZIP 멤버 2개 원본과 바이트 일치')


def compare_download(local_path, downloaded_path):
    with ZipFile(local_path) as local, ZipFile(downloaded_path) as received:
        names = sorted(local.namelist())
        assert len(set(names)) == len(names) and sorted(received.namelist()) == names
        assert received.testzip() is None and local.testzip() is None
        members = {}
        for name in names:
            data = received.read(name)
            assert data == local.read(name), f'다운로드한 ZIP의 내용 불일치: {name}'
            members[name] = {'bytes': len(data), 'sha256': sha(data)}
    return {'download': downloaded_path.name, 'members': members}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('new_directory', type=Path)
    parser.add_argument('--refresh', action='store_true', help='refresh the public example after CLI checks pass')
    parser.add_argument('--from-workshop', type=Path, help='replay choices captured in the browser and compare ZIP contents')
    parser.add_argument('--compare-zip', type=Path, action='append', default=[], help='open a browser download and compare every member with the local ZIP')
    args = parser.parse_args()
    record = json.loads(args.from_workshop.read_text(encoding='utf8')) if args.from_workshop else None
    verify(args.new_directory.resolve(), args.refresh, record)
    if args.compare_zip:
        comparisons = [compare_download(args.new_directory / 'archive.zip', path) for path in args.compare_zip]
        save(args.new_directory / 'download-checks.json', comparisons)
        print(f'운영 다운로드 {len(comparisons)}개 · 로컬 ZIP과 전체 멤버 경로 및 바이트 일치')
