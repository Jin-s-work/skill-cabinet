"""Decision reader regressions; fixture rows are synthetic, not model evidence."""
import contextlib,io,json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from whet import decision as d

class Decision(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.out=self.root/'experiment';self.out.mkdir()
  for obj,name,value in [(d,'ROOT',self.root),(d.store,'ROOT',self.root),(d,'product',lambda:'a'*64)]:
   p=patch.object(obj,name,value);p.start();self.addCleanup(p.stop)
  self.config=dict(provider='fixed-mock',model='synthetic',model_version='v1',selection_settings={});self.cfg=self.root/'config.json';self.cfg.write_text(json.dumps(self.config))
  self.identity=dict(target='target',catalog=['target','other'],paths=dict(config=str(self.cfg)),config=d.p.digest(self.config));self.run=d.p.digest(self.identity)
  self.db=sqlite3.connect(self.root/'experiments.sqlite');self.addCleanup(self.db.close)
  self.db.executescript('CREATE TABLE runs(run,output,identity,pin,validation,report); CREATE TABLE metadata(run,side,body); CREATE TABLE observations(run,side,key,body);')
 def fixture(self,kind):
  val=[dict(case_id='private-'+str(i),family='family-'+str(i),request='Synthetic request '+str(i),allowed=['target' if i<3 else 'other'],forbidden=['other' if i<3 else 'target'],split='validation',none_reason=None) for i in range(4)]
  report=dict(state='measured',configuration=self.config,candidate=None) if kind!='zero' else dict(state='no_selection_failures',candidate=None)
  self.db.execute('INSERT INTO runs VALUES (?,?,?,?,?,?)',(self.run,str(self.out),d.p.encoded(self.identity),None,d.p.encoded(val) if kind!='zero' else None,d.p.encoded(report)))
  (self.out/'proposal.json').write_text(d.p.encoded(report)+'\n')
  if kind!='zero':
   for side in ('before','after'):
    self.db.execute('INSERT INTO metadata VALUES (?,?,?)',(self.run,side,d.p.encoded(dict(config=dict(model='synthetic',version='v1',settings={'changed':1} if kind=='mismatch' and side=='after' else {}),state='complete'))))
    for i,r in enumerate(val):
     selection=('other' if i<3 else 'other') if side=='before' else 'target'
     row=dict(case_id=r['case_id'],round_number=1,selection=selection,status='ok')
     self.db.execute('INSERT INTO observations VALUES (?,?,?,?)',(self.run,side,str(i),d.p.encoded(row)))
  self.db.commit()
 def test_net_gain_still_strict_hold_and_aliases(self):
  self.fixture('harm');doc,code=d.build(self.out);self.assertEqual((code,doc['decision']['verdict']),(1,'HOLD'))
  self.assertEqual([doc['metrics']['total_'+s]['numerator'] for s in ('before','after')],[1,3]);self.assertEqual(doc['metrics']['neighbor_new_wrong']['numerator'],1)
  self.assertNotIn('private-',d.p.encoded(doc));self.assertEqual(doc['metrics']['neighbor_new_wrong']['cases'][0]['alias'],'DEC-C4')
 def test_zero_is_unmeasured_and_empty(self):
  self.fixture('zero');doc,code=d.build(self.out);self.assertEqual(code,1);self.assertEqual(doc['decision']['verdict'],'WAITING');self.assertIsNone(doc['metrics']['total_after']['numerator']);self.assertEqual(doc['cases'],[]);self.assertIsNone(doc['candidate'])
 def test_mismatch_preserves_unscored_evidence(self):
  self.fixture('mismatch');doc,code=d.build(self.out);self.assertEqual(code,2);self.assertEqual(doc['decision']['verdict'],'INVALID');self.assertIsNone(doc['metrics']['total_after']['numerator']);self.assertEqual(len(doc['cases']),4)
 def test_replay_is_readonly_and_population_filter_is_explicit(self):
  self.fixture('harm');doc,_=d.build(self.out);before=(self.root/'experiments.sqlite').read_bytes()
  with contextlib.redirect_stdout(io.StringIO()) as out:
   code=d.cli(['--ref',doc['replay']['ref'],'--metric','neighbor_new_wrong','--case','DEC-C4'])
  result=json.loads(out.getvalue());self.assertEqual(code,1);self.assertEqual(result['evidence']['denominator'],1);self.assertIn('filter_note',result['evidence']);self.assertEqual((self.root/'experiments.sqlite').read_bytes(),before)
 def test_original_report_change_and_unknown_metric_fail_safely(self):
  self.fixture('harm');(self.out/'proposal.json').write_text('changed')
  with contextlib.redirect_stderr(io.StringIO()) as err,contextlib.redirect_stdout(io.StringIO()) as out:self.assertEqual(d.cli(['--experiment',str(self.out)]),2)
  self.assertEqual(out.getvalue(),'');self.assertEqual(json.loads(err.getvalue())['state'],'invalid-decision-evidence')
 def test_reference_rejects_source_drift(self):
  self.fixture('harm');doc,_=d.build(self.out)
  with patch.object(d,'product',lambda:'b'*64),contextlib.redirect_stderr(io.StringIO()):self.assertEqual(d.cli(['--ref',doc['replay']['ref']]),2)
