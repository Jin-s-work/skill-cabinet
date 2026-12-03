import json, subprocess, sys, tempfile, unittest, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
START='2026-11-01T00:00:00Z'; END='2026-12-01T00:00:00Z'
class Acceptance(unittest.TestCase):
 def cli(self,*args):
  p=subprocess.run([sys.executable,'-m','whet',*map(str,args)],cwd=ROOT,capture_output=True,text=True)
  self.assertEqual(p.returncode,0,p.stderr);return p.stdout
 def setup_project(self,d):
  p=Path(d)/'project';self.cli('project','init','--dir',p,'--skills',ROOT/'skills')
  cfg=json.loads((p/'project.json').read_text())
  e=dict(project_id=cfg['project_id'],start=START,end=END,source='mock',environment='isolated',collector='acceptance',provenance='synthetic',gaps=[],registry={s:dict(version='v1',active=True,protected=False,registered='2026-10-01',cap='0.001') for s in cfg['catalog']})
  events=[dict(event_id=str(uuid.uuid4()),ts=START,source='mock',skill_id='doc-summary',version='v1',model='local-a',status='ok',latency_ms=1,tokens_in=100,tokens_out=20,error_code=None) for _ in range(20)]
  f=Path(d)/'events.jsonl';f.write_text(''.join(json.dumps(x)+'\n' for x in events));self.cli('adapter','--project',p,'--db',p/'events.db','--events',f)
  return p,e
 def inspect(self,p,e):
  f=p/'evidence.json';f.write_text(json.dumps(e))
  return json.loads(self.cli('project','maintenance','--dir',p,'--db',p/'events.db','--start',START,'--end',END,'--source','mock','--environment','isolated','--collector','acceptance','--evidence',f))
 def test_cost_cli(self):
  with tempfile.TemporaryDirectory() as d:
   p,e=self.setup_project(d);self.cli('report','--project',p,'--db',p/'events.db','--start',START,'--end',END)
   self.assertIn('0.0028',next((p/'reports').glob('*.html')).read_text())
   r=next(x for x in self.inspect(p,e)['recommendations'] if x['skill_id']=='doc-summary')
   self.assertEqual(r['cost_usd'],'0.0028');self.assertEqual(r['decision'],'개선')
 def test_complete_cli(self):
  with tempfile.TemporaryDirectory() as d:
   p,e=self.setup_project(d);e['registry']['doc-summary']['version']='v2'
   first=self.inspect(p,e);self.assertFalse(first['collection_complete'])
   e['registry']=dict(reversed(list(e['registry'].items())))
   self.assertEqual(first,self.inspect(p,e))
 def test_policy_edges(self):
  from whet.telemetry import Store
  with tempfile.TemporaryDirectory() as d:
   p,e=self.setup_project(d)
   def row():return next(x for x in self.inspect(p,e)['recommendations'] if x['skill_id']=='doc-summary')
   e['registry']['doc-summary']['cap']='0.0028';self.assertEqual(row()['decision'],'유지')
   with Store(p/'events.db',project=p) as s:
    s.db.execute("UPDATE events SET model='local-b' WHERE rowid<=10");s.db.commit()
   self.assertEqual(row()['cost_usd'],'0.0052')
   with Store(p/'events.db',project=p) as s:
    s.db.execute("UPDATE events SET model='unregistered' WHERE rowid=1");s.db.commit()
   r=row();self.assertIsNone(r['cost_usd']);self.assertEqual(r['known_cost_usd'],'0.00482');self.assertEqual(r['decision'],'유보')
   e['gaps']=[dict(start=START,end=END)];self.assertFalse(self.inspect(p,e)['collection_complete']);self.assertEqual(row()['decision'],'유보')
   e['gaps']=[]
   with Store(p/'events.db',project=p) as s:
    s.db.execute("UPDATE events SET status='error',error_code='timeout'");s.db.commit()
   self.assertEqual(row()['decision'],'개선')
   z=next(x for x in self.inspect(p,e)['recommendations'] if x['skill_id']=='mail-send');self.assertEqual(z['calls'],0)
   e['registry']['mail-send']['protected']=True
   self.assertEqual(next(x for x in self.inspect(p,e)['recommendations'] if x['skill_id']=='mail-send')['decision'],'유지')
 def test_demo(self):
  from whet.cli import demo_inputs
  from whet.catalog import read_catalog
  from whet.evaluation import compare,RunStopped
  cat=read_catalog(ROOT/'skills')
  for scenario,code in [('baseline',1),('improved',0),('unexpected-none',1),('provider-error',4)]:
   p=subprocess.run([sys.executable,'-m','whet','demo','--scenario',scenario],cwd=ROOT,capture_output=True,text=True);self.assertEqual(p.returncode,code,p.stderr)
   cases,rounds,b,a=demo_inputs(cat,scenario)
   if scenario=='provider-error':
    with self.assertRaises(RunStopped):compare(cases,rounds,b,a,set(cat)|{'NONE'})
    continue
   rows=compare(cases,rounds,b,a,set(cat)|{'NONE'});r={x.case_id:x for x in rows}
   self.assertEqual(r['dev-seed-03'].category,'정답 유지')
   if scenario=='baseline':self.assertEqual(r['dev-seed-10'].category,'새 오답');self.assertIn(r['dev-seed-04'].before,cases['dev-seed-04'].forbidden);self.assertFalse(r['dev-seed-04'].forbidden)
   if scenario=='unexpected-none':self.assertEqual(r['dev-seed-10'].after,'NONE')
 def test_scope_and_body_projection(self):
  from whet.telemetry import Store,report
  marker='BODY_CANARY_S1_72819'
  with tempfile.TemporaryDirectory() as d:
   p,e=self.setup_project(d)
   with Store(p/'events.db',project=p) as s:
    s.db.execute('PRAGMA journal_mode=WAL')
    base=dict(event_id=str(uuid.uuid4()),ts=END,source='mock',skill_id='doc-summary',version='v1',model='local-a',status='ok',latency_ms=1,tokens_in=100,tokens_out=20,error_code=None,request=marker,answer=marker,error_body=marker)
    s.ingest(base)
    s.ingest(dict(base,event_id=str(uuid.uuid4()),ts=START,source='ops'))
    s.ingest(dict(base,event_id=str(uuid.uuid4()),ts=START,version='v2'))
    for f in p.glob('events.db*'):self.assertNotIn(marker.encode(),f.read_bytes())
    rows=[r for r in s.summary(START,END) if r['source']=='mock' and r['version']=='v1']
    costs=[r for r in s.costs(START,END) if r['source']=='mock' and r['version']=='v1']
    html=report(s,START,END,rows=rows,cost_rows=costs)
    self.assertNotIn(marker,html);self.assertIn('20/20',html);self.assertIn('0.0028',html)
   r=next(x for x in self.inspect(p,e)['recommendations'] if x['skill_id']=='doc-summary')
   self.assertEqual(r['calls'],20);self.assertEqual(r['version_mismatch_calls'],1);self.assertEqual(r['cost_usd'],'0.0028');self.assertFalse(r['collection_complete'])
