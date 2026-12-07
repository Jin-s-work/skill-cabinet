"""Offline synthetic approval laboratory. No real approval or sealed-data loader."""
from contextlib import closing
import datetime as dt
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sqlite3
import uuid
from dataclasses import replace
from decimal import Decimal
from .catalog import read_catalog

class CleanupRejected(ValueError):
 pass

ROOT=Path(__file__).resolve().parents[1]
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def obj(kind,data):return hashlib.sha1(kind.encode()+b' '+str(len(data)).encode()+b'\0'+data).hexdigest()
def tree(path):
 entries=[]
 for p in sorted(path.iterdir()):
  s=p.lstat()
  if p.is_symlink() or s.st_nlink>1 and p.is_file():raise ValueError()
  if p.is_dir():mode='40000';h=tree(p)[0]
  elif p.is_file():mode='100755' if s.st_mode&0o111 else '100644';h=obj('blob',p.read_bytes())
  else:raise ValueError()
  entries.append((p.name,mode,h,stat.S_IMODE(s.st_mode)))
 raw=b''.join(m.encode()+b' '+n.encode()+b'\0'+bytes.fromhex(h) for n,m,h,_ in sorted(entries,key=lambda e:e[0]+('/' if e[1]=='40000' else '')))
 return obj('tree',raw),entries
def snapshot(path):
 tree(path)
 return {str(p.relative_to(path)):{'mode':stat.S_IMODE(p.stat().st_mode),'hash':hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None} for p in sorted(path.rglob('*'))}
def commit(path):
 h=tree(path)[0]
 return obj('commit',f'tree {h}\nauthor Synthetic <test@invalid> 0 +0000\ncommitter Synthetic <test@invalid> 0 +0000\n\nSynthetic baseline\n'.encode())
def unique_object(pairs):
 result={}
 for k,v in pairs:
  if k in result:raise ValueError()
  result[k]=v
 return result
def read(p):return json.loads(p.read_text(),object_pairs_hook=unique_object)
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
def description_parts(p):
 read_catalog(p.parent)
 text=p.read_text(); lines=text.splitlines(keepends=True)
 if lines[0].strip()!='---':raise ValueError()
 end=next(i for i in range(1,len(lines)) if lines[i].strip()=='---')
 ids=[i for i in range(1,end) if lines[i].startswith('description: ')]
 if len(ids)!=1:raise ValueError()
 i=ids[0]
 if i+1<end and lines[i+1].startswith((' ','\t')):raise ValueError()
 return ''.join(lines[:i]),lines[i],''.join(lines[i+1:])
def binding(lab):
 baseline=lab/'baseline';b=snapshot(baseline)
 if commit(baseline)!=read(lab/'baseline.json')['commit'] or b!=read(lab/'baseline.json')['snapshot']:raise ValueError()
 candidates=sorted(p for p in lab.iterdir() if p.name.startswith('candidate'))
 if not 1<=len(candidates)<=2:raise ValueError()
 hashes=[];diffs=[]
 target='doc-summary/SKILL.md'
 for c in candidates:
  s=snapshot(c)
  if s.keys()!=b.keys():raise ValueError()
  if [k for k in s if s[k]!=b[k]]!=[target]:raise ValueError()
  if s[target]['mode']!=b[target]['mode']:raise ValueError()
  old=description_parts(baseline/target);new=description_parts(c/target)
  if old[0]!=new[0] or old[2]!=new[2] or old[1]==new[1]:raise ValueError()
  hashes.append(digest(s));diffs.append(''.join(difflib.unified_diff([old[1]],[new[1]],fromfile='baseline description',tofile='candidate description')))
 settings={'router':hashlib.sha256((ROOT/'whet/fixtures.py').read_bytes()).hexdigest(),'cases':hashlib.sha256((ROOT/'data/dev-seed.v3.ko.jsonl').read_bytes()).hexdigest(),'evaluation':hashlib.sha256((ROOT/'whet/evaluation.py').read_bytes()).hexdigest(),'router_adapter':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'rounds':[1]}
 return {'commit':commit(baseline),'tree':tree(baseline)[0],'candidates':hashes,'settings':settings},diffs

POLICY_VERSION='maintenance-execution-v3'
POLICY_SPEC=dict(version=POLICY_VERSION,window_days=30,min_completed=20,min_success_rate='0.9',unknown_cost_keep='hold',protected_zero='keep',cost_test='strictly-greater')
POLICY_FINGERPRINT=digest(POLICY_SPEC)

