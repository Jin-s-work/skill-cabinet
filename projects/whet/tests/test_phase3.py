import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
LOG=[]
class Phase3(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(dir=ROOT/'.tmp'); self.lab=Path(self.temp.name)/'lab'
 def tearDown(self): self.temp.cleanup()
 def cli(self,action,code=0,**kw):
  argv=['python3','-B','-m','whet','sandbox',action,'--lab',str(self.lab)]
  for k,v in kw.items(): argv += ['--'+k.replace('_','-'),str(v)]
  p=subprocess.run(argv,cwd=ROOT,capture_output=True,text=True,env={'PATH':os.environ['PATH'],'TMPDIR':str(ROOT/'.tmp')})
  LOG.append(dict(argv=argv,exit=p.returncode,stdout=p.stdout,stderr=p.stderr))
  self.assertEqual(p.returncode,code,p.stderr)
  if code==2:self.assertEqual(p.stdout,'')
  return p.stdout
 def init(self):self.cli('init')
 def test_flow(self):
  self.init(); self.cli('preview',2); self.cli('compare'); self.cli('approve',simulate='TEST-ONLY'); out=self.cli('preview');self.assertIn('description',out);self.assertNotIn('dev-seed',out)
  self.cli('approve',2,simulate='TEST-ONLY');self.cli('seal'); self.cli('seal',2)
 def test_tree_changes(self):
  for mutation in ['body','name','mode','extra','delete','symlink','duplicate']:
   with self.subTest(mutation=mutation):
    if self.lab.exists():
     import shutil;shutil.rmtree(self.lab)
    self.init();p=self.lab/'candidate1/doc-summary/SKILL.md'
    if mutation=='mode':p.chmod(0o755)
    elif mutation=='extra':(self.lab/'candidate1/extra').write_text('x')
    elif mutation=='delete':p.unlink()
    elif mutation=='symlink':p.unlink();p.symlink_to(self.lab/'baseline/doc-summary/SKILL.md')
    else:p.write_text(p.read_text()+('\nbody' if mutation=='body' else '\n') if mutation=='body' else p.read_text().replace('name: doc-summary','name: changed') if mutation=='name' else p.read_text().replace('description:', 'description: duplicate\ndescription:',1))
    self.cli('compare',2)
 def test_stale(self):
  self.init();self.cli('compare');self.cli('approve',simulate='TEST-ONLY');p=self.lab/'candidate1/doc-summary/SKILL.md';p.write_text(p.read_text().replace('합성 후보','변경 후보'));self.cli('preview',2);self.cli('seal',2)
 def test_sealed_change(self):
  self.init();self.cli('compare');self.cli('seal');p=self.lab/'candidate1/doc-summary/SKILL.md';p.write_text(p.read_text().replace('합성 후보','변경 후보'));self.cli('compare',2)
 def test_baseline(self):
  self.init();self.cli('compare');p=self.lab/'baseline/doc-summary/SKILL.md';p.write_text(p.read_text()+'x');self.cli('approve',2,simulate='TEST-ONLY')
 def test_cleanup(self):
  self.init();before=(self.lab/'registry.json').read_bytes();self.cli('classify');self.assertEqual(before,(self.lab/'registry.json').read_bytes());self.cli('disable',2);self.cli('cleanup-approve',simulate='TEST-ONLY');self.cli('disable');self.assertNotIn('doc-summary',json.loads(self.cli('select')));self.cli('disable',2);self.cli('rollback');self.assertEqual(before,(self.lab/'registry.json').read_bytes());self.cli('disable',2)
 def test_classification(self):
  from whet.sandbox import classify
  base=dict(registered='2026-10-01',start='2026-10-19',end='2026-11-18',collection_ok=True,protected=False,calls=0,successes=0,cost=None,cap='1')
  self.assertEqual(classify(base)['decision'],'비활성 후보')
  for change,expected in [({'protected':True},'유지'),({'collection_ok':False},'유보'),({'registered':'2026-11-01'},'유보'),({'calls':3,'successes':2},'유보'),({'calls':20,'successes':17,'protected':True},'개선'),({'calls':20,'successes':20,'cost':'2'},'개선')]:self.assertEqual(classify(dict(base,**change))['decision'],expected)
  for change in [{'end':'2026-02-30'},{'cost':'NaN'},{'cap':'-1'},{'successes':1},{'calls':True},{'start':'2026-10-18'}]:
   with self.assertRaises(ValueError):classify(dict(base,**change))

def tearDownModule():
 path=str(ROOT/'.tmp/phase3.json')
 if path:Path(path).write_text(json.dumps(LOG,ensure_ascii=False,indent=2)+'\n')
