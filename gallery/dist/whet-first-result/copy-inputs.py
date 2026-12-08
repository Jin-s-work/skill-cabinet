"""Explicit synthetic sample selection. New change only; never edit existing inputs."""
import argparse,json,sys,os,re
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--sample',choices=('strict','permissive'),required=True);p.add_argument('--project',type=Path,required=True);a=p.parse_args();S=Path(__file__).resolve().parent
try:
 root=a.project
 if root.is_symlink() or (root/'changes').is_symlink() or not (root/'project.json').is_file():raise ValueError()
 cfg=json.loads((root/'project.json').read_text());assert set(cfg['catalog'])=={'receipt-read','expense-register'}
 change=root/'changes/receipt';change.mkdir(exist_ok=False)
 for name,source in [('cases.csv','cases-'+a.sample+'.csv'),('before-meta.json','before-meta.json'),('after-meta.json','after-meta.json')]:
  with (change/name).open('xb') as f:f.write((S/source).read_bytes());f.flush();os.fsync(f.fileno())
 print('선택한 합성 입력을 새 receipt 변경에 복사했습니다. 빈 first 양식과 기존 파일은 변경하지 않았습니다.')
except (OSError,ValueError,KeyError,AssertionError):
 print('샘플 복사 거절 · 새 프로젝트/없는 receipt 변경만 사용하세요. 기존 파일은 덮어쓰지 않습니다.',file=sys.stderr);raise SystemExit(2)
