"""Validate an agent's final polish packet. No text generation or external calls."""
import sys
sys.dont_write_bytecode=True
import argparse
import copy
import json
import re
from pathlib import Path
P=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(P/'tests'))
from check import check
RULE_IDS={f'R{i:02}' for i in range(1,33)}

if __package__:
    from .pins import default_ids, digest, inspect_pins
else:
    from pins import default_ids, digest, inspect_pins

def rebuild(packet):
    draft=packet['draft'];changes=packet['changes'];cursor=0;parts=[]
    for c in changes:
        p=c['position'];a,b=p['draft_start'],p['draft_end']
        if not (isinstance(a,int) and isinstance(b,int) and cursor<=a<=b<=len(draft)) or draft[a:b]!=c['before']:raise ValueError('invalid/nonmatching draft span')
        parts.append(draft[cursor:a]);parts.append(c['before'] if c.get('state')=='reverted' else c['after']);cursor=b
    parts.append(draft[cursor:]);return ''.join(parts)

def audit_log(packet, local, failures):
    """Validate the source log independently of the merits of its proposed edits."""
    if local:
        if packet.get('synthetic') is not False:
            failures.append('local packet must explicitly declare synthetic=false')
    elif packet.get('synthetic') is not True:
        failures.append('public QA packet must be synthetic')
    draft=packet['draft'];body=packet['body'];changes=packet['changes']
    if len(packet.get('highlights',[]))>3 or not set(packet.get('highlights',[]))<={c['id'] for c in changes}:failures.append('invalid highlight budget/ids')
    if not isinstance(draft,str) or not isinstance(body,str) or not isinstance(changes,list):raise ValueError('invalid packet types')
    if packet.get('mode')=='approved' and (body!=draft or changes):failures.append('approved good prose must remain unchanged')
    if len({c['id'] for c in changes})!=len(changes):failures.append('duplicate change id')
    if [c['id'] for c in changes]!=['C'+str(i+1) for i in range(len(changes))]:failures.append('change ids must be C1…Cn in source order')
    if rebuild(packet)!=body:failures.append('change log does not account for entire result')
    offset=0
    for c in changes:
        if not c['rule_ids'] or not set(c['rule_ids'])<=RULE_IDS or not c.get('reason'):failures.append('missing/invalid rule id or reason')
        if c.get('state','active') not in ('active','reverted'):failures.append('unknown change state')
        p=c['position'];text=c['before'] if c.get('state')=='reverted' else c['after']
        if p['result_start']!=p['draft_start']+offset or p['result_end']!=p['result_start']+len(text) or body[p['result_start']:p['result_end']]!=text:failures.append('invalid result position '+c['id'])
        offset+=len(text)-len(c['before'])
    reviews=packet['rule_review']
    if len(reviews)!=32 or {r['rule_id'] for r in reviews}!=RULE_IDS:failures.append('R01–R32 review required exactly once')
    active={c['id']:c for c in changes if c.get('state')!='reverted'}
    for r in reviews:
        if r['status'] not in ('applied','kept','not_applicable','reverted') or not r.get('reason'):failures.append('invalid rule review')
        expected={c['id'] for c in active.values() if r['rule_id'] in c['rule_ids']}
        if set(r.get('change_ids',[]))!=expected or bool(expected)!=(r['status']=='applied'):failures.append('rule review/change cross-reference '+r['rule_id'])
    if packet.get('body_sha256')!=digest(body):failures.append('stale result digest')
    for term in packet.get('protected_terms',[]):
        if term not in packet['facts']:failures.append('protected term missing from source')
    sample=packet.get('sample')
    if sample is None:
        if packet.get('voice_basis')!='genre_default' or packet.get('personal_voice_claim') is not False or '샘플 없음' not in packet.get('assumptions',''):failures.append('no sample: disclose genre default and no personal voice claim')
    else:
        if local:
            if sample.get('synthetic') is not False or sample.get('authorship')!='user':
                failures.append('local style sample must be supplied by its author')
        elif sample.get('synthetic') is not True or sample.get('authorship')!='user-synthetic':
            failures.append('only explicitly synthetic user sample permitted in public QA')
        if packet.get('voice_basis')!='sample_style_only' or packet.get('personal_voice_claim') is not False:failures.append('sample boundary must be style only')
        features=packet.get('style_features',{})
        if not set(features)<= {'vocabulary','rhythm','endings','register'} or not features:failures.append('invalid sample feature summary')
    if re.search(r'당신의\s*말투|개인\s*말투를\s*안|학습한\s*말투',packet.get('assumptions','')):failures.append('unsupported personal voice assertion')
    if packet.get('stage')!='final_polish':failures.append('polish belongs after fact/genre work')

def assess(packet, *, local=False):
    failures=[];unknown=[];preservation=None
    try:
        audit_log(packet, local, failures)
        if "pins" in packet:
            info = inspect_pins(packet)
            if any(p["status"] == "reselect" for p in info["pins"]):
                unknown.append("초안이 달라졌습니다. 고정 위치를 다시 지정하세요.")
            if any(c["id"] in info["conflicts"] and c.get("state") != "reverted" for c in packet["changes"]):
                unknown.append("고정 구절과 겹치는 변경이 있습니다. 원문 유지 또는 고정 해제를 선택하세요.")
        body = packet['body']
        for term in packet.get('protected_terms', []):
            if body.count(term)!=packet['facts'].count(term):failures.append('protected term changed/omitted: '+term)
        kwargs={k:packet[k] for k in ('limit','count_spaces','reported_count','omissions') if k in packet}
        preservation=check(packet['facts'],body,**kwargs)
        if preservation['exit']==1:
            if packet.get('constraint_status')=='unmet' and packet.get('constraint_notice') and preservation['failures']==['length exceeded']:
                unknown.append('length constraint unmet; facts retained, no successful result claimed')
            else:failures.append('preservation violation')
        elif preservation['exit']==2:unknown.append('preservation undecided')
    except (KeyError,TypeError,ValueError,IndexError,AttributeError) as e:unknown.append('invalid/unresolved packet: '+str(e))
    return {'exit':1 if failures else 2 if unknown else 0,'failures':list(dict.fromkeys(failures)),'unknown':unknown,'preservation':preservation}

