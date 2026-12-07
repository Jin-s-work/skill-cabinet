"""Command-line entry points for the local phase-one contract."""

import argparse
import sys
from collections import Counter
from pathlib import Path

from .catalog import InputError, read_catalog
from .evaluation import NONE, Pair, RunStopped, compare, gate_reasons, read_cases
from .fixtures import DEMO_SCENARIOS, FakeRouter

ROOT = Path(__file__).resolve().parent.parent


def demo_inputs(catalog: dict[str, str], scenario: str = "baseline"):
    cases = read_cases(ROOT / "data" / "dev-seed.v3.ko.jsonl", catalog)
    router = FakeRouter()
    return cases, (1,), router.run("before", scenario), router.run("after", scenario)


def show_card(pairs: list[Pair], *, show_kept_changes: bool = False, source: str | None = None) -> int:
    reasons = gate_reasons(pairs)
    code = int(bool(reasons))
    print(source + " 영향 카드" if source else "모의 영향 카드 (실모델 결과 아님)")
    print("판정 보류 · " + " · ".join(reasons) if reasons else "판정 제안 가능")
    for pair in pairs:
        labels = []
        if pair.category == "새 오답":
            labels.append(pair.category)
        if show_kept_changes and pair.category == "정답 유지" and pair.before != pair.after:
            labels.append(pair.category)
        if pair.forbidden:
            labels.append("금지 선택")
        if labels:
            print(f"{' · '.join(labels)} · {pair.case_id} · {pair.round_number}회차 · "
                  f"{pair.before} → {pair.after}")
    round_numbers = sorted({pair.round_number for pair in pairs})
    for number in round_numbers:
        rows = [pair for pair in pairs if pair.round_number == number]
        prefix = f"{number}회차 · " if len(round_numbers) > 1 else ""
        counts = Counter(pair.category for pair in rows)
        print(prefix + " · ".join(f"{label} {counts[label]}" for label in
                                 ("고쳐짐", "새 오답", "정답 유지", "오답 유지")))
        before = counts["새 오답"] + counts["정답 유지"]
        after = counts["고쳐짐"] + counts["정답 유지"]
        print(f"{prefix}{len(rows)}건 · 정답 {before} → {after} · 순증 {after - before:+d}")
    for pair in pairs:
        if pair.none_reason is not None:
            expectation = "기대 선택에 NONE 포함"
            detail = f"기대 라벨 이유 {pair.none_reason}"
        elif NONE in (pair.before, pair.after):
            expectation = "기대 선택에 NONE 없음"
            detail = "허용되지 않은 예측 NONE (시드 이유 코드 없음)"
        else:
            continue
        print(f"NONE 검토 · {pair.case_id} · {pair.round_number}회차 · {expectation} · "
              f"실제 선택 전 {pair.before} → 후 {pair.after} · {detail}")
    print(f"종료코드 {code}")
    return code


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    from .runtime_layout import ensure_runtime_layout
    try:
        ensure_runtime_layout()
    except (OSError, ValueError) as exc:
        print('runtime layout rejected: '+str(exc), file=sys.stderr)
        return 2
    if argv and argv[0] == 'dashboard':
        from .dashboard import cli
        return cli(argv[1:])
    if argv and argv[0] == "integration":
        from .integration import run
        return run(argv[1:])
    if argv and argv[0] == "period-close":
        from .step5 import run
        return run(argv[1:])
    if argv and argv[0] == "execution":
        from .execution import run
        return run(argv[1:])
    if argv and argv[0] == "host-adapter":
        from .host_events import run
        return run(argv[1:])
    if argv and argv[0] == "pilot":
        from .pilot_status import cli
        return cli(argv[1:])
    if argv and argv[0] == "project":
        from .project import cli
        return cli(argv[1:])
    if len(argv)>1 and argv[0]=="improve" and argv[1] in {"preview","approve","publish"}:
        from .publish import cli
        return cli(argv[1:])
    if argv and argv[0] == "eval":
        from .eval_stage2 import cli
        return cli(argv[1:])
    if argv and argv[0] == "improve":
        from .improve import cli
        return cli(argv[1:])
    parser = argparse.ArgumentParser(prog="whet-skills", description="로컬 스킬 선택 비교 · integration evaluate/signature --help · period-close --help · execution --help")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("pilot", help="읽기 전용 파일럿 상태 · pilot status --help")
    commands.add_parser("eval", help="독립 컨텍스트 전후 평가 · simulation/live")
    commands.add_parser("improve", help="개발 데이터 freeze·계획·설명 후보 생성")
    coverage = commands.add_parser("coverage", help="선택을 실행하기 전 사례별 정답 범위 집계")
    coverage.add_argument("--skills", type=Path, required=True, help="SKILL.md 카탈로그")
    coverage.add_argument("--cases", type=Path, required=True, help="비교용 라벨 JSONL 또는 프로젝트 CSV")
    coverage.add_argument("--target", help="점검할 스킬 ID (기본값은 전체 스킬)")
    coverage.add_argument("--min-required", type=int, help="대상만 정답인 사례의 최소 건수")
    coverage.add_argument("--json", action="store_true", help="자동화용 JSON 출력")
    recorded = commands.add_parser("compare", help="사용자 제공 기록 비교")
    for flag in ("skills", "cases", "before", "after"):
        recorded.add_argument("--" + flag, type=Path, required=True)
    recorded.add_argument("--rounds", type=int, default=1)
    behavior = commands.add_parser("behavior", help="고정 라벨 기반 family 행동 진단")
    for flag in ("skills", "cases", "before", "after", "relations"):
        behavior.add_argument("--" + flag, type=Path, required=True)
    behavior.add_argument("--rounds", type=int, default=1)
    behavior.add_argument("--target", required=True)
    behavior.add_argument("--json", action="store_true")
    demo = commands.add_parser("demo", help="고정 응답으로 모의 영향 카드를 출력")
    demo.add_argument("--scenario", choices=DEMO_SCENARIOS, default="baseline",
                      help="로컬 고정 응답 또는 실행 상태를 선택")
    check = commands.add_parser("check", help="SKILL.md 헤더와 카탈로그를 검사")
    check.add_argument("--skills", type=Path, required=True, help="스킬 카탈로그 디렉터리")
    adapter = commands.add_parser("adapter", help="로컬 합성 이벤트만 수집")
    adapter.add_argument("--db", type=Path, required=True)
    report_cmd = commands.add_parser("report", help="독립 정적 HTML")
    report_cmd.add_argument("--db", type=Path, required=True)
    report_cmd.add_argument("--html", type=Path)
    report_cmd.add_argument("--start")
    report_cmd.add_argument("--end")
    review = commands.add_parser("review", help="독립 검수 준비/잠금 전 확인")
    review.add_argument("action", choices=["forms", "check"])
    review.add_argument("--dir", type=Path, required=True)
    review.add_argument("--session")
    sandbox = commands.add_parser("sandbox", help="오프라인 합성 승인 실험 전용")
    sandbox.add_argument("action", choices=["init","compare","approve","preview","seal","classify","cleanup-approve","disable","select","rollback"])
    sandbox.add_argument("--lab", type=Path, required=True)
    sandbox.add_argument("--simulate")
    sandbox.add_argument("--candidate", choices=["candidate1","candidate2"], default="candidate1")
    phase4 = commands.add_parser("synthetic", help="Phase4 fixed offline fixtures only")
    phase4.add_argument("action", choices=["aa","pin","final3"])
    phase4.add_argument("--lab", type=Path, default=Path(".tmp/final3-lab"))
    phase4.add_argument("--scenario", choices=["pass","unstable","missing","duplicate","model","description","new-wrong","forbidden","no-improvement"], default="pass")
    for cmd in (adapter, report_cmd, review):
        cmd.add_argument('--project', type=Path)
    adapter.add_argument('--events', type=Path)
    review.add_argument('--cases', type=Path)
    args = parser.parse_args(argv)
    if args.command == "coverage":
        from .coverage import execute
        return execute(args)
    if args.command == "behavior":
        from .behavior import execute
        return execute(args)
    if args.command == "compare":
        from .recorded import execute
        return execute(args)
    if args.command == "synthetic":
        try:
            from .phase4 import execute
            return execute(args)
        except Exception:
            print("진단 · 합성 비교 입력/상태 오류\n종료코드 2", file=sys.stderr)
            return 2

    if args.command == "sandbox":
        try:
            from .sandbox import execute, CleanupRejected
            return execute(args)
        except CleanupRejected as exc:
            print('진단 · '+str(exc)+'\n종료코드 2',file=sys.stderr);return 2
        except Exception:
            print("진단 · 합성 실험 입력/상태 오류\n종료코드 2", file=sys.stderr)
            return 2
    if args.command in {"adapter", "report", "review"}:
        return phase2(args)

    try:
        if args.command == "check":
            catalog = read_catalog(args.skills)
            print(f"카탈로그 {len(catalog)}개 · 형식·중복 검사 통과")
            for name in sorted(catalog):
                print(name)
            print("종료코드 0")
            return 0
        catalog = read_catalog(ROOT / "skills")
        cases, rounds, before, after = demo_inputs(catalog, args.scenario)
        choices = set(catalog) | {NONE}
        pairs = compare(cases, rounds, before, after, choices)
    except (InputError, RunStopped) as exc:
        code = exc.code if isinstance(exc, RunStopped) else 2
        print(f"진단 · {exc}\n종료코드 {code}", file=sys.stderr)
        return code
    return show_card(pairs, show_kept_changes=args.scenario == "improved")


