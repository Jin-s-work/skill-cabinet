"""Read-only operator decision over existing committed experiments; never generates."""
import argparse,copy,hashlib,json,os,shutil,sqlite3,sys
from pathlib import Path
from contextlib import closing
from . import experiment_store as store, improve as p, recorded, behavior
from .evaluation import Config,Run,Row,compare,parse_label,gate_reasons
from .public_projection import aliases
from .integration import product,load
ROOT=Path(__file__).resolve().parents[3]

def build(out,*,_project=True):
 out=store.regular(out)
 with closing(sqlite3.connect((store.ROOT/'experiments.sqlite').resolve().as_uri()+'?mode=ro',uri=True)) as db:
  db.execute('BEGIN')
  row=db.execute('SELECT run,identity,pin,validation,report FROM runs WHERE output=?',(str(out),)).fetchone()
  if not row:raise ValueError('registered experiment required')
  run=row[0]
  identity,pin,validation,report=(json.loads(x) if x is not None else None for x in row[1:])
  if p.digest(identity)!=run:raise ValueError('identity changed')
  meta={side:json.loads(raw) for side,raw in db.execute('SELECT side,body FROM metadata WHERE run=?',(run,))}
  observations={side:[] for side in ('before','after')}
  for side,raw in db.execute('SELECT side,body FROM observations WHERE run=? ORDER BY side,key',(run,)):observations[side].append(json.loads(raw))
  authority=p.digest(dict(run=run,identity=identity,pin=pin,validation=validation,report=report,meta=meta,observations=observations))
 if pin:
  for path,h in pin['files'].items():
   if store.file_hash(path)!=h:raise ValueError('pinned candidate changed')
 if report is not None and (out/'proposal.json').read_text()!=p.encoded(report)+'\n':raise ValueError('original report changed')
 config=report.get('configuration') if report else None
 if config is None:
  config=p.read(identity['paths']['config'])
  if p.digest(config)!=identity['config']:raise ValueError('original configuration unavailable')
 target=identity['target'];cat={k:k for k in identity['catalog']};validation=validation or []
 notes=dict(original_ko='한국어 풀이 미제공 · 삭제 원문을 확인하세요.',description_ko='한국어 풀이 미제공 · 추가 원문을 확인하세요.',source='no authored Korean interpretation')
 if identity.get('presentation'):
  reference=identity['presentation'];given=load(reference['path'])
  if p.digest(given)!=reference['sha256'] or set(given['catalog'])!=set(cat):raise ValueError('presentation source changed')
  cat=given['catalog'];notes={k:given[k] for k in ('original_ko','description_ko','source')}
 mapping=aliases([r['case_id'] for r in validation],'DEC-C');families=aliases([r['family'] for r in validation],'DEC-F')
 cases={r['case_id']:r for r in validation};runs={}
 for side in observations:
  if side in meta:runs[side]=Run(Config(**meta[side]['config']),tuple(Row(**r) for r in observations[side]),meta[side]['state'])
 measured=bool(report and report.get('state')=='measured');zero=bool(report and report.get('state')=='no_selection_failures')
 valid=measured and set(runs)=={'before','after'} and recorded.config_equal(runs['before'].config,runs['after'].config)
 if valid:
  labels=dict(parse_label(r,set(cat)|{'NONE'}) for r in validation);pairs=compare(labels,(1,),runs['before'],runs['after'],set(cat)|{'NONE'})
  existing=behavior.report(labels,pairs,validation,dict(schema_version=1,relations=[]),target,cat,allow_unrelated=True)
  rows=[dict(alias=mapping[q.case_id],family=families[cases[q.case_id]['family']],round=q.round_number,allowed=sorted(labels[q.case_id].allowed),forbidden=sorted(labels[q.case_id].forbidden),before=q.before,after=q.after,category=q.category,phase='validation',none_reason=labels[q.case_id].none_reason) for q in pairs]
  behavior_alias={b['case']:mapping[q.case_id] for q,b in zip(pairs,existing['observations'])};by_key={(r['alias'],r['round']):r for r in rows}
  def convert(m):
   return dict(numerator=m['numerator'],denominator=m['denominator'],state='measured' if m['denominator'] else 'empty',reason='검증 원행의 해당 조건 사례·회차' if m['denominator'] else '해당 조건의 비교 사례·회차가 없음',cases=[by_key[(behavior_alias[x['case']],x['round'])] for x in m['cases']],population=[by_key[(behavior_alias[x['case']],x['round'])] for x in m['population']])
  metrics={}
  for side in ('before','after'):
   for key,old in [('target_missing','required_missing'),('target_overselection','disallowed_selection')]:metrics[key+'_'+side]=convert(existing['metrics'][side][old])
  metrics['neighbor_new_wrong']=convert(existing['metrics']['neighbor_damage'])
  neighbors=[r for r in rows if target not in r['allowed']];hits=[r for r in neighbors if r['after'] in r['forbidden']]
  metrics['neighbor_forbidden']=dict(numerator=len(hits),denominator=len(neighbors),state='measured' if neighbors else 'empty',reason='대상 불허 이웃 검증 사례·회차 중 변경 후 명시 금지 선택',cases=hits,population=neighbors)
  reasons=gate_reasons(pairs);verdict='HOLD' if reasons else 'PROPOSAL';code=int(bool(reasons))
  for side in ('before','after'):
   metrics['total_'+side]=dict(numerator=sum(r[side] in r['allowed'] for r in rows),denominator=len(rows),state='measured',reason='동일 모델/설정의 독립 검증 쌍 · strict 판정',cases=[r for r in rows if r[side] in r['allowed']],population=rows)
 else:
  rows=[]
  for raw in validation:
   sid=raw['case_id'];a=next((r for r in observations['before'] if r['case_id']==sid),{});b=next((r for r in observations['after'] if r['case_id']==sid),{})
   rows.append(dict(alias=mapping[sid],family=families[raw['family']],round=1,allowed=raw['allowed'],forbidden=raw['forbidden'],before=a.get('selection'),after=b.get('selection'),category='비교 불가',phase='validation',none_reason=raw.get('none_reason')))
  reason='관련 개발 선택 오류 0 · 후보/독립 검증을 실행하지 않음' if zero else '전후 모델·버전·설정/원기록이 비교 조건을 충족하지 않음'
  metrics={key:dict(numerator=None,denominator=len(rows),state='unmeasured' if zero else 'invalid',reason=reason,cases=[],population=rows) for key in ('target_missing_before','target_missing_after','target_overselection_before','target_overselection_after','neighbor_new_wrong','neighbor_forbidden','total_before','total_after')}
  reasons=[reason];verdict='WAITING' if zero else 'INVALID';code=1 if zero else 2
 for key,field in [('cases','alias'),('families','family'),('rounds','round')]:
  n=len({r[field] for r in rows});metrics[key]=dict(numerator=n,denominator=n,state='measured' if rows else 'empty',reason='고유 '+field+' 수 · 반복 회차를 독립 사례로 합산하지 않음',cases=rows,population=rows,display='count',unit=field)
 metrics['pairs']=dict(numerator=len(rows),denominator=len(rows),state='measured' if valid else 'invalid' if rows else 'empty',reason='원장에 보존된 사례·회차 쌍 · 설정 불일치 시 품질 채점 불가',cases=rows,population=rows,display='count')
 metrics['aa']=dict(numerator=None,denominator=0,state='unmeasured',reason='이 파일럿에 결합된 A/A 원행 없음. 실모델 변동성과 효과는 판단하지 않음. 기존 formal eval A/A 경로는 별도 계약.',cases=[],population=[])
 metrics['cost']=dict(numerator=None,denominator=0,state='unmeasured',reason='고정 응답 검증 · 공급자 관측 사용량/검증 비용 미산정. 생성 추정 비용과 구분.',cases=[],population=[])
 labels={'target_missing_before':'대상 필수 누락 · 전','target_missing_after':'대상 필수 누락 · 후','target_overselection_before':'대상 과선택 · 전','target_overselection_after':'대상 과선택 · 후','neighbor_new_wrong':'이웃 새 오답','neighbor_forbidden':'이웃 금지 선택 · 후','total_before':'전체 정답 · 전','total_after':'전체 정답 · 후','cases':'고유 비교 사례','families':'고유 family','rounds':'회차','pairs':'비교 사례·회차 쌍','aa':'A/A','cost':'검증 비용'}
 for k,m in metrics.items():m['label']=labels[k]
 candidate=report.get('candidate') if measured else None
 if candidate is None and pin:
  generated=p.read(out/'candidate/result.json');candidate=dict(target=target,original_sha256=generated['original_sha256'],candidate_sha256=generated['candidate_sha256'],diff=(out/'candidate/candidate.diff').read_text())
 source_product=product();token=p.digest([run,authority,source_product]);relative=out.relative_to(ROOT).as_posix()
 store.export(ROOT/'step6/decision-index'/f'{token}.json',dict(experiment=relative,authority=authority,product=source_product,run=run))
 command=f'python3 -B projects/whet/whet-skills improve decision --ref {token}'
 decision=dict(verdict=verdict,reasons=reasons,next_action='이웃 새 오답·금지 사례와 설명 경계를 검토하세요. 새 독립 검증 자료 없이 후보를 다시 생성하지 마세요.' if verdict=='HOLD' else '고정 응답 쌍의 strict 제안 가능. A/A·실모델·사람·게시 승인은 별도 확인하세요.' if verdict=='PROPOSAL' else '해당 개발 사례의 관련 오류를 확보하세요. 후보나 검증 결과를 만들어 채우지 마세요.' if zero else '동일 모델·버전·설정의 기록을 확보하세요. 기존 원행과 후보를 덮어쓰지 마세요.',exit=code,publication_authorized=False,policy='description strict; removal allow-tie policy is separate')
 document=dict(schema='whet.dashboard.v3',input_contract='whet.decision.v1',source=config['provider']+' / recorded experiment; decision reader performs no model execution',target=target,decision=decision,metrics=metrics,cases=rows,candidate=candidate,configuration=dict(provider=config['provider'],model=config['model'],version=config['model_version'],settings_sha256=p.digest(config['selection_settings']),sides={k:dict(model=v['config']['model'],version=v['config']['version'],settings_sha256=p.digest(v['config']['settings'])) for k,v in meta.items()}),replay=dict(ref=token,command=command),fingerprints=dict(product=source_product,experiment=run,authority=authority),waiting=['실제 모델 효과 미확보','A/A 미측정','독립 사람 검수/실운영/게시 승인 대기'],groups=[],views={},catalog=cat)
 # Development evidence is read from the original accepted development identity only.
 # No validation text is sent to a generator and no development row joins validation metrics.
 if all(k in identity['paths']for k in ('dev','dev_observations'))and all(k in identity for k in ('dev','observations')):
  dev=p.cases(identity['paths']['dev']);observed=p.read(identity['paths']['dev_observations'])
  if p.digest(dev)!=identity['dev'] or p.digest(observed)!=identity['observations']:raise ValueError('development evidence changed')
  dm=aliases([r['case_id'] for r in dev],'DEV-D');byid={r['case_id']:r for r in dev};obs={r['case_id']:r for r in observed}
  failures=(report or {}).get('hypothesis',{}).get('failure_case_ids',[])
  document['development']=dict(contract='whet.development-evidence.v1',source='accepted development inputs; generator evidence only; not validation',fingerprint=identity['dev'],rows=[dict(alias=dm[k],allowed=byid[k]['allowed'],forbidden=byid[k]['forbidden'],selection=obs[k]['selection'],status=obs[k].get('status','ok'))for k in failures],repeat_state='unobserved; select an actual local project repeat check result separately')
 from .decision_view import _seal_authoritative
 document['description_notes']=notes
 return (_seal_authoritative(document) if _project else document),code

