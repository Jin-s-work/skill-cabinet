"""Bound local checkout evaluation -> normal dashboard, preserving case/round and original-label semantics."""
from pathlib import Path
import hashlib,json,tempfile,shlex,base64,re
from .integration import load,digest,product,signature
from .sandbox import strict_equal
from .evaluation import Pair,gate_reasons
from .public_projection import aliases
INPUT='whet.dashboard.checkout-input.v1'
CONTRACT='whet.dashboard.checkout.v1'

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def inside(root,name):
 if not isinstance(name,str) or not name or Path(name).is_absolute() or '..' in Path(name).parts:raise ValueError('relative installed source required')
 p=root/name
 if any(q.is_symlink() for q in [p,*p.parents] if q==root or root in q.parents):raise ValueError('symlink source refused')
 if not p.resolve().is_relative_to(root):raise ValueError('source outside installation')
 return p

def regrade(root,path):
 root=Path(root).resolve();path=Path(path).resolve()
 if not path.is_relative_to(root):raise ValueError('manifest outside installation')
 manifest_sha=sha(path);spec=load(path)
 if not isinstance(spec,dict) or set(spec)!={'schema','checkout','base_tree','evaluation','project'} or spec['schema']!=INPUT:raise ValueError('bound checkout manifest required')
 if not isinstance(spec['base_tree'],str) or not re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}',spec['base_tree']):raise ValueError('exact Git tree pin required')
 if not isinstance(spec['evaluation'],dict) or set(spec['evaluation'])!={'path','sha256'}:raise ValueError('bound evaluation ref required')
 checkout=inside(root,spec['checkout']);source=inside(root,spec['evaluation']['path'])
 if not source.is_file() or sha(source)!=spec['evaluation']['sha256']:raise ValueError('evaluation hash mismatch')
 supplied=load(source)
 if not isinstance(supplied,dict) or supplied.get('schema')!='whet.checkout-evaluation.v1' or supplied.get('state')!='completed':raise ValueError('complete checkout evaluation required')
 from .checkout_evaluation import evaluate_checkout
 with tempfile.TemporaryDirectory(prefix='dashboard-checkout-',dir=root/'projects/whet/.tmp') as tmp:
  fresh,exit_code=evaluate_checkout(checkout,spec['base_tree'],Path(tmp)/'regraded')
 if fresh['base_tree']!=spec['base_tree']:raise ValueError('Git tree identity mismatch')
 if not strict_equal(fresh,supplied):raise ValueError('fresh raw evaluation differs from supplied result')
 selected=[v for v in fresh['projects'] if v['project_id']==spec['project']]
 if len(selected)!=1 or selected[0].get('state')!='evaluated':raise ValueError('exact evaluated project required')
 result=selected[0]
 if result['binding']['product']!=product():raise ValueError('product fingerprint mismatch')
 config=load(checkout/'.whet-evaluation.json');declared=next(v for v in config['projects'] if v['id']==spec['project']);workspace=inside(checkout,declared['workspace'])
 from .catalog import read_catalog
 cat=read_catalog(workspace/'skills');scope=load(workspace/'policy-scope.json')
 if sha(path)!=manifest_sha or sha(source)!=spec['evaluation']['sha256'] or not strict_equal(signature(workspace),result['binding']):raise ValueError('source changed while binding export')
 record_index=inside(checkout,declared['records'])
 for reference in result['record_files'].values():
  record=(record_index.parent/reference['path']).resolve()
  if not record.is_relative_to(checkout) or sha(record)!=reference['sha256']:raise ValueError('raw record changed while exporting')
 return spec,result,cat,scope,exit_code

