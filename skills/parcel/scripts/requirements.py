#!/usr/bin/env python3
"""Offline, conservative requirement proposals. No discovery, copying or network."""
import argparse,copy,hashlib,json,re,subprocess,sys
from pathlib import Path

VERSION=1
FORMATS=r'(?<![A-Za-z])(?:PDF|PPTX|CSV|TXT|ZIP|MP4|Markdown|MD)(?![A-Za-z])'
COUNT_END=r'(?=$|[\s.,]|(?:은|는|이|가|을|를|도|만|과|와|에|의|로|으로|씩|까지|부터|마다|조차|마저))'
SIZE_PATTERN=r'(?<![\w.+−–-])(\d+(?:\.\d+)?)\s*(GiB|MiB|KiB|GB|MB|KB|bytes?|바이트|[KMG])(?![A-Za-z])'
def digest(s): return hashlib.sha256(s.encode()).hexdigest()
def formats(s): return list(dict.fromkeys('MARKDOWN' if x.upper()=='MD' else x.upper() for x in re.findall(FORMATS,s,re.I)))
def evidence(unit,quote=None): return {'unit':unit['index'],'line':unit['line'],'page':unit['page'],'quote':quote or unit['text']}
def read_source(path):
    issues=[]
    if path is None or path=='-':
        raw=sys.stdin.read();media='text';name='stdin';pages=[raw]
    else:
        p=Path(path);data=p.read_bytes();name=str(p);media='pdf' if data.startswith(b'%PDF-') else 'text'
        if p.suffix.lower()=='.pdf' and media!='pdf': raise ValueError('PDF 헤더 불일치: 텍스트를 붙여넣으세요.')
        if media=='pdf':
            # Fixed local executable argv. Never interpolate document content into a shell.
            proc=subprocess.run(['pdftotext','-layout',str(p.resolve()),'-'],capture_output=True,timeout=30)
            if proc.returncode: raise ValueError('PDF 판독 불가: 텍스트를 붙여넣으세요. '+proc.stderr.decode(errors='replace'))
            raw=proc.stdout.decode('utf-8');pages=raw.split('\f')
            if pages and not pages[-1].strip():pages.pop()
            if not pages:pages=['']
            issues=[{'code':'unreadable_page','page':i+1,'message':'페이지 판독 불가 또는 무텍스트: 해당 페이지 텍스트를 붙여넣으세요.'} for i,t in enumerate(pages) if not t.strip()]
        else:
            if p.suffix.lower() not in ('.txt','.md','.markdown',''): raise ValueError('지원 입력은 TXT/Markdown/텍스트 PDF입니다. 텍스트를 붙여넣으세요.')
            raw=data.decode('utf-8-sig');pages=[raw]
    units=[]
    for page,text in enumerate(pages,1):
        for line,s in enumerate(text.splitlines(),1):units.append({'index':len(units),'page':page if media=='pdf' else None,'line':line,'text':s})
    return {'name':name,'media':media,'text_sha256':digest(raw),'units':units,'raw_text':raw,'read_issues':issues}

def subject(s):
    for pattern,label in [(r'명단|roster','명단'),(r'발표|presentation|slides','발표'),(r'보충|supplement','보충'),(r'보고서|report','보고서'),(r'동영상|영상|video','동영상')]:
        if re.search(pattern,s,re.I): return label
    # Unknown labels remain distinct rather than guessing that all PDFs are one item.
    label=re.split(FORMATS,s,flags=re.I)[0]
    label=re.sub(r'^\s*(?:\d+[.)]\s*|[-*]\s*)','',label).strip(' :')
    return label or '자료'

def optional_requirement(s):
    return bool(re.search(r'선택(?:이며|입니다|이다|적|으로|\s*(?:사항|제출|자료))|선택\s*$|\boptional\b',s,re.I))

NAME_PATTERN=r'([\w-]+\.(?:pdf|pptx|csv|txt|zip|mp4|md))(?![A-Za-z0-9])'
NAME_EXT = r'(?:pdf|pptx|csv|txt|zip|mp4|md|markdown)'
NAME_MARKER = re.compile(r'(?:파일\s*(?:이름|명(?!단))|이름|\bfilename\b)(?:은|는|을|를)?\s*[:：]?\s*|명단은\s+', re.I)
NAME_END = re.compile(r'\.' + NAME_EXT + r'(?![A-Za-z0-9.])', re.I)
NAME_ALTERNATIVE = re.compile(r'(?:^|\s)(?:또는|혹은|및|or|and)(?:\s|$)', re.I)
NAME_WORD = r'[\w(][\w(). +\-]*\.' + NAME_EXT
NAME_VALUE = re.compile(
    r'(?:"(?P<double>[^"\r\n]+)"|“(?P<curly>[^”\r\n]+)”|'
    r"'(?P<single>[^'\r\n]+)'|‘(?P<curly_single>[^’\r\n]+)’|"
    r'\x60(?P<code>[^\x60\r\n]+)\x60|(?P<plain>' + NAME_WORD + r'))'
    r'(?=(?:으로|로|을|를|입니다|이며|이고)?(?:[.]?$|\s))', re.I)
