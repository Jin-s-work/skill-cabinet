"""Exact read-only original-source audit, separate from portable execution identity."""
from pathlib import Path,PurePosixPath
import hashlib,json,stat
from .file_identity import git_mode,git_mode_from_posix

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def mode(value):return int(value,8) if isinstance(value,str) else value
def posix_mode(path):return stat.S_IMODE(Path(path).stat().st_mode)
def verify_original(root,manifest,expected_sha256,expected_mode):
 root=Path(root).resolve();p=root/manifest
 if p.is_symlink() or not p.is_file():raise ValueError('original frozen manifest must be regular')
 if sha(p)!=expected_sha256:raise ValueError('original frozen SHA mismatch')
 if posix_mode(p)!=mode(expected_mode):raise ValueError('original frozen mode mismatch')
 d=json.loads(p.read_text());values=d['files'];top_modes=d.get('modes',{});rows=values if isinstance(values,list) else [dict(path=k,**(v if isinstance(v,dict) else {'sha256':v})) for k,v in values.items()];checked=[]
 for row in rows:
  name=row['path'];relative=PurePosixPath(name)
  if not isinstance(name,str) or relative.is_absolute() or '..' in relative.parts or relative.as_posix()!=name:raise ValueError('invalid original source reference')
  f=root/name
  if f.suffix.lower() in {'.key','.pem','.p12','.pfx'}:raise ValueError('key entry not accessed')
  if f.is_symlink() or not f.resolve().is_relative_to(root) or not f.is_file():raise ValueError('original source unavailable: '+name)
  actual=sha(f);actual_mode=posix_mode(f);expected_file_mode=row.get('mode',top_modes.get(name))
  if actual!=row['sha256']:raise ValueError('original source SHA mismatch: '+name)
  if expected_file_mode is not None and actual_mode!=mode(expected_file_mode):raise ValueError('original source mode mismatch: '+name)
  checked.append(dict(path=name,sha256=actual,actual_mode=oct(actual_mode),expected_mode=expected_file_mode,mode_attested=expected_file_mode is not None))
 return dict(status='verified',source_root=str(root),manifest=manifest,manifest_sha256=expected_sha256,manifest_mode=oct(mode(expected_mode)),checked_files=len(checked),mode_attested_files=sum(v['mode_attested'] for v in checked),files=checked,scope='exact original SHA and full POSIX modes where attested; no source modification')

def verify_component_copy(path,row,intake):
 if intake.get('status')!='verified' or intake.get('manifest_sha256')!=row['sha256'] or mode(intake['manifest_mode'])!=mode(row['mode']):raise ValueError('original intake pin mismatch')
 expected=git_mode_from_posix(mode(row['mode']))
 if row.get('execution_git_mode')!=expected:raise ValueError('component executable contract mismatch')
 if sha(path)!=row['sha256']:raise ValueError('component source manifest SHA mismatch')
 if git_mode(path)!=expected:raise ValueError('component executable mode mismatch')
 return dict(sha256=row['sha256'],git_mode=expected)