def cli(argv):
 parser=argparse.ArgumentParser(prog='whet improve decision');g=parser.add_mutually_exclusive_group(required=True);g.add_argument('--experiment',type=Path);g.add_argument('--ref');parser.add_argument('--out',type=Path);parser.add_argument('--metric');parser.add_argument('--case');parser.add_argument('--round',type=int);a=parser.parse_args(argv)
 try:
  if a.round is not None and (not a.case or not a.metric or a.round<1):raise ValueError('round requires metric/case')
  index=None
  if a.ref:
   if len(a.ref)!=64 or any(c not in '0123456789abcdef' for c in a.ref):raise ValueError('invalid ref')
   index=p.read(ROOT/'step6/decision-index'/f'{a.ref}.json')
   if index['product']!=product():raise ValueError('source changed; original reference required')
   experiment=ROOT/index['experiment']
  else:experiment=a.experiment
  doc,code=build(experiment)
  if index and (index['authority']!=doc['fingerprints']['authority'] or a.ref!=doc['replay']['ref']):raise ValueError('authority changed')
  if a.metric:
   metric=copy.deepcopy(doc['metrics'][a.metric])
   if a.case:
    if a.case not in {r['alias'] for r in metric['population']}:raise ValueError('case outside metric population')
    metric['filter_note']='Global numerator/denominator retained; evidence rows filtered by case alias.'
    metric['cases']=[r for r in metric['cases'] if r['alias']==a.case and (a.round is None or r['round']==a.round)];metric['population']=[r for r in metric['population'] if r['alias']==a.case and (a.round is None or r['round']==a.round)]
    if not metric['population']:raise ValueError('round outside original population')
   result=dict(metric=a.metric,evidence=metric,decision=doc['decision'],candidate=doc['candidate'],configuration=doc['configuration'],fingerprints=doc['fingerprints'])
  else:
   if a.case:raise ValueError('case requires metric')
   result=doc
  if a.out:
   if a.metric:raise ValueError('out requires full document')
   from .dashboard import write_outputs
   a.out=store.regular(a.out);a.out.mkdir(parents=True,exist_ok=False);write_outputs(doc,a.out)
   workshop=a.out/'workshop';workshop.mkdir();gallery=ROOT/'gallery/workshop'
   for name in ('dashboard.html','dashboard.js','dashboard.css'):shutil.copy2(gallery/name,workshop/name)
   (workshop/'dashboard.js').write_text((ROOT/'gallery/dist/whet-import.js').read_text()+'\n'+(gallery/'dashboard.js').read_text())
   shutil.copy2(a.out/'dashboard-data.js',workshop/'dashboard-data.js');assets=a.out/'dist/assets';assets.mkdir(parents=True);shutil.copy2(ROOT/'gallery/dist/assets/suit-portfolio.woff2',assets/'suit-portfolio.woff2')
  print(p.encoded(result));return code
 except (ValueError,TypeError,KeyError,OSError,sqlite3.Error):
  print(p.encoded(dict(state='invalid-decision-evidence',exit=2)),file=sys.stderr);return 2
