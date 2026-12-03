import copy, hashlib, json, os, subprocess, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
class Recorded(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.d=Path(self.tmp.name)
  for name in ['alpha','beta']:
   p=self.d/'skills'/name; p.mkdir(parents=True); (p/'SKILL.md').write_text(f'---\nname: {name}\ndescription: Synthetic skill\n---\n')
  self.c=[dict(case_id=f'X{i}',allowed=['alpha','beta'] if i==3 else ['alpha'],forbidden=[],none_reason=None,request='PRIVATE_CANARY') for i in range(1,5)]
  self.a=dict(schema_version=1,config=dict(model='fake',version='v1',settings={'n':1}),state='complete',rows=[dict(case_id=f'X{i}',round_number=1,status='ok',selection='beta' if i<3 else 'alpha') for i in range(1,5)])
  self.b=copy.deepcopy(self.a)
  for r in self.b['rows']: r['selection']='beta' if r['case_id'] in ['X3','X4'] else 'alpha'
 def run_cli(self,code=0,rounds=1):
  (self.d/'cases').write_text(''.join(json.dumps(c)+'\n' for c in self.c))
  for n,v in [('before',self.a),('after',self.b)]: (self.d/n).write_text(json.dumps(v))
  before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.d.rglob('*') if p.is_file()}
  args=[str(ROOT/'whet-skills'),'compare','--skills','skills','--cases','cases','--before','before','--after','after','--rounds',str(rounds)]
  r=subprocess.run(args,cwd=self.d,text=True,capture_output=True,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1'))
  with Path(str(ROOT/'.tmp/recorded-subprocess.jsonl')).open('a') as evidence:
   evidence.write(json.dumps(dict(argv=args,cwd=str(self.d),exit=r.returncode,stdout=r.stdout,stderr=r.stderr),ensure_ascii=False)+'\n')
  self.assertEqual(r.returncode,code,r.stderr); self.assertNotIn('PRIVATE_CANARY',r.stdout+r.stderr)
  self.assertEqual(before,{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.d.rglob('*') if p.is_file()}); self.assertFalse((self.d/'.tmp').exists())
  if code>=2: self.assertEqual(r.stdout,''); self.assertIn('사용자 제공 기록',r.stderr)
  return r
 def test_cards(self):
  r=self.run_cli(1); self.assertIn('정답 유지 · X3',r.stdout); self.assertIn('새 오답 · X4',r.stdout)
  self.b['rows'][-1]['selection']='alpha'; self.run_cli()
 def test_invalid(self):
  for change in [lambda: self.b['rows'].pop(),lambda: self.b['rows'].append(self.b['rows'][0]),lambda: self.b.update(schema_version=True),lambda: self.b['rows'][0].update(round_number=True),lambda: self.b['config']['settings'].update(n=True),lambda: self.b['config']['settings'].update(n=None),lambda: self.b['rows'][0].update(selection='unknown'),lambda: self.b['rows'][0].update(selecton='PRIVATE_CANARY')]:
   old=copy.deepcopy(self.b); change(); self.run_cli(2); self.b=old
 def test_abort_error(self):
  self.b.update(state='budget_exceeded',rows=[]); self.run_cli(3)
  self.b['config']['version']='other'; self.run_cli(2)
  self.b=copy.deepcopy(self.a); self.b['rows'][0].update(status='timeout',selection=None); self.run_cli(4)
 def test_rounds(self):
  self.run_cli(2,2)
  for run in [self.a,self.b]: run['rows']+= [dict(r,round_number=2) for r in self.a['rows'][:4]]
  self.run_cli(1,2)
 def test_numbers(self):
  self.b['config']['settings']['n']=1.0; self.run_cli(1)

 def test_none_and_forbidden(self):
  self.c[0].update(allowed=['NONE'],none_reason='needs_info')
  self.b['rows'][0]['selection']='NONE'; self.run_cli(1)
  self.c[1]['forbidden']=['beta']; self.b['rows'][1]['selection']='beta'; self.run_cli(1)
 def test_schema_edges(self):
  for value in [None,[],{},float('nan'),float('inf')]:
   self.b['config']['settings']['n']=value; self.run_cli(2)
  self.b=copy.deepcopy(self.a)
  self.a['rows'].pop(); self.b['rows'].pop(); self.run_cli(2)
 def test_socket_blocked(self):
  # sitecustomize executes before the public CLI imports any application code.
  (self.d/'sitecustomize.py').write_text("import socket\ndef blocked(*a, **k): raise AssertionError('network forbidden')\nsocket.socket=blocked\nsocket.create_connection=blocked\n")
  old=os.environ.get('PYTHONPATH'); os.environ['PYTHONPATH']=str(self.d)
  try: self.run_cli(1)
  finally:
   if old is None: os.environ.pop('PYTHONPATH',None)
   else: os.environ['PYTHONPATH']=old

 def test_raw_parse_diagnostics(self):
  self.run_cli(1)
  args=[str(ROOT/'whet-skills'),'compare','--skills','skills','--cases','cases','--before','before','--after','after']
  for raw in ['{', '{"schema_version":1,"schema_version":1}', json.dumps(dict(self.b, config=dict(self.b['config'],settings={'n':None})))]:
   (self.d/'after').write_text(raw)
   r=subprocess.run(args,cwd=self.d,text=True,capture_output=True)
   self.assertEqual(r.returncode,2);self.assertEqual(r.stdout,'');self.assertIn('after',r.stderr)
 def test_empty_and_invalid_abort(self):
  self.c=[]; self.run_cli(2)
  self.setUp(); self.b.update(state='budget_exceeded'); self.b['rows'][0]['selection']=False; self.run_cli(2)
