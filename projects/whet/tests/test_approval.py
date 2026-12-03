"""Defensive regression with synthetic incomplete or stale records only."""
import os
import hashlib
import json
import sqlite3
import shutil
from pathlib import Path
from test_phase3 import Phase3, ROOT

EVENTS=[]
class Approval(Phase3):
 def state(self):
  files={str(p.relative_to(self.lab)):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.lab.rglob('*') if p.is_file()}
  db=ROOT/'.tmp/synthetic-consumption.sqlite'
  c=sqlite3.connect(db)
  try: rows=c.execute('SELECT * FROM consumed ORDER BY id').fetchall()
  finally:c.close()
  return dict(files=files,ledger=rows)
 def reject(self,action):
  before=self.state()
  self.cli(action,2,simulate='TEST-ONLY')
  after=self.state();self.assertEqual(before,after)
  EVENTS.append(dict(action=action,before=before,after=after,exit=2,stdout_bytes=0))
 def test_incomplete_or_stale_records(self):
  for approved in [False,True]:
   for held in [False,True]:
    for defect in ['missing-selection','stale-selection','missing-candidate','duplicate-candidate','extra-field','wrong-type','stale-gate','missing-binding']:
     with self.subTest(approved=approved,held=held,defect=defect):
      if self.lab.exists():shutil.rmtree(self.lab)
      self.init()
      if held:
       shutil.copytree(self.lab/'candidate1',self.lab/'candidate2')
       p=self.lab/'candidate2/doc-summary/SKILL.md';p.write_text(p.read_text().replace('문서 요약','경쟁'))
      self.cli('compare',1 if held else 0)
      if approved:self.cli('approve',simulate='TEST-ONLY')
      p=self.lab/'receipt.json';r=json.loads(p.read_text());e=r['candidates'][-1]
      if defect=='missing-selection':e['after'].pop()
      elif defect=='stale-selection':e['before'][0]='NONE'
      elif defect=='missing-candidate':r['candidates'].pop()
      elif defect=='duplicate-candidate':r['candidates'].append(dict(e))
      elif defect=='extra-field':e['old_summary']=True
      elif defect=='wrong-type':r['mock']=1
      elif defect=='stale-gate':e['gate']=['old result']
      else:e.pop('binding')
      p.write_text(json.dumps(r))
      for action in ['approve','preview','seal']:self.reject(action)
 def test_changed_original_inputs(self):
  for approved in [False,True]:
   for source in ['registry','candidate','revision','receipt_id','experiment','recompare','public-card']:
    with self.subTest(approved=approved,source=source):
     if self.lab.exists():shutil.rmtree(self.lab)
     self.init();self.cli('compare')
     if approved:self.cli('approve',simulate='TEST-ONLY')
     if source=='registry':
      p=self.lab/'registry.json';r=json.loads(p.read_text());r['doc-summary']['active']=False;p.write_text(json.dumps(r))
     elif source=='candidate':
      p=self.lab/'candidate1/doc-summary/SKILL.md';p.write_text(p.read_text().replace('문서 요약','경쟁'))
     elif source=='public-card':(self.lab/'receipt.json').write_text(json.dumps({'source':'사용자 제공 기록','gate':[]}))
     elif source=='recompare':
      old=(self.lab/'receipt.json').read_bytes();self.cli('compare');(self.lab/'receipt.json').write_bytes(old)
     else:
      p=self.lab/'experiment.json';r=json.loads(p.read_text())
      if source=='revision':r['revision']+=1
      else:r['receipt_id' if source=='receipt_id' else 'nonce']='0'*32
      p.write_text(json.dumps(r))
     for action in ['approve','preview','seal']:self.reject(action)
 def test_pure_recalculation(self):
  from whet.sandbox import binding, active_registry, read, digest, evaluate_candidates
  import contextlib, io
  self.init();self.cli('compare')
  b,diffs=binding(self.lab);e=read(self.lab/'experiment.json');registry=active_registry(self.lab)
  b.update(nonce=e['nonce'],revision=e['revision'],receipt_id=e['receipt_id'],registry=registry,synthetic_set=digest(read(self.lab/'synthetic-set.json')))
  before=self.state();out=io.StringIO()
  with contextlib.redirect_stdout(out):
   result,_=evaluate_candidates(self.lab,b,registry,diffs)
  self.assertEqual(out.getvalue(),'');self.assertEqual(before,self.state());self.assertEqual(result,read(self.lab/'receipt.json'))
 def test_consumed_rejected_everywhere(self):
  self.init();self.cli('compare');self.cli('approve',simulate='TEST-ONLY');out=self.cli('preview');self.assertEqual(out.count('--- baseline description'),1)
  self.cli('seal')
  for action in ['preview','approve','seal']:self.reject(action)

def tearDownModule():
 Path(str(ROOT/'.tmp/state-evidence.json')).write_text(json.dumps(EVENTS,ensure_ascii=False,indent=2)+'\n')
