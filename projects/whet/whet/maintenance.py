"""Read-only local collection contract. Input declarations never certify production."""
import json,re
from datetime import datetime,timedelta
from pathlib import Path
from decimal import Decimal
from .telemetry import Store,timestamp
from .project import context
from .sandbox import classify

def inspect(a):
 root,cfg,catalog=context(a.dir)
 timestamp(a.start);timestamp(a.end)
 start=datetime.strptime(a.start,'%Y-%m-%dT%H:%M:%SZ');end=datetime.strptime(a.end,'%Y-%m-%dT%H:%M:%SZ')
 if end-start!=timedelta(days=30):raise ValueError()
 from .evidence_contract import not_future,SIMULATION_PROVENANCE
 not_future(a.end)
 for value in (a.environment,a.collector):
  if not re.fullmatch(r'[a-z0-9-]{1,40}',value):raise ValueError()
 if a.source not in ('ops','mock'):raise ValueError()
 evidence=None
 if a.evidence:
  # Strict projection, no raw text copied to output or DB.
  evidence=json.loads(a.evidence.read_text())
  if set(evidence)!={'project_id','start','end','source','environment','collector','provenance','gaps','registry'}:raise ValueError()
  for k,v in [('project_id',cfg['project_id']),('start',a.start),('end',a.end),('source',a.source),('environment',a.environment),('collector',a.collector)]:
   if evidence[k]!=v:raise ValueError()
  if evidence['provenance'] not in ('synthetic','user-declared'):raise ValueError()
  if type(evidence['gaps']) is not list:raise ValueError()
  for gap in evidence['gaps']:
   if set(gap)!= {'start','end'}:raise ValueError()
   timestamp(gap['start']);timestamp(gap['end'])
   if not a.start<=gap['start']<gap['end']<=a.end:raise ValueError()
  if set(evidence['registry'])!=set(catalog):raise ValueError()
 with Store(Path(a.db),readonly=True,project=a.dir) as store:
  rows=store.db.execute('SELECT skill_id,version,status,model,tokens_in,tokens_out FROM events WHERE ts>=? AND ts<? AND source=?',(a.start,a.end,a.source)).fetchall()
  cost_rows=store.costs(a.start,a.end)
 result=[]
 for skill in sorted(catalog):
  state=evidence['registry'][skill] if evidence else None
  observed=[r for r in rows if r[0]==skill]
  calls=[r for r in observed if not state or r[1]==state['version']]
  costs=[r for r in cost_rows if r['source']==a.source and r['skill_id']==skill and (not state or r['version']==state['version'])]
  known=sum((Decimal(r['cost_usd']) for r in costs if r['cost_usd'] is not None),Decimal(0))
  unknown=[r['model'] for r in costs if r['cost_usd'] is None]
  cost=str(known) if not unknown else None
  complete=False;decision='유보';reason='collection evidence unavailable'
  if state:
   if set(state)!={'version','active','protected','registered','cap'}:raise ValueError()
   if type(state['active']) is not bool or type(state['protected']) is not bool or not re.fullmatch(r'v[0-9]{1,4}(?:\.[0-9]{1,4}){0,2}',state['version']):raise ValueError()
   complete=not evidence['gaps'] and all(r[1]==state['version'] for r in observed)
   # Only synthetic evidence exercises the rule; declarations remain unverified.
   usable=complete and evidence['provenance']=='synthetic'
   value=classify(dict(start=a.start[:10],end=a.end[:10],as_of=a.end[:10],registered=state['registered'],collection_ok=usable,protected=state['protected'],calls=len(calls),successes=sum(r[2]=='ok' for r in calls),cost=cost,cap=state['cap']))
   if unknown and value['decision']=='유지':value['decision']='유보'
   decision=value['decision'] if state['active'] else '비활성';reason='synthetic local rule' if usable else 'unverified declaration or collection gap/version mismatch'
  result.append(dict(skill_id=skill,version=state['version'] if state else None,active=state['active'] if state else None,protected=state['protected'] if state else None,calls=len(calls),successes=sum(r[2]=='ok' for r in calls),success_rate=sum(r[2]=='ok' for r in calls)/len(calls) if calls else None,cost_usd=cost,known_cost_usd=str(known),unpriced_models=unknown,cost_status='부분 미산정' if unknown else '산정',observed_calls=len(observed),version_mismatch_calls=len(observed)-len(calls),collection_complete=complete,decision=decision,reason=reason))
 return dict(manual_records=None,event_origins=['legacy'],simulation=True,operational_30_days_verified=False,evidence_provenance=SIMULATION_PROVENANCE,project_id=cfg['project_id'],period=[a.start,a.end],source=a.source,environment=a.environment,collector=a.collector,provenance=evidence['provenance'] if evidence else 'unknown',actual_measurement=False,collection_complete=bool(result) and all(r['collection_complete'] for r in result),external_adapter='waiting: no two-team evidence',recommendations=result)

def inspect_snapshot(snapshot, *, registered, protected, cap, collection_ok):
 """Shared snapshot policy adapter; caller must revalidate against its ledger."""
 m=snapshot.get('observed_metrics') or {}
 if collection_ok:
  from .execution import maintenance_evidence
  return classify(maintenance_evidence(snapshot,registered=registered,protected=protected,cap=cap,simulation=True,now_value=snapshot['end']))
 from .sandbox import POLICY_VERSION,POLICY_FINGERPRINT
 return classify(dict(start=snapshot['start'][:10],end=snapshot['end'][:10],as_of=snapshot['end'][:10],registered=registered,protected=protected,collection_ok=collection_ok,calls=m.get('completed',0),successes=m.get('successes',0),cost=m.get('cost_total_usd'),cap=cap,snapshot_id=snapshot.get('snapshot_id'),scope=snapshot['scope'],policy_version=POLICY_VERSION,policy_fingerprint=POLICY_FINGERPRINT))
