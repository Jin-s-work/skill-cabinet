"""Pure offline projection for the paid analysis boundary; never sends or reads keys."""
from .improve_contracts import proposal_schema

def analysis_payload(target, failures, catalog):
 if target not in catalog or not failures:raise ValueError('related failures required')
 projected=[];ids=set();related={target}
 for raw in failures:
  row={k:raw[k] for k in ('case_id','request','actual','expected','forbidden')}
  if row['case_id'] in ids or not isinstance(row['request'],str):raise ValueError('invalid failure')
  ids.add(row['case_id'])
  choices=set(row['expected'])|set(row['forbidden'])|{row['actual']}
  if not choices<=set(catalog)|{'NONE'} or (target not in row['expected'] and row['actual']!=target):raise ValueError('unrelated failure')
  if row['actual'] in row['expected'] and row['actual'] not in row['forbidden']:raise ValueError('not a failure')
  related.update(choices-{'NONE'});projected.append(row)
 return dict(target_skill=target,failures=projected,catalog={k:catalog[k] for k in sorted(related)},contract=proposal_schema(target,projected))


def provider_payload(role, payload):
 """Project at the last provider boundary, independent of caller metadata."""
 if role == 'generate':
  return analysis_payload(payload['target_skill'], payload['failures'], payload['catalog'])
 if role != 'select': raise ValueError('unsupported provider role')
 from .improve_contracts import SELECTOR_RULE
 if not isinstance(payload.get('request'), str) or not payload['request'].strip():
  raise ValueError('selector request required')
 catalog=payload.get('catalog')
 if not isinstance(catalog,dict) or not catalog or any(not isinstance(k,str) or not isinstance(v,str) for k,v in catalog.items()):
  raise ValueError('selector catalog required')
 return dict(request=payload['request'],catalog=dict(catalog),none_rule=SELECTOR_RULE)


def diagnose(target, rows, observations):
 """Selection observations and handler outcomes are separate facts."""
 by_id={r['case_id']:r for r in rows}; result=[]; seen=set()
 for ob in observations:
  cid=ob['case_id']
  if cid not in by_id or cid in seen: raise ValueError('unknown/duplicate development observation')
  seen.add(cid);r=by_id[cid];selected=ob.get('selection')
  if not r.get('allowed') or 'forbidden' not in r:
   kind='label_required'
  elif ob.get('status','ok')!='ok' or selected is None:
   kind='selection_incomplete'
  elif selected in r['allowed'] and selected not in r['forbidden']:
   kind='handler_investigation' if ob.get('execution_status') in ('error','timeout','failed') else 'correct'
  elif selected==target and target not in r['allowed']:
   kind='takeover'
  elif r['allowed']==[target]: kind='required_missing'
  elif target in r['allowed']:kind='allowed_target_missed'
  else:kind='unrelated_selection_failure'
  result.append(dict(case_id=cid,kind=kind,actual=selected))
 if seen!=set(by_id): raise ValueError('development observations incomplete')
 return result
