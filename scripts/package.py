"""Inventory used to fingerprint this public distribution of Whet."""
from pathlib import Path, PurePosixPath
import json
import stat

R = Path(__file__).resolve().parents[1]
ALLOW = "DISTRIBUTION-ALLOWLIST.json"
REQUIRED = {"projects/whet/whet-skills", "scripts/package.py", "COMPONENTS.json", "SOURCE-INTAKE.json"}

def unique(pairs):
 d={}
 for k,v in pairs:
  if k in d:raise ValueError('duplicate allowlist object key')
  d[k]=v
 return d

def source_file(name):
 p=R/name
 for i in range(1,len(Path(name).parts)+1):
  if (R/Path(*Path(name).parts[:i])).is_symlink():raise ValueError('symlink allowed source rejected: '+name)
 try:mode=p.lstat().st_mode
 except FileNotFoundError:raise ValueError('missing allowed source: '+name) from None
 if not stat.S_ISREG(mode):raise ValueError('allowed source must be regular file: '+name)
 return p

def selection():
 f=source_file(ALLOW)
 try:d=json.loads(f.read_text(),object_pairs_hook=unique)
 except (json.JSONDecodeError,UnicodeError,RecursionError):raise ValueError('invalid distribution allowlist JSON') from None
 if type(d) is not dict or set(d)!={'schema','paths'} or type(d['schema']) is not int or d['schema']!=1 or type(d['paths']) is not list or not d['paths'] or any(type(v) is not str for v in d['paths']):raise ValueError('invalid distribution allowlist schema1')
 names=d['paths']
 if names!=sorted(set(names)):raise ValueError('allowlist paths must be sorted and unique')
 for name in names:
  path=PurePosixPath(name)
  if not name or '\x00' in name or '\\' in name or path.is_absolute() or '..' in path.parts or path.as_posix()!=name:raise ValueError('invalid relative POSIX allowlist path: '+name)
  if name in {ALLOW,'INSTALL-MANIFEST.json','PACKAGE-CHECK.json','step6/PRODUCT.json'}:raise ValueError('generated metadata cannot be a payload entry: '+name)
  if set(path.parts)&{'runtime','.tmp','__pycache__','.git','.aws','.codex','stage2-runs'} or any(v.startswith('.env') for v in path.parts) or path.suffix.lower() in {'.key','.pem','.p12','.pfx','.db','.sqlite','.sqlite3','.pyc'}:raise ValueError('forbidden distribution path: '+name)
 if not REQUIRED<=set(names):raise ValueError('required helper/document missing from allowlist: '+', '.join(sorted(REQUIRED-set(names))))
 return [(name,source_file(name)) for name in names]

