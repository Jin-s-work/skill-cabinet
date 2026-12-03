"""Formal review, data lock, candidate pin, A/A and administrator-open contracts."""
from pathlib import Path
from .review import assess, identity, label
from .evaluation import parse_case
from .eval_stage2 import read, digest, regular, dataset_keys, check_data, sha


def read_rows(path):
    from .improve_live import strict_json
    return [strict_json(line) for line in regular(path).read_bytes().splitlines() if line.strip()]


def descriptor(rows):
    return dict(count=len(rows),data_hash=digest(rows),keys=dataset_keys(rows),
                ids=[r['case_id'] for r in rows],families=sorted({r['family'] for r in rows}))


def review_before_open(bundle,catalog,source,project=None):
    """Review only development data and the sealed descriptor, never the sealed file."""
    dev=read_rows(bundle['dev']); sample=read_rows(bundle['review_cases'])
    a=read(bundle['review_a']); b=read(bundle['review_b']); approval=read(bundle['lock_approval'])
    if project is not None:
        from .project import context
        _,cfg,snapshot=context(project)
        if catalog!=snapshot: raise ValueError('project catalog mismatch')
        for form in (a,b):
            if form.get('project_id')!=cfg['project_id'] or form.get('catalog_fingerprint')!=cfg['catalog_fingerprint']:
                raise ValueError('review project/catalog binding mismatch')
    sealed=read(bundle['sealed_descriptor'])
    check_data(dev,48,catalog); check_data(sample,12,catalog)
    if any(r['split']!='dev' for r in dev): raise ValueError('development split mismatch')
    for r in dev: parse_case(r,set(catalog)|{'NONE'})
    if len({r['case_id'] for r in sample})!=12: raise ValueError('A9 sample IDs')
    people=[]; labels=[]
    for form in (a,b):
        if form.get('human_attested') is not True or form.get('independent') is not True: raise ValueError('independent responses required')
        people.append(identity(form['reviewer']))
        if len(form['labels'])!=12 or {r['case_id'] for r in form['labels']}!={r['case_id'] for r in sample}: raise ValueError('independent response keys')
        labels.append({r['case_id']:label(r,catalog) for r in form['labels']})
    if people[0]==people[1]: raise ValueError('reviewers must differ')
    ids=[r['case_id'] for r in sample]
    matches=sum(labels[0][k]==labels[1][k] for k in ids)
    forbidden=sum(labels[0][k][1]!=labels[1][k][1] for k in ids)
    if matches<10 or forbidden: raise ValueError('A9 initial agreement/forbidden gate')
    if approval.get('approved') is not True: raise ValueError('human data lock approval missing')
    differences={k for k in ids if labels[0][k]!=labels[1][k]}
    resolutions=approval.get('resolutions',[])
    if len(resolutions)!=len(differences) or {r['case_id'] for r in resolutions}!=differences: raise ValueError('adjudication coverage')
    final=dict(labels[0])
    for r in resolutions:
        if not isinstance(r.get('reason'),str) or not r['reason'].strip() or len(r.get('approved_by',[]))!=2 or {identity(v) for v in r['approved_by']}!=set(people): raise ValueError('adjudication approval')
        final[r['case_id']]=label(r,catalog)
    byid={r['case_id']:r for r in dev}
    for case in sample:
        d=byid[case['case_id']]
        if any(d.get(k)!=v for k,v in case.items() if k not in ('allowed','forbidden','none_reason')) or label(d,catalog)!=final[case['case_id']]: raise ValueError('review/sample/development linkage')
    if sealed['count']!=48 or len(sealed['ids'])!=48 or len(set(sealed['ids']))!=48: raise ValueError('sealed descriptor 48 cases required')
    if set(sealed['ids']) & set(byid) or set(sealed['families']) & {r['family'] for r in dev}: raise ValueError('formal split overlap')
    roles=bundle['roles']
    names=[identity(roles[k]) for k in ('data_preparer','experimenter','lock_approver','administrator')]
    if len(set(names+people))!=6 or identity(approval['approver'])!=names[2]: raise ValueError('review/lock/admin role separation')
    if source=='live':
        import re
        if bundle.get('kind')!='FORMAL' or any(re.search('synthetic|test|mock|fixture|demo',n,re.I) for n in names+people): raise ValueError('simulation review cannot authorize LIVE')
    lock_binding=dict(dev_hash=digest(dev),sealed_descriptor_hash=digest(sealed),review_cases_hash=digest(sample),review_a_hash=digest(a),review_b_hash=digest(b),roles=roles)
    if approval.get('binding')!=lock_binding: raise ValueError('lock input fingerprints changed')
    return dict(dev=dev,sample=sample,a=a,b=b,approval=approval,sealed=sealed,
                binding=lock_binding,initial_agreement=matches,forbidden_disagreements=forbidden)


def open_after_aa(bundle,review,catalog):
    """This is the only function allowed to read the sealed request file."""
    import hashlib
    from .improve_live import strict_json
    raw=regular(bundle['sealed']).read_bytes()
    rows=[strict_json(line) for line in raw.splitlines() if line.strip()]
    check_data(rows,48,catalog)
    if descriptor(rows)!=review['sealed']: raise ValueError('sealed bytes/IDs/families differ from lock')
    result=assess(review['sample'],review['a'],review['b'],review['dev'],rows,review['approval'],catalog)
    if result['state']!='ready_for_manual_lock': raise ValueError('existing review check refused opened data')
    return rows,result,hashlib.sha256(raw).hexdigest()
