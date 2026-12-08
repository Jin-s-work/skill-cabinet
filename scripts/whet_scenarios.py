"""Four synthetic public-CLI experiments; no new provider or validation feedback."""
import argparse,csv,hashlib,json,os,subprocess,sys,uuid
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--out',type=Path,required=True);p.add_argument('--decision',action='store_true');p.add_argument('--domain',type=Path);a=p.parse_args();R=a.root.resolve();APP=R/'projects/whet';OUT=a.out.resolve();OUT.mkdir(parents=True,exist_ok=False);home=OUT/'home';home.mkdir();tmp=OUT/'tmp';tmp.mkdir();logs=[]
env=dict(PATH=os.environ['PATH'],HOME=str(home),TMPDIR=str(tmp),PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(R/'scripts/offline_policy')+os.pathsep+str(APP),GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_NOSYSTEM='1')
def write(path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False,indent=2))
def cli(args,want):
 p=subprocess.run([sys.executable,'-B','-m','whet',*map(str,args)],cwd=APP,env=env,capture_output=True,text=True);logs.append(dict(command=[str(x)for x in args[:2]if not str(x).startswith('--')],exit=p.returncode,stdout_sha256=hashlib.sha256(p.stdout.encode()).hexdigest(),stderr_sha256=hashlib.sha256(p.stderr.encode()).hexdigest(),stdout_bytes=len(p.stdout.encode()),stderr_bytes=len(p.stderr.encode())));write(OUT/'commands.json',logs);assert p.returncode==want,(args,p.returncode,p.stderr);return p
definition=json.loads((a.domain or R/'inputs/workshop/booking.json').read_text());roles={s['role']:s['id'] for s in definition['skills']};names={s['id']:s['name'] for s in definition['skills']};target_id=roles['change'];neighbor_id=roles['read'];names={k:names[k] for k in (target_id,neighbor_id)}
results={}
for kind in ('neighbor-harm','both-improve','zero-related','config-mismatch'):
 d=APP/'.tmp/decision-scenarios'/str(uuid.uuid4());d.mkdir(parents=True)
 target=target_id;neighbor=neighbor_id
 for name in (target,neighbor):
  f=d/'skills'/name/'SKILL.md';f.parent.mkdir(parents=True);f.write_text('---\nname: '+name+'\ndescription: Synthetic '+names[name]+' capability.\n---\n')
 sets={}
 for split in ('dev','validation'):
  sets[split]=[dict(case_id=f'raw-{d.name}-{split}-{i}',family=f'family-{d.name}-{split}-{i}',request=f'{split} request {i} {d.name} '+('DEV_ONLY' if split=='dev' else 'eval-boundary-token'),allowed=[target if i<6 else neighbor],forbidden=[neighbor if i<6 else target],none_reason=None,split=split,source='synthetic-decision-fixture',slice=kind) for i in range(12)]
  if kind=='zero-related':
   for row in sets[split]:row.update(allowed=[neighbor],forbidden=[target])
  (d/(split+'.jsonl')).write_text(''.join(json.dumps(r)+'\n' for r in sets[split]))
 dev=sets['dev'];val=sets['validation'];obs=[dict(case_id=r['case_id'],selection=r['allowed'][0],status='ok') for r in dev]
 if kind!='zero-related':
  for i in (0,6):obs[i]['selection']=neighbor if i==0 else target
 write(d/'observations.json',obs)
 c=dict(provider='fixed-mock',model='decision-fixed',model_version='v1',selection_settings={'temperature':0},price_date='synthetic-only',input_per_million=1,output_per_million=2,budget_usd=10,limits={k:dict(input=100000,output=2000) for k in ('select','generate')});write(d/'config.json',c)
 write(d/'proposal.json',dict(target_skill=target,failure_case_ids=[dev[i]['case_id'] for i in (0,6)] if kind!='zero-related' else [],hypothesis=definition['hypothesis'],proposed_description=definition['description']))
 for side in ('before','after'):
  selections=[r['allowed'][0] for r in val]
  if side=='before':
   for i in ((0,1,2) if kind=='neighbor-harm' else (0,1,6,7)):selections[i]=neighbor if i<6 else target
  elif kind=='neighbor-harm':selections[6]=target
  cfg=dict(model=c['model'],version=c['model_version'],settings={'temperature':1 if kind=='config-mismatch' and side=='after' else 0})
  write(d/(side+'.json'),dict(schema_version=1,config=cfg,state='complete',rows=[dict(case_id=r['case_id'],round_number=1,status='ok',selection=s) for r,s in zip(val,selections)]))
 write(d/'presentation.json',dict(catalog=names,original_ko=definition.get('original_ko','기존 합성 기능 설명입니다. 삭제 원문을 확인하세요.'),description_ko=definition.get('description_ko',definition['description']),source='합성 fixture 작성자의 한국어 풀이 · 모델의 속마음/실제 발화 아님'))
 cli(['improve','freeze','--dev',d/'dev.jsonl','--validation',d/'validation.jsonl','--freeze',d/'freeze.json'],0)
 plan=json.loads(cli(['improve','plan','--dev',d/'dev.jsonl','--skills',d/'skills','--freeze',d/'freeze.json','--config',d/'config.json','--target',target],0).stdout)
 write(d/'approval.json',dict(fingerprint=plan['approval_fingerprint'],approver='SYNTHETIC_TEST_ONLY'))
 spec={k:str(d/v) for k,v in dict(dev='dev.jsonl',dev_observations='observations.json',config='config.json',skills='skills',freeze='freeze.json',approval='approval.json',proposal='proposal.json',validation='validation.jsonl',before='before.json',after='after.json').items()};spec.update(presentation=str(d/'presentation.json'),target=target,baseline_reference='fixed synthetic decision acceptance');write(d/'spec.json',spec)
 want={'neighbor-harm':1,'both-improve':0,'zero-related':0,'config-mismatch':2}[kind]
 cli(['improve','experiment','--spec',d/'spec.json','--out',d/'experiment'],want)
 if kind not in ('zero-related','config-mismatch'):cli(['improve','experiment','--out',d/'experiment','--rescore'],want)
 capture=d/'experiment/provider-send.jsonl'
 if capture.exists():
  sent=[json.loads(x) for x in capture.read_text().splitlines()];assert len([x for x in sent if x['role']=='generate'])==1
  assert 'eval-boundary-token' not in capture.read_text()
  for row in val:assert row['case_id'] not in capture.read_text() and row['family'] not in capture.read_text()
 else:assert kind=='zero-related'
 decision=OUT/kind
 if a.decision:
  p=cli(['improve','decision','--experiment',d/'experiment','--out',decision],want if kind!='zero-related' else 1)
  doc=json.loads(p.stdout);assert doc['decision']['verdict']=={'neighbor-harm':'HOLD','both-improve':'PROPOSAL','zero-related':'WAITING','config-mismatch':'INVALID'}[kind]
 results[kind]=dict(experiment_exit=want,decision_exit=(doc['decision']['exit'] if a.decision else None),raw=str(d),spec=str(d/'spec.json'),experiment=str(d/'experiment'),decision=str(decision),exit=want,input_files={str(f.relative_to(d)):hashlib.sha256(f.read_bytes()).hexdigest() for f in d.glob('*') if f.is_file()})
write(OUT/'scenarios.json',results);print(json.dumps(results,indent=2))