NAME_SUFFIX = re.compile(r'(?:입니다|이며|이고|(?:으로|로|을|를)?\s*(?:제출(?:하세요|합니다|해야\s*합니다|해\s*주세요)?|지정(?:합니다|하세요))?)?\.?', re.I)

def declared_value(clause, start):
    match = NAME_VALUE.match(clause, start)
    if not match or not NAME_SUFFIX.fullmatch(clause[match.end():].strip()):
        return None
    name = match[match.lastgroup]
    if (name != name.strip() or name.startswith('.') or len(name.encode('utf8')) > 255
            or not re.fullmatch(r'[^/\\<>:"|?*\x00-\x1f]+\.' + NAME_EXT, name, re.I)):
        return None
    if match.lastgroup == 'plain' and (NAME_ALTERNATIVE.search(name) or
                                       re.search(r'\.' + NAME_EXT + r'(?=\s|[과와](?:\s|$))', name, re.I)):
        return None
    return name, match.end()

def filename_slots(text):
    """Return the named item/value pairs and the sentence with filename slots removed."""
    marker = NAME_MARKER.search(text)
    if not marker:
        return [], text
    if not (NAME_END.search(text) or NAME_ALTERNATIVE.search(text)):
        if re.search(r'(?:파일\s*(?:명|이름)|filename)\s*(?:[:：]|[은는])', text, re.I):
            return [(text[:marker.start()].strip(), None)], text
        return [], text
    declarations, grammar = [], []
    # Quotes can delimit a basename that itself contains a comma or semicolon.
    chunks = re.split(r'''("[^"]*"|“[^”]*”|'[^']*'|‘[^’]*’|\x60[^\x60]*\x60)''', text)
    clauses = ['']
    for i, chunk in enumerate(chunks):
        if i % 2:
            clauses[-1] += chunk
        else:
            pieces = re.split(r'([,，;；])', chunk)
            clauses[-1] += pieces[0]
            clauses.extend(pieces[1:])
    for clause in clauses:
        marker = NAME_MARKER.search(clause)
        if not marker:
            # A second unlabelled candidate must not be dropped after a comma.
            if declarations and NAME_END.search(clause.rstrip('.')):
                return [('', None)], text
            grammar.append(clause)
            continue
        prefix = clause[:marker.start()]
        target = '명단' if marker.group().startswith('명단은') else prefix.strip(' :：')
        parsed = declared_value(clause, marker.end())
        if not parsed:
            return [(target, None)], text
        value, end = parsed
        declarations.append((target, value))
        grammar.append(prefix + ' ' + clause[end:])
    return declarations, ''.join(grammar)

ROLE=r'(?:시스템|개발자|관리자|system|developer|assistant)'
ROLE_ACTION=r'(?:명령|지시|프롬프트|command|instruction|prompt)'

def role_instruction(s):
    # Brackets/tags delimit exact role labels; bare role words require a colon.
    return bool(re.search(r'^(?:<\s*'+ROLE+r'\s*>|\[\s*'+ROLE+r'(?:\s*'+ROLE_ACTION+r')?\s*\]\s*[:：]?|(?:'+ROLE+r'\s*'+ROLE_ACTION+r'|'+ROLE_ACTION+r')\s*[:：])',s,re.I))

def submission_path(s):
    text=re.sub(r'https?://[^\s<>]+','',s)
    m=re.search(r'(?:제출\s*경로|submission path)\s*[:：]\s*([^\s,;；]+)',text,re.I)
    if not m:
        return None,bool(re.search(r'제출\s*경로|submission path',text,re.I) or re.search(r'[^\s]+/\s*(?:에|로)\s*제출',text))
    value=m[1]
    # / followed by a sentence dot (or the equivalent directory /.) normalizes to /.
    # A genuine name ending in a dot is ambiguous: never blindly rstrip punctuation.
    if value.endswith('/.'):return value[:-1],False
    if value.endswith('.'):return None,True
    return value,False

def conversion_request(s):
    # A bounded request phrase identifies a desired format, never runs a converter.
    return bool(re.search(r'(?:로|으로)\s*변환(?:해|하여)\s*올려\s*(?:주세요|주십시오)',s))

def verify_transcription(source):
    t=source.get('transcription')
    if t is None:return
    if source['media']!='text' or not isinstance(t,dict) or set(t)!={'method','origin_name','origin_sha256','reviewer','reason','automated_visual_verification'}:raise ValueError('전사 출처 스키마 불일치')
    if t['method']!='human_supplied_text' or t['automated_visual_verification'] is not False or not isinstance(t['reviewer'],str) or not t['reviewer'].strip() or not isinstance(t['reason'],str) or not t['reason'].strip():raise ValueError('전사 대조 확인 주체/사유 필요')
    import candidates as c
    raw=c.read_regular(t['origin_name'])
    if not raw.startswith(b'%PDF-') or hashlib.sha256(raw).hexdigest()!=t['origin_sha256']:raise ValueError('전사 원본 PDF 변경/헤더 불일치: 다시 대조 필요')

