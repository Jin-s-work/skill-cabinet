"""Bounded Korean proposition comparison, Python stdlib only.
No fixture IDs, names or expected sentences are consulted. Unsupported grammar => 2.
"""

import sys
sys.dont_write_bytecode = True
import argparse
import json
import re
from collections import Counter
from pathlib import Path
from file_grammar import FILE_PATTERN, compare as compare_files, records as file_records, identifier_clause

SELF = r'저는|제가|내가|나는|본인은|본인이'
ACTION = {
 'propose': r'제안', 'classify': r'분류',
 'modify': r'반영|수정|고쳤|고치|옮겼|옮기|적용|변경|바뀌|바꿨|바꾸',
 'build': r'구현|개발|만들',
 'verify': r'검증', 'review': r'검토', 'write': r'작성',
 'outcome': r'줄었|줄어|감소|사라|없애|없앴|개선됐|개선되|해결',
 'find': r'찾|(?<![가-힣])보이',
 'exist': r'(?<!고 )있었|없었|없어서',
}
def predicate_actions(clause):
    """Distinguish an action noun argument from an asserted action predicate.
    An object such as an action-name + case particle is not a second completed
    event when another finite verb takes it. Light-verb constructions retain it.
    """
    mentions=[(kind,m) for kind,pat in ACTION.items() for m in re.finditer(pat,clause)]
    result=[]
    for kind,m in mentions:
        argument=re.match(r'(?:을|를)(?=\s|$)',clause[m.end():])
        if argument:
            tail=clause[m.end()+argument.end():].lstrip()
            light=re.match(r'하|했|합|해|함|진행|수행|실시',tail)
            other=any(k!=kind and re.match(r'했|해|하|합|됐|되|였|았|었|함|임|습니다',clause[n.end():]) for k,n in mentions)
            if other and not light:continue
        result.append((kind,m))
    return result

NEG = r'못|않|아니|아닙|미확인|모름|모르|모릅|모른|모를|몰라|안\s*된|없(?:습니다|다|음|었|어)'
FUTURE = r'예정|계획'
REQUEST = r'까요|주실|수 있을|부탁|요청'
# Grammar lexicon, not content: unfamiliar lexical content is not accepted by overlap.
FUNCTION = set('저는 제가 내가 나는 저의 제 내 본인 본인의 동료 동료가 동료의 함께 같이 모두 각 아직 이후 이전 변경 후 전 다음 당시 지금 현재 이번 해당 그 이 것 점 수 것은 것을 것과 있으며 입니다 합니다 했습니다 했고 했던 했으며 했다 했음 됐습니다 됐다 됨 맡았습니다 담당했습니다 주셔서 주신 감사합니다 감사 안녕하세요 님 님께 여부 알려주셔서 주세요 또한 그리고 그러나 다만 위해 통해 있도록 당시 결과 반영됐습니다 확인했습니다 확인한 확인했던 확인됐습니다 관측했습니다 봤습니다 봄 봤다 본 날짜를 끝나면 끝난 끝난다면 끝난다 모집이 마감일인 마감 후에 이후에 이전에 예정이다 예정입니다 예정입니다만 모릅니다 모름 모른다 미확인 미정 하지 하지않았습니다 못했습니다 않았습니다 어렵다는 어려웠습니다 어려웠음 바꿨습니다 바꾼 옮겼습니다 맡아 담당인 맡은 담당 담당입니다 만 만을 뿐 임 방법 가능 여부는 확인해 확인할 확인을 확인하는 감사드립니다 제목 소개 요청 기간 가상 최종 본문 위치 변경 표시 표기'.split())
NATIVE={'한':1,'하나':1,'두':2,'둘':2,'세':3,'셋':3,'네':4,'넷':4,'다섯':5,'여섯':6,'일곱':7,'여덟':8,'아홉':9,'열':10,'스무':20,'스물':20,'서른':30,'마흔':40,'쉰':50,'예순':60,'일흔':70,'여든':80,'아흔':90,'여러':'many','몇':'unknown'}
UNIT=r'건|명|장|주|점|일|개|회|시간|개월|년|월|%'

for tens,tvalue in list(NATIVE.items()):
    if isinstance(tvalue,int) and tvalue>=10:
        for one,ovalue in list(NATIVE.items()):
            if isinstance(ovalue,int) and 1<=ovalue<=9:NATIVE[tens+one]=tvalue+ovalue

# In an actor-relative clause, 일 can mean the work someone did.
WORK_NOUN = re.compile(
    r'(?<![가-힣])[가-힣]+[이가][ \t]+(?:(?:직접|함께)[ \t]+)?'
    r'(?P<work>한[ \t]+일)(?![ \t]+(?:동안|이내|이상|이하|정도))'
    r'(?=(?:이|을|은|과|도|의|만)?(?:$|[\s.,!?…]))'
)

def numbers(text):
    work_spans = {match.span('work') for match in WORK_NOUN.finditer(text)}
    result=[]
    for m in re.finditer(r'\d{4}-\d{2}-\d{2}|\d+(?:\.\d+)?\s*(?:'+UNIT+r')?|(?:'+ '|'.join(sorted(NATIVE,key=len,reverse=True))+r')\s*(?:'+UNIT+r')|하루|이틀|사흘|나흘',text):
        if m.span() in work_spans:
            continue
        token=re.sub(r'\s','',m[0])
        # In a modifier such as 연결한 건, 한 ends the preceding word and 건 means 것은.
        # Keep compact counts and quantity prefixes (e.g. 총한 건), and compound numerals.
        start = m.start()
        if (token == '한건' and len(m[0]) > 2 and start and '가' <= text[start - 1] <= '힣'
                and not re.search(r'(?<![가-힣])(?:총|단|약|각)$', text[max(0, start - 2):start])):
            continue
        if token in ('하루','이틀','사흘','나흘'):token=str(('하루','이틀','사흘','나흘').index(token)+1)+'일'
        for word in sorted(NATIVE,key=len,reverse=True):
            if token.startswith(word):token=str(NATIVE[word])+token[len(word):];break
        result.append(token)
    return Counter(result)

