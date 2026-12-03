#!/usr/bin/env python3
"""Stage 3 local diagnostics and explicit candidate choices. No copy/build/send."""
import argparse,copy,csv,ctypes,errno,hashlib,io,json,os,re,secrets,stat,subprocess,sys,unicodedata,zipfile
from pathlib import Path

FLAGS=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK

# Darwin Finder kIsInvisible complements BSD UF_HIDDEN and dot names.
# Metadata-only xattr queries happen before opening a candidate for content.
if sys.platform=='darwin':
    _libc=ctypes.CDLL(None,use_errno=True)
    _libc.getxattr.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_uint32,ctypes.c_int]
    _libc.fgetxattr.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_uint32,ctypes.c_int]
    _libc.getxattr.restype=_libc.fgetxattr.restype=ctypes.c_ssize_t

def hidden_reason(path,info,fd=None):
    if Path(path).name.startswith('.'):return 'dot_hidden'
    if getattr(info,'st_flags',0)&getattr(stat,'UF_HIDDEN',32768):return 'uf_hidden'
    if sys.platform=='darwin':
        buf=ctypes.create_string_buffer(32)
        if fd is None:n=_libc.getxattr(os.fsencode(path),b'com.apple.FinderInfo',buf,32,0,1) # XATTR_NOFOLLOW
        else:n=_libc.fgetxattr(fd,b'com.apple.FinderInfo',buf,32,0,0)
        if n<0:
            error=ctypes.get_errno()
            if error not in (getattr(errno,'ENOATTR',93),getattr(errno,'ENODATA',96)):
                raise OSError(error,'숨김 메타데이터 확인 불가',str(path))
        elif n:
            if n!=32:raise ValueError('FinderInfo 구조 미확인: '+str(path))
            if int.from_bytes(buf.raw[8:10],'big')&0x4000:return 'finder_invisible'
    return None

def absolute(value):
    p=Path(value)
    if '..' in p.parts:raise ValueError('경로 이탈(..) 금지')
    return Path(os.path.abspath(p))

def directory(path):
    p=absolute(path);fd=os.open('/',FLAGS|os.O_DIRECTORY)
    try:
        current=Path('/')
        for part in p.parts[1:]:
            current=current/part
            info=os.stat(part,dir_fd=fd,follow_symlinks=False)
            reason=hidden_reason(current,info)
            if reason:raise ValueError('숨김 루트/조상/경로 거부: '+str(current)+' ('+reason+')')
            nxt=os.open(part,FLAGS|os.O_DIRECTORY,dir_fd=fd)
            try:
                reason=hidden_reason(current,os.fstat(nxt),nxt)
                if reason:raise ValueError('숨김 디렉터리 거부: '+str(current))
            except BaseException:os.close(nxt);raise
            os.close(fd);fd=nxt
        return fd
    except BaseException:os.close(fd);raise

def read_regular(path):
    p=absolute(path);parent=directory(p.parent)
    try:
        info=os.stat(p.name,dir_fd=parent,follow_symlinks=False)
        if hidden_reason(p,info):raise ValueError('숨김 파일 거부: '+str(p))
        fd=os.open(p.name,FLAGS,dir_fd=parent)
    finally:os.close(parent)
    try:
        if hidden_reason(p,os.fstat(fd),fd):raise ValueError('숨김 파일 거부: '+str(p))
        if not stat.S_ISREG(os.fstat(fd).st_mode):raise ValueError('정규 파일만 허용')
        with os.fdopen(fd,'rb',closefd=False) as f:data=f.read()
        return data
    finally:os.close(fd)

def sha(data):return hashlib.sha256(data).hexdigest()
def relative(value):
    p=Path(value)
    if p.is_absolute() or '..' in p.parts or not p.parts or any(x.startswith('.') for x in p.parts):raise ValueError('공개 루트의 상대경로만 허용')
    return p.as_posix()