def classify(e):
 if type(e) is not dict or not {'registered','start','end','collection_ok','protected','calls','successes','cost','cap'}<=e.keys():raise ValueError('missing classify fields')
 def date(k):
  if type(e[k]) is not str:raise ValueError('invalid date field')
  return dt.date.fromisoformat(e[k])
 end=date('end');start=date('start');registered=date('registered')
 from .evidence_contract import not_future,synthetic_fields,analysis_clock,public_scope,snapshot_identity,skill_identity
 not_future(str(end)+'T00:00:00Z')
 origin=synthetic_fields(e)
 clock=analysis_clock(e.get('analysis_clock'))
 if str(end)+'T00:00:00Z'>clock['value']:raise ValueError('future period for reference clock')
 if type(e.get('as_of','2026-11-18')) is not str or end!=dt.date.fromisoformat(e.get('as_of','2026-11-18')) or end-start!=dt.timedelta(days=30) or registered>end:raise ValueError()
 for k in ['collection_ok','protected']:
  if type(e[k])!=bool:raise ValueError()
 n=e['calls'];s=e['successes']
 if type(n)!=int or type(s)!=int or not 0<=s<=n:raise ValueError()
 if n>0 and origin['event_origins']==[]:raise ValueError('calls require origin evidence')
 from .evidence_contract import money
 cap=money(e['cap']);cost=None if e['cost'] is None else money(e['cost'])
 if not e['collection_ok'] or 0<n<20:decision='유보'
 elif n==0 and (end-registered).days<30:decision='유보'
 elif n==0:decision='유지' if e['protected'] else '비활성 후보'
 elif Decimal(s)/n<Decimal('.9') or cost is not None and cost>cap:decision='개선'
 else:decision='유지'
 if cost is None and n>0 and decision=='유지':decision='유보'
 if 'policy_version' in e and e['policy_version']!=POLICY_VERSION:raise ValueError('policy version mismatch')
 if 'policy_fingerprint' in e and e['policy_fingerprint']!=POLICY_FINGERPRINT:raise ValueError('policy fingerprint mismatch')
 trace=dict(snapshot_id=snapshot_identity(e.get('snapshot_id')),scope=public_scope(e.get('scope')),policy_version=POLICY_VERSION,policy_fingerprint=POLICY_FINGERPRINT)
 trace.update(skill_identity(e))
 trace.update(origin)
 trace['analysis_clock']=clock
 identity={k:v for k,v in trace.items() if k!='analysis_clock'}
 identity['clock_basis']=clock['clock_basis'];identity['clock_injected']=clock['injected']
 trace['decision_id']=digest(dict(identity,start=str(start),end=str(end),as_of=str(end),decision=decision,registered=e['registered'],protected=e['protected'],cap=str(cap),calls=n,successes=s,cost=str(cost) if cost is not None else None,collection_ok=e['collection_ok']))
 trace['reason_codes']=['cost-unestimated'] if cost is None and n>0 and decision=='유보' else []
 return dict(trace,**{'decision':decision,'period':[str(start),str(end)],'registered':str(registered),'collection_ok':e['collection_ok'],'protected':e['protected'],'calls':n,'success_rate':str(Decimal(s)/n) if n else '—','cost':str(cost) if cost is not None else '미산정','agreed_cap':str(cap),'reason':'PRD §4 · 합성 근거 · 실행 성공률(선택 정확도 아님)'})

# The ledger lives outside individual labs; deleting/reinitializing a lab cannot reset it.
def ledger(fixture, consume=None, owner=None):
 if set(fixture)!={'id','content'} or not all(isinstance(v,str) and v for v in fixture.values()):raise ValueError()
 h=digest(fixture['content'])
 if consume:owner=consume[0]
 path=ROOT/'.tmp/synthetic-consumption.sqlite'
 if path.is_symlink() or any(Path(str(path)+s).is_symlink() for s in ['-wal','-shm','-journal']):raise ValueError()
 if path.parent.is_symlink():raise ValueError()
 path.parent.mkdir(parents=True,exist_ok=True)
 with closing(sqlite3.connect(path,timeout=20)) as db, db:
  db.execute('CREATE TABLE IF NOT EXISTS consumed (id TEXT PRIMARY KEY, content TEXT UNIQUE, experiment TEXT UNIQUE, candidate TEXT)')
  db.execute('CREATE UNIQUE INDEX IF NOT EXISTS consumed_experiment ON consumed(experiment)')
  db.execute('BEGIN IMMEDIATE')
  if db.execute('SELECT 1 FROM consumed WHERE id=? OR content=? OR experiment=?',(fixture['id'],h,owner)).fetchone():raise ValueError()
  if consume:
   db.execute('INSERT INTO consumed VALUES (?,?,?,?)',(fixture['id'],h,*consume))
  db.commit()
 return h

