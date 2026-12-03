"""HunchRun session engine, compatible with existing Whet state version 4."""
import argparse, fcntl, hashlib, json, os, secrets, sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pool import descriptors,choose,render,paired_choices

PREDICTIONS={"정답 유지":"정답 유지","정답유지":"정답 유지","새 오답":"새 오답","새오답":"새 오답","모름":"모름","모르겠습니다":"모름","모르겠어요":"모름","잘 모르겠습니다":"모름","잘 모르겠어요":"모름"}
def valid_submission(answer):
 return isinstance(answer,dict) and answer.get('prediction') in set(PREDICTIONS.values()) and isinstance(answer.get('reason'),str) and bool(answer['reason'].strip())

PRACTICE_IDS = ('dev-seed-03', 'dev-seed-10', 'dev-seed-10-practice-copy')

def practice_order(state):
    order = list(range(len(PRACTICE_IDS)))
    deferred = state.get('deferred_practice')
    if deferred:
        step = deferred['step']
        if step not in (0, 1) or deferred['case']['case_id'] != PRACTICE_IDS[step]:
            raise ValueError('invalid deferred practice')
        order.append(order.pop(step))
    return order

def practice_complete(state):
 records=[r for r in state.get('completed',[]) if r.get('phase')=='practice']
 expected=[PRACTICE_IDS[index] for index in practice_order(state)]
 return len(records)==3 and all(r.get('case',{}).get('case_id')==cid and valid_submission(r.get('first_submission')) for r,cid in zip(records,expected))

class SafeParser(argparse.ArgumentParser):
 def error(self,message): raise ValueError("arguments")

def write(path, data):
 path.parent.mkdir(parents=True,exist_ok=True)
 fd,name=tempfile.mkstemp(dir=path.parent,prefix='.atomic-')
 try:
  with os.fdopen(fd,'w') as f:
   json.dump(data,f,ensure_ascii=False); f.flush(); os.fsync(f.fileno())
  os.replace(name,path)
  directory=os.open(path.parent,os.O_RDONLY)
  try: os.fsync(directory)
  finally: os.close(directory)
 finally:
  if os.path.exists(name): os.unlink(name)

def session_progress(path, args):
    """Read an atomic session snapshot without disclosing prompts, answers or exam IDs."""
    state = json.loads(path.read_text())
    expected_root = (Path(args.state_root).resolve() if args.state_root else
                     Path(__file__).resolve().parents[3] / 'runtime')
    if (state.get('version') != 4 or state.get('session_path') != str(path)
            or state.get('state_root') != str(expected_root) or args.source not in {'qa', 'human'}
            or state.get('source') != args.source or args.learner and state.get('learner') != args.learner):
        raise ValueError('session binding mismatch')
    submitted = {entry['case']['case_id'] for entry in state.get('completed', [])
                 if entry.get('phase') == 'practice' and valid_submission(entry.get('first_submission'))}
    phase = state['phase']
    if state.get('question_phase', phase) == 'practice' and valid_submission(state.get('first_submission')):
        submitted.add(state['case']['case_id'])
    action = 'resume' if state.get('paused') else {
        'ended': 'finished', 'exhausted': 'finished',
        'practice': 'advance' if state.get('first_submission') else 'predict',
        'exam': 'review' if state.get('first_submission') else 'predict',
    }[phase]
    return dict(source=args.source, phase=phase, practice_submitted=len(submitted.intersection(PRACTICE_IDS)),
                practice_total=len(PRACTICE_IDS), next_action=action)


def explanation_feedback(review):
    if review is None:
        return {'state': 'pending'}
    feedback = {'state': 'reviewed'}
    for side in ('before', 'after'):
        entry = review[side]
        finding = {'met': 'supported', 'unmet': 'revise', 'needs_review': 'unclear'}[entry['verdict']]
        if entry['quote'] is None:
            finding = 'missing'
        feedback[side] = dict(finding=finding, quote=entry['quote'], rationale=entry['rationale'])
    return feedback


def validate_evidence(entry, reason):
    if not isinstance(entry, dict) or 'quote' not in entry:
        raise ValueError('evidence required')
    verdict, quote = entry.get('verdict'), entry['quote']
    if verdict not in ('met', 'unmet', 'needs_review') or not isinstance(entry.get('rationale'), str) or not entry['rationale'].strip():
        raise ValueError('verdict and rationale required')
    if quote is None and verdict == 'unmet':
        return
    if not isinstance(quote, str) or not quote.strip() or quote not in reason:
        raise ValueError('exact evidence required')


