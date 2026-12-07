"""Local unified dashboard export. Existing evaluation, execution and policy are authorities."""
import argparse,base64,hashlib,json,sys,tempfile,os
from pathlib import Path
from datetime import datetime,timedelta
from collections import Counter
from .project import context,digest
from .execution import Ledger,aggregate,SCOPE
from .telemetry import Store,report
from . import recorded,step5

ROOT=Path(__file__).resolve().parents[3]
REFERENCE_ROOT=None
def rebase(x):
 if isinstance(x,str) and REFERENCE_ROOT and (x==REFERENCE_ROOT or x.startswith(REFERENCE_ROOT+'/')):return str(ROOT)+x[len(REFERENCE_ROOT):]
 if isinstance(x,list):return [rebase(v) for v in x]
 if isinstance(x,dict):return {k:rebase(v) for k,v in x.items()}
 return x
def read(path):return rebase(recorded.load(Path(path).read_text(),str(path)))
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def binding(ref):
 p=Path(ref['path'])
 if sha(p)!=ref['sha256']:raise ValueError('evidence fingerprint mismatch')
 return read(p)
def compare_view(directory,skill,namespace=True,case_alias=None):
 from .project_repeat import completed,priority_cases,checked_conditions
 from .share_card import root_score
 from .workshop_result import render
 root,cfg,cat=context(Path(directory));card,_,_,_=completed(root,cfg,'current')
 from .project import inputs
 pairs,source=inputs(root/'changes/current',cat)
 from .public_projection import aliases
 alias_map=aliases([r['case_id'] for r in source['rows']],'CMP-C')
 conditions=checked_conditions(root,cfg,root/'changes/current',card,source)
 if skill:
  ids={r['case_id'] for r in source['rows'] if skill in r['allowed'].split('|') or skill in (r['before'],r['after'])}
  pairs=[p for p in pairs if p.case_id in ids];source=dict(source,rows=[r for r in source['rows'] if r['case_id'] in ids])
 if case_alias:
  ids={k for k,v in alias_map.items() if v==case_alias};pairs=[p for p in pairs if p.case_id in ids];source=dict(source,rows=[r for r in source['rows'] if r['case_id'] in ids])
 if not pairs:return None
 score=root_score(root,cfg,'current',card,pairs,source)
 from .evaluation import gate_reasons
 result=json.loads(render(pairs,Counter(p.category for p in pairs),gate_reasons(pairs),priority_cases(pairs),conditions['measurement'],score,True))
 result['fixed']=Counter(p.category for p in pairs)['고쳐짐']
 if not namespace:return result
 result['official']['cases']=[dict(alias=alias_map[row['pair'].case_id],round=row['pair'].round_number,regressed=row['regressed'],forbidden=row['forbidden']) for row in priority_cases(pairs)]
 if score is not None:result['common']['differences']=[dict(alias=alias_map[d.case_id],round=d.round_number,reason=d.reason) for d in score.requests.differences]
 result['cases']=[dict(alias=alias_map[r['case_id']],allowed=r['allowed'].split('|'),forbidden=r['forbidden'].split('|') if r['forbidden'] else [],before=r['before'],after=r['after'],category=next(p.category for p in pairs if p.case_id==r['case_id'])) for r in source['rows']]
 return result

def idigest_plan_drift(experiment,identity):
 from .improve import plan,cases,digest
 paths=identity['paths']
 return digest(plan(cases(paths['dev']),Path(paths['skills']),Path(paths['freeze']),read(paths['config']),experiment['candidate']['target']))!=identity['stage1_plan']

