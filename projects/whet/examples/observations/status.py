"""Read-only, conservative local self-report counters. No collection or contact."""
import argparse,json
from pathlib import Path
from datetime import datetime,timedelta

FIRST_KINDS={'external_team','replay','internal','facilitator_requested',None}
REUSE_KINDS={'voluntary_other_change','replay','internal','facilitator_requested',None}
STOP_REASONS={'setup','input_error','time','declined','other','unknown'}
def date(value):
 try:
  d=datetime.fromisoformat(value)
  return d if d.tzinfo is not None else None
 except (ValueError,TypeError):return None

def summarize(directory):
 rows=[json.loads((directory/f'team-{n:02}.json').read_text()) for n in range(1,4)]
 if [r['team_alias'] for r in rows]!=[f'team-{n:02}' for n in range(1,4)]:raise ValueError('stable team aliases required')
 counts=dict(planned=3,recruited=0,not_recruited=0,started=0,completed=0,interrupted=0,no_response=0,observing=0,incomplete_time=0,incomplete_record=0,interrupted_with_evidence=0,unassisted_within_30_minutes=0,decision_changed=0,opportunity_yes=0,opportunity_no=0,opportunity_unknown=0,opportunity_claimed_yes=0,reuse_observing=0,reuse_closed=0,reuse_closed_unverified=0,voluntary_reuse_within_30_days=0,public_compare_completed=0,a10_live_eval_completed=0)
 exclusions={phase:{k:0 for k in ('replay','internal','facilitator_requested','unknown')} for phase in ('first_use','reuse')}
 reasons={k:0 for k in sorted(STOP_REASONS)};issues=[];teams=[];matured=0
 for r in rows:
  recruitment=r['recruitment']
  if recruitment not in ('not_recruited','recruited'):raise ValueError('recruitment enum')
  counts[recruitment]+=1;first=r['first_use'];reuse=r['reuse'];alias=r['team_alias']
  if recruitment=='not_recruited':
   if first.get('outcome') or first.get('started_at') or first.get('finished_at'):issues.append(dict(team=alias,field='recruitment',code='unrecruited_responses_ignored'))
   counts['opportunity_unknown']+=1;teams.append(dict(team=alias,state='not_recruited'));continue
  outcome=first['outcome'];measurement=first['measurement'];kind=first.get('activity_kind')
  if outcome not in (None,'completed','interrupted','no_response','observing') or measurement not in (None,'public_compare','a10_live_eval') or kind not in FIRST_KINDS:raise ValueError('first use enum')
  if kind!='external_team':exclusions['first_use'][kind if kind else 'unknown']+=1
  started=date(first.get('started_at'));finished=date(first.get('finished_at'));valid_time=started is not None and finished is not None and finished>=started
  external=kind=='external_team'
  if started and external:counts['started']+=1
  if outcome in ('interrupted','no_response','observing') and kind in (None,'external_team'):counts[outcome]+=1
  if outcome=='interrupted' and kind in (None,'external_team'):
   reason=first.get('stop_reason_code') or 'unknown'
   if reason not in STOP_REASONS:raise ValueError('stop reason enum')
   reasons[reason]+=1
   if first.get('stop_evidence_case_ids') or first.get('stop_evidence_note'):counts['interrupted_with_evidence']+=1
  if outcome=='completed' and external and not valid_time:
   counts['incomplete_time']+=1;issues.append(dict(team=alias,field='first_use.started_at/finished_at',code='missing_invalid_or_reversed_time'))
  eligible=external and outcome=='completed' and valid_time and measurement in ('public_compare','a10_live_eval') and bool(first.get('change_id'))
  if external and outcome=='completed' and valid_time and not eligible:
   counts['incomplete_record']+=1;issues.append(dict(team=alias,field='first_use.measurement/change_id',code='incomplete_first_record'))
  if eligible:
   counts['completed']+=1;counts[measurement+'_completed']+=1
   if (finished-started).total_seconds()<=1800 and first['help_received'] is False:counts['unassisted_within_30_minutes']+=1
  decision=r['decision'];intents={'advance','revise','hold'}
  if eligible and decision.get('confirmed') is True and decision.get('initial_intent') in intents and decision.get('after_card') in intents and decision['initial_intent']!=decision['after_card'] and decision.get('evidence_case_ids'):counts['decision_changed']+=1
  reuse_kind=reuse.get('activity_kind');opportunity=reuse['opportunity'];window=reuse['window_state']
  if reuse_kind not in REUSE_KINDS or (opportunity is not None and type(opportunity) is not bool) or window not in (None,'observing','closed'):raise ValueError('reuse enum')
  if reuse_kind!='voluntary_other_change':exclusions['reuse'][reuse_kind if reuse_kind else 'unknown']+=1
  opportunity_at=date(reuse.get('opportunity_at'));observed_until=date(reuse.get('observed_until_at'));reused_at=date(reuse.get('reused_at'))
  within=lambda d:eligible and d is not None and timedelta(0)<=d-finished<=timedelta(days=30)
  matured_window=eligible and window=='closed' and observed_until is not None and observed_until-finished>=timedelta(days=30)
  if matured_window:matured+=1
  if eligible and window=='observing':counts['reuse_observing']+=1
  if eligible and window=='closed':counts['reuse_closed' if matured_window else 'reuse_closed_unverified']+=1
  if eligible and opportunity is True:counts['opportunity_claimed_yes']+=1
  valid_opportunity=eligible and opportunity is True and within(opportunity_at) and (observed_until is None or opportunity_at<=observed_until)
  if valid_opportunity:counts['opportunity_yes']+=1
  elif eligible and opportunity is False and matured_window:counts['opportunity_no']+=1
  else:counts['opportunity_unknown']+=1
  if eligible and opportunity is True and not within(opportunity_at):issues.append(dict(team=alias,field='reuse.opportunity_at',code='missing_or_outside_30_days'))
  if valid_opportunity and reuse_kind=='voluntary_other_change' and reuse.get('voluntary') is True and reuse.get('second_change_id') and reuse['second_change_id']!=first['change_id'] and within(reused_at) and reused_at>=opportunity_at and (observed_until is None or reused_at<=observed_until):counts['voluntary_reuse_within_30_days']+=1
  state='completed' if eligible else ('excluded_'+kind if kind in ('replay','internal','facilitator_requested') else ('incomplete' if external else 'excluded_unknown') if outcome=='completed' else (outcome or 'unanswered'))
  teams.append(dict(team=alias,state=state))
 return dict(source='local self-report; no external verification',status='미모집' if counts['not_recruited']==3 else '관찰 기록',counts=counts,excluded_activities=exclusions,stop_reasons=reasons,issues=issues,teams=teams,targets=dict(first_card='2/3 teams within 30 minutes without help',decision='at least 1/3 teams changed actual decision',reuse='at least 1/3 teams voluntarily reused for another change within 30 days'),denominators=dict(first_card=3,decision=3,reuse_all_teams=3,first_card_completed=counts['completed'],reuse_observed_30_days=matured,reuse_with_opportunity=counts['opportunity_yes']),actual_external_evidence='미확보')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--dir',type=Path,default=Path(__file__).resolve().parent);a=p.parse_args()
 try:print(json.dumps(summarize(a.dir),ensure_ascii=False,indent=2))
 except (ValueError,KeyError,TypeError,OSError):p.exit(2,'관찰 양식의 상태/시각/필드를 확인하세요. 원문은 출력하지 않습니다.\n')
