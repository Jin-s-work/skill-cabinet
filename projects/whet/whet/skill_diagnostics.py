"""Display-only diagnostics from validated labels and paired selections."""
from .catalog import InputError

def render(target,catalog,source,pairs,verified=True):
    if target not in catalog:raise InputError('target · 등록된 대상 필요')
    lines=['',f'대상 진단 · {target} · 출처: 검증된 사용자 제공 기록']
    if not verified or 'metadata' not in source:
        return lines+['미산정 · 구형 기록의 검증 근거 부족']
    labels={r['case_id']:(set(r['allowed'].split('|')),set(r['forbidden'].split('|')) if r['forbidden'] else set()) for r in source['rows']}
    unique={}
    for q in pairs:
        key=(q.case_id,q.round_number)
        if key in unique and unique[key]!=q:raise InputError('진단 · 사례·회차 충돌')
        unique[key]=q
    pairs=list(unique.values())
    groups=[('대상 필수',lambda a,f:a=={target}),('복수 허용',lambda a,f:target in a and len(a)>1),('대상 불허',lambda a,f:target not in a),('NONE 전용',lambda a,f:a=={'NONE'}),('명시적 금지',lambda a,f:bool(f))]
    lines+=['NONE 전용·명시적 금지는 중복 보기이며 전체 분모에 합산하지 않음.']
    for name,predicate in groups:
        selected=[q for q in pairs if predicate(*labels[q.case_id])]
        n=len(selected)
        if not n:lines.append(name+' · 미산정 · 분모 0');continue
        def score(fn):return f'{sum(fn(q,q.before) for q in selected)}/{n} → {sum(fn(q,q.after) for q in selected)}/{n}'
        target_score=score(lambda q,s:s==target)
        if name=='복수 허용':metric='정답 '+score(lambda q,s:s in labels[q.case_id][0])+' · 대상 선택 '+target_score
        elif name=='명시적 금지':metric='금지 선택 '+score(lambda q,s:s in labels[q.case_id][1])
        elif name=='NONE 전용':metric='정답 '+score(lambda q,s:s=='NONE')
        else:metric=('대상 선택 ' if name=='대상 필수' else '대상 오선택 ')+target_score
        rounds=sorted({q.round_number for q in selected})
        lines.append(name+' · '+metric+f' · 고유 사례 {len({q.case_id for q in selected})} · '+ ' · '.join(f'{i}회차 분모 {sum(q.round_number==i for q in selected)}' for i in rounds))
        lines.extend(f'- {q.case_id} · {q.round_number}회차 · {q.before} → {q.after}' for q in selected)
    return lines
