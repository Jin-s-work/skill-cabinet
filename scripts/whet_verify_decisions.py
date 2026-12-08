"""Independent set arithmetic on raw JSON; never imports product scoring/projection."""
import argparse,hashlib,json,os,subprocess,sys,time
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--scenarios',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();R=a.root.resolve();S=json.loads(a.scenarios.read_text());calls=[];results={};start=time.perf_counter()
def read(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def invoke(args,code):
 t=time.perf_counter();q=subprocess.run([sys.executable,'-B',str(R/'projects/whet/whet-skills'),'improve','decision',*args],cwd=R,capture_output=True,text=True,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(R/'scripts/offline_policy')+os.pathsep+str(R/'projects/whet')));calls.append(dict(command=['improve','decision'],exit=q.returncode,wall=time.perf_counter()-t,stdout_sha256=hashlib.sha256(q.stdout.encode()).hexdigest(),stderr_sha256=hashlib.sha256(q.stderr.encode()).hexdigest(),stdout_bytes=len(q.stdout.encode()),stderr_bytes=len(q.stderr.encode())));assert q.returncode==code,(q.args,q.returncode,q.stderr);return json.loads(q.stdout)
for kind,s in S.items():
 raw=Path(s['raw']);d=read(Path(s['decision'])/'export.json');target=d['target'];code=d['decision']['exit'];val=[json.loads(x) for x in (raw/'validation.jsonl').read_text().splitlines()];metrics=d['metrics'];exp=Path(s['experiment']);capture=exp/'provider-send.jsonl';pin=sha(exp/'pin.json') if (exp/'pin.json').exists() else None
 db=R/'projects/whet/.tmp/offline-experiments-v2/experiments.sqlite';dbhash=sha(db);frozen={str(p):sha(p) for p in exp.rglob('*') if p.is_file()}
 if kind!='zero-related':
  sent=[json.loads(x) for x in capture.read_text().splitlines()];assert sum(x['role']=='generate' for x in sent)==1
  for v in val:
   for k in ('case_id','family','request'):assert v[k] not in capture.read_text()
  dev=[json.loads(x) for x in (raw/'dev.jsonl').read_text().splitlines()]
  generation=next(x['payload'] for x in sent if x['role']=='generate')
  assert len(generation['failures'])==2
  for f,i in zip(generation['failures'],(0,6)):
   assert (f['case_id'],f['request'],f['expected'],f['forbidden'])==(dev[i]['case_id'],dev[i]['request'],dev[i]['allowed'],dev[i]['forbidden'])
 else:
  assert not capture.exists() and not (exp/'candidate').exists()
  dev=[json.loads(x) for x in (raw/'dev.jsonl').read_text().splitlines()]
  assert not any(target in row['allowed'] for row in dev) and not any(target in row['allowed'] for row in val)
 if kind in ('neighbor-harm','both-improve'):
  before={r['case_id']:r['selection'] for r in read(raw/'before.json')['rows']};after={r['case_id']:r['selection'] for r in read(raw/'after.json')['rows']};rows=[]
  fam={r['family']:'DEC-F'+str(i+1) for i,r in enumerate(val)}
  for i,r in enumerate(val):
   b=before[r['case_id']];c=after[r['case_id']];bc=b in r['allowed'];ac=c in r['allowed'];category='고쳐짐' if not bc and ac else '새 오답' if bc and not ac else '정답 유지' if bc else '오답 유지'
   pub=dict(alias='DEC-C'+str(i+1),family=fam[r['family']],round=1,allowed=sorted(r['allowed']),forbidden=sorted(r['forbidden']),before=b,after=c,category=category,phase='validation',none_reason=r.get('none_reason'));rows.append(pub)
  assert {r['alias']:r for r in rows}=={r['alias']:r for r in d['cases']}
  pops={};hits={}
  for side in ('before','after'):
   for key,pop,pred in [('target_missing', [r for r in rows if r['allowed']==[target]],lambda r:r[side]!=target),('target_overselection',[r for r in rows if target not in r['allowed']],lambda r:r[side]==target),('total',rows,lambda r:r[side] in r['allowed'])]:
    k=key+'_'+side;pops[k]=pop;hits[k]=[r for r in pop if pred(r)]
  pops['neighbor_new_wrong']=[r for r in rows if target not in r['allowed'] and r['before'] in r['allowed']];hits['neighbor_new_wrong']=[r for r in pops['neighbor_new_wrong'] if r['after'] not in r['allowed']]
  pops['neighbor_forbidden']=[r for r in rows if target not in r['allowed']];hits['neighbor_forbidden']=[r for r in pops['neighbor_forbidden'] if r['after'] in r['forbidden']]
  for k,pop in pops.items():
   m=metrics[k];assert (m['numerator'],m['denominator'])==(len(hits[k]),len(pop)),k
   assert sorted(m['cases'],key=lambda r:r['alias'])==sorted(hits[k],key=lambda r:r['alias']),k
   assert sorted(m['population'],key=lambda r:r['alias'])==sorted(pop,key=lambda r:r['alias']),k
  assert [metrics['total_'+s]['numerator'] for s in ('before','after')]==([9,11] if kind=='neighbor-harm' else [8,12])
 else:
  for k in ('target_missing_before','target_missing_after','target_overselection_before','target_overselection_after','neighbor_new_wrong','neighbor_forbidden','total_before','total_after'):
   assert metrics[k]['numerator'] is None and metrics[k]['denominator']==(0 if kind=='zero-related' else 12) and metrics[k]['cases']==[]
  if kind=='config-mismatch':
   assert read(raw/'before.json')['config']!=read(raw/'after.json')['config'] and len(d['cases'])==12
   public={r['alias']:r for r in d['cases']}
   b={r['case_id']:r['selection'] for r in read(raw/'before.json')['rows']};c={r['case_id']:r['selection'] for r in read(raw/'after.json')['rows']}
   for i,r in enumerate(val):
    q=public['DEC-C'+str(i+1)];assert (q['family'],q['round'],q['before'],q['after'],q['allowed'],q['forbidden'])==('DEC-F'+str(i+1),1,b[r['case_id']],c[r['case_id']],r['allowed'],r['forbidden'])
  else:assert d['cases']==[] and d['candidate'] is None
 n=0 if kind=='zero-related' else 12
 assert [metrics[k]['numerator'] for k in ('cases','families','rounds','pairs')]==[n,n,int(bool(n)),n]
 assert all(metrics[k]['numerator'] is None and metrics[k]['denominator']==0 and metrics[k]['population']==[] for k in ('aa','cost'))
 assert d['decision']['verdict']=={'neighbor-harm':'HOLD','both-improve':'PROPOSAL','zero-related':'WAITING','config-mismatch':'INVALID'}[kind]
 for v in val:assert v['case_id'] not in json.dumps(d) and v['family'] not in json.dumps(d)
 ref=d['replay']['ref'];assert invoke(['--ref',ref],code)==d
 for k,m in metrics.items():
  replay=invoke(['--ref',ref,'--metric',k],code);assert replay['evidence']==m;assert replay['candidate']==d['candidate'] and replay['configuration']==d['configuration']
  for alias in sorted({r['alias'] for r in m['population']}):
   replay=invoke(['--ref',ref,'--metric',k,'--case',alias],code);e=replay['evidence'];assert (e['numerator'],e['denominator'])==(m['numerator'],m['denominator']);assert e['population']==[r for r in m['population'] if r['alias']==alias];assert e['cases']==[r for r in m['cases'] if r['alias']==alias];assert replay['candidate']==d['candidate']
 assert sha(db)==dbhash;assert frozen=={str(p):sha(p) for p in exp.rglob('*') if p.is_file()};assert pin==(sha(exp/'pin.json') if (exp/'pin.json').exists() else None)
 results[kind]=dict(verdict=d['decision']['verdict'],exit=code,metrics={k:[m['numerator'],m['denominator']] for k,m in metrics.items()},source_sha=d['fingerprints'],original_files_unchanged=True,generator_calls=0 if kind=='zero-related' else 1,validation_payload_leaks=0)
 # Preserve completed evidence even if a subsequent scenario fails.
 a.out.write_text(json.dumps(dict(state='running',results=results,calls=calls),ensure_ascii=False,indent=2))
for kind, scenario in S.items():
 public = read(R/'gallery/dist/whet'/kind/'result.json')
 fresh = read(Path(scenario['decision'])/'export.json')
 for field in ('source','target','decision','metrics','cases','candidate','configuration'):
  assert public[field] == fresh[field], (kind, field, 'published example differs from fresh CLI')
a.out.write_text(json.dumps(dict(state='self-verified',real_browser='not assessed by this CLI verifier',wall=time.perf_counter()-start,results=results,replay_calls=len(calls),calls=calls),ensure_ascii=False,indent=2));print(json.dumps(dict(state='self-verified',replay_calls=len(calls),wall=time.perf_counter()-start)))
