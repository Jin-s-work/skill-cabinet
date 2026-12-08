"""Create local-only inputs; replay both browser choices with the installed Parcel CLI."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[2] / 'skills/parcel/scripts'
EDITIONS = ('교정본', '초안')
PDF_NAME = 'brief.pdf'
CSV_NAME = 'roster.csv'


def pdf(title):
    stream = f'BT /F1 18 Tf 50 700 Td ({title}) Tj 0 -28 Td (Team Iris) Tj ET'.encode()
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream']
    data = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f'{i} 0 obj\n'.encode() + obj + b'\nendobj\n')
    xref = len(data)
    data.extend(b'xref\n0 6\n0000000000 65535 f \n')
    for pos in offsets[1:]:
        data.extend(f'{pos:010} 00000 n \n'.encode())
    data.extend(f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return bytes(data)


def fixture(root):
    root.mkdir(parents=True)
    (root / 'notice.txt').write_text('대상 팀은 Iris입니다.\n발표 PDF 1개를 파일명 brief.pdf로 제출하세요.\n'
        '명단 CSV 1개를 파일명 roster.csv로 제출하세요.\n꾸러미: ZIP handoff.zip; 내부경로: review/\n')
    (root / CSV_NAME).write_text('team,role\nIris,editor\n')
    for edition, title in zip(EDITIONS, ('Field Notes - Revised', 'Field Notes - Draft')):
        p = root / 'project' / edition / PDF_NAME
        p.parent.mkdir(parents=True)
        p.write_bytes(pdf(title))
    (root / 'project/working.txt').write_text('unselected local-only notes\n')


def replay(root, downloads, dest, scripts):
    def cli(script, *args, expected=0):
        proc = subprocess.run([sys.executable, '-B', scripts / (script + '.py'), *map(str, args)],
                              text=True, capture_output=True)
        assert proc.returncode == expected, (script, proc.stdout, proc.stderr)
        return json.loads(proc.stdout)

    def save(name, value):
        path = dest / name
        path.write_text(json.dumps(value, ensure_ascii=False))
        return path

    dest.mkdir(parents=True)
    folder = dest / 'project'
    shutil.copytree(root / 'project', folder)
    notice = cli('requirements', 'propose', '--input', root / 'notice.txt')
    state = dest / 'state.json'
    doc = cli('candidates', 'scan', '--root', folder, '--state', state, '--requirements', save('requirements.json', notice))
    ids = {row['requirement']['filename']: row['id'] for row in doc['items']}
    assert next(i for i in doc['items'] if i['id'] == ids[CSV_NAME])['status'] == 'missing'

    def choose(name, path):
        cli('candidates', 'choose', '--state', state, '--id', ids[name], '--path', path, '--reason', '합성 인수 · 경로와 내용 대조')

    choose(PDF_NAME, EDITIONS[0] + '/' + PDF_NAME)
    cli('bundle', 'plan', '--state', state, '--output', dest / 'handoff.zip', expected=2)
    shutil.copy2(root / CSV_NAME, folder / CSV_NAME)
    rescan = cli('candidates', 'rescan', '--state', state)
    assert next(i for i in rescan['items'] if i['id'] == ids[CSV_NAME])['selection'] is None
    choose(CSV_NAME, CSV_NAME)
    results = []
    for i, edition in enumerate(EDITIONS):
        output = dest / edition / 'handoff.zip'
        output.parent.mkdir()
        src = edition + '/' + PDF_NAME
        choose(PDF_NAME, src)
        plan = cli('bundle', 'plan', '--state', state, '--output', output)
        plan_path = save('plan-' + str(i) + '.json', plan)
        approval = cli('bundle', 'approve', '--plan', plan_path, '--hash', plan['plan_sha256'], '--reviewer', 'synthetic-qa', '--reason', '선택과 출력 경로 확인')
        cli('bundle', 'build', '--plan', plan_path, '--approval', save('approval-' + str(i) + '.json', approval))
        expected = {'review/brief.pdf': (folder / src).read_bytes(), 'review/roster.csv': (folder / CSV_NAME).read_bytes()}
        other = (folder / EDITIONS[1-i] / PDF_NAME).read_bytes()
        assert expected['review/brief.pdf'] != other
        with ZipFile(output) as local:
            for width in (390,1440):
                with ZipFile(downloads / f'{width}-{i}.zip') as live:
                    assert live.testzip() is None and local.testzip() is None
                    assert sorted(local.namelist()) == sorted(live.namelist()) == sorted(expected)
                    for path, data in expected.items():
                        assert live.read(path) == local.read(path) == data
                    results.append({'width':width, 'chosen':src, 'archive':output.name, 'members':{
                        path:{'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()} for path,data in expected.items()}})
    save('comparison.json', results)
    print('두 폭 × 두 발표본 · ZIP 4개 열기 · 경로·원본 바이트·로컬 ZIP 일치')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixture', type=Path)
    parser.add_argument('--downloads', type=Path)
    parser.add_argument('--new-output', type=Path)
    parser.add_argument('--scripts', type=Path, default=SCRIPTS)
    args = parser.parse_args()
    if args.downloads:
        if not args.new_output: parser.error('--new-output is required for replay')
        replay(args.fixture.resolve(), args.downloads, args.new_output.resolve(), args.scripts)
    else:
        fixture(args.fixture)
