"""A small, versioned public projection of an already verified Whet comparison."""
import json
import re

from .catalog import InputError


def render(pairs, counts, reasons, priorities, measurement, score, synthetic):
    aliases = {}
    def alias(cid):
        # Keep only numeric fixture-style aliases. Never export user-defined names.
        if re.fullmatch(r'T[1-9][0-9]{0,5}', cid):
            return cid
        if cid not in aliases:
            aliases[cid] = f'C{len(aliases) + 1}'
        return aliases[cid]

    for pair in pairs:
        alias(pair.case_id)
    official = dict(verdict='보류' if reasons else '제안 가능', total=len(pairs),
                    before=counts['정답 유지']+counts['새 오답'], after=counts['정답 유지']+counts['고쳐짐'],
                    regressed=counts['새 오답'], forbidden=sum(q.forbidden for q in pairs), reasons=reasons,
                    cases=[dict(alias=alias(row['pair'].case_id), round=row['pair'].round_number,
                                regressed=row['regressed'], forbidden=row['forbidden']) for row in priorities])
    common = None
    if score is not None:
        common = dict(total=score.total, current=score.current, original=score.original,
                      excluded_current=score.excluded_current, excluded_root=score.excluded_root,
                      differences=[dict(alias=alias(d.case_id),round=d.round_number,reason=d.reason)
                                   for d in score.requests.differences])
    doc = dict(schema='whet.workshop.v1', source='synthetic' if synthetic else 'provided',
               official=official, common=common, measurement=dict(state=measurement['state'],
               changed=[k for k in ('model','version','settings') if measurement[k+'_changed']]))
    text = json.dumps(doc,ensure_ascii=False,indent=2)+'\n'
    if len(text.encode('utf-8')) > 256 * 1024:
        raise InputError('작업실 JSON 크기 한도 256 KiB 초과')
    return text
