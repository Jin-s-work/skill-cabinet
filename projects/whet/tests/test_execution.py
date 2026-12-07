import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from whet.execution import Ledger,render,correlated
from whet.telemetry import Store,EventConflict,ROOT
S=dict(project_id='p',environment='test',collector='local',collector_version='v1',skill_id='doc-summary',version='v1',source='synthetic-abc')
def uid(s):return str(uuid.uuid5(uuid.NAMESPACE_URL,str(s)))
def registry():return dict(schema_version=2,scopes=[dict(S)])
def event(e,t,kind,day=1):
 return dict(S,event_id=uid(e),task_id=uid(t),attempt_id=uid(t),correlation_id=None,ts=f'2026-12-{day:02}T00:00:00Z',kind=kind,status='ok' if kind=='finish' else None,model='local-a',latency_ms=None,tokens_in=None,tokens_out=None)
def abc():
 rows=[event('e0','window','coverage-start'),event('e1','window','coverage-end',3),event('e2','a','start'),event('e3','b','start'),event('e4','c','start')]
 a=event('e5','a','finish');a.update(latency_ms=100,tokens_in=100,tokens_out=20)
 b=event('e6','b','finish');b.update(status='error',latency_ms=300,tokens_in=20,tokens_out=10,model='local-unpriced')
 rows[3]['model']='local-unpriced'
 return rows+[a,b]
