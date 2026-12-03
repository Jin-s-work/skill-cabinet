"""Closed local Korean proposition coverage. No fixtures, IDs or answer texts.
Every detected finite/action clause has a disposition: mapped, source-literal,
nonassertive, metadata, or undecided. Unresolved clauses never disappear.
"""
import re
import hashlib
from collections import defaultdict

ROLE={'propose','classify','modify','build','review','write'}
STATE={'observe','effect','scheduled_check','agreement','outcome','find','exist','presence'}

def shared_scope_opaque(c):
    connective=re.search(r'하고|하며|한\s+후에',c)
    terminal=re.search(r'(?:예정|계획|싶습니다|모릅니다|모름|않았습니다|않습니다|주실\s*수\s*있을까요|주세요)(?:입니다|이다|임)?\s*$',c)
    return bool(connective and terminal)

def segments(text,E):
    result=[]
    text=E.grammar_text(text)
    # Quoted contents are separately compared verbatim by the surface guard.
    for left,right in [('‘','’'),('“','”'),('「','」'),('『','』'),('《','》'),('〈','〉'),('\"','\"'),("'","'")]:
        text=re.sub(re.escape(left)+r'(.*?)'+re.escape(right),lambda m:'인용문'+hashlib.sha256(m[1].encode()).hexdigest().translate(str.maketrans('0123456789','ghijklmnop')),text,flags=re.S)
    masked=E.FILE_PATTERN.sub(lambda m:m[0].replace('.', '\ue000'),text)
    sentences=[part.strip().replace('\ue000','.') for part in re.split(r'(?<!\d)\.(?!\d)|\n',masked) if part.strip()]
    raw=[]
    for sentence in sentences:
        raw.extend([sentence] if shared_scope_opaque(sentence) else E.clauses(sentence))
    joined=[]
    for c in raw:
        if joined and joined[-1].endswith('하고') and re.match(r'있|없',c):joined[-1]+=' '+c
        else:joined.append(c)
    for c in joined:
        if shared_scope_opaque(c):result.append(c);continue
        # Split independent coordinated predicates, not relative modifiers.
        pieces=re.split(r'[?!？]+\s*|(?<=[가-힣])(?:하며|한\s+후에|한\s+뒤에|한\s+다음에)\s*',c)
        # Retain the predicate stem before the connector as the first event.
        result.extend(p.strip() for p in pieces if p.strip())
    return result

def lemma(word):
    for forms,base in [(('고쳤','고치'),'고치'),(('옮겼','옮기'),'옮기'),(('바꿨','바꾸','바뀌','바꾼'),'바꾸'),(('줄었','줄어'),'줄다'),(('사라',),'사라지'),(('없앴','없애'),'없애'),(('개선됐','개선되'),'개선되')]:
        if word.startswith(forms):return base
    return word

def clean_phrase(value,E,kind=None):
    value=re.sub(r'^(?:본인|내|팀)\s*역할\s*:\s*','',value).strip()
    value=re.sub(r'^.*?(?:—|–)\s*','',value)
    value=re.sub(r'\(가상\)','',value)
    value=E.SUBJECT.sub(lambda m:'' if value[m.end():].strip() else m[0],value).strip()
    value=re.sub(r'^(?:동료|팀원)(?:의)?\s+','',value)
    value=re.sub(r'^.*(?:에서|에게|으로)\s+','',value)
    value=re.sub(r'에\s*대한\s*',' ',value)
    value=re.sub(r'(?:각\s*)?(?:\d+|'+ '|'.join(sorted(E.NATIVE,key=len,reverse=True))+r')\s*(?:'+E.UNIT+r')(?:의)?\s*$','',value).strip()
    value=re.sub(r'\s+(?:의|대한)$','',value)
    return re.sub(r'\s+',' ',value).strip(' :·-')

def conjunction_valid(stem,particle):
    if not stem:return False
    last=ord(stem[-1])
    if 0xac00<=last<=0xd7a3:return particle==('과' if (last-0xac00)%28 else '와')
    return True

def possible_nominal_coordination(c):
    return any(conjunction_valid(m[1],m[2]) for m in re.finditer(r'([가-힣A-Za-z]+?)(와|과)(?=\s+[가-힣A-Za-z])',c))

def heads(value,E,kind=None):
    value=clean_phrase(value,E,kind)
    value=re.sub(r'([가-힣A-Za-z]+?)(와|과)(?=\s)',lambda m:m[1]+' ␟ ' if conjunction_valid(m[1],m[2]) else m[0],value)
    pieces=re.split(r'\s*␟\s*|\s+(?:및|그리고)\s+|[·/]',value)
    out=[]
    for piece in pieces:
        piece=piece.strip()
        if not piece:continue
        # Case/auxiliary particles bind every coordinate individually.
        words=piece.split()
        if not words:continue
        word=words[-1]
        if word not in {'의','대한','담당','완료'} and word not in E.NATIVE:out.append(word)
    return tuple(sorted(set(out)))

