import copy,json,tempfile,uuid,hashlib
from pathlib import Path
from whet import step5 as m
from whet.execution import Ledger,digest
from whet.telemetry import Store,SKILLS
from test_execution import S,event,uid

def pin(d,folder,before=None,after=None):
 folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
 active={k for k,v in d['registry'].items() if v['active']}
 for side,rows in [('before',before or {'r':'doc-summary','u':'calendar-read'}),('after',after or {'r':'action-extract','u':'calendar-read'})]:
  cat={k:v for k,v in d['catalog'].items() if k in active and (side=='before' or k!=d['target'])}
  obs=dict(catalog_hash=digest(cat),registry_hash=digest(d['registry']),labels_hash=digest(d['labels']),source='independent-fixed-synthetic',side=side,state='complete',settings={'model':'fixed-doc-r2','temperature':0},rows=rows)
  p=folder/(side+'.json');p.write_text(json.dumps(obs,sort_keys=True));d[side+'_file']={'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
 return d

def fixture():
 m.LAB_ROOT.mkdir(parents=True,exist_ok=True)
 ident=str(uuid.uuid4());lab=m.LAB_ROOT/ident;lab.mkdir(mode=0o700)
 scopes=[dict(S,skill_id=k) for k in SKILLS];reg=dict(schema_version=2,scopes=scopes);snaps={}
 with Store(lab/'events.db') as st:
  l=Ledger(st,reg)
  for scope in scopes:
   for kind,ts in [('coverage-start','2026-11-01T00:00:00Z'),('coverage-end','2026-12-01T00:00:00Z')]:
    e=event(uid(scope['skill_id']+kind),scope['skill_id'],kind);e.update(scope);e['ts']=ts;l.ingest(e)
   snaps[scope['skill_id']]=l.snapshot(scope,'2026-11-01T00:00:00Z','2026-12-01T00:00:00Z')
 states={v['skill_id']:dict(scope=v,version='v1',active=True,protected=False,registered='2026-10-01',cap='1') for v in scopes}
 impact=pin(dict(catalog={k:k for k in SKILLS},registry=copy.deepcopy(states),target='doc-summary',labels={'r':{'allowed':['doc-summary','action-extract'],'forbidden':['mail-send']},'u':{'allowed':['calendar-read'],'forbidden':['mail-send']}},coverage_complete=True),lab/'inputs')
 d=dict(test_only=True,lab_id=ident,db=str(lab/'events.db'),policy=m.POLICY,observation_registry=reg,registry=states,snapshots=snaps,impact=impact)
 return lab,d

def rollback_input(d,result):
 state=result['state']
 return dict(test_only=True,lab_id=d['lab_id'],generation=state['generation'],receipt_id=state['receipt']['id'])
