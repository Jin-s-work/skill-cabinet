"""Create fresh local synthetic input and actual experiment/maintenance evidence."""
import sys,json,uuid,subprocess,hashlib,csv,argparse,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];APP=ROOT/'projects/whet'
sys.path.insert(0,str(APP))
from whet.runtime_layout import ensure_runtime_layout
ensure_runtime_layout(ROOT)
from whet.project import digest
from whet.step5 import POLICY
from whet.execution import Ledger
from whet.telemetry import Store
parser=argparse.ArgumentParser();parser.add_argument('--domain',type=Path,default=ROOT/'step6/domain-equipment.json');args=parser.parse_args();domain=json.loads(args.domain.read_text());roles={s['role']:s['id'] for s in domain['skills']};names={s['id']:s['name'] for s in domain['skills']};read_id,change_id,unique_id,alternate_id=[roles[k] for k in ['read','change','unique','alternate']]
domain_namespace=hashlib.sha256(json.dumps(dict(project=domain['project'],skills=domain['skills']),ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def case_id(kind,ordinal=None):return 'person-alice-'+domain_namespace+'-'+kind+('' if ordinal is None else '-'+str(ordinal))
unique_case=case_id('unique');alternative_case=case_id('alternative')
out=APP/'.tmp/step5-labs'/str(uuid.uuid4());out.mkdir(parents=True)
def put(name,x):
 p=out/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2));return p
commands=[]
def cli(args,want=0):
 p=subprocess.run([sys.executable,'-B','-m','whet',*map(str,args)],cwd=APP,capture_output=True,text=True)
 commands.append(dict(argv=list(map(str,args)),cwd=str(APP),exit=p.returncode,stdout=p.stdout,stderr=p.stderr))
 (ROOT/'step6/evidence/prepare-commands.json').write_text(json.dumps(commands,ensure_ascii=False,indent=2))
 if p.returncode!=want:raise RuntimeError(p.stderr+p.stdout)
 try:return json.loads(p.stdout)
 except ValueError:return p.stdout

for k,v in names.items():
 p=out/'skills'/k/'SKILL.md';p.parent.mkdir(parents=True);p.write_text(f'---\nname: {k}\ndescription: Synthetic {v} capability\n---\nLocal synthetic fixture.\n')
from whet.catalog import read_catalog
cat=read_catalog(out/'skills');put('project.json',dict(project_id=domain['project'],catalog=cat,catalog_fingerprint=digest(cat)))
base=dict(project_id=domain['project'],environment='test',collector='local',collector_version='v1',source='synthetic-abc',version='v1')
scopes=[dict(base,skill_id=k) for k in cat];abcscopes=[dict(s,collector='abc') for s in scopes]
registry=dict(schema_version=2,scopes=scopes+abcscopes);put('registry.json',registry)
def uid(x):return str(uuid.uuid5(uuid.NAMESPACE_URL,'s6-'+domain_namespace+'-'+x))
def event(s,id,task,kind,ts,**kw):
 d=dict(s,event_id=uid(id),task_id=uid(task),attempt_id=uid(task),correlation_id=None,ts=ts,kind=kind,status='ok' if kind=='finish' else None,model='local-a',latency_ms=None,tokens_in=None,tokens_out=None);d.update(kw);return d
rows=[]
for s in scopes:
 for kind,ts in [('coverage-start','2026-11-01T00:00:00Z'),('coverage-end','2026-12-01T00:00:00Z')]:rows.append(event(s,s['skill_id']+kind,s['skill_id']+'coverage',kind,ts))
for i in range(20):
 s=scopes[next(i for i,s in enumerate(scopes) if s['skill_id']==read_id)]
 for kind in ['start','finish']:rows.append(event(s,'read'+str(i)+kind,'read'+str(i),kind,'2026-11-20T10:00:00Z',**(dict(status='error' if i<3 else 'ok',latency_ms=100+i*10,tokens_in=10,tokens_out=5) if kind=='finish' else {})))
for s in abcscopes:
 for kind,ts in [('coverage-start','2026-12-01T00:00:00Z'),('coverage-end','2026-12-03T00:00:00Z')]:rows.append(event(s,'abc'+s['skill_id']+kind,'abc'+s['skill_id']+'coverage',kind,ts))