def phase2(args):
    import json
    from .telemetry import Store, synthetic_events, report, safe_path, write_output
    from .review import forms, assess
    try:
        project=getattr(args,'project',None)
        catalog=None
        if project and args.command=='review':
            if args.cases is None:
                raise ValueError('--cases FILE required/readable; ./whet-skills review forms --project team --dir team/review --cases ./my-review-cases.jsonl')
            from .review import session_cases
            cases=session_cases(args.cases)
        if project:
            from .project import context
            _,project_config,catalog=context(project)
        if args.command == "adapter":
            with Store(args.db,project=project) as store:
                events=[json.loads(line) for line in args.events.read_text().splitlines()] if args.events else synthetic_events()
                committed=0
                from .telemetry import EventConflict
                for position,event in enumerate(events,1):
                    try: store.ingest(event)
                    except (EventConflict,ValueError):
                        print(json.dumps(dict(error='event_conflict_or_invalid',conflicts=int(isinstance(__import__('sys').exc_info()[1],EventConflict)),committed=committed,retry_line=position)),file=sys.stderr)
                        return 2
                    committed+=1
            print("사용자 제공 로컬 이벤트 파일 수집 완료 · source는 입력자 선언 · 외부 검증 없음" if args.events else "합성 이벤트 수집 완료 · ops도 합성 · SDK 호환 미검증")
        elif args.command == "report":
            if project and args.html is None:
                from .report_snapshots import publish
                snapshot,latest=publish(project,args.db,args.start,args.end)
                print(f'report snapshot: {snapshot} · latest: {latest}')
                return 0
            if args.html is None: raise ValueError('--html required without --project')
            if project:
                from .project import atomic
                output=args.html.resolve()
                if args.html.is_symlink() or output != project.resolve()/'report.html': raise ValueError('project HTML path')
                if output.exists(): raise ValueError('existing export preserved; use report --project TEAM --db TEAM/events.db')
            else: output = safe_path(args.html, "html")
            if output == args.db.resolve(): raise ValueError('HTML/database path collision')
            with Store(args.db, readonly=True,project=project) as store:
                from .report_snapshots import bounds
                start,end=bounds(store,args.start,args.end,project=bool(project))
                content = report(store, start, end)
            if project: atomic(output,content)
            else: write_output(output, content, "html")
            print("프로젝트 로컬 이벤트 HTML 생성 완료" if project else "로컬 합성 HTML 생성 완료")
        else:
            if project:
                directory=args.dir.resolve()
                if args.dir.is_symlink() or directory != project.resolve()/'review': raise ValueError()
                if args.session is not None:
                    import re
                    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}',args.session): raise ValueError('session ID invalid')
                    parent=project.resolve()/'review-sessions'
                    if parent.is_symlink(): raise ValueError('session parent link')
                    directory=parent/args.session
            else: directory = safe_path(args.dir, "review_dir")
            if not project:
                cases = [json.loads(line) for line in (args.cases or ROOT/"data/dev-seed.v3.ko.jsonl").read_text().splitlines()]
            if project:
                from .review import session_cases, session_forms
                state=session_forms(directory,cases,project_config,catalog,args.action=='forms')
                if args.action=='forms':
                    print(f'session {args.session or "default"} {state} · questions 12 · {directory / "reviewer-a.json"} · {directory / "reviewer-b.json"}')
                    return 0
                if state=='missing':
                    from .review import project_waiting
                    result=project_waiting(assess(cases,{}, {}, [], [], {}, catalog=catalog),{}, {})
                    print(json.dumps(result,ensure_ascii=False,sort_keys=True))
                    return 1
            elif args.session is not None: raise ValueError('--session requires --project')
            if args.action == "forms":
                directory.mkdir(parents=True, exist_ok=True)
                for name,form in zip(("reviewer-a.json", "reviewer-b.json"), forms(cases,catalog) if catalog is not None else forms(cases)):
                    if project:
                        form['project_id']=project_config['project_id']
                        form['catalog_fingerprint']=project_config['catalog_fingerprint']
                    path = directory/name if project else safe_path(directory/name, "review")
                    if not path.exists():
                        if project:
                            from .project import dump
                            dump(path,form)
                        else: write_output(path, json.dumps(form,ensure_ascii=False,indent=2)+"\n", "review")
                print("독립 빈 검수 양식 준비 · 대기 · 자동 잠금 없음")
            else:
                def load(name,default):
                    path=directory/name if project else safe_path(directory/name, "review")
                    return json.loads(path.read_text()) if path.exists() else default
                if project:
                    for name in ('reviewer-a.json','reviewer-b.json'):
                        form=load(name,{})
                        if form.get('project_id')!=project_config['project_id'] or form.get('catalog_fingerprint')!=project_config['catalog_fingerprint']: raise ValueError()
                if project:
                    from .review import validate_submissions
                    validate_submissions(load('reviewer-a.json',{}),load('reviewer-b.json',{}),catalog)
                result=assess(cases,load("reviewer-a.json",{}),load("reviewer-b.json",{}),load("dev.json",[]),load("sealed.json",[]),load("approval.json",{}),**({"catalog":catalog} if catalog is not None else {}))
                if project:
                    from .review import project_waiting
                    result=project_waiting(result,load('reviewer-a.json',{}),load('reviewer-b.json',{}))
                print(json.dumps(result,ensure_ascii=False,sort_keys=True))
                return 0 if result["state"]=="ready_for_manual_lock" else 1
        return 0
    except Exception as exc:
        detail=str(exc) if isinstance(exc,ValueError) and not isinstance(exc,__import__('json').JSONDecodeError) else 'local input/output invalid'
        guidance=(('해당 파일을 고친 뒤 같은 review check 명령을 다시 실행하세요' if args.action=='check' else '입력 파일을 고친 뒤 같은 review forms 명령을 다시 실행하세요') if args.command=='review' else ('use report --project TEAM --db TEAM/events.db' if args.command=='report' and project else 'local input/output validation'))
        print(f"진단 · {detail} · {guidance}\n종료코드 2",file=sys.stderr)
        return 2