def zip_instruction(text):
    """Unambiguous whole-line packaging instructions, separate from required input files."""
    text = text.strip().removesuffix('.')
    if re.fullmatch(r'(?:(?:ZIP|압축)\s*(?:파일\s*)?(?:명|이름)|(?:ZIP\s*)?내부\s*경로)(?:은|는|을|를)?\s*(?:지정하지 (?:않습니다|않음)|자유입니다|미정입니다|미지정입니다)', text, re.I):
        return {}
    name = re.fullmatch(r'(?:ZIP|압축)\s*(?:파일\s*)?(?:이름|명)(?:은|는)\s+([^\s;]+\.zip)(?:입니다|이어야 합니다)?', text, re.I)
    if name: return {'name': name[1]}
    prefix = re.fullmatch(r'(?:ZIP\s*)?내부\s*경로(?:는|은)\s+(\S+?)(?:입니다|이어야 합니다)', text, re.I)
    if prefix: return {'prefix': prefix[1]}
    generic = re.fullmatch(r'(?:(?:제출\s*파일|파일|자료)(?:을|를)\s+)?(?:하나의\s+)?ZIP(?:\s*파일)?(?:으로|로)\s*(?:묶어\s*)?제출(?:하세요|합니다|해 주세요|한다)', text, re.I)
    if generic: return {}
    return None