def quotes(text):
    pairs=[('‘','’'),('“','”'),('「','」'),('『','』'),('《','》'),('〈','〉'),('"','"'),("'","'")]
    found=[]
    for left,right in pairs:
        found += [(m.start(),m.group(1)) for m in re.finditer(re.escape(left)+r'(.*?)'+re.escape(right),text,re.S)]
    return [s for _,s in sorted(found)]

def grammar_text(text):
    """Analysis view only: register changes, never number/time/quote validation."""
    text=re.sub(r'몰라요(?=\W|$)','모릅니다',text)
    # Declarative present uncertainty only; never absorb questions or modifiers.
    text=re.sub(r'(?<![가-힣])모른다(?=[ \t]*(?:[.。](?![!?？])|$))','모릅니다',text)
    text=re.sub(r'([가-힣A-Za-z])(?:이에요|예요)(?=\W|$)',r'\1입니다',text)
    for ending,formal in [('하였어요','하였습니다'),('했어요','했습니다'),('됐어요','됐습니다'),('봤어요','봤습니다'),('었어요','었습니다'),('았어요','았습니다'),('있어요','있습니다'),('없어요','없습니다')]:
        text=text.replace(ending,formal)
    return text

def clauses(text):
    # Filename identity is retained, while its dots cannot become sentence stops.
    masked=FILE_PATTERN.sub(lambda m:m[0].replace('.', '\ue000'),text)
    return [x.strip().replace('\ue000','.') for x in re.split(r'(?<!\d)\.(?!\d)|\n|[,，]|(?<=했고)\s*|(?<=하고)\s*|(?<=했으며)\s*|(?<=만들고)\s*|(?<=분류하며)\s*',masked) if x.strip()]

def aliases(source):
    names=set(re.findall(r'([가-힣A-Za-z]{2,})\(가상\)',source))
    bound=re.findall(r'(?:동료|수신자)\s*[:=]\s*([가-힣]{2,4})',source)
    names.update(bound)
    result={name:'person:'+name for name in names}
    if len(set(bound))==1:result['@team']='person:'+bound[0]
    return result

def polarity(clause):
    # Two local negations cancel only in the explicit "…지 않은 것은 아니다" construction.
    if re.search(r'지\s*않은\s*것은?\s*아',clause):return 'positive'
    if re.search(NEG,clause):return 'negative'
    if re.search(FUTURE,clause):return 'future'
    return 'positive'

SUBJECT=re.compile(r'(?:^|\s)([가-힣A-Za-z]+?)(?:\(가상\))?(이|가|은|는)(?=\s|$)')
def actor_mentions(clause,names):
    found=[]
    for m in re.finditer(SELF,clause):found.append((m.start(),'self'))
    for m in re.finditer(r'동료|팀원|AI',clause):found.append((m.start(),'ai' if m[0]=='AI' else names.get('@team','team')))
    for name,actor in names.items():
        if not name.startswith('@'):
            found += [(m.start(),actor) for m in re.finditer(re.escape(name),clause)]
    for m in SUBJECT.finditer(clause):
        word=m[1]
        if m[2]=='는' and word.endswith(('하','되','있','없','다')):continue
        if re.search(r'됐|되었|됩니다|바뀌',clause) and word not in names and word not in ('저','제','내','나','본인','동료','팀원','AI'):continue
        if word.endswith('님'):
            base=word[:-1]
            if base:word=base
            elif found:
                found.append((m.start(1),sorted(found)[-1][1]));continue
        if word in ('저','제','내','나','본인'):actor='self'
        elif word in ('동료','팀원'):actor=names.get('@team','team')
        elif word=='AI':actor='ai'
        else:actor=names.get(word,'entity:'+word)
        found.append((m.start(1),actor))
    return found

def actor_in(clause,names,fallback=None):
    found=actor_mentions(clause,names)
    return sorted(found)[-1][1] if found else fallback

def noun_phrase(phrase,action):
    """Local noun phrase normalization; preserve lexical modifiers and final head."""
    # The proposal topic relation must not be discarded.
    phrase=re.sub(r'^(?:내 역할|본인 역할|팀 역할)\s*:\s*','',phrase)
    phrase=SUBJECT.sub('',phrase).strip()
    phrase=re.sub(r'^(?:동료|팀원)(?:의)?\s+','',phrase)
    phrase=re.sub(r'^.*(?:에서|에게|으로|에)\s+','',phrase)
    # A nominalized action is the predicate, not the object head.
    phrase=re.sub(r'\s+(?:'+ACTION[action]+r')(?:\s+(?:변경|담당|완료))?$','',phrase).strip()
    if action=='propose':phrase=re.sub(r'\s+변경$','',phrase).strip()
    return re.sub(r'\s+',' ',phrase)

def same_head(left,right):
    a=left.split();b=right.split()
    return bool(a and b and a[-1]==b[-1])

def entity_heads(text,names,relations):
    """Explicit source arguments, excluding nested relative-clause arguments.
    Bare metadata nouns and location adjuncts do not establish distinct entities.
    """
    heads={r['object'].split()[-1] for r in relations if r['object'].split()}
    for c in clauses(text):
        if ':' in c or identifier_clause(c):continue
        for m in SUBJECT.finditer(c):
            w=m[1]
            if w not in FUNCTION and not re.search(r'다는|라는|했던|았던|었던',c[:m.start()]):heads.add(w)
        objects=list(re.finditer(r'(.+?)(?:을|를)(?=\s|$)',c))
        if objects:
            # Last outer object: "X를 못 찾았다는 Y 두 건을 봄" binds Y,
            # never silently equates the nested X with another action target.
            phrase=objects[-1][1]
            phrase=re.split(r'다는|라는|했던|았던|었던',phrase)[-1]
            phrase=SUBJECT.sub('',phrase).strip()
            phrase=re.sub(r'(?:각\s*)?(?:\d+|'+ '|'.join(sorted(NATIVE,key=len,reverse=True))+r')\s*(?:'+UNIT+r')(?:의)?$','',phrase).strip()
            words=phrase.split()
            if words and words[-1] not in FUNCTION:heads.add(words[-1])
    return heads

