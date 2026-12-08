#!/usr/bin/env python3
"""Reviewed Stage4 plans and explicit atomic builds for a restricted synthetic route."""
import argparse,copy,hashlib,json,os,re,secrets,shutil,stat,sys,unicodedata,zipfile
from pathlib import Path
import candidates as c
import requirements as r

def canonical(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def digest(obj):return hashlib.sha256(canonical(obj)).hexdigest()
def readjson(path):return json.loads(c.read_regular(path))
def rel(value):
    if not isinstance(value,str) or not value or '\\' in value or ':' in value or '\x00' in value:raise ValueError('잘못된 출력 상대경로')
    parts=value.split('/')
    if any(x in ('','.', '..') or x.startswith('.') for x in parts) or Path(value).is_absolute():raise ValueError('출력 경로 이탈/숨김/절대경로 금지')
    return '/'.join(parts)
def norm(value):return unicodedata.normalize('NFC',value).casefold()
def hashfd(fd):
    os.lseek(fd,0,os.SEEK_SET);h=hashlib.sha256()
    for chunk in iter(lambda:os.read(fd,1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def identity(st):return {'dev':st.st_dev,'ino':st.st_ino,'bytes':st.st_size,'mtime_ns':st.st_mtime_ns}
def open_source(root,path):
    path=rel(path);p=Path(root)/path;parent=c.directory(p.parent)
    try:
        info=os.stat(p.name,dir_fd=parent,follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or c.hidden_reason(p,info):raise ValueError('원본 정규/가시 파일이 아님')
        fd=os.open(p.name,c.FLAGS,dir_fd=parent)
    finally:os.close(parent)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or (st.st_dev,st.st_ino)!=(info.st_dev,info.st_ino) or c.hidden_reason(p,st,fd):raise ValueError('원본 교체/숨김 감지')
        return fd
    except BaseException:os.close(fd);raise

def condition_resolutions(doc):
    # Resolve only a question supported by a recorded explicit team answer.
    # Raw upper questions/status/evidence remain intact for review/reconstruction.
    team=doc.get('team',{});answers=[h for h in doc.get('history',[]) if h.get('action')=='team']
    if team.get('mode') not in ('team','individual') or not team.get('reason','').strip() or not answers or answers[-1].get('new')!=team:return []
    observed=copy.deepcopy(doc);c.recompute(observed);items={i['id']:i for i in observed['items']};result=[]
    for question in doc['upstream'].get('questions',[]):
        rid=question.get('requirement_id');item=items.get(rid)
        if question.get('code')!='condition' or not item or item['status'] in ('unsupported','condition_pending'):continue
        req=item['requirement']
        if req.get('necessity')!='conditional' or req.get('condition')!='팀 프로젝트이면':continue
        result.append({'code':'condition','requirement_id':rid,'evidence':copy.deepcopy(question['evidence']),'answer':copy.deepcopy(team),'history_index':max(i for i,h in enumerate(doc['history']) if h.get('action')=='team')})
    return result

def verify_requirements(up,resolutions=(),allow_unresolved=False):
    source=up['source']
    if source['media']!='text':raise ValueError('Stage4 제한: 텍스트 안내만 지원')
    if c.sha(source['raw_text'].encode())!=source['text_sha256']:raise ValueError('안내 해시 불일치')
    expected=[{'index':i,'page':None,'line':i+1,'text':line} for i,line in enumerate(source['raw_text'].splitlines())]
    if expected!=source['units']:raise ValueError('원문 위치 불일치')
    if source['name']!='stdin':
        raw=c.read_regular(source['name']).decode('utf-8-sig')
        if raw!=source['raw_text']:raise ValueError('안내 원문 변경: 재검토 필요')
    r.verify_transcription(source)
    rebuilt=r.analyze(source)
    for h in up.get('history',[]):r.apply_change(rebuilt,h['id'],h['field'],h['new'],h['reason'])
    if rebuilt!=up:raise ValueError('요구사항·근거·정정 이력 재구성 불일치')
    resolved={x['requirement_id'] for x in resolutions}
    remaining=[q for q in up.get('questions',[]) if not (q.get('code')=='condition' and q.get('requirement_id') in resolved)]
    if not allow_unresolved:
        for conflict in up.get('conflicts', []):
            if conflict['field']=='filename':
                lines = ' / '.join(cited({'evidence':ev}) for ev in conflict['evidence'])
                raise ValueError(lines + ' · 서로 다른 제출 파일명 중 어떤 안내가 맞는지 확인하세요.')
        for question in remaining:
            if question['code'] in ('ambiguous_filename','unattached_filename'):
                raise ValueError(cited(question) + ' · ' + question['message'])
    if not allow_unresolved and (remaining or up.get('conflicts') or up.get('status') not in ('draft','blocked') or (up.get('status')=='blocked' and not up.get('questions'))):raise ValueError('상위 보류/미해결 요구사항: 생성 금지')

PACK_NAME = r'(?:(?:ZIP|압축)\s*(?:파일\s*)?(?:이름|명)|ZIP|압축\s*파일)'
PACK_PATH = r'(?:ZIP\s*)?내부\s*경로'
FIELD_LABEL = {'name': 'ZIP 이름', 'prefix': '내부 경로'}


def packing_rules(up):
    """Keep the original location of every packing constraint, including unclear ones."""
    ignored = {(i['evidence']['unit'], i['evidence']['quote']) for i in up.get('ignored', [])}
    file_lines = {item['evidence'][0]['unit'] for item in up.get('requirements', [])
                  if item['kind'] == 'file' and item['evidence']}
    rows = []
    for unit in up['source']['units']:
        text = unit['text'].strip()
        if not text or any(i == unit['index'] and text.rstrip('.') == quote.strip().rstrip('.') for i, quote in ignored):
            continue
        row = {'evidence': r.evidence(unit)}
        folder = re.fullmatch(r'꾸러미\s*[:：]\s*FOLDER', text, re.I)
        flat = re.search(r'제출\s*폴더\s*바로\s*아래에\s*둡니다(?:\.|$)', text)
        natural = r.zip_instruction(text)
        if folder or flat:
            row['kind'] = 'folder'
            if flat: row['interpretation'] = 'explicit_flat_submission_folder'
        elif natural is not None:
            row['kind'] = 'zip'
            for field, value in natural.items():
                try:
                    row[field] = packing_value(field, value)
                except ValueError as exc:
                    row['error'] = str(exc)
        elif re.search(r'(?:ZIP|압축).{0,24}(?:금지|불가|(?:하|묶|만들|내|제출하)지\s*(?:마|말|않)|없이|하면\s*안|제출하지)|폴더(?:를|를?\s*형태)?\s*(?:그대로|로만|로|째로)\s*제출|(?:압축|포장)\s*(?:형식|방법|방식).{0,30}(?:7z|rar|tar)|(?:7z|rar|tar)(?:로|으로)\s*(?:압축|제출)', text, re.I):
            row['error'] = 'ZIP 생성과 양립하는지 제출 방식 확인'
        elif re.match(r'^(?:꾸러미\s*[:：]|' + PACK_NAME + r'\s*[:：]|' + PACK_PATH + r'\s*[:：])', text, re.I):
            row['kind'] = 'zip'
            for part in re.split(r'[;；]', text):
                part = part.strip()
                m = re.fullmatch(r'꾸러미\s*[:：]\s*ZIP(?:\s+(.+))?', part, re.I)
                if m:
                    field, value = 'name', m[1]
                else:
                    name = re.fullmatch(PACK_NAME + r'\s*[:：]\s*(.*)', part, re.I)
                    prefix = re.fullmatch(PACK_PATH + r'\s*[:：]\s*(.*)', part, re.I)
                    if not name and not prefix:
                        row['error'] = '꾸러미 표기 확인'
                        break
                    field, value = ('name', name[1]) if name else ('prefix', prefix[1])
                if value in ('미지정', '미정', '자유'):
                    value = None
                if field == 'prefix' and value in ('최상위', 'ZIP 최상위', '루트'):
                    value = '.'
                if value:
                    if field in row or re.search(r'\s(?:또는|혹은|or)\s', value, re.I):
                        row['error'] = FIELD_LABEL[field] + '가 하나로 정해졌는지 확인'
                        break
                    try:
                        row[field] = packing_value(field, value)
                    except ValueError as exc:
                        row['error'] = str(exc)
                        break
        elif re.search(r'(?:ZIP|압축)\s*(?:파일\s*)?(?:이름|명)|' + PACK_PATH + r'|꾸러미|ZIP(?:으로|로)\s*묶|압축(?:하여|해서|해서는|파일로)|제출\s*(?:형식|방식).*(?:폴더|압축|ZIP|RAR|7Z)|폴더\s*(?:째|채로)|\.zip(?:으로|로)\s*(?:제출|묶)', text, re.I):
            row['error'] = '이 줄의 포장 규정을 확인'
        elif unit['index'] not in file_lines and re.search(
                r'(?<![A-Za-z])ZIP(?![A-Za-z])|압축|(?:묶음|꾸러미)\s*(?:이름|경로)|폴더\s*제출|폴더(?:로|만)\s*(?:내|보내)',
                re.sub(r'https?://[^\s<>]+', '', text), re.I):
            row['error'] = 'ZIP 포장에 적용할 원문 조건 확인'
        else:
            continue
        rows.append(row)
    return rows


def packing_value(field, raw):
    if not isinstance(raw, str) or not raw.strip() or raw != raw.strip() or re.search(r'[\x00-\x1f\x7f<>:"|?*\\]', raw):
        raise ValueError(FIELD_LABEL[field] + ' 입력을 확인하세요.')
    if field == 'prefix' and raw in ('.', './'):
        return ''
    value = raw.removesuffix('/') if field == 'prefix' else raw
    try:
        value = rel(value)
    except ValueError:
        raise ValueError(FIELD_LABEL[field] + '에는 숨김·상위·절대 경로를 사용할 수 없습니다.') from None
    if field == 'name' and ('/' in value or not value.lower().endswith('.zip')):
        raise ValueError('ZIP 이름은 폴더 경로 없이 .zip으로 끝나야 합니다.')
    return value


def cited(row):
    ev = row['evidence']
    return f"{ev['line']}행 《{ev['quote']}》"


def resolve_packing(rows, choices):
    choices = choices or {}
    if not isinstance(choices, dict) or choices.keys() - FIELD_LABEL.keys():
        raise ValueError('ZIP 보완 항목을 확인하세요.')
    for row in rows:
        if 'error' in row:
            raise ValueError(f"{cited(row)} · {row['error']}.")
    folders = [row for row in rows if row['kind'] == 'folder']
    if folders:
        if choices or len(rows) != 1:
            raise ValueError('폴더 제출과 ZIP 설정을 함께 적용할 수 없습니다. ' + ' / '.join(map(cited, rows)))
        return {**folders[0], 'prefix': ''}
    result = {'kind': 'zip'}
    origins = {}
    missing = []
    for field, label in FIELD_LABEL.items():
        refs = [row for row in rows if field in row]
        if len({row[field] for row in refs}) > 1:
            raise ValueError(label + ' 규정이 서로 다릅니다. ' + ' / '.join(map(cited, refs)))
        requested = packing_value(field, choices[field]) if field in choices else None
        if refs:
            defined = refs[0][field]
            if requested is not None and requested != defined:
                raise ValueError(f"{label} 입력 《{choices[field]}》과 안내가 다릅니다. {cited(refs[0])} · {label} 입력을 비우거나 안내와 맞춰 주세요.")
            result[field] = defined
            origins[field] = {'source': 'notice', 'evidence': refs[0]['evidence']}
        elif requested is not None:
            result[field] = requested
            origins[field] = {'source': 'user', 'value': requested}
        else:
            missing.append(label)
    if missing:
        raise ValueError('꾸러미 규정에 없는 ' + '·'.join(missing) + ' 값을 직접 정해 주세요.')
    # Preserve the signed plan shape for previously supported complete notices.
    if len(rows) == 1 and all(k in rows[0] for k in FIELD_LABEL):
        result['evidence'] = rows[0]['evidence']
    else:
        result['fields'] = origins
    return result


def packing(up, choices=None):
    return resolve_packing(packing_rules(up), choices)


FORMAT_BY_SUFFIX = {'.pdf':'PDF', '.pptx':'PPTX', '.csv':'CSV', '.txt':'TXT',
                    '.zip':'ZIP', '.md':'MARKDOWN', '.markdown':'MARKDOWN'}


class MemberNameError(ValueError):
    """Send the same source locations to CLI clients and the editable browser rows."""
    def __init__(self, message, *items):
        self.problem = message
        self.fields = []
        for item in items:
            req = item['requirement']
            name = req.get('filename')
            ev = next((e for e in req['evidence'] if name and name in e['quote']), req['evidence'][0])
            self.fields.append({'id':item['id'], 'subject':item['subject'], 'line':ev['line'],
                                'quote':ev['quote'], 'editable':not name})
        locations = [f"{f['line']}행 {f['subject']} · " + ('ZIP 안의 파일명' if f['editable'] else '안내의 파일명')
                     for f in self.fields]
        super().__init__(message + ' 확인할 위치 — ' + ' / '.join(locations))


def unresolved_name_rule(upstream, subject):
    """A naming convention left as context is not permission to pick a different name."""
    subjects = {req['subject'] for req in upstream['requirements'] if req['kind'] == 'file'}
    for policy in upstream['policies']:
        if policy['type'] != 'context':
            continue
        ev = policy['evidence']
        quote = ev['quote']
        label = re.search(r'파일\s*(?:이름|명(?!단))|\bfilename\b', quote, re.I)
        if not label or re.search(r'꾸러미|(?:ZIP|압축)\s*파일\s*(?:이름|명)', quote, re.I):
            continue
        mentioned = {name for name in subjects if name in quote[:label.start()]}
        if mentioned and subject not in mentioned:
            continue
        tail = quote[label.end():].strip(' .:：')
        free_name = (r'(?:은|는|을|를)?\s*(?:(?:별도로?\s*)?지정하지\s*(?:않습니다|않음)|'
                     r'(?:제한|규정)\s*(?:없음|없습니다)|(?:자유|자율|미지정|미정|미기재)(?:입니다)?|'
                     r'(?:(?:제출자|작성자|사용자)가?\s*)?(?:직접|자유롭게)\s*(?:지정|정)(?:함|합니다|하세요|해 주세요)?)')
        if re.fullmatch(free_name, tail):
            continue
        return ev
    return None


def selected_members(doc, pack, member_names=None):
    names = {} if member_names is None else member_names
    if not isinstance(names, dict):
        raise ValueError('항목 ID별 파일명을 확인하세요.')
    items = [i for i in doc['items'] if i['status'] not in ('optional_excluded','not_applicable')]
    unknown = names.keys() - {item['id'] for item in items}
    if unknown:
        raise ValueError('선택할 수 없는 파일명 항목 ID: ' + ', '.join(sorted(unknown)))
    if names and pack['kind'] != 'zip':
        raise ValueError('직접 지정한 멤버 이름은 ZIP 생성에서 사용할 수 있습니다.')

    files = []
    seen = {}
    for item in items:
        if item['status'] != 'selected':
            raise ValueError('미해결 필수/선택 변경: ' + item['id'] + ' ' + item['status'])
        selection = item['selection']
        current = next(x for x in item['candidates'] if x['path'] == selection['path'])
        if current['unfavorable']:
            raise ValueError('부적합/미확인 후보: ' + selection['path'])
        req = item['requirement']
        declared = req.get('filename')
        if declared:
            if item['id'] in names and names[item['id']] != declared:
                raise MemberNameError(f'안내에 지정된 파일명 《{declared}》을 확인하세요.', item)
            name = rel(declared)
        else:
            rule = unresolved_name_rule(doc['upstream'], item['subject'])
            if rule:
                raise ValueError(f"{rule['line']}행 《{rule['quote']}》 · {item['subject']}의 파일명 규칙을 먼저 확인하세요.")
            name = names.get(item['id'])
            if not name:
                raise MemberNameError('제출 파일명이 비어 있습니다.', item)
            if (not isinstance(name,str) or name != name.strip() or name.startswith('.')
                    or '/' in name or re.search(r'[\x00-\x1f\x7f<>:"|?*\\]', name) or len(name.encode('utf-8')) > 255):
                raise MemberNameError('폴더 경로 없이 사용할 수 있는 파일 이름을 입력하세요.', item)

        fmt = current['format']
        if FORMAT_BY_SUFFIX.get(Path(name).suffix.lower()) != fmt or fmt not in req['formats']:
            suffixes = ' 또는 '.join(k for k, v in FORMAT_BY_SUFFIX.items() if v == fmt)
            raise MemberNameError(f'《{name}》의 확장자가 맞지 않습니다. 안내 형식 {"/".join(req["formats"])} · 선택한 원본 {fmt} · 사용할 확장자 {suffixes}.', item)
        directory = rel(req['submission_path'].rstrip('/')) if req.get('submission_path') else ''
        parts = [pack['prefix'], directory, name]
        member = rel('/'.join(part for part in parts if part))
        key = norm(member)
        for previous, (path, owner) in seen.items():
            if key == previous or key.startswith(previous + '/') or previous.startswith(key + '/'):
                raise MemberNameError(f'ZIP 경로 《{path}》와 《{member}》가 겹칩니다.', owner, item)
        seen[key] = (member, item)
        entry = {'requirement_id':item['id'], 'source':selection['path'], 'sha256':selection['sha256'],
                 'member':member, 'reason':selection['reason'], 'evidence':req['evidence']}
        if not declared:
            entry['member_name_source'] = 'user'
        files.append(entry)
    if not files:
        raise ValueError('파일 요구 없음: 빈 성공 금지')
    return files


def assess(state, packing_choices=None, member_names=None):
    doc,statehash=c.load_state(state);up=doc['upstream'];resolutions=condition_resolutions(doc)
    pack=packing(up,packing_choices);verify_requirements(up,resolutions)
    # Rescan a private in-memory copy; check/plan never persist Stage3 state.
    c.scan_files(doc);c.recompute(doc)
    files=selected_members(doc,pack,member_names)
    for f in files:
        fd=open_source(doc['binding']['root'],f['source'])
        try:
            before=os.fstat(fd);h=hashfd(fd);after=os.fstat(fd)
            if identity(before)!=identity(after) or h!=f['sha256']:raise ValueError('계획 중 원본 변경')
            f['identity']=identity(after)
        finally:os.close(fd)
    return {'state_path':str(c.absolute(state)),'state_sha256':statehash,'binding':doc['binding'],'source_sha256':up['source']['text_sha256'],'requirements_sha256':digest(up),'packing':pack,'files':files,'condition_resolutions':resolutions,'raw_upstream_status':up['status'],'notice_provenance':copy.deepcopy(up['source'].get('transcription',{'method':'text_source'})),'form_pending':doc['form_items'],'destinations':doc['destinations'],'submission_complete':False}

def destination(value,pack):
    p=c.absolute(value)
    if p.name.startswith('.') or p.name in ('','/'):raise ValueError('새 공개 이름의 목적지 필요')
    rel(p.name)
    if pack['kind']=='zip' and p.name!=pack['name']:raise ValueError('ZIP 목적지 이름이 안내와 다름')
    fd=c.directory(p.parent)
    try:
        if any(norm(x)==norm(p.name) for x in os.listdir(fd)):raise ValueError('기존/정규화 충돌 목적지 보존')
    finally:os.close(fd)
    return str(p)

def makeplan(state,out,packing_choices=None,member_names=None):
    d=assess(state,packing_choices,member_names)
    if member_names: d['member_names']=dict(member_names)
    if packing_choices: d['packing_choices']=dict(packing_choices)
    p=Path(c.absolute(out));root=Path(d['binding']['root'])
    if c.inside(p,root):raise ValueError('원본 루트 안 생성 금지')
    d['output']=destination(out,d['packing']);parentfd=c.directory(Path(d['output']).parent)
    try:
        info=os.fstat(parentfd);d['output_parent_identity']=[info.st_dev,info.st_ino]
    finally:os.close(parentfd)
    d['schema']='submission-bundle-plan-v1';d['status']='review_required';d['plan_sha256']=digest(d);return d

def verifyplan(plan):
    supplied=copy.deepcopy(plan);h=supplied.pop('plan_sha256',None)
    if h!=digest(supplied):raise ValueError('계획 내용/해시 불일치')
    return h

def atomic_noreplace(src,srcfd,dst,dstfd):
    import ctypes
    lib=ctypes.CDLL(None,use_errno=True)
    if sys.platform=='darwin':
        fn=lib.renameatx_np;fn.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint];code=fn(srcfd,os.fsencode(src),dstfd,os.fsencode(dst),4) # RENAME_EXCL
    elif hasattr(lib,'renameat2'):
        fn=lib.renameat2;fn.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint];code=fn(srcfd,os.fsencode(src),dstfd,os.fsencode(dst),1)
    else:raise ValueError('원자적 no-replace 미지원 플랫폼')
    if code:raise OSError(ctypes.get_errno(),'원자적 확정 실패: 기존 결과 보존')

def check_outputs(base,files):
    actual=sorted(str(p.relative_to(base)) for p in base.rglob('*') if p.is_file())
    if actual!=sorted(f['member'] for f in files):raise ValueError('임시 출력 exact 목록 불일치')
    for f in files:
        with (base/f['member']).open('rb') as stream:
            h=hashlib.file_digest(stream,'sha256').hexdigest()
        if h!=f['sha256']:raise ValueError('임시 출력 해시 불일치')

def build(plan,approval,fault=None):
    h=verifyplan(plan)
    if approval.get('schema')!='submission-bundle-approval-v1' or approval.get('plan_sha256')!=h or not approval.get('reviewer','').strip() or not approval.get('reason','').strip():raise ValueError('정확한 계획의 명시 검토 확인 필요')
    # Recreate plan from real current input before any result creation.
    current=makeplan(plan['state_path'],plan['output'],plan.get('packing_choices'),plan.get('member_names'))
    if current!=plan:raise ValueError('원문·요구사항·state·경로·파일 변경: 새 계획 승인 필요')
    target=Path(plan['output']);parent=c.directory(target.parent);temp='.submission-bundle-'+secrets.token_hex(12);tmp=target.parent/temp;committed=False;warnings=[]
    try:
        info=os.fstat(parent)
        if [info.st_dev,info.st_ino]!=plan['output_parent_identity']:raise ValueError('목적지 부모 변경: 재승인 필요')
        os.mkdir(temp,0o700,dir_fd=parent);tempfd=os.open(temp,c.FLAGS|os.O_DIRECTORY,dir_fd=parent)
        try:
            for index,f in enumerate(plan['files']):
                src=open_source(plan['binding']['root'],f['source'])
                try:
                    if identity(os.fstat(src))!=f['identity'] or hashfd(src)!=f['sha256']:raise ValueError('복사 직전 원본 변경')
                    path=tmp/f['member'];path.parent.mkdir(parents=True,exist_ok=True)
                    os.lseek(src,0,os.SEEK_SET);hcopy=hashlib.sha256()
                    with path.open('xb') as output:
                        for chunk in iter(lambda:os.read(src,1024*1024),b''):output.write(chunk);hcopy.update(chunk)
                        output.flush();os.fsync(output.fileno())
                    if hcopy.hexdigest()!=f['sha256'] or hashfd(src)!=f['sha256'] or identity(os.fstat(src))!=f['identity']:raise ValueError('복사 중/후 원본 해시 변경')
                finally:os.close(src)
                if fault=='after-first-file' and index==0:raise OSError('test fault: first copy failed')
            if fault=='corrupt-copy':(tmp/plan['files'][0]['member']).write_bytes(b'TEST CORRUPTION')
            check_outputs(tmp,plan['files'])
            if plan['packing']['kind']=='zip':
                archive=tmp/'.parcel-archive.zip'
                # Reserved internal name must never mask a requested member.
                if archive.exists():raise ValueError('임시 ZIP 이름 충돌')
                with zipfile.ZipFile(archive,'x',zipfile.ZIP_DEFLATED) as z:
                    for i,f in enumerate(plan['files']):
                        if fault=='zip-member-corrupt' and i==0:z.writestr(f['member'],b'TEST CORRUPTED ZIP MEMBER')
                        else:z.write(tmp/f['member'],f['member'])
                    if fault=='zip-extra-member':z.writestr('unexpected.txt',b'TEST EXTRA MEMBER')
                with zipfile.ZipFile(archive) as z:
                    if z.namelist()!=[f['member'] for f in plan['files']] or z.testzip() is not None:raise ValueError('ZIP exact 멤버/CRC 불일치')
                    for f in plan['files']:
                        with z.open(f['member']) as member:
                            hzip=hashlib.file_digest(member,'sha256').hexdigest()
                        if hzip!=f['sha256']:raise ValueError('ZIP 멤버 바이트 불일치')
                srcname='.parcel-archive.zip';srcparent=tempfd
            else:srcname=temp;srcparent=parent
            if fault=='before-finalize':raise OSError('test fault: finalization interrupted')
            # Check read-only state/source again immediately before finalization.
            if makeplan(plan['state_path'],plan['output'],plan.get('packing_choices'),plan.get('member_names'))!=plan:raise ValueError('확정 전 입력 변경')
            atomic_noreplace(srcname,srcparent,target.name,parent);committed=True
            try:os.fsync(parent)
            except OSError as e:warnings.append({'phase':'durability','error':str(e),'message':'결과는 이미 확정됨. 재시도 덮어쓰기 금지; 기존 결과 해시 확인 필요'})
        finally:
            try:os.close(tempfd)
            except OSError as e:
                if committed:warnings.append({'phase':'temporary_fd_close','error':str(e)})
                else:raise
    finally:
        try:os.close(parent)
        except OSError as e:
            if committed:warnings.append({'phase':'parent_fd_close','error':str(e)})
            else:raise
        try:
            if tmp.exists():shutil.rmtree(tmp)
        except OSError as e:
            if committed:warnings.append({'phase':'cleanup','error':str(e),'private_temp_path':str(tmp),'message':'완성 결과는 보존됨. 비공개 임시 자료 정리 필요'})
            else:raise
    return {'status':'files_ready_with_warnings' if warnings else 'files_ready_form_pending' if plan['form_pending'] else 'files_ready','files_ready':committed,'committed':committed,'warnings':warnings,'submission_complete':False,'output':str(target),'plan_sha256':plan['plan_sha256'],'files':plan['files'],'form_pending':plan['form_pending'],'report_location':'stdout; payload outside review report'}

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    a=sub.add_parser('review');a.add_argument('--state',required=True)
    for action in ('check','plan'):
        a=sub.add_parser(action);a.add_argument('--state',required=True)
        if action=='plan':a.add_argument('--output',required=True)
        a.add_argument('--zip-name',help='안내에서 빠진 ZIP 파일 이름')
        a.add_argument('--member-name',nargs=2,metavar=('REQ_ID','NAME'),action='append',
                       help='해당 항목의 ZIP 안 파일명. 여러 항목은 옵션을 반복하세요.')
        group=a.add_mutually_exclusive_group()
        group.add_argument('--zip-prefix',help='안내에서 빠진 ZIP 내부 경로')
        group.add_argument('--zip-root',action='store_const',const='.',dest='zip_prefix',help='ZIP 최상위에 배치')
    a=sub.add_parser('approve');a.add_argument('--plan',required=True);a.add_argument('--hash',required=True);a.add_argument('--reviewer',required=True);a.add_argument('--reason',required=True)
    a=sub.add_parser('build');a.add_argument('--plan',required=True);a.add_argument('--approval',required=True);a.add_argument('--test-fault',help=argparse.SUPPRESS,choices=['after-first-file','corrupt-copy','before-finalize','zip-extra-member','zip-member-corrupt'])
    args=p.parse_args()
    choices={key:value for key,attr in [('name','zip_name'),('prefix','zip_prefix')] if (value:=getattr(args,attr,None)) is not None}
    try:
        member_names = {}
        for rid, name in getattr(args, 'member_name', None) or []:
            if rid in member_names: raise ValueError('같은 항목의 파일명이 두 번 지정되었습니다: ' + rid)
            member_names[rid] = name
        if args.action=='review':
            doc,_=c.load_state(args.state);resolutions=condition_resolutions(doc);verify_requirements(doc['upstream'],resolutions,allow_unresolved=True);resolved={x['requirement_id'] for x in resolutions};out={'status':'read_only_review','raw_status':doc['upstream']['status'],'condition_resolutions':resolutions,'remaining_questions':[q for q in doc['upstream']['questions'] if not (q.get('code')=='condition' and q.get('requirement_id') in resolved)],'conflicts':doc['upstream']['conflicts'],'files_ready':False,'submission_complete':False}
        elif args.action=='check':out={'status':'check_passed','submission_complete':False,'diagnostic':assess(args.state,choices,member_names)}
        elif args.action=='plan':out=makeplan(args.state,args.output,choices,member_names)
        elif args.action=='approve':
            plan=readjson(args.plan);h=verifyplan(plan)
            if h!=args.hash or not args.reviewer.strip() or not args.reason.strip():raise ValueError('계획 해시·검토자·사유를 확인하세요')
            if makeplan(plan['state_path'],plan['output'],plan.get('packing_choices'),plan.get('member_names'))!=plan:raise ValueError('계획 이후 변경: 재승인 필요')
            out={'schema':'submission-bundle-approval-v1','plan_sha256':h,'reviewer':args.reviewer,'reason':args.reason,'confirmation':'원문·요구사항·선택·출력 계획 검토 확인; 실제 제출 승인 아님'}
        else:out=build(readjson(args.plan),readjson(args.approval),args.test_fault)
        print(json.dumps(out,ensure_ascii=False,indent=2));return 0
    except (OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile) as e:
        result={'status':'blocked','files_ready':False,'submission_complete':False,'error':str(e)}
        if isinstance(e,MemberNameError): result['name_fields']=e.fields
        print(json.dumps(result,ensure_ascii=False,indent=2));return 2
if __name__=='__main__':sys.exit(main())
