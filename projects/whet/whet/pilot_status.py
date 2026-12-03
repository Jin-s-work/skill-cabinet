"""Read-only inspection of explicitly selected canonical pilot evidence."""
import argparse
import contextlib
import json
import re
import shlex
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from . import improve as m, pilot_check as pc, eval_stage2 as ev
from .catalog import read_catalog
from .improve_live import validate_config, validate_grant

class Diagnostic(ValueError):
 def __init__(self,field,code,repair):
  self.body=dict(status='invalid',field=field,error=code,repair=repair,paid_calls=0,paid_calls_scope='status_inspection_only')

class SafeParser(argparse.ArgumentParser):
 def error(self, message):
  raise Diagnostic('arguments','invalid_arguments','pilot status --help에서 필수 옵션과 지원 명령을 확인하세요. 입력 값은 출력하지 않습니다.')

@contextlib.contextmanager
def checked(field,code,repair):
 try:yield
 except Diagnostic:raise
 except (ValueError,OSError,TypeError,KeyError,AttributeError,IndexError,UnicodeError,sqlite3.Error,StopIteration):
  raise Diagnostic(field,code,repair) from None

def read(path,field):
 with checked(field,'unreadable_or_invalid_json','해당 항목의 로컬 경로와 완전한 JSON을 확인하세요.'):
  return pc.load_json(ev.regular(path))

def rows(keys):
 return [dict(phase=k[0],round=k[1],side=k[2],case_id=k[3]) for k in sorted(keys)]

def summary(calls,source):
 ok=[c for c in calls if c['status']=='ok'];unknown=[c for c in calls if c['status']=='uncertain']
 return dict(verified=True,verification_scope='local_consistency_only',provider_verified=False,source=source,attempts=len(calls),successful_calls=len(ok),uncertain_calls=len(unknown),reserved_usd=sum(c['reserved_usd'] for c in calls),usage_estimate_usd=sum(c['actual_usd'] for c in ok),uncertain_reserved_usd=sum(c['reserved_usd'] for c in unknown),input_tokens=sum(c['input_tokens'] for c in ok),output_tokens=sum(c['output_tokens'] for c in ok),billed_usd=None)

def unknown_summary():
 return dict(verified=False,verification_scope='local_consistency_only',provider_verified=False,source=None,attempts=None,successful_calls=None,uncertain_calls=None,reserved_usd=None,usage_estimate_usd=None,uncertain_reserved_usd=None,input_tokens=None,output_tokens=None,billed_usd=None)

def validate_stage1_calls(ledger,fp,c,dev,source,catalog):
 calls=ledger['calls']
 if ledger['fingerprint']!=fp or ledger['source']!=source or len({x['id'] for x in calls})!=len(calls):raise ValueError()
 valid={m.digest([fp,r['case_id'],a]):'select' for r in dev for a in (0,1)}
 valid.update({m.digest([fp,'generate',a]):'generate' for a in (0,1)})
 for call in calls:
  role=call['role']
  if valid.get(call['id'])!=role or call['status'] not in ('ok','uncertain','blocked','invalid','error') or call['reserved_usd']!=m.cost(c,role):raise ValueError()
  if call['status']=='ok':
   if any(type(call.get(k)) is not int or not 0<=call[k]<=c['limits'][role][limit] for k,limit in [('input_tokens','input'),('output_tokens','output')]):raise ValueError()
   if call['actual_usd']!=(call['input_tokens']*c['input_per_million']+call['output_tokens']*c['output_per_million'])/1e6:raise ValueError()
   if c['provider']=='openai' and (call['response_model']!=c['model'] or not isinstance(call['response_id'],str)):raise ValueError()
   if source=='live' and re.search('fake|simulation|fixture|mock',str(call.get('request_id'))+' '+str(call.get('response_id')),re.I):raise ValueError()
   if role=='select' and call['answer'] not in set(catalog)|{'NONE'}:raise ValueError()
 if sum(x['reserved_usd'] for x in calls)>c['budget_usd']:raise ValueError()
 return calls

