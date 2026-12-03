"""Validate an agent's final polish packet. No text generation or external calls."""
import sys
sys.dont_write_bytecode=True
import argparse
import hashlib
import json
import re
from pathlib import Path
P=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(P/'tests'))
from check import check
RULE_IDS={f'R{i:02}' for i in range(1,33)}

def digest(text):return hashlib.sha256(text.encode('utf-8')).hexdigest()
def rebuild(packet):
    draft=packet['draft'];changes=packet['changes'];cursor=0;parts=[]
    for c in changes:
        p=c['position'];a,b=p['draft_start'],p['draft_end']
        if not (isinstance(a,int) and isinstance(b,int) and cursor<=a<=b<=len(draft)) or draft[a:b]!=c['before']:raise ValueError('invalid/nonmatching draft span')
        parts.append(draft[cursor:a]);parts.append(c['before'] if c.get('state')=='reverted' else c['after']);cursor=b
    parts.append(draft[cursor:]);return ''.join(parts)

def assess(packet, *, local=False):
    failures=[];unknown=[];preservation=None
    try:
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
            if body.count(term)!=packet['facts'].count(term):failures.append('protected term changed/omitted: '+term)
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
        kwargs={k:packet[k] for k in ('limit','count_spaces','reported_count','omissions') if k in packet}
        preservation=check(packet['facts'],body,**kwargs)
        if preservation['exit']==1:
            if packet.get('constraint_status')=='unmet' and packet.get('constraint_notice') and preservation['failures']==['length exceeded']:
                unknown.append('length constraint unmet; facts retained, no successful result claimed')
            else:failures.append('preservation violation')
        elif preservation['exit']==2:unknown.append('preservation undecided')
    except (KeyError,TypeError,ValueError,IndexError,AttributeError) as e:unknown.append('invalid/unresolved packet: '+str(e))
    return {'exit':1 if failures else 2 if unknown else 0,'failures':list(dict.fromkeys(failures)),'unknown':unknown,'preservation':preservation}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('packet')
    parser.add_argument('--local', action='store_true', help='check a private author packet locally')
    parser.add_argument('--body-only', action='store_true', help='emit only the exact UTF-8 body when the packet passes')
    args = parser.parse_args()
    try:
        packet = json.loads(Path(args.packet).read_text(encoding='utf-8'))
        result = assess(packet, local=args.local)
    except (OSError, ValueError) as error:
        result = {'exit': 2, 'unknown': [str(error)]}

    if not args.body_only:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif result['exit'] == 0:
        sys.stdout.buffer.write(packet['body'].encode('utf-8'))
    else:
        print('본문 출력을 보류했습니다. --body-only 없이 실행해 검사 기록을 확인하세요.', file=sys.stderr)
    return result['exit']
if __name__=='__main__':raise SystemExit(main())
