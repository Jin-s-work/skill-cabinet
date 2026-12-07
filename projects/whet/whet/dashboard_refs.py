"""Export-bound private replay indexes. Public refs never contain editor paths or original IDs."""
import json,hashlib,os,tempfile,shlex
from pathlib import Path
from collections import Counter
from .public_projection import aliases

def experiment_result(e,cat,case_alias=None):
 from .evaluation import read_cases,compare,gate_reasons
 from .recorded import run
 from .workshop_result import render
 from .project_repeat import priority_cases
 paths=e['provenance']['identity']['paths'];cases=read_cases(Path(paths['validation']),cat);rounds=tuple(sorted({p['round_number'] for p in e['observations']['pairs']}));pairs=compare(cases,rounds,run(Path(paths['before']),set(cat)|{'NONE'}),run(Path(paths['after']),set(cat)|{'NONE'}),set(cat)|{'NONE'})
 mapping=aliases([p['case_id'] for p in e['observations']['pairs']],'EXP-V');labels=cases
 if case_alias:pairs=[p for p in pairs if mapping[p.case_id]==case_alias]
 measured=dict(state='provided recorded selections',model_changed=False,version_changed=False,settings_changed=False)
 result=json.loads(render(pairs,Counter(p.category for p in pairs),gate_reasons(pairs),priority_cases(pairs),measured,None,True))
 result['official']['cases']=[dict(alias=mapping[r['pair'].case_id],round=r['pair'].round_number,regressed=r['regressed'],forbidden=r['forbidden']) for r in priority_cases(pairs)]
 result['cases']=[dict(alias=mapping[p.case_id],round=p.round_number,before=p.before,after=p.after,category=p.category,forbidden=p.forbidden,allowed=sorted(labels[p.case_id].allowed),forbidden_choices=sorted(labels[p.case_id].forbidden)) for p in pairs]
 result['common']=None;result['common_state']='not-applicable: separate experiment has no comparison lineage';result['candidate_sha256']=e['candidate']['candidate_sha256'];return result

def atomic_json(path,data):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);fd,tmp=tempfile.mkstemp(dir=path.parent)
 with os.fdopen(fd,'w') as f:json.dump(data,f,ensure_ascii=False,indent=2)
 os.replace(tmp,path)

