"""Development-only proposal runner. No evaluator or publishing capability."""
import argparse
import difflib
import hashlib
import json
import math
import os
from pathlib import Path
from .catalog import read_catalog, read_skill
from .description import replace_description, validate_candidate
from .improve_contracts import SELECTOR_RULE, proposal_schema
from .improve_safety import sensitive
from .pilot_check import InputDiagnostic

class ResponseError(ValueError): pass
class BudgetError(ValueError): pass
class ProviderError(ValueError): pass

SHARED_RUNS = Path(__file__).resolve().parents[1] / '.tmp/improve-reservations'

def encoded(v): return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(v): return hashlib.sha256(encoded(v).encode()).hexdigest()
def read(p): return json.loads(Path(p).read_text())
def write(p,v):
 p=Path(p); p.parent.mkdir(parents=True,exist_ok=True)
 tmp=p.with_suffix('.pending'); tmp.write_text(encoded(v)+'\n'); os.replace(tmp,p)
def cases(path): return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]
def check_cases(rows):
 from collections import Counter
 counts=Counter(r['family'] for r in rows)
 if len(rows)!=12 or len({r['case_id'] for r in rows})!=12 or len(counts)!=12:
  duplicates={k:v for k,v in counts.items() if v>1}
  raise ValueError(f'expected rows/IDs/families=12/12/12; observed={len(rows)}/{len({r["case_id"] for r in rows})}/{len(counts)}; duplicate families={duplicates}; use examples/live-pilot or supply 12 genuinely distinct situations; do not rename variants')
 for r in rows:
  if not all(isinstance(r[k],str) and r[k] for k in ['case_id','family','request']): raise ValueError('invalid case')
  if not isinstance(r['allowed'],list) or not r['allowed'] or not isinstance(r['forbidden'],list): raise ValueError('invalid labels')
  for labels in [r['allowed'],r['forbidden']]:
   if any(not isinstance(i,str) or not i for i in labels) or len(set(labels))!=len(labels): raise ValueError('invalid labels')
  if set(r['allowed']) & set(r['forbidden']): raise ValueError('conflicting labels')
def freeze(dev,validation,out):
 check_cases(dev); check_cases(validation)
 if set(r['family'] for r in dev)&set(r['family'] for r in validation): raise ValueError('family overlap')
 if set(r['case_id'] for r in dev)&set(r['case_id'] for r in validation): raise ValueError('split ID overlap; supply independent IDs')
 if {' '.join(r['request'].split()) for r in dev}&{' '.join(r['request'].split()) for r in validation}: raise ValueError('split request overlap; supply independent situations')
 if Path(out).exists(): raise ValueError('freeze exists')
 write(out,dict(schema=1,prepared_by='data-preparer',dev_hash=digest(dev),validation_hash=digest(validation),dev_families=sorted(r['family'] for r in dev),validation_families=sorted(r['family'] for r in validation),overlap=0))
def config_check(c):
 for k in ['provider','model','price_date']:
  if not isinstance(c.get(k),str) or not c[k]: raise ValueError('missing registered configuration')
 for k in ['input_per_million','output_per_million','budget_usd']:
  if type(c.get(k)) not in (int,float) or not math.isfinite(c[k]) or c[k]<=0: raise ValueError('invalid price/budget')
 for r in ['select','generate']:
  for k in ['input','output']:
   if type(c['limits'][r][k]) is not int or c['limits'][r][k]<=0: raise ValueError('invalid token maximum')
def cost(c,role):
 l=c['limits'][role]; return (l['input']*c['input_per_million']+l['output']*c['output_per_million'])/1000000

