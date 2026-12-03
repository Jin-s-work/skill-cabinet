import copy, json, tempfile, unittest
from pathlib import Path
from whet import improve as m

class Improve(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup); self.p=Path(self.t.name)
  self.dev=[dict(case_id=f'd{i}',family=f'd{i}',request=f'approved synthetic {i}',allowed=['alpha'],forbidden=['beta']) for i in range(12)]
  self.val=[dict(c,case_id=f'v{i}',family=f'v{i}',request='VALIDATION_PRIVATE') for i,c in enumerate(self.dev)]
  self.skills=self.p/'skills'; self.skills.mkdir()
  for n in ['alpha','beta']:
   q=self.skills/n; q.mkdir(); (q/'SKILL.md').write_text(f'---\nname: {n}\ndescription: Old {n}\n---\nBODY_PRIVATE\n')
  self.config=dict(provider='fixed-mock',model='fixture-v1',price_date='2026-11-20',input_per_million=1,output_per_million=2,budget_usd=1,limits={r:dict(input=10000,output=500) for r in ['select','generate']})
  self.freeze=self.p/'freeze.json'; m.freeze(self.dev,self.val,self.freeze)
 def run_it(self, mode='wrong', config=None):
  c=config or self.config; plan=m.plan(self.dev,self.skills,self.freeze,c,'alpha'); approval=dict(fingerprint=m.digest(plan),approver='LOCAL TEST ONLY')
  return m.propose(self.dev,self.skills,self.freeze,c,'alpha',approval,self.p/('run' if mode=='wrong' else 'run-'+mode),m.FixedMock(mode))
 def test_normal_and_replay(self):
  a=self.run_it(); self.assertEqual(a['state'],'candidate'); self.assertEqual(a,self.run_it())
  alltext=''.join(p.read_text() for p in (self.p/'run').rglob('*') if p.is_file())
  self.assertNotIn('VALIDATION_PRIVATE',alltext); self.assertNotIn('BODY_PRIVATE',alltext)
  self.assertIn('hypothesis',a); self.assertEqual(a['failure_case_ids'],[f'd{i}' for i in range(12)])
 def test_zero(self): self.assertEqual(self.run_it('correct')['state'],'no_failures')
 def test_bad_response(self):
  for mode in ['unknown','malformed','same','badcase','badtarget']:
   with self.subTest(mode=mode):
    with self.assertRaises(m.ResponseError): self.run_it(mode)
 def test_budget(self):
  c=copy.deepcopy(self.config); c['budget_usd']=0.000001
  with self.assertRaises(m.BudgetError): self.run_it(config=c)
 def test_overlap(self):
  self.val[0]['family']='d0'
  with self.assertRaises(ValueError): m.freeze(self.dev,self.val,self.p/'other')
 def test_payload(self):
  class Spy(m.FixedMock):
   def send(s,role,payload,limit,call_id):
    text=json.dumps(payload)
    self.assertNotIn('VALIDATION_PRIVATE',text); self.assertNotIn('BODY_PRIVATE',text)
    if role=='select':
     self.assertNotIn('allowed',text); self.assertNotIn('forbidden',text)
    return super().send(role,payload,limit,call_id)
  plan=m.plan(self.dev,self.skills,self.freeze,self.config,'alpha')
  m.propose(self.dev,self.skills,self.freeze,self.config,'alpha',dict(fingerprint=m.digest(plan),approver='tester'),self.p/'spy',Spy())
 def test_timeout_reservation(self):
  class Timeout(m.FixedMock):
   def send(s,*a): raise TimeoutError()
  plan=m.plan(self.dev,self.skills,self.freeze,self.config,'alpha'); a=dict(fingerprint=m.digest(plan),approver='tester')
  for _ in range(2):
   with self.assertRaises(m.ProviderError): m.propose(self.dev,self.skills,self.freeze,self.config,'alpha',a,self.p/'timeout',Timeout())
  rows=m.read(self.p/'timeout/ledger.json')['calls']; self.assertEqual(len(rows),2); self.assertTrue(all(r['status']=='uncertain' for r in rows))
 def test_approval_and_token_limits(self):
  plan=m.plan(self.dev,self.skills,self.freeze,self.config,'alpha')
  with self.assertRaises(m.BudgetError): m.propose(self.dev,self.skills,self.freeze,self.config,'alpha',dict(fingerprint='wrong',approver='tester'),self.p/'bad',m.FixedMock())
  c=copy.deepcopy(self.config); c['limits']['select']['input']=1
  with self.assertRaises(m.BudgetError): self.run_it(config=c)
 def test_original_unchanged(self):
  before={str(p):(p.read_bytes(),p.stat().st_mode) for p in self.skills.rglob('SKILL.md')}
  self.run_it()
  self.assertEqual(before,{str(p):(p.read_bytes(),p.stat().st_mode) for p in self.skills.rglob('SKILL.md')})
