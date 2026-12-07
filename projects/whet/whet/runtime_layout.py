"""Create only declared local runtime directories at supported command entry points."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
DIRECTORIES=('projects/whet/.tmp','runtime','step6/evidence')
def ensure_runtime_layout(root=ROOT):
 root=Path(root).resolve()
 for name in DIRECTORIES:
  p=root/name
  if p.is_symlink():raise ValueError('runtime directory symlink: '+name)
  p.mkdir(parents=True,exist_ok=True)
  if not p.is_dir():raise ValueError('runtime directory unavailable: '+name)
 return {name:str(root/name) for name in DIRECTORIES}