def pairs(rows):return [Pair(**{k:r[k] for k in ['case_id','round_number','before','after','category','forbidden','none_reason']}) for r in rows]
def project_view(result,mapping,skill='',case=''):
 rows=result['cases'];common=result['common']['cases']
 if skill:
  ids={r['case_id'] for r in rows if skill in r['allowed'] or skill in r['forbidden_choices'] or skill in (r['before'],r['after'])};rows=[r for r in rows if r['case_id'] in ids];common=[r for r in common if r['case_id'] in ids]
 if case:rows=[r for r in rows if mapping[r['case_id']]==case];common=[r for r in common if mapping[r['case_id']]==case]
 reasons=result['reasons'] if not skill and not case else list(dict.fromkeys(gate_reasons(pairs(rows))+gate_reasons(pairs(common))))
 def public(r):return dict(alias=mapping[r['case_id']],round=r['round_number'],before=r['before'],after=r['after'],category=r['category'],allowed=r['allowed'],forbidden=r['forbidden_choices'],none_reason=r['none_reason'])
 original_common=result['common'];before=lambda rs:sum(r['category'] in ('정답 유지','새 오답') for r in rs);after=lambda rs:sum(r['category'] in ('정답 유지','고쳐짐') for r in rs)
 official=dict(total=len(rows),before=before(rows),after=after(rows),regressed=sum(r['category']=='새 오답' for r in rows),forbidden=sum(r['forbidden'] for r in rows),verdict='보류' if reasons else '제안 가능',reasons=reasons)
 return dict(source_contract=CONTRACT,inventory=dict(basis='whole-project-case-inventory',baseline_total=result['case_inventory']['baseline_total'],current_total=result['case_inventory']['current_total'],removed=[dict(alias=mapping[v['case_id']],round=v['round_number']) for v in result['case_inventory']['removed_members']],added=[mapping[k] for k in result['case_inventory']['added_ids']]),official=official,common=dict(basis='original-labels-before-after',total=len(common),before=before(common) if common else None,after=after(common) if common else None,excluded_current=len(rows)-len(common),excluded_root=result['case_inventory']['excluded_baseline'] if not skill and not case else 0,differences=[dict(alias=mapping[d['case_id']],reason=d['reason'],round=d['round_number']) for d in result['case_inventory']['request_exclusions'] if d['case_id'] in mapping],cases=[public(r) for r in common]),cases=[public(r) for r in rows],fixed=sum(r['category']=='고쳐짐' for r in rows))

def document(root,path):
 spec,result,cat,declared,exit_code=regrade(root,path);mapping=aliases(result['case_inventory']['baseline_ids']+result['case_inventory']['added_ids'],'CI-C');gid=result['project_id'];skills=sorted(cat);period=declared['period'];start,end=period or [None,None]
 scope=dict(project_id=gid,environment='local',source=result['source'],collector='checkout-evaluator',collector_version='v1');group=dict(id=gid,title='실제 checkout 선택 평가',kind='selection-only',start=start,end=end,dates=[],skills=skills,scope=scope,scope_fingerprint=result['binding']['policy_scope']);views={}
 authority=dict(contract='whet.checkout-evaluation.v1',experiment_id=result['experiment_id'],binding=result['binding'],decision=result['decision'],evaluation_sha256=spec['evaluation']['sha256'],base_tree=spec['base_tree'],reference_sha256=result['reference']['sha256'])
 for skill in ['',*skills]:
  evaluation=project_view(result,mapping,skill);rows=[]
  for target in skills:
   def action_target(r):return r['after'] if r['after'] in skills else next(k for k in sorted(r['allowed']) if k in skills)
   bad=[r for r in evaluation['cases'] if r['category']=='새 오답' and action_target(r)==target]
   if bad:rows.append(dict(skill=target,tab='evaluation',kind='선택 변경 검토',reason='새 오답 '+str(len(bad))+'개 사례·회차 · '+', '.join(evaluation['official']['reasons']),action='같은 평가 원행·회차 보기',detail=bad,evidence=dict(source_set='comparison',source='actual bound checkout evaluation',decision=result['decision'],reasons=result['reasons'],comparison_hypothesis='설명 원인 가설·실모델 효과는 미검증; 실제 선택 오류 원행입니다.',integration=authority,cost=None)))
  viewscope=dict(group=gid,start=start,end=end,skills=[skill] if skill else skills);views[gid+'||'+skill]=dict(scope=viewscope,scope_fingerprint=digest(viewscope),rows=rows,evaluation=evaluation,totals=dict(state='unobserved',metrics=None,observed_metrics=None),days=[],changes=[],policy=None,telemetry_html='')
 doc=dict(schema='whet.dashboard.v3',input_contract=CONTRACT,integration=authority,evidence_sets={},catalog={k:k for k in skills},groups=[group],views=views,links=dict(experiment='고정 원기록 · 실제 checkout 재계산',policy='정책/실행 원장은 이 선택 평가 입력에 미결합'),fingerprints=dict(**result['binding'],input=sha(path),evaluation=spec['evaluation']['sha256'],base_tree=spec['base_tree']),provenance='fixed-recorded synthetic; same local checkout evaluation rows/labels/rounds; no model/human/operational observations')
 return doc,spec,result,mapping

