import json
import shutil
from pathlib import Path
from test_phase3 import Phase3

class Fixes(Phase3):
 def edit(self,name,**values):
  p=self.lab/name;x=json.loads(p.read_text());x.update(values);p.write_text(json.dumps(x))
 def test_approval_revision(self):
  self.init();self.cli('compare');self.cli('approve',simulate='TEST-ONLY');saved=(self.lab/'approval.json').read_bytes();self.cli('compare');(self.lab/'approval.json').write_bytes(saved);self.cli('preview',2)
 def test_cross_experiment_approval(self):
  self.init();self.cli('compare');self.cli('approve',simulate='TEST-ONLY');saved=(self.lab/'approval.json').read_bytes();self.lab=self.lab.parent/'other';self.init();self.cli('compare');(self.lab/'approval.json').write_bytes(saved);self.cli('preview',2)
 def test_shared_consumption(self):
  self.init();self.cli('compare');fixture=(self.lab/'synthetic-set.json').read_bytes();self.cli('seal');self.lab=self.lab.parent/'other';self.init();(self.lab/'synthetic-set.json').write_bytes(fixture);self.cli('compare',2)
 def test_two_candidates(self):
  self.init();shutil.copytree(self.lab/'candidate1',self.lab/'candidate2');p=self.lab/'candidate2/doc-summary/SKILL.md';p.write_text(p.read_text().replace('합성 후보 문서 요약 선택 설명','합성 후보 경쟁 선택 설명'));self.cli('compare',1);r=json.loads((self.lab/'receipt.json').read_text());self.assertEqual([v['gate']==[] for v in r['candidates']],[True,False]);self.cli('approve',candidate='candidate1',simulate='TEST-ONLY');self.cli('approve',2,candidate='candidate2',simulate='TEST-ONLY');self.cli('preview',2,candidate='candidate2');out=self.cli('preview',candidate='candidate1');self.assertNotIn('경쟁 선택',out)
 def test_registry_compare(self):
  self.init();before=self.cli('compare');self.cli('cleanup-approve',simulate='TEST-ONLY');self.cli('disable');after=self.cli('compare');self.assertNotEqual(before,after);receipt=json.loads((self.lab/'receipt.json').read_text());self.assertNotIn('doc-summary',receipt['candidates'][0]['after']);self.assertNotIn('doc-summary',receipt['candidates'][0]['before']);self.assertNotIn('doc-summary',json.loads(self.cli('select')));self.cli('rollback');self.assertEqual(before,self.cli('compare'))
 def test_cleanup_stale(self):
  self.init();self.cli('cleanup-approve',simulate='TEST-ONLY');self.edit('evidence.json',cap='2');self.cli('disable',2)
 def test_registry_authority(self):
  for change in [{'version':'v99'},{'skill':'mail-send'},{'end':'2026-10-18','start':'2026-09-18'}]:
   if self.lab.exists():shutil.rmtree(self.lab)
   self.init();self.edit('evidence.json',**change);self.cli('classify',2)
  shutil.rmtree(self.lab);self.init();p=self.lab/'registry.json';r=json.loads(p.read_text());r['doc-summary']['protected']=True;p.write_text(json.dumps(r));self.cli('cleanup-approve',2,simulate='TEST-ONLY')
 def test_young_improvement(self):
  self.init();self.edit('evidence.json',registered='2026-11-17',calls=20,successes=10);self.assertEqual(json.loads(self.cli('classify'))['decision'],'개선')

 def fixture(self):
  p=self.lab/'synthetic-set.json'
  if not p.exists():p.write_text(json.dumps({'id':'synthetic-'+self.lab.parent.name,'content':'synthetic fixture '+self.lab.parent.name}))
  return json.loads(p.read_text())
 def test_f1_variants(self):
  self.init();original=self.fixture();self.cli('compare');self.cli('seal')
  for index,change in enumerate([{}, {'content':original['content']+' changed'}, {'id':original['id']+' changed'}]):
   self.lab=self.lab.parent/('other'+str(index));self.init();(self.lab/'synthetic-set.json').write_text(json.dumps(dict(original,**change)));self.cli('compare',2)
 def test_f1_race(self):
  import subprocess,os
  from test_phase3 import ROOT,LOG
  self.init();self.fixture();self.cli('compare')
  argv=['python3','-B','-m','whet','sandbox','seal','--lab',str(self.lab)]
  env={'PATH':os.environ['PATH'],'TMPDIR':str(ROOT/'.tmp')}
  ps=[subprocess.Popen(argv,cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(2)]
  outcomes=[]
  for p in ps:
   out,err=p.communicate();LOG.append(dict(argv=argv,exit=p.returncode,stdout=out,stderr=err));outcomes.append(p.returncode)
   if p.returncode==2:self.assertEqual(out,'')
  self.assertEqual(sorted(outcomes),[0,2])
 def test_f1_write_failure(self):
  from test_phase3 import ROOT
  import sqlite3
  self.init();self.fixture();self.cli('compare')
  db=sqlite3.connect(ROOT/'.tmp/synthetic-consumption.sqlite')
  try:
   db.execute('CREATE TABLE IF NOT EXISTS consumed (id TEXT PRIMARY KEY, content TEXT UNIQUE, experiment TEXT UNIQUE, candidate TEXT)')
   db.execute("CREATE TRIGGER deny_write BEFORE INSERT ON consumed BEGIN SELECT RAISE(ABORT, 'synthetic failure'); END")
   db.commit();self.cli('seal',2)
  finally:db.execute('DROP TRIGGER deny_write');db.commit();db.close()
 def test_f2_missing_legacy(self):
  self.init();self.cli('compare')
  for approval in [{},{'test_only':True},{'binding':'legacy','test_only':True}]:
   (self.lab/'approval.json').write_text(json.dumps(approval));self.cli('preview',2)


 def test_prepared_shared_access(self):
  self.init();fixture=self.fixture();self.cli('compare');first=self.lab
  self.lab=self.lab.parent/'prepared';self.init();(self.lab/'synthetic-set.json').write_text(json.dumps(fixture));self.cli('compare');second=self.lab
  self.lab=first;self.cli('seal');self.cli('seal',2)
  self.lab=second;self.cli('seal',2)
 def test_cleanup_reapproval(self):
  self.init();self.cli('cleanup-approve',simulate='TEST-ONLY');old=(self.lab/'cleanup-approval.json').read_bytes();self.cli('cleanup-approve',simulate='TEST-ONLY');(self.lab/'cleanup-approval.json').write_bytes(old);self.cli('disable',2)

def tearDownModule():
 from test_phase3 import tearDownModule as save
 save()
