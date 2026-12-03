import json,unittest
from test_export_priorities import Priorities
from whet.project import digest
class Diagnostics(unittest.TestCase):
 call=Priorities.call
 prepare=Priorities.prepare
 def rows(self):
  def row(i,a,b,c,f='',n=''):return dict(case_id=i,allowed=a,forbidden=f,none_reason=n,before=b,after=c)
  return [row('A','parcel-track','return-guide','parcel-track'),row('B','parcel-track|return-guide','parcel-track','return-guide'),row('C','return-guide','parcel-track','return-guide'),row('D','NONE','NONE','mail-send','mail-send','no_skill_needed')]
 def setUp(self):
  Priorities.setUp(self)
  cfg=self.team/'project.json';v=json.loads(cfg.read_text());v['catalog']['mail-send']='Synthetic mail';v['catalog_fingerprint']=digest(v['catalog']);cfg.write_text(json.dumps(v))
 def test_target_public(self):
  result=self.prepare(self.rows());self.assertIn('정답 2 → 3',result.stdout)
  card=self.team/'changes/first/card.json';before=card.read_bytes()
  out=self.lab/'target.md';self.call('export','--dir',self.team,'--change','first','--out',out,'--target','parcel-track')
  text=out.read_text()
  for value in ('대상 필수 · 대상 선택 0/1 → 1/1','복수 허용 · 정답 1/1 → 1/1 · 대상 선택 1/1 → 0/1','대상 불허 · 대상 오선택 1/2 → 0/2','새 오답 1','변경 후 금지 선택 1','NONE 전용 · 정답 1/1 → 0/1','명시적 금지 · 금지 선택 0/1 → 1/1') :self.assertIn(value,text)
  self.assertEqual(card.read_bytes(),before)
 def test_unknown_target(self):
  self.prepare(self.rows());out=self.lab/'bad.md';self.call('export','--dir',self.team,'--change','first','--out',out,'--target','missing',expected=2);self.assertFalse(out.exists())
 def test_tamper(self):
  self.prepare(self.rows());p=self.team/'changes/first/cases.csv';p.write_text(p.read_text().replace('A,','Z,'));self.call('export','--dir',self.team,'--change','first','--out',self.lab/'bad.md','--target','parcel-track',expected=2)
 def test_rounds_duplicates_legacy_zero(self):
  from whet.skill_diagnostics import render
  from whet.evaluation import Pair
  source=dict(metadata=[{},{}],rows=[dict(case_id='A',allowed='parcel-track',forbidden='')])
  q=Pair('A',1,'NONE','parcel-track','고쳐짐',False,None)
  q2=Pair('A',2,'NONE','parcel-track','고쳐짐',False,None)
  text='\n'.join(render('parcel-track',{'parcel-track':'x'},source,[q,q,q2]))
  for s in ('0/2 → 2/2','고유 사례 1','1회차 분모 1','2회차 분모 1','복수 허용 · 미산정 · 분모 0'):self.assertIn(s,text)
  self.assertIn('미산정','\n'.join(render('parcel-track',{'parcel-track':'x'},source,[q],verified=False)))

 def test_unselected_sensitive_target_refused_no_partial(self):
  for target in ('private-route','secret-route','canary-route','confidential-route','holdout-route','sealed-route','validation-route'):
   with self.subTest(target=target):
    cfg=self.team/'project.json';v=json.loads(cfg.read_text());v['catalog'][target]='Synthetic unused';v['catalog_fingerprint']=digest(v['catalog']);cfg.write_text(json.dumps(v))
  self.prepare(self.rows());card=self.team/'changes/first/card.json';before=card.read_bytes()
  for target in ('private-route','secret-route','canary-route','confidential-route','holdout-route','sealed-route','validation-route'):
   out=self.lab/(target+'.md')
   result=self.call('export','--dir',self.team,'--change','first','--out',out,'--target',target,expected=2)
   self.assertNotIn(target,result.stdout+result.stderr);self.assertFalse(out.exists());self.assertEqual(card.read_bytes(),before)
  self.call('export','--dir',self.team,'--change','first','--out',self.lab/'safe.md','--target','parcel-track')
 def test_genuine_legacy_public_export_unavailable(self):
  self.prepare(self.rows());path=self.team/'changes/first/card.json';v=json.loads(path.read_text())
  old={k:v[k] for k in ('project_id','catalog','catalog_fingerprint','input','text','exit')}
  old['input'].pop('metadata');old['conditions']=None
  old['input_fingerprint']=digest(dict(project_id=old['project_id'],catalog=old['catalog'],input=old['input']))
  path.write_text(json.dumps(old));before=path.read_bytes()
  out=self.lab/'legacy.md';self.call('export','--dir',self.team,'--change','first','--out',out,'--target','parcel-track')
  text=out.read_text();self.assertIn('미산정 · 구형 기록의 검증 근거 부족',text);self.assertNotIn('대상 필수 · 대상 선택',text);self.assertIn('새 오답 1',text);self.assertEqual(path.read_bytes(),before)
 def test_validated_two_rounds_all_groups(self):
  from whet import recorded
  from whet.skill_diagnostics import render
  from pathlib import Path
  rows=self.rows();catalog={'parcel-track':'x','return-guide':'y','mail-send':'z'};choices=set(catalog)|{'NONE'}
  cases=dict(recorded.parse_label(dict(case_id=r['case_id'],allowed=r['allowed'].split('|'),forbidden=r['forbidden'].split('|') if r['forbidden'] else [],none_reason=r['none_reason'] or None),choices) for r in rows)
  runs=[];metadata=[]
  for side in ('before','after'):
   meta=dict(schema_version=1,config=dict(model='synthetic',version='v1',settings={}),state='complete');metadata.append(meta)
   data=dict(meta,rows=[dict(case_id=r['case_id'],round_number=n,status='ok',selection=r[side]) for n in (1,2) for r in rows]);path=self.lab/(side+'.json');path.write_text(json.dumps(data));runs.append(recorded.run(path,choices))
  # Public recorded compare supports multiple rounds; project CSV stays single-round.
  import subprocess
  from test_export_priorities import ROOT
  d=self.skills/'mail-send';d.mkdir();(d/'SKILL.md').write_text('---\nname: mail-send\ndescription: Synthetic mail\n---\n')
  labels=self.lab/'labels.jsonl';labels.write_text(''.join(json.dumps(dict(case_id=r['case_id'],allowed=r['allowed'].split('|'),forbidden=r['forbidden'].split('|') if r['forbidden'] else [],none_reason=r['none_reason'] or None))+'\n' for r in rows))
  argv=['python3','-B',str(ROOT/'whet-skills'),'compare','--skills',str(self.skills),'--cases',str(labels),'--before',str(self.lab/'before.json'),'--after',str(self.lab/'after.json'),'--rounds','2']
  result=subprocess.run(argv,cwd=ROOT,capture_output=True,text=True);self.history.append(dict(argv=argv,exit=result.returncode,stdout=result.stdout,stderr=result.stderr));self.assertEqual(result.returncode,1,result.stderr);self.assertIn('1회차 · 4건 · 정답 2 → 3',result.stdout);self.assertIn('2회차 · 4건 · 정답 2 → 3',result.stdout)
  pairs=recorded.compare(cases,(1,2),*runs,choices)
  text='\n'.join(render('parcel-track',catalog,dict(rows=rows,metadata=metadata),pairs))
  for value in ('대상 필수 · 대상 선택 0/2 → 2/2','복수 허용 · 정답 2/2 → 2/2 · 대상 선택 2/2 → 0/2','대상 불허 · 대상 오선택 2/4 → 0/4','NONE 전용 · 정답 2/2 → 0/2','명시적 금지 · 금지 선택 0/2 → 2/2','1회차 분모 2','2회차 분모 2'):self.assertIn(value,text)
  from whet.evaluation import gate_reasons
  self.assertTrue(gate_reasons(pairs));self.assertEqual(sum(q.category=='새 오답' for q in pairs),2);self.assertEqual(sum(q.forbidden for q in pairs),2)