def export_input(path,*,capture=None):
 global REFERENCE_ROOT
 REFERENCE_ROOT=None
 spec=read(path)
 REFERENCE_ROOT=spec.get('bundle_root') if isinstance(spec,dict) else None
 spec=rebase(spec)
 if type(spec) is not dict or spec.get('schema')!='whet.dashboard.input.v2':raise ValueError('unsupported input schema')
 cat=spec['catalog'];registry=spec['registry'];events=read(spec['events'])
 if not isinstance(events,list):raise ValueError('event list required')
 if not cat or not isinstance(cat,dict):raise ValueError('catalog required')
 # Every raw event is validated before any artifact is replaced, including foreign/invalid status.
 with tempfile.TemporaryDirectory(prefix='dashboard-',dir=Path(__file__).resolve().parents[1]/'.tmp') as temporary:
  project=Path(temporary);(project/'project.json').write_text(json.dumps(dict(project_id=spec['project_id'],catalog=cat,catalog_fingerprint=digest(cat))))
  with Store(project/'events.db',project=project,execution=True) as store:
   ledger=Ledger(store,registry)
   for row in events:ledger.validate(row)
   for row in events:ledger.ingest(row)
   with ledger.export_read() as ledger:
    experiment=binding(spec['experiment']) if spec.get('experiment') and Path(spec['experiment']['path']).is_file() else None
    exp_state='평가 자료 필요'
    if experiment:
     ref=spec['experiment'];identity=experiment['provenance']['identity']
     from .description import replace_description
     from .publish import exact_diff
     generated=read(Path(ref['path']).parent/'candidate/result.json');original=(Path(identity['paths']['skills'])/generated['target_skill']/'SKILL.md').read_bytes();candidate_bytes,_=replace_description(original,generated['proposed_description'])
     original_matches=hashlib.sha256(original).hexdigest()==experiment['candidate']['original_sha256']==generated['original_sha256']
     if original_matches and (hashlib.sha256(candidate_bytes).hexdigest()!=experiment['candidate']['candidate_sha256'] or exact_diff(generated['target_skill']+'/SKILL.md',original,candidate_bytes)!=experiment['candidate']['diff']):raise ValueError('candidate evidence mismatch')
     if ref['catalog_hash']!=digest(cat):raise ValueError('experiment catalog mismatch')
     from .catalog import read_catalog
     if not original_matches:exp_state='평가 자료 필요 · 원본 SKILL 바이트 지문 변경'
     elif idigest_plan_drift(experiment,identity):exp_state='평가 자료 필요 · 전체 SKILL authority 지문 변경'
     elif read_catalog(Path(identity['paths']['skills']))!=cat:exp_state='평가 자료 필요 · 설명/카탈로그 변경'
     else:
      # Original immutable record replay checks the stored experiment and candidate evidence.
      from .improve_experiment import rescore
      # Recompute from local original rows, never use an absolute-path SQLite output key.
      from . import eval_stage2
      from .improve import cases as original_cases
      runs={side:recorded.run(Path(identity['paths'][side]),set(cat)|{'NONE'}) for side in ('before','after')}
      observed={(r.round_number,side,r.case_id):r.selection for side,run in runs.items() for r in run.rows}
      fresh=eval_stage2.score(original_cases(identity['paths']['validation']),observed,1,set(cat))
      fresh_matches=fresh==experiment['observations']
      from .improve import digest as idigest
      if idigest(read(identity['paths']['config']))!=identity['config'] or idigest(__import__('whet.improve',fromlist=['cases']).cases(identity['paths']['validation']))!=read(identity['paths']['freeze'])['validation_hash']:exp_state='평가 자료 필요 · 설정/라벨 변경'
      else:
       from .improve import cases as loadcases
       if idigest(loadcases(identity['paths']['dev']))!=identity['dev'] or idigest(read(identity['paths']['dev_observations']))!=identity['observations'] or idigest(read(identity['paths']['proposal']))!=identity['proposal_source']:exp_state='평가 자료 필요 · 개발/후보 입력 변경'
       else:
        recorded_pairs=experiment['observations']['pairs']
        sources=[recorded.run(Path(identity['paths'][side]),set(cat)|{'NONE'}) for side in ('before','after')]
        ok=all(any(r.case_id==p['case_id'] and r.round_number==p['round_number'] and r.status=='ok' and r.selection==p[side] for r in run.rows) for side,run in zip(('before','after'),sources) for p in recorded_pairs)
        if ok and not fresh_matches:raise ValueError('original measurement mismatch')
        exp_state='고정 합성 실험 · 자체 재현 (후보 독립검수 대기)' if ok else '평가 자료 필요 · 선택 기록 변경'
     calls=read(Path(ref['path']).parent/'candidate/ledger.json')['calls']
     from .improve import cases as split_cases
     experiment['split_counts']=dict(dev=len(split_cases(identity['paths']['dev'])),validation=len(split_cases(identity['paths']['validation'])))
     from .dashboard_refs import experiment_result
     experiment['recomputed']=experiment_result(experiment,cat) if exp_state.startswith('고정') else {}
     experiment['usage']=[dict(role=r['role'],input_tokens=r.get('input_tokens'),output_tokens=r.get('output_tokens'),actual_usd=r.get('actual_usd'),status=r['status']) for r in calls]
    from .public_projection import experiment as project_experiment,impact as project_impact,history as project_history,aliases
    public_experiment=project_experiment(experiment,sha(spec['experiment']['path'])) if experiment else None
    event_alias=aliases([r['event_id'] for r in events],'RUN-X')
    names=spec.get('display_names',cat)
    if set(names)!=set(cat):raise ValueError('display name registry mismatch')
    comparison=binding(spec['comparison']) if spec.get('comparison') and exp_state.startswith('고정') else None
    if comparison:
     directory=Path(spec['comparison']['path']).parent/'comparison'
     authoritative=compare_view(directory,'',namespace=False)
     if any(authoritative[k]!=comparison[k] for k in ('official','common')):raise ValueError('comparison evidence changed')
    views={};groups=[]
    for g in spec['groups']:
     if any(s not in registry['scopes'] for s in g['scopes']):raise ValueError('group outside ledger registry')
     axes=('project_id','environment','source','collector','collector_version')
     if len({tuple(s[k] for k in axes) for s in g['scopes']})!=1:raise ValueError('mixed group scope')
     for s in g['scopes']:
      if s['project_id']!=spec['project_id'] or s['skill_id'] not in cat:raise ValueError('catalog/project scope mismatch')
     if len({s['skill_id'] for s in g['scopes']})!=len(g['scopes']):raise ValueError('split versions into separate groups')
     from .telemetry import timestamp
     timestamp(g['start']);timestamp(g['end'])
     if g['start']>=g['end']:raise ValueError('invalid group bounds')
     start=datetime.fromisoformat(g['start'].replace('Z','+00:00'));end=datetime.fromisoformat(g['end'].replace('Z','+00:00'))
     dates=[];cursor=start.replace(hour=0,minute=0,second=0,microsecond=0)
     while cursor<end:
      dates.append(cursor.strftime('%Y-%m-%d'));cursor+=timedelta(days=1)
     groups.append(dict(id=g['id'],title=g['title'],start=g['start'],end=g['end'],scope={k:g['scopes'][0][k] for k in axes},dates=dates,skills=[s['skill_id'] for s in g['scopes']],scope_fingerprint=digest(g)))
     policy=None;impact=None
     if spec.get('policy',{}).get('group')==g['id']:
      d=read(spec['policy']['path']);d=dict(d,snapshots={s['skill_id']:ledger.snapshot(s,g['start'],g['end']) for s in g['scopes']})
      # Existing policy validates original snapshots against this same raw ledger.
      policy=step5.close(d,trusted_ledger=ledger)
     if spec.get('impact',{}).get('group')==g['id']:
      from .dashboard_ledger import impact_result
      impact,_,_=impact_result(spec,g,ledger,read)
      if read(spec['impact']['path'])['catalog']!=cat:raise ValueError('impact catalog mismatch')
     public_impact,impact_alias=project_impact(impact) if impact else (None,{})
     for date in ['']+dates:
      lo=max(date+'T00:00:00Z',g['start']) if date else g['start'];hi=min((datetime.fromisoformat(date)+timedelta(days=1)).strftime('%Y-%m-%dT00:00:00Z'),g['end']) if date else g['end']
      for skill in ['']+[s['skill_id'] for s in g['scopes']]:
       selected=[s for s in g['scopes'] if not skill or s['skill_id']==skill]
       totals=aggregate(ledger,selected,lo,hi)
       daily=[dict(date=d,**aggregate(ledger,selected,max(d+'T00:00:00Z',g['start']),min((datetime.fromisoformat(d)+timedelta(days=1)).strftime('%Y-%m-%dT00:00:00Z'),g['end']))) for d in ([date] if date else dates)]
       action=[];changes=[];evaluation=None
       if comparison and spec['comparison']['group']==g['id'] and (not date or date==spec['comparison']['date']):
        evaluation=compare_view(directory,skill)
        if evaluation:
         target=experiment['candidate']['target'];bad=[r for r in evaluation['cases'] if r['after']==target and target in r['forbidden']]
         if bad and (not skill or target==skill):action.append(dict(skill=target,kind='설명 검토',reason=f"{', '.join(names[k] for k in sorted({a for r in bad for a in r['allowed']}))} 허용 사례에서 {names[target]} 선택 {len(bad)}건",action='비교 사례·별도 실험 보기',tab='evaluation',detail=bad,evidence=dict(source_set='comparison',source='provided project comparison; original/current labels independently scored',decision=evaluation['official']['verdict'],reasons=evaluation['official']['reasons'],related_experiment=public_experiment,comparison_hypothesis='이 비교 원행에는 가설/모델비용 근거 없음; 아래 실험은 별도 validation 근거집합입니다.',cost=None)))
       if experiment and exp_state.startswith('고정') and spec['experiment']['group']==g['id'] and (not date or date==spec['experiment']['date']) and (not skill or experiment['candidate']['target']==skill):
        target=experiment['candidate']['target']
        changes.append(dict(kind='설명 수정 실험',skill=target,state=('보류' if experiment['observations']['exit'] else '측정 범위 제안 가능')+' · '+('게시 승인 있음' if experiment['publication']['publication_authorized'] else '미게시 · 게시 승인 없음'),source=experiment['source'],evidence=public_experiment,scope=digest(g)))
       public=[ledger.public_scope(s) for s in selected]
       for s in selected:
        snap=ledger.snapshot(s,lo,hi);m=snap.get('metrics') or snap.get('observed_metrics');pub=ledger.public_scope(s)
        from .dashboard_ledger import details as execution_details
        details=execution_details(snap,event_alias)
        if m and (m['failures'] or m['incomplete']):action.append(dict(skill=s['skill_id'],kind='실행 점검',reason=f"{'관측 하한 · ' if snap['state']!='complete' else ''}완료 {m['completed']}회 중 실패 {m['failures']}회 · 미완료 {m['incomplete']}회",action='오류 구간 보기',tab='usage',detail=details,evidence=dict(source_set='execution',source='local synthetic execution ledger; selection cases unjoined',decision='execution-check',reasons=['failed-or-incomplete-attempt'],starts=m['starts'],completed=m['completed'],cost_total_usd=m['cost_total_usd'],cost_lower_usd=m['cost_lower_usd'],observation_state=snap['state'],counts_are_lower_bounds=snap['state']!='complete')))
        if impact and impact['target']==s['skill_id'] and not date:
         completed=m['completed'] if m and snap['state']=='complete' else None;starts=m['starts'] if m else None
         measured=impact['decision']=='measured-no-loss';kind='제거 영향 검토' if measured else '비활성 보류'
         pair_map={p['case_id']:p for p in impact.get('pairs',[])};related=impact.get('unique_loss') or impact.get('related',[])
         impact_details=[dict(alias=impact_alias[k],allowed=impact['original_labels'][k]['allowed'],forbidden=impact['original_labels'][k].get('forbidden',[]),state=impact['decision'],**{field:pair_map[k][field] for field in ('before','after','category') if k in pair_map}) for k in related]
         reason=f"{'관측 하한 · ' if snap['state']!='complete' else ''}시작 {str(starts)+'회' if starts is not None else '미관측'} · 완료 {str(completed)+'회' if completed is not None else '미관측'} · 유일 허용 사례 {len(impact['unique_loss'])}건 · 판정 {impact['decision']} · 사유 {', '.join(impact['reasons']) if impact['reasons'] else '측정상 손실 없음'}"
         action.append(dict(skill=s['skill_id'],kind=kind,reason=reason,action=('검사 전후 근거 보기' if measured else '보류 사유·필요 근거 보기'),tab='changes',detail=impact_details,evidence=dict(source_set='impact',source=impact['source'],decision=impact['decision'],reasons=impact['reasons'],impact=public_impact,starts=starts,completed=completed,observation_state=snap['state'],counts_are_lower_bounds=snap['state']!='complete',cost=None)))
         changes.append(dict(kind='비활성 영향 검사',skill=s['skill_id'],state=impact['decision'],source=impact['source'],evidence=public_impact,scope=digest(g)))
       if spec.get('history',{}).get('group')==g['id'] and not date:
        history=binding(spec['history'])
        if spec['history']['catalog_hash']!=digest(cat):raise ValueError('history catalog fingerprint mismatch')
        history_target=next(h['state']['receipt']['target'] for h in history if h['state'].get('receipt'))
        if history_target not in cat or any(set(h['state']['registry'])!=set(cat) for h in history):raise ValueError('history catalog mismatch')
        if not skill or skill==history_target:changes.append(dict(kind='별도 후보 · 테스트 승인/적용/복원',skill=history_target,state='테스트 복원 완료' if spec['history']['ledger_sha256']==sha(spec['events']) else '과거 원장 기록 · 현재 입력과 지문 불일치',source='local synthetic policy transitions',scope=digest(g),evidence=dict(history=project_history(history),fingerprint=digest(history),catalog_hash=digest(cat),ledger_fingerprint=spec['history']['ledger_sha256'])))
       views['|'.join([g['id'],date,skill])]=dict(scope=dict(group=g['id'],start=lo,end=hi,skills=[s['skill_id'] for s in selected]),scope_fingerprint=digest(dict(group=g,date=date,skills=selected)),rows=action,evaluation=evaluation,totals=totals,days=daily,changes=changes,policy=dict(policy=policy['policy'],recommendations=[{k:r[k] for k in ('skill_id','decision','reason_codes','actions','policy_fingerprint')} for r in policy['recommendations']]) if policy else None,telemetry_html=report(store,lo,hi,execution_snapshots=[totals]))
    code={str(p.relative_to(ROOT)):sha(p) for p in Path(__file__).parent.glob('*.py')}
    for p in list((ROOT/'projects/whet/config').glob('*.json'))+[ROOT/'gallery/workshop'/n for n in ('dashboard.html','dashboard.css','dashboard.js')]+([ROOT/'scripts/verify.py'] if (ROOT/'scripts/verify.py').exists() else []):code[str(p.relative_to(ROOT))]=sha(p)
    from .integration import product as source_product
    document=dict(schema='whet.dashboard.v3',evidence_sets=dict(experiment=public_experiment if exp_state.startswith('고정') else None),catalog=names,groups=groups,views=views,links=dict(experiment=exp_state,policy=step5.POLICY['version']+' · 결합 자체 시험 (후보 독립검수 대기)'),fingerprints=dict(product=source_product(),core_source=digest(code),catalog=digest(cat),ledger=sha(spec['events']),input=sha(path),candidate=experiment['candidate']['candidate_sha256'] if experiment else None,labels=experiment['provenance']['identity']['freeze'] if experiment else None,settings=experiment['provenance']['identity']['config'] if experiment else None,policy=step5.POLICY),provenance='local synthetic only; no provider execution; selection/execution unjoined')
    serialized=json.dumps(document,ensure_ascii=False)
    import re
    if re.search(r'/(?:Users|private|tmp|home|var)/',serialized) or any(marker in serialized for marker in spec.get('private_markers',[])):raise ValueError('sharing boundary violation')
    if capture is not None:capture.update(input_path=str(Path(path).resolve()),spec=spec,reference_root=REFERENCE_ROOT,experiment=experiment,experiment_verified=exp_state.startswith('고정'),comparison_directory=str(directory) if comparison else None)
    return document