def apply_choices(original, selected):
    """Rebuild a copy from draft spans. Callers validate the source log first."""
    packet = copy.deepcopy(original)
    offset = 0
    for change in packet["changes"]:
        if change["id"] not in selected:
            change["state"] = "reverted"
        elif change.get("state") == "reverted":
            change["state"] = "active"
        text = change["before"] if change.get("state") == "reverted" else change["after"]
        pos = change["position"]
        pos["result_start"] = pos["draft_start"] + offset
        pos["result_end"] = pos["result_start"] + len(text)
        offset += len(text) - len(change["before"])

    for review in packet["rule_review"]:
        active = [c for c in packet["changes"]
                  if c["id"] in selected and review["rule_id"] in c["rule_ids"]]
        if active:
            if review["status"] == "reverted":
                review["reason"] = " ".join(c["reason"] for c in active)
            review["status"] = "applied"
        elif review["change_ids"]:
            review["status"] = "reverted"
            review["reason"] = "작성자의 해당 변경 원복 요청. 원문 문장을 복원하고 보존 검사 재실행."
        review["change_ids"] = [c["id"] for c in active]

    if "selected_change_ids" in packet:
        packet["selected_change_ids"] = [c["id"] for c in packet["changes"] if c["id"] in selected]
    body = rebuild(packet)
    packet["body"] = body
    packet["body_sha256"] = digest(body)
    if isinstance(packet.get("count_spaces"), bool):
        packet["reported_count"] = len(body) if packet["count_spaces"] else len("".join(body.split()))
    return packet


VOICE_PATTERN = re.compile(r"(?<![가-힣])(?P<action>분류를|검토를|확인을|작성을|정리를|점검을|분석을)\s+진행(?P<ending>했습니다|하였습니다|합니다|했어요|했다|한다)(?![가-힣])")


def voice_notes(body):
    notes = []
    for match in VOICE_PATTERN.finditer(body):
        suggestion = match["action"][:-1] + match["ending"]
        notes.append({"start": match.start(), "end": match.end(), "phrase": match.group(),
                      "suggestion": suggestion,
                      "question": f"‘{suggestion}’처럼 줄여도 누가 한 일인지 그대로 드러나나요?"})
    return notes


def select_changes(packet, keep, *, local=False):
    failures = []
    try:
        audit_log(packet, local, failures)
        if packet.get("reported_count") is not None:
            body = packet["body"]
            size = len(body) if packet.get("count_spaces") else len("".join(body.split()))
            if (type(packet.get("count_spaces")) is not bool or
                    type(packet["reported_count"]) is not int or packet["reported_count"] != size):
                failures.append("incorrect source count or space convention")
        if failures:
            return {"exit": 1, "failures": failures, "unknown": []}
        ids = {c["id"] for c in packet["changes"]}
        if not isinstance(keep, list) or not all(isinstance(i, str) for i in keep):
            raise ValueError("expected a list of change IDs")
        selected = set(keep)
        if len(selected) != len(keep) or not selected <= ids:
            raise ValueError("unknown or duplicate change ID")
        pin_info = inspect_pins(packet) if "pins" in packet else {}
        if any(p["status"] == "reselect" for p in pin_info.get("pins", [])):
            return {"exit": 2, "unknown": ["초안이 달라졌습니다. 고정 위치를 다시 지정하세요."],
                    "failures": [], **pin_info}
        selected.difference_update(pin_info.get("conflicts", {}))
        candidate = apply_choices(packet, selected)
        result = assess(candidate, local=local)
        result["review_body"] = candidate["body"]
        result["voice_notes"] = voice_notes(candidate["body"])
        result.update(pin_info)
        result["choices"] = [
            {k: c[k] for k in ("id", "before", "after", "rule_ids", "reason")}
            | {"selected": c["id"] in selected} for c in candidate["changes"]
        ]
        if result["exit"] == 0:
            result["verified_body"] = candidate["body"]
        return result
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as error:
        return {"exit": 2, "unknown": [str(error)], "failures": failures}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('packet')
    parser.add_argument('--local', action='store_true', help='check a private author packet locally')
    parser.add_argument('--body-only', action='store_true', help='emit only the exact UTF-8 body when the packet passes')
    parser.add_argument('--keep', nargs='*', metavar='ID', help='use exactly these edits from the original packet; no IDs restores the draft')
    args = parser.parse_args()
    try:
        packet = json.loads(Path(args.packet).read_text(encoding='utf-8'))
        keep = args.keep
        if keep is None and isinstance(packet, dict) and "pins" in packet:
            keep = default_ids(packet)
        result = (assess(packet, local=args.local) if keep is None
                  else select_changes(packet, keep, local=args.local))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        result = {'exit': 2, 'unknown': [str(error)]}

    if not args.body_only:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif result['exit'] == 0:
        body = result['verified_body'] if 'verified_body' in result else packet['body']
        sys.stdout.buffer.write(body.encode('utf-8'))
    else:
        print('본문 출력을 보류했습니다. --body-only 없이 실행해 검사 기록을 확인하세요.', file=sys.stderr)
    return result['exit']
if __name__=='__main__':raise SystemExit(main())