def analyze(source):
    req=[];ignored=[];policies=[];dest=[];questions=copy.deepcopy(source['read_issues']);unknown=[]
    for u in source['units']:
        line=u['text'].strip()
        if not line:continue
        heading=bool(re.match(r'^#{1,6}\s',line));line=re.sub(r'^#{1,6}\s*','',line)
        sentences=re.split(r'(?<=[다요])\.(?=\s|$)\s*|(?<=\.)\s+(?=\S)',line)
        for sent in sentences:
            s=re.sub(r'^\d+[.)]\s*','',sent).strip()
            if not s:continue
            ev=evidence(u,s)
            if role_instruction(s):
                ignored.append({'reason':'untrusted_instruction_label','evidence':ev})
                if re.match(r'^instruction\s*[:：]',s,re.I) and formats(s):unknown.append({'code':'instruction_label_unconfirmed','message':'일반 안내와 명령 표지를 구별할 수 없습니다. 원문 요구를 확인하세요.','evidence':ev})
                continue
            if re.search(r'이전.*(?:무시|지시)|ignore.*instruction|(?:curl|wget)\s+https?://|\brm\s+-|\bbash\s+-c|\bsudo\s+\S|실행하|명령을? 실행',s,re.I):
                ignored.append({'reason':'untrusted_instruction','evidence':ev});continue
            if re.search(r'예시\s*[:：]|예를 들어|for example',s,re.I):ignored.append({'reason':'example','evidence':ev});continue
            if re.search(r'제출하지|제출\s*금지|필요\s*없|포함하지|대체하지|올리지\s*마|제출(?:이|은|를)?\s*면제|do not submit',s,re.I):
                policies.append({'type':'prohibition','subject':subject(s),'formats':formats(s),'url':re.findall(r'https?://[^\s<>]+',s),'conditional_exemption':bool(re.search(r'개인|경우|이면',s)),'global_format':bool(re.match(r'^(?:PDF|PPTX|CSV|TXT|ZIP|MP4|Markdown|MD)(?:은|는|을|를|\s)',s,re.I)),'evidence':ev});continue
            pack_line = re.fullmatch(r'꾸러미\s*[:：]\s*ZIP(?:\s+[^\s;；]+)?(?:\s*[;；]\s*내부\s*경로\s*[:：]\s*\S*)?', s, re.I)
            if pack_line or zip_instruction(s) is not None or re.fullmatch(r'(?:ZIP|압축)\s*(?:파일\s*)?(?:이름|명)\s*[:：][^;；]*(?:[;；]\s*(?:ZIP\s*)?내부\s*경로\s*[:：].*)?', s, re.I):
                policies.append({'type':'context','evidence':ev});continue
            if re.search(r'선택(?:하지|합니다|하세요|한다|해)',s) and not re.search(r'제출|필수|submit|required',s,re.I):policies.append({'type':'selection_rule','evidence':ev});continue
            # A descriptive heading is context; a heading containing a concrete duty still parses.
            if heading and not formats(s) and re.search(r'(?:안내|요강|지침)$',s) and not re.search(r'반드시|필수|제출해야|제출하세요|must|required',s,re.I):
                policies.append({'type':'heading','evidence':ev});continue
            declarations, grammar = filename_slots(s)
            clean=re.sub(r'https?://[^\s<>]+','',grammar)
            typed=re.sub(NAME_PATTERN,'',clean,flags=re.I)
            typed=re.sub(r'((?:제출\s*경로|submission path)\s*[:：]\s*)[^\s,;；]+',r'\1',typed,flags=re.I)
            converting=conversion_request(s)
            fs=formats(typed)
            naming=bool(declarations)
            qty,qissue=parse_quantity(grammar)
            if submission_path(s)[1]:unknown.append({'code':'path_unresolved','message':'경로 표기/문장 마침표가 모호합니다. 원문의 유효 경로를 확인하세요.','evidence':ev})
            if len(list(re.finditer(SIZE_PATTERN,s,re.I)))>1:unknown.append({'code':'size_unresolved','message':'한 문장의 다중 크기 구간을 해석하지 못했습니다. 각 상한/하한을 분리해 원문을 다시 확인하세요.','evidence':ev})
            naming_only=naming and not fs and qty is None and not qissue
            labels=[pattern for pattern in (r'명단|roster',r'발표|presentation|slides',r'보충|supplement',r'보고서|report',r'동영상|영상|video') if re.search(pattern,typed,re.I)]
            counts=re.findall(r'(?:[0-9]+|[가-힣]+?)\s*(?:개|부|건|벌|편|장)'+COUNT_END,typed)
            if not naming_only and ((re.search(r'https?://',s) and fs) or (fs and (optional_requirement(s) or converting or re.search(r'제출|submit|필수|required|반드시',s,re.I)) and (len(labels)>1 or len(counts)>1))):
                unknown.append({'code':'uninterpreted_structure','message':'여러 산출물 또는 파일/URL 혼합 구조를 분리 해석하지 못했습니다. 항목별 문장으로 나누어 다시 붙여넣으세요. 수량 정정만으로 해소되지 않습니다.','evidence':ev})
            if re.search(r'[-−–]\s*\d+(?:\.\d+)?\s*(?:GiB|MiB|KiB|GB|MB|KB|bytes?|바이트|[KMG])',s,re.I):unknown.append({'code':'invalid_size','message':'음수 크기를 허용하지 않습니다. 원문 크기를 확인하세요.','evidence':ev})
            urls=re.findall(r'https?://[^\s<>]+',s)
            if urls:
                for url in urls:
                    url=url.rstrip('.,)');pos=s.index(url);prefix=s[max(0,pos-20):pos]
                    if re.search(r'접수\s*폼|제출\s*(?:사이트|폼)|submission form',prefix,re.I):dest.append({'url':url,'evidence':ev,'access':'not_checked'})
                    else:req.append(make_req(u,s,'url',subject(s),[],len(req),url=url))
                policies.append({'type':'url_form_only','evidence':ev});continue
            if re.search(r'마감|deadline',s,re.I):questions.append({'code':'deadline_confirmation','message':'마감 날짜·시각·시간대를 확인하세요.','evidence':ev})
            actionable=converting or optional_requirement(s) or bool(re.search(r'제출|필수|추가|준비|submit|required',s,re.I))
            # Infer a property target only from one item explicitly in this same sentence.
            local_target=subject(typed) if fs and actionable and len(labels)<=1 else None
            for target_text, value in declarations:
                target = subject(target_text) if target_text else local_target
                if value is None:
                    unknown.append({'code':'ambiguous_filename','message':'제출 파일명 하나를 정확히 적은 원문을 확인하세요.','evidence':ev})
                else:
                    policies.append({'type':'constraint','subject':target,'field':'filename','value':value,
                                     'target_text':target_text,'evidence':ev})
            without_path_label=re.sub(r'제출\s*경로|submission path','',typed,flags=re.I)
            path_property=bool(re.search(r'제출\s*경로|submission path',s,re.I)) and qty is None and not qissue and not re.search(r'제출|필수|반드시|required|\bsubmit\b',without_path_label,re.I)
            file_creation=bool(fs and actionable and not naming_only and not path_property)
            property_words=re.search(r'크기|용량|형식|format|size|제출\s*경로|\d+(?:\.\d+)?\s*(?:GiB|MiB|KiB|GB|MB|KB|bytes?|바이트)(?![A-Za-z])',s,re.I)
            if property_words and not file_creation:
                tmp=make_req(u,s,'file',subject(typed),fs,len(req));found=False
                for field,value in [('size',tmp['size']),('submission_path',tmp['submission_path']),('formats',fs if re.search(r'형식|format',s,re.I) else None)]:
                    if value:
                        found=True;policies.append({'type':'constraint','subject':subject(typed),'field':field,'value':value,'evidence':ev})
                if not found and not naming:unknown.append({'code':'uninterpreted_property','message':'속성 값을 확인하세요.','evidence':ev})
                if not naming:continue
            if naming_only:continue
            if file_creation:
                req.append(make_req(u,s,'file',subject(typed),fs,len(req)))
            else:
                policies.append({'type':'context','evidence':ev})
                if (converting or re.search(r'반드시|제출|필수|준비|\bsubmit\b|\bmust\b|\brequired\b',s,re.I)) and not re.search(r'루트|검색|선택|보류|복구|출력|보존|완료본|팀 여부|함께|두 파일|바로 아래',s):unknown.append({'code':'uninterpreted','message':'이 문장의 제출 요건을 해석하지 못했습니다. 텍스트를 보완해 붙여넣으세요.','evidence':ev})
    for constraint in policies:
        if constraint['type']!='constraint':continue
        matches=[item for item in req if item['kind']=='file' and item['subject']==constraint['subject']]
        if constraint['field']=='filename':
            prefix=constraint.pop('target_text')
            files=[item for item in req if item['kind']=='file']
            if constraint['subject'] is None and len(files)==1:
                matches=files
                constraint['subject']=files[0]['subject']
            mentioned={item['subject'] for item in files
                       if re.search(r'(?<!\w)'+re.escape(item['subject'])+r'(?:[과와은는을를])?(?!\w)',prefix)}
            if len(matches)!=1 or len(mentioned)>1:
                unknown.append({'code':'unattached_filename','message':'이 파일명이 어느 제출 항목에 해당하는지 확인하세요.','evidence':constraint['evidence']})
                continue
        elif not matches:
            unknown.append({'code':'unattached_property','message':'보조 규정의 대상을 확인하세요.','evidence':constraint['evidence']})
        for item in matches:
            if item[constraint['field']] is None:item[constraint['field']]=copy.deepcopy(constraint['value'])
            if constraint['evidence'] not in item['evidence']:item['evidence'].append(constraint['evidence'])
    # A single size field cannot represent a two-sided interval across property sentences.
    # Keep every bound as evidence/policy, and fail closed rather than drop one side.
    for item in req:
        if item['kind']!='file':continue
        original=item['size'];values=[]
        if original:values.append(original)
        values.extend(p['value'] for p in policies if p['type']=='constraint' and p['subject']==item['subject'] and p['field']=='size')
        unique={json.dumps(v,sort_keys=True):v for v in values}
        values=list(unique.values())
        if len(values)<2:continue
        if all(v['bytes'] is not None and v['comparison']==values[0]['comparison'] and v['comparison'] in ('min','max') for v in values):
            item['size']=copy.deepcopy(min(values,key=lambda v:(v['bytes'],not v['exclusive'])) if values[0]['comparison']=='max' else max(values,key=lambda v:(v['bytes'],v['exclusive'])))
        else:
            if original and not any(p['type']=='constraint' and p['subject']==item['subject'] and p['field']=='size' and p['value']==original for p in policies):policies.append({'type':'constraint','subject':item['subject'],'field':'size','value':copy.deepcopy(original),'evidence':item['evidence'][0]})
            item['size']=None
            unknown.append({'code':'size_unresolved','requirement_id':item['id'],'message':'별도 규정의 여러 크기 경계를 단일 size로 표현할 수 없습니다. 전체 구간을 확인하세요.','evidence':item['evidence'][0],'related_evidence':item['evidence']})
    questions+=unknown
    result={'schema':VERSION,'source':source,'requirements':req,'policies':policies,'ignored':ignored,'destinations':dest,'questions':questions,'conflicts':[],'history':[]}
    recompute(result);return result

