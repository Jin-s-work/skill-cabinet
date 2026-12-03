"""Describe what a labeled dataset can exercise before collecting any model selections."""

from collections import Counter
import csv
import json
import sys

from .catalog import InputError, read_catalog
from .evaluation import NONE
from .recorded import read_labels


def read_cases(path, choices):
    if path.suffix.lower() != ".csv":
        return read_labels(path, choices)
    from .project import case_rows
    try:
        return {row["case_id"]: case for _, row, case in case_rows(path, choices)}
    except csv.Error:
        raise InputError(f"{path.name} · CSV 따옴표·필드 길이 확인") from None


def report(cases, skills):
    required = Counter()
    optional = Counter()
    forbidden = Counter()
    for case in cases.values():
        counts = required if len(case.allowed) == 1 else optional
        counts.update(case.allowed)
        forbidden.update(case.forbidden)

    total = len(cases)
    return {
        "schema_version": 1,
        "case_count": total,
        "none_only": required[NONE],
        "skills": {
            skill: {
                "required": required[skill],
                "optional": optional[skill],
                "not_allowed": total - required[skill] - optional[skill],
                "explicitly_forbidden": forbidden[skill],
            }
            for skill in sorted(skills)
        },
        "minimum": None,
    }


def print_report(result):
    print(f"정답표 구성 · 고유 사례 {result['case_count']}건 · NONE만 정답 {result['none_only']}건")
    print("스킬 | 단독 정답 | 복수 허용 | 불허 | 불허 중 명시적 금지")
    for skill, row in result["skills"].items():
        print(f"{skill} | {row['required']} | {row['optional']} | {row['not_allowed']} | {row['explicitly_forbidden']}")
    minimum = result["minimum"]
    if minimum is not None:
        status = f"{minimum['missing']}건 부족" if minimum["missing"] else "충족"
        print(f"단독 정답 목표 · {minimum['target']} · 현재 {minimum['observed']}건 / 최소 {minimum['required']}건 · {status}")


def execute(args):
    try:
        try:
            catalog = read_catalog(args.skills)
        except InputError:
            raise InputError(f"{args.skills} · SKILL.md 헤더·ID·중복 확인") from None
        if args.target is not None and args.target not in catalog:
            raise InputError("--target · 등록된 스킬 ID 필요")
        if args.min_required is not None and (args.target is None or args.min_required < 0):
            raise InputError("--min-required · 대상 스킬과 0 이상의 최소 건수 필요")
        cases = read_cases(args.cases, set(catalog) | {NONE})
    except InputError as exc:
        print(f"진단 · {exc}", file=sys.stderr)
        return 2

    result = report(cases, catalog if args.target is None else [args.target])
    missing = 0
    if args.min_required is not None:
        observed = result["skills"][args.target]["required"]
        missing = max(0, args.min_required - observed)
        result["minimum"] = dict(target=args.target, required=args.min_required,
                                 observed=observed, missing=missing, met=missing == 0)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print_report(result)
    return int(missing > 0)
