"""Offline proposal experiment over fixed selections; never constructs a live provider."""
import argparse
import hashlib
import math
from pathlib import Path
import json
import sys
import sqlite3
from . import improve as p, recorded, eval_stage2, publish
from .catalog import read_catalog, read_skill
from .description import replace_description, validate_candidate
from .evaluation import compare, RunStopped, NONE, parse_label
from .improve_payload import diagnose


class RecordedProposal(p.FixedMock):
 def __init__(self, rows, observations, proposal, capture):
  self.answers={r['request']:o['selection'] for r,o in zip(rows,observations)}
  self.proposal=proposal;self.capture=capture
 def send(self,role,payload,limit,call_id):
  with self.capture.open('a') as f: f.write(p.encoded(dict(role=role,payload=payload,call_id=call_id))+'\n')
  answer=self.answers[payload['request']] if role=='select' else self.proposal
  return dict(answer=answer,input_tokens=100,output_tokens=100,request_id='FIXED-'+call_id)


def normalized(value):
 import unicodedata
 return ' '.join(unicodedata.normalize('NFKC',value).split())


def validate_rows(rows, split, catalog):
 p.check_cases(rows)
 eval_stage2.check_data(rows,12,catalog)
 eval_stage2.data_provenance(rows,split)
 for field in ('case_id','family','request'):
  values=[normalized(r[field]) for r in rows]
  if any(not v for v in values) or len(set(values))!=12:raise ValueError('blank/duplicate '+field)
  if field!='request' and any(r[field]!=normalized(r[field]) for r in rows):raise ValueError('noncanonical ID/family')


def preflight(spec):
 from .experiment_store import regular
 dev=p.cases(regular(spec['dev']));obs=p.read(regular(spec['dev_observations']));target=spec['target']
 cat=read_catalog(regular(spec['skills']));c=p.read(regular(spec['config']))
 if target not in cat:raise ValueError('unknown target')
 if c['provider']!='fixed-mock':raise ValueError('offline experiment requires fixed-mock')
 validate_rows(dev,'dev',cat)
 if not isinstance(c.get('model_version'),str) or not c['model_version'].strip() or not isinstance(c.get('selection_settings'),dict):raise ValueError('selection model/version/settings required')
 for value in c['selection_settings'].values():
  if type(value) not in (str,int,float,bool) or type(value) is float and not math.isfinite(value):raise ValueError('invalid selection settings')
 choices=set(cat)|{NONE}
 if not isinstance(obs,list):raise ValueError('development observations required')
 for ob in obs:
  if not isinstance(ob,dict) or set(ob)-{'case_id','selection','status','execution_status'}:raise ValueError('invalid observation fields')
  status=ob.get('status','ok')
  if status=='ok':
   if not isinstance(ob.get('selection'),str) or ob['selection'] not in choices:raise ValueError('unknown development selection')
  elif status not in ('timeout','provider_error') or ob.get('selection') is not None:raise ValueError('invalid development status')
  if ob.get('execution_status','ok') not in ('ok','timeout','error','failed'):raise ValueError('invalid handler status')
 diagnostics=diagnose(target,dev,obs)
 plan=p.plan(dev,regular(spec['skills']),regular(spec['freeze']),c,target)
 approval=p.read(regular(spec['approval']));p.validate_approval(approval,p.digest(plan),c)
 proposal=p.read(regular(spec['proposal']))
 inputs={k:str(regular(spec[k])) for k in ('dev','dev_observations','config','skills','freeze','approval','proposal','validation','before','after')}
 identity=dict(baseline_reference=spec.get('baseline_reference'),version='E2-offline-strict-v2',catalog=sorted(cat),generation_prompt=plan['prompts']['generate'],paths=inputs,
  dev=p.digest(dev),observations=p.digest(obs),config=p.digest(c),freeze=p.digest(p.read(spec['freeze'])),
  approval=p.digest(approval),proposal_source=p.digest(proposal),stage1_plan=p.digest(plan),target=target)
 if spec.get('presentation'):
  from .integration import load
  path=regular(spec['presentation']);notes=load(path)
  if set(notes)!={'catalog','original_ko','description_ko','source'} or set(notes['catalog'])!=set(cat) or any(not isinstance(v,str) or not v.strip() for v in [*notes['catalog'].values(),notes['original_ko'],notes['description_ko'],notes['source']]):raise ValueError('invalid presentation provenance')
  identity['presentation']=dict(path=str(path),sha256=p.digest(notes))
 return dev,obs,target,cat,c,diagnostics,plan,approval,proposal,identity


