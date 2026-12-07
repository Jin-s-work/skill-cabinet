"""Replay an export-bound evidence set; reject wrong source/export/case aliases."""
import argparse,json,sys
from pathlib import Path
R=Path(__file__).resolve().parents[1];sys.path.insert(0,str(R/'projects/whet'))
from whet.dashboard_refs import replay
p=argparse.ArgumentParser();p.add_argument('--index',type=Path,required=True);p.add_argument('--ref',required=True);p.add_argument('--skill',default='');p.add_argument('--date',default='');p.add_argument('--case',default='');p.add_argument('--view');a=p.parse_args()
try:print(json.dumps(replay(R,a.index,a.ref,a.skill,a.date,a.case,a.view),ensure_ascii=False))
except (OSError,ValueError,KeyError,TypeError,StopIteration):
 print(json.dumps(dict(state='local-reference-required',message='원자료·export 지문·근거집합별 ref/별칭과 지원 범위를 확인하세요.'),ensure_ascii=False),file=sys.stderr);raise SystemExit(2)
