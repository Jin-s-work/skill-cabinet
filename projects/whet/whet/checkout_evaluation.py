"""Actual worktree changes and Git-authoritative original labels. No remote operations."""
import re
from pathlib import Path
from .integration import load,evaluate,write,signature,validate_index,baseline_required
from .improve_live import git

def inside(root,name):
 if not isinstance(name,str) or not name.strip():raise ValueError('empty project path')
 p=(root/name).resolve()
 if not p.is_relative_to(root):raise ValueError('project path outside checkout')
 return p

def changed_paths(root,base):
 if base=='EMPTY':tokens=git(root,'ls-files','-z').split(b'\0');changed={v.decode() for v in tokens if v}
 else:
  tokens=git(root,'diff','--name-status','-z','--find-renames',base,'--').split(b'\0');changed=set();i=0
  while i<len(tokens) and tokens[i]:
   status=tokens[i].decode();i+=1
   count=2 if status.startswith(('R','C')) else 1
   if not re.fullmatch(r'[AMDTUXB]|[RC][0-9]+',status) or i+count>len(tokens):raise ValueError('invalid Git change status')
   for value in tokens[i:i+count]:
    if not value:raise ValueError('missing Git change path')
    changed.add(value.decode())
   i+=count
 changed.update(v.decode() for v in git(root,'ls-files','--others','--exclude-standard','-z').split(b'\0') if v)
 return sorted(changed)

def evaluate_checkout(checkout,base,out,config_name='.whet-evaluation.json'):
 if checkout is None or not isinstance(base,str) or not base.strip() or out is None:raise ValueError('ci requires --checkout, nonempty --base and --out')
 root=Path(checkout).resolve()
 if Path(git(root,'rev-parse','--show-toplevel').decode().strip()).resolve()!=root:raise ValueError('checkout must be Git repository root')
 identity='EMPTY' if base=='EMPTY' else git(root,'rev-parse','--verify',base+'^{tree}').decode().strip()
 if identity!='EMPTY' and not re.fullmatch('[0-9a-f]{40,64}',identity):raise ValueError('invalid base tree')
 changed=changed_paths(root,identity)
 config_path=inside(root,config_name);config=load(config_path)
 if not isinstance(config,dict) or set(config)!={'schema','projects'} or type(config['schema']) is not int or config['schema']!=1 or not isinstance(config['projects'],list) or not config['projects']:raise ValueError('invalid .whet-evaluation.json')
 results=[];code=0;seen=set();plans=[]
 # Validate every declared input before no-relevant-changes or no-record states.
 for project in config['projects']:
  if not isinstance(project,dict) or set(project)!={'id','workspace','records'} or not all(isinstance(v,str) and v.strip() for v in project.values()):raise ValueError('invalid project mapping')
  if not re.fullmatch('[a-zA-Z0-9_-]{1,80}',project['id']) or project['id'] in seen:raise ValueError('invalid/duplicate project ID')
  seen.add(project['id']);workspace=inside(root,project['workspace']);records=inside(root,project['records']);signature(workspace)
  try:index=validate_index(load(records))
  except FileNotFoundError:index=None
  watched={records.relative_to(root).as_posix(),config_path.relative_to(root).as_posix()}
  if index is not None:
   for rec in index['records']:
    for ref in rec['files'].values():
     path=(records.parent/ref['path']).resolve()
     if not path.is_relative_to(root):raise ValueError('recording outside Git checkout cannot be watched')
     watched.add(path.relative_to(root).as_posix())
  prefix=workspace.relative_to(root).as_posix();prefix='' if prefix=='.' else prefix+'/'
  relevant=[n for n in changed if n in watched or n in (prefix+'cases.jsonl',prefix+'config.json',prefix+'policy-scope.json') or n.startswith(prefix+'skills/') and n.endswith('/SKILL.md')]
  plans.append((project,workspace,records,watched,relevant,prefix))
 for project,workspace,records,watched,relevant,prefix in plans:
  raw=None;origin=dict(kind='initial-adoption-no-independent-baseline',base_tree=identity)
  path=prefix+'cases.jsonl'
  if identity!='EMPTY':
   origin=dict(kind='base-case-path-missing',base_tree=identity,path=path)
   entry=git(root,'ls-tree','-z',identity,'--',path)
   if entry:
    if b' blob ' not in entry.split(b'\t',1)[0]:raise ValueError('base labels must be Git blob')
    raw=git(root,'show',identity+':'+path);origin=dict(kind='git-base-labels',base_tree=identity,path=path)
  if raw is None:
   result=baseline_required(workspace,origin)
   results.append(dict(result,project_id=project['id'],changed=sorted(set(relevant)),watched_files=sorted(watched)));code=1;continue
  if not relevant:
   results.append(dict(project_id=project['id'],state='no-relevant-changes',changed=[],watched_files=sorted(watched)));continue
  result=evaluate(workspace,records,Path(out)/project['id'],reference_raw=raw,reference_origin=origin)
  result=dict(result,project_id=project['id'],changed=sorted(set(relevant)),watched_files=sorted(watched))
  results.append(result);code=max(code,int(result.get('decision')=='hold'))
 result=dict(schema='whet.checkout-evaluation.v1',source='actual-local-git-worktree',base_tree=identity,changed_files=changed,projects=results,state='completed',provider_calls=0)
 write(Path(out)/'checkout.json',result)
 return result,code
