"""Literal file-set and explicitly labelled material/file relations.
No filename meaning, order-based zipping, document content, or action inference.
"""
import re
EXT=r'[A-Za-z][A-Za-z0-9]{0,15}'
FILE_PATTERN=re.compile(r'(?<![\w-])[\w-]+\.(?:'+EXT+r')(?![A-Za-z0-9_])')

def segments(text):
    # Keep identifier dots intact and commas inside a declaration.
    masked=FILE_PATTERN.sub(lambda m:m[0].replace('.', '\ue000'),text)
    return [s.strip().replace('\ue000','.') for s in re.split(r'\n|(?<!\d)\.(?!\d)',masked) if s.strip()]

def pure_list(value):
    ids=FILE_PATTERN.findall(value)
    if not ids:return None
    residual=FILE_PATTERN.sub('',value).strip()
    residual=re.sub(r'(?:입니다|이다|이에요|예요)\s*[.)]?\s*$','',residual)
    # Enumeration grammar only. Other predicates are never consumed as identifiers.
    residual=re.sub(r'[\s,，;·]+|와|과|및','',residual)
    return set(ids) if not residual else None

def record(segment,source_context=False):
    raw=segment.strip();prefix='';embedded=False
    spans=[m.span() for m in FILE_PATTERN.finditer(raw)]
    markers=[m for m in re.finditer('파일명',raw) if not any(a<=m.start()<b for a,b in spans)]
    if markers:
        marker=markers[0];prefix,value=raw[:marker.start()],raw[marker.end():]
        value=re.sub(r'^\s*(?:은|는|이|가|:)?\s*','',value)
        if '(' in prefix:
            # A parenthetic list names the whole group, not individual members.
            embedded=True;prefix=''
            value=re.split(r'[)—–]',value,1)[0].strip()
        else:prefix=re.sub(r'^자료\s*:\s*','',prefix).strip()
    else:
        value=re.sub(r'^자료\s*:\s*','',raw).strip()
    ids=pure_list(value)
    if ids is None or not ids<=set(FILE_PATTERN.findall(raw)):return None
    if embedded and not source_context:return None
    if prefix:
        if not re.fullmatch(r'[가-힣A-Za-z0-9_ ·-]+',prefix):return None
        prefix=re.sub(r'의\s*$','',prefix).strip()
        if not prefix:return None
    return {'material':re.sub(r'\s+',' ',prefix) or None,'files':ids,'text':raw,'embedded':embedded}

def records(text,source_context=False):
    result=[];unknown=[]
    for segment in segments(text):
        if not FILE_PATTERN.search(segment):
            if '파일명' in segment:unknown.append('file declaration without supported identifier syntax: '+segment)
            continue
        r=record(segment,source_context)
        if r:result.append(r)
        else:unknown.append('unparsed file-containing statement: '+segment)
    return result,unknown

def identifier_clause(text):return record(text,False) is not None

def compare(source,body,required):
    failures=[];unknown=[]
    original=set(FILE_PATTERN.findall(source));actual=set(FILE_PATTERN.findall(body));needed=set(FILE_PATTERN.findall(required))
    if actual-original:failures.append('new file identifier: '+', '.join(sorted(actual-original)))
    if needed-actual:failures.append('file identifier omitted without selection: '+', '.join(sorted(needed-actual)))
    src,su=records(source,True);out,ou=records(body,False)
    unknown+=su+ou
    bindings={(r['material'],f) for r in src if r['material'] for f in r['files']}
    asserted={(r['material'],f) for r in out if r['material'] for f in r['files']}
    # Removing a heading/descriptor is not permission to erase its relation.
    # Only explicit selection of the file identity itself removes this obligation.
    required_bindings={(key,f) for key,f in bindings if f in needed}
    materials={key for key,f in bindings}
    for key,f in sorted(asserted):
        if (key,f) in bindings:continue
        if key in materials:failures.append('explicit material/file assignment changed: '+key+' / '+f)
        else:unknown.append('material/file relation not specified in source: '+key+' / '+f)
    missing=required_bindings-asserted
    if missing:failures.append('explicit material/file relation omitted: '+repr(sorted(missing)))
    return {'failures':failures,'unknown':list(dict.fromkeys(unknown)),
      'source_files':sorted(original),'result_files':sorted(actual),
      'source_bindings':sorted(bindings),'result_bindings':sorted(asserted)}
