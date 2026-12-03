#!/usr/bin/env python3
"""Reviewed Stage4 plans and explicit atomic builds for a restricted synthetic route."""
import argparse,copy,ctypes,hashlib,json,os,re,secrets,shutil,stat,sys,unicodedata,zipfile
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
    if not allow_unresolved and (remaining or up.get('conflicts') or up.get('status') not in ('draft','blocked') or (up.get('status')=='blocked' and not up.get('questions'))):raise ValueError('상위 보류/미해결 요구사항: 생성 금지')

def packing(up):
    # Intentionally narrow supported packaging grammar, always tied to exact source evidence.
    directives=[]
    for u in up['source']['units']:
        if re.match(r'^꾸러미\s*:',u['text']):
            s=u['text'].strip();m=re.fullmatch(r'꾸러미: ZIP ([^\s;]+); 내부경로: ([^\s]+)',s)
            if m:
                name=rel(m[1]);prefix=rel(m[2].rstrip('/'))
                if '/' in name or not name.lower().endswith('.zip'):raise ValueError('ZIP 이름 미지원')
                directives.append({'kind':'zip','name':name,'prefix':prefix,'evidence':c.evidence(u) if hasattr(c,'evidence') else {'line':u['line'],'page':u['page'],'unit':u['index'],'quote':u['text']}})
            elif s=='꾸러미: FOLDER':directives.append({'kind':'folder','prefix':'','evidence':{'line':u['line'],'page':u['page'],'unit':u['index'],'quote':u['text']}})
            else:raise ValueError('꾸러미 안내 형식 미지원: 사람 확인 필요')
    for u in up['source']['units']:
        ignored=any(x.get('evidence',{}).get('unit')==u['index'] and '제출' in x.get('evidence',{}).get('quote','') for x in up.get('ignored',[]))
        if not ignored and re.search(r'제출\s*폴더\s*바로\s*아래에\s*둡니다(?:\.|$)',u['text']):
            directives.append({'kind':'folder','prefix':'','evidence':{'line':u['line'],'page':u['page'],'unit':u['index'],'quote':u['text']},'interpretation':'explicit_flat_submission_folder'})
    if len(directives)!=1:raise ValueError('명시적 단일 꾸러미 규정이 필요합니다. 기본값을 추측하지 않습니다.')
    return directives[0]

def assess(state):
    doc,statehash=c.load_state(state);up=doc['upstream'];resolutions=condition_resolutions(doc);verify_requirements(up,resolutions)
    # Rescan a private in-memory copy; check/plan never persist Stage3 state.
    c.scan_files(doc);c.recompute(doc)
    files=[];seen=set();pack=packing(up)
    for item in doc['items']:
        if item['status'] in ('optional_excluded','not_applicable'):continue
        if item['status']!='selected':raise ValueError('미해결 필수/선택 변경: '+item['id']+' '+item['status'])
        selection=item['selection'];current=next(x for x in item['candidates'] if x['path']==selection['path'])
        if current['unfavorable']:raise ValueError('부적합/미확인 후보: '+selection['path'])
        req=item['requirement'];name=rel(req.get('filename') or '')
        output_format={'.pdf':'PDF','.pptx':'PPTX','.csv':'CSV','.txt':'TXT','.zip':'ZIP','.md':'MARKDOWN','.markdown':'MARKDOWN'}.get(Path(name).suffix.lower())
        if output_format!=current['format'] or output_format not in req['formats']:raise ValueError('출력 멤버 확장자와 원본/요구 형식 불일치: '+name)
        if req.get('submission_path'):name=rel(req['submission_path'].rstrip('/'))+'/'+name
        member=rel((pack['prefix']+'/' if pack['prefix'] else '')+name)
        key=norm(member)
        if key in seen or any(key.startswith(x+'/') or x.startswith(key+'/') for x in seen):raise ValueError('출력 이름 충돌(NFC/NFD·대소문자·파일/폴더)')
        seen.add(key);fd=open_source(doc['binding']['root'],selection['path'])
        try:
            before=os.fstat(fd);h=hashfd(fd);after=os.fstat(fd)
            if identity(before)!=identity(after) or h!=selection['sha256']:raise ValueError('계획 중 원본 변경')
            files.append({'requirement_id':item['id'],'source':selection['path'],'sha256':h,'identity':identity(after),'member':member,'reason':selection['reason'],'evidence':req['evidence']})
        finally:os.close(fd)
    if not files:raise ValueError('파일 요구 없음: 빈 성공 금지')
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

def makeplan(state,out):
    d=assess(state);p=Path(c.absolute(out));root=Path(d['binding']['root'])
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
    current=makeplan(plan['state_path'],plan['output'])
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
                archive=tmp/'__archive__.zip'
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
                srcname='__archive__.zip';srcparent=tempfd
            else:srcname=temp;srcparent=parent
            if fault=='before-finalize':raise OSError('test fault: finalization interrupted')
            # Check read-only state/source again immediately before finalization.
            if makeplan(plan['state_path'],plan['output'])!=plan:raise ValueError('확정 전 입력 변경')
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
    a=sub.add_parser('check');a.add_argument('--state',required=True)
    a=sub.add_parser('plan');a.add_argument('--state',required=True);a.add_argument('--output',required=True)
    a=sub.add_parser('approve');a.add_argument('--plan',required=True);a.add_argument('--hash',required=True);a.add_argument('--reviewer',required=True);a.add_argument('--reason',required=True)
    a=sub.add_parser('build');a.add_argument('--plan',required=True);a.add_argument('--approval',required=True);a.add_argument('--test-fault',help=argparse.SUPPRESS,choices=['after-first-file','corrupt-copy','before-finalize','zip-extra-member','zip-member-corrupt'])
    args=p.parse_args()
    try:
        if args.action=='review':
            doc,_=c.load_state(args.state);resolutions=condition_resolutions(doc);verify_requirements(doc['upstream'],resolutions,allow_unresolved=True);resolved={x['requirement_id'] for x in resolutions};out={'status':'read_only_review','raw_status':doc['upstream']['status'],'condition_resolutions':resolutions,'remaining_questions':[q for q in doc['upstream']['questions'] if not (q.get('code')=='condition' and q.get('requirement_id') in resolved)],'conflicts':doc['upstream']['conflicts'],'files_ready':False,'submission_complete':False}
        elif args.action=='check':out={'status':'check_passed','submission_complete':False,'diagnostic':assess(args.state)}
        elif args.action=='plan':out=makeplan(args.state,args.output)
        elif args.action=='approve':
            plan=readjson(args.plan);h=verifyplan(plan)
            if h!=args.hash or not args.reviewer.strip() or not args.reason.strip():raise ValueError('계획 해시·검토자·사유를 확인하세요')
            if makeplan(plan['state_path'],plan['output'])!=plan:raise ValueError('계획 이후 변경: 재승인 필요')
            out={'schema':'submission-bundle-approval-v1','plan_sha256':h,'reviewer':args.reviewer,'reason':args.reason,'confirmation':'원문·요구사항·선택·출력 계획 검토 확인; 실제 제출 승인 아님'}
        else:out=build(readjson(args.plan),readjson(args.approval),args.test_fault)
        print(json.dumps(out,ensure_ascii=False,indent=2));return 0
    except (OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile) as e:
        print(json.dumps({'status':'blocked','files_ready':False,'submission_complete':False,'error':str(e)},ensure_ascii=False,indent=2));return 2
if __name__=='__main__':sys.exit(main())
