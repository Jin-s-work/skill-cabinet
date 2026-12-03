"""Public R4 Markdown acceptance, entirely synthetic and offline."""
import csv,json,os,subprocess,tempfile,unittest
from pathlib import Path
ROOT=Path(os.environ.get('EXPORT_LAB_ROOT',Path(__file__).resolve().parents[1]))
class Priorities(unittest.TestCase):
 def setUp(self):
  (ROOT/'.tmp').mkdir(exist_ok=True);self.t=tempfile.TemporaryDirectory(dir=ROOT/'.tmp');self.addCleanup(self.t.cleanup)
  self.lab=Path(self.t.name);self.team=self.lab/'team';self.skills=self.lab/'skills';self.history=[]
  for name in ('parcel-track','return-guide'):
   d=self.skills/name;d.mkdir(parents=True);(d/'SKILL.md').write_text(f'---\nname: {name}\ndescription: Synthetic routing skill\n---\n')
  self.call('init','--dir',self.team,'--skills',self.skills)
 def call(self,*args,expected=0):
  argv=['python3','-B',str(ROOT/'whet-skills'),'project',*map(str,args)]
  p=subprocess.run(argv,cwd=ROOT,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=15)
  self.history.append(dict(argv=argv,exit=p.returncode,stdout=p.stdout,stderr=p.stderr));self.assertEqual(p.returncode,expected,str(self.history));return p
 def rows(self):
  return [dict(case_id=f'P{i:03}',allowed='parcel-track',forbidden='',none_reason='',before='return-guide' if i<=2 else 'parcel-track',after='return-guide' if i==100 else 'parcel-track') for i in range(1,101)]
 def prepare(self,rows,expected=1):
  d=self.team/'changes/first'
  with (d/'cases.csv').open('w') as f:
   w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
  for side in ('before','after'):(d/(side+'-meta.json')).write_text(json.dumps(dict(schema_version=1,config=dict(model='synthetic',version='v1',settings={}),state='complete')))
  return self.call('compare','--dir',self.team,'--change','first',expected=expected)
 def export(self,expected=0):
  path=self.lab/'review.md';self.call('export','--dir',self.team,'--change','first','--out',path,expected=expected);return path
 def test_red_p100_first_ten_lines(self):
  result=self.prepare(self.rows());self.assertIn('정답 98 → 99',result.stdout)
  path=self.export();text=path.read_text();top='\n'.join(text.splitlines()[:10])
  for token in ('보류','P100','parcel-track','return-guide','새 오답'):self.assertIn(token,top,str(self.history))
  self.assertLess(text.index('P100'),text.index('| 사례 ID |'))
 def full_rows(self,text):
  # The official table ends at its blank line; parent evidence is a separate table.
  table=text.split('| --- | --- | --- | --- | --- | --- |',1)[1].split('\n\n',1)[0]
  return [line.split('|')[1:-1] for line in table.splitlines() if line.startswith('|')]
 def test_official_table_excludes_later_evidence(self):
  text='| 사례 ID | 회차 | 전 | 후 | 분류 | 금지 |\n| --- | --- | --- | --- | --- | --- |\n| A | 1 | x | y | 고쳐짐 | 아니오 |\n\n직전 대비\n| 별도 사례 | 근거 |\n| B | 라벨만 |\n'
  self.assertEqual([r[0].strip() for r in self.full_rows(text)],['A'])
 def test_full_table_and_immutability(self):
  self.prepare(self.rows());before=(self.team/'changes/first/card.json').read_bytes();out=self.export();text=out.read_text();old=out.read_bytes()
  self.assertEqual([r[0].strip() for r in self.full_rows(text)],[f'P{i:03}' for i in range(1,101)])
  self.assertIn('고유 사례 100건 · 분모 100건 · 정답 98→99 · 고쳐짐 2 · 새 오답 1 · 변경 후 금지 선택 0',text)
  self.assertIn('사용자 제공 기록 · 1회차(100건)',text);self.assertIn('발행 자격 false',text);self.assertIn('첫 변경',text)
  self.assertEqual(out.stat().st_mode&0o777,0o444);self.export(expected=2);self.assertEqual(out.read_bytes(),old);self.assertEqual((self.team/'changes/first/card.json').read_bytes(),before)
 def test_priority_stability_overlap_and_overflow(self):
  rows=self.rows()[:10]
  for i in range(2,10):rows[i]['after']='return-guide'
  # Both reasons occur late, ahead of earlier regression-only rows.
  for i in (7,8):rows[i]['forbidden']='return-guide'
  rows[9]['before']='return-guide';rows[9]['forbidden']='return-guide'
  self.prepare(rows);text=self.export().read_text();top=text.split('| 사례 ID |')[0];bullets=[x for x in top.splitlines() if x.startswith('- ')]
  self.assertEqual([x.split()[1] for x in bullets],['P008','P009','P003','P004','P005'])
  self.assertIn('새 오답 · 금지 선택',bullets[0]);self.assertEqual(top.count('P008'),1);self.assertIn('외 3건',top)
  self.assertIn('새 오답 7 · 변경 후 금지 선택 3',top);self.assertEqual([r[0].strip() for r in self.full_rows(text)],[f'P{i:03}' for i in range(1,11)])
 def test_pass_none_multiple_allowed_and_unexpected_none(self):
  rows=self.rows()[:4];rows[2].update(allowed='parcel-track|return-guide',before='parcel-track',after='return-guide');rows[3].update(allowed='NONE',none_reason='no_skill_needed',before='NONE',after='NONE')
  self.prepare(rows,expected=0);text=self.export().read_text();self.assertNotIn('검토할 사례',text);self.assertIn('strict 비교 통과',text)
  # A new independent project checks unexpected NONE as a regression.
  self.team=self.lab/'none-team';self.call('init','--dir',self.team,'--skills',self.skills);rows[2].update(allowed='parcel-track',after='NONE')
  self.prepare(rows);path=self.lab/'review.md';path.unlink();text=self.export().read_text();self.assertIn('parcel-track → NONE · 새 오답',text)
 def test_no_improvement_and_tie_reasons(self):
  for name,tie in [('same',False),('tie',True)]:
   self.team=self.lab/name;self.call('init','--dir',self.team,'--skills',self.skills)
   rows=self.rows()[:2]
   if tie:rows[1].update(before='parcel-track',after='return-guide')
   else:
    for r in rows:r.update(before='parcel-track',after='parcel-track')
   self.prepare(rows);out=self.lab/'review.md'
   if out.exists():out.unlink()
   text=self.export().read_text();self.assertIn('동률' if tie else '개선 없음',text)
   if not tie:self.assertNotIn('검토할 사례',text)
 def test_sensitive_hidden_row_refuses_partial_file(self):
  rows=self.rows();rows[50]['case_id']='SECRET_TOKEN'
  self.prepare(rows);path=self.export(expected=2);self.assertFalse(path.exists())
 def test_priority_deduplicates_case_round(self):
  from whet.project_repeat import priority_cases
  from whet.evaluation import Pair
  one=Pair('X',1,'parcel-track','return-guide','새 오답',True,None);two=Pair('X',2,'parcel-track','return-guide','새 오답',False,None)
  ranked=priority_cases([one,one,two]);self.assertEqual(len(ranked),2);self.assertTrue(ranked[0]['regressed'] and ranked[0]['forbidden']);self.assertEqual(ranked[1]['pair'].round_number,2)
if __name__=='__main__':unittest.main()
