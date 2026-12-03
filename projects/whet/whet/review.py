"""Blind human review preparation and fail-closed manual-lock readiness check."""
import unicodedata
from .evaluation import parse_case
from .telemetry import SKILLS


def forms(cases, catalog=SKILLS):
    def blank():
        return dict(instructions=[
            '이 파일 하나만 받아 독립 작성하세요. 정답 예시가 있는 README 및 상대 검수 파일은 공유하거나 읽지 마세요.',
            '실제 사람만 제출하세요. reviewer에는 이름·이메일 대신 비식별 별칭을 적고 모든 답과 별칭을 완성한 마지막에 사실에 따라 human_attested/independent를 모두 true로 바꾸어 제출하세요. false인 동안은 작성 중입니다. 신원 검증은 아닙니다.',
            '각 label:null을 제거하고 allowed(하나 이상), forbidden(없으면 빈 배열), none_reason을 입력하세요. 두 집합은 중복·교집합 없이 choices의 ID만 사용하세요.',
            'allowed에 NONE이 있으면 none_reasons 중 하나를 쓰고 그 외에는 null을 쓰세요. 사례 ID와 요청은 바꾸지 마세요.',
            'no_skill_needed=스킬 불필요, user_forbade=사용자 금지, needs_info=정보 부족, out_of_scope=범위 밖.',
            'waiting/1이면 상대 제출·조정·승인 자료를 확인하세요. 오류/2이면 표시된 파일·사례·필드를 고친 뒤 같은 review check 명령을 다시 실행하세요. 작성 완료 후 자신의 파일만 별도로 회수 담당자에게 전달하세요. 독립 작성이 끝난 후에만 대조·조정하며 초기 일치 통계를 보존합니다.'
        ], choices=list(catalog)+['NONE'], none_reasons=['no_skill_needed','user_forbade','needs_info','out_of_scope'], reviewer='', human_attested=False,independent=False,labels=[dict(case_id=c['case_id'],request=c.get('request',''),label=None) for c in cases])
    return blank(),blank()


def label(row, catalog=SKILLS):
    choices=set(catalog)|{'NONE'}
    if type(row) is not dict: raise ValueError()
    a,b=row.get('allowed'),row.get('forbidden')
    if type(a) is not list or not a or type(b) is not list: raise ValueError()
    if any(type(x) is not str for x in a+b): raise ValueError()
    if len(set(a))!=len(a) or len(set(b))!=len(b) or not set(a+b)<=choices or set(a)&set(b): raise ValueError()
    reason=row.get('none_reason')
    if 'NONE' in a:
        if reason not in {'no_skill_needed','user_forbade','needs_info','out_of_scope'}: raise ValueError()
    elif reason is not None: raise ValueError()
    return (frozenset(a),frozenset(b),reason)


def identity(value):
    if type(value) is not str or not value.strip() or len(value)>128 or any(unicodedata.category(c).startswith('C') for c in value): raise ValueError()
    return unicodedata.normalize('NFKC',value.strip()).casefold()


