"""Read-only, renderer-independent evidence for a directly verified parent.

Official within-change grading stays in evaluation; this view never changes gates.
Only changed label members are exposed, never the complete label table.
"""
import hashlib
from dataclasses import dataclass
from .catalog import InputError
from .request_versions import RequestMatch, match_requests
from .evaluation import Case, Pair, Row, classify


def label(row):
    return (frozenset(row['allowed'].split('|')),
            frozenset(row['forbidden'].split('|')) if row['forbidden'] else frozenset(),
            row['none_reason'] or None)


def inspect_ids(card, source, pairs):
    from .project_repeat import identifier_sensitive
    values = []
    for row in source['rows']:
        values += [row['case_id'], row['before'], row['after'], row.get('request_version', '')]
        values += row['allowed'].split('|') + row['forbidden'].split('|')
    for pair in pairs:
        values += [pair.case_id, pair.before, pair.after]
    if any(identifier_sensitive(v) for v in values):
        raise InputError('export · 부모/이번 전체 근거의 민감 식별자 거부')


def evidence(root, cfg, name, card, pairs, source, conditions):
    from . import project as p
    from .project_repeat import completed, lineage_evidence
    inspect_ids(card, source, pairs)
    state = conditions['measurement']['state']
    result = dict(state='first_change' if state == 'first_change' else 'unknown', rows=[],
                  request_identity='확인 불가 · 기록에 요청 본문 없음')
    if not conditions.get('from_change'):
        return result
    origin, lineage = lineage_evidence(p.change_dir(root, name), card)
    if lineage != 'parent':
        return result
    parent_path = p.change_dir(root, origin['from']) / 'card.json'
    def verify():
        if hashlib.sha256(parent_path.read_bytes()).hexdigest() != origin['parent_card_sha256']:
            raise InputError('export · 부모 손상 · 직접 부모 지문 불일치')
    verify()
    old, old_pairs, old_source, _ = completed(root, cfg, origin['from'])
    verify()
    inspect_ids(old, old_source, old_pairs)  # Includes removed and undisplayed rows.
    old_labels = {r['case_id']: label(r) for r in old_source['rows']}
    new_labels = {r['case_id']: label(r) for r in source['rows']}
    previous = {(q.case_id, q.round_number): q for q in old_pairs}
    current = {(q.case_id, q.round_number): q for q in pairs}
    match = match_requests(old_source, source, previous.keys() & current.keys())
    common = match.common
    scores = [0, 0]
    for key in common:
        a, b = previous[key], current[key]
        old_label, new_label = old_labels[key[0]], new_labels[key[0]]
        selection_changed = (a.before, a.after) != (b.before, b.after)
        label_changed = old_label != new_label
        kind = {(True, False): '선택만', (False, True): '라벨만',
                (True, True): '둘다', (False, False): '동일'}[selection_changed, label_changed]
        delta = dict(allowed_added=sorted(new_label[0]-old_label[0]),
                     allowed_removed=sorted(old_label[0]-new_label[0]),
                     forbidden_added=sorted(new_label[1]-old_label[1]),
                     forbidden_removed=sorted(old_label[1]-new_label[1]))
        result['rows'].append(dict(case_id=key[0], round=key[1], kind=kind,
                                  previous=dict(before=a.before, after=a.after),
                                  current=dict(before=b.before, after=b.after), delta=delta,
                                  verdict_previous=a.category, verdict_current=b.category, forbidden_current=b.forbidden,
                                  none_reason_previous=old_label[2], none_reason_current=new_label[2]))
        # Reuse the authoritative Python classifier on the current paired record.
        graded = classify(Case(*old_label), Row(*key, b.before), Row(*key, b.after))
        scores[0] += graded.category in ('정답 유지', '새 오답')
        scores[1] += graded.category in ('정답 유지', '고쳐짐')
    result.update(state='verified', common=len(common), request_match=match,
                  request_identity='기록된 버전과 사용 가능한 본문 지문으로 대조 · 요청 본문 미보관',
                  added=len(current.keys()-previous.keys()), removed=len(previous.keys()-current.keys()),
                  excluded_previous=len(previous)-len(common), excluded_current=len(current)-len(common),
                  reference_before=scores[0], reference_after=scores[1])
    return result