def ledger_check(fixture, owner):
 if set(fixture)!={'id','content'} or not all(isinstance(v,str) and v for v in fixture.values()):raise ValueError()
 path=ROOT/'.tmp/synthetic-consumption.sqlite'
 if path.is_symlink() or any(Path(str(path)+s).is_symlink() for s in ['-wal','-shm','-journal']):raise ValueError()
 if not path.exists():return
 db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
 try:
  if db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='consumed'").fetchone() and db.execute('SELECT 1 FROM consumed WHERE id=? OR content=? OR experiment=?',(fixture['id'],digest(fixture['content']),owner)).fetchone():raise ValueError()
 finally:db.close()

def active_registry(lab):
 r=read(lab/'registry.json')
 catalog=read_catalog(lab/'baseline')
 if set(r)!=set(catalog):raise ValueError()
 for k,v in r.items():
  if set(v)!={'active','version','protected'} or type(v['active'])!=bool or type(v['protected'])!=bool or not isinstance(v['version'],str) or not re.fullmatch(r'v[0-9]+',v['version']):raise ValueError()
 return r

def selected(r):return {k for k,v in r.items() if v['active']}

def strict_equal(left, right):
 pending=[(left,right)]
 while pending:
  a,b=pending.pop()
  if type(a) is not type(b):return False
  if isinstance(a,dict):
   if a.keys()!=b.keys():return False
   pending.extend((a[k],b[k]) for k in a)
  elif isinstance(a,list):
   if len(a)!=len(b):return False
   pending.extend(zip(a,b))
  elif a!=b:return False
 return True


def evaluate_candidates(lab, b, registry, diffs):
 """Read original inputs only; no receipt, revision, output or ledger writes."""
 from .cli import demo_inputs
 from .evaluation import compare,gate_reasons,NONE
 cat=read_catalog(lab/'baseline');rows=[];cards=[]
 names=sorted(p.name for p in lab.iterdir() if p.name.startswith('candidate'))
 for name,h,diff in zip(names,b['candidates'],diffs):
  desc=description_parts(lab/name/'doc-summary/SKILL.md')[1].strip()
  # Exact synthetic descriptions, fixed independently of answers and sealed objects.
  scenario={'description: 합성 후보 문서 요약 선택 설명':'improved','description: 합성 후보 경쟁 선택 설명':'baseline'}.get(desc)
  if scenario is None:raise ValueError()
  cases,rounds,before,after=demo_inputs(cat,scenario)
  allowed=selected(registry)
  def route(run):
   return replace(run,rows=tuple(replace(row,selection=row.selection if row.selection in allowed else NONE) for row in run.rows))
  before=route(before);after=route(after)
  pairs=compare(cases,rounds,before,after,set(cat)|{NONE})
  entry={'name':name,'hash':h,'binding':digest({'inputs':b,'candidate':name,'hash':h}),'gate':gate_reasons(pairs),'scenario':scenario,'active_choices':sorted(allowed),'before':[r.selection for r in before.rows],'after':[r.selection for r in after.rows]}
  rows.append(entry);cards.append((name,pairs))
 return {'inputs':b,'candidates':rows,'mock':True},cards

