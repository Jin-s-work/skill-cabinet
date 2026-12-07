"""Offline changed-input evaluation. No provider, credentials or remote operations."""
import argparse,hashlib,json,os,tempfile,subprocess,sys,math
from pathlib import Path
from .catalog import read_catalog
from .evaluation import read_cases,compare,gate_reasons,RunStopped
from .recorded import run as read_run
from .file_identity import execution_identity,git_mode,MODE_CONTRACT
from .frozen_intake import verify_component_copy
ROOT=Path(__file__).resolve().parents[3]
RECALCULATES_FROM_RECORDS=True
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def load(p):
 from .sandbox import unique_object
 def number(raw):
  value=float(raw)
  if not math.isfinite(value):raise ValueError('non-finite JSON number')
  return value
 def constant(raw):raise ValueError('non-finite JSON number')
 try:return json.loads(Path(p).read_text(),object_pairs_hook=unique_object,parse_float=number,parse_constant=constant)
 except (RecursionError,UnicodeError) as exc:raise ValueError('invalid or excessively nested JSON') from None
def filehash(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def product():
 # The distributed executable boundary and its fingerprint use the same explicit inventory.
 from importlib.util import spec_from_file_location,module_from_spec
 root=Path(__file__).resolve().parents[3];source=root/'scripts/package.py'
 if source.is_symlink():raise ValueError('symlink distribution contract rejected')
 spec=spec_from_file_location('whet_distribution_inventory',source);contract=module_from_spec(spec);spec.loader.exec_module(contract)
 selected=contract.selection();files=[]
 for name,p in selected:
  rel=Path(name)
  if rel.parts[0] not in {'projects','scripts','gallery','step6','step5'}:continue
  if rel.parts[0]=='step6' and p.suffix not in {'.py','.cjs','.js'}:continue
  files.append(p)
 files.append(root/'DISTRIBUTION-ALLOWLIST.json')
 component_file=root/'COMPONENTS.json';files.append(component_file);components=load(component_file)
 reference=components['intake'];name=Path(reference['path']);audit=(root/name).resolve()
 if name.is_absolute() or '..' in name.parts or not audit.is_relative_to(root.resolve()) or filehash(audit)!=reference['sha256']:raise ValueError('original intake evidence mismatch')
 evidence=load(audit);entries=evidence['original_sources'];audits={v['id']:v for v in entries}
 if evidence.get('schema')!=1 or len(audits)!=len(entries) or set(audits)!={v['id'] for v in components['inputs']}:raise ValueError('original intake source set mismatch')
 files.append(audit)
 for row in components['inputs']:
  name=Path(row['manifest']);p=(root/name).resolve()
  if name.is_absolute() or '..' in name.parts or not p.is_relative_to(root.resolve()) or not p.is_file() or row.get('mode_scope')!='original-frozen-intake-full-posix':raise ValueError('component source contract mismatch')
  verify_component_copy(p,row,audits[row['id']]);files.append(p)
 return digest(dict(mode_contract=MODE_CONTRACT,files={str(p.relative_to(root)):execution_identity(p) for p in files}))

def write(p,v):
 p.parent.mkdir(parents=True,exist_ok=True)
 fd,n=tempfile.mkstemp(dir=p.parent,prefix='.integration-')
 with os.fdopen(fd,'w') as f:json.dump(v,f,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
 os.replace(n,p)
def validate_index(idx):
 import re
 if not isinstance(idx,dict) or set(idx) not in ({'records'},{'schema','records'}) or not isinstance(idx.get('records'),list):raise ValueError('invalid recording index')
 if 'schema' in idx and (type(idx['schema']) is not int or idx['schema']!=1):raise ValueError('unsupported recording schema')
 keys={'product','data_labels','model_config','policy_scope','candidate_decision'};ids=set()
 for rec in idx['records']:
  if not isinstance(rec,dict) or set(rec)!={'id','binding','rounds','files'} or not isinstance(rec['id'],str) or not rec['id'].strip() or rec['id'] in ids:raise ValueError('invalid or duplicate recording ID')
  ids.add(rec['id'])
  if not isinstance(rec['binding'],dict) or set(rec['binding'])!=keys or any(not isinstance(v,str) or not re.fullmatch('[0-9a-f]{64}',v) for v in rec['binding'].values()):raise ValueError('invalid recording binding')
  rounds=rec['rounds']
  if not isinstance(rounds,list) or not rounds or any(type(n) is not int or n<1 for n in rounds) or len(rounds)!=len(set(rounds)):raise ValueError('invalid recording rounds')
  if not isinstance(rec['files'],dict) or not {'before','after'}<=rec['files'].keys() or set(rec['files'])-{'before','after','reference'}:raise ValueError('invalid recording files')
  for ref in rec['files'].values():
   if not isinstance(ref,dict) or set(ref)!={'path','sha256'} or not isinstance(ref['path'],str) or not ref['path'].strip() or not isinstance(ref['sha256'],str) or not re.fullmatch('[0-9a-f]{64}',ref['sha256']):raise ValueError('invalid recording reference')
 return idx

def signature(workspace):
 w=Path(workspace);cat=read_catalog(w/'skills');cases=w/'cases.jsonl'
 config=load(w/'config.json')
 if not isinstance(config,dict) or set(config)!={'model','version','settings'} or not isinstance(config['settings'],dict) or any(not isinstance(config[k],str) or not config[k].strip() for k in ['model','version']):raise ValueError('invalid model configuration')
 for value in config['settings'].values():
  if type(value) not in (str,int,float,bool) or type(value) is float and not math.isfinite(value):raise ValueError('invalid model setting')
 read_cases(cases,cat)
 from .step5 import POLICY
 scope=load(w/'policy-scope.json')
 if not isinstance(scope,dict) or set(scope)!={'policy','scope','period'} or any(not isinstance(scope[k],str) or not scope[k].strip() for k in ['policy','scope']):raise ValueError('invalid policy scope')
 if scope['period'] is not None:
  from .telemetry import timestamp
  if not isinstance(scope['period'],list) or len(scope['period'])!=2:raise ValueError('invalid period')
  lo,hi=map(timestamp,scope['period'])
  if lo>=hi:raise ValueError('invalid period order')
 return dict(product=product(),data_labels=filehash(cases),model_config=digest(load(w/'config.json')),policy_scope=digest(dict(declared=scope,maintenance=POLICY,strict='evaluation.gate_reasons')),candidate_decision=digest({'catalog':cat,'mode_contract':MODE_CONTRACT,'files':{str(p.relative_to(w/'skills')):execution_identity(p) for p in (w/'skills').rglob('SKILL.md')}}))
def baseline_required(workspace,origin):
 sig=signature(workspace)
 return dict(schema='whet.integration.v1',state='baseline-required',decision='hold',reason='독립 기준 자료 필요',reasons=[origin['kind']],official=None,common=None,cases=[],binding=sig,reference=dict(origin=origin),source='actual-local-git-worktree',recalculation_source='not graded: no independent Git baseline')

def evaluate(workspace,index,out,*,reference_raw=None,reference_origin=None):
 w=Path(workspace).resolve();sig=signature(w)
 if reference_origin is not None and reference_raw is None:
  try:validate_index(load(index))
  except FileNotFoundError:pass
  return baseline_required(w,reference_origin)
 try:idx=validate_index(load(index))
 except FileNotFoundError:
  return dict(schema='whet.integration.v1',state='evaluation-data-required',reason='평가자료필요: recording index missing',binding=sig,source='fixed-recorded-synthetic')
 reference_identity=dict(origin=reference_origin,sha256=hashlib.sha256(reference_raw).hexdigest()) if reference_raw is not None else None
 eid=digest(dict(current=sig,reference=reference_identity)) if reference_identity else digest(sig)
 dest=Path(out).resolve()/eid/'export.json'
 found=[r for r in idx['records'] if r['binding']==sig]
 if not found:return dict(schema='whet.integration.v1',state='evaluation-data-required',reason='평가자료필요',experiment_id=eid,binding=sig,source='fixed-recorded-synthetic')
 if len(found)!=1:raise ValueError('ambiguous matching records')
 rec=found[0];base=Path(index).resolve().parent
 paths={k:base/v['path'] for k,v in rec['files'].items()}
 for k,p in paths.items():
  if filehash(p)!=rec['files'][k]['sha256']:raise ValueError('stale recorded file: '+k)
 cat=read_catalog(w/'skills');cases=read_cases(w/'cases.jsonl',cat);choices=set(cat)|{'NONE'}
 b=read_run(paths['before'],choices);a=read_run(paths['after'],choices)
 config=load(w/'config.json')
 from .sandbox import strict_equal
 if any(not strict_equal(dict(model=v.config.model,version=v.config.version,settings=v.config.settings),config) for v in [a,b]):raise ValueError('record model configuration mismatch')
 expected={(k,n) for k in cases for n in rec['rounds']}
 for run in [b,a]:
  seen=[(row.case_id,row.round_number) for row in run.rows]
  if len(seen)!=len(set(seen)) or set(seen)!=expected:raise ValueError('incomplete or unexpected case/round')
 # Public compare is the same scoring contract consumed by CLI, CI and UI.
 pairs=compare(cases,tuple(rec['rounds']),b,a,choices)
 import dataclasses
 rows=[dict(dataclasses.asdict(p),allowed=sorted(cases[p.case_id].allowed),forbidden_choices=sorted(cases[p.case_id].forbidden)) for p in pairs]
 result=dict(schema='whet.integration.v1',state='evaluated',source='fixed-recorded-synthetic',experiment_id=eid,binding=sig,record_id=rec['id'],reasons=gate_reasons(pairs),cases=rows,official=dict(total=len(rows),before=sum(p.category in ('정답 유지','새 오답') for p in pairs),after=sum(p.category in ('정답 유지','고쳐짐') for p in pairs)),fixed=sum(p.category=='고쳐짐' for p in pairs),new_wrong=sum(p.category=='새 오답' for p in pairs),record_files=rec['files'])
 result['decision']='hold' if result['reasons'] else 'proposal-eligible'
 # Regrade original labels on request-matched current observations, never cached fields.
 from .request_versions import match_requests
 reference=paths.get('reference',w/'cases.jsonl')
 # A checkout's historical labels are obtained from Git, never from a caller cache/index.
 if reference_raw is not None:
  with tempfile.TemporaryDirectory(prefix='whet-base-labels-') as tmp:
   path=Path(tmp)/'cases.jsonl';path.write_bytes(reference_raw);original=read_cases(path,cat)
  reference_text=reference_raw.decode('utf-8')
 else:
  original=read_cases(reference,cat);reference_text=reference.read_text()
 def request_source(text):
  from .recorded import load as parse
  values=[parse(line,'reference/current labels') for line in text.splitlines() if line]
  return dict(rows=values,request_proof=dict(key_id='bound-raw-request-sha256-v1',tags={v['case_id']:hashlib.sha256(v['request'].encode()).hexdigest() for v in values}))
 matched=match_requests(request_source(reference_text),request_source((w/'cases.jsonl').read_text()),{(k,n) for k in set(original)&set(cases) for n in rec['rounds']})
 selected={k:original[k] for k,n in matched.common}
 from dataclasses import replace
 common_before=replace(b,rows=tuple(r for r in b.rows if (r.case_id,r.round_number) in matched.common))
 common_after=replace(a,rows=tuple(r for r in a.rows if (r.case_id,r.round_number) in matched.common))
 common_pairs=compare(selected,tuple(rec['rounds']),common_before,common_after,choices) if selected else []
 result['common']=dict(state='measured' if common_pairs else 'not-comparable',total=len(common_pairs),before=sum(p.category in ('정답 유지','새 오답') for p in common_pairs),after=sum(p.category in ('정답 유지','고쳐짐') for p in common_pairs),excluded_current=len(rows)-len(common_pairs),source='git-base-labels' if reference_raw is not None else 'bound-reference-labels' if 'reference' in paths else 'same-bound-labels',members=[dict(case_id=p.case_id,round_number=p.round_number) for p in common_pairs])
 result['official_reasons']=list(result['reasons'])
 result['common']['reasons']=gate_reasons(common_pairs)
 result['common']['cases']=[dict(dataclasses.asdict(p),allowed=sorted(original[p.case_id].allowed),forbidden_choices=sorted(original[p.case_id].forbidden)) for p in common_pairs]
 rounds=rec['rounds'];removed=sorted(set(original)-set(cases));added=sorted(set(cases)-set(original))
 result['case_inventory']=dict(population_basis='base label IDs x current bound recording rounds',baseline_ids=sorted(original),current_ids=sorted(cases),removed_ids=removed,added_ids=added,baseline_total=len(original)*len(rounds),current_total=len(rows),common_total=len(common_pairs),excluded_baseline=len(original)*len(rounds)-len(common_pairs),excluded_current=len(rows)-len(common_pairs),removed_members=[dict(case_id=k,round_number=n) for k in removed for n in rounds],request_exclusions=[dataclasses.asdict(d) for d in matched.differences])
 if removed:result['common']['reasons'].append('baseline-cases-removed')
 if not common_pairs:
  result['common']['before']=None;result['common']['after']=None;result['common']['reasons'].append('no-identical-request-baseline')
 result['reference']=reference_identity or dict(origin=reference_origin or result['common']['source'])
 result['reasons']=list(dict.fromkeys(result['official_reasons']+result['common']['reasons']))
 result['decision']='hold' if result['reasons'] else 'proposal-eligible'
 result['recalculation_source']='bound-recorded-runs-and-labels; cache is derived only'
 write(dest,result);return result
def run(argv):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['evaluate','signature','ci']);p.add_argument('--workspace',type=Path);p.add_argument('--records',type=Path);p.add_argument('--out',type=Path);p.add_argument('--checkout',type=Path);p.add_argument('--base');p.add_argument('--project-config',default='.whet-evaluation.json');a=p.parse_args(argv)
 try:
  if a.action=='ci':
   from .checkout_evaluation import evaluate_checkout
   result,code=evaluate_checkout(a.checkout,a.base,a.out,a.project_config);print(json.dumps(result,ensure_ascii=False,sort_keys=True));return code
  if a.workspace is None:p.error('--workspace required for evaluate/signature')
  result=signature(a.workspace) if a.action=='signature' else evaluate(a.workspace,a.records,a.out)
  print(json.dumps(result,ensure_ascii=False,sort_keys=True));return int(result.get('decision')=='hold')
 except RunStopped as exc:print(str(exc),file=sys.stderr);return exc.code
 except (ValueError,KeyError,OSError,TypeError,RecursionError) as exc:print('integration input error: '+str(exc),file=sys.stderr);return 2