@dataclass
class ReferenceScores:
    total: int
    current: int
    original: int
    excluded_root: int
    excluded_current: int
    requests: RequestMatch
    # Only cases where the same selection changes correctness under the two keys.
    flips: list[tuple[Pair, bool]]


@dataclass(frozen=True)
class ScoreColumn:
    title: str
    members: str
    result: str
    explanation: str


def scoring_populations(pairs, counts, reasons, score):
    """Explain the official gate and first-key rescore using their actual membership."""
    if score is None or not (score.excluded_current or score.excluded_root):
        return None
    official_keys = [(q.case_id, q.round_number) for q in pairs]
    multiple_rounds = len({n for _, n in official_keys}) > 1

    def names(keys):
        labels = [f'{cid}({n}회차)' if multiple_rounds else cid for cid, n in keys[:5]]
        if len(keys) > 5:
            labels.append(f'외 {len(keys)-5}건')
        return ' · '.join(labels) or '해당 사례 없음'

    regressed = [(q.case_id, q.round_number) for q in pairs if q.category == '새 오답']
    if regressed:
        decision = names(regressed) + '에서 새 오답이 생겨 보류합니다.'
    elif reasons:
        decision = '보류 사유 · ' + ', '.join(reasons)
    else:
        decision = '이번 전체 사례가 제안 기준을 통과했습니다.'
    total = len(pairs)
    before = counts['정답 유지'] + counts['새 오답']
    after = counts['정답 유지'] + counts['고쳐짐']
    official = ScoreColumn(f'공식 판정 · 전체 {total}건', names(official_keys),
                           f'변경 전 {before}/{total} → 변경 후 {after}/{total}', decision)

    explanations = {
        '버전 동일·본문 변경': '최초 기록과 요청 내용이 달라졌습니다.',
        '버전 미기록·본문 변경': '최초 기록과 요청 내용이 달라졌습니다.',
        '요청 변경': '최초 기록과 요청 버전이 다릅니다.',
        '요청 버전 확인 불가': '요청 버전이 한쪽에만 있습니다.',
        '요청 본문 확인 불가': '요청 내용이 같은지 확인할 수 없습니다.',
    }
    excluded = {}
    for difference in score.requests.differences:
        why = explanations[difference.reason]
        excluded.setdefault(why, []).append((difference.case_id, difference.round_number))
    notes = [f'{names(keys)} 제외 · {why}' for why, keys in excluded.items()]
    added = score.excluded_current - len(score.requests.differences)
    removed = score.excluded_root - len(score.requests.differences)
    if added or removed:
        notes.append(f'한쪽에만 있는 사례·회차 제외 · 이번 {added}건, 최초 {removed}건.')
    result = f'이번 {score.current}/{score.total} · 최초 {score.original}/{score.total}' if score.total else '비교 불가'
    common = ScoreColumn(f'공통 점수 · {score.total}건', names(score.requests.common),
                         result, ' '.join(notes))
    return official, common


def root_score(root, cfg, name, card, pairs, source):
    """Grade the same current records against the current and verified first keys."""
    from . import project as p
    from .project_repeat import completed, lineage_evidence

    current_source = source
    ancestor_pairs = pairs
    seen = set()
    while True:
        if name in seen:
            raise InputError('export · 계보 루프 거부')
        seen.add(name)
        inspect_ids(card, source, ancestor_pairs)
        origin, state = lineage_evidence(p.change_dir(root, name), card)
        if state == 'unknown':
            return None
        if state == 'first_change':
            break
        name = origin['from']
        path = p.change_dir(root, name) / 'card.json'
        expected = origin['parent_card_sha256']
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise InputError('export · 조상 지문 불일치')
        card, ancestor_pairs, source, _ = completed(root, cfg, name)
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise InputError('export · 조상 지문 불일치')

    labels = {row['case_id']: Case(*label(row)) for row in source['rows']}
    root_keys = {(q.case_id, q.round_number) for q in ancestor_pairs}
    current_pairs = {(q.case_id, q.round_number): q for q in pairs}
    match = match_requests(source, current_source, root_keys & current_pairs.keys())
    common = [current_pairs[key] for key in match.common]
    current = original = 0
    flips = []
    for pair in common:
        key = (pair.case_id, pair.round_number)
        graded = classify(labels[pair.case_id], Row(*key, pair.before), Row(*key, pair.after))
        now_right = pair.category in ('고쳐짐', '정답 유지')
        was_right = graded.category in ('고쳐짐', '정답 유지')
        current += now_right
        original += was_right
        if now_right != was_right:
            flips.append((pair, now_right))
    return ReferenceScores(len(common), current, original, len(root_keys) - len(common),
                           len(pairs) - len(common), match, flips)


