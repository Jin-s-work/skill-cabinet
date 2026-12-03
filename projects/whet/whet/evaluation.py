"""Validate paired mock runs and classify each case in each round."""

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .catalog import InputError

NONE = "NONE"
NONE_REASONS = {"no_skill_needed", "user_forbade", "needs_info", "out_of_scope"}
ABORTS = {"budget_exceeded": "예산 초과", "model_changed": "실행 중 모델·버전 변경"}
ERRORS = {"timeout", "provider_error"}


@dataclass(frozen=True)
class Case:
    allowed: frozenset[str]
    forbidden: frozenset[str]
    none_reason: str | None


@dataclass(frozen=True)
class Config:
    model: str
    version: str
    settings: dict[str, int | float | str]


@dataclass(frozen=True)
class Row:
    case_id: str
    round_number: int
    selection: str | None
    status: str = "ok"


@dataclass(frozen=True)
class Run:
    config: Config
    rows: tuple[Row, ...]
    state: str = "complete"


@dataclass(frozen=True)
class Pair:
    case_id: str
    round_number: int
    before: str
    after: str
    category: str
    forbidden: bool
    none_reason: str | None


class RunStopped(ValueError):
    """A runtime failure with a user-facing exit code."""

    def __init__(self, code: int, detail: str):
        super().__init__(detail)
        self.code = code


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"JSON 키 중복 {key}")
        result[key] = value
    return result


def read_cases(path: Path, catalog: dict[str, str]) -> dict[str, Case]:
    cases = {}
    choices = set(catalog) | {NONE}
    try:
        with path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                try:
                    data = json.loads(line, object_pairs_hook=unique_object)
                    case_id, case = parse_case(data, choices)
                    if case_id in cases:
                        raise InputError(f"사례 ID 중복 {case_id}")
                except json.JSONDecodeError as exc:
                    raise InputError(f"{path}:{line_number} · JSON 형식 오류 ({exc.msg})") from exc
                except InputError as exc:
                    raise InputError(f"{path}:{line_number} · {exc}") from exc
                cases[case_id] = case
    except (OSError, UnicodeError) as exc:
        raise InputError(f"{path} · 시드 읽기 실패") from exc
    if not cases:
        raise InputError(f"{path} · 사례 누락")
    return cases


def parse_case(data, choices: set[str]) -> tuple[str, Case]:
    if not isinstance(data, dict):
        raise InputError("사례는 JSON 객체여야 함")
    for key in ("case_id", "family", "split", "source", "request", "slice"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise InputError(f"{key} 누락 또는 형식 오류")
    return parse_label(data, choices)


def parse_label(data, choices):
    if not isinstance(data, dict) or not isinstance(data.get("case_id"), str) or not data["case_id"].strip():
        raise InputError("case_id 형식 오류")
    labels = {}
    for key in ("allowed", "forbidden"):
        values = data.get(key)
        if not isinstance(values, list) or any(
            not isinstance(value, str) or value not in choices for value in values
        ):
            raise InputError(f"{key} 누락 또는 카탈로그에 없는 선택")
        labels[key] = frozenset(values)
        if len(labels[key]) != len(values):
            raise InputError(f"{key} 안에 선택 중복")
    allowed, forbidden = labels["allowed"], labels["forbidden"]
    if not allowed or allowed & forbidden:
        raise InputError("허용 선택이 비었거나 금지 선택과 겹침")
    reason = data.get("none_reason")
    if NONE in allowed:
        if not isinstance(reason, str) or reason not in NONE_REASONS:
            raise InputError("NONE 이유 코드 누락 또는 형식 오류")
    elif "none_reason" not in data or reason is not None:
        raise InputError("none_reason은 NONE 허용 사례에만 지정")
    return data["case_id"], Case(allowed, forbidden, reason)


def index_run(run: Run, expected: set[tuple[str, int]],
              side: str) -> dict[tuple[str, int], Row]:
    indexed = {}
    for row in run.rows:
        key = (row.case_id, row.round_number)
        label = f"{side} {row.case_id} · {row.round_number}회차"
        if type(row.round_number) is not int or key not in expected:
            raise InputError(f"{label} · 예상 밖 비교 키")
        if key in indexed:
            raise InputError(f"{label} · 비교 키 중복")
        if row.status == "ok":
            if not isinstance(row.selection, str) or not row.selection:
                raise InputError(f"{label} · 선택 누락")
        elif row.status not in ERRORS or row.selection is not None:
            raise InputError(f"{label} · 선택과 실행 상태 형식 오류")
        indexed[key] = row
    return indexed


def compare(cases: dict[str, Case], rounds: tuple[int, ...], before: Run, after: Run,
            choices: set[str]) -> list[Pair]:
    if not cases or not rounds:
        raise InputError("사례 또는 기대 회차 누락")
    if any(type(number) is not int or number < 1 for number in rounds):
        raise InputError("기대 회차 형식 오류")
    if len(set(rounds)) != len(rounds):
        raise InputError("기대 회차 중복")
    if before.config != after.config:
        raise InputError("비교 쌍 모델·버전·설정 불일치")

    keys = [(case_id, number) for number in sorted(rounds) for case_id in cases]
    expected = set(keys)
    sides = (("전", before), ("후", after))
    indexed = [index_run(run, expected, side) for side, run in sides]
    for side, run in sides:
        if run.state in ABORTS:
            raise RunStopped(3, f"{side} 실행 중단 · {ABORTS[run.state]}")
        if run.state != "complete":
            raise InputError(f"{side} 실행 상태 형식 오류")
    for (side, _), rows in zip(sides, indexed):
        for case_id, number in keys:
            if (case_id, number) not in rows:
                raise InputError(f"{side} {case_id} · {number}회차 · 비교 키 누락")
        for row in rows.values():
            if row.status == "ok" and row.selection not in choices:
                raise InputError(f"{side} {row.case_id} · {row.round_number}회차 · 카탈로그에 없는 선택")
    for (side, _), rows in zip(sides, indexed):
        for row in rows.values():
            if row.status in ERRORS:
                raise RunStopped(4, f"{side} {row.case_id} · {row.round_number}회차 · "
                                    f"모의 최종 상태로 실행 불완전 ({row.status})")

    return [classify(cases[key[0]], indexed[0][key], indexed[1][key]) for key in keys]


CATEGORIES = {
    (False, True): "고쳐짐",
    (True, False): "새 오답",
    (True, True): "정답 유지",
    (False, False): "오답 유지",
}


def classify(case: Case, before: Row, after: Row) -> Pair:
    category = CATEGORIES[before.selection in case.allowed, after.selection in case.allowed]
    return Pair(before.case_id, before.round_number, before.selection, after.selection,
                category, after.selection in case.forbidden, case.none_reason)


def gate_reasons(pairs: list[Pair]) -> list[str]:
    reasons = []
    if any(pair.category == "새 오답" for pair in pairs):
        reasons.append("새 오답")
    if any(pair.forbidden for pair in pairs):
        reasons.append("금지 선택")

    by_round = {}
    for pair in pairs:
        by_round.setdefault(pair.round_number, Counter())[pair.category] += 1
    for number, counts in by_round.items():
        fixed, regressed = counts["고쳐짐"], counts["새 오답"]
        if fixed == regressed == 0:
            reasons.append(f"{number}회차 개선 없음")
        elif fixed == regressed:
            reasons.append(f"{number}회차 동률")
        elif fixed < regressed:
            reasons.append(f"{number}회차 고쳐짐보다 새 오답이 많음")
    return reasons
