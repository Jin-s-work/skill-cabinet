"""가늠 · 내 사례와 허용 조건 하나를 바꾼 짝문제."""
import argparse
import fcntl
import json
import sys
import unicodedata
from pathlib import Path

from session import PREDICTIONS, write


def label(value):
    return unicodedata.normalize("NFC", value.strip())


class InputError(ValueError):
    def __init__(self, field, message, draft):
        super().__init__(message)
        self.field = field
        self.draft = draft


def make_case(args):
    draft = dict(request=args.request, allowed=args.allow, before=args.before, after=args.after)
    names = (label(line) for entry in args.allow for line in entry.splitlines())
    case = dict(request=args.request.strip(), allowed=list(dict.fromkeys(filter(None, names))),
                before=label(args.before), after=label(args.after))
    for field, message in (("request", "요청을 입력해 주세요."), ("allowed", "허용하는 기능을 입력해 주세요."),
                           ("before", "변경 전 선택을 입력해 주세요."), ("after", "변경 후 선택을 입력해 주세요.")):
        if not case[field]:
            raise InputError(field, message, draft)
    for field in ("before", "after"):
        if "\n" in case[field] or "\r" in case[field]:
            raise InputError(field, "기능 하나를 한 줄로 입력해 주세요.", draft)
    if case["before"] not in case["allowed"]:
        raise InputError("before", "변경 전 선택이 허용 목록에 있는 사례로 시작해 주세요.", draft)
    return case


def paired_case(case, operation, name):
    allowed = case["allowed"]
    if not name or "\n" in name or "\r" in name:
        raise ValueError("기능 이름 하나를 한 줄로 입력해 주세요.")
    if operation == "add":
        if name in allowed:
            raise ValueError("이미 허용하는 기능이에요. 새 기능 하나를 골라 주세요.")
        changed = [*allowed, name]
    elif operation == "remove":
        if name == case["before"]:
            raise ValueError("변경 전 선택은 허용 목록에 남겨 주세요.")
        if name not in allowed:
            raise ValueError("허용 목록에 있는 기능 하나를 골라 주세요.")
        changed = [item for item in allowed if item != name]
    else:
        raise ValueError("더하기 또는 빼기를 골라 주세요.")
    return {**case, "allowed": changed}


def verdict(case, answer):
    view = dict(case=case, first_answer=answer, status="answered" if answer else "waiting")
    if answer:
        after_allowed = case["after"] in case["allowed"]
        category = "정답 유지" if after_allowed else "새 오답"
        view.update(category=category, before_allowed=True, after_allowed=after_allowed,
                    prediction_correct=answer["prediction"] == category)
    return view


def present(state):
    view = dict(source="사용자 연습", **verdict(state["case"], state["first_answer"]))
    if "pair" in state:
        pair = state["pair"]
        case = paired_case(state["case"], pair["operation"], pair["label"])
        view["pair"] = dict(operation=pair["operation"], label=pair["label"],
                            **verdict(case, pair["first_answer"]))
        if pair["first_answer"]:
            view["pair"]["membership"] = {
                "original_allowed": pair["label"] in state["case"]["allowed"],
                "paired_allowed": pair["label"] in case["allowed"],
            }
            changed = view["category"] != view["pair"]["category"]
            after = case["after"]
            membership = "허용" if view["pair"]["after_allowed"] else "불허"
            if changed:
                original = "허용" if view["after_allowed"] else "불허"
                reason = f"변경 후 선택 ‘{after}’의 허용 상태는 {original} → {membership}, 판정은 ‘{view['category']}’ → ‘{view['pair']['category']}’입니다."
            else:
                reason = f"‘{pair['label']}’을 바꿔도 변경 후 선택 ‘{after}’은 계속 {membership} 상태여서 ‘{view['category']}’ 판정이 유지됩니다."
            view["pair"]["effect"] = {"verdict_changed": changed, "reason": reason}
    return view