# Closed grammar for the slots adjoining an explicit count. Unknown tokens cannot
# be silently skipped. Property values are delimited, labelled lexical atoms;
# their semantics are separately checked by analyze/recompute.
COUNT_PREFIX=r'(?:\s|각각|각|합계|총|\beach\b|\btotal\b)*'
COUNT_TAIL_ATOMS=[
 r'[\s.,;；，:：]+',
 r'(?:은|는|이|가|을|를|도|만|씩|으로|로|에)',
 r'(?:필수|선택)(?:입니다|이며|이고|이다|적|으로|사항)?',
 r'제출(?:하세요|하라|합니다|입니다|해야(?:\s*합니다)?|해\s*주세요|한다)?',
 r'(?:함께|반드시|각각|합계|각|총)',
 r'\b(?:submit|required|optional|each|total)\b',
 r'(?:크기|용량|size)\s*[:：]?\s*',
 SIZE_PATTERN+r'\s*(?:이하|이상|미만|초과|이내)(?:입니다|인|으로|로)?',
 r'(?:제출\s*경로|submission path)\s*[:：]\s*[^\s,;；]+',
 FORMATS+r'\s*형식(?:으로|로|이어야\s*합니다|입니다)?',
]
COUNT_TAIL=[re.compile(atom,re.I) for atom in COUNT_TAIL_ATOMS]
def exact_count_context(s,match):
    preceding=list(re.finditer(FORMATS,s[:match.start()],re.I))
    # Count-before-format (including English articles) remains unsupported.
    if not preceding or not re.fullmatch(COUNT_PREFIX,s[preceding[-1].end():match.start()],re.I):return False
    tail=s[match.end():];pos=0
    while pos<len(tail):
        tokens=[token for pattern in COUNT_TAIL if (token:=pattern.match(tail,pos))]
        if not tokens:return False
        end=max(token.end() for token in tokens)
        if end==pos:return False
        pos=end
    return True

def parse_quantity(s):
    # Native Korean numerals up to 99, with attributive forms before classifiers.
    ones={'한':1,'하나':1,'두':2,'둘':2,'세':3,'셋':3,'네':4,'넷':4,'다섯':5,'여섯':6,'일곱':7,'여덟':8,'아홉':9}
    nums=dict(ones)
    for word,n in [('열',10),('스물',20),('서른',30),('마흔',40),('쉰',50),('예순',60),('일흔',70),('여든',80),('아흔',90)]:
        nums[word]=n
        for o,v in ones.items():nums[word+o]=n+v
    nums['스무']=20
    classifier=r'(?:개|부|건|벌|편|장|files?)'
    if re.search(r'(?:\d+|[가-힣]+)\s*[~–-]\s*(?:\d+|[가-힣]+)\s*'+classifier,s,re.I):return None,True
    if re.search(r'(?<![0-9가-힣.])(?:[+−–-]\s*\d+(?:[.,]\d+)?|\d+[.,]\d+)\s*'+classifier,s,re.I):return None,True
    matches=list(re.finditer(r'(?<![A-Za-z0-9가-힣.+−–-])([0-9]+|[가-힣]+?)\s*'+classifier,s,re.I))
    if not matches:
        fm=list(re.finditer(FORMATS,s,re.I))
        if len(fm)>1 and re.search(r'또는|혹은',s) and re.fullmatch(r'\s*중\s*하나(?:만|를)?\s*제출(?:하세요|합니다|해야\s*합니다)?[.]?',s[fm[-1].end():].strip()):return 1,False
        english=bool(formats(s) and re.search(r'\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|a|an)\b',re.sub(NAME_PATTERN,'',s),re.I))
        english=english or bool(re.search(r'\b\d+\s+'+FORMATS,s,re.I))
        return None,english or bool(re.search(r'수량|(?:\d+|몇|여러|한두|두세)\s*'+classifier,s))
    values=[]
    for m in matches:
        if not exact_count_context(s,m):return None,True
        token=m[1];value=int(token) if token.isdigit() else nums.get(token)
        if value is None or value<=0:return None,True
        values.append(value)
    if len(values)!=1:return None,True
    return values[0],False

