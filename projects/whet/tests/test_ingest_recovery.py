"""Public receipt/retry acceptance. All inputs and responses are synthetic."""
from contextlib import closing
import copy,json,os,signal,sqlite3,subprocess,sys,tempfile,time,unittest,uuid
from pathlib import Path
from whet.telemetry import ROOT
S=dict(project_id='SYNTHETIC_ORIGINAL_PROJECT',environment='test',collector='local',collector_version='v1',skill_id='doc-summary',version='v1',source='synthetic-load')
def event(n):
 u=str(uuid.UUID(int=n+1));return dict(S,event_id=u,task_id=u,attempt_id=u,correlation_id=None,ts='2026-12-01T00:00:00Z',kind='start',status=None,model='local-a',latency_ms=None,tokens_in=None,tokens_out=None)
class Recovery(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'.tmp');self.addCleanup(self.tmp.cleanup);self.d=Path(self.tmp.name);self.project=None;self.s=dict(S);self.db=self.d/'events.db';self.logs=[]
  self.env=dict(PATH=os.environ['PATH'],HOME=str(self.d),TMPDIR=str(self.d),PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(ROOT))
 def setup_project(self):
  self.project=self.d/'project'
  p=self.call('project','init','--dir',self.project,'--skills',ROOT/'skills');self.assertEqual(p.returncode,0,p.stderr)
  self.s['project_id']=json.loads((self.project/'project.json').read_text())['project_id'];self.db=self.project/'events.db'
 def call(self,*args):
  p=subprocess.run([sys.executable,'-B','-m','whet',*map(str,args)],cwd=ROOT,env=self.env,text=True,capture_output=True)
  self.logs.append(dict(argv=list(map(str,args)),exit=p.returncode,stdout=p.stdout,stderr=p.stderr));return p
 def row(self,n):return dict(event(n),**self.s)
 def command(self,rows,receipt=None):
  self.reg=self.d/'registry.json';self.reg.write_text(json.dumps(dict(schema_version=2,scopes=[self.s])))
  self.input=self.d/'input.json';self.input.write_text(json.dumps(rows))
  cmd=['execution','ingest','--db',self.db,'--registry',self.reg,'--input',self.input]
  if self.project:cmd+=['--project',self.project]
  if receipt is not None:cmd+=['--receipt',receipt]
  return cmd
 def ingest(self,rows,receipt=None):return self.call(*self.command(rows,receipt))
 def raw(self):
  with closing(sqlite3.connect(self.db)) as c:return c.execute('SELECT event_id,identity,payload FROM execution_events ORDER BY event_id').fetchall()
 def snap(self):
  cmd=['execution','snapshot','--db',self.db,'--registry',self.reg,'--start','2026-12-01T00:00:00Z','--end','2026-12-02T00:00:00Z']
  if self.project:cmd+=['--project',self.project]
  p=self.call(*cmd);self.assertEqual(p.returncode,0,p.stderr);return json.loads(p.stdout)
 def test_original_partial_commit_and_adapter(self):
  a,b=self.row(0),self.row(1);self.assertEqual(self.ingest([a]).returncode,0);original=self.raw()[0]
  p=self.ingest([b,dict(a,model='local-b')]);self.assertEqual(p.returncode,2);self.assertEqual(p.stdout,'');self.assertEqual(len(self.raw()),2);self.assertIn(original,self.raw());self.assertEqual(len(self.snap()['event_ids']),2)
  # adapter commits per accepted event and reports 1-based failing position.
  from whet.telemetry import synthetic_events
  t=synthetic_events()[0];f=self.d/'adapter.jsonl';f.write_text(json.dumps(t)+'\n'+json.dumps(dict(t,tokens_in=999)))
  p=self.call('adapter','--db',self.d/'adapter.db','--events',f);self.assertEqual(p.returncode,2);r=json.loads(p.stderr);self.assertEqual((r['committed'],r['retry_line']),(1,2))
 def test_receipt_mixed_and_retry(self):
  for project in (False,True):
   with self.subTest(project=project):
    if project:self.setup_project()
    a,b,c=self.row(0),self.row(1),self.row(2);self.assertEqual(self.ingest([a]).returncode,0);original=self.raw()[0]
    out=self.d/('mixed-'+str(project)+'.json');p=self.ingest([b,a,dict(a,model='local-b'),c],out);self.assertEqual(p.returncode,2,p.stderr)
    r=json.loads(out.read_text());self.assertEqual((r['new'],r['duplicates'],r['first_failure_row'],r['unprocessed'],r['stage'],r['state']),(1,1,3,1,'processing','failed'));self.assertEqual(len(self.raw()),2);self.assertIn(original,self.raw())
    ok=self.d/('retry-'+str(project)+'.json');p=self.ingest([a,b,c],ok);self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout,'{"state":"accepted"}\n');r2=json.loads(ok.read_text());self.assertEqual((r2['new'],r2['duplicates']),(1,2));self.assertNotEqual(r['run_id'],r2['run_id']);self.assertEqual(len(self.snap()['event_ids']),3)
    before=ok.read_bytes();p=self.ingest([a,b,c],ok);self.assertEqual(p.returncode,2);self.assertEqual(ok.read_bytes(),before)
 def test_preflight_and_output_safety(self):
  for project in (False,True):
   if project:self.setup_project()
   for label,rows in [('empty',[]),('invalid',[dict(self.row(0),request='SYNTHETIC_BODY',api_key='SYNTHETIC_KEY')])]:
    out=self.d/(label+str(project)+'.json');p=self.ingest(rows,out);self.assertEqual(p.returncode,2,p.stderr);r=json.loads(out.read_text());self.assertEqual((r['new'],r['duplicates'],r['stage']),(0,0,'preflight'))
    text=p.stdout+p.stderr+out.read_text()
    for mark in ('SYNTHETIC_BODY','SYNTHETIC_KEY',self.s['project_id'],self.row(0)['event_id']):self.assertNotIn(mark,text)
    self.assertIn('SYNTHETIC_BODY',json.dumps(rows)) if label=='invalid' else None
   # No DB is created when output cannot be prepared, or aliases input/DB/sidecars.
   if self.db.exists():self.fail('preflight must not create DB')
   cmd=self.command([self.row(0)],self.input if hasattr(self,'input') else self.d/'input.json');p=self.call(*cmd);self.assertEqual(p.returncode,2);self.assertFalse(self.db.exists())
   out=self.d/('blocked'+str(project));out.mkdir();out.chmod(0o500)
   try:p=self.ingest([self.row(0)],out/'receipt.json');self.assertEqual(p.returncode,2);self.assertFalse(self.db.exists())
   finally:out.chmod(0o700)
 def test_concurrent_conflict(self):
  for project in (False,True):
   if project:self.setup_project()
   # Initializer is a separate process; A/B compete for the same new identity.
   self.assertEqual(self.ingest([self.row(99)]).returncode,0)
   cmds=[]
   for i in range(6):
    cmd=self.command([dict(self.row(0),model='local-a' if i%2==0 else 'local-b')],self.d/f'concurrent-{project}-{i}.json')
    source=self.d/f'batch-{project}-{i}.json';source.write_text(self.input.read_text());cmd[cmd.index('--input')+1]=source;cmds.append(cmd)
   procs=[subprocess.Popen([sys.executable,'-B','-m','whet',*map(str,c)],cwd=ROOT,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for c in cmds]
   codes=[]
   for cmd,p in zip(cmds,procs):
    stdout,stderr=p.communicate();codes.append(p.returncode);self.logs.append(dict(argv=list(map(str,cmd)),exit=p.returncode,stdout=stdout,stderr=stderr))
   self.assertEqual(set(codes),{0,2});saved=self.raw();self.assertEqual(len(saved),2)
   winner=json.loads(next(r[2] for r in saved if r[0]==self.row(0)['event_id']))['model']
   for i,code in enumerate(codes):
    r=json.loads((self.d/f'concurrent-{project}-{i}.json').read_text());self.assertEqual(r['exit_code'],code);self.assertEqual(code,0 if ('local-a' if i%2==0 else 'local-b')==winner else 2)
   self.assertEqual(self.raw(),saved);self.assertEqual(len(self.snap()['event_ids']),2)
 def test_killed_after_commit_then_same_file_retry(self):
  for project in (False,True):
   if project:self.setup_project()
   rows=[self.row(n+200) for n in range(1000)];out=self.d/f'killed-{project}.json';cmd=self.command(rows,out)
   p=subprocess.Popen([sys.executable,'-B','-m','whet',*map(str,cmd)],cwd=ROOT,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
   try:
    deadline=time.monotonic()+30
    while time.monotonic()<deadline and p.poll() is None:
     try:
      with closing(sqlite3.connect(self.db.as_uri()+'?mode=ro',uri=True)) as c:n=c.execute('SELECT COUNT(*) FROM execution_events').fetchone()[0]
      if n:os.kill(p.pid,signal.SIGKILL);break
     except sqlite3.Error:pass
     time.sleep(.001)
    stdout,stderr=p.communicate(timeout=30);self.logs.append(dict(argv=list(map(str,cmd)),exit=p.returncode,stdout=stdout.decode(),stderr=stderr.decode()));self.assertEqual(p.returncode,-signal.SIGKILL,(stdout,stderr));self.assertFalse(out.exists())
   finally:
    if p.poll() is None:p.kill();p.communicate()
   saved=self.raw();self.assertTrue(out.with_name('.'+out.stem+'.pending.json').exists());p=self.call(*cmd);self.assertEqual(p.returncode,2);self.assertEqual(self.raw(),saved)
   self.kill_observations=getattr(self,'kill_observations',[])+[dict(project=project,committed_before_retry=len(saved),raw_rows=saved)];self.assertGreater(len(saved),0);retry=self.d/f'after-kill-{project}.json';p=self.ingest(rows,retry);self.assertEqual(p.returncode,0,p.stderr);r=json.loads(retry.read_text());self.assertEqual((r['new'],r['duplicates']),(1000-len(saved),len(saved)));self.assertEqual(len(self.raw()),1000);self.assertTrue(set(saved)<=set(self.raw()));self.assertEqual(len(self.snap()['event_ids']),1000)

 def test_interrupt_receipt_and_stale_pending(self):
  for project in (False,True):
   if project:self.setup_project()
   rows=[self.row(n+5000) for n in range(1000)];out=self.d/f'interrupted-{project}.json';cmd=self.command(rows,out)
   p=subprocess.Popen([sys.executable,'-B','-m','whet',*map(str,cmd)],cwd=ROOT,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
   try:
    deadline=time.monotonic()+30
    while p.poll() is None and time.monotonic()<deadline:
     try:
      with closing(sqlite3.connect(self.db.as_uri()+'?mode=ro',uri=True)) as c:n=c.execute('SELECT COUNT(*) FROM execution_events').fetchone()[0]
      if n:os.kill(p.pid,signal.SIGTERM);break
     except sqlite3.Error:pass
     time.sleep(.001)
    stdout,stderr=p.communicate(timeout=30);self.logs.append(dict(argv=list(map(str,cmd)),exit=p.returncode,stdout=stdout,stderr=stderr));self.assertEqual(p.returncode,2);r=json.loads(out.read_text());self.assertEqual(r['state'],'interrupted');self.assertFalse(r['counts_exact']);self.assertIsNone(r['first_failure_row'])
   finally:
    if p.poll() is None:p.kill();p.communicate()
   saved=self.raw();retry=self.d/f'resume-{project}.json';self.assertEqual(self.ingest(rows,retry).returncode,0);r=json.loads(retry.read_text());self.assertEqual((r['new'],r['duplicates']),(1000-len(saved),len(saved)));self.assertTrue(set(saved)<=set(self.raw()))
 def test_aliases_and_privacy_positive_controls(self):
  for project in (False,True):
   if project:self.setup_project()
   for target in [self.db,*[Path(str(self.db)+s) for s in ('-wal','-shm','-journal')]]:
    p=self.ingest([self.row(0)],target);self.assertEqual(p.returncode,2);self.assertFalse(self.db.exists())
   rows=[self.row(0)];self.command(rows)
   for target in (self.reg,self.input,self.input.with_name('.input.pending.json')):
    if target.name=='.input.pending.json':continue
    before=target.read_bytes();p=self.call('execution','ingest','--registry',self.reg,'--db',self.db,'--input',self.input,'--receipt',target);self.assertEqual(p.returncode,2);self.assertEqual(target.read_bytes(),before);self.assertFalse(self.db.exists())
   out=self.d/f'privacy-{project}.json';p=self.ingest(rows,out);self.assertEqual(p.returncode,0);public=p.stdout+p.stderr+out.read_text()
   for mark in (self.s['project_id'],rows[0]['event_id']):
    self.assertIn(mark,json.dumps(rows));self.assertNotIn(mark,public)
   bad=self.d/f'body-{project}.json';p=self.ingest([dict(self.row(1),request='SYNTHETIC_BODY',api_key='SYNTHETIC_KEY')],bad)
   self.assertEqual(p.returncode,2)
   for mark in ('SYNTHETIC_BODY','SYNTHETIC_KEY'):self.assertNotIn(mark,p.stdout+p.stderr+bad.read_text())

 def test_preflight_valid_prefix_invalid_suffix(self):
  for project in (False,True):
   if project:self.setup_project()
   out=self.d/f'prefix-{project}.json';p=self.ingest([self.row(0),dict(self.row(1),kind='BAD')],out);self.assertEqual(p.returncode,2)
   r=json.loads(out.read_text());self.assertEqual((r['new'],r['first_failure_row'],r['unprocessed'],r['stage']),(0,2,2,'preflight'));self.assertFalse(self.db.exists())
 def test_malformed_input_receipt(self):
  cmd=self.command([self.row(0)],self.d/'broken.json');self.input.write_text('{"request":"SYNTHETIC_BODY",')
  p=self.call(*cmd);self.assertEqual(p.returncode,2);r=json.loads((self.d/'broken.json').read_text());self.assertEqual(r['stage'],'preflight');self.assertIsNone(r['input_rows']);self.assertEqual(r['new'],0);self.assertFalse(self.db.exists());self.assertNotIn('SYNTHETIC_BODY',p.stderr+json.dumps(r))

 def test_pending_and_symlink_input_collision(self):
  for project in (False,True):
   if project:self.setup_project()
   self.command([self.row(0)])
   out=self.d/f'alias-{project}.json';pending=out.with_name('.'+out.stem+'.pending.json');pending.write_text(self.input.read_text());before=pending.read_bytes()
   cmd=['execution','ingest','--registry',self.reg,'--db',self.db,'--input',pending,'--receipt',out]
   if self.project:cmd+=['--project',self.project]
   p=self.call(*cmd);self.assertEqual(p.returncode,2);self.assertEqual(pending.read_bytes(),before);self.assertFalse(self.db.exists());self.assertFalse(out.exists())
   link=self.d/f'link-{project}.json';link.symlink_to(self.input);p=self.ingest([self.row(0)],link);self.assertEqual(p.returncode,2);self.assertTrue(link.is_symlink());self.assertFalse(self.db.exists())