def actor(c,kind,names,E,source=False):
    if re.search(r'^(?:본인|내)\s*역할\s*:',c):return 'self'
    mentions=E.actor_mentions(c,names)
    personal={a for _,a in mentions if not a.startswith('entity:')}
    if len(personal)==1:return next(iter(personal))
    if len(personal)>1:return None
    if kind=='observe' and re.search(r'다는|라는|었던',c):return 'self' if source else None
    if re.search(r'^팀\s*역할\s*:',c):return names.get('@team','team')
    if re.search(r'됐|되었|됩니다|바뀌|[어아]졌',c):return None
    generic={a for _,a in mentions if a.startswith('entity:') and not re.fullmatch('|'.join(E.ACTION.values()),a[7:]) and a[7:] not in E.FUNCTION}
    if len(generic)==1:return next(iter(generic))
    if source and kind in ('propose','classify','observe'):return 'self'
    return None

def object_phrase(c,kind,verb,E):
    # A reported observation's outer object is after the embedded reported clause.
    reported=re.search(r'다는|라는|었던',c) if kind=='observe' else None
    prefix=c[reported.end():] if reported else c
    # Direct particles include additive/exclusive particles; last outer object.
    objects=list(re.finditer(r'(.+?)(?:을|를|까지|만|도)(?=\s|$)',prefix))
    if objects:
        value=objects[-1][1]
        # Event nominal + light verb: X 분류를 담당 / X의 분류를 진행.
        value=re.sub(r'\s+(?:'+E.ACTION.get(kind,r'(?!)')+r')(?:\s+완료)?$','',value).strip()
        return value
    # Passive's grammatical subject is the affected object, never the actor.
    if re.search(r'됐|되었|됩니다|바뀌|[어아]졌',c):
        m=re.search(r'(.+?)(?:이|가|은|는)(?=\s)',c)
        if m:return m[1]
    # Roles, bare objects, and nominal predicates share the same local noun slot.
    raw=re.sub(r'^(?:본인|내|팀)\s*역할\s*:\s*','',c)
    if ':' in raw:
        label,raw=raw.split(':',1)
        if re.search(r'[—–]|\s-\s',raw):raw=re.split(r'[—–]|\s-\s',raw,1)[-1]
        raw=re.sub(r'\([^()]*\)','',raw)
    if kind=='observe' and reported:
        existential=re.search(r'(.+?)(?:은|는|이|가)\s*(?:\d+|'+ '|'.join(sorted(E.NATIVE,key=len,reverse=True))+r')\s*(?:'+E.UNIT+r').*있었',prefix)
        if existential:return existential[1]
        return re.sub(r'(?:각\s*)?(?:\d+|'+ '|'.join(sorted(E.NATIVE,key=len,reverse=True))+r')\s*(?:'+E.UNIT+r')\s*$','',prefix)
    if kind=='agreement':return None
    m=re.search(E.ACTION.get(kind,r'확인|봤|봄|관측'),raw)
    if not m:return None
    value=raw[:m.start()].strip()
    # Predicates in a proposal's quoted complement are hypothetical, not acts.
    if kind=='propose' and re.search(r'자고|도록',value):
        match=re.search(r'(.+?)[을를](?=\s)',value)
        return match[1] if match else None
    value=E.SUBJECT.sub('',value).strip()
    value=re.sub(r'(?:수정|변경)\s*$','',value) if kind=='propose' else value
    return value or None

def variable_domain(c,E):
    m=re.search(r'(.+?)\s+수(?:는|가|를|의|\s|$)',c)
    if m:return heads(m[1].split(':',1)[-1],E)
    subjects=list(E.SUBJECT.finditer(c))
    return (subjects[-1][1],) if subjects else ()

def frame(c,kind,verb,a,targets,state,**kw):
    return {'text':c,'kind':kind,'verb':verb,'actor':a,'targets':tuple(targets),'state':state,**kw}

def unparsed_finite_tokens(c,E):
    unknown=[]
    for word in re.findall(r'[가-힣A-Za-z]+',c):
        if not re.search(r'(?:습니다|니다|했다|한다|했어요|해요|어요|아요|있죠|없죠|함|됨|임)$',word):continue
        if word in E.FUNCTION:continue
        lexical=any(m.start()==0 and re.match(r'했|하|해|합|됐|되|졌|들었|들|었|았|습니다|음|다|요|지',word[m.end():]) for pat in E.ACTION.values() for m in re.finditer(pat,word))
        grammatical=re.match(r'미확인|예정|모름|모르|모릅|있|없|확인|관측|봤|보았|합의|담당|맡|완료|끝냈|마쳤|감사|안녕|알려|부탁|요청|진행|수행|실시|않|아닙|아니',word)
        state_copula=bool(re.fullmatch(r'상태(?:입니다|이다|예요)',word) and re.search(r'(?:않은|아닌|미확인|예정인|된)\s+상태',c))
        if not lexical and not grammatical and not state_copula:unknown.append(word)
    return unknown

