"""Additional observations over authoritative recorded comparisons; no causal inference."""
import json
from dataclasses import replace
import sys
import hashlib
import unicodedata
from . import recorded, coverage, skill_diagnostics
from .catalog import InputError, read_catalog
from .evaluation import NONE, compare, gate_reasons, RunStopped


def report(cases, pairs, rows, relations, target, catalog, *, allow_unrelated=False):
    by_id = {r['case_id']: r for r in rows}
    families = {}
    requests = set()
    for r in rows:
        if not isinstance(r.get('family'), str) or not r['family'].strip():
            raise InputError('family 필요')
        if r['family'] != r['family'].strip() or any(c.isspace() for c in r['family']):
            raise InputError('family 공백 금지')
        request = r.get('request')
        if not isinstance(request, str) or not request.strip():
            raise InputError('request 필요')
        normalized = ' '.join(unicodedata.normalize('NFKC', request).split())
        if normalized in requests: raise InputError('중복 request')
        requests.add(normalized)
        if r.get('split') not in ('dev', 'validation'):
            raise InputError('split dev/validation 필요')
        families.setdefault(r['family'], []).append(r['case_id'])
    for ids in families.values():
        if len({by_id[c]['split'] for c in ids}) != 1:
            raise InputError('family 개발/검증 분리 위반')
    recorded.fields(relations, ('schema_version', 'relations'), 'relations')
    if type(relations['schema_version']) is not int or relations['schema_version'] != 1 or not isinstance(relations['relations'], list) or (not relations['relations'] and not allow_unrelated):
        raise InputError('relations v1 배열 필요')
    seen = set()
    for rel in relations['relations']:
        recorded.fields(rel, ('kind', 'left', 'right'), 'relation')
        kind, left, right = rel['kind'], rel['left'], rel['right']
        if kind not in ('invariance', 'direction') or not isinstance(left,str) or not isinstance(right,str) or left not in cases or right not in cases or left == right:
            raise InputError('relation 종류/사례 오류')
        key = tuple(sorted((left, right)))
        if key in seen: raise InputError('relation 중복')
        seen.add(key)
        if by_id[left]['family'] != by_id[right]['family']: raise InputError('동일 family 관계 필요')
        if kind == 'direction' and cases[left].allowed & cases[right].allowed:
            raise InputError('direction 기대 허용 집합은 서로소 필요')
        if (cases[left] == cases[right]) != (kind == 'invariance'):
            raise InputError('관계와 기대 라벨 불일치')
    aliases = {cid: 'C-' + hashlib.sha256(cid.encode()).hexdigest()[:16] for cid in cases}
    if len(set(aliases.values())) != len(aliases): raise InputError('alias 충돌')
    def keys(qs):
        return [dict(case=aliases[q.case_id], round=q.round_number) for q in qs]
    def metric(pop, pred):
        hits = [q for q in pop if pred(q)]
        return dict(numerator=len(hits), denominator=len(pop), rate=len(hits)/len(pop) if pop else None,
                    cases=keys(hits), population=keys(pop))
    observations = []
    for q in pairs:
        c = cases[q.case_id]
        observations.append(dict(case=aliases[q.case_id], round=q.round_number, family=by_id[q.case_id]['family'],
            allowed=sorted(c.allowed), forbidden=sorted(c.forbidden), before=q.before, after=q.after,
            before_allowed=q.before in c.allowed, after_allowed=q.after in c.allowed,
            category=q.category, forbidden_selected=q.forbidden, label_none_reason=c.none_reason,
            actual_none_before=q.before == NONE, actual_none_after=q.after == NONE))
    metrics = {}
    for side in ('before', 'after'):
        metrics[side] = dict(
            required_missing=metric([q for q in pairs if cases[q.case_id].allowed == {target}], lambda q:getattr(q,side)!=target),
            disallowed_selection=metric([q for q in pairs if target not in cases[q.case_id].allowed],lambda q:getattr(q,side)==target),
            forbidden_selection_all_observations=metric(pairs,lambda q:getattr(q,side) in cases[q.case_id].forbidden),
            forbidden_selection_explicitly_forbidden_observations=metric([q for q in pairs if cases[q.case_id].forbidden],lambda q:getattr(q,side) in cases[q.case_id].forbidden))
    metrics.update(fixed=metric(pairs,lambda q:q.category=='고쳐짐'),new_wrong=metric(pairs,lambda q:q.category=='새 오답'),
        forbidden_new_overlap=metric(pairs,lambda q:q.forbidden and q.category=='새 오답'),
        neighbor_damage=metric([q for q in pairs if target not in cases[q.case_id].allowed and q.before in cases[q.case_id].allowed],lambda q:q.category=='새 오답'))
    index={(q.case_id,q.round_number):q for q in pairs}
    tests=[]
    rounds=sorted({q.round_number for q in pairs})
    for rel in relations['relations']:
        for n in rounds:
            a,b=(index[(rel[k],n)] for k in ('left','right'))
            tests.append(dict(kind=rel['kind'],left=aliases[a.case_id],right=aliases[b.case_id],round=n,
                before_pass=a.before in cases[a.case_id].allowed and b.before in cases[b.case_id].allowed and (rel['kind'] != 'direction' or a.before != b.before),
                after_pass=a.after in cases[a.case_id].allowed and b.after in cases[b.case_id].allowed and (rel['kind'] != 'direction' or a.after != b.after)))
    source=dict(metadata={},rows=[dict(case_id=aliases[k],allowed='|'.join(c.allowed),forbidden='|'.join(c.forbidden)) for k,c in cases.items()])
    relation_summary = {}
    for kind in ('invariance', 'direction'):
        population = [t for t in tests if t['kind'] == kind]
        relation_summary[kind] = {}
        for side in ('before', 'after'):
            numerator = sum(t[side + '_pass'] for t in population)
            denominator = len(population)
            relation_summary[kind][side] = dict(numerator=numerator, denominator=denominator,
                population=[dict(left=t['left'],right=t['right'],round=t['round']) for t in population],
                cases=[dict(left=t['left'],right=t['right'],round=t['round']) for t in population if t[side+'_pass']],
                rate=numerator / denominator if denominator else None)
    reasons=gate_reasons(pairs)
    return dict(schema_version=1,source='synthetic/user-provided recorded selections',official=dict(exit_code=int(bool(reasons)),reasons=reasons),
        unique_cases=len(cases),complete_families=len(families),family_rounds=len(families)*len(rounds),rounds=rounds,
        paired_observations=len(pairs),coverage=coverage.report(cases,catalog),metrics=metrics,observations=observations,
        relations=tests,relation_summary=relation_summary,hypotheses=[],target_diagnostics=skill_diagnostics.render(target,catalog,source,[replace(q,case_id=aliases[q.case_id]) for q in pairs]))