def bind(doc,context,out,root):
 root=Path(root).resolve();out=Path(out).resolve();input_path=Path(context['input_path']).resolve();pending=[];spec=context['spec']
 unavailable=lambda reason:dict(state='unavailable',reason=reason,command=None)
 code=list((root/'projects/whet/whet').glob('*.py'))+list((root/'projects/whet/config').glob('*.json'))+[root/'gallery/workshop'/n for n in ['dashboard.js','dashboard.css','dashboard.html']]+[root/'step6/replay.py']
 code.extend(root/n for n in ['DISTRIBUTION-ALLOWLIST.json','COMPONENTS.json','SOURCE-INTAKE.json'])
 code.extend(root/v['manifest'] for v in json.loads((root/'COMPONENTS.json').read_text())['inputs'])
 def relative(p):
  p=Path(p).resolve()
  if not p.is_relative_to(root):raise ValueError('input outside portable installation')
  return p.relative_to(root).as_posix()
 def files_for(paths):
  result={}
  for p in [input_path,*code,*map(Path,paths)]:
   if not p.exists():raise ValueError('consumed source missing')
   for q in (p.rglob('*') if p.is_dir() else [p]):
    if q.is_symlink():raise ValueError('symlink evidence not portable')
    if q.is_file() and not q.is_symlink() and q.suffix!='.key' and '__pycache__' not in q.parts:result[relative(q)]=hashlib.sha256(q.read_bytes()).hexdigest()
  return result
 refs={}
 for kind,prefix in [('comparison','CMP'),('experiment','EXP'),('execution','RUN'),('impact','REM')]:
  try:
   relative(out);relative(input_path)
   if kind=='comparison':
    if not context.get('comparison_directory'):refs[kind]=unavailable('comparison raw evidence unavailable');continue
    directory=Path(context['comparison_directory']);paths=[directory,Path(spec['experiment']['path']).parent/'../skills'];data=dict(directory=relative(directory),group=spec['comparison']['group'])
   elif kind=='experiment':
    e=context.get('experiment')
    if not e or not context.get('experiment_verified'):refs[kind]=unavailable('experiment authority bytes/settings/labels/records not reproduced');continue
    identity=e['provenance']['identity'];paths=[Path(spec['experiment']['path']),*map(Path,identity['paths'].values()),Path(spec['experiment']['path']).parent/'candidate/result.json',Path(spec['experiment']['path']).parent/'candidate/candidate.diff',Path(spec['experiment']['path']).parent/'candidate/ledger.json'];data=dict(experiment=relative(spec['experiment']['path']),catalog=spec['catalog'])
   else:
    paths=[spec['events']];data=dict(manifest=relative(input_path),default_view=spec['groups'][0]['id']+'||')
    from . import dashboard
    data['event_aliases']=aliases([r['event_id'] for r in dashboard.read(spec['events'])],'RUN-X')
    if kind=='impact':
     if not spec.get('impact'):refs[kind]=unavailable('impact input absent');continue
     raw=dashboard.read(spec['impact']['path']);paths.append(spec['impact']['path'])
     for side in ['before_file','after_file']:
      if side not in raw:continue
      ref=raw[side]
      if not isinstance(ref,dict) or not isinstance(ref.get('path'),str) or not ref['path'] or not isinstance(ref.get('sha256'),str):raise ValueError('invalid observation reference')
      relative(ref['path'])
      if hashlib.sha256(Path(ref['path']).read_bytes()).hexdigest()!=ref['sha256']:raise ValueError('observation fingerprint mismatch')
      paths.append(ref['path'])
     data['case_aliases']=aliases(raw['labels'],'IMP-R');data['default_view']=spec['impact']['group']+'||'+raw['target']
   files=files_for(paths);token=prefix+'-'+hashlib.sha256(json.dumps(dict(kind=kind,files=files,out=relative(out)),sort_keys=True).encode()).hexdigest()[:20];ref={'execution':'U1','impact':'R1'}.get(kind,token);index='step6/replay-index/'+token+'.json';command=shlex.join(['python3','-B','step6/replay.py','--index',index,'--ref',ref]);refs[kind]=dict(state='available',ref=ref,source_set=kind,index=index,command=command)
   pending.append((index,ref,dict(kind=kind,files=files,data=data)))
  except (ValueError,OSError,KeyError,TypeError):
   refs[kind]=unavailable(kind+' source missing/invalid or outside portable installation; independent references retained')
 doc['evidence_refs']=refs
 def scoped(meta,skill,date,view=None):
  result=dict(meta)
  if meta['state']=='available':result['command']=meta['command']+(' --view '+shlex.quote(view) if view is not None else (' --skill '+shlex.quote(skill) if skill else '')+(' --date '+date if date else ''))
  return result
 if doc.get('evidence_sets',{}).get('experiment'):doc['evidence_sets']['experiment']['replay']=dict(refs['experiment'])
 for key,v in doc['views'].items():
  group,date,skill=key.split('|')
  if v['evaluation']:v['evaluation']['replay']=scoped(refs['comparison'],skill,date)
  for change in v['changes']:
   if change['evidence'].get('candidate'):change['evidence']['replay']=dict(refs['experiment'])
   elif 'unique_loss' in change['evidence']:change['evidence']['replay']=scoped(refs['impact'],skill,date,'|'.join([group,date,change['skill']]))
  for row in v['rows']:
   kind={'evaluation':'comparison','usage':'execution','changes':'impact'}[row['tab']];row['evidence']['replay']=scoped(refs[kind],skill,date,'|'.join([group,date,row['skill']]) if kind in ['execution','impact'] else None)
   if row['tab']=='evaluation' and row['evidence'].get('related_experiment'):row['evidence']['related_experiment']['replay']=dict(refs['experiment'])
 for _,ref,entry in pending:
  if entry['kind'] in ['execution','impact']:doc['evidence_refs'][entry['kind']]=scoped(refs[entry['kind']], '', '',entry['data']['default_view'])
 encoded=json.dumps(doc,ensure_ascii=False,indent=2).encode();export=dict(path=relative(out/'export.json'),sha256=hashlib.sha256(encoded).hexdigest()) if out.is_relative_to(root) else None
 master=dict(schema='whet.local-index.v2',manifest=relative(input_path),bundle_root=context.get('reference_root') or str(root),export=export,refs={},legacy_refs={}) if input_path.is_relative_to(root) else None
 for index,ref,entry in pending:
  local=dict(master);local['refs']={ref:entry};local['legacy_refs']={};atomic_json(root/index,local);master['refs'][ref]=entry
  if entry['kind']=='experiment':master['legacy_refs']['E1']=ref
 if master and out==root/'step6/output':atomic_json(root/'step6/local-index.json',master)
 return doc