def execute(spec,out):
 from . import experiment_store as store
 out=eval_stage2.regular(out)
 with store.locked() as state:
  dev,obs,target,cat,c,diagnostics,plan,approval,proposal,identity=preflight(spec)
  # Validate old history before registering this attempt. A rejected new role
  # must commit neither its run nor exposure, while accepted no-failure/budget
  # attempts still commit development exposure before generation.
  state.backfill_development()
  run_id=state.register(out,identity,store.exposure_keys(dev))
  out.mkdir(parents=True,exist_ok=True)
  # Every existing output, including early results, is bound before branching.
  pinned=state.get(run_id,'pin')
  if pinned:
   for path,sha in pinned['files'].items():
    if store.file_hash(path)!=sha:raise ValueError('candidate evidence changed')
   store.export(out/'pin.json',pinned['pin'])
  failures=[r for r in diagnostics if r['kind'] in ('required_missing','takeover','allowed_target_missed')]
  if any(r['kind']=='selection_incomplete' for r in diagnostics):raise p.ProviderError('development selection incomplete')
  if not failures:
   result=dict(state='no_selection_failures',diagnostics=diagnostics,candidate=None,hypotheses=[],experiment_id=run_id)
   state.finish(run_id,result);store.export(out/'proposal.json',result)
   return result,0
  indexed={o['case_id']:o for o in obs};ordered=[indexed[r['case_id']] for r in dev]
  provider=RecordedProposal(dev,ordered,proposal,out/'provider-send.jsonl')
  state.stage1(run_id,out)
  try:
   result=p.propose(dev,Path(spec['skills']),spec['freeze'],c,target,approval,out/'candidate',provider)
  finally:
   state.stage1(run_id,out,commit=True)
  if result['state']!='candidate':raise ValueError('candidate required')
  original=next(q for q in Path(spec['skills']).rglob('SKILL.md') if read_skill(q)[0]==target)
  before=original.read_bytes();after,_=replace_description(before,result['proposed_description'])
  validate_candidate(before,after,original.stat().st_mode,original.stat().st_mode)
  ledger=p.read(out/'candidate/ledger.json')
  generated=[r for r in ledger['calls'] if r['role']=='generate' and r['status']=='ok']
  if len(generated)!=1 or any(result[k]!=generated[0]['answer'][k] for k in ('target_skill','failure_case_ids','hypothesis','proposed_description')):raise ValueError('candidate generation linkage changed')
  if result['original_sha256']!=hashlib.sha256(before).hexdigest() or result['candidate_sha256']!=hashlib.sha256(after).hexdigest():raise ValueError('candidate bytes changed')
  diff=publish.exact_diff(str(original.relative_to(spec['skills'])),before,after)
  if (out/'candidate/candidate.diff').read_text()!=diff:raise ValueError('candidate diff changed')
  files={str(path):store.file_hash(path) for path in (out/'candidate/result.json',out/'candidate/ledger.json',out/'candidate/candidate.diff',out/'provider-send.jsonl')}
  pin=dict(experiment_id=run_id,identity=identity,candidate_sha256=result['candidate_sha256'])
  state.pin(run_id,pin,files);store.export(out/'pin.json',pin)
  # Candidate is fixed before opening validation. Claims live outside --out.
  val=p.cases(spec['validation']);validate_rows(val,'validation',cat)
  if p.digest(val)!=p.read(spec['freeze'])['validation_hash']:raise ValueError('validation freeze changed')
  for key in ('case_id','family','request'):
   if {normalized(r[key]) for r in dev}&{normalized(r[key]) for r in val}:raise ValueError('development/validation overlap')
  keys=store.exposure_keys(val)
  state.consume(run_id,keys,val)
  choices=set(cat)|{NONE};labels=dict(parse_label(r,choices) for r in val)
  from .evaluation import index_run
  from dataclasses import asdict
  expected={(cid,1) for cid in labels}
  runs=[]
  for side in ('before','after'):
   run=recorded.run(Path(spec[side]),choices)
   index_run(run,expected,side)
   # Commit each side before opening the next file: a later parse/read failure
   # must not leave already observed rows replaceable.
   state.observe(run_id,side,dict(config=asdict(run.config),state=run.state),run.rows)
   runs.append(run)
  a,b=runs
  if not recorded.config_equal(a.config,b.config) or a.config.model!=c['model'] or a.config.version!=c['model_version'] or a.config.settings!=c['selection_settings']:raise ValueError('fixed selection model/settings mismatch')
  # Observed rows have committed even if compare reports missing keys/runtime failure.
  pairs=compare(labels,(1,),a,b,choices)
  observations={(q.round_number,side,q.case_id):getattr(q,side) for q in pairs for side in ('before','after')}
  card=eval_stage2.score(val,observations,1,set(cat))
  missing_before=[q.case_id for q in pairs if labels[q.case_id].allowed=={target} and q.before!=target]
  missing_after=[q.case_id for q in pairs if labels[q.case_id].allowed=={target} and q.after!=target]
  neighbor=[q.case_id for q in pairs if target not in labels[q.case_id].allowed and q.category=='새 오답']
  report=dict(state='measured',experiment_id=run_id,source='fixed-recorded synthetic; no model execution',
   configuration=c,baseline_reference=spec.get('baseline_reference','unversioned local catalog; exact original bytes are fingerprinted'),provenance=dict(dev=spec['dev'],validation=spec['validation'],records={side:spec[side] for side in ('before','after')},identity=identity),
   diagnostics=diagnostics,hypothesis=dict(kind='unverified hypothesis',text=result['hypothesis'],failure_case_ids=result['failure_case_ids']),
   candidate=dict(target=target,original_sha256=result['original_sha256'],candidate_sha256=result['candidate_sha256'],diff=diff),
   observations=card,target_missing=dict(before=missing_before,after=missing_after),neighbor_new_wrong=neighbor,
   target_overselection={side:[q.case_id for q in pairs if target not in labels[q.case_id].allowed and getattr(q,side)==target] for side in ('before','after')},
   populations=dict(target_required=[cid for cid,label in labels.items() if label.allowed=={target}],target_disallowed=[cid for cid,label in labels.items() if target not in label.allowed],all_cases=list(labels)),
   cost=dict(status='fixed mock estimate only; validation cost unestimated',proposal_estimate_usd=sum(r.get('actual_usd',0) for r in ledger['calls']),validation_usd=None,unknown_reserved_usd=sum(r['reserved_usd'] for r in ledger['calls'] if r['status']=='uncertain')),
   publication=dict(**eval_stage2.qualification('pilot','fixed-recorded',card['exit']==0),preview_available=True,waiting_reasons=['fixed recorded pilot is not eligible for publication; formal live strict evidence and separate exact-diff approval required']),
   rescore=['whet-skills','improve','experiment','--out',str(out),'--rescore'])
  state.finish(run_id,report);store.export(out/'proposal.diff',diff.encode());store.export(out/'proposal.json',report)
  return report,card['exit']