def execute(args):
 lab=args.lab
 if '..' in lab.parts:raise ValueError()
 lab=lab.absolute()
 if not lab.is_relative_to(ROOT/'.tmp') or any(p.is_symlink() for p in [lab,*lab.parents]):raise ValueError()
 a=args.action
 if a=='init':
  if lab.exists():raise ValueError()
  lab.mkdir(parents=True)
  shutil.copytree(ROOT/'skills',lab/'baseline');shutil.copytree(ROOT/'skills',lab/'candidate1')
  p=lab/'candidate1/doc-summary/SKILL.md';parts=description_parts(p);p.write_text(parts[0]+'description: 합성 후보 문서 요약 선택 설명\n'+parts[2])
  write(lab/'baseline.json',{'commit':commit(lab/'baseline'),'snapshot':snapshot(lab/'baseline')})
  nonce=uuid.uuid4().hex
  write(lab/'experiment.json',{'nonce':nonce,'revision':0,'cleanup_revision':0,'as_of':'2026-11-18'})
  write(lab/'synthetic-set.json',{'id':'synthetic-'+nonce,'content':'synthetic isolated object '+nonce})
  write(lab/'registry.json',{k:{'active':True,'version':'v1','protected':False} for k in read_catalog(lab/'baseline')})
  write(lab/'evidence.json',dict(skill='doc-summary',version='v1',registered='2026-10-01',start='2026-10-19',end='2026-11-18',collection_ok=True,protected=False,calls=0,successes=0,cost=None,cap='1'))
  print('합성 실험 생성 · 실제 승인 UI 아님');return 0
 snapshot(lab)
 experiment=read(lab/'experiment.json');registry=active_registry(lab)
 if a in {'compare','approve','preview','seal'}:
  b,diffs=binding(lab)
  fixture=read(lab/'synthetic-set.json')
  b.update(nonce=experiment['nonce'],revision=experiment['revision'],registry=registry,synthetic_set=digest(fixture),receipt_id=experiment.get('receipt_id'))
  if a=='compare':
   ledger(fixture,owner=experiment['nonce'])
   experiment['revision']+=1;experiment['receipt_id']=uuid.uuid4().hex;write(lab/'experiment.json',experiment);b['revision']=experiment['revision'];b['receipt_id']=experiment['receipt_id']
   from .cli import show_card
   result,cards=evaluate_candidates(lab,b,registry,diffs)
   write(lab/'receipt.json',result)
   code=0
   for name,pairs in cards:
    print('합성 후보 '+name);code=max(code,show_card(pairs))
   return code
  receipt=read(lab/'receipt.json')
  expected_receipt,_=evaluate_candidates(lab,b,registry,diffs)
  if not strict_equal(receipt,expected_receipt):raise ValueError()
  ledger_check(fixture,experiment['nonce'])
  name=args.candidate;entry=next(e for e in expected_receipt['candidates'] if e['name']==name)
  if entry['gate']:raise ValueError()
  expected={'binding':entry['binding'],'nonce':experiment['nonce'],'revision':experiment['revision'],'candidate':name,'candidate_hash':entry['hash'],'inputs':b,'test_only':True}
  approval_path=lab/('approval.json' if name=='candidate1' else 'approval-candidate2.json')
  if a=='approve':
   ledger(fixture,owner=experiment['nonce'])
   if args.simulate!='TEST-ONLY' or (approval_path.exists() and read(approval_path)==expected):raise ValueError()
   write(approval_path,expected);print('테스트 전용 가상 승인 '+name);return 0
  if a=='seal':
   ledger(fixture,(experiment['nonce'],entry['hash']))
   print('합성 봉인 결과: pass · 실봉인 아님');return 0
  if not strict_equal(read(approval_path),expected):raise ValueError()
  print('로컬 draft PR preview · 합성 승인 시뮬레이션\n'+diffs[[e['name'] for e in receipt['candidates']].index(name)]+'\n근거: strict gate 통과 · 고정 Router 모의 결과');return 0
 if a=='select':print(json.dumps(sorted(selected(registry))));return 0
 evidence=read(lab/'evidence.json');skill=evidence['skill']
 if skill!='doc-summary' or skill not in registry or evidence['version']!=registry[skill]['version'] or evidence['protected']!=registry[skill]['protected']:raise ValueError()
 evidence['as_of']=experiment['as_of'];result=classify(evidence)
 if a=='classify':print(json.dumps(result,ensure_ascii=False));return 0
 def cleanup_key():return digest({'nonce':experiment['nonce'],'revision':experiment['cleanup_revision'],'registry':registry,'evidence':evidence})
 if a=='cleanup-approve':
  if args.simulate!='TEST-ONLY' or result['decision']!='비활성 후보' or registry[skill]['protected'] or not registry[skill]['active']:raise CleanupRejected('cleanup_policy_ineligible')
  experiment['cleanup_revision']+=1;write(lab/'experiment.json',experiment)
  write(lab/'cleanup-approval.json',{'binding':cleanup_key(),'test_only':True});print('테스트 전용 비활성 가상 승인');return 0
 if a=='disable':
  if not (lab/'cleanup-approval.json').exists():raise CleanupRejected('cleanup_approval_consumed' if (lab/'cleanup-used.json').exists() else 'cleanup_approval_missing')
  if read(lab/'cleanup-approval.json')!={'binding':cleanup_key(),'test_only':True} or result['decision']!='비활성 후보' or registry[skill]['protected'] or (lab/'rollback.json').exists():raise CleanupRejected('cleanup_approval_stale_or_ineligible')
  write(lab/'cleanup-used.json',read(lab/'cleanup-approval.json'))
  write(lab/'rollback.json',registry);registry[skill]['active']=False;write(lab/'registry.json',registry);(lab/'cleanup-approval.json').unlink();print('합성 registry 비활성');return 0
 if a=='rollback':
  original=read(lab/'rollback.json');expected=json.loads(json.dumps(original));expected[skill]['active']=False
  if registry!=expected:raise ValueError()
  write(lab/'registry.json',original);(lab/'rollback.json').unlink();experiment['cleanup_revision']+=1;write(lab/'experiment.json',experiment);print('원래 active/버전 복구');return 0
 raise ValueError()

def restore_registry(current, original, skill):
 """Shared rollback invariant: only the approved active flag may have changed."""
 expected=json.loads(json.dumps(original));expected[skill]['active']=False
 if current!=expected:raise CleanupRejected('cleanup_rollback_state_changed')
 return json.loads(json.dumps(original))

def cleanup_binding(payload):
 """Bind the entire caller-provided evidence/state contract, never a projection."""
 return digest(payload)