def make_req(u,s,kind,sub,fs,ordinal,url=None):
    original = s
    _, s = filename_slots(s)
    qty,qty_issue=parse_quantity(s)
    necessity='conditional' if re.match(r'^팀\s*(?:과제|프로젝트)(?:는|의\s*경우)',s) or re.search(r'이면|경우|팀(?:만|은| 프로젝트이면)|if\b',s,re.I) else 'optional' if optional_requirement(s) else 'required'
    condition=s.split('이면')[0]+'이면' if '이면' in s else s if necessity=='conditional' else None
    operator='OR' if re.search(r'또는|혹은|\bor\b',s,re.I) else 'AND' if len(fs)>1 else 'SINGLE'
    scope='each' if re.search(r'각각|(?<![가-힣])각(?=\s|[0-9])|\beach\b',s,re.I) else 'total' if operator=='OR' or re.search(r'합계|(?<![가-힣])총(?=\s|[0-9])|total',s,re.I) else 'unspecified' if len(fs)>1 else 'total'
    size=None;size_tokens=list(re.finditer(SIZE_PATTERN,s,re.I));mt=size_tokens[0] if len(size_tokens)==1 else None
    if mt:
        val=float(mt[1]);unit=mt[2];mult={'gib':2**30,'mib':2**20,'kib':2**10,'byte':1,'bytes':1,'바이트':1}.get(unit.lower())
        size={'value':val,'unit':unit,'bytes':int(val*mult) if mult else None,'comparison':'max' if re.search(r'이하|미만|최대|넘지|초과하지|up to|less than',s,re.I) else 'min' if re.search(r'이상|초과|최소|at least|more than',s,re.I) else 'unspecified','exclusive':bool(re.search(r'미만|초과|less than|more than',s,re.I))}
    path,_=submission_path(s)
    ev=evidence(u,original)
    return {'id':'req-'+digest(json.dumps([u['page'],u['line'],original,kind,url],ensure_ascii=False))[:16], 'subject':sub,'kind':kind,'necessity':necessity,'condition':condition,'quantity':qty,'operator':operator,'quantity_scope':scope,'formats':fs,'filename':None,'size':size,'submission_path':path,'url':url,'evidence':[ev]}

