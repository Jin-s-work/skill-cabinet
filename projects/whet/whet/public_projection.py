from .execution import digest
"""S6 sharing allowlist. Internal evidence is never copied wholesale."""
def aliases(keys,prefix):
 keys=list(dict.fromkeys(keys));p=prefix
 while any(f'{p}{i+1}' in keys for i in range(len(keys))):p='public'+p
 return {k:f'{p}{i+1}' for i,k in enumerate(keys)}
def experiment(e,source_sha):
 val=aliases([p['case_id'] for p in e['observations']['pairs']],'EXP-V');dev=aliases([d['case_id'] for d in e['diagnostics']],'EXP-D')
 c=e['candidate'];identity=e['provenance']['identity']
 return dict(source=e['source'],experiment_id='EXP',split_counts={k:e.get('split_counts',{}).get(k) for k in ('dev','validation')},candidate={k:c[k] for k in ('target','original_sha256','candidate_sha256','diff')},
  diagnostics=[dict(kind=d['kind'],alias=dev[d['case_id']]) for d in e['diagnostics']],
  hypothesis=dict(text=e['hypothesis']['text'],kind=e['hypothesis']['kind'],failure_case_ids=[dev[k] for k in e['hypothesis']['failure_case_ids']]),
  configuration={**{k:e['configuration'][k] for k in ('provider','model','model_version','price_date')},'selection_settings_sha256':digest(e['configuration']['selection_settings'])},cost={k:e['cost'][k] for k in ('proposal_estimate_usd','validation_usd','unknown_reserved_usd','status') if k in e['cost']},publication={k:e['publication'][k] for k in ('draft_pr_allowed','eligible_for_pr_review','pr_eligible','preview_available','publication_authorized','publish_approval','waiting_reasons') if k in e['publication']},usage=e.get('usage',[]),
  provenance=dict(source_sha256=source_sha,identity_fingerprints={k:identity[k] for k in ('config','dev','freeze','approval','proposal_source','stage1_plan')}),
  observations=dict(exit=e['observations']['exit'],reasons=e['observations']['reasons'],rounds=e['observations']['rounds'],pairs=e.get('recomputed',{}).get('cases',[])),
  official=e.get('recomputed',{}).get('official'),replay=dict(state='unavailable',reason='export-bound private index not yet generated',command=None))
def impact(e):
 a=aliases(e['original_labels'],'IMP-R')
 result={k:e[k] for k in ('decision','reasons','catalog_before','catalog_after','labels_hash','source','target','catalog_hash','input_fingerprint','scope_fingerprint','policy')}
 for k in ('unique_loss','related','new_wrong','forbidden'):result[k]=[a[v] for v in e.get(k,[])]
 result['preview']=[dict(alias=a[r['case_id']],allowed=r['allowed'],remaining=r['remaining'],kind=r['kind'])for r in e.get('preview',[])]
 result['original_labels']={a[k]:{field:v[field] for field in ('allowed','forbidden','none_reason') if field in v} for k,v in e['original_labels'].items()}
 result.update({k:e[k] for k in ('before_file_hash','after_file_hash','before_correct','after_correct','description_strict') if k in e})
 if 'settings' in e:result['settings_sha256']=digest(e['settings'])
 result['pairs']=[{**{k:p[k] for k in ('category','before','after')},'alias':a[p['case_id']]} for p in e.get('pairs',[])]
 return result,a

def history(rows):
 result=[]
 for i,h in enumerate(rows):
  s=h['state'];r=s.get('receipt')
  result.append(dict(state=dict(generation=s['generation'],approval=bool(s.get('approval')),receipt=dict(id='receipt-1',target=r['target']) if r else None),active_choices=h['active_choices'],impact=dict(rolled_back_receipt='receipt-1' if h['impact'].get('rolled_back_receipt') else None)))
 return result
