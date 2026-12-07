"""Local test boundary: real Git tree operations allowed; commit/push/aliases denied before exec."""
import json,os,shlex,sys
from pathlib import Path
ALLOWED={'init','add','write-tree','checkout-index','diff','ls-files','rev-parse','ls-tree','show','update-index','mv','status','cat-file','--version'}
SAFE_CONFIG={'core.fsmonitor','core.hooksPath','core.attributesFile','core.fileMode','core.filemode','protocol.file.allow'}
def record(argv,allowed,layer):
 path=os.environ.get('WHET_NO_COMMIT_LOG')
 if path:
  data=(json.dumps(dict(pid=os.getpid(),argv=list(map(str,argv)),allowed=allowed,layer=layer,backend_exec=allowed),ensure_ascii=False)+'\n').encode();fd=os.open(path,os.O_WRONLY|os.O_APPEND|os.O_CREAT,0o600)
  try:os.write(fd,data)
  finally:os.close(fd)
def git_allowed(words):
 words=list(map(str,words));i=0
 while i<len(words):
  value=words[i]
  if value in {'-C','--git-dir','--work-tree'}:i+=2;continue
  if value=='-c':
   if i+1>=len(words) or words[i+1].split('=',1)[0] not in SAFE_CONFIG:return False
   i+=2;continue
  if value=='--no-optional-locks':i+=1;continue
  if value.startswith(('--git-dir=','--work-tree=')):i+=1;continue
  return value in ALLOWED
 return False
def allowed_shell(command):
 # Only the shipped actual-checkout workflow is used by the existing shell regression.
 root=Path(__file__).resolve().parents[2];text=(root/'.github/workflows/offline.yml').read_text();block=text.split('        run: |\n',1)[1].split('  fixture-regression:',1)[0];expected='\n'.join(line[10:] for line in block.splitlines() if line.startswith('          '))
 return command==expected
def audit(event,args):
 if event in {'os.system','os.posix_spawn','os.posix_spawnp'}:raise RuntimeError('no-commit process boundary: use audited subprocess')
 if event not in {'subprocess.Popen','os.exec'}:return
 executable,argv=args[:2]
 if not isinstance(argv,(list,tuple)) or not argv:raise RuntimeError('no-commit unstructured subprocess denied')
 name=Path(os.fsdecode(executable)).name
 if name=='git':
  ok=git_allowed(argv[1:]);record(argv,ok,'python-audit')
  if not ok:raise RuntimeError('no-commit Git command denied before exec')
 elif name in {'sh','bash','zsh','dash'}:
  ok=len(argv)==3 and argv[1]=='-c' and allowed_shell(argv[2]);record(argv,ok,'shell-audit')
  if not ok:raise RuntimeError('no-commit shell denied before exec')
def install():sys.addaudithook(audit)