def plan(dev,skills,frozen,c,target):
 check_cases(dev); config_check(c); f=read(frozen); cat=read_catalog(Path(skills))
 live_identity = None
 if c['provider'] == 'openai':
  from .improve_live import validate_config, repository_identity, ENDPOINT
  live_identity = dict(endpoint=ENDPOINT,redirects='forbidden',wire_version='chat-completions-v3-schema-tty-byte',key_environment='WHET_OPENAI_API_KEY',repository=repository_identity(c,skills),pricing=validate_config(c))
 elif c['provider'] != 'fixed-mock': raise ValueError('unsupported provider')
 if f['prepared_by']!='data-preparer' or f['dev_hash']!=digest(dev) or f['overlap']!=0 or len(f['validation_families'])!=12 or set(f['dev_families'])&set(f['validation_families']): raise ValueError('freeze mismatch')
 if target not in cat: raise ValueError('unknown target')
 if any(sensitive(v) for v in cat.values()) or any(sensitive(r['request']) for r in dev): raise ValueError('sensitive input outside synthetic scope')
 for r in dev:
  if not set(r['allowed']+r['forbidden'])<=set(cat)|{'NONE'}: raise ValueError('unknown label')
 return dict(schema=2,live_identity=live_identity,scope='synthetic-pilot',source='fixed-mock' if c['provider']=='fixed-mock' else 'live',config=c,dev_hash=digest(dev),freeze_hash=digest(f),catalog=cat,skill_files={str(q.relative_to(skills)):dict(sha256=hashlib.sha256(q.read_bytes()).hexdigest(),mode=q.stat().st_mode&0o7777) for q in Path(skills).rglob('SKILL.md')},target=target,prompts={'select':'v3-one-id','generate':'v4-related-development-projection'},candidate_editor='byte-span-v1',independent_live_consent='tty-fingerprint-nonce-v1',max_calls_before_retry=37,max_calls_with_retry=74,proposal_calls=13,proposal_max_calls_with_retry=26,max_retries=1,proposal_reservation_with_retry_usd=2*(12*cost(c,'select')+cost(c,'generate')),pilot_reservation_with_retry_usd=2*(36*cost(c,'select')+cost(c,'generate')),proposal_reservation_usd=12*cost(c,'select')+cost(c,'generate'),pilot_reservation_usd=36*cost(c,'select')+cost(c,'generate'),transmission='select: request, active IDs/descriptions, NONE rule; generate: related development failures and catalog only')

def validate_proposal(a,target,failures,old_description,dev):
 if not isinstance(a,dict) or set(a)!= {'target_skill','failure_case_ids','hypothesis','proposed_description'} or a['target_skill']!=target: raise ResponseError('invalid proposal contract')
 ids=a['failure_case_ids']; description=a['proposed_description']
 if not isinstance(ids,list) or not ids or any(not isinstance(i,str) for i in ids) or len(set(ids))!=len(ids) or not set(ids)<={r['case_id'] for r in failures}: raise ResponseError('invalid evidence')
 if not isinstance(a['hypothesis'],str) or not a['hypothesis'].strip() or len(a['hypothesis'])>1024 or sensitive(a['hypothesis']) or not isinstance(description,str) or not description.strip() or len(description)>1024 or any(ord(ch)<32 for ch in description) or sensitive(description) or description.strip()==old_description.strip() or any(r['request'] in description for r in dev): raise ResponseError('invalid description/hypothesis')

class FixedMock:
 provider='fixed-mock'
 def __init__(self,mode='wrong'):
  if mode not in {'wrong','correct','unknown','malformed','same','badcase','badtarget'}: raise ValueError('unknown mock mode')
  self.mode=mode
 def send(self,role,payload,limit,call_id):
  if role=='select':
   answer='alpha' if self.mode=='correct' else ('UNKNOWN' if self.mode=='unknown' else ('{}' if self.mode=='malformed' else 'beta'))
  else:
   answer=dict(target_skill='unknown' if self.mode=='badtarget' else payload['target_skill'],failure_case_ids=['unknown'] if self.mode=='badcase' else [r['case_id'] for r in payload['failures']],hypothesis='가설: 대상의 포함·제외 조건을 명시하면 관측된 누락 또는 가로챔이 줄어들 수 있다.',proposed_description=payload['catalog'][payload['target_skill']] if self.mode=='same' else payload['catalog'][payload['target_skill']]+' 명시적으로 이 기능을 요청할 때 사용하며 다른 기능만 요청하면 사용하지 않는다.')
  return dict(answer=answer,input_tokens=len(encoded(payload).encode()),output_tokens=len(encoded(answer).encode()),request_id='MOCK-'+call_id)

class OpenAIProvider:
 """Compatibility import for the concrete standard-library HTTPS provider."""
 def __new__(cls,*args,**kwargs):
  from .improve_live import OpenAIProvider as HTTPProvider
  return HTTPProvider(*args,**kwargs)