s=next(s for s in abcscopes if s['skill_id']==read_id)
for i in range(3):rows.append(event(s,'abc-s'+str(i),'abc'+str(i),'start','2026-12-01T00:00:00Z',model='local-unpriced' if i==1 else 'local-a'))
for i in range(2):rows.append(event(s,'abc-f'+str(i),'abc'+str(i),'finish','2026-12-01T00:00:00Z',status='error' if i==1 else 'ok',model='local-unpriced' if i==1 else 'local-a',latency_ms=100 if i==0 else 300,tokens_in=100 if i==0 else 20,tokens_out=20 if i==0 else 10))
put('ledger.json',rows)
# Actual existing fixed experiment; development and validation independent by ID/family/request.
dev=[];val=[]
for split,body in [('dev',dev),('validation',val)]:
 for i in range(12):body.append(dict(case_id=case_id(split+'-'+out.name[:8],i),family=case_id(split+'-family-'+out.name[:8],i),request=f"{names[read_id]+'만' if i==2 else names[change_id]} 해 주세요. SYNTHETIC_BODY_MARKER {split} {i} / {out.name}",allowed=[read_id] if i==2 else [change_id],forbidden=[change_id] if i==2 else [],none_reason=None,split=split,source='synthetic-r2',slice=split))
for name,body in [('dev',dev),('validation',val)]:(out/(name+'.jsonl')).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in body))
put('observations.json',[dict(case_id=r['case_id'],selection=read_id if i==0 else change_id,status='ok') for i,r in enumerate(dev)])
c=dict(provider='fixed-mock',model='r3-fixed',model_version='v1',selection_settings={'temperature':0},price_date='synthetic-only',input_per_million=1,output_per_million=2,budget_usd=10,limits={r:dict(input=100000,output=2000) for r in ['select','generate']});put('config.json',c)
put('proposal.json',dict(target_skill=change_id,failure_case_ids=[dev[0]['case_id'],dev[2]['case_id']],hypothesis=domain['hypothesis'],proposed_description=domain['description']))
for side in ['before','after']:put(side+'.json',dict(schema_version=1,config=dict(model=c['model'],version=c['model_version'],settings=c['selection_settings']),state='complete',rows=[dict(case_id=r['case_id'],round_number=1,status='ok',selection=(read_id if i in (0,1) else r['allowed'][0]) if side=='before' else (change_id if i==2 else r['allowed'][0])) for i,r in enumerate(val)]))
cli(['improve','freeze','--dev',out/'dev.jsonl','--validation',out/'validation.jsonl','--freeze',out/'freeze.json'])
plan=cli(['improve','plan','--dev',out/'dev.jsonl','--skills',out/'skills','--freeze',out/'freeze.json','--config',out/'config.json','--target',change_id])
put('approval.json',dict(fingerprint=plan['approval_fingerprint'],approver='LOCAL SYNTHETIC FIXTURE ONLY'))
spec={k:str(out/v) for k,v in dict(dev='dev.jsonl',dev_observations='observations.json',config='config.json',skills='skills',freeze='freeze.json',approval='approval.json',proposal='proposal.json',validation='validation.jsonl',before='before.json',after='after.json').items()};spec.update(target=change_id,baseline_reference='r3 local UI source manifest')
put('spec.json',spec);experiment=cli(['improve','experiment','--spec',out/'spec.json','--out',out/'experiment'],1)
# One trusted DB, project-backed policy, fully scoped snapshots.
cli(['execution','ingest','--project',out,'--db',out/'events.db','--registry',out/'registry.json','--input',out/'ledger.json'])
snaps={}
for i,s in enumerate(scopes):snaps[s['skill_id']]=cli(['execution','snapshot','--project',out,'--db',out/'events.db','--registry',out/'registry.json','--scope-index',i,'--start','2026-11-01T00:00:00Z','--end','2026-12-01T00:00:00Z'])
states={s['skill_id']:dict(active=True,version='v1',registered='2026-10-01',protected=False,cap='1',scope=s) for s in scopes}
close=dict(test_only=True,lab_id=out.name,project=str(out),db=str(out/'events.db'),policy=POLICY,registry=states,ledger_registry=registry,observation_registry=registry|{'scopes':scopes},snapshots=snaps)
put('close.json',close);closed=cli(['period-close','close','--input',out/'close.json'])
impact=dict(catalog=cat,registry=states,target=unique_id,labels={unique_case:dict(request=names[unique_id]+'만 처리해 주세요. SYNTHETIC_BODY_MARKER',allowed=[unique_id],forbidden=[change_id],none_reason=None)},coverage_complete=True)
put('unique.json',impact);unique=cli(['period-close','impact','--input',out/'unique.json'])
# Actual no-loss sibling candidate, same catalog; simulated approval/apply/restore only.
impact2=dict(impact,target=alternate_id,labels={alternative_case:dict(request=names[alternate_id]+' 또는 '+names[read_id]+' SYNTHETIC_BODY_MARKER',allowed=[alternate_id,read_id],forbidden=[change_id],none_reason=None)})
from whet.execution import digest as edigest
for side,selection in [('before',alternate_id),('after',read_id)]:
 catalog={k:v for k,v in cat.items() if side=='before' or k!=alternate_id}
 p=put('removal-'+side+'.json',dict(catalog_hash=edigest(catalog),registry_hash=edigest(states),labels_hash=edigest(impact2['labels']),source='independent-fixed-synthetic',side=side,state='complete',rows={alternative_case:selection},settings={'model':'r3-fixed','temperature':0}))
 impact2[side+'_file']=dict(path=str(p),sha256=hashlib.sha256(p.read_bytes()).hexdigest())