def local_state(c,kind,E):
    main=re.sub(r'\([^()]*\)','',c) if c.startswith('자료:') else c
    if re.search(r'지\s*않은\s*것은?\s*아',main):return 'positive'
    if re.search(r'(?:주실\s*수\s*있을까요|주시겠어요|주시겠습니까|주세요|주십시오|할까요|부탁드립니다|요청드립니다)\s*$',main):return 'request'
    if kind=='scheduled_check':return 'future'
    if re.match(r'^미확인\s*:',main) or re.search(r'(?:모름|모르[가-힣]*|모릅[가-힣]*|몰라[가-힣]*|미확인(?:입니다|이다|임)?)\s*$',main):return 'unknown'
    if kind=='agreement' and re.search(r'합의\s*안\s*된',main):return 'negative'
    if re.search(r'(?:예정|계획)(?:입니다|이다|임)?\s*$',main):return 'future'
    if re.search(r'(?:않|못|아니|아닙)[가-힣]*\s*$|(?:않은|아닌)\s*상태(?:입니다|이다)?\s*$|없(?:습니다|다|음|었[가-힣]*)\s*$',main):return 'negative'
    return 'positive'

def parse(c,E,names,source=False):
    if E.identifier_clause(c):return [],'file-identifiers'
    if shared_scope_opaque(c):return [],'unparsed shared predicate scope'
    if re.fullmatch(r'안녕하세요|감사합니다|감사드립니다|감사해요',c):return [],'speech-act'
    if any(not name.startswith('@') and re.fullmatch(re.escape(name)+r'(?:\(가상\))?\s*님',c) for name in names):return [],'speech-act'
    if re.search(r'하고\s+있|[가-힣]+\s*중(?:$|입니다|이다)',c):return [],'unparsed progressive aspect'
    main=re.sub(r'\([^()]*\)','',c) if c.startswith('자료:') else c
    parameter=bool(re.match(r'^(?:글자 수|문항|지원 직무|프로젝트|기간|수신자|문의 경로|목적)\s*:',c))
    if parameter:return [],'metadata'
    unresolved=unparsed_finite_tokens(main,E)
    if unresolved:return [],'unparsed finite predicates: '+', '.join(unresolved)
    props=E.propositions(c,names)
    if ':' in c:
        value=c.split(':',1)[1]
        value_kinds={kind for kind,_ in E.predicate_actions(value)}
        props=[p for p in props if p['kind'] not in ROLE or p['kind'] in value_kinds]
    if source and props and possible_nominal_coordination(c):return [],'unparsed possible compound-noun/coordination boundary'
    if '담당' in c and any(p['kind'] in STATE for p in props):return [],'unparsed epistemic state versus responsibility'
    # Quoted/reported inner predicates are covered as a payload, not author acts.
    report=bool(re.search(r'다는|라는|었던',c))
    observations=[p for p in props if p['kind']=='observe']
    if report and E.numbers(c) and re.search(r'있었',c):observations=[{'kind':'observe','state':'positive'}]
    if c.startswith('관측:'):observations=[{'kind':'observe','state':'positive'}]
    if observations:
        if report:
            prefix=re.split(r'다는|라는|었던',c,1)[0]
            if any(not a.startswith('entity:') for _,a in E.actor_mentions(prefix,names)):return [],'unparsed reported observer/actor scope'
        if any(p['kind'] in ROLE for p in props):return [],'unparsed mixed observation and action'
        obj=object_phrase(c,'observe','observe',E)
        target=heads(obj or '',E)
        if not target:
            m=re.search(r'([가-힣A-Za-z]+)\s*(?:\d+|'+ '|'.join(sorted(E.NATIVE,key=len,reverse=True))+r')\s*(?:'+E.UNIT+r')',c)
            if m:target=(E.root(m[1]),)
        payload=()
        if report:
            prefix=re.split(r'다는|라는|었던',c,1)[0]
            inner=[(k,m) for k,m in E.predicate_actions(prefix)]
            if len(inner)!=1:return [],'unparsed reported payload'
            k,m=inner[0];inner_obj=object_phrase(prefix,k,lemma(m[0]),E)
            if not inner_obj:return [],'unparsed reported target'
            payload=(k,lemma(m[0]),heads(inner_obj,E),E.polarity(prefix))
        return [frame(c,'observe','observe',actor(c,'observe',names,E,source),target,local_state(c,'observe',E),reported=report,payload=payload)],None
    roles=[p for p in props if p['kind'] in ROLE]
    if roles:
        explicit={a for _,a in E.actor_mentions(c,names) if not a.startswith('entity:')}
        if len(explicit)>1:return [],'unparsed multiple explicit actors'
        if not re.search(r'됐|되었|됩니다|바뀌|[어아]졌',c) and re.search(r'[가-힣A-Za-z]+(?:와|과|및)\s+[가-힣A-Za-z]+(?:이|가|은|는)(?=\s)',c):return [],'unparsed coordinated actors'
    if roles and re.search(r'됐|되었|됩니다|바뀌|[어아]졌',c) and re.search(r'에게|에\s*의해|에\s*의하여|로부터',c):return [],'unparsed explicit passive agent'
    if roles:
        kinds={p['kind'] for p in roles}
        all_mentions=sorted([(k,m) for k,m in E.predicate_actions(c) if k in ROLE],key=lambda pair:pair[1].start())
        # A bare event noun before another action's predicate is an argument,
        # not an asserted performance of that earlier event (e.g. event review).
        compound_argument=False
        if len(all_mentions)==2:
            first,last=all_mentions
            gap=c[first[1].end():last[1].start()]
            if re.fullmatch(r'\s*(?:을|를|의)?\s*',gap):kinds={last[0]};compound_argument=True
        hypothetical=kinds=={'propose'} and bool(re.search(r'자고|도록',c)) and all(re.match(r'(?:하)?자고|도록',c[m.end():]) for k,m in all_mentions if k!='propose')
        shared_nominal=len(all_mentions)>1 and all(re.fullmatch(r'\s*·\s*',c[a[1].end():b[1].start()]) for a,b in zip(all_mentions,all_mentions[1:]))
        if len(all_mentions)>1 and not compound_argument and not hypothetical and not shared_nominal:return [],'unparsed multiple action predicates'
        if len(kinds)!=1:return [],'unparsed multi-predicate action'
        kind=next(iter(kinds));mentions=[m for k,m in all_mentions if k==kind]
        if len(mentions)>1 and not shared_nominal:return [],'unparsed repeated action predicates'
        extra_states=[p for p in props if p['kind'] in STATE and p['kind'] not in ('find','exist')]
        field_agreement=':' in c and extra_states and all(p['kind']=='agreement' for p in extra_states)
        if extra_states and not field_agreement:return [],'unparsed mixed action and state'
        verbs=sorted(set(lemma(m[0]) for m in mentions))
        if kind=='propose':verbs=['제안']
        endings={'','했습니다','했다','했음','했죠','하고','했고','했으며','합니다','한다','함','습니다','다','음','됐습니다','됐다','됐음','됨','되었습니다','되었다','됩니다','하였습니다','하였음'}
        for mention in mentions:
            tail=c[mention.end():].split()[0] if c[mention.end():].split() else ''
            tail=tail.split('·',1)[0]
            rest=c[mention.end():]
            nominal=tail in {'을','를','은','는','이','가'} and bool(re.search(r'진행|담당|수행|실시|완료|마쳤|끝냈',rest))
            courteous=tail=='해' and bool(re.search(r'주셔서.*감사',rest))
            negative=tail.startswith('하지') and bool(re.search(r'않|못',rest))
            future=tail=='할' and bool(re.search(r'(?:예정|계획)(?:입니다|이다|임)?$',rest.strip()))
            reported_completion=tail.startswith('완료했다고') and bool(re.search(r'알려.*감사',rest))
            if tail not in endings and not (nominal or courteous or negative or future or reported_completion):return [],'unparsed action inflection'
        last=mentions[-1] if mentions else None
        if last and re.search(r'지\s*않은|다는|라는|했던|었던',c[:last.start()]):return [],'unparsed nested predicate scope'
        out=[]
        for verb in verbs:
            obj=object_phrase(c,kind,verb,E)
            ts=heads(obj or '',E,kind)
            # A verb noun used as an event argument is not a new entity.
            if obj and any(re.fullmatch(pat,clean_phrase(obj,E)) for pat in E.ACTION.values()):
                event=next(k for k,pat in E.ACTION.items() if re.fullmatch(pat,clean_phrase(obj,E)))
                ts=('@event:'+event,)
            out.append(frame(c,kind,verb,actor(c,kind,names,E,source),ts,local_state(c,kind,E),proposed=tuple(re.findall(r'([가-힣]+?)(?:자고|도록)',c)) if kind=='propose' else ()))
        if field_agreement:
            out.extend(frame(c,'agreement','agreement',None,f['targets'],extra_states[0]['state']) for f in out[:1])
        return out,None if out else 'unparsed action noun'
    typed=[p for p in props if p['kind'] in STATE]
    if typed:
        # State scopes have no acting agent. A request is not a completed event.
        scheduled_alias={p['kind'] for p in typed}<={'effect','scheduled_check'} and bool(re.search(r'확인.*예정',c)) and not re.search(r'지만|는데|으나',c)
        if len({p['kind'] for p in typed})>1 and ':' not in c and not scheduled_alias and not all(p['state']=='request' for p in typed):return [],'unparsed mixed state predicates'
        out=[]
        for p in typed:
            kind=p['kind'];state=local_state(c,kind,E)
            if kind=='scheduled_check':ts=tuple(sorted(v for v in E.numbers(c) if re.fullmatch(r'\d{4}-\d{2}-\d{2}',v)))
            elif kind in ('presence','exist'):
                m=re.search(r'(.+?)(?:은|는|이|가)(?=\s)',main)
                value=m[1] if m else re.sub(r'\s*(?:각\s*)?(?:\d+|'+ '|'.join(sorted(E.NATIVE,key=len,reverse=True))+r')\s*(?:'+E.UNIT+r').*$','',main.split(':',1)[-1])
                ts=heads(value,E)
            elif kind=='agreement':ts=heads(object_phrase(c,'agreement','agreement',E) or '',E)
            else:
                ts=tuple(sorted(set(p.get('topic',[])) - {'변경','모집','마감'}))
                if re.search(r'(?:^|\s)수(?:는|를|가|의|\s|$)',c):ts=('수',)
                elif '효과' in c:ts=('효과',)
            if kind=='effect' and re.search(E.ACTION['verify'],c):ts=heads(object_phrase(c,'verify','검증',E) or '',E)
            if kind=='outcome':
                subjects=list(E.SUBJECT.finditer(c));theme=subjects[-1][1] if subjects else object_phrase(c,'outcome','outcome',E)
                ts=heads(theme or '',E)
            if kind=='effect' and not ts:ts=variable_domain(c,E)
            verb=kind
            if kind=='outcome':
                actual=[lemma(m[0]) for k,m in E.predicate_actions(c) if k=='outcome']
                if len(actual)!=1:return [],'unparsed result predicate'
                verb=actual[0]
            out.append(frame(c,kind,verb,None,ts,state,domain=variable_domain(c,E)))
        return out,None
    if re.search(r'(?:입니다|이다|습니다|했다|한다|해요|했어요|있죠|없죠|함|됨|임|요)\s*[?!]?$|하며|한\s+후에',c):
        if re.fullmatch(r'(?:[가-힣A-Za-z]+\s*님\s*)?(?:안녕하세요|감사합니다|감사드립니다|감사해요)[.!?]?',c):return [],'speech-act'
        return [],'unparsed finite proposition'
    return [],'metadata'