def changed_rows(data):
    # Surface a new wrong or forbidden choice first. Equal ranks retain case/round order.
    return sorted((r for r in data['rows'] if r['kind'] != '동일'),
                  key=lambda r: (r['verdict_current'] != '새 오답', not r['forbidden_current']))


def describe_change(row):
    a, b, delta = row['previous'], row['current'], row['delta']
    cid = row['case_id']
    if row['kind'] == '선택만' and a['before'] == b['before']:
        return f"{cid}의 변경 후 선택이 바뀌었습니다. {a['after']} → {b['after']} (허용 답 동일)"
    if (row['kind'] == '라벨만' and delta['allowed_added']
            and not any(delta[k] for k in ('allowed_removed', 'forbidden_added', 'forbidden_removed'))
            and row['none_reason_previous'] == row['none_reason_current']):
        return f"{cid}의 허용 답에 {', '.join(delta['allowed_added'])}가 추가됐습니다. 선택 기록은 그대로입니다."
    return summary(row)


def first_look(data, score):
    changed = changed_rows(data)
    parts = data['request_match'].notices('직전') if data['state'] == 'verified' else []
    if changed:
        parts.append(describe_change(changed[0]))
        if len(changed) > 1:
            parts.append(f'그 밖의 변경 {len(changed) - 1}건')
    if data['state'] == 'verified' and (data['removed'] or data['added']):
        parts.append(f"직전 대비 사례·회차 추가 {data['added']}건 · 제외 {data['removed']}건")
    if not parts:
        parts.append({'verified': '직전 대비 변화 없음 (선택·정답표)',
                      'first_change': '첫 변경 · 비교 대상 없음',
                      'unknown': '직전 기준 확인 불가'}[data['state']])

    if score is None:
        comparison = '최초 기준 확인 불가'
    elif not score.total:
        comparison = '비교 불가 · 공통 사례·회차 0건'
    else:
        comparison = f'이번 정답표 {score.current}/{score.total} · 최초 정답표 {score.original}/{score.total}'
    if score is not None and (score.excluded_root or score.excluded_current):
        comparison += f' · 제외 최초 {score.excluded_root}/이번 {score.excluded_current}'
    if score is not None:
        # The direct parent can carry the new version while the first still has the old one.
        for notice in score.requests.notices('최초'):
            comparison += ' · ' + notice
        if score.requests.legacy_count:
            comparison += f' · 버전 미기록 {score.requests.legacy_count}건은 ID·회차 기준'
        if score.requests.unobserved_count:
            comparison += f' · 본문 미확인 {score.requests.unobserved_count}건'
    return ['**' + ' · '.join(parts) + '**', '변경 후 정답 · ' + comparison]


def reference_details(score):
    if score is None:
        return [], []
    exclusions = score.requests.detail('최초')
    if not score.total:
        return [], exclusions
    gained = sum(right for _, right in score.flips)
    lost = len(score.flips) - gained
    top = [f'정답표에 따른 재분류 · 최초 오답 → 이번 정답 {gained}건 · 최초 정답 → 이번 오답 {lost}건']
    if not score.flips:
        return top, exclusions
    details = ['', '최초와 이번 정답표에서 채점이 달라진 변경 후 선택',
               '| 사례·회차 | 변경 후 선택 | 최초 정답표 | 이번 정답표 |',
               '| --- | --- | --- | --- |']
    for pair, right in score.flips:
        old, new = ('오답', '정답') if right else ('정답', '오답')
        details.append(f'| {pair.case_id} · {pair.round_number} | {pair.after} | {old} | {new} |')
    return top, details + exclusions