def path_key(path):return unicodedata.normalize('NFC',str(path)).casefold()
def inside(path,root):
    # Conservative aliases: may refuse an extra path on a case-sensitive volume,
    # never use a normalization comparison to authorize opening another file.
    a=Path(path_key(absolute(path)));b=Path(path_key(absolute(root)))
    return a==b or b in a.parents

def state_location(path,root):
    p=absolute(path)
    if p.name.startswith('.'):raise ValueError('숨김 상태 파일 이름 불허')
    if inside(p,root):raise ValueError('상태 파일은 스캔 루트 밖에 보관')
    parent=directory(p.parent)
    try:
        try:info=os.stat(p.name,dir_fd=parent,follow_symlinks=False)
        except FileNotFoundError:return p
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode) or hidden_reason(p,info):raise ValueError('상태 파일 종류/숨김 불허')
    finally:os.close(parent)
    return p


def state_write(path,doc,prior=None):
    p=state_location(path,Path(doc['binding']['root']))
    fd=directory(p.parent);tmp='.'+p.name+'.'+secrets.token_hex(8)
    try:
        if prior is None:
            if p.name in os.listdir(fd):raise ValueError('기존 상태 파일 보존: 새 상태 경로 필요')
        else:
            if sha(read_regular(p))!=prior:raise ValueError('동시 상태 변경: 재실행 필요')
        out=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
        with os.fdopen(out,'w') as f:json.dump(doc,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        if prior is None:
            # link is atomic and cannot replace an existing file.
            os.link(tmp,p.name,src_dir_fd=fd,dst_dir_fd=fd,follow_symlinks=False);os.unlink(tmp,dir_fd=fd)
        else:os.replace(tmp,p.name,src_dir_fd=fd,dst_dir_fd=fd)
    finally:
        try:os.unlink(tmp,dir_fd=fd)
        except FileNotFoundError:pass
        os.close(fd)

def valid_evidence(doc,r):
    try:
        assert r['evidence']
        for e in r['evidence']:
            units=doc['source']['units'];index=e['unit']
            assert type(index) is int and 0<=index<len(units)
            assert type(e['line']) is int and e['line']>=1
            assert e['page'] is None or (type(e['page']) is int and e['page']>=1)
            u=units[index]
            assert u['index']==index and isinstance(u['text'],str) and isinstance(e['quote'],str)
            assert e['quote'] and e['quote'] in u['text'] and u['line']==e['line'] and u['page']==e['page']
        return True
    except (KeyError,IndexError,TypeError,AssertionError):return False

def inspect_file(parent,name,rel,seen,fullpath):
    fd=os.open(name,FLAGS,dir_fd=parent)
    try:
        before=os.fstat(fd)
        if hidden_reason(fullpath,before,fd):raise ValueError('열기 직후 숨김 속성 변경')
        if not stat.S_ISREG(before.st_mode) or (before.st_dev,before.st_ino)!=(seen.st_dev,seen.st_ino):raise ValueError('스캔 도중 파일 종류/식별자 변경')
        h=hashlib.sha256()
        with os.fdopen(os.dup(fd),'rb') as f:
            header=f.read(32);h.update(header)
            for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
        os.lseek(fd,0,os.SEEK_SET);actual='UNKNOWN';cover='';title='';body='';parser_error=None;text_observation=None
        if header.startswith(b'%PDF-'):
            # Parser reads the already opened safe regular file through stdin.
            try:
                with os.fdopen(os.dup(fd),'rb') as f:
                    p=subprocess.run(['pdftotext','-layout','-','-'],stdin=f,capture_output=True,timeout=30)
            except FileNotFoundError:parser_error='parser_unavailable: pdftotext가 없습니다. 설치하지 말고 지원 환경에서 재검사하세요.';p=None
            if p is not None and p.returncode==0:
                actual='PDF';pages=p.stdout.decode('utf-8',errors='replace').split('\f');cover=pages[0].strip()[:4000];title=next((x.strip() for x in cover.splitlines() if x.strip()),'');body='\n'.join(pages[1:]).strip()[:4000]
            elif p is not None:parser_error='PDF 파서 실패'
        elif header.startswith(b'PK'):
            os.lseek(fd,0,os.SEEK_SET)
            try:
                with os.fdopen(os.dup(fd),'rb') as f,zipfile.ZipFile(f) as z:
                    names=z.namelist();actual='PPTX' if '[Content_Types].xml' in names and 'ppt/presentation.xml' in names else 'ZIP'
            except (ValueError,zipfile.BadZipFile):parser_error='ZIP 컨테이너 판독 불가'
        else:
            os.lseek(fd,0,os.SEEK_SET)
            # Complete incremental UTF-8 decoding; CSV consumes complete logical
            # records including quoted newlines. No arbitrary byte cutoff.
            ext=Path(name).suffix.lower()
            try:
                with os.fdopen(os.dup(fd),'rb') as raw,io.TextIOWrapper(raw,encoding='utf-8-sig',newline='') as text:
                    if ext=='.csv':
                        count=0;width=None;valid=True
                        for row in csv.reader(text,strict=True):
                            if width is None:width=len(row)
                            count+=1
                            if len(row)!=width or any('\x00' in cell for cell in row):valid=False
                        if count>=2 and width>1 and valid:actual='CSV'
                    else:
                        valid=True
                        for chunk in iter(lambda:text.read(65536),''):
                            if '\x00' in chunk:valid=False
                        if valid:actual={'.md':'MARKDOWN','.markdown':'MARKDOWN','.txt':'TXT'}.get(ext,'UNKNOWN')
                text_observation='complete_utf8'
            except (UnicodeError,csv.Error) as e:
                parser_error='텍스트/CSV 전체 판독 실패: '+type(e).__name__;text_observation='invalid_text_or_csv'
        after=os.fstat(fd)
        if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):raise ValueError('읽는 도중 파일 변경')
        ext=Path(name).suffix.lower();declared={'.pdf':'PDF','.pptx':'PPTX','.csv':'CSV','.md':'MARKDOWN','.markdown':'MARKDOWN','.txt':'TXT','.zip':'ZIP'}.get(ext,'UNKNOWN')
        return {'path':rel,'format':actual,'declared_format':declared,'format_matches_extension':actual==declared and actual!='UNKNOWN','format_verification':'local_parser' if actual=='PDF' else 'container_structure' if actual in ('PPTX','ZIP') else 'text_heuristic','bytes':before.st_size,'mtime_ns':before.st_mtime_ns,'sha256':h.hexdigest(),'cover':cover,'title':title,'body':body,'parser_error':parser_error,'text_observation':text_observation}
    finally:os.close(fd)