def replay(root,index_path,ref,skill='',date='',case='',view=None):
 root=Path(root).resolve();path=(root/index_path).resolve()
 if not path.is_relative_to(root):raise ValueError('index outside installation')
 index=json.loads(path.read_text())
 if index.get('schema')=='whet.checkout-replay.v1':
  from .dashboard_checkout import replay as checkout_replay
  return checkout_replay(root,path,ref,skill,date,case,view)
 if index.get('schema')!='whet.local-index.v2':raise ValueError('export-bound replay index required')
 requested=ref;ref=index.get('legacy_refs',{}).get(ref,ref);entry=index['refs'][ref]
 for name,h in entry['files'].items():
  p=(root/name).resolve()
  if not p.is_relative_to(root) or hashlib.sha256(p.read_bytes()).hexdigest()!=h:raise ValueError('source fingerprint drift')
 public_path=(root/index['export']['path']).resolve()
 if not public_path.is_relative_to(root) or hashlib.sha256(public_path.read_bytes()).hexdigest()!=index['export']['sha256']:raise ValueError('export binding mismatch')
 public=json.loads(public_path.read_text())
 from . import dashboard
 dashboard.REFERENCE_ROOT=index['bundle_root']
 kind=entry['kind']
 if kind in ['execution','impact']:
  view=view or entry['data']['default_view']
  if skill or date or view not in public['views']:raise ValueError('use exact bound --view')
  spec=dashboard.read(root/entry['data']['manifest'])
  from .dashboard_ledger import replay_result
  result=replay_result(spec,view,kind,dashboard.read);expected=public['views'][view]
  if result['scope']!=expected['scope'] or result['scope_fingerprint']!=expected['scope_fingerprint']:raise ValueError('scope mismatch')
  if kind=='execution':
   wanted=[dict(skill=r['skill'],detail=r['detail']) for r in expected['rows'] if r['tab']=='usage']
   if {k:v for k,v in result['totals'].items() if k!='snapshots'}!={k:v for k,v in expected['totals'].items() if k!='snapshots'} or result['rows']!=wanted:raise ValueError('execution differs from public export')
  else:
   impact=next(c['evidence'] for c in expected['changes'] if 'unique_loss' in c['evidence']);impact={k:v for k,v in impact.items() if k!='replay'}
   if result['impact']!=impact:raise ValueError('effective impact differs from public export')
  if kind=='execution':result['stability']=dict(contract='U1-stable-aggregate-v1',ignored_runtime_fields=['totals.snapshots'],reason='snapshot IDs include runtime future_period; numeric aggregates, coverage state, exact source/scope/window and details are compared; operational approval is not replayed')
  if case:
   result['requested_cases']=[c for c in result['cases'] if c['alias']==case]
   if not result['requested_cases']:raise ValueError('wrong evidence alias')
  return dict(ref=ref,requested_ref=requested,source_set=kind,export_verified=True,view=view,**result)
 if view is not None:raise ValueError('--view belongs to U1/R1')
 if kind=='comparison':
  result=dashboard.compare_view(root/entry['data']['directory'],skill)
  if not result:raise ValueError('no cases in scope')
  expected=public['views']['|'.join([entry['data']['group'],date,skill])]['evaluation']
  if not expected or any(result[k]!=expected[k] for k in ['official','common','cases']):raise ValueError('comparison differs from bound export')
 else:
  if skill or date:raise ValueError('experiment is separate validation set')
  e=dashboard.read(root/entry['data']['experiment'])
  if dashboard.idigest_plan_drift(e,e['provenance']['identity']):raise ValueError('experiment authority files/modes changed')
  result=experiment_result(e,entry['data']['catalog']);expected=public['evidence_sets']['experiment']
  if result['official']!=expected['official'] or result['cases']!=expected['observations']['pairs']:raise ValueError('experiment differs from bound export')
 if case:
  found=[r for r in result['cases'] if r['alias']==case]
  if not found:raise ValueError('case alias belongs to another set or absent')
  result['requested_cases']=found
  single=dashboard.compare_view(root/entry['data']['directory'],skill,case_alias=case) if kind=='comparison' else experiment_result(e,entry['data']['catalog'],case_alias=case)
  result['requested_result']={k:single[k] for k in ['official','common','cases']}
  result['requested_scope']='individual case recomputed; top-level complete evidence view unchanged'
 o=result['official'];result.update(total=o['total'],before=o['before'],after=o['after'],fixed=sum(r['category']=='고쳐짐' for r in result['cases']),regressed=o['regressed'],reasons=o['reasons'])
 return dict(ref=ref,requested_ref=requested,source_set=kind,export_verified=True,**result)
