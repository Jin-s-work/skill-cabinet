"""Versioned synthetic-only maintenance laboratory; no transport adapters."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import math
import os
import sqlite3
import stat
import sys
import tempfile
import uuid
from pathlib import Path
from datetime import datetime, timezone, timedelta
from decimal import Decimal, DecimalException
from . import sandbox as s
from .execution import Ledger, digest
from .evaluation import Config, Row, Run, compare, gate_reasons, NONE, parse_label
from .telemetry import Store, ROOT

LAB_ROOT=ROOT/'.tmp/step5-labs'
POLICY_SPEC=dict(version='maintenance-s5-r7',base=s.POLICY_SPEC,related_requires_correct_replacement=True)
POLICY={'version':POLICY_SPEC['version'],'hash':digest(POLICY_SPEC)}

def local_path(path):
 p=Path(path).absolute()
 if '..' in p.parts or not p.is_relative_to(ROOT.parent.parent):raise ValueError('outside r7')
 for q in [p,*p.parents]:
  if q.is_symlink():raise ValueError('symlink')
 return p

def read_safe(path):
 p=local_path(path)
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 with os.fdopen(fd,'rb') as f:
  info=os.fstat(f.fileno())
  if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:raise ValueError('unsafe file')
  raw=f.read()
 try:
  data=json.loads(raw.decode('utf-8'),object_pairs_hook=s.unique_object,parse_constant=invalid_constant,parse_float=finite_float)
 except RecursionError:
  raise ValueError('JSON nesting exceeds parser limit') from None
 validate_json(data)
 return data,hashlib.sha256(raw).hexdigest()

def invalid_constant(value):
 raise ValueError('non-finite JSON number')

def finite_float(text):
 value=float(text)
 if not math.isfinite(value):raise ValueError('non-finite JSON number')
 return value

def validate_json(value):
 """Iterative validation covers overflow floats injected via APIs as well as parsed input."""
 pending=[value];seen=set()
 while pending:
  item=pending.pop();kind=type(item)
  if kind is float:
   if not math.isfinite(item):raise ValueError('non-finite JSON number')
  elif kind in (dict,list,tuple):
   if id(item) in seen:continue
   seen.add(id(item))
   if kind is dict:
    if any(type(k) is not str for k in item):raise ValueError('JSON object keys must be strings')
    pending.extend(item.values())
   else:pending.extend(item)
  elif item is not None and kind not in (str,int,bool):raise ValueError('unsupported JSON value')


def valid_cap(value):
 if type(value) is not str:raise ValueError('invalid cap type')
 try:amount=Decimal(value)
 except DecimalException:raise ValueError('invalid cap decimal') from None
 if not amount.is_finite() or amount<0:raise ValueError('invalid cap range')
 return amount

def active_registry(d):
 cat=d['catalog'];registry=d['registry']
 if not cat or set(cat)!=set(registry) or any(not isinstance(v,str) or not v for v in cat.values()):raise ValueError('catalog registry mismatch')
 for v in registry.values():
  if type(v['active']) is not bool:raise ValueError('active must be boolean')
 return {k for k,v in registry.items() if v['active']}

def cases_for(d):
 choices=set(d['catalog'])|{NONE}
 return {k:parse_label(dict(v,case_id=k,none_reason=v.get('none_reason')),choices)[1] for k,v in d['labels'].items()}

def observation(d,side):
 ref=d[side+'_file']
 if type(ref) is not dict:raise ValueError('selection reference must be object')
 data,h=read_safe(ref['path'])
 if type(data) is not dict:raise ValueError('selection JSON must be object')
 if ref['sha256']!=h:raise ValueError('selection file hash mismatch')
 active=active_registry(d)
 catalog={k:v for k,v in d['catalog'].items() if k in active and (side=='before' or k!=d['target'])}
 expected=dict(catalog_hash=digest(catalog),registry_hash=digest(d['registry']),labels_hash=digest(d['labels']),source='independent-fixed-synthetic',side=side)
 if any(data.get(k)!=v for k,v in expected.items()):raise ValueError('selection binding mismatch')
 if data.get('state')!='complete' or type(data.get('rows')) is not dict or set(data.get('rows',{}))!=set(d['labels']) or not isinstance(data.get('settings'),dict) or not data['settings']:raise ValueError('incomplete selection')
 choices=set(catalog)|{NONE}
 if any(v not in choices for v in data['rows'].values()):raise ValueError('inactive or removed selection')
 return data,h

def before_errors(d,skill):
 cases=cases_for(d);active_registry(d);obs,_=observation(d,'before')
 return [k for k,c in cases.items() if (skill in c.allowed and obs['rows'][k] not in c.allowed) or (obs['rows'][k]==skill and skill not in c.allowed)]

def impact(d):
 validate_json(d)
 active=active_registry(d);target=d['target'];cases=cases_for(d)
 if target not in active:raise ValueError('target inactive')
 if type(d.get('coverage_complete')) is not bool:raise ValueError('coverage_complete must be boolean')
 remaining=(active-{target})|{NONE}
 lost=[k for k,c in cases.items() if target in c.allowed and not c.allowed&remaining]
 related=[k for k,c in cases.items() if target in c.allowed]
 result=dict(decision='hold',reasons=[],unique_loss=lost,related=related,catalog_before=digest({k:v for k,v in d['catalog'].items() if k in active}),catalog_after=digest({k:v for k,v in d['catalog'].items() if k in active-{target}}),labels_hash=digest(d['labels']),source='independent-fixed-synthetic')
 # Preserve all independently known structural/coverage reasons, even with invalid evidence.
 if lost:result['reasons'].append('unique-function-loss')
 if not related:result['reasons'].append('no-related-samples')
 if not d['coverage_complete']:result['reasons'].append('collection-gap')
 supplied={}
 try:
  for side in ['before','after']:
   if side+'_file' in d:supplied[side]=observation(d,side)
 except (KeyError,ValueError,OSError,TypeError,AttributeError,UnicodeError) as exc:
  result['reasons'].append('incomplete-or-unbound-selection');result['detail']=str(exc);return result
 if len(supplied)==2 and not s.strict_equal(supplied['before'][0]['settings'],supplied['after'][0]['settings']):
  result['reasons'].append('settings-mismatch')
 reasons=result['reasons']
 if reasons:return result
 try:
  a,ah=supplied['before'];b,bh=supplied['after']
 except (KeyError,ValueError,OSError,TypeError) as exc:
  reasons.append('incomplete-or-unbound-selection');result['detail']=str(exc);return result
 if not s.strict_equal(a['settings'],b['settings']):reasons.append('settings-mismatch');return result
 if Path(d['before_file']['path']).resolve()==Path(d['after_file']['path']).resolve():reasons.append('independent-files-required');return result
 cfg=Config('fixed-synthetic','v1',a['settings'])
 pairs=compare(cases,(1,),Run(cfg,tuple(Row(k,1,v) for k,v in a['rows'].items())),Run(cfg,tuple(Row(k,1,v) for k,v in b['rows'].items())),set(d['catalog'])|{NONE})
 new=[p.case_id for p in pairs if p.category=='새 오답']
 forbidden=[k for k,c in cases.items() if a['rows'][k] in c.forbidden or b['rows'][k] in c.forbidden]
 if new:reasons.append('new-wrong')
 if forbidden:reasons.append('forbidden-before-or-after')
 if not any(b['rows'][k] in cases[k].allowed for k in related):reasons.append('no-correct-related-replacement')
 result.update(before_file_hash=ah,after_file_hash=bh,settings=a['settings'],new_wrong=new,forbidden=forbidden,description_strict=gate_reasons(pairs),before_correct=sum(a['rows'][k] in c.allowed for k,c in cases.items()),after_correct=sum(b['rows'][k] in c.allowed for k,c in cases.items()),pairs=[dict(case_id=p.case_id,category=p.category,before=p.before,after=p.after) for p in pairs])
 if not reasons:result['decision']='measured-no-loss'
 return result

def lab_directory(d):
 if d.get('test_only') is not True:raise ValueError('test only')
 ident=d['lab_id']
 if str(uuid.UUID(ident))!=ident:raise ValueError('invalid lab ID')
 p=local_path(LAB_ROOT/ident)
 if not p.is_dir():raise ValueError('initialize isolated test lab first')
 return p

def close(d,now=None,*,trusted_ledger=None):
 validate_json(d)
 lab=lab_directory(d)
 if d['policy']!=POLICY:raise ValueError('policy mismatch')
 if trusted_ledger is None and local_path(d['db'])!=lab/'events.db':raise ValueError('isolated test ledger required')
 now=now or datetime.now(timezone.utc)
 registry=d['registry'];snaps=d['snapshots'];output=[]
 for state in registry.values():valid_cap(state['cap'])
 if not registry or set(registry)!=set(snaps):raise ValueError('registry snapshot mismatch')
 scopes=[v['scope'] for v in registry.values()]
 if sorted(map(digest,scopes))!=sorted(map(digest,d['observation_registry']['scopes'])):raise ValueError('observation registry mismatch')
 scopekeys=('project_id','environment','collector','collector_version','source')
 if len({tuple(v[k] for k in scopekeys) for v in scopes})!=1 or len({(v['start'],v['end']) for v in snaps.values()})!=1:raise ValueError('mixed scope/period')
 with (contextlib.nullcontext(trusted_ledger.store) if trusted_ledger is not None else Store(Path(d['db']),readonly=True,project=d.get('project'))) as store:
  ledger=trusted_ledger if trusted_ledger is not None else Ledger(store,d.get('ledger_registry',d['observation_registry']),readonly=True)
  if not all(scope in ledger.registry['scopes'] for scope in scopes):raise ValueError('observation registry outside ledger registry')
  for skill,state in sorted(registry.items()):
   snap=snaps[skill];scope=state['scope']
   if scope['source'] not in {'synthetic-abc','synthetic-load'}:raise ValueError('synthetic ledger required')
   if scope['skill_id']!=skill or state['version']!=scope['version'] or type(state['active']) is not bool or type(state['protected']) is not bool:raise ValueError('registry scope mismatch')
   actual=ledger.snapshot(scope,snap['start'],snap['end'])
   if digest(actual)!=digest(snap):raise ValueError('snapshot differs from trusted ledger')
   end=datetime.fromisoformat(snap['end'].replace('Z','+00:00'));start=datetime.fromisoformat(snap['start'].replace('Z','+00:00'))
   registered=datetime.fromisoformat(state['registered']).replace(tzinfo=timezone.utc)
   if end>now or end-start!=timedelta(days=30) or registered>end:raise ValueError('period/registration invalid')
   complete=snap.get('maintenance',{}).get('eligible',False) and registered<=start
   m=snap.get('observed_metrics') or {};n=m.get('completed',0);ok=m.get('successes',0)
   from .maintenance import inspect_snapshot
   row=inspect_snapshot(snap,registered=state['registered'],protected=state['protected'],cap=state['cap'],collection_ok=bool(complete));reasons=[];actions=[]
   if not complete:reasons.append('incomplete-observation-or-registration')
   if state['protected']:reasons.append('protected')
   if 0<n<20:reasons.append('small-sample')
   if n>=20 and Decimal(ok)/n<Decimal('.9'):reasons.append('execution-failure');actions.append('investigate-handler')
   if m.get('cost_total_usd') is None:reasons.append('partial-cost')
   if Decimal(m.get('cost_lower_usd','0'))>Decimal(state['cap']):reasons.append('cost-over-cap');actions.append('inspect-model-usage')
   ev=d.get('selection_evidence',{}).get(skill)
   if ev:
    if ev['registry']!=registry:raise ValueError('selection registry mismatch')
    errors=before_errors(ev,skill)
    if errors:reasons.append('selection-error');actions.append('description-experiment')
    row['selection_error_cases']=errors
   if not state['active']:row['decision']='비활성'
   if row['decision']=='비활성 후보':actions.append('removal-impact')
   row.update(base_policy=dict(version=row['policy_version'],hash=row['policy_fingerprint']),policy_version=POLICY['version'],policy_fingerprint=POLICY['hash'],skill_id=skill,reason_codes=reasons,actions=actions,metrics=m,actual_measurement=False)
   output.append(row)
 return dict(test_only=True,decision_id=digest(d),policy=d['policy'],recommendations=output)

@contextlib.contextmanager
def locked_state(lab,d):
 directory=lab_directory(d)
 if lab is None or local_path(lab)!=directory/'state.json':raise ValueError('state must be isolated lab/state.json')
 fd=os.open(directory/'state.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
 try:
  info=os.fstat(fd)
  if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:raise ValueError('unsafe lock')
  fcntl.flock(fd,fcntl.LOCK_EX)
  yield directory
 finally:os.close(fd)

def save_state(directory,state):
 validate_json(state)
 fd,name=tempfile.mkstemp(prefix='.state-',suffix='.json',dir=directory)
 try:
  with os.fdopen(fd,'w') as f:
   json.dump(state,f,sort_keys=True,allow_nan=False);f.flush();os.fsync(f.fileno())
  # Existing state and all ancestors were checked under the per-lab lock.
  if (directory/'state.json').exists():read_safe(directory/'state.json')
  os.replace(name,directory/'state.json')
  dirfd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
  try:os.fsync(dirfd)
  finally:os.close(dirfd)
 finally:
  if os.path.exists(name):os.unlink(name)

def transition(lab,action,d):
 validate_json(d)
 with locked_state(lab,d) as directory:
  state=read_safe(lab)[0] if lab.exists() else dict(test_only=True,lab_id=d['lab_id'],generation=0,registry=d['registry'],approval=None,receipt=None)
  if state['test_only'] is not True or state['lab_id']!=d['lab_id']:raise ValueError('test state mismatch')
  if action=='rollback':
   receipt=state['receipt']
   if type(d.get('generation')) is not int or type(state.get('generation')) is not int or receipt and type(receipt.get('generation')) is not int:raise ValueError('generation must be exact integer')
   if not receipt or d.get('receipt_id')!=receipt['id'] or d.get('generation')!=state['generation'] or receipt['generation']!=state['generation'] or digest(state['registry'])!=receipt['applied_hash']:raise ValueError('stale rollback receipt/generation')
   original=s.restore_registry(state['registry'],receipt['original'],receipt['target'])
   state.update(registry=original,receipt=None,approval=None,generation=state['generation']+1)
   result=dict(rolled_back_receipt=receipt['id'])
  else:
   recommendation=close(d);evidence=d['impact'];result=impact(evidence);target=evidence['target']
   if evidence['registry']!=d['registry'] or set(evidence['catalog'])!=set(d['registry']):raise ValueError('catalog registry mismatch')
   binding=s.cleanup_binding(dict(inputs=d,impact=result,state=state['registry'],generation=state['generation']))
   row=next(x for x in recommendation['recommendations'] if x['skill_id']==target)
   if state['registry']!=d['registry']:raise ValueError('current registry changed')
   if d['registry'][target]['protected']:raise ValueError('protected-skill')
   if state['registry']!=d['registry'] or row['decision']!='비활성 후보' or result['decision']!='measured-no-loss' or state['receipt'] is not None or d['registry'][target]['protected']:raise ValueError('ineligible')
   if action=='approve':
    if state['approval'] is not None:raise ValueError('approval already pending')
    state['approval']=binding
   elif action=='apply':
    if state['approval']!=binding:raise ValueError('stale approval')
    original=json.loads(json.dumps(state['registry']));state['registry'][target]['active']=False;state['approval']=None;state['generation']+=1
    state['receipt']=dict(id=str(uuid.uuid4()),generation=state['generation'],target=target,original=original,applied_hash=digest(state['registry']),binding=binding)
   else:raise ValueError('unknown transition')
  save_state(directory,state)
  return dict(state=state,active_choices=sorted(k for k,v in state['registry'].items() if v['active']),impact=result)

def run(argv):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['close','impact','approve','apply','rollback']);p.add_argument('--input',type=Path,required=True);p.add_argument('--state',type=Path)
 a=p.parse_args(argv)
 try:
  d,_=read_safe(a.input)
  if type(d) is not dict:raise ValueError('command JSON must be object')
  value=close(d) if a.action=='close' else impact(d) if a.action=='impact' else transition(a.state,a.action,d)
  print(json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False))
  if a.action=='impact' and any(r in value['reasons'] for r in ('incomplete-or-unbound-selection','settings-mismatch','independent-files-required')):return 2
  return 0
 except (ValueError,KeyError,TypeError,OSError,StopIteration,sqlite3.Error,AttributeError,UnicodeError,RecursionError,DecimalException) as exc:
  print('step5 rejected: '+str(exc),file=sys.stderr);return 2
