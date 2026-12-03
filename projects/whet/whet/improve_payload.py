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