def summary(row):
    bits = [row['case_id']]
    a, b = row['previous'], row['current']
    if a == b:
        bits += ['선택 동일']
    else:
        for field, title in [('before', '변경 전 선택'), ('after', '변경 후 선택')]:
            if a[field] != b[field]: bits += [f'{title} {a[field]} → {b[field]}']
    delta = row['delta']
    for field, title in [('allowed', '허용 답'), ('forbidden', '금지 답')]:
        for action, verb in [('added', '추가'), ('removed', '삭제')]:
            values = delta[field+'_'+action]
            if values: bits += [f'{title}에 {", ".join(values)} {verb}']
    if row['none_reason_previous'] != row['none_reason_current']:
        bits += [f'NONE 사유(정답표 작성자 근거) {row["none_reason_previous"] or "없음"} → {row["none_reason_current"] or "없음"}']
    elif row['none_reason_current']:
        bits += ['NONE 사유(정답표 작성자 근거) '+row['none_reason_current']]
    if row['kind'] == '선택만': bits += ['허용 답 동일', '변경 후 선택만 바뀜' if a['before'] == b['before'] else '선택만 바뀜']
    if row['kind'] == '라벨만': bits += ['허용 답만 바뀜' if not delta['forbidden_added'] and not delta['forbidden_removed'] and row['none_reason_previous'] == row['none_reason_current'] else '라벨만 바뀜']
    return ' · '.join(bits)


def render(data):
    if data['state'] != 'verified':
        return ['직전 카드 대비 · '+ ('첫 변경 · 비교 대상 없음' if data['state'] == 'first_change' else '근거 부족 · 확인 불가')], []
    changed = changed_rows(data)
    counts = {kind: sum(r['kind'] == kind for r in data['rows']) for kind in ('선택만', '라벨만', '둘다', '동일')}
    top = ['직전 카드 대비 · '+ ' · '.join(f'{k} {v}건' for k,v in counts.items())]
    if changed:
        top.append(summary(changed[0]))
    score = f'{data["reference_before"]}/{data["common"]}→{data["reference_after"]}/{data["common"]}' if data['common'] else '산정 불가'
    top.append(f'참고 재채점 · 이번 before/after를 부모 정답표에 적용 · {score} · 공통 {data["common"]} · 제외 직전 {data["excluded_previous"]}/이번 {data["excluded_current"]} · 공식 판정에 사용하지 않음')
    detail = ['', '직전 카드 대비 상세 · 요청 동일성 '+data['request_identity'],
              '정답표는 추가·삭제된 구성원만 표시합니다. NONE 사유는 정답표 작성자의 근거입니다.',
              '| 사례·회차 | 분류 | 직전 before / after | 이번 before / after | 직전 판정 / 이번 판정 | 직전 정답표 삭제분 | 이번 정답표 추가분 | 직전 NONE 사유 / 이번 NONE 사유 |',
              '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for row in data['rows']:
        a,b = row['previous'],row['current']
        # Only label deltas are disclosed; unchanged label members stay private.
        def members(action):
            return '; '.join(title+': '+', '.join(row['delta'][field+'_'+action]) for field,title in [('allowed','허용'),('forbidden','금지')] if row['delta'][field+'_'+action]) or '없음'
        detail.append(f'| {row["case_id"]} · {row["round"]} | {row["kind"]} | {a["before"]} / {a["after"]} | {b["before"]} / {b["after"]} | {row["verdict_previous"]} / {row["verdict_current"]} | {members("removed")} | {members("added")} | {row["none_reason_previous"] or "없음"} / {row["none_reason_current"] or "없음"} |')
    return top, detail + data['request_match'].detail('직전')
