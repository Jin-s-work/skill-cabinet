"""Data-only pilot diagnostics. Never include input values or request bodies."""
import json
from collections import Counter
from pathlib import Path
from .evaluation import NONE_REASONS

class InputDiagnostic(ValueError):
    pass

def fail(path,field,repair,**facts):
    raise InputDiagnostic(json.dumps(dict(error='invalid pilot input',input=str(path),field=field,repair=repair,paid_calls=0,**facts),ensure_ascii=False,sort_keys=True))

def load_json(path):
    try:return json.loads(Path(path).read_text())
    except json.JSONDecodeError as exc:fail(path,'JSON', '잘린 JSON을 완전한 JSON 객체로 고치세요.',line=exc.lineno,column=exc.colno)
    except OSError:fail(path,'file','읽을 수 있는 로컬 입력 파일 경로를 지정하세요.')

def rows(path):
    try:lines=Path(path).read_text().splitlines()
    except OSError:fail(path,'file','읽을 수 있는 JSONL 파일 경로를 지정하세요.')
    result=[]
    for n,line in enumerate(lines,1):
        if not line.strip():continue
        try:r=json.loads(line)
        except json.JSONDecodeError as exc:fail(path,'JSONL','해당 행의 잘린 JSON을 완전한 객체로 고치세요.',line=n,column=exc.colno)
        if not isinstance(r,dict):fail(path,'row','각 행에 JSON 객체를 넣으세요.',line=n)
        result.append(r)
    return result

def inspect(data,path,choices=None):
    for n,r in enumerate(data,1):
        for key in ('case_id','family','request'):
            if not isinstance(r.get(key),str) or not r[key].strip():fail(path,key,'비어 있지 않은 문자열을 입력하세요.',row=n)
    counts=Counter(r['family'] for r in data)
    duplicates={','.join(str(i+1) for i,r in enumerate(data) if r['family']==family):count for family,count in counts.items() if count>1}
    if len(data)!=12 or len({r['case_id'] for r in data})!=12 or len(counts)!=12:
        fail(path,'rows/case_id/family','examples/live-pilot의 독립 상황 예제를 사용하거나 중복 family를 실제 다른 상황으로 교체하세요. 이름만 바꾸지 마세요. ID는 행마다 고유해야 합니다.',expected=dict(rows=12,ids=12,families=12),observed=dict(rows=len(data),ids=len({r['case_id'] for r in data}),families=len(counts)),duplicate_families=duplicates)
    if choices is None:return
    for n,r in enumerate(data,1):
        for key in ('allowed','forbidden'):
            labels=r.get(key)
            if not isinstance(labels,list) or any(not isinstance(v,str) or v not in choices for v in labels):fail(path,key,'선택한 카탈로그 ID 또는 NONE으로 라벨 목록을 고치세요.',row=n)
            if len(set(labels))!=len(labels):fail(path,key,'라벨 목록의 중복을 제거하세요.',row=n)
        if not r['allowed'] or set(r['allowed'])&set(r['forbidden']):fail(path,'allowed/forbidden','허용 답을 채우고 허용/금지 교차를 제거하세요.',row=n)
        if ('NONE' in r['allowed'] and r.get('none_reason') not in NONE_REASONS) or ('NONE' not in r['allowed'] and r.get('none_reason') is not None):fail(path,'none_reason','NONE 허용에는 no_skill_needed/user_forbade/needs_info/out_of_scope 중 이유 코드를 넣고 그 외에는 null로 고치세요.',row=n)

def splits(dev,validation,dev_path,validation_path):
    for field in ('family','case_id','request'):
        normalize=lambda value:' '.join(value.split()) if field=='request' else value
        seen={normalize(r[field]) for r in dev}
        matches=[i+1 for i,r in enumerate(validation) if normalize(r[field]) in seen]
        if matches:fail(validation_path,field,'개발과 겹치지 않는 독립 상황/family/ID로 교체한 뒤 후보 생성 전에 새 freeze를 만드세요.',other_input=str(dev_path),rows=matches)