def metadata_grounded(c,source,E):
    norm=lambda value:re.sub(r'\s+',' ',re.sub(r'\s*:\s*',':',value)).strip()
    allowed=set()
    for line in source.splitlines():
        allowed.add(norm(line))
        if ':' in line:
            key,value=line.split(':',1);allowed.update((norm(value),norm(key+' '+value)))
            if key.strip()=='자료':
                value=value.split('(',1)[0]
                value=re.sub(r'(?:있음|있습니다|없음|없습니다)\s*$','',value).strip()
                allowed.update((norm(value),norm(key+':'+value)))
    if norm(c) in allowed:return True
    parts=re.split(r'\s*·\s*(?=기간)|\s+(?=기간\s*:)',c)
    return len(parts)>1 and all(norm(part) in allowed for part in parts)

def title_grounded(c,source,frames,E):
    if not c.startswith('제목:') or re.search(r'했습니다|습니다|입니다|했다|한다',c):return False
    intents=[line.split(':',1)[1].strip() for line in source.splitlines() if re.match(r'^목적\s*:',line)]
    if not intents:return False
    norm=lambda text:re.sub(r'\s+',' ',text).strip()
    nominals=set()
    for f in frames:
        if f['kind'] in ROLE and f['state']=='positive':
            obj=object_phrase(f['text'],f['kind'],f['verb'],E)
            nominals.add(norm((clean_phrase(obj,E)+' ' if obj else '')+f['verb']))
    parts=re.split(r'(?<=감사)\s*(?:및|와|과)\s*',c.split(':',1)[1].strip())
    for part in parts:
        value=norm(part)
        if any(value in norm(intent) for intent in intents):continue
        speech=re.search(r'\s*(감사|요청)$',value)
        if not speech or not any(speech[1] in intent for intent in intents):return False
        if value[:speech.start()].strip() not in nominals:return False
    return bool(parts)