def export(root,path,out):
 root=Path(root).resolve();path=Path(path).resolve();out=Path(out).resolve()
 if not out.is_relative_to(root):raise ValueError('output outside installed source')
 doc,spec,result,mapping=document(root,path);token='CI-'+digest(dict(manifest=sha(path),evaluation=spec['evaluation']['sha256'],out=out.relative_to(root).as_posix()))[:20];index='step6/replay-index/'+token+'.json';ref=dict(state='available',ref=token,source_set='comparison',index=index,command=shlex.join(['python3','-B','step6/replay.py','--index',index,'--ref',token]));no=lambda why:dict(state='unavailable',reason=why,command=None)
 doc['evidence_refs']=dict(comparison=ref,experiment=no('separate experiment absent'),execution=no('execution ledger not joined'),impact=no('impact evidence not joined'))
 for key,v in doc['views'].items():
  skill=key.split('|')[2];scoped=dict(ref,command=ref['command']+(' --skill '+shlex.quote(skill) if skill else ''));v['evaluation']['replay']=scoped
  for row in v['rows']:row['evidence']['replay']=scoped
 from .dashboard_refs import atomic_json
 encoded=json.dumps(doc,ensure_ascii=False,indent=2).encode();receipt=dict(schema='whet.checkout-replay.v1',ref=token,manifest=path.relative_to(root).as_posix(),files={path.relative_to(root).as_posix():sha(path),spec['evaluation']['path']:spec['evaluation']['sha256']},binding=result['binding'],export=dict(path=(out/'export.json').relative_to(root).as_posix(),sha256=hashlib.sha256(encoded).hexdigest()))
 from .dashboard import write_outputs
 # Regrade and all validation complete before writing a new export. Failed input keeps old output explicitly old.
 atomic_json(root/index,receipt);write_outputs(doc,out)
 workshop=out/'workshop';workshop.mkdir(exist_ok=True);gallery=root/'gallery/workshop';font=base64.b64encode((root/'gallery/dist/assets/suit-portfolio.woff2').read_bytes()).decode();css=(gallery/'dashboard.css').read_text().replace('url(../dist/assets/suit-portfolio.woff2)','url(data:font/woff2;base64,'+font+')')
 for name,content in [('dashboard.html',(gallery/'dashboard.html').read_text().replace('href="../../index.html"','href="../index.html"')),('dashboard.js',(gallery/'dashboard.js').read_text()),('dashboard.css',css),('dashboard-data.js',(out/'dashboard-data.js').read_text())]:(workshop/name).write_text(content)
 report=out/'report.html';report.write_text(report.read_text().replace('href="../../index.html"','href="index.html"'))
 (out/'index.html').write_text('<meta charset="utf-8"><a href="workshop/dashboard.html">같은 새 평가 작업실</a> · <a href="report.html">같은 새 평가 독립 HTML</a>')
 return doc

def replay(root,index,ref,skill='',date='',case='',view=None):
 root=Path(root).resolve();receipt=load(index)
 if ref!=receipt['ref'] or date or view is not None:raise ValueError('wrong checkout replay scope/ref')
 for name,pin in receipt['files'].items():
  if sha(inside(root,name))!=pin:raise ValueError('source drift')
 public=inside(root,receipt['export']['path'])
 if sha(public)!=receipt['export']['sha256']:raise ValueError('export drift')
 doc,spec,result,mapping=document(root,inside(root,receipt['manifest']))
 if not strict_equal(receipt['binding'],result['binding']):raise ValueError('five binding drift')
 if skill and skill not in doc['catalog']:raise ValueError('unknown skill')
 selected=project_view(result,mapping,skill);bound=load(public)['views'][result['project_id']+'||'+skill]['evaluation']
 if any(not strict_equal(selected[k],bound[k]) for k in ['official','common','cases']):raise ValueError('public evaluation mismatch')
 if case:
  if case not in {r['alias'] for r in selected['cases']}:raise ValueError('wrong case alias')
  selected['requested_result']=project_view(result,mapping,skill,case)
 return dict(ref=ref,source_set='comparison',export_verified=True,binding=result['binding'],experiment_id=result['experiment_id'],**selected)