class ExecutionContract(unittest.TestCase):
 def test_indexed_attempt_lookup_upgrades_previous_ledger(self):
  for entry in abc():
   self.l.ingest(entry)
  before = self.snap()
  query = "SELECT payload FROM execution_events WHERE json_extract(payload,'$.attempt_id')=?"
  self.store.db.execute('DROP INDEX IF EXISTS execution_attempt_id')
  self.store.db.commit()
  with Store(self.path, readonly=True) as store:
   self.assertEqual(Ledger(store, registry(), readonly=True).snapshot(S, before['start'], before['end']), before)
   self.assertIsNone(store.db.execute("SELECT name FROM sqlite_master WHERE name='execution_attempt_id'").fetchone())
  self.l = Ledger(self.store, registry())
  plan = self.store.db.execute('EXPLAIN QUERY PLAN ' + query, (uid('a'),)).fetchall()
  self.assertTrue(any('SEARCH' in row[-1] and 'execution_attempt_id' in row[-1] for row in plan), plan)
  self.assertEqual(self.l.ingest(abc()[-1]), 'duplicate')
  with self.assertRaises(EventConflict):
   self.l.ingest(dict(abc()[-1], tokens_in=999))
  self.assertEqual(self.snap(), before)

 def test_scope_index_rejects_out_of_range_before_writing(self):
  data = Path(self.tmp.name)
  scopes = data / 'registry.json'
  scopes.write_text(json.dumps(registry()))
  for index in (-1, 1):
   for action in ('snapshot', 'invoke'):
    db = self.path if action == 'snapshot' else data / 'absent.db'
    cmd = [sys.executable, '-B', '-m', 'whet', 'execution', action, '--db', str(db),
           '--registry', str(scopes), '--scope-index', str(index),
           '--start', '2026-12-01T00:00:00Z', '--end', '2026-12-02T00:00:00Z']
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    self.assertEqual(p.returncode, 2, (action, index, p.stdout))
    self.assertEqual(p.stdout, '')
    if action == 'invoke':
     self.assertFalse(db.exists())
 def setUp(self):
  (ROOT/'.tmp').mkdir(exist_ok=True);self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'.tmp');self.addCleanup(self.tmp.cleanup)
  self.path=Path(self.tmp.name)/'events.db';self.store=Store(self.path);self.addCleanup(self.store.db.close);self.l=Ledger(self.store,registry())
 def snap(self,a=1,b=2):return self.l.snapshot(S,f'2026-12-{a:02}T00:00:00Z',f'2026-12-{b:02}T00:00:00Z')
 def test_oracle(self):
  for r in abc():self.l.ingest(r)
  a=self.snap();expected=dict(starts=3,completed=2,successes=1,failures=1,incomplete=1,success_rate=.5,p50=100,p95=300,tokens_in=120,tokens_out=30,cost_lower_usd='0.00014',cost_total_usd=None)
  self.assertEqual({k:a['metrics'][k] for k in expected},expected)
  self.assertEqual(self.snap(2,3)['metrics']['starts'],0);self.assertIsNone(self.snap(3,4)['metrics']);self.assertIsNone(self.snap(3,4)['observed_metrics']);self.assertFalse(a['maintenance']['eligible'])
 def test_duplicate_never_invokes(self):
  calls=[];kw=dict(task_id=uid('task'),attempt_id=uid('attempt'))
  self.l.invoke(S,lambda:calls.append(1),**kw);self.assertEqual(self.l.invoke(S,lambda:calls.append(2),**kw)['state'],'duplicate');self.assertEqual(calls,[1])
  with Store(self.path) as st:self.assertEqual(Ledger(st,registry()).invoke(S,lambda:calls.append(3),**kw)['state'],'duplicate')
  self.assertEqual(calls,[1])
 def test_finish_write_failure_no_chain(self):
  def fail():raise ValueError('PRIVATE_EXCEPTION')
  original=self.l._ingest
  self.l._ingest=lambda *x:(_ for _ in ()).throw(ValueError('PRIVATE_WRITE'))
  with self.assertRaises(RuntimeError) as ctx:self.l.invoke(S,fail)
  import traceback
  self.assertNotIn('PRIVATE', ''.join(traceback.format_exception(ctx.exception)))
  self.assertIsNone(ctx.exception.__context__)
  self.l._ingest=original
 def test_causality(self):
  for change in ({},{'correlation_id':uid('corr')},{'model':'local-b'},{'environment':'other'}):
   with self.subTest(change=change):
    with self.assertRaises(ValueError):self.l.ingest(dict(event('finish','task','finish'),**change))
  self.l.ingest(event('start','task','start',2))
  with self.assertRaises(ValueError):self.l.ingest(event('finish','task','finish',1))
 def test_scope_and_correlation_mismatch(self):
  self.l.ingest(event('s','task','start'))
  for change in ({'model':'local-b'},{'correlation_id':uid('corr')}):
   with self.assertRaises(ValueError):self.l.ingest(dict(event('f','task','finish'),**change))
 def test_incomplete_not_zero(self):
  for r in abc()[:2]+[event('s','task','start')]:self.l.ingest(r)
  m=self.snap()['metrics'];self.assertEqual(m['incomplete'],1);self.assertIsNone(m['tokens_in']);self.assertIsNone(m['cost_total_usd'])
 def test_partial_null(self):
  self.l.ingest(event('s','task','start'));self.l.ingest(event('f','task','finish'))
  x=self.snap();self.assertEqual(x['state'],'partial');self.assertIsNone(x['metrics']);self.assertEqual(x['observed_metrics']['completed'],1)
 def test_scope_values_private(self):
  other=Path(self.tmp.name)/'private.db';r=registry();r['scopes'][0]['collector']='PRIVATE_TEXT'
  with Store(other) as st:
   l=Ledger(st,r);l.ingest(dict(event('s','task','start'),collector='PRIVATE_TEXT'))
   x=l.snapshot(r['scopes'][0],'2026-12-01T00:00:00Z','2026-12-02T00:00:00Z')
   self.assertNotIn('PRIVATE_TEXT',render(x));self.assertNotIn('PRIVATE_TEXT',str(st.db.execute('SELECT * FROM execution_registry').fetchall()))
  self.assertNotIn(b'PRIVATE_TEXT',other.read_bytes())
 def test_end_boundary_and_mixed_scopes(self):
  r=registry();r['scopes'] += [dict(S,environment='other'),dict(S,version='v2')]
  other=Path(self.tmp.name)/'mixed.db'
  with Store(other) as st:
   l=Ledger(st,r)
   for i,scope in enumerate(r['scopes']):
    l.ingest(dict(event(f's{i}',f't{i}','start'),**scope));l.ingest(dict(event(f'f{i}',f't{i}','finish',2),**scope))
   x=l.snapshot(S,'2026-12-01T00:00:00Z','2026-12-02T00:00:00Z');self.assertEqual(x['observed_metrics']['starts'],1);self.assertEqual(x['observed_metrics']['completed'],0);self.assertEqual(x['observed_metrics']['incomplete'],1)
 def test_replay_conflict(self):
  r=event('s','task','start');self.assertEqual(self.l.ingest(r),'inserted');self.assertEqual(self.l.ingest(r),'duplicate')
  with self.assertRaises(EventConflict):self.l.ingest(dict(r,ts='2026-12-02T00:00:00Z'))
 def test_ids_and_extra_fields(self):
  for r in (dict(event('s','t','start'),body='secret'),dict(event('s','t','start'),task_id='free-text')):
   with self.assertRaises(ValueError):self.l.ingest(r)
 def test_legacy_read_only(self):
  other=Path(self.tmp.name)/'old.db'
  with Store(other):pass
  with sqlite3.connect(other) as c:c.execute('DROP TABLE store_schema')
  c.close()
  before=other.read_bytes()
  with Store(other,readonly=True) as st:self.assertEqual(Ledger(st,registry(),readonly=True).snapshot(S,'2026-12-01T00:00:00Z','2026-12-02T00:00:00Z')['state'],'legacy-unobserved')
  self.assertEqual(before,other.read_bytes())
 def test_join(self):
  self.assertFalse(correlated(S,S));self.assertTrue(correlated(dict(S,correlation_id=uid('c')),dict(S,correlation_id=uid('c'))))
 def test_eligible_thirty_days(self):
  a=event('c0','window','coverage-start');a['ts']='2026-11-01T00:00:00Z'
  b=event('c1','window','coverage-end');b['ts']='2026-12-01T00:00:00Z'
  self.l.ingest(a);self.l.ingest(b)
  x=self.l.snapshot(S,a['ts'],b['ts']);self.assertTrue(x['maintenance']['eligible']);self.assertEqual(x['maintenance']['calls'],0)
 def test_parallel_invoke_claim(self):
  from concurrent.futures import ThreadPoolExecutor
  counter=Path(self.tmp.name)/'counter'
  def invoke(_):
   with Store(self.path) as st:
    l=Ledger(st,registry())
    def handler():
     with counter.open('a') as f:f.write('executed\n')
    return l.invoke(S,handler,task_id=uid('t'),attempt_id=uid('at'))['state']
  with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(invoke,range(4)))
  self.assertEqual(results.count('completed'),1);self.assertEqual(counter.read_text(),'executed\n')
 def test_stage5_adapter(self):
  from whet.execution import maintenance_evidence
  from whet.sandbox import classify
  a=event('c0','window','coverage-start');a['ts']='2026-11-01T00:00:00Z'
  b=event('c1','window','coverage-end');b['ts']='2026-12-01T00:00:00Z'
  self.l.ingest(a);self.l.ingest(b);x=self.l.snapshot(S,a['ts'],b['ts'])
  with self.assertRaises(ValueError):maintenance_evidence(x,registered='2026-10-01',protected=False,cap='1')
  e=maintenance_evidence(x,registered='2026-10-01',protected=False,cap='1',simulation=True)
  self.assertEqual(classify(e)['decision'],'비활성 후보')
  x['metrics']['completed']=1
  with self.assertRaises(ValueError):maintenance_evidence(x,registered='2026-10-01',protected=False,cap='1',simulation=True)
 def test_project_binding_redaction_and_legacy_readonly(self):
  from whet.project import digest
  d=Path(self.tmp.name)/'project';d.mkdir();cat={'doc-summary':'PRIVATE_CATALOG_TEXT'}
  (d/'project.json').write_text(json.dumps(dict(project_id='PRIVATE_PROJECT_TEXT',catalog=cat,catalog_fingerprint=digest(cat))))
  r=registry();r['scopes'][0]['project_id']='PRIVATE_PROJECT_TEXT'
  with Store(d/'events.db',project=d) as st:
   Ledger(st,r)
   text=str(st.db.execute('SELECT * FROM project_binding').fetchall())+str(st.db.execute('SELECT * FROM execution_registry').fetchall())
   self.assertNotIn('PRIVATE_',text)
  with sqlite3.connect(d/'events.db') as c:c.execute('UPDATE project_binding SET binding=?',(json.dumps(dict(project_id='PRIVATE_PROJECT_TEXT',catalog=cat),sort_keys=True),))
  c.close()
  with Store(d/'events.db',project=d,readonly=True):pass
  with self.assertRaisesRegex(ValueError,'read-only'):Store(d/'events.db',project=d)
 def test_nova_registered_text_db_html(self):
  r=registry();r['scopes'][0].update(environment='PRIVATE_NOVA_ENV',collector='PRIVATE_NOVA_COLLECTOR',collector_version='PRIVATE_NOVA_COLLECTOR_VERSION',version='PRIVATE_NOVA_VERSION')
  other=Path(self.tmp.name)/'nova.db'
  with Store(other) as st:
   l=Ledger(st,r);l.ingest(dict(event('ns','nt','start'),**r['scopes'][0]))
   x=l.snapshot(r['scopes'][0],'2026-12-01T00:00:00Z','2026-12-02T00:00:00Z')
   self.assertNotIn('PRIVATE_NOVA',render(x));self.assertNotIn('PRIVATE_NOVA',str(st.db.execute('SELECT * FROM execution_registry').fetchall()))
  self.assertNotIn(b'PRIVATE_NOVA',other.read_bytes())
 def test_nova_finish_before_start_keeps_incomplete(self):
  self.l.ingest(event('s','t','start',2))
  with self.assertRaises(ValueError):self.l.ingest(event('f','t','finish',1))
  x=self.snap(2,3);self.assertEqual(x['observed_metrics']['incomplete'],1);self.assertEqual(x['observed_metrics']['completed'],0)
 def test_nova_argparse_no_original_stderr(self):
  import subprocess,sys
  for args in (['PRIVATE_NOVA_CHOICE'],['snapshot','--PRIVATE_NOVA_UNKNOWN','PRIVATE_NOVA_VALUE']):
   p=subprocess.run([sys.executable,'-m','whet','execution',*args],cwd=ROOT,capture_output=True,text=True)
   self.assertEqual(p.returncode,2);self.assertEqual(p.stdout,'');self.assertNotIn('PRIVATE_NOVA',p.stderr);self.assertNotIn('Traceback',p.stderr)
 def test_nova_empty_ingest_rejected(self):
  import subprocess,sys
  r=Path(self.tmp.name)/'registry.json';r.write_text(json.dumps(registry()));inp=Path(self.tmp.name)/'empty.json'
  for value in ({},[],{'private':'PRIVATE_NOVA'}):
   inp.write_text(json.dumps(value))
   p=subprocess.run([sys.executable,'-m','whet','execution','ingest','--db',str(self.path),'--registry',str(r),'--input',str(inp)],cwd=ROOT,capture_output=True,text=True)
   self.assertEqual(p.returncode,2);self.assertEqual(p.stdout,'');self.assertNotIn('PRIVATE_NOVA',p.stderr)
  self.assertEqual(self.store.db.execute('SELECT count(*) FROM execution_events').fetchone()[0],0)
 def test_nova_empty_correlation_no_join(self):
  for value in ('',None,' ','PRIVATE_NOVA', 'bad-uuid'):
   self.assertFalse(correlated(dict(S,correlation_id=value),dict(S,correlation_id=value)))
  self.assertFalse(correlated({'correlation_id':uid('c')},{'correlation_id':uid('c')}))
 def thirty(self, count=0):
  a=event('w0','window','coverage-start');a['ts']='2026-11-01T00:00:00Z'
  b=event('w1','window','coverage-end');b['ts']='2026-12-01T00:00:00Z'
  self.l.ingest(a);self.l.ingest(b)
  for i in range(count):
   a=event(f's{i}',f't{i}','start');a['ts']='2026-11-10T00:00:00Z'
   b=event(f'f{i}',f't{i}','finish');b['ts']=a['ts']
   self.l.ingest(a);self.l.ingest(b)
  return self.l.snapshot(S,'2026-11-01T00:00:00Z','2026-12-01T00:00:00Z')
 def test_r3_B1_unknown_cost_classify_hold(self):
  from whet.execution import maintenance_evidence
  from whet.sandbox import classify
  x=self.thirty(20);self.assertIsNone(x['metrics']['cost_total_usd'])
  e=maintenance_evidence(x,registered='2026-10-01',protected=False,cap='1',simulation=True)
  d=classify(e);self.assertEqual(d['decision'],'유보');self.assertEqual(d['snapshot_id'],x['snapshot_id']);self.assertEqual(d['scope'],x['scope']);self.assertEqual(d['policy_fingerprint'],e['policy_fingerprint']);self.assertEqual(classify(e)['decision_id'],d['decision_id'])
  e['policy_fingerprint']='wrong'
  with self.assertRaises(ValueError):classify(e)
 def test_r3_B2_explicit_empty_ids_rejected(self):
  calls=[]
  for ids in ({'task_id':''},{'attempt_id':''},{'task_id':'','attempt_id':''}):
   for _ in range(2):
    with self.assertRaises(ValueError):self.l.invoke(S,lambda:calls.append(1),**ids)
  self.assertEqual(calls,[]);self.assertEqual(self.store.db.execute('SELECT count(*) FROM execution_events').fetchone()[0],0)
  self.l.invoke(S,lambda:calls.append(1),task_id=None,attempt_id=None);self.assertEqual(calls,[1])
 def test_r3_before_window_pending_blocks_eligibility(self):
  a=event('old','oldtask','start');a['ts']='2026-10-31T23:59:59Z';self.l.ingest(a)
  x=self.thirty();m=x['metrics'];self.assertEqual(m['starts'],0);self.assertEqual(m['incomplete'],1);self.assertEqual(m['incomplete_before_window'],1);self.assertIsNone(m['tokens_in']);self.assertIsNone(m['cost_total_usd']);self.assertFalse(x['maintenance']['eligible'])
 def test_r3_before_window_finished_in_window(self):
  a=event('old','oldtask','start');a['ts']='2026-10-31T23:59:59Z'
  b=event('oldf','oldtask','finish');b.update(ts='2026-11-15T00:00:00Z',tokens_in=0,tokens_out=0)
  self.l.ingest(a);self.l.ingest(b);x=self.thirty();self.assertEqual(x['metrics']['incomplete'],0);self.assertEqual(x['metrics']['completed'],1);self.assertTrue(x['maintenance']['eligible'])
 def test_r3_manual_source_and_registered_join(self):
  c=uid('corr');a=dict(event('s','t','start'),correlation_id=c);b=dict(event('f','t','finish'),correlation_id=c)
  self.l.ingest(a);self.l.ingest(b);x=self.snap();self.assertFalse(x['provenance']['actual_handler_observation']);self.assertEqual(x['provenance']['event_origins'],['manual-record'])
  sel=dict(S,correlation_id=c);record=x['attempts'][0]
  self.assertFalse(self.l.correlated_selection(sel,record));self.assertTrue(self.l.correlated_selection(sel,record,allow_manual=True));self.assertFalse(self.l.correlated_selection(dict(sel,environment='other'),record,allow_manual=True))
  self.l.invoke(S,lambda:None,correlation_id=c,task_id=uid('run'),attempt_id=uid('runner'))
  r=next(json.loads(t[0]) for t in self.store.db.execute('SELECT payload FROM execution_events') if json.loads(t[0]).get('record_origin')=='local-runner')
  self.assertTrue(self.l.correlated_selection(sel,r))
 def test_r3_cli_empty_id_no_execution(self):
  import subprocess,sys
  reg=Path(self.tmp.name)/'registry.json';reg.write_text(json.dumps(registry()));inp=Path(self.tmp.name)/'args.json';inp.write_text(json.dumps(['coverage','--skills','missing','--cases','missing']))
  for flag in ('--task-id','--attempt-id'):
   p=subprocess.run([sys.executable,'-m','whet','execution','invoke','--db',str(self.path),'--registry',str(reg),'--input',str(inp),flag,''],cwd=ROOT,capture_output=True,text=True)
   self.assertEqual(p.returncode,2);self.assertNotIn('Traceback',p.stderr)
  self.assertEqual(self.store.db.execute('SELECT count(*) FROM execution_events').fetchone()[0],0)