def asset_scope(c,source,E,index=0,parts=(),source_side=False):
    if not (E.FILE_PATTERN.search(source) or re.search(r'^자료\s*:',source,re.M)):return ()
    if E.identifier_clause(c) or c.startswith('자료:'):return ()
    # Pure availability/count is not an internal-content observation.
    if re.fullmatch(r'[가-힣A-Za-z ·]+(?:은|는|이|가)?\s*(?:각\s*)?\d+장\s*(?:있음|있습니다|없음|없습니다)',c) and not re.search(r'의|에서|에는',c):return ()
    refs=tuple(sorted(set(re.findall(r'(자료|파일|캡처|화면)(?:의|에서|에|은|는|이|가)',c))))
    if re.search(r'다는|라는|었던',c) and not re.search(r'자료[의에]|파일[의에]|캡처[의에]',c):refs=()
    if refs:return refs
    if not source_side and index>0 and E.FILE_PATTERN.search(parts[index-1]):return ('@adjacent-material',)
    return ()

def material_limits(source,body,E,names,source_frames):
    if not (E.FILE_PATTERN.search(source) or re.search(r'^자료\s*:',source,re.M)):return []
    nouns={'자료','파일','캡처','화면'}
    for line in source.splitlines():
        if re.match(r'^자료\s*:',line) or E.FILE_PATTERN.search(line):
            prefix=E.FILE_PATTERN.sub('',line.split('(',1)[0]).split('파일명',1)[0]
            for word in re.findall(r'[가-힣A-Za-z]+',prefix):
                if len(word)>1 and word not in E.FUNCTION and word not in E.NATIVE and not re.search(r'있|없|파일명|자료',word):nouns.update((word,E.root(word)))
    term='|'.join(re.escape(w) for w in sorted(nouns,key=len,reverse=True))
    # Only predicate-final modality is nonassertive. Nouns like 예정 날짜 and
    # 요청 목록 must never disable content checking.
    def nonassertive(c):return bool(re.search(r'(?:확인|검증|열람|읽).*(?:예정(?:입니다|이다|임)?|계획(?:입니다|이다)?|주실\s*수\s*있을까요|부탁드립니다)\s*[?!]?$',c))
    def topic(c):return bool(re.search(r'(?:'+term+r')(?:의|에서는|에서|에는|에|은|는|이|가|를|을)|(?:그|이|해당)\s*(?:자료|파일)|'+E.FILE_PATTERN.pattern,c))
    def availability(c):
        if E.identifier_clause(c):return True
        if c.startswith('자료:') and not re.search(r'(?:'+term+r')(?:의|에서|에|는)\s',c):return True
        return not re.search(r'(?:'+term+r')(?:의|에서|에)',c) and bool(re.fullmatch(r'[가-힣A-Za-z ·]+(?:은|는|이|가)?\s*(?:각\s*)?\d+장\s*(?:있음|있습니다|없음|없습니다)',c))
    def source_observation(c):
        # A report about an inquiry is not an observation of material contents.
        return topic(c) and not availability(c) and not re.search(r'다는|라는|었던',c) and not nonassertive(c)
    grounded={re.sub(r'^관측:\s*','',c) for c in segments(source,E) if source_observation(c)}
    def content_keys(c):
        fs,_=parse(c,E,names)
        refs=tuple(sorted({m[0] for m in re.finditer(term,c)}))
        return {(f['kind'],f['verb'],f['state'],f['targets'],refs) for f in fs if f['kind'] not in ROLE}
    keys=set()
    for c in segments(source,E):
        if source_observation(c):keys.update(content_keys(c))
    out=[];parts=segments(body,E)
    for i,c in enumerate(parts):
        if availability(c) or nonassertive(c):continue
        adjacent=i>0 and bool(E.FILE_PATTERN.search(parts[i-1]))
        reading=bool(re.search(r'확인|검증|읽|열람|봤|보았|보면|관측|보이',c))
        if adjacent and any(f['kind'] in ('presence','exist','outcome') for f in parse(c,E,names)[0]):reading=True
        is_topic=topic(c)
        if not (is_topic or (adjacent and reading)):continue
        if re.sub(r'^관측:\s*','',c) in grounded:continue
        asserted=content_keys(c)
        if asserted and asserted<=keys:continue
        # Source-backed author actions on a screen are distinct from reading it.
        fs,_=parse(c,E,names)
        author_scope=not (E.FILE_PATTERN.search(c) or re.search(r'(?:'+term+r')(?:의|에서|에|은|는)',c))
        if fs and all(f['kind'] in ('modify','build') for f in fs) and author_scope:
            # Direct authored changes go through the closed actor/verb/theme
            # matcher, including wrong parallel targets; they are not asset reads.
            continue
        if fs and all(f['kind'] in ROLE and f['targets'] and all(t in nouns for t in f['targets']) for f in fs):
            grounded_action=True
            for f in fs:
                options=[s for s in source_frames if s['kind']==f['kind'] and s['verb']==f['verb'] and set(s['targets'])==set(f['targets']) and s['state']==f['state']]
                agents={s['actor'] for s in options if s['actor'] is not None}
                if not options or (f['actor'] is not None and f['actor'] not in agents) or (f['actor'] is None and len(agents)!=1):grounded_action=False
            # A new file/location/possessive anchor changes the scope even if
            # an unrelated author action happens to use the same target noun.
            anchored=bool(E.FILE_PATTERN.search(c) or re.search(r'(?:'+term+r')(?:의|에서|에|은|는)',c))
            if grounded_action and not anchored:continue
        # A reported observation retains its own inquiry scope only when there
        # is no file/deictic/asset anchor and no filename adjacency.
        strong=bool(E.FILE_PATTERN.search(c) or re.search(r'자료[의는에을를]|파일[의는에을를]|캡처[의는에을를]',c))
        if re.search(r'다는|라는|었던',c) and not strong and not adjacent:continue
        out.append('material content has no corresponding source observation: '+c)
    return out

