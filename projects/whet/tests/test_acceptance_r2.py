import json, tempfile, unittest, sys, subprocess
from pathlib import Path
from test_acceptance_s1 import Acceptance,START,END,ROOT
class R2(Acceptance):
 def test_isolated_controls(self):
  with tempfile.TemporaryDirectory() as d:
   p,e=self.setup_project(d)
   def get(skill):return next(x for x in self.inspect(p,e)['recommendations'] if x['skill_id']==skill)
   self.assertEqual(get('mail-send')['decision'],'비활성 후보')
   e['registry']['mail-send']['protected']=True;self.assertEqual(get('mail-send')['decision'],'유지')
   e['registry']['doc-summary']['cap']='1';self.assertEqual(get('doc-summary')['decision'],'유지')
   e['gaps']=[dict(start=START,end=END)];self.assertEqual(get('doc-summary')['decision'],'유보')
   e['gaps']=[];self.assertEqual(get('doc-summary')['decision'],'유지')
 def test_offline_payload(self):
  from whet.improve_payload import analysis_payload
  from whet.improve_live import OpenAIProvider,MODEL
  cat={'doc-summary':'summary','action-extract':'actions','mail-send':'UNRELATED_CANARY'}
  failure=dict(case_id='f1',request='synthetic summary',actual='action-extract',expected=['doc-summary'],forbidden=[],private_note='PRIVATE_CANARY')
  payload=analysis_payload('doc-summary',[failure],cat)
  self.assertEqual(set(payload),{'target_skill','failures','catalog','contract'})
  self.assertEqual(set(payload['failures'][0]),{'case_id','request','actual','expected','forbidden'})
  self.assertNotIn('CANARY',json.dumps(payload));calls=[]
  def forbidden(*a,**kw):calls.append(1);raise AssertionError('paid boundary forbidden')
  provider=OpenAIProvider(MODEL,'0'*64,opener=forbidden,key_reader=forbidden)
  body=provider.body('generate',payload,100)
  self.assertFalse(body['store']);self.assertEqual(calls,[])
  with self.assertRaises(ValueError):analysis_payload('doc-summary',[dict(failure,actual='mail-send',expected=['action-extract'])],cat)
 def test_cleanup_cycle(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'.tmp') as d:
   lab=Path(d)/'lab';self.cli('sandbox','init','--lab',lab)
   before=json.loads((lab/'registry.json').read_text());active=json.loads(self.cli('sandbox','select','--lab',lab))
   self.assertIn('doc-summary',active)
   def cmd(*args):return subprocess.run([sys.executable,'-B','-m','whet','sandbox',*args,'--lab',str(lab)],cwd=ROOT,capture_output=True,text=True)
   self.assertEqual(cmd('disable').returncode,2)
   self.assertEqual(cmd('cleanup-approve','--simulate','TEST-ONLY').returncode,0)
   self.assertEqual(json.loads(self.cli('sandbox','select','--lab',lab)),active)
   self.assertEqual(cmd('disable').returncode,0)
   self.assertEqual(json.loads(self.cli('sandbox','select','--lab',lab)),[s for s in active if s!='doc-summary'])
   self.assertEqual(cmd('rollback').returncode,0);self.assertEqual(json.loads((lab/'registry.json').read_text()),before)
 def test_boundaries(self):
  from whet.telemetry import Store
  with tempfile.TemporaryDirectory() as d:
   p,e=self.setup_project(d);e['registry']['doc-summary']['cap']='1'
   def row():return next(x for x in self.inspect(p,e)['recommendations'] if x['skill_id']=='doc-summary')
   with Store(p/'events.db',project=p) as s:
    s.db.execute("UPDATE events SET status='error',error_code='timeout' WHERE rowid<=2");s.db.commit()
   self.assertEqual(row()['decision'],'유지') # 18/20 == .9
   with Store(p/'events.db',project=p) as s:
    s.db.execute('DELETE FROM events WHERE rowid=20');s.db.commit()
   self.assertEqual(row()['calls'],19);self.assertEqual(row()['decision'],'유보')
   e['registry']['mail-send']['registered']='2026-11-15'
   self.assertEqual(next(x for x in self.inspect(p,e)['recommendations'] if x['skill_id']=='mail-send')['decision'],'유보')
   e['provenance']='user-declared';self.assertTrue(all(x['decision']=='유보' for x in self.inspect(p,e)['recommendations']))
 def test_guard(self):
  import os
  policy = ROOT / "tests/offline_policy"
  child = subprocess.run([sys.executable, "-B", str(policy / "guard_probe.py")],
                         env={**os.environ, "PYTHONPATH": str(policy)}, capture_output=True, text=True)
  self.assertEqual(child.returncode, 0, child.stderr)
  self.assertEqual(json.loads(child.stdout)["denied"], ["absolute-git", "shell", "system", "spawn", "dns"])