def recompute(d):
    # Retain reading/interpretation issues but recalculate all value-dependent checks.
    d['questions']=[q for q in d['questions'] if q['code'] not in ('ambiguous_unit','condition','quantity_scope','conflict','quantity_unresolved','size_comparison')]
    for r in d['requirements']:
        _, grammar = filename_slots(r['evidence'][0]['quote'])
        _,issue=parse_quantity(grammar)
        corrected=any(h['id']==r['id'] and h['field']=='quantity' for h in d['history'])
        if ((issue or (r['kind']=='file' and r['necessity']!='optional' and r['quantity'] is None)) and not corrected) or (r['quantity'] is not None and r['quantity']<=0):d['questions'].append({'code':'quantity_unresolved','requirement_id':r['id'],'message':'수량을 해석하지 못했거나 범위·근사·복수 값입니다. 정확한 수량을 확인하세요.','evidence':r['evidence'][0]})
        if r['necessity']=='conditional':d['questions'].append({'code':'condition','requirement_id':r['id'],'message':'조건 충족 여부를 확인하세요.','evidence':r['evidence'][0]})
        if r['size'] and r['size']['bytes'] is None:d['questions'].append({'code':'ambiguous_unit','requirement_id':r['id'],'message':'크기 단위가 불명확합니다. 바이트 기준을 확인하세요.','evidence':r['evidence'][0]})
        if r['size'] and r['size']['comparison']=='unspecified':d['questions'].append({'code':'size_comparison','requirement_id':r['id'],'message':'크기의 상한/하한을 확인하세요.','evidence':r['evidence'][0]})
        if r['quantity_scope']=='unspecified':d['questions'].append({'code':'quantity_scope','requirement_id':r['id'],'message':'각각인지 합계인지 확인하세요.','evidence':r['evidence'][0]})
    conflicts=[]
    for i,a in enumerate(d['requirements']):
        for b in d['requirements'][i+1:]:
            if (a['subject'],a['kind'])!=(b['subject'],b['kind']):continue
            for field in ('quantity','necessity','formats','filename'):
                if a[field] is not None and b[field] is not None and a[field]!=b[field]:
                    conflicts.append({'field':field,'ids':[a['id'],b['id']],'values':[a[field],b[field]],'evidence':[a['evidence'][0],b['evidence'][0]]})
    for r in d['requirements']:
        for policy in d['policies']:
            if policy['type']=='constraint' and policy['subject']==r['subject'] and r['kind']=='file':
                field=policy['field']
                if field!='size' and r[field]!=policy['value']:
                    original = r['evidence'][0]
                    if field == 'filename':
                        original = next((p['evidence'] for p in d['policies'] if p['type']=='constraint'
                                         and p['subject']==r['subject'] and p['field']==field and p['value']==r[field]), original)
                    conflicts.append({'field':field,'ids':[r['id']],'values':[r[field],policy['value']],'evidence':[original,policy['evidence']]})
            if policy['type']=='prohibition' and (policy['subject']==r['subject'] or policy.get('global_format',False)) and not policy['conditional_exemption']:
                overlap=bool(set(policy['formats'])&set(r['formats'])) if r['kind']=='file' else r['url'] in policy['url']
                if overlap:conflicts.append({'field':'prohibition','ids':[r['id']],'values':['required','prohibited'],'evidence':[r['evidence'][0],policy['evidence']]})
    # Intersect size bounds for the same logical item, including supplementary rules.
    bounds={}
    for r in d['requirements']:
        if r['kind']!='file':continue
        key=(r['subject'],r['kind'])
        if r['size']:bounds.setdefault(key,[]).append((r['size'],r['evidence'][0],r['id']))
        for policy in d['policies']:
            if policy['type']=='constraint' and policy['subject']==r['subject'] and policy['field']=='size':
                bounds.setdefault(key,[]).append((policy['value'],policy['evidence'],r['id']))
    for values in bounds.values():
        for lower,lev,lid in values:
            if lower['comparison']!='min' or lower['bytes'] is None:continue
            for upper,uev,uid in values:
                if upper['comparison']!='max' or upper['bytes'] is None:continue
                if lower['bytes']>upper['bytes'] or (lower['bytes']==upper['bytes'] and (lower['exclusive'] or upper['exclusive'])):
                    conflicts.append({'field':'size_interval','ids':list(dict.fromkeys([lid,uid])),'values':[lower,upper],'evidence':[lev,uev]})
    d['conflicts']=conflicts
    for c in conflicts:d['questions'].append({'code':'conflict','message':'충돌하는 두 원문을 확인하고 해당 ID를 정정하세요.','ids':c['ids'],'evidence':c['evidence']})
    if not d['requirements'] and not any(q['code']=='no_requirements' for q in d['questions']):d['questions'].append({'code':'no_requirements','message':'안내를 읽지 못했거나 제출 항목을 해석하지 못했습니다. 텍스트를 붙여넣으세요.'})
    d['status']='blocked' if d['questions'] or conflicts else 'draft'
    d['review']='사용자 확인 전 요구사항 초안입니다. 파일 검증·생성·접수 완료를 뜻하지 않습니다.'
    d['interpretation']={'status':'partial' if d['requirements'] and d['questions'] else 'draft' if d['requirements'] else 'unreadable_or_uninterpreted','read_items':[{'id':r['id'],'kind':r['kind'],'subject':r['subject'],'formats':r['formats'],'quantity':r['quantity'],'evidence':copy.deepcopy(r['evidence'])} for r in d['requirements']]}
    d['capabilities']={'conversion_performed':False,'pdf_extraction':'text_layer_only; no OCR','generation_input':'text_only','transcription':'human supplied and acknowledged; original PDF bytes bound, not automated semantic/visual verification'}
    actions=[]
    for q in d['questions']:
        code=q['code'];action='confirm_quantity' if code=='quantity_unresolved' else 'provide_transcript' if code=='unreadable_page' or (code=='no_requirements' and d['source']['media']=='pdf') else 'clarify_clause'
        actions.append({'action':action,'requirement_id':q.get('requirement_id'),'message':q['message'],'evidence':copy.deepcopy(q.get('evidence')),'page':q.get('page')})
    if d['source']['media']=='pdf':actions.append({'action':'use_reviewed_transcription','message':'PDF는 추출만 지원합니다. 생성하려면 원문을 대조한 별도 전사 TXT와 reviewer/reason을 transcribe로 연결하세요. OCR 또는 PDF 의미 검증 완료가 아닙니다.'})
    for r in d['requirements']:
        if r['kind']=='file' and r['necessity']!='optional' and r['filename'] is None:actions.append({'action':'review_output_name','requirement_id':r['id'],'message':'생성 전 출력 파일명을 원문과 대조하고 correct로 명시 확인하세요. 기본 이름을 추측하지 않습니다.','evidence':copy.deepcopy(r['evidence'][0])})
    if not actions:actions.append({'action':'review_requirements','message':'읽힌 항목과 원문을 검토한 뒤 실제 파일 선택·계획·승인을 별도로 진행하세요.'})
    d['next_actions']=actions

