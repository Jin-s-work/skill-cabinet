"""Project boundaries; synthetic test records, never human responses."""
import json
import tempfile
import unittest
from pathlib import Path
from whet.project import atomic,cli,context,digest,inputs
from whet.catalog import InputError
from whet.review import label,forms
from whet.telemetry import Store,synthetic_events
ROOT=Path(__file__).resolve().parents[1]
class ProjectTests(unittest.TestCase):
 def test_atomic_publish_and_snapshot(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'p'
   self.assertEqual(cli(['init','--dir',str(p),'--skills',str(ROOT/'examples/issues/skills')]),0)
   _,cfg,cat=context(p)
   self.assertEqual(set(cat),{'issue-label','issue-route'})
   atomic(p/'winner','original')
   with self.assertRaises(FileExistsError):atomic(p/'winner','replacement')
   self.assertEqual((p/'winner').read_text(),'original')
   with self.assertRaises(InputError):inputs(p/'changes/first',cat)
   self.assertEqual(cli(['init','--dir',str(p),'--skills',str(ROOT/'skills')]),2)
   self.assertEqual(context(p)[1],cfg)
 def test_review_legacy_and_selected_catalog(self):
  row=dict(allowed=['issue-label'],forbidden=[],none_reason=None)
  with self.assertRaises(ValueError):label(row)
  self.assertEqual(label(row,{'issue-label':'label'})[0],frozenset(['issue-label']))
  self.assertIn('doc-summary',forms([])[0]['choices'])
 def test_db_binding_and_projection(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'p';q=Path(tmp)/'q'
   for d in (p,q):self.assertEqual(cli(['init','--dir',str(d),'--skills',str(ROOT/'examples/issues/skills')]),0)
   event=dict(synthetic_events()[0],skill_id='issue-label',model='unknown-model',request='DO NOT STORE')
   with Store(p/'events.db',project=p) as store:
    store.ingest(event);store.ingest(event)
    self.assertEqual(store.db.execute('select count(*) from events').fetchone()[0],1)
    self.assertIsNone(store.costs('2026-11-01T00:00:00Z','2026-12-01T00:00:00Z')[0]['cost_usd'])
    with self.assertRaises(ValueError):store.ingest(dict(event,skill_id='unregistered'))
   self.assertNotIn(b'DO NOT STORE',(p/'events.db').read_bytes())
   (q/'events.db').write_bytes((p/'events.db').read_bytes())
   with self.assertRaises(ValueError):Store(q/'events.db',project=q)
 def test_safe_csv_diagnostics(self):
  with tempfile.TemporaryDirectory() as tmp:
   d=Path(tmp);p=d/'cases.csv'
   p.write_text('case_id,allowed,forbidden,none_reason,before,after\nT1,issue-label,,,SECRET_TOKEN,issue-label\n')
   with self.assertRaises(InputError) as e:inputs(d,{'issue-label':'label'})
   self.assertIn('cases.csv:2.before',str(e.exception));self.assertNotIn('SECRET_TOKEN',str(e.exception))
 def test_formal_custom_catalog(self):
  from whet.eval_simulation import rows,save_rows
  from whet.eval_formal import descriptor,review_before_open,open_after_aa
  from whet.eval_stage2 import digest
  with tempfile.TemporaryDirectory(dir=ROOT/'.tmp') as tmp:
   d=Path(tmp);catalog={'issue-label':'label','issue-route':'route'}
   dev=rows('custom-d',48,'dev');sealed=rows('custom-s',48,'sealed')
   for r in dev+sealed:r.update(allowed=['issue-label'],forbidden=['issue-route'])
   sample=dev[:12];bundle={}
   for key,value in [('dev',dev),('sealed',sealed),('review_cases',sample)]:
    path=d/(key+'.jsonl');save_rows(path,value);bundle[key]=str(path)
   a=dict(reviewer='synthetic-reviewer-a',human_attested=True,independent=True,labels=[{k:r[k] for k in ('case_id','allowed','forbidden','none_reason')} for r in sample])
   b=dict(a,reviewer='synthetic-reviewer-b');desc=descriptor(sealed)
   roles=dict(data_preparer='synthetic-preparer',experimenter='synthetic-experimenter',lock_approver='synthetic-locker',administrator='synthetic-administrator');bundle['roles']=roles
   binding=dict(dev_hash=digest(dev),sealed_descriptor_hash=digest(desc),review_cases_hash=digest(sample),review_a_hash=digest(a),review_b_hash=digest(b),roles=roles)
   approval=dict(approved=True,approver=roles['lock_approver'],resolutions=[],binding=binding)
   for key,value in [('review_a',a),('review_b',b),('sealed_descriptor',desc),('lock_approval',approval)]:
    path=d/(key+'.json');path.write_text(json.dumps(value));bundle[key]=str(path)
   review=review_before_open(bundle,catalog,'simulated-http')
   self.assertEqual(review['initial_agreement'],12)
   self.assertEqual(open_after_aa(bundle,review,catalog)[1]['state'],'ready_for_manual_lock')
   with self.assertRaises(ValueError):review_before_open(bundle,{'doc-summary':'legacy'},'simulated-http')