def start_pair(state, args):
    if not state["first_answer"]:
        raise ValueError("원본의 첫 예측과 이유를 먼저 제출해 주세요.")
    draft = dict(add=args.add, remove=args.remove)
    if bool(args.add) == bool(args.remove):
        raise InputError("operation", "기능 더하기와 빼기 중 한 가지를 골라 주세요.", draft)
    operation = "add" if args.add else "remove"
    names = draft[operation]
    if len(names) != 1:
        raise InputError(operation, "허용 목록에서 기능 하나만 바꿔 주세요.", draft)
    name = label(names[0])
    try:
        paired_case(state["case"], operation, name)
    except ValueError as error:
        raise InputError(operation, str(error), draft) from error
    if "pair" in state:
        if (state["pair"]["operation"], state["pair"]["label"]) != (operation, name):
            raise ValueError("이미 만든 짝문제가 있어요. resume으로 이어 주세요.")
        return False
    state.pop("pair_edit", None)
    state["pair"] = dict(operation=operation, label=name, first_answer=None)
    return True


def run(args):
    path = args.session.resolve()
    case = make_case(args) if args.command == "start" else None
    if case is None and not path.is_file():
        raise ValueError("먼저 이 경로에서 사례를 시작해 주세요.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / ".ganeum-personal.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            state = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(state, dict) or state.get("schema") != "ganeum-personal-v1":
                raise ValueError("사용자 연습 전용 파일을 지정해 주세요.")
            if case is not None and case != state["case"]:
                raise ValueError("다른 사례가 저장되어 있어요. 새 경로를 지정해 주세요.")
        elif case is not None:
            state = dict(schema="ganeum-personal-v1", case=case, first_answer=None)
            write(path, state)
        else:
            raise ValueError("사용자 연습 파일을 찾을 수 없어요.")
        if args.command == "pair" and start_pair(state, args):
            write(path, state)
        if args.command in ("submit", "submit-pair"):
            target = state if args.command == "submit" else state.get("pair")
            if target is None:
                raise ValueError("허용 기능 하나를 바꿔 짝문제를 먼저 만들어 주세요.")
            if target["first_answer"] is not None:
                return present(state)
            prediction = PREDICTIONS.get((args.prediction or "").strip())
            draft = dict(prediction=args.prediction or "", reason=args.reason or "")
            if not (args.reason or "").strip() or not (args.prediction or "").strip():
                view = present(state)
                if args.command == "submit" and any(draft.values()):
                    view["field"] = "reason" if (args.prediction or "").strip() else "prediction"
                    view["draft"] = draft
                return view
            if prediction is None:
                raise InputError("prediction", "정답 유지, 새 오답, 모름 중 하나를 골라 주세요.", draft)
            if len(args.reason.encode("utf-16-le")) > 2000:
                raise InputError("reason", "이유는 웹 입력란과 같이 1000자 이내로 적어 주세요.", draft)
            target.pop("draft_answer", None)
            target["first_answer"] = dict(prediction=prediction, reason=args.reason)
            write(path, state)
        return present(state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--session", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start", parents=[common])
    for name in ("request", "before", "after"):
        start.add_argument("--" + name, default="")
    start.add_argument("--allow", action="append", default=[], help="허용 기능마다 한 번씩 지정")
    commands.add_parser("resume", parents=[common])
    pair = commands.add_parser("pair", parents=[common])
    for flag in ("--add", "--remove"):
        pair.add_argument(flag, action="append", default=[], nargs="?", const="", metavar="기능")
    for name in ("submit", "submit-pair"):
        submit = commands.add_parser(name, parents=[common])
        submit.add_argument("--prediction")
        submit.add_argument("--reason")
    try:
        result = run(parser.parse_args())
    except InputError as error:
        print(json.dumps(dict(status="error", field=error.field, message=str(error), draft=error.draft),
                         ensure_ascii=False), file=sys.stderr)
        return 2
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps(dict(status="error", message=str(error)), ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