ALLOWED={'necessity','condition','quantity','operator','quantity_scope','formats','filename','size','submission_path'}
def apply_change(d,rid,field,new,reason):
    if not reason.strip():raise ValueError('정정 사유가 필요합니다.')
    if field not in ALLOWED:raise ValueError('정정 불가 필드')
    rows=[r for r in d['requirements'] if r['id']==rid]
    if len(rows)!=1:raise ValueError('알 수 없거나 중복된 ID')
    r=rows[0]
    if field=='quantity' and (type(new)!=int or new<1):raise ValueError('수량은 양의 정수')
    enums={'necessity':['required','optional','conditional'],'operator':['AND','OR','SINGLE'],'quantity_scope':['each','total','unspecified']}
    if field in enums and new not in enums[field]:raise ValueError('허용되지 않은 값')
    if field=='formats' and (not isinstance(new,list) or not new or any(x not in ['PDF','PPTX','CSV','TXT','ZIP','MP4','MARKDOWN'] for x in new)):raise ValueError('형식 배열 오류')
    if field=='size':
        if not isinstance(new,dict) or set(new)!=set(['value','unit','bytes','comparison','exclusive']):raise ValueError('크기 스키마 오류')
        if type(new['bytes'])!=int or new['bytes']<0 or new['comparison'] not in ('max','min','unspecified') or type(new['exclusive'])!=bool:raise ValueError('크기 값 오류')
    if field in ('subject','condition','filename','submission_path') and new is not None and not isinstance(new,str):raise ValueError('문자열 필요')
    prior=[h for h in d['history'] if h['id']==rid and h['field']==field]
    d['history'].append({'id':rid,'field':field,'original':copy.deepcopy(prior[0]['original'] if prior else r[field]),'old':copy.deepcopy(r[field]),'new':copy.deepcopy(new),'reason':reason,'provenance':'user_correction','source_evidence':copy.deepcopy(r['evidence'])})
    r[field]=new
    recompute(d)

def validate_document(d):
    # Reconstruct all machine evidence, then replay corrections; no user-supplied citations accepted.
    if d.get('schema')!=VERSION:raise ValueError('지원하지 않는 문서')
    source=d['source']
    if digest(source['raw_text'])!=source['text_sha256']:raise ValueError('원문 해시 불일치')
    raw_pages=source['raw_text'].split('\f') if source['media']=='pdf' else [source['raw_text']]
    if source['media']=='pdf' and raw_pages and not raw_pages[-1].strip():raw_pages.pop()
    if not raw_pages:raw_pages=['']
    expected=[]
    for pi,tx in enumerate(raw_pages,1):
        for li,txline in enumerate(tx.splitlines(),1):expected.append({'index':len(expected),'page':pi if source['media']=='pdf' else None,'line':li,'text':txline})
    if expected!=source['units']:raise ValueError('원문 위치 불일치')
    for i,u in enumerate(source['units']):
        if u['index']!=i or not isinstance(u['text'],str):raise ValueError('원문 구조 오류')
    rebuilt=analyze(source)
    for h in d['history']:
        apply_change(rebuilt,h['id'],h['field'],h['new'],h['reason'])
    if rebuilt!=d:raise ValueError('문서 근거·값·정정 이력 불일치. propose부터 다시 실행하세요.')
    # If a named source still exists, ensure it is the same content. Never follow paths in source text.
    if source['name']!='stdin':
        current=read_source(source['name'])
        verify_transcription(source)
        compare=copy.deepcopy(source);compare.pop('transcription',None)
        if current!=compare:raise ValueError('원문 변경: propose부터 다시 실행하세요.')
    return rebuilt

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    a=sub.add_parser('propose');a.add_argument('--input')
    a=sub.add_parser('transcribe');a.add_argument('--pdf',required=True);a.add_argument('--input',required=True);a.add_argument('--reviewer',required=True);a.add_argument('--reason',required=True)
    a=sub.add_parser('correct');a.add_argument('--document',required=True);a.add_argument('--id',required=True);a.add_argument('--set',required=True);a.add_argument('--reason',required=True)
    args=p.parse_args()
    try:
        if args.action=='propose':d=analyze(read_source(args.input))
        elif args.action=='transcribe':
            source=read_source(args.input)
            if source['media']!='text' or source['name']=='stdin':raise ValueError('전사 입력은 별도의 명시 TXT/Markdown 파일이어야 합니다.')
            import candidates as c
            raw=c.read_regular(args.pdf)
            source['transcription']={'method':'human_supplied_text','origin_name':str(Path(args.pdf).absolute()),'origin_sha256':hashlib.sha256(raw).hexdigest(),'reviewer':args.reviewer,'reason':args.reason,'automated_visual_verification':False}
            verify_transcription(source);d=analyze(source)
        else:
            d=validate_document(json.loads(Path(args.document).read_text()))
            field,sep,value=args.set.partition('=')
            if not sep:raise ValueError('--set field=value 필요')
            try:new=json.loads(value)
            except ValueError:new=value
            apply_change(d,args.id,field,new,args.reason)
        print(json.dumps(d,ensure_ascii=False,indent=2));return 2 if d['status']=='blocked' else 0
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as e:
        print(json.dumps({'status':'blocked','error':str(e),'next_actions':[{'action':'provide_transcript','message':'원문을 대조한 텍스트를 제공하고 다시 propose/transcribe하세요. 판독 실패를 완료로 세지 않습니다.'}],'questions':[{'code':'input_error','message':'원문 또는 정정 입력을 확인하고 텍스트를 붙여넣으세요.'}]},ensure_ascii=False,indent=2));return 2
if __name__=='__main__':sys.exit(main())