def scan_files(doc):
    root=Path(doc['binding']['root']);fd=directory(root);excluded=[];files=[]
    try:
        st=os.fstat(fd)
        if [st.st_dev,st.st_ino]!=doc['binding']['root_identity']:raise ValueError('루트가 교체됨')
        def walk(parent,prefix=''):
            for name in sorted(os.listdir(parent)):
                rel=prefix+name
                if name.startswith('.'):
                    excluded.append({'path':rel,'reason':'hidden'});continue
                if any(path_key(rel)==path_key(x) or path_key(rel).startswith(path_key(x)+'/') for x in doc['binding']['excluded_outputs']):excluded.append({'path':rel,'reason':'existing_output'});continue
                info=os.stat(name,dir_fd=parent,follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):excluded.append({'path':rel,'reason':'symlink'});continue
                try:reason=hidden_reason(root/rel,info)
                except (OSError,ValueError) as e:
                    excluded.append({'path':rel,'reason':'hidden_metadata_unconfirmed','error':str(e)});continue
                if reason:excluded.append({'path':rel,'reason':reason});continue
                if stat.S_ISDIR(info.st_mode):
                    child=os.open(name,FLAGS|os.O_DIRECTORY,dir_fd=parent)
                    try:
                        if hidden_reason(root/rel,os.fstat(child),child):excluded.append({'path':rel,'reason':'hidden_after_open'})
                        else:walk(child,rel+'/')
                    finally:os.close(child)
                elif stat.S_ISREG(info.st_mode):
                    try:files.append(inspect_file(parent,name,rel,info,root/rel))
                    except (OSError,ValueError,subprocess.SubprocessError) as e:excluded.append({'path':rel,'reason':'read_error','error':str(e)})
                else:excluded.append({'path':rel,'reason':'non_regular'})
        walk(fd)
    finally:os.close(fd)
    doc['files']=files;doc['excluded']=excluded;doc['diagnostics']=[{'code':'parser_unavailable' if str(f['parser_error']).startswith('parser_unavailable:') else 'parser_error','path':f['path'],'message':f['parser_error']} for f in files if f.get('parser_error')]
    doc['diagnostics'] += [{'code':'read_error','path':f['path'],'message':'파일 판독 실패: '+f.get('error','')} for f in excluded if f['reason']=='read_error']
    groups={}
    for f in files:groups.setdefault(f['sha256'],[]).append(f['path'])
    doc['aliases']=[{'sha256':k,'paths':v} for k,v in groups.items() if len(v)>1]
    names={}
    for f in files:names.setdefault(Path(f['path']).name,[]).append(f)
    doc['same_name_different_content']=[{'name':name,'paths':[x['path'] for x in fs]} for name,fs in names.items() if len({x['sha256'] for x in fs})>1]