def simple_relations(text,names,source_relations=None,source_props=None):
    """Only direct case-marked independent clauses, not a general Korean parser."""
    result=[]
    role_kinds=('propose','classify','modify','build','review','write')
    for c in clauses(text):
        if identifier_clause(c):continue
        actors={actor for _,actor in actor_mentions(c,names)}
        if structural_limits(c,names):continue
        props=[p for p in propositions(c,names) if p['kind'] in role_kinds]
        if len(props)!=1:continue
        # A missing subject must not disable comparison for any action kind.
        # Infer only a unique source actor for this action; never use clause order
        # or silently assign self when the source has multiple possible actors.
        if not actors and props[0]['actor'] is not None:actors={props[0]['actor']}
        if not actors and source_relations is not None:
            actors={r['actor'] for r in source_relations if r['action']==props[0]['kind'] and r['actor'] is not None}
            actors.update(p['actor'] for p in (source_props or []) if p['kind']==props[0]['kind'] and p['actor'] is not None)
            if len(actors)!=1:actors={None}
        if len(actors)!=1:continue
        actor=next(iter(actors))
        # Explicit object particles bind a whole phrase; no noun-pair dictionary.
        candidates=list(re.finditer(r'(.+?)(?:을|를)(?=\s|$)',c))
        if len(candidates)!=1:
            # Only role fields and bare nominal clauses are locally resolved.
            nominal_input=c
            if ':' in c and not re.match(r'^(?:내 역할|본인 역할)\s*:',c):
                # Actor-labelled role metadata: actor — noun phrase + action.
                role=re.match(r'^(?:동료|팀원|수신자)\s*:\s*.+?\s[—–-]\s*(.+)$',c)
                if role:nominal_input=role[1]
                elif re.search(r'(?:'+ACTION[props[0]['kind']]+r')\s+완료',c):
                    # Explicit completed event metadata, with its actor resolved
                    # from the full field (including a parenthetic actor).
                    nominal_input=re.sub(r'\([^()]*\)','',c.split(':',1)[1]).strip()
                else:continue
            nominal=re.search(r'^(?:(?:내 역할|본인 역할)\s*:\s*)?(.*?)\s+(?:'+ACTION[props[0]['kind']]+r')(?:\s*(?:담당|제안|완료))?$',nominal_input)
            if nominal and noun_phrase(nominal[1],props[0]['kind']):
                result.append({'actor':actor,'action':props[0]['kind'],'object':noun_phrase(nominal[1],props[0]['kind']),'state':props[0]['state'],'text':c})
            continue
        obj=candidates[0][1].strip()
        obj=re.sub(r'^(?:내 역할|본인 역할)\s*:\s*','',obj)
        obj=SUBJECT.sub('',obj).strip()
        obj=re.sub(r'에\s*대한','',obj)
        obj=re.sub(r'^.*(?:에서|에게|으로|에)\s+','',obj)
        obj=re.sub(r'\s+(?:'+ACTION[props[0]['kind']]+r')$','',obj)
        obj=re.sub(r'에\s*대한$','',obj).strip()
        obj=re.sub(r'(?:각\s*)?(?:\d+|'+ '|'.join(sorted(NATIVE,key=len,reverse=True))+r')\s*(?:'+UNIT+r')(?:의)?$','',obj).strip()
        obj=re.sub(r'\s+',' ',obj)
        obj=noun_phrase(obj,props[0]['kind'])
        if obj:result.append({'actor':actor,'action':props[0]['kind'],'object':obj,'state':props[0]['state'],'text':c})
    return result