def write_outputs(doc,out):
 out=Path(out);out.mkdir(parents=True,exist_ok=True)
 gallery=ROOT/'gallery/workshop'
 js=(gallery/'dashboard.js').read_text();css=(gallery/'dashboard.css').read_text();font=base64.b64encode((ROOT/'gallery/dist/assets/suit-portfolio.woff2').read_bytes()).decode()
 css=css.replace('url(../dist/assets/suit-portfolio.woff2)','url(data:font/woff2;base64,'+font+')')
 encoded=json.dumps(doc,ensure_ascii=False,allow_nan=False).replace('<','\\u003c').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
 template=(gallery/'dashboard.html').read_text()
 offline=template.replace('<link rel="stylesheet" href="dashboard.css">','<style>'+css+'</style>').replace('<script src="dashboard-data.js"></script>','<script>window.WHET='+encoded+'</script>').replace('<script src="dashboard.js" defer></script>','<script type="module">'+js+'</script>').replace('<a href="./">Skill Cabinet</a>','<span>Skill Cabinet · 오프라인 보고서</span>').replace('<a href="lab.html">기존 예제 체험</a>','<span>로컬 합성 근거</span>')
 for p,text in [(out/'export.json',json.dumps(doc,ensure_ascii=False,indent=2)),(out/'report.html',offline),(out/'dashboard-data.js','window.WHET='+encoded+';'),(gallery/'dashboard-data.js','window.WHET='+encoded+';')]:
  fd,tmp=tempfile.mkstemp(dir=p.parent)
  with os.fdopen(fd,'w') as f:f.write(text)
  os.replace(tmp,p)

def cli(argv):
 p=argparse.ArgumentParser();p.add_argument('action',choices=['export','ci']);p.add_argument('--input',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args(argv)
 try:
  peek=read(a.input)
  if isinstance(peek,dict) and peek.get('schema')=='whet.dashboard.checkout-input.v1':
   from .dashboard_checkout import export
   doc=export(ROOT,a.input,a.out);print(json.dumps(doc,ensure_ascii=False,allow_nan=False));return 0
  private={};doc=export_input(a.input,capture=private)
  from .dashboard_refs import bind
  doc=bind(doc,private,a.out,ROOT);write_outputs(doc,a.out);print(json.dumps(doc,ensure_ascii=False,allow_nan=False));return 0
 except (ValueError,TypeError,KeyError,OSError,StopIteration) as e:
  print(json.dumps(dict(state='invalid-input',error='입력 구조 또는 근거 지문을 확인하세요.',previous_output='preserved; new export not published'),ensure_ascii=False),file=sys.stderr);return 2
