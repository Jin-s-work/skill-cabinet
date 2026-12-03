"""Local repeat-use lifecycle. No model, approval or publishing capability."""
import csv
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import tempfile
from collections import Counter
from contextlib import contextmanager,redirect_stdout
from pathlib import Path
from . import project as p
from .request_versions import match_requests
from .request_content import observe, validate_proof
from .catalog import InputError,read_catalog,SKILL_NAME
from .improve_safety import sensitive

@contextmanager
def locked(root):
    fd=os.open(root/'.project.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'a') as stream:
        fcntl.flock(stream,fcntl.LOCK_EX)
        yield

def read_object(path):
    if path.is_symlink():raise InputError('project input · 링크 거부')
    return p.recorded.load(p.recorded.read(path),path.name)

def catalog_for(d,cfg):
    if (d/'catalog.json').exists():
        v=read_object(d/'catalog.json')
        if v['project_id']!=cfg['project_id']:raise InputError('catalog.json · 프로젝트 바인딩 불일치')
        catalog=v['catalog']
        if p.digest(catalog)!=v['catalog_fingerprint']:raise InputError('catalog.json · 카탈로그 지문 불일치; 새 next --skills 사용')
    elif (d/'card.json').exists():catalog=read_object(d/'card.json')['catalog']
    else:catalog=cfg['catalog']
    if not isinstance(catalog,dict) or not catalog or any(not SKILL_NAME.fullmatch(k) or not isinstance(v,str) or not v.strip() for k,v in catalog.items()):raise InputError('catalog.json · 카탈로그 형식 확인')
    return catalog

def originals(d):
    out={}
    for name in ('cases.csv','before-meta.json','after-meta.json','catalog.json','origin.json'):
        q=d/name
        if not q.exists() and name in ('catalog.json','origin.json'):continue
        if q.is_symlink():raise InputError('project input · 링크 거부')
        raw=q.read_bytes();out[name]=dict(text=raw.decode('utf-8'),sha256=hashlib.sha256(raw).hexdigest(),mode=q.stat().st_mode&0o7777)
    return out

def fingerprint(cfg,catalog,source,raw=None):
    value=dict(project_id=cfg['project_id'],catalog=catalog,input=source)
    if raw is not None:value['original_files']={k:{f:v[f] for f in ('sha256','mode')} for k,v in raw.items()}
    return p.digest(value)

def completed(root,cfg,name):
    d=p.change_dir(root,name);card=read_object(d/'card.json')
    if 'record_hash' in card:
        if p.digest({k:v for k,v in card.items() if k!='record_hash'})!=card['record_hash']:raise InputError('card.json · 완료 기록 해시 불일치')
        modes=[]
        for filename in ('cases.csv','before-meta.json','after-meta.json','catalog.json','origin.json'):
            q=d/filename
            if q.is_symlink():raise InputError('project input · 링크 거부')
            if filename in card['original_files'] and q.exists():
                expected=card['original_files'][filename]['mode'];observed=q.stat().st_mode&0o7777
                if expected!=observed:modes.append(filename+' mode 기대 '+format(expected,'04o')+' 관측 '+format(observed,'04o'))
        if modes:raise InputError('card.json · 원본문서 권한(mode) 충돌 · '+'; '.join(modes)+' · 저장 당시 mode로 복원한 뒤 내용 해시를 재검사하거나 새 변경 ID 사용; 기존 카드 보존')
    cat=catalog_for(d,cfg)
    before=originals(d);pairs,source=p.inputs(d,cat)
    if originals(d)!=before:raise InputError('project input · 읽는 중 변경; 같은 입력으로 재시도')
    if card['project_id']!=cfg['project_id'] or card['catalog']!=cat or card['catalog_fingerprint']!=p.digest(cat):raise InputError('card.json · 프로젝트/카탈로그 불일치')
    if 'record_hash' in card:
        if p.digest({k:v for k,v in card.items() if k!='record_hash'})!=card['record_hash']:raise InputError('card.json · 완료 기록 해시 불일치')
        if card['original_files']!=before:
            old=card['original_files']
            if set(old)==set(before) and all(old[k]['text']==before[k]['text'] and old[k]['sha256']==before[k]['sha256'] for k in before):
                changed=[k for k in before if old[k]['mode']!=before[k]['mode']]
                detail='; '.join(k+' mode 기대 '+format(old[k]['mode'],'04o')+' 관측 '+format(before[k]['mode'],'04o') for k in changed)
                raise InputError('card.json · 원본문서 권한(mode) 충돌 · '+detail+' · 저장 당시 mode로 복원하거나 새 변경 ID 사용; 기존 카드 보존')
            raise InputError('card.json · 변경 ID 충돌; 원본 복원 또는 새 변경 ID 사용')
    # Legacy rows-only fingerprints cannot attest past optional metadata.
    reduced='record_hash' not in card and set(card['input'])=={'rows'}
    verified_source=dict(rows=source['rows']) if reduced else source
    if 'request_proof' in card['input']:
        if 'record_hash' not in card:
            raise InputError('card.json · 요청 본문 비교 근거의 무결성 확인 필요')
        proof = card['input']['request_proof']
        validate_proof(proof, source['rows'])
        verified_source = dict(verified_source, request_proof=proof)
    if card['input']!=verified_source or card['input_fingerprint']!=fingerprint(cfg,cat,verified_source,before if 'record_hash' in card else None):raise InputError('card.json · 변경 ID 충돌; 원본 복원 또는 새 변경 ID 사용')
    lineage_evidence(d,card)
    return card,pairs,verified_source,before

def lineage_evidence(d,card=None):
    """Reconcile a stored parent assertion with the optional origin evidence."""
    path=d/'origin.json'
    if path.is_symlink():raise InputError('origin.json · 링크 거부')
    origin=read_object(path) if path.exists() else None
    if origin is not None:
        parent=origin.get('from')
        if not isinstance(parent,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',parent) or parent==d.name:
            raise InputError('origin.json · 직접 부모 근거 오류')
        if 'from_change' in origin and origin['from_change']!=parent:raise InputError('origin.json · 부모 참조 충돌')
        if not isinstance(origin.get('parent_card_sha256'),str) or not re.fullmatch(r'[0-9a-f]{64}',origin['parent_card_sha256']):raise InputError('origin.json · 부모 지문 근거 오류')
    if card is None:return origin,'parent' if origin is not None else 'first_change'
    if 'conditions' not in card:return origin,'unknown'
    stored=card['conditions']
    if stored is None:claimed=None
    elif isinstance(stored,dict) and 'from_change' in stored:claimed=stored['from_change']
    elif isinstance(stored,dict):return origin,'unknown'
    else:raise InputError('card.json · 부모 참조 형식 오류')
    if claimed is not None and (not isinstance(claimed,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',claimed) or claimed==d.name):raise InputError('card.json · 직접 부모 참조 오류')
    if origin is None:return None,'first_change' if claimed is None else 'unknown'
    if claimed!=origin['from']:raise InputError('card.json/origin.json · 직접 부모 참조 충돌')
    return origin,'parent'

def condition_diff(root,cfg,d,cat,source,card=None):
    first=dict(state='first_change',model_changed=None,version_changed=None,settings_changed=None)
    origin,state=lineage_evidence(d,card)
    if state=='first_change':return dict(from_change=None,measurement=first)
    if state=='unknown' and origin is None:return dict(from_change=None,measurement=dict(state='unknown',model_changed=None,version_changed=None,settings_changed=None))
    parent=p.change_dir(root,origin['from'])
    if hashlib.sha256((parent/'card.json').read_bytes()).hexdigest()!=origin['parent_card_sha256']:raise InputError('origin.json · 이전 완료 카드 변경; 원본 복원')
    old,_,old_source,_=completed(root,cfg,origin['from'])
    if hashlib.sha256((parent/'card.json').read_bytes()).hexdigest()!=origin['parent_card_sha256']:raise InputError('origin.json · 이전 완료 카드 변경; 원본 복원')
    if state=='unknown':return dict(from_change=None,measurement=dict(state='unknown',model_changed=None,version_changed=None,settings_changed=None))
    def labels(rows):return {r['case_id']:(sorted(r['allowed'].split('|')),sorted(r['forbidden'].split('|')) if r['forbidden'] else [],r['none_reason']) for r in rows}
    before=labels(old['input']['rows']);after=labels(source['rows'])
    result = dict(from_change=origin['from'],catalog_changed=cat!=old['catalog'],catalog_added=sorted(set(cat)-set(old['catalog'])),catalog_removed=sorted(set(old['catalog'])-set(cat)),catalog_descriptions_changed=sorted(k for k in set(cat)&set(old['catalog']) if cat[k]!=old['catalog'][k]),labels_changed=sorted(k for k in set(before)&set(after) if before[k]!=after[k]),cases_added=sorted(set(after)-set(before)),cases_removed=sorted(set(before)-set(after)),measurement=measurement_diff(old_source,source))
    match = match_requests(old_source, source, ((cid, 1) for cid in before.keys() & after.keys()))
    if match.differences:
        result['request_exclusions'] = dict(Counter(d.reason for d in match.differences))
    return result

def representative(source):
    if 'metadata' not in source:return None
    try:
        metas=source['metadata']
        if len(metas)!=2:raise ValueError()
        configs=[p.recorded.Config(**m['config']) for m in metas]
        if not p.recorded.config_equal(*configs):raise ValueError()
        return configs[0]
    except Exception:raise InputError('card.json · 측정 조건 근거 충돌') from None

def measurement_diff(parent,current):
    old,new=representative(parent),representative(current)
    if old is None or new is None:return dict(state='unknown',model_changed=None,version_changed=None,settings_changed=None)
    settings_changed=not p.recorded.config_equal(p.recorded.Config('', '',old.settings),p.recorded.Config('', '',new.settings))
    flags=dict(model_changed=old.model!=new.model,version_changed=old.version!=new.version,settings_changed=settings_changed)
    return dict(state='changed' if any(flags.values()) else 'same',**flags)

def measurement_message(conditions):
    value=conditions['measurement'];state=value['state']
    if state=='first_change':return '측정 조건 · 첫 변경 · 비교 대상 없음. 변경 내부 전후 조건은 일치.'
    if state=='unknown':return '측정 조건 · 이전 조건 확인 불가 · 이전 변경과 이번 변경 사이 구형 근거 부족. 두 변경의 성적 차이를 스킬 설명 변경의 효과로 해석할 수 없음.'
    if state=='same':return '측정 조건 · 이전 변경 대비 모델·버전·설정 동일. 같은 측정 조건이며 사례·카탈로그·라벨 변화도 확인하세요.'
    names=[label for field,label in [('model_changed','모델'),('version_changed','버전'),('settings_changed','설정')] if value[field]]
    return '측정 조건 · 이전 변경 대비 '+'·'.join(names)+' 변경 · 이전 변경과 이번 변경 사이의 성적 차이를 스킬 설명 변경의 효과로 해석할 수 없음.'

def checked_conditions(root,cfg,d,card,source):
    conditions=condition_diff(root,cfg,d,card['catalog'],source,card=card)
    if 'record_hash' in card and 'measurement' in (card.get('conditions') or {}) and p.digest(card['conditions'])!=p.digest(conditions):
        raise InputError('card.json · 측정 조건 근거 충돌')
    return conditions

def compare_change(root,cfg,name,*,request_stream=None):
    with locked(root):
        d=p.change_dir(root,name)
        if (d/'card.json').exists():
            old,_,source,_=completed(root,cfg,name)
            if request_stream is not None:
                if 'request_proof' not in source:
                    raise InputError('완료 카드에 요청 근거를 추가할 수 없음 · 새 변경 ID 사용')
                observed = observe(root,cfg['project_id'],source['rows'],request_stream,allow_create=False)
                if observed != source['request_proof']:
                    raise InputError('완료 카드와 요청 본문 비교 근거 불일치 · 새 변경 ID 사용')
            conditions=checked_conditions(root,cfg,d,old,source)
            # Refresh only the displayed annotation; never rewrite past text/signatures.
            seen=False
            for line in old['text'].splitlines(keepends=True):
                if line.startswith('측정 조건 · '):
                    if not seen:print(measurement_message(conditions));seen=True
                else:print(line,end='')
            if not seen:print(measurement_message(conditions))
            return old['exit']
        cat=catalog_for(d,cfg);raw=originals(d);pairs,source=p.inputs(d,cat)
        if request_stream is not None:
            source['request_proof'] = observe(root,cfg['project_id'],source['rows'],request_stream,allow_create=True)
        conditions=condition_diff(root,cfg,d,cat,source)
        if originals(d)!=raw:raise InputError('project input · 읽는 중 변경; 같은 입력으로 재시도')
        from .cli import show_card
        output=io.StringIO()
        with redirect_stdout(output):
            code=show_card(pairs,show_kept_changes=True,source='사용자 제공 기록')
            print(measurement_message(conditions))
            if conditions.get('from_change'):print('조건 차이 · 카탈로그 변경 '+str(conditions['catalog_changed'])+' · 라벨 변경 '+str(len(conditions['labels_changed']))+' · 사례 추가/제거 '+str(len(conditions['cases_added']))+'/'+str(len(conditions['cases_removed'])))
            if conditions.get('request_exclusions'):
                counts = conditions['request_exclusions']
                print('직전 대비 공통 비교 제외 · ' + ' · '.join(f'{reason} {n}건' for reason,n in counts.items()))
        value=dict(schema_version=2,project_id=cfg['project_id'],catalog=cat,catalog_fingerprint=p.digest(cat),input_fingerprint=fingerprint(cfg,cat,source,raw),input=source,original_files=raw,conditions=conditions,text=output.getvalue(),exit=code)
        value['record_hash']=p.digest(value)
        p.dump(d/'card.json',value)
        print(value['text'],end='');return code

def next_change(root,cfg,old,new,skills=None,*,request_versions=False):
    with locked(root):
        card,_,source,_=completed(root,cfg,old)
        checked_conditions(root,cfg,p.change_dir(root,old),card,source)
        dest=p.change_dir(root,new)
        if dest.exists():raise InputError('change · 변경 ID 충돌; 새 변경 ID 사용')
        cat=read_catalog(skills) if skills else card['catalog']
        staging=Path(tempfile.mkdtemp(prefix='.next-',dir=root/'changes'))
        try:
            rows = [dict(r, before='', after='') for r in source['rows']]
            columns = p.VERSION_COLUMNS if request_versions or 'request_version' in rows[0] else p.COLUMNS
            out = io.StringIO()
            writer = csv.DictWriter(out, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
            p.atomic(staging/'cases.csv',out.getvalue())
            for side in ('before','after'):p.dump(staging/(side+'-meta.json'),dict(schema_version=1,config=dict(model='',version='',settings={}),state=''))
            p.dump(staging/'catalog.json',dict(project_id=cfg['project_id'],catalog=cat,catalog_fingerprint=p.digest(cat),skills=os.path.relpath(Path(skills).resolve(),root) if skills else (read_object(p.change_dir(root,old)/'catalog.json')['skills'] if (p.change_dir(root,old)/'catalog.json').exists() else cfg['skills'])))
            p.dump(staging/'origin.json',dict(schema_version=1,from_change=old,**{'from':old},parent_card_sha256=hashlib.sha256((p.change_dir(root,old)/'card.json').read_bytes()).hexdigest()))
            os.rename(staging,dest)
        finally:
            if staging.exists():shutil.rmtree(staging)
        print('다음 변경 준비 · 선택과 메타데이터를 새로 입력하세요');return 0

def identifier_sensitive(value):
    return sensitive(value) or bool(re.search(r'private|secret|canary|confidential|holdout|sealed|validation',value,re.I))

def priority_cases(pairs):
    """Merge overlapping reasons per case/round; keep input order within rank."""
    selected={}
    for pair in pairs:
        if pair.category!='새 오답' and not pair.forbidden:continue
        item=selected.setdefault((pair.case_id,pair.round_number),dict(pair=pair,regressed=False,forbidden=False))
        item['regressed']|=pair.category=='새 오답';item['forbidden']|=pair.forbidden
    return sorted(selected.values(),key=lambda item:0 if item['regressed'] and item['forbidden'] else (1 if item['regressed'] else 2))

def export_change(root,cfg,name,out,target=None,format='markdown',synthetic_example=False):
    if synthetic_example and format != 'json' or target is not None and format == 'json':
        raise InputError('JSON은 전체 판정만 지원하며 합성 표시는 JSON에서만 사용합니다')
    if target is not None and identifier_sensitive(target):
        raise InputError('export · 민감 식별자 거부; 비식별 대상으로 새 변경을 작성하세요')
    with locked(root):
        card,pairs,source,_=completed(root,cfg,name)
        display_name='change-'+p.digest(name)[:12] if identifier_sensitive(name) else name
        ids=[v for pair in pairs for v in (pair.case_id,pair.before,pair.after)]
        if any(identifier_sensitive(v) for v in ids):raise InputError('export · 민감 식별자 거부; 비식별 ID로 새 변경을 작성하세요')
        from .evaluation import gate_reasons
        reasons=gate_reasons(pairs);counts=Counter(q.category for q in pairs)
        rounds=Counter(q.round_number for q in pairs)
        round_text=' · '.join(f'{number}회차({total}건)' for number,total in sorted(rounds.items()))
        lines=['# Whet review',f'변경 · {display_name}',f'판정 · {"보류" if reasons else "제안 가능"} · 이번 변경 전후 · 고유 사례 {len({q.case_id for q in pairs})}건 · 분모 {len(pairs)}건 · 정답 {counts["정답 유지"]+counts["새 오답"]}→{counts["정답 유지"]+counts["고쳐짐"]} · 고쳐짐 {counts["고쳐짐"]} · 새 오답 {counts["새 오답"]} · 변경 후 금지 선택 {sum(q.forbidden for q in pairs)}']
        conditions=checked_conditions(root,cfg,p.change_dir(root,name),card,source)
        lines.insert(3,measurement_message(conditions))
        from .share_card import evidence, render as render_evidence, root_score, first_look, reference_details, scoring_populations
        comparison=evidence(root,cfg,name,card,pairs,source,conditions)
        score=root_score(root,cfg,name,card,pairs,source)
        if format=='json':
            from .workshop_result import render
            text=render(pairs, counts, reasons, priority_cases(pairs), conditions['measurement'], score, synthetic_example)
            if sensitive(text):raise InputError('export · 민감 식별자 거부')
            p.atomic(out,text,mode=0o444)
            print('작업실용 읽기 전용 JSON 생성')
            return 0
        comparison_top,comparison_detail=render_evidence(comparison)
        lines[3:3]=first_look(comparison,score)
        scopes = scoring_populations(pairs, counts, reasons, score)
        # Keep the verdict, first-look explanation and measurement warning in front.
        scope_position = len(lines)
        reference_top,reference_detail=reference_details(score)
        if score is not None: comparison_top.append(f"최초 공통 분모 {score.total} · 제외 최초 {score.excluded_root}/이번 {score.excluded_current}")
        # Hard breaks keep the score and condition scope readable in Markdown viewers.
        lines=[line+'  ' if index else line for index,line in enumerate(lines)]
        priorities=priority_cases(pairs)
        if priorities:
            lines.append(f'검토할 사례 · 고유 사례·회차 {len(priorities)}건')
            for item in priorities[:5]:
                q=item['pair'];why=' · '.join(reason for flag,reason in [(item['regressed'],'새 오답'),(item['forbidden'],'금지 선택')] if flag)
                lines.append(f'- {q.case_id} · {q.round_number}회차 · {q.before} → {q.after} · {why}')
            if len(priorities)>5:lines.append(f'외 {len(priorities)-5}건 · 아래 전체 표에서 확인')
        lines+=comparison_top+reference_top
        lines.extend([f'출처 · 사용자 제공 기록 · {round_text}  ',
                      f'근거 · {" · ".join(reasons) if reasons else "strict 비교 통과"}  '])
        overview=list(lines)
        if target is not None:
            from .skill_diagnostics import render
            lines+=render(target,card['catalog'],source,pairs,verified='record_hash' in card)
        lines+=['','이 문서는 읽기 전용 검토 자료입니다. 발행 자격 false. 사람 검수·승인·실모델 실행의 증거가 아닙니다.','', '| 사례 ID | 회차 | 전 선택 | 후 선택 | 분류 | 금지 |','| --- | --- | --- | --- | --- | --- |']
        lines.extend(f'| {q.case_id} | {q.round_number} | {q.before} | {q.after} | {q.category} | {"예" if q.forbidden else "아니오"} |' for q in pairs)
        lines+=['',f'1회차 분모 · {len(pairs)}건',f'원본 바이트 해시 · {"보관됨" if "original_files" in card else "구형 기록: 미보관; 정규화 입력 대조"}']
        lines+=comparison_detail+reference_detail
        if conditions.get('from_change'):lines+=['',f'조건 차이 · 카탈로그 변경 {conditions["catalog_changed"]} · 라벨 변경 {len(conditions["labels_changed"])}건 · 사례 추가/제거 {len(conditions["cases_added"])}/{len(conditions["cases_removed"])}']
        if format=='html':
            from .share_card_html import document
            text=document(overview,lines[len(overview):], scopes=scopes, scope_position=scope_position)
        else:
            if scopes:
                official, common = scopes
                lines[scope_position:scope_position] = [
                    '', f'| {official.title} | {common.title} |', '| --- | --- |',
                    f'| {official.members} | {common.members} |',
                    f'| {official.result} | {common.result} |',
                    f'| {official.explanation} | {common.explanation} |',
                    '| 보류 여부를 결정합니다. | 변경 후 선택만 두 정답표로 채점합니다. |', '']
            text='\n'.join(lines)+'\n'
        if sensitive(text):raise InputError('export · 민감 식별자 거부')
        p.atomic(out,text,mode=0o444);print('읽기 전용 리뷰 문서 생성 · 발행 자격 false');return 0