def propositions(text, names):
    props=[]; inherited=None
    for r in file_records(text,True)[0]:
        props.append({'kind':'file_record','actor':None,'state':'positive','text':r['text'],'topic':sorted(r['files'])})
    for c in clauses(text):
        if identifier_clause(c):continue
        # Parenthetic asset metadata has its own scope (e.g. content absent).
        material_clause=re.sub(r'\([^()]*\)','',c) if c.startswith('자료:') else c
        material=bool(re.search(r'(?<![가-힣A-Za-z])(?:있음|있습니다|없음|없습니다)(?![가-힣A-Za-z])',material_clause)) and not re.search(r'수\s*없(?:음|습니다)',material_clause)
        if material:
            kind='presence'
            topic=[root(w) for w in re.findall(r'[가-힣A-Za-z]+',material_clause) if root(w) not in FUNCTION and not re.search(r'있음|있습니다|없음|없습니다|입니다|파일명',w)]
            props.append({'kind':kind,'actor':None,'state':'negative' if re.search(r'없음|없습니다',material_clause) else 'positive','text':c,'topic':topic})
        if c.startswith(('글자 수:', '문항:', '지원 직무:', '자료:', '프로젝트:', '기간:', '수신자:', '문의 경로:')):continue
        actor=actor_in(c,names)
        if re.search(r'(?:내 역할|본인 역할)\s*:',c):actor='self'
        pol=polarity(c)
        request=bool(re.search(REQUEST,c))
        kinds=[]
        kinds=[kind for kind,_ in predicate_actions(c)]
        if re.search(r'(?:변경|반영|수정)\s*(?:후|이후|전)',c) and not re.search(r'(?:반영|수정|고치|옮|적용)[했됐합한하]',c):kinds=[k for k in kinds if k!='modify']
        if 'propose' in kinds and 'modify' in kinds and re.search(r'제안(?:을|이|의)\s',c):kinds.remove('propose')
        # Quoted desired changes in a proposal are not completed acts.
        if 'propose' in kinds:kinds=[k for k in kinds if k not in ('modify','build','find','exist')]
        # Quantified pre-change observation != post-change effect verification.
        effect=bool(re.search(r'미확인|검증|효과|변경\s*(?:후|이후)|(?:^|\s)수(?:는|를|가|의|\s)|건수|비율|검사',c))
        if 'verify' in kinds or (effect and re.search(r'확인|모름|모르|모릅|판단',c)):
            kinds=[k for k in kinds if k!='verify']+['effect']
        if re.search(r'합의',c):
            kinds=[k for k in kinds if k!='observe']+['agreement']
        if request and re.search(r'함께|같이',c):kinds.append('agreement')
        if not effect and not re.search(r'합의',c) and (re.search(r'확인|봤|봄|관측|보았',c) or (numbers(c) and re.search(r'묻.*있었',c))):kinds.append('observe')
        if 'find' in kinds and re.search(r'보이',c):kinds=[('exist' if k=='find' else k) for k in kinds]
        if 'exist' in kinds and numbers(c) and re.search(r'(?:건|명|장|개).*있었',c):
            kinds=[k for k in kinds if k!='exist']
            if 'observe' not in kinds:kinds.append('observe')
        if re.search(r'확인.*예정',c):
            kinds=[k for k in kinds if k!='observe']+['scheduled_check']
        for kind in dict.fromkeys(kinds):
            a=actor
            if a is None and kind in ('propose','classify'):a='self'
            state='future' if kind=='scheduled_check' else pol
            if kind not in ('find','exist') and re.search(r'다는|라는|었던',c) and not re.search(r'(?:다는|라는|었던).*?(?:않|못|모름|모릅|없)',c):state='positive'
            if kind=='outcome' and re.search(r'판단|확인',c) and pol=='negative':state='negative'
            if request and kind in ('effect','observe','agreement'):state='request'
            topic=[]
            for w in re.findall(r'[가-힣A-Za-z]+',c):
                v=root(w)
                if v not in FUNCTION and not re.search(r'습니다|입니다|했다|한다|예정|완료|마쳤|끝냈|까요|주실|^동료|^팀원|^AI$',w) and not re.search('|'.join(ACTION.values())+r'|확인|모름|모르|모릅|예정|않|못|아닙|아니|저는|제가',w) and v not in names and len(v)>1:topic.append(v)
            props.append({'kind':kind,'actor':a,'state':state,'text':c,'topic':topic})
        if re.search(r'[.!?]\s*$',c):inherited=None
        else:inherited=actor
    return props

FUNCTION.update('대한 및 은 는 이 가 을 를 않 상태 자료 파일명 볼 팀 의 역할 관측 이제 순간 내용 내용은 내용을 있도록 모두 끝나면 주실 있을까요 직접 먼저 경우'.split())

SUFFIXES=sorted('으로부터 에게서는 에서는 에서 은 는 이 가 을 를 의 와 과 에게 에 도 만 로 으로 에서의 에서부터 님께 까지 부터 에선 처럼 이나 나 이며 인 이라고 라고 입니다 였습니다 이었습니다'.split(),key=len,reverse=True)
def root(word):
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word)>len(suffix) and (suffix!='의' or len(word)>2):return word[:-len(suffix)]
    return word



def content_check(source,body):
    failures=[];unknown=[]
    # Explicit identity/file/role/location descriptions are factual lexical material.
    stokens={root(w) for w in re.findall(r'[가-힣A-Za-z]+',source)}
    stokens.update(m[0] for token in numbers(source) for m in [re.search(r'[가-힣%]+$',token)] if m)
    files=lambda t:set(FILE_PATTERN.findall(t))
    if files(body)-files(source):failures.append('new file identifier')
    for name in re.findall(r'([가-힣A-Za-z]{2,})\(가상\)|([가-힣]{2,4})\s*님',body):
        value=next(v for v in name if v)
        if value not in aliases(source) and value not in {m[1] for m in SUBJECT.finditer(source)} and not re.search(r'(?<![가-힣A-Za-z])'+re.escape(value)+r'(?![가-힣A-Za-z])',source):failures.append('new or shortened person/entity: '+value)
    actions='|'.join(ACTION.values())+r'|확인|모름|모르|모릅|봤|봄|보았|판단|맡|담당|감사|알려|부탁|요청|묻|적자|들어왔|합의|있습니다|없습니다' 
    for w in re.findall(r'[가-힣A-Za-z]+',body):
        r=root(w)
        if re.search(r'겠습니다|겠어요',w) and w not in source:
            unknown.append('unprovided intention/promise: '+w);continue
        if w in FUNCTION or r in FUNCTION or r in stokens or w in NATIVE:continue
        if len(r)<2:
            unknown.append('ungrounded short lexical item: '+r);continue
        if any(r in s or s in r for s in stokens if len(s)>=2):continue
        if re.search(actions,w):continue
        if w in NATIVE:continue
        # Unfamiliar inflected verbs/adverbs are unparsed, never a PASS.
        if re.search(r'습니다|겠습니다|합니다|했습니다|다$|고$|며$|게$|히$|도록$|까요$|나요$|줄|싶|하려|할|했|해|된|될|되어|되었|주실',w):
            unknown.append('unparsed predicate/modifier: '+w)
        else:failures.append('new lexical material: '+w)
    return failures,unknown

def phases(text):
    result={}
    for m in re.finditer(r'(\d{4}-\d{2}-\d{2}|[가-힣A-Za-z]{2,}?)\s*(이후|이전|전|후)(?=\s|에|의|$)',text):
        result.setdefault(m[1],set()).add('after' if m[2] in ('이후','후') else 'before')
    return result