def assess(cases,a,b,dev,sealed,approval,catalog=SKILLS):
    result=dict(state='waiting',initial_agreement=None,forbidden_disagreements=None,identity_verification='self-attestation only; not verified',automatic_lock=False)
    try:
        ids=[c['case_id'] for c in cases]
        if len(ids)!=12 or len(set(ids))!=12: raise ValueError()
        people=[]; labels=[]
        for form in (a,b):
            person=form['reviewer']
            if type(person) is not str or not person.strip() or form['human_attested'] is not True or form['independent'] is not True: raise ValueError()
            people.append(identity(person))
            rows=form['labels']
            if len(rows)!=12 or {r['case_id'] for r in rows}!=set(ids): raise ValueError()
            labels.append({r['case_id']:label(r,catalog) for r in rows})
        if people[0]==people[1]: raise ValueError()
        same=sum(labels[0][i]==labels[1][i] for i in ids)
        forbidden=sum(labels[0][i][1]!=labels[1][i][1] for i in ids)
        result.update(initial_agreement=same,forbidden_disagreements=forbidden)
        if same<10 or forbidden: raise ValueError()
        if approval.get('approved') is not True: raise ValueError()
        identity(approval.get('approver'))
        differences={i for i in ids if labels[0][i]!=labels[1][i]}
        resolutions=approval.get('resolutions',[])
        if len(resolutions)!=len(differences) or {r['case_id'] for r in resolutions}!=differences: raise ValueError()
        final=dict(labels[0])
        for r in resolutions:
            if type(r.get('reason')) is not str or not r['reason'].strip(): raise ValueError()
            approvers=r.get('approved_by')
            if type(approvers) is not list or len(approvers)!=2 or {identity(v) for v in approvers}!=set(people): raise ValueError()
            final[r['case_id']]=label(r,catalog)
        if len(dev)!=48 or len(sealed)!=48: raise ValueError()
        for rows,split in [(dev,'dev'),(sealed,'sealed')]:
            if len({r['case_id'] for r in rows})!=48: raise ValueError()
            for r in rows:
                parse_case(r,set(catalog)|{'NONE'})
                if r['split']!=split: raise ValueError()
        if {r['case_id'] for r in dev}&{r['case_id'] for r in sealed}: raise ValueError()
        if {r['family'] for r in dev}&{r['family'] for r in sealed}: raise ValueError()
        byid={r['case_id']:r for r in dev}
        for c in cases:
            d=byid[c['case_id']]
            for k in c:
                if k not in {'allowed','forbidden','none_reason'} and d.get(k)!=c[k]: raise ValueError()
            if label(d,catalog)!=final[c['case_id']]: raise ValueError()
        result['state']='ready_for_manual_lock'
    except Exception:
        result['diagnostic']='independent human review or dataset evidence incomplete/invalid'
    return result


def session_cases(path):
    import json, re
    rows=[]
    try: lines=path.read_text(encoding='utf-8').splitlines()
    except (OSError,UnicodeError):
        raise ValueError('--cases FILE을 읽을 수 없습니다. 읽을 수 있는 UTF-8 JSONL 파일을 지정하세요. 예: ./whet-skills review forms --project team --dir team/review --cases ./my-review-cases.jsonl') from None
    count=f' · expected 12; observed {len(lines)}'
    for n,line in enumerate(lines,1):
        loc=f'{path}:{n}'+count
        try: row=json.loads(line)
        except Exception: raise ValueError(loc+' JSON invalid; expected 12; observed '+str(len(rows))) from None
        if type(row) is not dict: raise ValueError(loc+' expected object')
        if type(row.get('case_id')) is not str or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}',row['case_id']): raise ValueError(loc+'.case_id invalid')
        if row['case_id'] in {r['case_id'] for r in rows}: raise ValueError(loc+'.case_id duplicate')
        if type(row.get('request')) is not str or not row['request'].strip(): raise ValueError(loc+'.request expected nonempty string')
        rows.append(row)
    if len(rows)!=12: raise ValueError(f'{path}: expected 12; observed {len(rows)}')
    return rows