def rescore(out):
 """Read-only replay of the committed measurement, never reopen external records."""
 import sqlite3
 from . import experiment_store as store
 db=sqlite3.connect((store.ROOT/'experiments.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
 try:
  row=db.execute('SELECT run,report,validation FROM runs WHERE output=?',(str(eval_stage2.regular(out)),)).fetchone()
  if not row or not row[1] or not row[2]:raise ValueError('complete original measurement required')
  run,raw,validation=row;report=json.loads(raw)
  if Path(out,'proposal.json').read_text()!=p.encoded(report)+'\n':raise ValueError('measurement export changed')
  observations={}
  for side,body in db.execute('SELECT side,body FROM observations WHERE run=?',(run,)):
   r=json.loads(body)
   if r['status']!='ok':raise ValueError('incomplete original observation')
   observations[r['round_number'],side,r['case_id']]=r['selection']
  scored=eval_stage2.score(json.loads(validation),observations,1,set(report['provenance']['identity']['catalog']))
  if scored!=report['observations']:raise ValueError('original score mismatch')
  return dict(experiment_id=run,source='immutable original snapshots; read-only rescore',observations=scored)
 finally:db.close()


def cli(argv):
 parser=argparse.ArgumentParser(prog='whet-skills improve experiment')
 parser.add_argument('--spec',type=Path);parser.add_argument('--out',type=Path,required=True)
 parser.add_argument('--rescore',action='store_true')
 a=parser.parse_args(argv)
 try:
  if a.rescore:
   result=rescore(a.out);code=result['observations']['exit']
  else:
   if a.spec is None:raise ValueError('--spec required')
   spec=p.read(a.spec);spec['_path']=str(a.spec.resolve());result,code=execute(spec,a.out)
  print(p.encoded(result));return code
 except (ValueError,OSError,KeyError,TypeError,sqlite3.Error) as exc:
  code=exc.code if isinstance(exc,RunStopped) else 3 if isinstance(exc,p.BudgetError) else 4 if isinstance(exc,p.ProviderError) else 2
  print(json.dumps(dict(error=str(exc),exit_code=code)),file=sys.stderr);return code