def recompute(doc):
    upstream=doc['upstream'];previous={x['id']:x for x in doc.get('items',[])};items=[];forms=[]
    # The team name is evidence-derived, never inferred from filenames or newest mtime.
    match=re.search(r'대상\s*팀은\s*(.+?)(?:입니다|\n|\.)',upstream.get('source',{}).get('raw_text',''))
    target=match[1].strip() if match else None
    for r in upstream.get('requirements',[]):
        if r.get('kind')=='url':forms.append({'id':r['id'],'url':r.get('url'),'status':'form_pending','evidence':r.get('evidence',[])});continue
        old=previous.get(r['id'],{});selection=copy.deepcopy(old.get('selection'));item={'id':r['id'],'subject':r.get('subject'),'requirement':r,'selection':selection,'candidates':[],'status':'unsupported','issues':[]}
        supported=valid_evidence(upstream,r) and r.get('kind')=='file' and r.get('operator')=='SINGLE' and r.get('quantity_scope')=='total' and (r.get('quantity')==1 or (r.get('necessity')=='optional' and r.get('quantity') is None)) and r.get('formats') and all(x in ('PDF','CSV','MARKDOWN','TXT','PPTX','ZIP') for x in r['formats'])
        if not supported:item['issues'].append('수량/조건/AND/형식/원문 근거를 지원하지 않아 보류');items.append(item);continue
        if r.get('necessity')=='optional':
            item['status']='optional_excluded';items.append(item);continue
        if r.get('necessity')=='conditional':
            if r.get('condition') != '팀 프로젝트이면' or not re.match(r'^팀 프로젝트이면\s+(?:팀원\s*)?명단\s*CSV',r['evidence'][0]['quote'].strip(),re.I):item['issues'].append('미지원 조건');items.append(item);continue
            if doc['team']['mode']=='unknown':item['status']='condition_pending';items.append(item);continue
            if doc['team']['mode']=='individual':item['status']='not_applicable';items.append(item);continue
        elif r.get('necessity')!='required':item['issues'].append('미지원 필요성');items.append(item);continue
        for f in doc['files']:
            if f['format'] not in r['formats'] or not f['format_matches_extension']:continue
            candidate=copy.deepcopy(f);candidate['favorable']=['실제 형식과 확장자가 요구 형식에 일치'];candidate['unfavorable']=[]
            if target and f['format']=='PDF':
                team=re.search(r'\bTeam\s+([^\n]+)',f['cover'],re.I)
                if team and team[1].strip()==target:candidate['favorable'].append('표지 팀명 일치: '+target)
                elif team:candidate['unfavorable'].append('표지 팀명 불일치: '+team[1].strip())
                else:candidate['unfavorable'].append('표지 팀명 미확인')
            size=r.get('size')
            if size:
                if size.get('bytes') is None or size.get('comparison') not in ('min','max'):candidate['unfavorable'].append('크기 조건 미확인')
                else:
                    n=f['bytes'];b=size['bytes'];bad=(n>b or (n==b and size['exclusive'])) if size['comparison']=='max' else (n<b or (n==b and size['exclusive']))
                    if bad:candidate['unfavorable'].append('크기 조건 불일치')
                    else:candidate['favorable'].append('크기 조건 충족')
            item['candidates'].append(candidate)
        if selection:
            if selection.get('decision')=='none':
                reviewed=set(selection.get('reviewed_hashes',[]));new={c['sha256'] for c in item['candidates']}-reviewed
                item['status']='needs_reconfirm' if new else 'rejected_all'
                if new:item['issues'].append({'code':'new_candidates_unreviewed','message':'기존 거절 뒤 새 바이트 후보가 생겼습니다. 이전 거절 이유/이력은 유지하며 새 후보 확인이 필요합니다.'})
            else:
                current=next((f for f in item['candidates'] if f['path']==selection['path']),None)
                item['status']='selected' if current and current['sha256']==selection['sha256'] else 'needs_reconfirm'
        else:item['status']='needs_selection' if item['candidates'] else 'missing'
        if item['status'] in ('missing','needs_reconfirm'):
            item['issues'] += [copy.deepcopy(d) for d in doc.get('diagnostics',[]) if any(f['path']==d['path'] and f['declared_format'] in r['formats'] for f in doc['files'])]
        if item['status']=='missing':item['issues'].append({'code':'required_missing','search_root':doc['binding']['root'],'evidence':r['evidence']})
        items.append(item)
    doc['items']=items;doc['form_items']=forms;doc['destinations']=copy.deepcopy(upstream.get('destinations',[]));doc['approved']=False
    unresolved=any(x['status'] not in ('selected','optional_excluded','not_applicable') for x in items)
    doc['status']='blocked' if upstream.get('status')=='blocked' or upstream.get('questions') or upstream.get('conflicts') or unresolved or forms or doc.get('diagnostics') else 'diagnostic_only'
    doc['next_action']='원문 질문·후보 선택을 확인하세요. Stage3는 최종 승인·생성·접수 완료가 아닙니다.'