def structural_limits(text,names):
    """Return uncertainty for complete clauses; never discard one predicate."""
    limits=[]
    # Exact quote contents are protected separately, not parsed as author claims.
    for inner in quotes(text):text=text.replace(inner,'인용문')
    for c in clauses(text):
        if identifier_clause(c):continue
        actors={actor for _,actor in actor_mentions(c,names)}
        for m in re.finditer(SELF,c):actors.add('self')
        for word in ('동료','팀원','AI'):
            if word in c:actors.add('ai' if word=='AI' else names.get('@team','team'))
        for name,actor in names.items():
            if not name.startswith('@') and name in c:actors.add(actor)
        mentions=predicate_actions(c)
        actions={kind for kind,_ in mentions}
        action_count=len(mentions)
        for word in re.findall(r'[가-힣A-Za-z]+',c):
            if re.search(r'(?:니다|다|요|었고|겠어요|어서|하여|해서|으며|지만|는데)$',word):
                known=re.search('|'.join(ACTION.values())+r'|있습니다|없습니다|합의|확인|모름|모르|모릅|모른|봤|보았|관측|판단|예정|감사|알려|맡|담당|않|없|완료|마쳤|끝냈',word)
                light=bool(actions) and bool(re.search(r'진행|수행|실시',word))
                file_copula=bool(re.fullmatch(r'(?:png|jpg|jpeg|gif|webp|pdf|csv|tsv|txt|json|html|md)입니다',word)) and any(p['kind']=='file_record' for p in propositions(c,names))
                if not known and not light and not file_copula and word not in FUNCTION and root(word) not in FUNCTION:limits.append('unparsed predicate in complete clause: '+word)
        if not propositions(c,names) and re.search(r'(?:니다|다|요)$',c) and not re.search(r'감사|안녕',c):limits.append('finite clause without a resolved proposition: '+c)
        if len(actors)>1 and action_count>1:limits.append('multi-actor/multi-action clause: '+c)
        if re.search(r'지만|는데|니다만|으나|르나|제안으로|제안하여|예정이어서|제공되지',c):limits.append('unsupported subordinate/concessive clause: '+c)
        if action_count>1 and re.search(r'담당인|제안한|제안으로|제안하여|구현한|수정한|해서|하여|었고|았고|[가-힣]해\s|만들어',c):limits.append('relative action scope unresolved: '+c)
        if re.search(r'확인.*예정',c) and not re.search(r'예정(?:입니다|이다|임)?$',c.rstrip(') ')):limits.append('scheduled-check attachment unresolved: '+c)
    return limits

def material_content_limits(source,body,names):
    """Material identity/existence is not evidence of its internal contents.
    This gate depends on source propositions, never an availability disclaimer.
    Only literal supported observations or the bounded original inquiry mapping
    below are accepted; unfamiliar new material observations stay undecided.
    """
    if not (FILE_PATTERN.search(source) or re.search(r'^자료\s*:',source,re.M)):return []
    descriptors=set()
    for line in source.splitlines():
        if not (re.match(r'^자료\s*:',line) or FILE_PATTERN.search(line)):continue
        prefix=FILE_PATTERN.sub('',line.split('(',1)[0]).split('파일명',1)[0]
        for word in re.findall(r'[가-힣A-Za-z]+',prefix):
            stem=root(word)
            if word not in FUNCTION and stem not in FUNCTION and stem not in NATIVE and len(word)>1 and not re.search('|'.join(ACTION.values())+r'|있음|없음|있습니다|없습니다',word):
                descriptors.update((word,stem))
    terms=descriptors|{'자료','파일','문서'}
    term_pattern='|'.join(re.escape(v) for v in sorted(terms,key=len,reverse=True))
    def features(c):
        tokens={root(w) for w in re.findall(r'[가-힣A-Za-z]+',c)}
        references=bool(tokens & terms or FILE_PATTERN.search(c))
        deictic=bool(re.search(r'(?:그|이|해당)\s*(?:자료|파일|문서)',c))
        location=bool(re.search(r'(?:'+term_pattern+r')(?:에서(?:는|도)?|에(?:는|도)?|\s+(?:안|속|위)에서?)(?=\s|$)',c))
        reading=bool(re.search(r'확인|검증|봤|보았|읽|열람|관측|보이|보였|보면|보고|보는|보니',c))
        prop=location and bool(re.search(r'있|없|입니다|이다|보이|보였|임(?:$|\s)',c))
        if re.search(FUTURE+'|'+REQUEST,c):reading=False;prop=False
        return references or deictic,reading,prop,tokens & descriptors
    def canonical(c):return re.sub(r'^관측\s*:\s*','',c).strip()
    def content_signature(c):
        m=re.search(r'('+term_pattern+r')(?:에서(?:는|도)?|에(?:는|도)?)\s+(.+?)\s+(있습니다|있음|있다|없습니다|없음|없다)$',c)
        if m:return (m[1],re.sub(r'\s+',' ',m[2]),'negative' if m[3].startswith('없') else 'positive')
        return None
    originals=propositions(source,names)
    # Explicit internal observations are scoped to their actual assertion text,
    # not blanket permission to invent more properties of the same material.
    grounded={canonical(c) for c in clauses(source) if any(features(c)[1:3]) and features(c)[0]}
    signatures={content_signature(c) for c in clauses(source) if content_signature(c) is not None}
    result=[];body_clauses=clauses(body)
    for index,c in enumerate(body_clauses):
        if identifier_clause(c):continue
        ref,reading,prop,cues=features(c)
        adjacent=index>0 and bool(FILE_PATTERN.search(body_clauses[index-1]))
        if not (prop or (reading and (ref or adjacent or re.search(r'내용',c)))):continue
        signature=content_signature(c)
        known=canonical(c) in grounded or (signature is not None and signature in signatures)
        if c.startswith('관측:'):
            payload=c.split(':',1)[1].strip()
            known=known or any(p['kind']=='observe' and payload in p['text'] for p in originals)
        # A source's observed inquiry is distinct from reading a supplied asset.
        # Keep its target/count mapping, but not for a new internal property.
        obj=re.search(r'([가-힣A-Za-z]+)\s*(?:(?:\d+|'+ '|'.join(sorted(NATIVE,key=len,reverse=True))+r')\s*(?:'+UNIT+r'))?[을를]\s*(?:확인|봤|보았|관측)',c)
        if obj and not prop:
            for observation in originals:
                if observation['kind']!='observe' or observation['state']!='positive':continue
                original_text=observation['text']
                original_tokens={root(w) for w in re.findall(r'[가-힣A-Za-z]+',original_text)}
                if obj[1] in original_text and cues<=original_tokens and not (numbers(c)-numbers(original_text)) and set(FILE_PATTERN.findall(c))<=set(FILE_PATTERN.findall(original_text)):known=True
        if not known:result.append('material content not grounded in source observation: '+c)
    return result

