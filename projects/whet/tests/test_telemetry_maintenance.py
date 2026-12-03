import unittest, subprocess, json, uuid, sqlite3, sys
from collections import Counter
from contextlib import closing
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from whet.telemetry import FIELDS, Store, synthetic_events
ROOT=Path(__file__).resolve().parents[1]
class Maintenance(unittest.TestCase):
 def test_public_conflict(self):
  import tempfile
  with tempfile.TemporaryDirectory(dir=ROOT/'.tmp') as d:
   d=Path(d); db=d/'events.db'; f=d/'input.jsonl'; e=synthetic_events()[0]
   def run():
    return subprocess.run([sys.executable,'-B','-m','whet','adapter','--db',str(db),'--events',str(f)],cwd=ROOT,text=True,capture_output=True)
   f.write_text(json.dumps(e));self.assertEqual(run().returncode,0);self.assertEqual(run().returncode,0)
   e.update(status='error',error_code='timeout',tokens_in=999);f.write_text(json.dumps(e));x=run()
   self.assertEqual(x.returncode,2,x.stdout+x.stderr)
   self.assertIn('conflicts',x.stderr)
   with sqlite3.connect(db) as c:self.assertEqual(c.execute('select status,tokens_in,error_code from events').fetchall(),[('ok',100,None)])
 def test_concurrency(self):
  import tempfile
  with tempfile.TemporaryDirectory(dir=ROOT/'.tmp') as directory:
   root = Path(directory)
   db = root / 'events.db'
   journal = db.with_name('events.db-journal')
   with Store(db) as writer:
    writer.db.execute('BEGIN IMMEDIATE')
    writer.db.execute('PRAGMA user_version = 1')
    self.assertTrue(journal.is_file())

    def commit_after(inspect):
     def lookup(path, *args, **kwargs):
      result = inspect(path, *args, **kwargs)
      if path == journal and writer.db.in_transaction:
       writer.db.commit()
      return result
     return lookup

    # Force a real SQLite commit immediately after observing the live journal.
    with patch.object(Path, 'exists', commit_after(Path.exists)), patch.object(Path, 'lstat', commit_after(Path.lstat)):
     with Store(db, readonly=True):
      pass
    self.assertFalse(journal.exists())

   team = root / 'team'
   subprocess.run([sys.executable,'-B','-m','whet', 'project', 'init', '--dir', str(team), '--skills', 'skills'],
                  cwd=ROOT, check=True, capture_output=True)
   event = synthetic_events()[0]
   for path, project in ((db, None), (team / 'events.db', team)):
    with self.subTest(project=project is not None):
     start = Barrier(8)
     def put(_):
      start.wait(timeout=15)
      with Store(path, project=project) as store:
       return store.ingest(event)
     with ThreadPoolExecutor(8) as pool:
      outcomes = Counter(pool.map(put, range(32)))
     self.assertEqual(outcomes, {'inserted': 1, 'duplicate': 31})
     with closing(sqlite3.connect(path)) as reader:
      self.assertEqual(reader.execute('SELECT * FROM events').fetchall(),
                       [tuple(event[key] for key in FIELDS)])
      if project is not None:
       self.assertEqual(reader.execute('SELECT COUNT(*) FROM project_binding').fetchone(), (1,))
 def test_maintenance_contract(self):
  import tempfile
  with tempfile.TemporaryDirectory(dir=ROOT/'.tmp') as d:
   d=Path(d);team=d/'team'
   def cli(*args):
    x=subprocess.run([sys.executable,'-B','-m','whet',*map(str,args)],cwd=ROOT,text=True,capture_output=True)
    return x
   self.assertEqual(cli('project','init','--dir',team,'--skills',ROOT/'skills').returncode,0)
   with Store(team/'events.db',project=team):pass
   cfg=json.loads((team/'project.json').read_text());f=d/'evidence.json'
   evidence=dict(project_id=cfg['project_id'],start='2026-10-01T00:00:00Z',end='2026-10-31T00:00:00Z',source='ops',environment='test',collector='local',provenance='synthetic',gaps=[],registry={k:dict(version='v1',active=True,protected=False,registered='2026-09-01',cap='1') for k in cfg['catalog']})
   def run(with_evidence=True):
    f.write_text(json.dumps(evidence));args=['project','maintenance','--dir',team,'--db',team/'events.db','--start',evidence['start'],'--end',evidence['end'],'--source','ops','--environment','test','--collector','local']
    if with_evidence:args+=['--evidence',f]
    x=cli(*args)
    return x
   self.assertTrue(all(r['decision']=='유보' for r in json.loads(run(False).stdout)['recommendations']))
   x=run();self.assertEqual(x.returncode,0,x.stderr);self.assertTrue(all(r['decision']=='비활성 후보' for r in json.loads(x.stdout)['recommendations']))
   k=next(iter(evidence['registry']));evidence['registry'][k]['protected']=True
   self.assertEqual(next(r for r in json.loads(run().stdout)['recommendations'] if r['skill_id']==k)['decision'],'유지')
   evidence['gaps']=[dict(start=evidence['start'],end=evidence['end'])]
   self.assertTrue(all(r['decision']=='유보' for r in json.loads(run().stdout)['recommendations']))
   evidence['gaps']=[];evidence['provenance']='user-declared'
   self.assertTrue(all(r['decision']=='유보' for r in json.loads(run().stdout)['recommendations']))
   for field in ['project_id','environment','collector','source']:
    old=evidence[field];evidence[field]='mismatch';self.assertEqual(run().returncode,2);evidence[field]=old
 def test_partial_retry_projection(self):
  import tempfile
  with tempfile.TemporaryDirectory(dir=ROOT/'.tmp') as d:
   d=Path(d);db=d/'events.db';f=d/'input.jsonl';events=synthetic_events()[:2]
   events[0]['raw_request']='SYNTHETIC_CANARY_NOT_REAL_TEXT'
   def run():return subprocess.run([sys.executable,'-B','-m','whet','adapter','--db',str(db),'--events',str(f)],cwd=ROOT,text=True,capture_output=True)
   with Store(db) as store:store.ingest(events[1])
   bad=dict(events[1],tokens_in=888)
   f.write_text('\n'.join(map(json.dumps,[events[0],bad])))
   x=run();self.assertEqual(x.returncode,2);body=json.loads(x.stderr);self.assertEqual(body['committed'],1);self.assertEqual(body['retry_line'],2)
   self.assertNotIn('SYNTHETIC_CANARY',x.stdout+x.stderr);self.assertNotIn(b'SYNTHETIC_CANARY',db.read_bytes())
   f.write_text('\n'.join(map(json.dumps,events)));self.assertEqual(run().returncode,0)
   with Store(db) as store:self.assertEqual(store.db.execute('select count(*) from events').fetchone()[0],2)