def analyze(source,body,E,required=None):
    names=E.aliases(source);source_parts=segments(source,E);body_parts=segments(body,E)
    src=[];source_unresolved=[]
    for index,c in enumerate(source_parts):
        fs,why=parse(c,E,names,True)
        for f in fs:f['scope']=asset_scope(c,source,E,index,source_parts,True) if f['kind'] not in ROLE else ()
        src.extend(fs)
        if why and why.startswith('unparsed'):source_unresolved.append({'text':c,'reason':why})
    # Explicit actor/role metadata can resolve an otherwise omitted theme of
    # that same actor's event; multiple possible themes remain unresolved.
    role_targets=defaultdict(set)
    for f in src:
        if f['kind'] in ROLE and f['actor'] is not None and f['targets'] and ':' in f['text']:role_targets[(f['actor'],f['kind'])].add(f['targets'])
    extra=[]
    for f in src:
        if f['kind'] in ROLE and not f['targets']:
            options=role_targets[(f['actor'],f['kind'])]
            if len(options)==1:extra.append(dict(f,targets=next(iter(options)),basis='unique explicit role theme'))
    # An explicit source event followed by a targetless application can refer
    # to that event; this does not give it the targets of unrelated observations.
    for prior,current in zip(source_parts,source_parts[1:]):
        left=[f for f in src if f['text']==prior and f['kind'] in ROLE]
        right=[f for f in src if f['text']==current and f['kind'] in ROLE and not f['targets']]
        if len(left)==1:
            for f in right:extra.append(dict(f,targets=('@event:'+left[0]['kind'],),basis='source-adjacent event reference'))
    src+=extra
    actors=defaultdict(set)
    for f in src:
        if f['actor'] is not None:actors[(f['kind'],f['verb'])].add(f['actor'])
    entities=set()
    for f in src:
        if f['kind'] in ROLE or f['kind'] in ('observe','presence','exist'):entities.update(t for t in f['targets'] if not t.startswith('@'))
    failures=[];unknown=[];coverage=[];body_frames=[]
    canon=lambda c:re.sub(r'\s+',' ',c).strip()
    literals={canon(c) for c in source_parts}
    material=material_limits(source,body,E,names,src)
    material_clauses={message.split(': ',1)[1] for message in material}
    for index,c in enumerate(body_parts):
        if c in material_clauses:
            coverage.append({'text':c,'status':'undecided','reason':'material content is not a source observation'});continue
        fs,why=parse(c,E,names)
        if not fs:
            if canon(c) in literals:coverage.append({'text':c,'status':'source-literal'});continue
            if why in ('file-identifiers','speech-act'):
                coverage.append({'text':c,'status':why});continue
            if why=='metadata' and metadata_grounded(c,source,E):
                coverage.append({'text':c,'status':'source-field-literal','basis':'unchanged provided field value'});continue
            if title_grounded(c,source,src,E):
                coverage.append({'text':c,'status':'nonassertive','basis':'declared editorial intent and source event nominal'});continue
            unknown.append('closed unparsed clause: '+c);coverage.append({'text':c,'status':'undecided','reason':why});continue
        for f in fs:
            f['scope']=asset_scope(c,source,E,index,body_parts) if f['kind'] not in ROLE else ()
            body_frames.append(f)
            if f['kind'] in ROLE or f['kind']=='observe':
                if f['actor'] is None:
                    options=actors[(f['kind'],f['verb'])]
                    if len(options)==1:f['actor']=next(iter(options))
                if f['actor'] is None:
                    if canon(c) in literals:coverage.append(dict(f,status='source-literal'));continue
                    unknown.append('closed unresolved subject/actor: '+c);coverage.append(dict(f,status='undecided'));continue
            options=[s for s in src if s['kind']==f['kind'] and s['verb']==f['verb']]
            if f['kind'] in ('effect','agreement','scheduled_check') and not f['targets']:
                themes={s['targets'] for s in options if s['state']==f['state'] and s['targets']}
                if len(themes)==1:f['targets']=next(iter(themes))
            if f.get('payload'):
                payloads=[s for s in options if s.get('payload')==f['payload']]
                if not payloads:
                    same_inner=[s for s in options if s.get('payload') and s['payload'][:3]==f['payload'][:3]]
                    if same_inner:failures.append('closed reported polarity/status changed: '+c)
                    else:unknown.append('closed unmatched reported payload: '+c)
                    coverage.append(dict(f,status='failed' if same_inner else 'undecided'));continue
                options=payloads
            if f.get('proposed'):
                payloads=[s for s in options if s.get('proposed')==f['proposed']]
                if not payloads:
                    unknown.append('closed unmatched proposed action content: '+c);coverage.append(dict(f,status='undecided'));continue
                options=payloads
            scoped=[s for s in options if s.get('scope',())==f.get('scope',())]
            if options and not scoped:
                unknown.append('closed unmatched material scope: '+c);coverage.append(dict(f,status='undecided'));continue
            options=scoped
            if f['kind'] in ('effect','outcome') and f.get('domain') and options and all(s.get('domain') for s in options):
                scoped_variables=[s for s in options if s.get('domain')==f['domain']]
                if not scoped_variables:
                    unknown.append('closed unmatched state variable: '+c);coverage.append(dict(f,status='undecided'));continue
                options=scoped_variables
            if f['state']=='request':
                # A nonassertive request has no completed action/assignment. Its
                # subject must still be a variable grounded in the source.
                candidates=[s for s in src if s['kind'] in ('effect','scheduled_check','agreement') and s.get('scope',())==f.get('scope',())]
                if any(set(s['targets'])==set(f['targets']) for s in candidates):coverage.append(dict(f,status='nonassertive',basis='source pending variable'));continue
            matches=[s for s in options if s['actor']==f['actor'] and s['state']==f['state'] and set(s['targets'])==set(f['targets']) and (f['kind'] not in ('effect','outcome') or not s.get('domain') or not f.get('domain') or s.get('domain')==f.get('domain'))]
            # Each coordinate must have its own source relationship. Never use
            # only the final head or mix one actor's verb with another's object.
            if not matches and f['targets']:
                per_target=[any(s['actor']==f['actor'] and s['state']==f['state'] and t in s['targets'] for s in options) for t in f['targets']]
                if all(per_target):matches=[s for s in options if s['actor']==f['actor'] and s['state']==f['state']]
            if matches and '알려' in c and f['kind'] in ROLE and not any('알려' in match['text'] for match in matches):
                unknown.append('closed ungrounded communication event: '+c);coverage.append(dict(f,status='undecided'));continue
            if matches:coverage.append(dict(f,status='mapped',source=[s['text'] for s in matches]));continue
            if canon(c) in literals:coverage.append(dict(f,status='source-literal'));continue
            same_argument=[s for s in options if s['actor']==f['actor'] and set(s['targets'])==set(f['targets'])]
            if same_argument and not any(s['state']==f['state'] for s in same_argument):
                failures.append('closed polarity/status changed: '+c);coverage.append(dict(f,status='failed'));continue
            if f['kind']=='outcome' and f['state']=='positive' and any(s['kind']=='effect' and s['state'] in ('negative','unknown','future') and f.get('domain') and s.get('domain')==f.get('domain') for s in src):
                failures.append('closed unverified result contradicts source status: '+c);coverage.append(dict(f,status='failed'));continue
            wrong=[t for t in f['targets'] if t in entities and not any(s['actor']==f['actor'] and s['state']==f['state'] and t in s['targets'] for s in options)]
            if wrong and options:failures.append('closed actor/verb/target relation changed: '+repr((f['actor'],f['verb'],tuple(wrong))))
            elif options and f['targets'] and any(s['targets']==f['targets'] and s['actor']!=f['actor'] for s in options):failures.append('closed actor changed: '+c)
            else:unknown.append('closed unmatched action/state clause (unresolved paraphrase): '+c)
            coverage.append(dict(f,status='failed' if wrong and options else 'undecided'))
    unknown+=material
    # Preserve required roles and negative/pending states without treating an
    # unresolved body paraphrase as a proven omission.
    required_frames=[]
    for c in segments(required if required is not None else source,E):
        fs,why=parse(c,E,names,True);required_frames.extend(fs)
        if why and why.startswith('unparsed') and canon(c) not in {canon(part) for part in body_parts}:
            unknown.append('closed required unresolved source clause not preserved literally: '+c)
    for f in required_frames:
        if f['kind'] in ROLE and f['actor'] is not None:
            if not any(b['kind']==f['kind'] and b['actor']==f['actor'] for b in body_frames):
                (unknown if unknown else failures).append('closed required actor/action not preserved: '+f['text'])
        if f['state'] in ('negative','unknown','future'):
            if not any(b['kind']==f['kind'] and (b['state']==f['state'] or (f['state']=='future' and b['state'] in ('negative','unknown')) or (f['kind']=='agreement' and b['state']=='request')) for b in body_frames):
                (unknown if unknown else failures).append('closed required negative/pending state not preserved: '+f['text'])
    return {'failures':list(dict.fromkeys(failures)),'unknown':list(dict.fromkeys(unknown)),'coverage':coverage,'source_propositions':src,'source_unresolved':source_unresolved,'material_findings':material}
