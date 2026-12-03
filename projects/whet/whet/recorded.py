"""Read-only public recorded-run adapter; no lab or model dependencies."""
import json
import math
import difflib
from .catalog import InputError, read_catalog
from .evaluation import Config, Row, Run, NONE, ABORTS, ERRORS, parse_label, compare, RunStopped

def fail(where, detail):
    raise InputError(f'{where} · {detail}')

def load(text, where):
    def pairs(items):
        out = {}
        for k,v in items:
            if k in out: fail(where, 'JSON 키 중복')
            out[k]=v
        return out
    try:
        return json.loads(text, object_pairs_hook=pairs)
    except (ValueError, RecursionError):
        fail(where, 'JSON 형식 오류 또는 키 중복')

def read(path):
    try: return path.read_text(encoding='utf-8')
    except (OSError, UnicodeError): fail(str(path), '읽기 실패')

def fields(obj, keys, where):
    if not isinstance(obj,dict): fail(where,'객체 필요')
    for key in keys:
        if key not in obj: fail(f'{where}.{key}','필수 필드 누락')
    if set(obj)-set(keys):
        # Report a safe structural location, never echo an unknown key/value.
        unknown = sorted(set(obj)-set(keys))[0]
        near = difflib.get_close_matches(unknown, keys, n=1)
        fail(where + ('.' + near[0] if near else ''),'알 수 없는 구조 필드; 필드 철자 확인')

def run(path, choices):
    where=str(path); data=load(read(path),where)
    fields(data,('schema_version','config','state','rows'),where)
    if type(data['schema_version']) is not int or data['schema_version']!=1: fail(where+'.schema_version','v1 정수 필요')
    c=data['config']; fields(c,('model','version','settings'),where+'.config')
    for key in ('model','version'):
        if not isinstance(c[key],str) or not c[key].strip(): fail(where+'.config.'+key,'비어 있지 않은 문자열 필요')
    if not isinstance(c['settings'],dict): fail(where+'.config.settings','객체 필요')
    for v in c['settings'].values():
        if type(v) not in (str,int,float,bool) or (type(v) is float and not math.isfinite(v)): fail(where+'.config.settings','null 없는 유한 JSON 스칼라 필요')
    if not isinstance(data['state'],str) or data['state'] not in {'complete',*ABORTS}: fail(where+'.state','실행 상태 오류')
    if not isinstance(data['rows'],list): fail(where+'.rows','배열 필요')
    rows=[]
    for i,r in enumerate(data['rows']):
        loc=f'{where}.rows[{i}]'; fields(r,('case_id','round_number','status','selection'),loc)
        if not isinstance(r['case_id'],str) or not r['case_id'].strip(): fail(loc+'.case_id','문자열 필요')
        if type(r['round_number']) is not int or r['round_number']<1: fail(loc+'.round_number','양의 정수 필요')
        if not isinstance(r['status'],str) or r['status'] not in {'ok',*ERRORS}: fail(loc+'.status','상태 오류')
        if r['status']=='ok':
            if not isinstance(r['selection'],str) or r['selection'] not in choices: fail(loc+'.selection','카탈로그 선택 또는 NONE 필요')
        elif r['selection'] is not None: fail(loc+'.selection','최종 오류에는 null 필요')
        rows.append(Row(r['case_id'],r['round_number'],r['selection'],r['status']))
    return Run(Config(c['model'],c['version'],c['settings']),tuple(rows),data['state'])

def config_equal(left, right):
    """Existing numeric equality (1 == 1.0), with booleans kept distinct."""
    return left==right and all((type(v) is bool)==(type(right.settings[k]) is bool) for k,v in left.settings.items())

def read_labels(path, choices):
    cases = {}
    for number, line in enumerate(read(path).splitlines(), 1):
        location = f'{path}:{number}'
        try:
            case_id, case = parse_label(load(line, location), choices)
        except InputError:
            fail(location, 'case_id/allowed/forbidden/none_reason 라벨 형식 확인')
        if case_id in cases:
            fail(location + '.case_id', '중복 ID')
        cases[case_id] = case
    if not cases:
        fail(str(path), '사례 누락')
    return cases

def execute(args):
    from .cli import show_card
    try:
        if args.rounds<1: fail('--rounds','양의 정수 필요')
        try: catalog=read_catalog(args.skills)
        except InputError: fail(str(args.skills),'SKILL.md 헤더·ID·중복 확인')
        choices=set(catalog)|{NONE}
        cases=read_labels(args.cases,choices)
        a,b=run(args.before,choices),run(args.after,choices)
        # Python numeric equality intentionally accepts 1 == 1.0, but not bool.
        if a.config!=b.config:
            fail('before/after.config','모델·버전·설정 불일치')
        if not config_equal(a.config,b.config):
            fail('before/after.config.settings','설정 불일치')
        expected={(k,n) for k in cases for n in range(1,args.rounds+1)}
        for path,r in [(args.before,a),(args.after,b)]:
            seen=set()
            for i,row in enumerate(r.rows):
                key=(row.case_id,row.round_number)
                if key not in expected or key in seen: fail(f'{path}.rows[{i}]','예상 밖 또는 중복 사례·회차')
                seen.add(key)
        pairs=compare(cases,tuple(range(1,args.rounds+1)),a,b,choices)
        return show_card(pairs,show_kept_changes=True,source='사용자 제공 기록')
    except (InputError,RunStopped) as exc:
        import sys
        code=exc.code if isinstance(exc,RunStopped) else 2
        detail = str(exc).replace('모의 최종 상태', '기록된 최종 상태')
        if detail.startswith('전 '): detail = str(args.before) + '.rows · ' + detail[2:]
        if detail.startswith('후 '): detail = str(args.after) + '.rows · ' + detail[2:]
        print(f'사용자 제공 기록 · {detail}\n종료코드 {code}',file=sys.stderr)
        return code