def legacy_check(source,body,evidence='',mode='draft',limit=None,count_spaces=None,reported_count=None,omissions=None):
    failures=[];unknown=[];omitted=[];reliable=[];deferred=[]
    if not isinstance(source,str) or not isinstance(body,str) or not source.strip() or not body.strip():return {'exit':2,'failures':[],'unknown':['empty/non-text input']}
    if mode not in ('draft','minimal','approved','diagnose'):return {'exit':2,'failures':[],'unknown':['unsupported mode']}
    if not isinstance(evidence,str):return {'exit':2,'failures':[],'unknown':['evidence must be text']}
    # evidence is displayed only. It cannot fulfill any preservation obligation.
    if evidence and evidence not in source:failures.append('evidence is not verbatim source')
    required=source
    if omissions is not None and not isinstance(omissions,list):
        unknown.append('omissions must be an array');omissions=[]
    for item in omissions or []:
        if not isinstance(item,dict) or not isinstance(item.get('text'),str) or not item['text'].strip() or not isinstance(item.get('reason'),str) or not item['reason'].strip() or item['text'] not in source:
            unknown.append('invalid omission declaration');continue
        omitted.append(item['text']);required=required.replace(item['text'],'')
    if mode in ('approved','diagnose') and body!=source:failures.append('immutable body changed')
    if (limit is not None or reported_count is not None) and not isinstance(count_spaces,bool):failures.append('space convention missing')
    if isinstance(count_spaces,bool):
        n=len(body if count_spaces else re.sub(r'\s','',body))
        if limit is not None and (not isinstance(limit,int) or isinstance(limit,bool) or limit<0):unknown.append('invalid limit')
        elif limit is not None and n>limit:failures.append('length exceeded')
        if reported_count is not None:
            if not isinstance(reported_count,int) or isinstance(reported_count,bool):unknown.append('reported_count must be an integer')
            elif n!=reported_count:failures.append('incorrect reported count')
    for text in (source,body):
        for left,right in [('‘','’'),('“','”'),('「','」'),('『','』'),('《','》'),('〈','〉')]:
            if text.count(left)!=text.count(right):unknown.append('unbalanced quote delimiters')
    if Counter(quotes(source))!=Counter(quotes(body)):failures.append('quote changed, omitted or invented (inner Unicode characters)')
    # Source numeric metadata about the request is not an event fact.
    content_source=re.sub(r'^글자 수:.*$','',source,flags=re.M)
    content_required=re.sub(r'^글자 수:.*$','',required,flags=re.M)
    ns=set(numbers(content_source)); observed=numbers(body); nr=numbers(content_required)
    if re.search(REQUEST,body):observed=Counter({v:n for v,n in observed.items() if not v.startswith('unknown') or v in ns})
    nb=set(observed)
    if nb-ns:failures.append('new/changed quantity or date: '+', '.join(sorted(nb-ns)))
    if nr-observed:failures.append('quantity/date omitted without declared selection: '+', '.join(sorted((nr-observed).elements())))
    raw_identifiers=[] if source==body else [message for message in content_check(source,body)[0] if message.startswith(('new file identifier','new or shortened person/entity'))]
    failures+=raw_identifiers
    file_check=compare_files(source,body,required)
    failures+=file_check['failures']
    reliable=list(failures)
    raw_equal=source==body
    source=grammar_text(source);body=grammar_text(body);required=grammar_text(required)
    if not raw_equal and mode not in ('diagnose','approved'):
        names=aliases(source)
        deferred=file_check['unknown']+structural_limits(body,names)+['source '+message for message in structural_limits(source,names)]
        deferred+=material_content_limits(source,body,names)
        sp=propositions(source,names);bp=propositions(body,names);rp=propositions(required,names)
        sr=simple_relations(source,names);br=simple_relations(body,names,sr,sp)
        for b in bp:
            if b['actor'] is None:
                inferred={r['actor'] for r in br if r['action']==b['kind'] and r['text']==b['text'] and r['actor'] is not None}
                if len(inferred)==1:b['actor']=next(iter(inferred))
        original={(r['actor'],r['action'],r['object'],r['state']) for r in sr}
        source_heads=entity_heads(source,names,sr);uncertain_target_words=set()
        objects={r['object'] for r in sr};actions={p['kind'] for p in sp};actors={p['actor'] for p in sp if p['actor'] is not None}
        for r in br:
            if r['actor'] is None:
                deferred.append('unresolved subject for direct action clause: '+r['text']);continue
            relation=(r['actor'],r['action'],r['object'],r['state'])
            if relation in original or any(p['actor']==r['actor'] and p['action']==r['action'] and p['state']==r['state'] and same_head(p['object'],r['object']) for p in sr):continue
            if r['object'].split()[-1] in source_heads and r['action'] in actions and r['actor'] in actors:
                msg='actor/action/object relation changed: '+repr(relation)
                failures.append(msg);reliable.append(msg)
            elif any(p['actor']==r['actor'] and p['kind']==r['action'] for p in sp):
                event_kinds={kind for kind,pat in ACTION.items() if re.fullmatch(pat,r['object'])}
                event_link=False
                source_clauses=clauses(source)
                for prior,current in zip(source_clauses,source_clauses[1:]):
                    prior_events=[p for p in propositions(prior,names) if p['kind'] in event_kinds and p['state']=='positive']
                    current_events=[p for p in propositions(current,names) if p['kind']==r['action'] and p['actor']==r['actor'] and p['state']==r['state']]
                    if len(prior_events)==1 and current_events and not re.search(r'[을를](?=\s|$)',current) and not structural_limits(current,names):event_link=True
                if event_link:continue
                unknown.append('unresolved direct object paraphrase: '+r['object'])
                uncertain_target_words.update(r['object'].split())

        for b in bp:
            if b['kind']=='file_record':continue # exact sets and bindings already compared
            matches=[s for s in sp if s['kind']==b['kind']]
            if b['kind'] in ('effect','find','exist','outcome','presence','file_record','agreement'):
                scoped=[s for s in matches if not s['topic'] or not b['topic'] or set(s['topic']) & set(b['topic'])]
                if scoped:matches=scoped
                elif matches:
                    unknown.append('unresolved proposition object: '+b['text']);continue
            if b['state']=='request':
                # A request establishes neither a result nor an assignment.
                continue
            if not matches and b['kind']=='outcome' and b['state']=='negative':
                matches=[s for s in sp if s['kind']=='effect' and s['state'] in ('negative','future')]
            if not matches:
                if b['kind'] in ('outcome','build','effect','exist'):
                    failures.append('unsupported proposition: '+b['kind']+' / '+b['text'])
                    if not structural_limits(b['text'],names) and not structural_limits(source,names):reliable.append(failures[-1])
                else:unknown.append('unmatched proposition: '+b['text'])
                continue
            compatible=[s for s in matches if s['state']==b['state'] or (s['state']=='future' and b['state']=='negative')]
            if not compatible:
                failures.append('polarity/status contradiction: '+b['kind']+' / '+b['text'])
                if not structural_limits(b['text'],names) and not structural_limits(source,names):reliable.append(failures[-1])
            if b['kind'] in ('propose','classify','modify','build','review','write') and b['actor'] is not None:
                supported=[s for s in compatible if s['actor']==b['actor']]
                if not supported:failures.append('actor/action transfer: '+str(b['actor'])+'/'+b['kind'])
        # Missing positive detail may be selected out explicitly. A negative is a
        # proposition too; an unrelated "모름" cannot stand in for it.
        for s in rp:
            same=[b for b in bp if b['kind']==s['kind']]
            if s['kind'] in ('effect','find','exist','outcome','presence','file_record','agreement'):
                same=[b for b in same if not s['topic'] or not b['topic'] or set(s['topic']) & set(b['topic'])]
            if s['state'] in ('negative','future') and not any(b['state'] in (s['state'],'negative') or (s['kind']=='agreement' and b['state']=='request') for b in same):
                failures.append('negative/pending proposition omitted: '+s['text'])
            if s['kind'] in ('propose','classify','modify','build','review','write') and s['actor'] is not None and not any(b['actor']==s['actor'] for b in same):
                failures.append('actor/action omitted: '+str(s['actor'])+'/'+s['kind'])
        for m in re.finditer(r'([가-힣A-Za-z]+?)(?:은|는|이|가)\s*(없었|없어서|있었)',body):
            state='negative' if m[2].startswith('없') else 'positive'
            if any(p['kind']=='exist' and m[1] in p['topic'] and p['state']!=state for p in sp):
                msg='explicit existence atom contradicts source: '+m[1]
                failures.append(msg);reliable.append(msg)
        for b in bp:
            candidates=[p for p in sp if p['kind']==b['kind']]
            for anchor,phase in phases(b['text']).items():
                known=set().union(*(phases(p['text']).get(anchor,set()) for p in candidates)) if candidates else set()
                if known and phase.isdisjoint(known):
                    msg='temporal frame reversed: '+anchor
                    failures.append(msg)
                    if not deferred:reliable.append(msg)
        # Date-only scheduled fragments may have no resolved noun subject.
        for anchor,phase in phases(body).items():
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}',anchor):
                known=phases(source).get(anchor,set())
                if known and phase.isdisjoint(known):
                    msg='dated temporal frame reversed: '+anchor
                    failures.append(msg)
                    if not deferred:reliable.append(msg)
        f,u=content_check(source,body)
        # Coordinator decision: a new target head needs source confirmation (2).
        # Defer only its lexical novelty; unrelated invented facts still fail.
        f=[message for message in f if not (message.startswith('new lexical material: ') and root(message.split(': ',1)[1]) in uncertain_target_words)]
        reliable += [message for message in f if message.startswith(('new file identifier','new or shortened person/entity'))]
        if not bp:
            unknown.append('no locally parsed propositions; lexical novelty is undecided')
        else:failures+=f
        unknown+=u
        # Exact clause reordering in minimal mode violates the requested scope.
        if mode=='minimal':
            sig=lambda p:(p['kind'],p['actor'],p['state'])
            wanted=[sig(p) for p in sp]
            got=[sig(p) for p in bp]
            if sorted(wanted,key=str)==sorted(got,key=str) and wanted!=got:failures.append('minimal mode reordered propositions')
            original=clauses(source);positions=[source.find(c) for c in clauses(body) if c in original]
            if positions!=sorted(positions):failures.append('minimal mode reordered source clauses')
        if not bp and not failures:unknown.append('no supported local propositions')
    if deferred:
        unreliable=[f for f in failures if f not in reliable]
        failures=list(reliable)
        unknown+=deferred
    else:unreliable=[]
    failures=list(dict.fromkeys(failures));unknown=list(dict.fromkeys(unknown))
    return {'exit':1 if failures else 2 if unknown else 0,'failures':failures,'unknown':unknown,'unreliable_findings':unreliable,'omitted':omitted,'file_comparison':file_check,'evidence_used_for_pass':False,'scope':'bounded local grammar only; unfamiliar grammar is undecided, no semantic completeness claim'}

