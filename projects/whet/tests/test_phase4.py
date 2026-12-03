import unittest
from dataclasses import replace
from whet import phase4 as p
from whet.catalog import InputError

class Phase4(unittest.TestCase):
 def test_aa_boundary(self):
  for n,code in [(4,0),(5,5)]:
   cases,a,b=p.aa_fixture(n)
   self.assertEqual(p.aa(cases,a,b,'same','same'),(n,code))
 def test_aa_integrity(self):
  c,a,b=p.aa_fixture(4)
  for x,y in [(replace(a,rows=a.rows[:-1]),replace(b,rows=b.rows[:-1])),(a,replace(b,rows=b.rows+(b.rows[0],))),(a,replace(b,config=replace(b.config,version='other')))]:
   with self.assertRaises(InputError):p.aa(c,x,y,'same','same')
  with self.assertRaises(InputError):p.aa(c,a,b,'a','b')
 def test_final3_gates(self):
  from whet.evaluation import compare,gate_reasons
  for scenario,code in [('pass',0),('new-wrong',1),('forbidden',1),('no-improvement',1)]:
   c,a,b=p.final_fixture(scenario)
   pairs=compare(c,(1,2,3),a,b,{'doc-summary','action-extract','mail-send'})
   self.assertEqual(int(bool(gate_reasons(pairs))),code)
 def test_canonical_content(self):
  rows=p.set_rows()
  self.assertEqual(p.set_key(rows),p.set_key(list(reversed(rows))))
  self.assertEqual(p.set_key(rows),p.set_key([dict(r,case_id='renamed-'+str(i)) for i,r in enumerate(rows)]))
  with self.assertRaises(ValueError):p.set_key(rows[:-1])
 def test_review_waiting(self):
  import json
  from pathlib import Path
  from whet.review import forms,assess
  c=[json.loads(x) for x in Path('data/dev-seed.v3.ko.jsonl').read_text().splitlines()]
  a,b=forms(c)
  for f,name in [(a,'synthetic-a'),(b,'synthetic-b')]:
   f.update(reviewer=name,human_attested=True,independent=True)
   f['labels']=[dict(case_id=x['case_id'],allowed=x['allowed'],forbidden=x['forbidden'],none_reason=x['none_reason']) for x in c]
  r=assess(c,a,b,[],[],{})
  self.assertEqual((r['initial_agreement'],r['forbidden_disagreements'],r['state']),(12,0,'waiting'))
