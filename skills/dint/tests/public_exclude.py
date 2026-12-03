"""Public artifact boundary. Emits locations and kinds, never matched private values."""
import sys
sys.dont_write_bytecode=True
import argparse,json,re
from pathlib import Path
P=Path(__file__).resolve().parents[1]
ROOT_NAMES=('Users','home','private','tmp','var','etc','opt','Volumes','root','Applications')
ABS=re.compile(r'(?<![\w])/(?:'+'|'.join(ROOT_NAMES)+r')/[^\s\"\'<>]+|\b[A-Za-z]:[\\/][^\s\"\'<>]+')
MAIL=re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b')
PHONE=re.compile(r'(?<![A-Za-z0-9])(?:\+82[- .]?)?(?:0?1[016789][- .]?\d{3,4}[- .]?\d{4}|0[2-6][0-9]?[- .]\d{3,4}[- .]\d{4})(?![A-Za-z0-9])')

def inspect_files(files):
    findings=[];unknown=[]
    def finding(path,kind,line=None):findings.append({'path':path,'kind':kind,**({'line':line} if line else {})})
    def walk(value,path):
        if isinstance(value,dict):
            if value.get('synthetic') is False:
                finding(path,'private packet excluded')
            for k,v in value.items():
                if k=='sample' and v is not None and (not isinstance(v,dict) or v.get('synthetic') is not True):finding(path,'non-synthetic embedded sample')
                walk(v,path)
        elif isinstance(value,list):
            for v in value:walk(v,path)
    for path,data in files.items():
        name=Path(path).name.lower()
        if re.fullmatch(r'voice-profile.*\.json',name):finding(path,'personal voice file excluded')
        try:text=data.decode('utf-8') if isinstance(data,bytes) else data
        except UnicodeError:unknown.append({'path':path,'kind':'undecodable artifact'});continue
        parsed=None
        if name.endswith('.json'):
            try:parsed=json.loads(text);walk(parsed,path)
            except ValueError:unknown.append({'path':path,'kind':'invalid JSON'})
        if name.startswith('sample'):
            synthetic=(isinstance(parsed,dict) and parsed.get('synthetic') is True) or (not name.endswith('.json') and bool(re.search(r'(?im)^(?:synthetic\s*:\s*true|합성 샘플)',text[:512])))
            if not synthetic:finding(path,'unmarked sample artifact')
        for n,line in enumerate(text.splitlines(),1):
            for kind,pattern in [('absolute path',ABS),('email address pattern',MAIL),('telephone pattern',PHONE)]:
                if pattern.search(line):finding(path,kind,n)
    return {'exit':1 if findings else 2 if unknown else 0,'findings':findings,'unknown':unknown}

def scan(root):
    files={};findings=[]
    if not root.is_dir():return {'exit':2,'unknown':['root is not a directory'],'findings':[]}
    for path in root.rglob('*'):
        if path.is_symlink():findings.append({'path':str(path.relative_to(root)),'kind':'symlink not inspected'});continue
        if path.is_file():files[str(path.relative_to(root))]=path.read_bytes()
    result=inspect_files(files)
    if findings:result['findings']+=findings;result['exit']=1
    if not files and not findings:result['exit']=2;result['unknown'].append('empty artifact tree')
    return result

def selftest():
    bad=0
    cases=[('unix-path',{'x.txt':'/'+'Users'+'/'+'writer'+'/draft.txt'},1),
      ('voice-file',{'voice-profile-private.json':'{}'},1),
      ('unmarked-sample',{'sample-user.txt':'사용자가 제공한 원문'},1),
      ('embedded-real-sample',{'x.json':json.dumps({'sample':{'text':'원문'}})},1),
      ('email',{'x.txt':'writer'+'@'+'company'+'.'+'com'},1),
      ('phone',{'x.txt':'010'+'-'+'4321'+'-'+'8765'},1),
      ('synthetic-sample',{'sample-synthetic.json':json.dumps({'synthetic':True,'text':'합성 문장'})},0),
      ('hash-text',{'x.txt':'a'+('010'+'4321'+'8765')+'f'*52},0),
      ('korean-phone',{'x.txt':'연락'+'010'+'4321'+'8765'},1),
      ('unreadable',{'x.bin':bytes([255,254])},2)]
    for label,files,expected in cases:
        r=inspect_files(files);print(label,'DG-13,DG-19,DG-23 TC-DG-017,TC-DG-022','exit',r['exit'],'expected',expected);bad+=r['exit']!=expected
    return int(bool(bad))
def main():
    p=argparse.ArgumentParser();p.add_argument('root',nargs='?',default=str(P));p.add_argument('--self-test',action='store_true');a=p.parse_args()
    if a.self_test:return selftest()
    try:r=scan(Path(a.root))
    except OSError as e:r={'exit':2,'unknown':[type(e).__name__],'findings':[]}
    print('DG-23 TC-DG-017,TC-DG-022',json.dumps(r,ensure_ascii=False,indent=2));return r['exit']
if __name__=='__main__':raise SystemExit(main())