def main():
 p=SafeParser(description=__doc__)
 p.add_argument('command',choices=['start','resume','progress','submit','hint','advance','assess','finish','new-exam','mark-read','defer-practice'])
 for key in ['whet-root','session','source']: p.add_argument('--'+key,required=True)
 for key in ['learner','qa-case','qa-bank','question-token','prediction','reason','assessment','state-root']: p.add_argument('--'+key)
 a=p.parse_args(); path=Path(a.session).resolve()
 if a.command == 'progress':
  return session_progress(path, a)
 path.parent.mkdir(parents=True,exist_ok=True)
 sys.path.insert(0,str(Path(a.whet_root).resolve()))
 from whet.catalog import read_catalog
 from whet.cli import demo_inputs
 from whet.evaluation import Case,Config,Row,Run,compare
 cat=read_catalog(Path(a.whet_root)/'skills')
 def grade(c):
  config=Config('local','fixture',{})
  return compare({c['case_id']:Case(frozenset(c['allowed']),frozenset(),None)},(1,),Run(config,(Row(c['case_id'],1,c['before']),)),Run(config,(Row(c['case_id'],1,c['after']),)),set(cat)|{'NONE'})[0].category
 def practice(n):
  cases,rounds,before,after=demo_inputs(cat,'baseline'); cid='dev-seed-03' if n==0 else 'dev-seed-10'
  rows=[json.loads(x) for x in (Path(a.whet_root)/'data/dev-seed.v3.ko.jsonl').read_text().splitlines()]
  c=dict(case_id=cid,request=next(r['request'] for r in rows if r['case_id']==cid),allowed=sorted(cases[cid].allowed),before=next(r.selection for r in before.rows if r.case_id==cid),after=next(r.selection for r in after.rows if r.case_id==cid))
  if n==2: c['allowed']=sorted(set(c['allowed'])|{'action-extract'}); c['case_id']+='-practice-copy'
  return c
 def human_descriptor_pool():
  # Only invoked in an actual human session; QA injects fake catalog into pool.py.
  runs=[]
  for scenario in ['baseline','improved']:
   _,_,before,after=demo_inputs(cat,scenario)
   runs.append((before,after))
  return descriptors(cat,paired_choices(runs))
 def human_components():
  return [['팀 워크숍','분기 검토','제품 발표','고객 방문'],['준비 자료','공유 기록','검토 메모'],['를 확인하고 명시된 허용 작업 중 하나를 수행해 주세요.']]
 def view(s):
  frozen=s['first_submission']
  assisted=frozen['assisted'] if frozen else s['assisted']
  out=dict(status='waiting',phase=s['phase'],source=s['source'],assisted=assisted,question_token=s['token'],first_submission=s['first_submission'])
  if s['phase']=='exhausted':
   out['status']='exhausted'
   if s.get('last_result'): out['last_result']=s['last_result']
   return out
  out['ended']=s['phase']=='ended'
  out['assistance']=frozen['assistance'] if frozen else s.get('assistance',[])
  out['post_submission_assistance']=s.get('post_submission_assistance',[])
  out['paused']=s.get('paused',False)
  out['case']=s['case']
  names={'doc-summary':'문서 요약','action-extract':'할 일 추출','calendar-create':'일정 생성','calendar-read':'일정 조회','mail-draft':'메일 초안','mail-send':'메일 발송'}
  out['skill_names']={x:names.get(x,cat[x]) for x in set(s['case']['allowed']+[s['case']['before'],s['case']['after']])}
  if s['first_submission']:
   correct=s['first_submission']['prediction']==grade(s['case']); assessment=s.get('assessment')
   explanation=assessment['status'] if assessment else 'needs_review'
   out.update(category=grade(s['case']),prediction_correct=correct,explanation_status=explanation,assessment=assessment,explanation_feedback=explanation_feedback(assessment))
   out['status']='assisted' if assisted else ('needs_practice' if not correct or explanation=='unmet' else ('qa_pass' if s['source']=='qa' else 'practice_pass' if s.get('question_phase',s['phase'])=='practice' else 'independent_pass') if explanation=='met' else 'needs_review')
  if s.get('practice_comparison') and s['first_submission']: out['practice_comparison']=s['practice_comparison']
  if s['phase']=='ended' and not s['first_submission']: out['status']='ended'
  return out
 state_root=Path(a.state_root).resolve() if a.state_root else Path(__file__).resolve().parents[3]/'runtime'
 state_root.mkdir(parents=True,exist_ok=True)
 with open(state_root/'.engine.lock','a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX)
  s=json.loads(path.read_text()) if path.exists() else None
  if a.source not in {'human','qa'}: raise ValueError('source')
  if s and s.get('state_root')!=str(state_root): raise ValueError('state root mismatch')
  if s and s.get('version')!=4: raise ValueError('new r3 session required; learner history retained')
  if s and s.get('session_path')!=str(path): raise ValueError('session belongs to another path')
  if s and s['source']!=a.source: raise ValueError('source mismatch')
  learner=a.learner or (s or {}).get('learner')
  if not learner: raise ValueError('learner required')
  if s and learner!=s['learner']: raise ValueError('learner mismatch')
  registry=state_root/'learners'/ (hashlib.sha256((a.source+':'+learner).encode()).hexdigest()+'.json')
  history=json.loads(registry.read_text()) if registry.exists() else {'seen':[],'hinted':[]}
  def select_exam():
   if a.source=='qa':
    remaining=[c for c in s['qa_pool'] if c['case_id'] not in history['seen']]
    c=secrets.choice(remaining) if remaining else None
   else:
    descriptor=choose(human_descriptor_pool(),history)
    c=render(descriptor,human_components()) if descriptor else None
   if c:
    history['seen'].append(c['case_id'])
    history.setdefault('pairs',[]).append([c['before'],c['after']])
    history.setdefault('owners',{})[c['case_id']]=str(path)
    write(registry,history)
   return c
  def set_question(c):
   s.update(question_phase=s['phase'],case=c,token=secrets.token_hex(16),first_submission=None,assisted=False,assessment=None,evaluation=None,practice_comparison=None,assistance=[],post_submission_assistance=[],paused=False)
   if c is None: s['phase']='exhausted'
  def present_practice():
   index = practice_order(s)[s['step']]
   deferred = s.get('deferred_practice')
   if deferred and index == deferred['step']:
    set_question(deferred['case'])
    s['assisted'] = deferred['assisted']
    s['assistance'] = list(deferred['assistance'])
   else:
    set_question(practice(index))
  if not s:
   if a.command!='start': raise ValueError('start required')
   if a.source=='human' and (a.qa_bank or a.qa_case): raise ValueError('QA bank prohibited for human')
   pool=[]
   if a.source=='qa':
    bank=a.qa_bank or a.qa_case
    if not bank: raise ValueError('QA bank required')
    pool=json.loads(Path(bank).read_text()); pool=pool if isinstance(pool,list) else [pool]
    if len({c['case_id'] for c in pool})!=len(pool): raise ValueError('duplicate QA ids')
    for c in pool:
     if not c['request'].strip() or c['before'] not in c['allowed'] or c['before']==c['after']: raise ValueError('invalid QA case')
     if any(x not in cat for x in c['allowed']+[c['before'],c['after']]): raise ValueError('unknown QA skill')
   s=dict(version=4,state_root=str(state_root),session_path=str(path),session_id=secrets.token_hex(16),learner=learner,source=a.source,phase='practice',step=0,qa_pool=pool)
   set_question(practice(0))
  elif a.command in {'submit','hint','advance','assess','finish','new-exam','mark-read','defer-practice'}:
   if a.question_token!=s['token']: return dict(status='stale_question')
   if s['phase']=='exhausted': return view(s)
   if s['phase']=='exam' and history.get('owners',{}).get(s['case']['case_id'],str(path))!=str(path): raise ValueError('exam owner mismatch')
   if s['phase']=='ended' and a.command not in {'new-exam','assess','hint','mark-read'}: return view(s)
   if a.command=='submit' and not s['first_submission'] and (a.prediction or '').strip() and (a.reason or '').strip():
    prediction=PREDICTIONS.get(a.prediction.strip())
    if prediction is None: return dict(status='invalid_prediction',first_submission=None,question_token=s['token'])
    s['first_submission']=dict(prediction=prediction,raw_prediction=a.prediction,reason=a.reason,source=a.source,assisted=s['assisted'],assistance=list(s.get('assistance',[])))
    s['paused']=False
    write(path,s) # durable freeze BEFORE any grading or feedback
   elif a.command in {'hint','mark-read'}:
    event='hint' if a.command=='hint' else 'prior_read'
    if s['first_submission']:
     s.setdefault('post_submission_assistance',[]).append(event)
    else:
     s['assisted']=True
     s.setdefault('assistance',[]).append(event)
    if s['phase']=='exam' and s['case']['case_id'] not in history['hinted']:
     history['hinted'].append(s['case']['case_id']); write(registry,history)
   elif a.command=='finish':
    if s.get('question_phase')=='exam' and valid_submission(s['first_submission']):
     s['phase']='ended'; s['paused']=False
    else:
     s['paused']=True # retain pending question/phase/token, including submitted practice
   elif a.command=='new-exam':
    if not practice_complete(s) or s.get('question_phase')!='exam' or not valid_submission(s['first_submission']): return dict(status='prerequisites_required')
    if s['phase']!='ended': return dict(status='finish_required')
    s['last_result']=view(s)
    s.setdefault('completed',[]).append({k:s.get(k) for k in ['case','first_submission','assessment','evaluation','assisted','phase']})
    s['phase']='exam'; set_question(select_exam())
   elif a.command=='defer-practice':
    if (s['phase'] != 'practice' or s['step'] >= len(PRACTICE_IDS) - 1
        or s.get('deferred_practice') or s['first_submission'] is not None
        or 'prior_read' not in s.get('assistance', [])):
     return dict(status='defer_unavailable')
    s['deferred_practice'] = {key: s[key] for key in (
        'step', 'case', 'token', 'phase', 'first_submission', 'assisted',
        'assistance', 'post_submission_assistance', 'assessment', 'evaluation',
        'paused', 'practice_comparison')}
    present_practice()
   elif a.command=='advance':
    if not s['first_submission']: return dict(status='answer_required')
    if s['phase']=='exam': s['phase']='ended'
    else:
     s.setdefault('completed',[]).append({k:s.get(k) for k in ['case','first_submission','assessment','evaluation','assisted','phase']})
     s['step']+=1
     if s['step']<len(PRACTICE_IDS): present_practice()
     else:
      if not practice_complete(s): raise ValueError('ordered practice submissions required')
      s['phase']='exam'; set_question(select_exam())
   elif a.command=='assess':
    if not s['first_submission']: return dict(status='answer_required')
    review=json.loads(Path(a.assessment).read_text())
    if not isinstance(review,dict): raise ValueError('assessment object required')
    if review.get('reviewer')!='current-hermes' or review.get('status') not in {'met','unmet','needs_review'}: raise ValueError('assessment format')
    for key in ['before','after']:
     validate_evidence(review[key], s['first_submission']['reason'])
    verdicts=[review[k]['verdict'] for k in ['before','after']]
    expected='unmet' if 'unmet' in verdicts else 'needs_review' if 'needs_review' in verdicts else 'met'
    if review['status']!=expected: raise ValueError('inconsistent rubric')
    if not s.get('assessment'): s['assessment']=review
    if s['phase']=='exam': s['phase']='ended'
  write(path,s)
  if s['first_submission'] and not s.get('evaluation'):
   s['evaluation']=dict(engine='whet.evaluation.compare',scenario='baseline' if s.get('question_phase',s['phase'])=='practice' else 'synthetic',category=grade(s['case']))
   if s['case']['case_id']=='dev-seed-10-practice-copy':
    s['practice_comparison']=dict(copy=dict(category=grade(s['case']),engine='whet.evaluation.compare'),original_10=dict(category=grade(practice(1)),engine='whet.evaluation.compare',scenario='baseline'))
   write(path,s)
  out=view(s)
  if a.command in {'hint','mark-read'}:
   # Neutral hint deliberately omits verdict and case-specific feedback.
   out={k:v for k,v in out.items() if k not in {'category','prediction_correct','assessment','explanation_status','explanation_feedback','practice_comparison'}}
   out.update(status=('assisted' if out['assisted'] else 'submitted') if s['first_submission'] else 'waiting',hint='변경 전 선택과 변경 후 선택을 각각 허용 답 목록과 대조해 보세요.')
  return out
if __name__=='__main__':
 try: print(json.dumps(main(),ensure_ascii=False))
 except (ValueError,KeyError,OSError,TypeError,AttributeError,IndexError) as e:
  print(json.dumps({'status':'invalid_request','error_type':type(e).__name__})); sys.exit(2)
