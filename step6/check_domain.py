"""Independent raw CSV/event expectations against every exported date/skill view."""
import argparse,json,csv,math
from pathlib import Path
from local_inputs import native_manifest
p=argparse.ArgumentParser();p.add_argument('--index',type=Path,required=True);p.add_argument('--export',type=Path,required=True);a=p.parse_args();R=Path(__file__).resolve().parents[1];idx=json.loads((R/a.index).read_text());manifest=(R/a.index).resolve().parents[1]/idx['manifest'];spec=native_manifest(R,manifest);doc=json.loads((R/a.export).read_text());events=json.loads(Path(spec['events']).read_text());folder=Path(spec['comparison']['path']).parent/'comparison/changes';current=list(csv.DictReader((folder/'current/cases.csv').open()));first={r['case_id']:r for r in csv.DictReader((folder/'first/cases.csv').open())};expected_alias={r['case_id']:f'CMP-C{i+1}' for i,r in enumerate(current)};event_alias={r['event_id']:f'RUN-X{i+1}' for i,r in enumerate(events)};comparisons=0
for key,v in doc['views'].items():
 gid,date,skill=key.split('|');g=next(g for g in spec['groups'] if g['id']==gid);scopes=[s for s in g['scopes'] if not skill or s['skill_id']==skill];lo,hi=v['scope']['start'],v['scope']['end'];raw=[r for r in events if any(all(r[k]==val for k,val in s.items()) for s in scopes)];fin=[r for r in raw if r['kind']=='finish' and lo<=r['ts']<hi];starts=[r for r in raw if r['kind']=='start' and lo<=r['ts']<hi];m=v['totals']['metrics'] or v['totals']['observed_metrics']
 if m:
  assert (m['starts'],m['completed'],m['successes'],m['failures'])==(len(starts),len(fin),sum(r['status']=='ok' for r in fin),sum(r['status']=='error' for r in fin)),key;comparisons+=4
  lat=sorted(r['latency_ms'] for r in fin if r['latency_ms'] is not None)
  assert (m['p50'],m['p95'],m['latency_observations'])==((lat[math.ceil(len(lat)*.5)-1],lat[math.ceil(len(lat)*.95)-1],len(lat)) if lat else (None,None,0)),key;comparisons+=3
 eval=v['evaluation']
 if eval:
  rows=[r for r in current if not skill or skill in r['allowed'].split('|') or skill in (r['before'],r['after'])];assert len(rows)==len(eval['cases'])
  for raw,c in zip(rows,eval['cases']):
   assert (c['alias'],c['allowed'],c['before'],c['after'])==(expected_alias[raw['case_id']],raw['allowed'].split('|'),raw['before'],raw['after']);assert c['alias']!=raw['case_id'];comparisons+=5
  assert (eval['official']['total'],eval['official']['before'],eval['official']['after'])==(len(rows),sum(r['before'] in r['allowed'].split('|') for r in rows),sum(r['after'] in r['allowed'].split('|') for r in rows));comparisons+=3
  common=[r for r in rows if r['case_id'] in first and r['request_version']==first[r['case_id']]['request_version']];assert (eval['common']['total'],eval['common']['current'],eval['common']['original'])==(len(common),sum(r['after'] in r['allowed'].split('|') for r in common),sum(r['after'] in first[r['case_id']]['allowed'].split('|') for r in common));comparisons+=3
 for action in v['rows']:
  if action['tab']=='usage':
   expected={event_alias[r['event_id']]:r for r in fin if r['skill_id']==action['skill'] and r['status']=='error'}
   for detail in action['detail']:
    if detail['status']=='error':assert detail['id'] in expected and detail['ts']==expected[detail['id']]['ts'];comparisons+=2
  assert action['skill'] in v['scope']['skills'];assert spec['display_names'][action['skill']] in doc['catalog'].values();comparisons+=2
text=json.dumps(doc,ensure_ascii=False)
for marker in ['person-alice','SYNTHETIC_BODY_MARKER','/Users/','/private/']:assert marker not in text
print(json.dumps(dict(views=len(doc['views']),independent_comparisons=comparisons,differences=0,registered_names=doc['catalog']),ensure_ascii=False))
