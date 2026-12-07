"""Shared dashboard/replay adapter over the existing execution and impact authorities."""
from contextlib import contextmanager
from pathlib import Path
import tempfile,json
from .execution import Ledger,aggregate
from .telemetry import Store
from .public_projection import aliases,impact as project_impact
from . import step5

def details(snapshot,mapping):
 attempts=snapshot.get('attempts',[]);finished={(r['task_id'],r['attempt_id']) for r in attempts if r['kind']=='finish'}
 errors=[dict(id=mapping[r['event_id']],ts=r['ts'],status=r['status'],origin=r.get('record_origin','manual-record')) for r in attempts if r['kind']=='finish' and r['status']=='error']
 unresolved=[r for r in attempts if r['kind']=='start' and (r['task_id'],r['attempt_id']) not in finished]+snapshot.get('carried_attempts',[])
 return errors+[dict(id=mapping[r['event_id']],ts=r['ts'],status='미완료',origin=r.get('record_origin','manual-record')) for r in unresolved]

@contextmanager
def opened(spec,read):
 events=read(spec['events'])
 with tempfile.TemporaryDirectory(prefix='dashboard-replay-',dir=Path(__file__).resolve().parents[1]/'.tmp') as tmp:
  project=Path(tmp)
  from .project import digest
  (project/'project.json').write_text(json.dumps(dict(project_id=spec['project_id'],catalog=spec['catalog'],catalog_fingerprint=digest(spec['catalog']))))
  with Store(project/'events.db',project=project,execution=True) as store:
   ledger=Ledger(store,spec['registry'])
   for row in events:ledger.validate(row)
   for row in events:ledger.ingest(row)
   yield ledger,events

def impact_result(spec,group,ledger,read):
 from .project import digest
 raw=read(spec['impact']['path']);target=raw['target'];scope=next(s for s in group['scopes'] if s['skill_id']==target)
 snapshot=ledger.snapshot(scope,group['start'],group['end']);effective=dict(raw,coverage_complete=snapshot['state']=='complete');result=step5.impact(effective)
 identity=dict(effective)
 for side in ['before_file','after_file']:
  if isinstance(identity.get(side),dict):identity[side]={k:v for k,v in identity[side].items() if k!='path'}
 result.update(target=target,catalog_hash=digest(spec['catalog']),original_labels=raw['labels'],input_fingerprint=digest(identity),scope_fingerprint=digest(group),policy=step5.POLICY)
 return result,snapshot,raw.get('coverage_complete')

def replay_result(spec,view,kind,read):
 from .project import digest
 group_id,date,skill=view.split('|');g=next(g for g in spec['groups'] if g['id']==group_id)
 from datetime import datetime,timedelta
 if date:
  datetime.strptime(date,'%Y-%m-%d');lo=max(date+'T00:00:00Z',g['start']);hi=min((datetime.strptime(date,'%Y-%m-%d')+timedelta(days=1)).strftime('%Y-%m-%dT00:00:00Z'),g['end'])
 else:lo,hi=g['start'],g['end']
 selected=[s for s in g['scopes'] if not skill or s['skill_id']==skill]
 if not selected or lo>=hi:raise ValueError('no scope')
 with opened(spec,read) as (ledger,events):
  mapping=aliases([r['event_id'] for r in events],'RUN-X');totals=aggregate(ledger,selected,lo,hi)
  scope=dict(group=g['id'],start=lo,end=hi,skills=[s['skill_id'] for s in selected]);scope_fingerprint=digest(dict(group=g,date=date,skills=selected))
  if kind=='execution':
   rows=[];cases=[]
   for s in selected:
    snap=ledger.snapshot(s,lo,hi);m=snap.get('metrics') or snap.get('observed_metrics');ds=details(snap,mapping)
    cases.extend(dict(alias=mapping[r['event_id']],ts=r['ts'],kind=r['kind'],status=r['status'],skill=s['skill_id']) for r in snap.get('attempts',[]))
    cases.extend(dict(alias=mapping[r['event_id']],ts=r['ts'],kind='carried-start',status='미완료',skill=s['skill_id']) for r in snap.get('carried_attempts',[]))
    if m and (m['failures'] or m['incomplete']):rows.append(dict(skill=s['skill_id'],detail=ds))
   return dict(scope=scope,scope_fingerprint=scope_fingerprint,totals=totals,rows=rows,cases=cases)
  if date or spec.get('impact',{}).get('group')!=g['id']:raise ValueError('impact outside scope')
  result,snapshot,declared=impact_result(spec,g,ledger,read)
  if skill and skill!=result['target']:raise ValueError('impact target outside selection')
  projected,mapping=project_impact(result)
  return dict(scope=scope,scope_fingerprint=scope_fingerprint,impact=projected,coverage=dict(declared=declared,effective=snapshot['state']=='complete',state=snapshot['state']),cases=[dict(alias=mapping[k],allowed=v['allowed'],forbidden=v.get('forbidden',[])) for k,v in result['original_labels'].items()])
