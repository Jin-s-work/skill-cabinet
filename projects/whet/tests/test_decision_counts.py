"""A caller cannot turn a modified projection into a new authoritative binding."""
import json,unittest
import test_decision as helpers
from whet import decision as d
from whet.decision_view import attach
class DecisionCounts(unittest.TestCase):
 setUp=helpers.Decision.setUp
 fixture=helpers.Decision.fixture
 def test_all_display_counts_null_zero_and_rows_match_authority(self):
  self.fixture('harm');doc,_=d.build(self.out)
  for name in ('cases','families','rounds','pairs'):
   for field in ('numerator','denominator','cases','population'):
    x=json.loads(json.dumps(doc));x['metrics'][name][field]=9 if field in ('numerator','denominator') else []
    with self.subTest(name=name,field=field),self.assertRaises(ValueError):attach(x)
  for field in ('numerator','denominator'):
   x=json.loads(json.dumps(doc));x['metrics']['rounds'][field]=None
   with self.subTest(field=field),self.assertRaises(ValueError):attach(x)
 def test_hits_and_decision_cannot_be_reclassified_by_projection(self):
  self.fixture('harm');doc,_=d.build(self.out)
  for mode in ('proposal','remove-hit','change-label'):
   x=json.loads(json.dumps(doc))
   if mode=='proposal':x['decision'].update(verdict='PROPOSAL',exit=0,reasons=[])
   elif mode=='remove-hit':x['metrics']['neighbor_new_wrong'].update(numerator=0,cases=[])
   else:
    for r in x['cases']:r['allowed']=[r['after']];r['forbidden']=[]
   with self.subTest(mode=mode),self.assertRaises(ValueError):attach(x)
 def test_unmeasured_is_not_measured_zero(self):
  self.fixture('zero');doc,_=d.build(self.out);x=json.loads(json.dumps(doc));x['metrics']['total_after']['numerator']=0
  with self.assertRaises(ValueError):attach(x)

 def test_proposal_all_metric_fields_match_native_authority(self):
  self.fixture('harm')
  row=dict(case_id='private-3',round_number=1,selection='other',status='ok')
  self.db.execute('UPDATE observations SET body=? WHERE side=? AND key=?',(d.p.encoded(row),'after','3'));self.db.commit()
  doc,code=d.build(self.out);self.assertEqual((code,doc['decision']['verdict']),(0,'PROPOSAL'));self.assertEqual(attach(doc),doc)
  for name,metric in doc['metrics'].items():
   for field in ('numerator','denominator','cases','population'):
    x=json.loads(json.dumps(doc));value=metric[field]
    x['metrics'][name][field]=(9 if value is None else value+1) if field in ('numerator','denominator') else ([] if value else list(doc['cases']))
    with self.subTest(name=name,field=field),self.assertRaises(ValueError):attach(x)
