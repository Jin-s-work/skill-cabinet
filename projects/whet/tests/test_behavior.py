"""Public behavior CLI: independent allowed sets and fail-closed errors."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
P=Path(__file__).resolve().parents[1]
class BehaviorCLI(unittest.TestCase):
 def test_optional_and_errors(self):
  with tempfile.TemporaryDirectory() as tmp:
   d=Path(tmp)
   for name in ('alpha','beta'):
    s=d/'skills'/name;s.mkdir(parents=True);(s/'SKILL.md').write_text(f'---\nname: {name}\ndescription: Synthetic capability.\n---\n')
   rows=[dict(case_id=str(i),family='f',split='dev',request=f'Synthetic request {i}',allowed=['alpha','beta'],forbidden=[],none_reason=None) for i in (1,2)]
   (d/'cases').write_text(''.join(json.dumps(x)+'\n' for x in rows))
   (d/'relations').write_text(json.dumps(dict(schema_version=1,relations=[dict(kind='invariance',left='1',right='2')])))
   obj=dict(schema_version=1,config=dict(model='fixed',version='v1',settings={}),state='complete',rows=[dict(case_id=str(i),round_number=1,status='ok',selection=v) for i,v in [(1,'alpha'),(2,'beta')]])
   for name in ('before','after'):(d/name).write_text(json.dumps(obj))
   args=[sys.executable,'-B',str(P/'whet-skills'),'behavior','--target','alpha','--json']
   for name in ('skills','cases','relations','before','after'):args+=['--'+name,str(d/name)]
   r=subprocess.run(args,capture_output=True,text=True);self.assertEqual(r.returncode,1,r.stderr)
   j=json.loads(r.stdout);self.assertTrue(j['relations'][0]['after_pass']);self.assertIsNone(j['metrics']['after']['required_missing']['rate']);self.assertEqual(j['complete_families'],1)
   obj['rows'][0].update(status='timeout',selection=None);(d/'after').write_text(json.dumps(obj))
   r=subprocess.run(args,capture_output=True,text=True);self.assertEqual(r.returncode,4);self.assertEqual(r.stdout,'');self.assertNotIn('metrics',r.stderr)