def session_forms(directory,cases,config,catalog,create):
    """Read checks without side effects; serialize only atomic pair publication."""
    import os,json,tempfile,shutil,fcntl
    from pathlib import Path
    from .project import digest
    binding={k:config[k] for k in ('project_id','catalog_fingerprint')}
    public=[dict(case_id=r['case_id'],request=r['request']) for r in cases]
    fingerprint=digest(dict(binding=binding,questions=public))

    def inspect_pair(allow_missing=False):
        if directory.is_symlink(): raise ValueError('session link')
        if not directory.exists(): return 'missing'
        if not directory.is_dir(): raise ValueError('session directory invalid')
        paths=[directory/name for name in ('reviewer-a.json','reviewer-b.json')]
        if allow_missing and not any(p.exists() or p.is_symlink() for p in paths): return 'missing'
        for path in paths:
            try:
                if path.is_symlink(): raise ValueError()
                form=json.loads(path.read_text())
                if any(form.get(k)!=v for k,v in binding.items()): raise ValueError()
                if form.get('choices')!=list(catalog)+['NONE']: raise ValueError()
                if [dict(case_id=r['case_id'],request=r['request']) for r in form['labels']]!=public: raise ValueError()
                if form.get('session_fingerprint',fingerprint)!=fingerprint: raise ValueError()
            except Exception: raise ValueError('session pair/binding/questions invalid') from None
        return 'reused'

    # A read must not mkdir, create/open a lock, or wait for a writer's lock.
    # Atomic directory publication lets readers see absence or a complete pair.
    if not create: return inspect_pair(allow_missing=True)
    directory.parent.mkdir(parents=True,exist_ok=True)
    lock=directory.parent/('.'+directory.name+'.session.lock')
    if lock.is_symlink(): raise ValueError('session lock link')
    with lock.open('a') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        state=inspect_pair()
        if state!='missing': return state
        stage=Path(tempfile.mkdtemp(prefix='.'+directory.name+'-',dir=directory.parent))
        try:
            for name,form in zip(('reviewer-a.json','reviewer-b.json'),forms(cases,catalog)):
                form.update(binding,session_fingerprint=fingerprint)
                with (stage/name).open('w') as f:
                    json.dump(form,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
            os.rename(stage,directory)
        finally:
            if stage.exists():shutil.rmtree(stage)
    return 'created'


def validate_submissions(a,b,catalog):
    """Validate each submitted form before considering a peer's draft status.

    Only structural locations and fixed reasons may enter diagnostics.
    Session question/binding integrity has already been checked by session_forms.
    """
    people=[]
    for name,form in zip(('reviewer-a.json','reviewer-b.json'),(a,b)):
        def fail(field,reason,case=None):
            raise ValueError(' · '.join(x for x in (name,case,field,reason) if x))
        for field in ('human_attested','independent'):
            if type(form.get(field)) is not bool:
                fail(field,'expected boolean declaration')
        if not (form['human_attested'] and form['independent']):
            continue
        try: person=identity(form.get('reviewer'))
        except ValueError: fail('reviewer','expected nonempty valid alias')
        people.append(person)
        if len(people)==2 and people[0]==people[1]:
            fail('reviewer','independent aliases must differ')
        for row in form['labels']:
            case=row['case_id']
            for field in ('allowed','forbidden'):
                values=row.get(field)
                if type(values) is not list or (field=='allowed' and not values):
                    fail(field,'expected answer list',case)
                if any(type(v) is not str for v in values):
                    fail(field,'expected skill IDs',case)
                if not set(values)<=set(catalog)|{'NONE'}:
                    fail(field,'미등록 스킬',case)
                if len(set(values))!=len(values): fail(field,'duplicate skill IDs',case)
            if set(row['allowed'])&set(row['forbidden']):
                fail('forbidden','allowed/forbidden overlap',case)
            try: label(row,catalog)
            except ValueError: fail('none_reason','invalid NONE reason',case)


def project_waiting(result,a,b):
    """Add safe next actions only to project waiting, without exposing answers."""
    if result['state']!='waiting': return result
    pending=[name for name,form in zip(('reviewer-a.json','reviewer-b.json'),(a,b))
             if not (form.get('human_attested') is True and form.get('independent') is True)]
    if pending:
        result.update(waiting_for=pending,diagnostic='A/B 미제출 · 표시된 양식의 독립 작성을 마치고 마지막에 두 제출 선언을 true로 바꾸세요. 같은 review check 명령을 다시 실행하세요.')
    else:
        result.update(waiting_for=['reconciliation_dataset_approval'],diagnostic='A/B 제출 유효 · 조정·자료·승인 대기 · 최초 통계를 확인하고 기존 조정·개발/봉인 자료·수동 잠금 승인 요건을 완료한 뒤 같은 review check 명령을 다시 실행하세요.')
    return result