def status(a):
 source=None;state_root=ev.LIVE_ROOT
 if a.simulation_fixture:
  with checked('simulation_fixture','fixture_binding_mismatch','기존 모의 manifest와 같은 입력·승인 경로로 조회하세요. LIVE 기록으로 옮기지 마세요.'):
   manifest=ev.regular(a.simulation_fixture);fixture=read(manifest,'simulation_fixture');spec=fixture['spec']
   if fixture['kind']!='SIMULATION' or fixture['scope']!='pilot':raise ValueError()
   for key in ('dev','validation','freeze','skills','config','target','approval','live_approval'):
    if getattr(a,key) is not None and str(getattr(a,key))!=spec[key]:raise ValueError()
   m.SHARED_RUNS=manifest.parent/'stage1';source='simulated-http'
   if a.eval_ledger:state_root=ev.regular(a.eval_ledger).parent
 config=read(a.config,'config')
 if not isinstance(config,dict):raise Diagnostic('config','invalid_configuration','설정은 등록 모델·단가·예산을 담은 JSON 객체여야 합니다.')
 c=dict(config)
 template=c.get('provider')=='openai' and c.get('credential_sha256') is None
 if template:c['credential_sha256']='0'*64
 with checked('config','invalid_configuration','등록 모델·단가·양수 예산·토큰 한도·자격 증명 지문 형식을 확인하세요. 모델을 자동 교체하지 마세요.'):
  m.config_check(c)
  if c['provider'] not in ('openai','fixed-mock'):raise ValueError()
  if c['provider']=='openai':validate_config(c)
 with checked('skills','invalid_catalog','읽을 수 있는 SKILL.md 카탈로그와 대상 스킬 ID를 확인하세요.'):
  catalog=read_catalog(a.skills);choices=set(catalog)|{'NONE'}
  if a.target not in catalog:raise ValueError()
 data={}
 for split in ('dev','validation'):
  with checked(split,'invalid_dataset','해당 분할의 JSONL·12개 독립 사례·라벨·합성 출처를 확인하세요.'):
   data[split]=pc.rows(getattr(a,split));pc.inspect(data[split],getattr(a,split),choices);ev.data_provenance(data[split],split)
 dev=data['dev'];val=data['validation']
 with checked('validation','split_overlap','개발과 겹치지 않는 고정 validation을 사용하세요. 기존 freeze를 덮어쓰지 마세요.'):
  pc.splits(dev,val,a.dev,a.validation)
 frozen=read(a.freeze,'freeze')
 if not isinstance(frozen,dict):raise Diagnostic('freeze','invalid_freeze','기존 data-preparer가 고정한 freeze JSON 객체를 지정하세요.')
 for split in ('dev','validation'):
  if m.digest(data[split])!=frozen.get(split+'_hash'):raise Diagnostic('freeze.'+split,'fingerprint_mismatch','해당 분할을 원래 고정 입력으로 되돌리세요. 변경 입력은 별도 새 실험으로 계획하세요.')
 with checked('plan','plan_binding_mismatch','설정의 저장소·기준 커밋·스킬·freeze 조합을 확인하세요. 기존 실행의 입력을 교체하지 마세요.'):
  p=m.plan(dev,a.skills,a.freeze,c,a.target)
 fp=m.digest(p);source=source or p['source'];cap=c['budget_usd'];reserve=p['pilot_reservation_with_retry_usd']
 approval='missing';binding='missing' if template else 'declared_not_verified';ap=None;grant=None
 if a.approval:
  ap=read(a.approval,'approval')
  with checked('approval','approval_rejected','같은 계획 지문의 승인과 비어 있지 않은 승인자를 확인하세요. openai 계획은 test/mock/fixture/example/demo 별칭을 허용하지 않습니다.'):
   m.validate_approval(ap,fp,c)
  approval='plan_approved'
 if a.live_approval:
  grant=read(a.live_approval,'live_approval')
  with checked('live_approval','credential_grant_rejected','별도 LIVE grant의 계획·키 지문·모델·저장소·전송 범위·승인자를 확인하세요. 실제 키는 조회하지 않습니다.'):
   if template:raise ValueError()
   validate_grant(grant,fp,c)
  binding='grant_bound_key_unchecked'
 expected={('validation',1,side,r['case_id']) for side in ('before','after') for r in val}
 result=dict(status='approval_required',label='승인 필요',budget_usd=cap,reservation_usd=reserve,difference_usd=round(cap-reserve,10),reservation_fits=reserve<=cap,approval=approval,credential_binding=binding,account_availability='unverified',source=source,last_completed_stage='input_check',next_action='동일 입력의 계획과 전송 범위·모델·누적 상한을 승인 흐름에서 확인하세요.',plan_fingerprint=fp,paid_calls=0,paid_calls_scope='status_inspection_only',completed_pairs=[],incomplete_rows=rows(expected),execution_ready=False,measurement=dict(stage1=unknown_summary(),evaluation=unknown_summary()),development_state='not_started',evaluation_state='not_started',actual_measurement=False,pr_eligible=False)
 if reserve>cap:result.update(status='budget_review_required',label='예산 확인 필요',next_action='상한과 예약액을 확인하고 새 계획을 승인하세요.')
 elif template:result.update(status='credential_template',label='키 없는 템플릿',next_action='별도 승인 흐름에서 자격 증명 바인딩을 준비하세요.')
 elif approval!='missing':result.update(status='account_unverified',label='계정 접근 미확인',next_action='기존 직접 터미널 승인 흐름에서 계정 접근을 확인하세요.')
 candidate=False
 if a.ledger:
  with checked('ledger','canonical_path_mismatch','해당 계획·출처의 원래 canonical stage1 디렉터리를 지정하세요. export 사본은 원장이 아닙니다.'):
   canonical=ev.regular(m.SHARED_RUNS/source/fp)
   if ev.regular(a.ledger)!=canonical:raise ValueError()
  lp=canonical/'ledger.json';rp=canonical/'result.json'
  if not lp.exists():
   if rp.exists() or (canonical/'candidate.diff').exists():raise Diagnostic('ledger','authority_missing','결과 파일에 대응하는 원래 canonical ledger를 복원하세요. 새 원장을 만들지 마세요.')
   result.update(status='development_not_started',label='개발 관측 미시작',next_action='이 계획에는 원장 기록이 없습니다. 기존 승인 흐름을 확인하세요.')
  else:
   if c['provider']=='openai' and (ap is None or grant is None):raise Diagnostic('approval','approval_missing','실제 존재하는 원장을 열려면 같은 계획 승인과 별도 LIVE grant 경로를 함께 지정하세요.')
   ledger=read(lp,'ledger')
   with checked('ledger','stage1_record_mismatch','stage1의 계획·출처·호출 ID·예약·사용량·응답 연결을 원래 canonical 기록과 대조하세요.'):
    calls=validate_stage1_calls(ledger,fp,c,dev,source,catalog)
   result['measurement']['stage1']=summary(calls,source)
   if not calls and (rp.exists() or (canonical/'candidate.diff').exists()):raise Diagnostic('ledger','empty_ledger_with_artifact','호출이 없는 원장과 결과물의 불일치를 원래 canonical 기록과 대조하세요. 정상 미시작으로 처리하지 않습니다.')
   if not rp.exists():
    result.update(status='development_interrupted' if calls else 'development_not_started',label='개발 관측 중단' if calls else '개발 관측 미시작',development_state='interrupted' if calls else 'not_started',last_completed_stage='partial_development' if calls else 'input_check',next_action='원장 기록은 검증됐지만 개발 결과가 아직 없습니다. 같은 입력·원장의 승인 흐름을 확인하세요.')
   else:
    r=read(rp,'ledger.result')
    with checked('ledger.result','stage1_result_mismatch','canonical 개발 결과의 계획·출처·관측과 응답 연결을 확인하세요.'):
     if r['run_id']!=fp or r['source']!=source:raise ValueError()
     if r['state']=='candidate':
      ev.validate_stage1(dev,a.skills,a.freeze,c,a.target,ap,grant,source);candidate=True
      result.update(status='validation_approval_required',label='후보 완료 · 검증 승인 대기',candidate_sha256=r['candidate_sha256'],last_completed_stage='candidate',development_state='complete',next_action='같은 입력·후보·원장의 평가 계획을 읽고 별도 검증 승인을 확인하세요.')
     elif r['state']=='no_failures':
      obs=r['observations']
      if [x['case_id'] for x in obs]!=[x['case_id'] for x in dev]:raise ValueError()
      for row,ob in zip(dev,obs):
       linked=[x for x in calls if x['id'] in {m.digest([fp,row['case_id'],i]) for i in (0,1)} and x['status']=='ok']
       if len(linked)!=1 or linked[0]['answer']!=ob['selection']:raise ValueError()
       if (ob['selection'] not in row['allowed'] or ob['selection'] in row['forbidden']) and (a.target in row['allowed'] or ob['selection']==a.target):raise ValueError()
      result.update(status='no_candidate',label='후보 없음',development_denominator=len(obs),last_completed_stage='development',development_state='complete',next_action='관련 실패 0건입니다. 후보 생성 없이 관측을 종료합니다.')
     else:raise ValueError()
 if a.eval_ledger:
  if not candidate:raise Diagnostic('eval_ledger','candidate_required','검증된 canonical 후보와 해당 계획 승인 경로를 먼저 지정하세요.')
  provider=SimpleNamespace(execution_source=source,model=c['model'],credential_sha256=c['credential_sha256'])
  spec={k:str(getattr(a,k)) for k in ('dev','validation','freeze','skills','config','approval','live_approval','target')};spec['scope']='pilot'
  with checked('eval_ledger.identity','evaluation_identity_mismatch','기존 후보·입력·설정·원장 경로의 동일성을 확인하세요. 새 입력으로 기존 평가를 재개하지 마세요.'):
   estimate=ev.execute(spec,provider,state_root,plan_only=True);identity=estimate['identity'];efp=estimate['fingerprint']
  result['evaluation_fingerprint']=efp;dbpath=state_root/'authority.sqlite';export=state_root/'runs'/efp/'state.json'
  with checked('eval_ledger','canonical_path_mismatch','원래 평가 namespace의 authority.sqlite를 지정하세요.'):
   if ev.regular(a.eval_ledger)!=ev.regular(dbpath):raise ValueError()
  if not dbpath.exists():
   if export.exists() or any(Path(str(dbpath)+s).exists() for s in ('-wal','-shm','-journal')):raise Diagnostic('eval_ledger','authority_missing','기존 export/sidecar의 원래 authority DB를 복원하세요. 새 DB는 생성하지 않습니다.')
   result.update(status='evaluation_not_started',label='평가 미시작',next_action='이 평가 지문에는 DB 기록이 없습니다. 같은 후보의 평가 계획과 별도 승인을 확인하세요.')
  else:
   if any(Path(str(dbpath)+s).exists() and Path(str(dbpath)+s).stat().st_size for s in ('-wal','-journal')):raise Diagnostic('eval_ledger.sidecar','active_database','기존 writer가 정상 종료·checkpoint한 뒤 같은 조회를 재시도하세요. status는 checkpoint하지 않습니다.')
   with checked('eval_ledger','authority_mismatch','SQLite authority/history와 export의 계획·해시를 대조하세요. 손상된 기록을 수정하거나 재생성하지 마세요.'):
    before=ev.sha(dbpath)
    with contextlib.closing(sqlite3.connect(dbpath.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
     stored=db.execute('SELECT body FROM states WHERE run=?',(efp,)).fetchone()
     state=json.loads(stored[0]) if stored else None
     if state is not None:
      if state['identity']!=identity or not db.execute('SELECT 1 FROM history WHERE run=? AND hash=?',(efp,m.digest(state))).fetchone():raise ValueError()
      if export.exists() and not db.execute('SELECT 1 FROM history WHERE run=? AND hash=?',(efp,m.digest(read(export,'eval_ledger.export')))).fetchone():raise ValueError()
     elif export.exists():raise ValueError()
    if ev.sha(dbpath)!=before or any(Path(str(dbpath)+s).exists() and Path(str(dbpath)+s).stat().st_size for s in ('-wal','-journal')):raise ValueError()
   if state is None:result.update(status='evaluation_not_started',label='평가 미시작',next_action='이 평가 지문에 저장된 호출은 없습니다. 같은 후보의 평가 계획·승인을 확인하세요.')
   else:
    with checked('eval_ledger.records','evaluation_record_mismatch','기존 평가의 호출 ID·사용량·응답 모델·record hash·event chain을 대조하세요.'):
     engine=object.__new__(ev.Engine);engine.state=state;engine.fp=efp;engine.config=c;engine.validate_records();done=set()
     for call in state['calls']:
      key=tuple(call['key'])
      if key not in expected or call['role']!='select' or call['status'] not in ('ok','uncertain','blocked','invalid','error'):raise ValueError()
      if call['status']=='ok':
       if key in done or call['answer'] not in choices or not isinstance(call['response_id'],str):raise ValueError()
       if any(type(call.get(k)) is not int or not 0<=call[k]<=c['limits']['select'][limit] for k,limit in [('input_tokens','input'),('output_tokens','output')]):raise ValueError()
       if source=='live' and re.search('fake|simulation|fixture|mock',str(call.get('request_id'))+' '+call['response_id'],re.I):raise ValueError()
       done.add(key)
    calls=state['calls'];missing=expected-done
    result['measurement']['evaluation']=summary(calls,source)
    result.update(status='complete' if not missing else 'partial' if done else 'evaluation_interrupted' if calls else 'evaluation_not_started',label='완료' if not missing else '부분 실행' if done else '평가 중단' if calls else '평가 미시작',evaluation_state='complete' if not missing else 'interrupted' if calls else 'not_started',completed_pairs=[r['case_id'] for r in val if all(('validation',1,side,r['case_id']) in done for side in ('before','after'))],incomplete_rows=rows(missing),last_completed_stage='validation' if not missing else 'partial_validation' if done else 'candidate',next_action='측정 완료. 기존 품질 판정과 발행 자격을 별도로 확인하세요.' if not missing else '동일 입력·후보·원장 지문의 계획을 다시 확인한 뒤 기존 별도 승인 흐름에서 재개하세요.')
 # Local hashes, response-model and ID checks cannot authenticate a provider.
 result['provider_authenticated']=False
 result['actual_measurement']=False
 result['development_actual_measurement']=False
 result['authenticity']='not_established_by_local_status'
 result['recorded_live_successful_calls']=(result['measurement']['evaluation']['successful_calls'] or 0) if source=='live' else 0
 result['recorded_live_development_successful_calls']=(result['measurement']['stage1']['successful_calls'] or 0) if source=='live' else 0
 result['recorded_live_evaluation_complete']=source=='live' and result['status']=='complete'
 result['completion_scope']='expected_rows_only'
 result['warnings']=[dict(code='provider_not_cross_checked',meaning='원장 내부 일관성만 검사했습니다. 공급자 호출·청구·신원 인증은 미대조입니다.')]
 uncertain=sum(value['uncertain_calls'] or 0 for value in result['measurement'].values())
 if result['status']=='complete' and uncertain:
  result['label']+=f' · 미확정 {uncertain}건'
  result['warnings'].append(dict(code='unresolved_reservations',uncertain_calls=uncertain,meaning='예정 행은 완료됐으나 미확정 호출 예약과 실제 청구는 해소되지 않았습니다.'))
 if source=='live' and any(value['verified'] for value in result['measurement'].values()):result['label']+=' · 로컬 기록·공급자 미대조'
 if source=='simulated-http':result['label']='모의 · '+result['label']
 if source=='fixed-mock':result.update(status='simulated',label='모의 기록',actual_measurement=False)
 result['next_argv']=status_argv(a);result['next_shell']=shlex.join(result['next_argv']);result['next_command_kind']='read_only_status'
 if source=='live' and candidate:
  argv=[str(ev.ROOT/'whet-skills'),'eval','--mode','live','--action','plan','--scope','pilot']
  for key in ('dev','validation','freeze','skills','config','target','approval','live_approval'):argv+=['--'+key.replace('_','-'),argument(a,key)]
  result.update(next_argv=argv,next_shell=shlex.join(argv),next_command_kind='read_only_evaluation_plan')
 result['resume_requires']=['same_input_candidate_ledger_fingerprints','separate_scope_model_cumulative_budget_approval','existing_direct_terminal_confirmation']
 return result

def argument(a,key):
 return str(getattr(a,key)) if key=='target' else str(Path(getattr(a,key)).resolve())

def status_argv(a):
 argv=[str(ev.ROOT/'whet-skills'),'pilot','status']
 for key in ('dev','validation','freeze','skills','config','target','approval','live_approval','ledger','eval_ledger','simulation_fixture'):
  if getattr(a,key) is not None:argv+=['--'+key.replace('_','-'),argument(a,key)]
 return argv+['--json']

def cli(argv):
 parser=SafeParser(prog='whet-skills pilot',description='Read-only pilot status. paid_calls=0 describes this inspection only; measurement.* contains verified ledger totals or null. next_argv is read-only and does not authorize execution.')
 parser.add_argument('action',choices=['status'])
 for key in ('dev','validation','freeze','skills','config'):parser.add_argument('--'+key,type=Path,required=True)
 parser.add_argument('--target',required=True)
 for key in ('approval','live-approval','ledger','eval-ledger','simulation-fixture'):parser.add_argument('--'+key,type=Path,help='Existing explicit input/canonical evidence path; no creation or repair.')
 parser.add_argument('--json',action='store_true');old=m.SHARED_RUNS
 try:
  a=parser.parse_args(argv)
  with checked('input','invalid_shape','입력 형식과 필수 항목을 확인하세요.'):r=status(a)
 except Diagnostic as exc:r=exc.body;code=2
 else:code=0
 finally:m.SHARED_RUNS=old
 if '--json' in argv:print(json.dumps(r,ensure_ascii=False,sort_keys=True))
 else:
  print(r.get('label','상태 조회 오류'))
  for key,value in r.items():print(f'{key}: {json.dumps(value,ensure_ascii=False) if isinstance(value,(dict,list)) else value}')
 return code