def check(source,body,evidence='',mode='draft',limit=None,count_spaces=None,reported_count=None,omissions=None):
    result=legacy_check(source,body,evidence,mode,limit,count_spaces,reported_count,omissions)
    if 'file_comparison' not in result:return result
    if not isinstance(source,str) or not isinstance(body,str) or not source.strip() or not body.strip() or mode not in ('draft','minimal','approved','diagnose'):return result
    if source==body:
        from closed_grammar import segments
        result['closure']={'identity':True,'coverage':[{'text':c,'status':'source-literal'} for c in segments(source,sys.modules[__name__])],'failures':[],'unknown':[]}
        return result
    from closed_grammar import analyze
    required=source
    for removed in result.get('omitted',[]):required=required.replace(removed,'',1)
    closure=analyze(grammar_text(source),grammar_text(body),sys.modules[__name__],grammar_text(required))
    # The closed matcher owns predicate/role/state decisions. The older pass
    # remains a surface guard for quotes, quantities, identifiers and constraints.
    strong=('quote changed','new/changed quantity','quantity/date omitted','new file identifier','file identifier omitted','explicit material/file','new or shortened person/entity','length exceeded','space convention','reported_count','incorrect reported count','immutable body changed','temporal frame reversed','dated temporal frame reversed','explicit existence atom contradicts','minimal mode')
    legacy_failures=result['failures']
    result['unreliable_findings']+= [f for f in legacy_failures if not f.startswith(strong)]
    result['failures']=[f for f in legacy_failures if f.startswith(strong)]+closure['failures']
    surface_unknown=list(result.get('file_comparison',{}).get('unknown',[]))
    surface_unknown += [u for u in result['unknown'] if u.startswith(('invalid ','omissions must','unsupported mode','unbalanced quote','reported_count','empty/'))]
    lexical_failures,lexical_unknown=content_check(grammar_text(source),grammar_text(body))
    lexical_new=[f for f in lexical_failures if f.startswith('new lexical material:')]
    if closure['unknown'] or surface_unknown:surface_unknown += ['closed ungrounded lexical material: '+f.split(': ',1)[-1] for f in lexical_new]
    else:result['failures']+=lexical_new
    if not closure['unknown']:
        from closed_grammar import unparsed_finite_tokens
        lexical_unknown=[u for u in lexical_unknown if not (u.startswith('unparsed predicate/modifier:') and not unparsed_finite_tokens(u.split(': ',1)[1],sys.modules[__name__]))]
    surface_unknown += lexical_unknown
    result['failures']=list(dict.fromkeys(result['failures']))
    result['unknown']=list(dict.fromkeys(surface_unknown+closure['unknown']))
    result['closure']=closure
    result['exit']=1 if result['failures'] else 2 if result['unknown'] else 0
    return result

