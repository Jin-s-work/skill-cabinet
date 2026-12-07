import copy,json,os,sqlite3,subprocess,sys,tempfile,unittest
from pathlib import Path
from whet.execution import Ledger,aggregate
from whet.telemetry import Store,ROOT,PRICE_FILE
from test_execution import registry,S,event,abc
class ExportCache(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory(dir=ROOT/'.tmp');self.addCleanup(self.t.cleanup);self.d=Path(self.t.name);self.path=self.d/'events.db';self.store=Store(self.path);self.addCleanup(self.store.db.close);self.ledger=Ledger(self.store,registry())
  for r in abc():self.ledger.ingest(r)
 def snapshot(self,l,end='2026-12-04T00:00:00Z'):return l.snapshot(S,'2026-12-01T00:00:00Z',end)
 def test_cache_and_defensive_results(self):
  want=self.snapshot(self.ledger);total=aggregate(self.ledger,[S],'2026-12-01T00:00:00Z','2026-12-04T00:00:00Z')
  with self.ledger.export_read() as frozen:
   got=self.snapshot(frozen);self.assertEqual(got,want);got['attempts'][0]['status']='MUTATED';got['event_ids'].append('MUTATED')
   self.assertEqual(self.snapshot(frozen),want)
   a=aggregate(frozen,[S],'2026-12-01T00:00:00Z','2026-12-04T00:00:00Z');self.assertEqual(a,total);a['observed_metrics']['models'].clear();self.assertEqual(aggregate(frozen,[S],'2026-12-01T00:00:00Z','2026-12-04T00:00:00Z'),total)
  with self.assertRaises(ValueError):self.snapshot(frozen)
 def test_read_transaction_sees_no_concurrent_commit_even_on_uncached_period(self):
  self.store.db.execute('PRAGMA journal_mode=WAL');reg=self.d/'registry.json';reg.write_text(json.dumps(registry()));batch=self.d/'events.json';batch.write_text(json.dumps([event('external-start','external-task','start')]))
  before=self.snapshot(self.ledger)
  with self.ledger.export_read() as frozen:
   self.assertTrue(frozen.db.in_transaction);self.assertEqual(self.snapshot(frozen),before)
   p=subprocess.run([sys.executable,'-B','-m','whet','execution','ingest','--registry',str(reg),'--db',str(self.path),'--input',str(batch)],cwd=ROOT,capture_output=True,text=True,timeout=20);self.assertEqual(p.returncode,0,p.stderr)
   self.assertEqual(self.snapshot(frozen),before)
   newperiod=frozen.snapshot(S,'2026-12-01T00:00:00Z','2026-12-02T00:00:00Z');self.assertNotIn(event('external-start','external-task','start')['event_id'],newperiod['event_ids'])
   with self.assertRaises(sqlite3.OperationalError):frozen.db.execute("DELETE FROM execution_events")
  with self.ledger.export_read() as next_export:self.assertEqual(len(self.snapshot(next_export)['event_ids']),len(before['event_ids'])+1)
 def test_prices_and_registry_are_export_local(self):
  original=copy.deepcopy(self.store.prices);scope=copy.deepcopy(S)
  with self.ledger.export_read() as frozen:
   first=self.snapshot(frozen);self.store.prices['version']='synthetic-usd-2026-11-v2';self.store.prices['models']['local-a']['input']='10'
   self.assertEqual(self.snapshot(frozen),first)
   # New, previously unqueried period still uses the export's old price version.
   self.assertEqual(frozen.snapshot(scope,'2026-12-01T00:00:00Z','2026-12-02T00:00:00Z')['price_version'],original['version'])
  with self.ledger.export_read() as new:
   changed=self.snapshot(new);self.assertEqual(changed['price_version'],'synthetic-usd-2026-11-v2');self.assertNotEqual(changed['observed_metrics']['cost_lower_usd'],first['observed_metrics']['cost_lower_usd'])
 def test_raw_quantiles_partial_cost_gap_zero_and_before_window(self):
  expected={}
  for start,end in [('2026-12-01T00:00:00Z','2026-12-02T00:00:00Z'),('2026-12-02T00:00:00Z','2026-12-03T00:00:00Z'),('2026-12-03T00:00:00Z','2026-12-04T00:00:00Z')]:expected[start]=self.ledger.snapshot(S,start,end)
  with self.ledger.export_read() as frozen:
   for start,want in expected.items():self.assertEqual(frozen.snapshot(S,start,want['end']),want)
   m=next(iter(expected.values()))['metrics'];self.assertEqual((m['p50'],m['p95']),(100,300));self.assertIsNone(m['cost_total_usd']);self.assertGreater(m['incomplete'],0)
 def test_next_open_reads_explicit_updated_price_file_version(self):
  original=PRICE_FILE.read_bytes();self.addCleanup(PRICE_FILE.write_bytes,original);price=json.loads(original);price['version']='synthetic-usd-2026-11-v2';price['models']['local-a']['input']='10';PRICE_FILE.write_text(json.dumps(price))
  with Store(self.path,readonly=True) as store:
   self.assertEqual(store.prices['version'],'synthetic-usd-2026-11-v2')
 def test_collection_and_period_keys_and_cleanup(self):
  other=dict(S,collector='other');reg=dict(schema_version=2,scopes=[dict(S),other]);path=self.d/'other.db'
  with Store(path) as store:
   ledger=Ledger(store,reg)
   for i,scope in enumerate((S,other)):
    start=event('isolation'+str(i),'isolation-task'+str(i),'start');finish=event('isolation-fin'+str(i),'isolation-task'+str(i),'finish');finish['latency_ms']=100+i*900
    for row in (start,finish):ledger.ingest(dict(row,**scope))
   with ledger.export_read() as frozen:
    a=self.snapshot(frozen);b=frozen.snapshot(other,a['start'],a['end']);self.assertEqual(a['observed_metrics']['p95'],100);self.assertEqual(b['observed_metrics']['p95'],1000)
    self.assertNotEqual(a['scope'],b['scope'])
    with self.assertRaises(ValueError):aggregate(frozen,[S,other],a['start'],a['end'])
    with self.assertRaises(ValueError):frozen.snapshot(dict(S,collector='unregistered'),a['start'],a['end'])
   try:
    with ledger.export_read():raise RuntimeError('test interruption')
   except RuntimeError:pass
   self.assertFalse(store.db.in_transaction);self.assertEqual(store.db.execute('PRAGMA query_only').fetchone()[0],0)
   ledger.ingest(event('cleanup-write','cleanup-task','start'))