def execute(args):
    try:
        if args.rounds < 1: raise InputError('양의 회차 필요')
        catalog=read_catalog(args.skills)
        if args.target not in catalog: raise InputError('등록된 대상 필요')
        choices=set(catalog)|{NONE}
        cases=recorded.read_labels(args.cases,choices)
        rows=[recorded.load(line,'cases') for line in recorded.read(args.cases).splitlines()]
        a,b=recorded.run(args.before,choices),recorded.run(args.after,choices)
        if not recorded.config_equal(a.config,b.config): raise InputError('설정 불일치')
        pairs=compare(cases,tuple(range(1,args.rounds+1)),a,b,choices)
        result=report(cases,pairs,rows,recorded.load(recorded.read(args.relations),'relations'),args.target,catalog)
    except (InputError,RunStopped) as exc:
        code=exc.code if isinstance(exc,RunStopped) else 2
        print(json.dumps(dict(error=str(exc),exit_code=code),ensure_ascii=False),file=sys.stderr)
        return code
    if args.json: print(json.dumps(result,ensure_ascii=False))
    else:
        from .cli import show_card
        show_card(pairs,show_kept_changes=True,source='고정 기록 행동 테스트')
        print('관측 · 고유 사례',result['unique_cases'],'완결 family',result['complete_families'],'회차',result['rounds'])
        # Both public formats expose exactly the same evidence object.
        print('행동 근거 JSON · '+json.dumps(result,ensure_ascii=False))
    return result['official']['exit_code']