_bounded_check = check

def check(source, body, *args, **kwargs):
    result = _bounded_check(source, body, *args, **kwargs)
    if not isinstance(source, str) or not isinstance(body, str) or source == body:
        return result
    reasons = []
    # Question-mark location and a nominal continuation are not complete declaratives.
    uncertainty = re.search(r'모른다|모릅니다', source + '\n' + body)
    continuation = re.search(r'(?:모른다|모릅니다)[.。]?[ \t]*\n[ \t]*(?:는|라는|고)(?=\s|$)', source + '\n' + body)
    if uncertainty and (re.search(r'[?？]', source + body) or continuation):
        reasons.append('closed uncertainty question/continuation scope undecided')
        # Predicate conclusions derived by stripping a question/continuation are
        # unreliable. Keep independently checked surface contradictions as 1.
        strong = ('quote changed', 'new/changed quantity', 'quantity/date omitted',
                  'new file identifier', 'file identifier omitted', 'explicit material/file',
                  'new or shortened person/entity', 'length exceeded', 'space convention',
                  'reported_count', 'incorrect reported count', 'immutable body changed',
                  'temporal frame reversed', 'dated temporal frame reversed', 'minimal mode')
        unsupported = [f for f in result.get('failures', []) if not f.startswith(strong)]
        result['unreliable_findings'] = result.get('unreliable_findings', []) + unsupported
        result['failures'] = [f for f in result.get('failures', []) if f.startswith(strong)]
        if 'closure' in result:
            result['closure']['scope_unresolved'] = True
            for item in result['closure'].get('coverage', []):
                item['status'] = 'undecided'
            result['closure']['failures'] = []
    # A completed declarative ending does not establish the answer to a question.
    questions = lambda text: re.findall(r'(?:하였어요|했어요|하였습니다|했습니다|모른다|모릅니다)\s*[?？]', text)
    if questions(source) != questions(body):
        reasons.append('closed interrogative/declarative speech act undecided')
    # Topic-of-proposal is a relation, not a removable stylistic particle.
    about = lambda text: re.findall(r'([가-힣A-Za-z]+)에\s*대한\s+제안', text)
    if about(source) != about(body):
        reasons.append('closed proposal topic versus proposed object undecided')
    if reasons:
        result['unknown'] = list(dict.fromkeys(result.get('unknown', []) + reasons))
        result['exit'] = 1 if result.get('failures') else 2
        if 'closure' in result:
            result['closure']['unknown'] = list(dict.fromkeys(result['closure'].get('unknown', []) + reasons))
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('result',help='UTF-8 JSON: body and optional checker arguments');a=p.parse_args()
    try:
        r=check(Path(a.source).read_bytes().decode('utf-8'),**json.loads(Path(a.result).read_text(encoding='utf-8')))
    except (OSError,ValueError,TypeError) as e:r={'exit':2,'failures':[],'unknown':[str(e)]}
    print(json.dumps(r,ensure_ascii=False,indent=2));return r['exit']
if __name__=='__main__':raise SystemExit(main())