def load_state(path):
    raw=read_regular(path);doc=json.loads(raw)
    if doc.get('schema')!='submission-bundle-stage3-v1':raise ValueError('상태 스키마 불일치')
    state_location(path,Path(doc['binding']['root']))
    if sha(read_regular(doc['binding']['requirements_path']))!=doc['binding']['requirements_sha256']:raise ValueError('요구사항 변경: 새 상태로 다시 스캔')
    # Bind cached upstream, selections and file observations to an actual rescan.
    if sha(json.dumps(doc['upstream'],sort_keys=True,ensure_ascii=False).encode())!=doc['binding']['document_sha256']:raise ValueError('상태의 요구사항 바인딩 불일치')
    return doc,sha(raw)

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    a=sub.add_parser('scan');a.add_argument('--root',required=True);a.add_argument('--requirements',required=True);a.add_argument('--state',required=True);a.add_argument('--exclude-output',action='append',default=[])
    a=sub.add_parser('rescan');a.add_argument('--state',required=True)
    a=sub.add_parser('team');a.add_argument('--state',required=True);a.add_argument('--mode',required=True,choices=['unknown','individual','team']);a.add_argument('--reason',required=True)
    a=sub.add_parser('choose');a.add_argument('--state',required=True);a.add_argument('--id',required=True);g=a.add_mutually_exclusive_group(required=True);g.add_argument('--path');g.add_argument('--none',action='store_true');a.add_argument('--reason',required=True)
    args=p.parse_args()
    try:
        if args.action=='scan':
            root=absolute(args.root);state=absolute(args.state)
            state_location(state,root)
            rootfd=directory(root)
            try:info=os.fstat(rootfd)
            finally:os.close(rootfd)
            reqpath=absolute(args.requirements);raw=read_regular(reqpath);upstream=json.loads(raw)
            if not isinstance(upstream.get('requirements'),list) or not upstream['requirements']:raise ValueError('요구사항 없음/판독불가')
            ids=[r['id'] for r in upstream['requirements']]
            if len(set(ids))!=len(ids):raise ValueError('중복 요구사항 ID')
            doc={'schema':'submission-bundle-stage3-v1','binding':{'root':str(root),'root_identity':[info.st_dev,info.st_ino],'requirements_path':str(reqpath),'requirements_sha256':sha(raw),'document_sha256':sha(json.dumps(upstream,sort_keys=True,ensure_ascii=False).encode()),'excluded_outputs':[relative(x) for x in args.exclude_output]},'upstream':upstream,'team':{'mode':'unknown','reason':None},'items':[],'history':[]};prior=None
        else:doc,prior=load_state(args.state)
        scan_files(doc);recompute(doc)
        if args.action in ('team','choose'):
            if not args.reason.strip():raise ValueError('사용자 이유 필요')
            if args.action=='team':
                old=copy.deepcopy(doc['team']);doc['team']={'mode':args.mode,'reason':args.reason};doc['history'].append({'action':'team','old':old,'new':copy.deepcopy(doc['team'])})
            else:
                rows=[x for x in doc['items'] if x['id']==args.id]
                if len(rows)!=1:raise ValueError('알 수 없는 요구사항 ID')
                item=rows[0]
                if item['status'] in ('unsupported','not_applicable','condition_pending','optional_excluded'):raise ValueError('선택 전 요구사항/조건 확인 필요')
                old=copy.deepcopy(item['selection'])
                if args.none:selection={'decision':'none','reason':args.reason,'reviewed_hashes':sorted({f['sha256'] for f in item['candidates']})}
                else:
                    rel=relative(args.path);f=next((f for f in item['candidates'] if f['path']==rel),None)
                    if not f:
                        # Only filesystem identity can authorize a Unicode alias;
                        # normalization alone never selects a different inode.
                        options=[x for x in item['candidates'] if unicodedata.normalize('NFC',x['path'])==unicodedata.normalize('NFC',rel)]
                        parent=directory((Path(doc['binding']['root'])/rel).parent)
                        try:identity=os.stat(Path(rel).name,dir_fd=parent,follow_symlinks=False)
                        finally:os.close(parent)
                        if not stat.S_ISREG(identity.st_mode):raise ValueError('현재 후보 정규 파일만 허용')
                        matched=[x for x in options if os.path.samestat(identity,os.stat(Path(doc['binding']['root'])/x['path'],follow_symlinks=False))]
                        if len(matched)!=1:raise ValueError('현재 후보 별칭 미확인/모호성: 정확 경로 필요')
                        f=matched[0];rel=f['path']
                    selection={'decision':'file','path':rel,'sha256':f['sha256'],'reason':args.reason}
                item['selection']=selection;doc['history'].append({'action':'choose','id':args.id,'old':old,'new':copy.deepcopy(selection)})
            recompute(doc)
        state_write(args.state,doc,prior);print(json.dumps(doc,ensure_ascii=False,indent=2));return 0
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:
        print(json.dumps({'status':'blocked','approved':False,'error':str(e)},ensure_ascii=False,indent=2));return 2
if __name__=='__main__':sys.exit(main())