def validate_approval(approval, fingerprint, config):
 """Shared plan-approval rule; never reads credentials or performs I/O."""
 if not isinstance(approval,dict) or approval.get('fingerprint')!=fingerprint or not isinstance(approval.get('approver'),str) or not approval['approver'].strip():
  raise BudgetError('approval fingerprint/approver required')
 if config['provider']=='openai':
  import re
  if re.search(r'test|mock|fixture|example|demo',approval['approver'],re.I):
   raise BudgetError('fixture approval cannot authorize live')

def propose(dev,skills,frozen,c,target,approval,out,provider,live_approval=None):
 import fcntl
 import shutil
 out=Path(out)
 # Validate inputs before choosing a shared reservation namespace or touching a key.
 p=plan(dev,skills,frozen,c,target); fp=digest(p)
 validate_approval(approval,fp,c)
 if provider.provider!=c['provider'] or (c['provider']=='openai' and provider.model!=c['model']): raise BudgetError('provider/model mismatch')
 if out.is_symlink() or (out.exists() and not out.is_dir()): raise ValueError('invalid output directory')
 ancestor=out.absolute()
 while not ancestor.exists(): ancestor=ancestor.parent
 if not ancestor.is_dir() or not os.access(ancestor,os.W_OK): raise ValueError('output parent is not writable')
 if c['provider']=='openai':
  from .improve_live import validate_grant
  validate_grant(live_approval,fp,c)
  canonical=SHARED_RUNS/provider.execution_source/fp
 else: canonical=out
 canonical.mkdir(parents=True,exist_ok=True)
 with (canonical/'run.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  try:
   result=_propose(dev,skills,frozen,c,target,approval,canonical,provider,live_approval)
  finally:
   if hasattr(provider,'close_session'): provider.close_session()
   # --out is only an export directory for live runs, never the budget authority.
   if canonical.resolve()!=out.resolve():
    out.mkdir(parents=True,exist_ok=True)
    for name in ('ledger.json','result.json','candidate.diff'):
     if (canonical/name).exists(): shutil.copyfile(canonical/name,out/name)
  return result

def _propose(dev,skills,frozen,c,target,approval,out,provider,live_approval=None):
 p=plan(dev,skills,frozen,c,target); fp=digest(p)
 def authorize():
  validate_approval(approval,fp,c)
  if c['provider']=='openai':
   from .improve_live import validate_grant
   validate_grant(live_approval,fp,c)
  if digest(plan(dev,skills,frozen,c,target))!=fp: raise BudgetError('input scope changed')
  if provider.provider!=c['provider'] or (provider.provider!='fixed-mock' and getattr(provider,'model',None)!=c['model']): raise BudgetError('provider/model mismatch')
 authorize()
 if c['provider']=='openai': provider.authorize=authorize
 source=getattr(provider,'execution_source',p['source'])
 ledger_path=out/'ledger.json'; had_ledger=ledger_path.exists(); ledger=read(ledger_path) if ledger_path.exists() else dict(fingerprint=fp,source=source,calls=[])
 if ledger['fingerprint']!=fp: raise ValueError('run fingerprint changed')
 if (out/'result.json').exists(): return read(out/'result.json')
 session_ready=False
 def call(role,payload,key):
  nonlocal session_ready
  from .improve_payload import provider_payload
  payload=provider_payload(role,payload)
  for attempt in range(2):
   cid=digest([fp,key,attempt]); old=next((r for r in ledger['calls'] if r['id']==cid),None)
   if old:
    if old['status']=='ok': return old['answer']
    if old['status']=='invalid': raise ResponseError('previous invalid response')
    if old['status']=='blocked': raise BudgetError('previous authorization/model failure')
    if old['status']=='error': raise ProviderError('previous permanent failure')
    continue
   authorize() # immediately before every transmission, including retries
   maximum=c['limits'][role]
   # UTF-8 bytes bound tokens conservatively; reserve maximum including unknown usage.
   bound=provider.input_bound(role,payload,maximum['output']) if hasattr(provider,'input_bound') else len(encoded(payload).encode())+128
   if bound>maximum['input']: raise BudgetError('input token maximum exceeded')
   reservation=cost(c,role)
   if sum(r['reserved_usd'] for r in ledger['calls'])+reservation>c['budget_usd']: raise BudgetError('cumulative budget exhausted')
   if hasattr(provider,'prepare') and not session_ready:
    provider.prepare(dict(p,fingerprint=fp)); authorize(); session_ready=True
   row=dict(id=cid,role=role,status='uncertain',reserved_usd=reservation)
   ledger['calls'].append(row); write(ledger_path,ledger)
   from .improve_live import RetryableProviderError, PreflightRejected
   try:
    from .improve_payload import provider_payload
    response=provider.send(role,provider_payload(role,payload),maximum['output'],cid)
   except PreflightRejected:
    ledger['calls'].remove(row)
    if not ledger['calls'] and not had_ledger: ledger_path.unlink(missing_ok=True)
    else: write(ledger_path,ledger)
    raise
   except (TimeoutError,ConnectionError,RetryableProviderError): continue
   except BudgetError:
    row['status']='blocked'; write(ledger_path,ledger); raise
   except ResponseError:
    row['status']='invalid'; write(ledger_path,ledger); raise
   except Exception:
    row['status']='error'; write(ledger_path,ledger); raise ProviderError('provider error; reservation retained') from None
   authorize()  # Refuse any source/body/metadata/mode mutation during a response.
   if not isinstance(response,dict) or any(type(response.get(k)) is not int or response[k]<0 or response[k]>maximum['input' if k=='input_tokens' else 'output'] for k in ['input_tokens','output_tokens']):
    row['status']='invalid'; write(ledger_path,ledger); raise ResponseError('invalid usage')
   answer=response.get('answer')
   if role=='select' and (not isinstance(answer,str) or answer not in set(p['catalog'])|{'NONE'}):
    row['status']='invalid'; write(ledger_path,ledger); raise ResponseError('invalid selection')
   if role=='generate':
    try: validate_proposal(answer,target,payload['failures'],p['catalog'][target],dev)
    except ResponseError:
     row['status']='invalid'; write(ledger_path,ledger); raise
   row.update(status='ok',answer=answer,input_tokens=response['input_tokens'],output_tokens=response['output_tokens'],request_id=response.get('request_id'),response_id=response.get('response_id'),response_model=response.get('response_model'),actual_usd=(response['input_tokens']*c['input_per_million']+response['output_tokens']*c['output_per_million'])/1000000); write(ledger_path,ledger)
   return answer
  raise ProviderError('retry exhausted; uncertain reservations retained')
 failures=[]; observations=[]
 for r in dev:
  selected=call('select',dict(request=r['request'],catalog=p['catalog'],none_rule=SELECTOR_RULE),r['case_id'])
  observations.append(dict(case_id=r['case_id'],selection=selected))
  if (selected not in r['allowed'] or selected in r['forbidden']) and (target in r['allowed'] or selected==target): failures.append(dict(case_id=r['case_id'],request=r['request'],actual=selected,expected=r['allowed'],forbidden=r['forbidden']))
 result=dict(state='no_failures',source=source,run_id=fp,observations=observations)
 if failures:
  from .improve_payload import analysis_payload
  a=call('generate',analysis_payload(target,failures,p['catalog']),'generate')
  validate_proposal(a,target,failures,p['catalog'][target],dev)
  description=a['proposed_description']
  authorize()
  paths=[q for q in Path(skills).rglob('SKILL.md') if read_skill(q)[0]==target]
  path=paths[0]; before=path.read_bytes(); mode=path.stat().st_mode&0o7777
  expected=p['skill_files'][str(path.relative_to(skills))]
  if hashlib.sha256(before).hexdigest()!=expected['sha256'] or mode!=expected['mode']: raise ResponseError('source changed')
  after,span=replace_description(before,description)
  validate_candidate(before,after,mode,mode)
  diff=b''.join(difflib.diff_bytes(difflib.unified_diff,before.splitlines(True),after.splitlines(True),fromfile=str(path.relative_to(skills)).encode(),tofile=str(path.relative_to(skills)).encode(),n=0))
  if sensitive(diff.decode('utf-8')): raise ResponseError('sensitive diff')
  authorize()
  (out/'candidate.diff').write_bytes(diff)
  result.update(a,state='candidate',candidate_sha256=hashlib.sha256(after).hexdigest(),original_sha256=hashlib.sha256(before).hexdigest(),mode=mode,description_byte_span=list(span),failures=failures)
 write(out/'result.json',result); return result

def cli(argv):
 if argv and argv[0]=='decision':
  from .decision import cli as decision_cli
  return decision_cli(argv[1:])
 if argv and argv[0]=='experiment':
  from .improve_experiment import cli as experiment_cli
  return experiment_cli(argv[1:])
 p=argparse.ArgumentParser(prog='whet-skills improve', epilog='Commands: freeze / plan / propose / preview / approve / publish. Use improve COMMAND --help for arguments. eval measures paired before/after selections (pilot or formal); eval --help. Preview approval binds the exact SSH fingerprint.'); p.add_argument('action',choices=['freeze','plan','propose']); p.add_argument('--dev',type=Path,required=True); p.add_argument('--freeze',type=Path,required=True); p.add_argument('--validation',type=Path); p.add_argument('--skills',type=Path); p.add_argument('--config',type=Path); p.add_argument('--target'); p.add_argument('--approval',type=Path); p.add_argument('--out',type=Path); p.add_argument('--mock-mode',default='wrong'); p.add_argument('--live-approval',type=Path); a=p.parse_args(argv)
 try:
  required=['dev','freeze','validation'] if a.action=='freeze' else ['dev','freeze','skills','config','target']+(['approval','out'] if a.action=='propose' else [])
  if any(getattr(a,key) is None for key in required): raise ValueError('missing action argument')
  if a.action!='freeze' and a.validation is not None: raise ValueError('validation access belongs to data-preparer only')
  if a.action=='freeze':
   from . import pilot_check as pc
   d=pc.rows(a.dev)
  else:d=cases(a.dev)
  if a.action=='freeze':
   from . import pilot_check as pc
   d=pc.rows(a.dev);v=pc.rows(a.validation)
   pc.inspect(d,a.dev);pc.inspect(v,a.validation);pc.splits(d,v,a.dev,a.validation)
   freeze(d,v,a.freeze); print('data-preparer freeze complete'); return 0
  c=read(a.config); v=plan(d,a.skills,a.freeze,c,a.target)
  if a.action=='plan': print(encoded(dict(plan=v,approval_fingerprint=digest(v),preflight=dict(inputs={k:str(getattr(a,k)) for k in ('dev','freeze','skills','config')},expected=dict(rows=12,families=12),observed=dict(rows=len(d),families=len({r['family'] for r in d})),catalog_count=len(v['catalog']),model=c['model'],version=c['model'],price_date=c['price_date'],registered_rates={k:c[k] for k in ('input_per_million','output_per_million')},budget_usd=c['budget_usd'],reservation_fits=v['pilot_reservation_with_retry_usd']<=c['budget_usd'],pricing_verified=False,account_availability='unverified',usage_estimate_usd=None,uncertain_reserved_usd=0)))); return 0
  if c['provider']=='openai':
   if '--mock-mode' in argv: raise ValueError('mock controls cannot authorize live')
   from .improve_live import make_provider
   grant=read(a.live_approval) if a.live_approval else None
   provider=make_provider(c)
  else:
   if a.live_approval is not None: raise ValueError('live grant cannot authorize mock run')
   grant=None; provider=FixedMock(a.mock_mode)
  print(encoded(propose(d,a.skills,a.freeze,c,a.target,read(a.approval),a.out,provider,live_approval=grant))); return 0
 except InputDiagnostic as exc: print(str(exc),file=__import__('sys').stderr); return 2
 except BudgetError: print('approval or token/budget limit',file=__import__('sys').stderr); return 3
 except ProviderError: print('provider error; reservation retained',file=__import__('sys').stderr); return 4
 except (ValueError,TypeError,KeyError,OSError,AttributeError) as exc:
  detail=str(exc) if str(exc).startswith(('expected rows/IDs/families','split ID overlap','split request overlap')) else 'check required paths, freeze, catalog, pinned model/version, registered rates and USD limit'
  print('invalid improve input/response: '+detail+'; input='+str(a.dev),file=__import__('sys').stderr); return 2
