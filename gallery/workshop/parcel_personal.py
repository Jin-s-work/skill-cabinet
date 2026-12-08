"""Parcel's in-tab adapter. All accepted input and output are in volatile memory."""
import io
import sys
from contextlib import redirect_stderr
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import bundle
import candidates
import requirements
from pypdf import PdfReader

INPUT = Path('/parcel-input')
OUTPUT = Path('/parcel-output.zip')


def pdf_cover(raw):
    try:
        with redirect_stderr(io.StringIO()):
            reader = PdfReader(raw)
            if reader.is_encrypted:
                return '', '', '암호화 PDF는 표지를 확인할 수 없습니다.'
            cover = reader.pages[0].extract_text(extraction_mode='layout').strip()[:4000]
        return cover, '', None
    except Exception:
        return '', '', 'PDF 첫 페이지를 읽을 수 없습니다.'


def inspect(path):
    with INPUT.open('rb') as raw:
        result = candidates.inspect_stream(raw, path, pdf_cover)
        result['bytes'] = raw.seek(0, 2)
        if result['format'] in ('TXT', 'MARKDOWN', 'CSV'):
            raw.seek(0)
            result['preview'] = raw.read(640).decode('utf-8-sig', errors='replace')[:240]
    return result


def review(notice, files, choices, team, packing_choices=None, member_names=None):
    previous = sys.stdin
    try:
        sys.stdin = io.StringIO(notice)
        upstream = requirements.analyze(requirements.read_source('-'))
    finally:
        sys.stdin = previous
    if team not in ('team', 'individual', 'unknown'):
        raise ValueError('팀 여부를 확인하세요.')
    team_answer = {'mode': team, 'reason': '담당자가 화면에서 선택'}
    doc = {'upstream': upstream, 'binding': {'root': '선택한 폴더'}, 'files': files,
           'team': team_answer, 'history': [{'action': 'team', 'new': team_answer}],
           'diagnostics': [], 'items': []}
    candidates.recompute(doc)
    for item in doc['items']:
        selection = choices.get(item['id'])
        if selection:
            item['selection'] = selection
    candidates.recompute(doc)
    rules = bundle.packing_rules(upstream)
    pack = None
    fields = []
    name_problem = None
    members = []
    try:
        pack = bundle.resolve_packing(rules, packing_choices)
        bundle.verify_requirements(upstream, bundle.condition_resolutions(doc))
        if pack['kind'] != 'zip':
            raise ValueError(bundle.cited(rules[0]) + ' · 안내에서 폴더 제출을 요구합니다. 폴더 생성은 로컬 Parcel에서 진행하세요.')
        members = bundle.selected_members(doc, pack, member_names)
        sizes = {f['path']: f['bytes'] for f in files}
        if sum(sizes[f['source']] for f in members) > 128 * 1024**2:
            raise ValueError('선택한 자료가 128 MiB를 넘습니다. 로컬 Parcel에서 묶어 주세요.')
        blocker = ''
    except bundle.MemberNameError as exc:
        fields = exc.fields
        name_problem = exc.problem
        blocker = str(exc)
    except ValueError as exc:
        blocker = str(exc)
    return {'items': doc['items'], 'forms': doc['form_items'], 'source_sha256': upstream['source']['text_sha256'], 'questions': upstream['questions'],
            'conflicts': upstream['conflicts'], 'pack': pack, 'packing_rules': rules, 'name_fields': fields, 'name_problem': name_problem, 'members': members, 'blocker': blocker}


def write_member(archive, member):
    with INPUT.open('rb') as raw:
        data = raw.read()
    if candidates.sha(data) != member['sha256']:
        raise ValueError('검토한 뒤 파일이 달라졌습니다. 폴더를 다시 선택하세요.')
    archive.writestr(member['member'], data, compress_type=ZIP_DEFLATED)
