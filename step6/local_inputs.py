"""Mutating diagnostics are native-bundle only; relocation export/replay remain separate."""
import json,sys
from pathlib import Path

def native_manifest(root,manifest):
 root=Path(root).resolve();manifest=Path(manifest).resolve()
 try:
  if not manifest.is_relative_to(root):raise ValueError('foreign manifest')
  spec=json.loads(manifest.read_text())
  if Path(spec['bundle_root']).resolve()!=root:raise ValueError('relocated bundle')
 except (OSError,KeyError,TypeError,ValueError):
  print(json.dumps(dict(state='unsupported-relocated-diagnostics',message='check_domain/verify는 이 설치에서 새로 생성한 원자료만 지원합니다. 이동 자료는 dashboard export/replay로 확인하거나 새 reproduce를 실행하세요.'),ensure_ascii=False),file=sys.stderr)
  raise SystemExit(2)
 return spec