put('alternative.json',impact2);alternative=cli(['period-close','impact','--input',out/'alternative.json'])
action=dict(close,impact=impact2);put('transition.json',action)
history=[]
for a in ['approve','apply']:
 history.append(cli(['period-close',a,'--input',out/'transition.json','--state',out/'state.json']))
receipt=history[-1]['state']['receipt'];put('rollback.json',dict(test_only=True,lab_id=out.name,receipt_id=receipt['id'],generation=history[-1]['state']['generation']))
history.append(cli(['period-close','rollback','--input',out/'rollback.json','--state',out/'state.json']))
put('history.json',history)
comparison=out/'comparison'
cli(['project','init','--dir',comparison,'--skills',out/'skills','--request-versions'])
def project_rows(change,revision):
 folder=comparison/'changes'/change
 with (folder/'cases.csv').open('w') as f:
  writer=csv.DictWriter(f,fieldnames=['case_id','allowed','forbidden','none_reason','before','after','request_version']);writer.writeheader()
  for i,r in enumerate(val):writer.writerow(dict(case_id=case_id('comparison',i+1),allowed=read_id if not revision and i==10 else '|'.join(r['allowed']),forbidden='|'.join(r['forbidden']),none_reason='',before=(read_id if i in (0,1) else r['allowed'][0]),after=(change_id if i==2 else r['allowed'][0]),request_version='v2' if revision and i==11 else 'v1'))
 for side in ['before','after']:(folder/(side+'-meta.json')).write_text(json.dumps(dict(schema_version=1,config=dict(model=c['model'],version='v1',settings=c['selection_settings']),state='complete')))
project_rows('first',False);cli(['project','compare','--dir',comparison,'--change','first'],1)
cli(['project','next','--dir',comparison,'--from','first','--change','current']);project_rows('current',True);cli(['project','compare','--dir',comparison,'--change','current'],1)
cli(['project','export','--dir',comparison,'--change','current','--format','json','--synthetic-example','--out',out/'comparison.json'])
cli(['project','export','--dir',comparison,'--change','current','--format','html','--out',out/'comparison.html'])
manifest=dict(private_markers=['person-alice','SYNTHETIC_BODY_MARKER',str(ROOT),out.name],bundle_root=str(ROOT),display_names=names,comparison=dict(path=str(out/'comparison.json'),sha256=hashlib.sha256((out/'comparison.json').read_bytes()).hexdigest(),group='main',date='2026-11-20'),schema='whet.dashboard.input.v2',catalog=cat,project_id=domain['project'],registry=registry,events=str(out/'ledger.json'),groups=[dict(id='main',title='합성 30일 정책 원장',start='2026-11-01T00:00:00Z',end='2026-12-01T00:00:00Z',scopes=scopes),dict(id='abc',title='별도 A/B/C 수치 원장',start='2026-12-01T00:00:00Z',end='2026-12-04T00:00:00Z',scopes=abcscopes)],experiment=dict(path=str(out/'experiment/proposal.json'),sha256=hashlib.sha256((out/'experiment/proposal.json').read_bytes()).hexdigest(),group='main',date='2026-11-20',catalog_hash=digest(cat)),policy=dict(path=str(out/'close.json'),group='main'),impact=dict(path=str(out/'unique.json'),group='main'),history=dict(path=str(out/'history.json'),group='main',catalog_hash=digest(cat),sha256=hashlib.sha256((out/'history.json').read_bytes()).hexdigest(),ledger_sha256=hashlib.sha256((out/'ledger.json').read_bytes()).hexdigest()))
put('fixture-identity.json',dict(domain_project=domain['project'],domain_namespace=domain_namespace,definition_sha256=hashlib.sha256(args.domain.read_bytes()).hexdigest(),unique_case=unique_case,alternative_case=alternative_case,source='local synthetic identity derivation; not person data'));put('manifest.json',manifest);
(ROOT/'step6/input-path.txt').write_text(str(out/'manifest.json'))
put('skills-catalog.json',cat)
local_index=dict(schema='whet.local-input.v1',manifest=str((out/'manifest.json').relative_to(ROOT)),refs={},note='dashboard export creates evidence-set/export-bound replay indexes; no replay is promised before export')
(ROOT/'step6/local-index.json').write_text(json.dumps(local_index,ensure_ascii=False,indent=2))
print(out/'manifest.json')
