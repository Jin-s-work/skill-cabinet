"""Inspect a cited fact and record a review in a new v1 model copy."""
import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from model import Model, require, string, unique_keys


def model_id(data):
    content = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf8")).hexdigest()


def inspect_fact(data, fact_id):
    model = Model(data)
    require(fact_id in model.facts, "unknown fact ID")
    fact = model.facts[fact_id]
    choices = {
        kind: [key for key, entity in model.entities.items() if model.is_a(entity["type"], kind)]
        for kind in model.types
    }
    return {"fact_id": fact_id, "fact": fact, "citation": model.cite(fact["source"]),
            "base_model": model_id(data), "predicates": model.predicates, "entities": model.entities,
            "choices_by_type": choices,
            "sources": [model.cite(key) for key, source in model.sources.items() if source["confirmed"]]}


def decide(data, fact_id, decision, reason, *, subject=None, predicate=None, object_id=None, source=None):
    model = Model(data)
    require(fact_id in model.facts, "unknown fact ID")
    require(decision in ("confirm", "correct", "defer"), "unknown review decision")
    require(string(reason), "검토 사유를 입력하세요.")
    before = model.facts[fact_id]
    after = dict(before)
    edits = {key: val for key, val in (("s", subject), ("p", predicate), ("o", object_id),
                                       ("source", source)) if val is not None}
    if decision == "correct":
        after.update(edits)
        model.check_triple(after["s"], after["p"], after["o"])
        require(after["source"] in model.sources and model.sources[after["source"]]["confirmed"],
                "확인된 기존 출처 ID를 선택하세요.")
        require(after != before, "정정할 연결이나 출처를 바꾸세요.")
    else:
        require(not edits, "확인과 보류는 기존 연결을 유지합니다.")
    result = deepcopy(data)
    history = result.setdefault("seme_reviews", [])
    require(isinstance(history, list), "invalid review history")
    history.append({"base_model": model_id(data), "fact_id": fact_id, "decision": decision,
                    "reason": reason.strip(), "before": dict(before), "after": after.copy(),
                    "citation": model.cite(after["source"])})
    result["facts"][fact_id] = after
    Model(result)
    return result


def undo(data):
    Model(data)
    result = deepcopy(data)
    history = result.get("seme_reviews")
    require(isinstance(history, list) and history, "취소할 검토 기록이 없습니다.")
    change = history.pop()
    fact_id = change["fact_id"]
    require(result["facts"].get(fact_id) == change["after"], "검토 이후 사실이 달라졌습니다.")
    result["facts"][fact_id] = change["before"]
    if not history and model_id(result) != change["base_model"]:
        del result["seme_reviews"]
    require(model_id(result) == change["base_model"], "검토의 기준 모델을 복원할 수 없습니다.")
    Model(result)
    return result


def write_copy(path, data):
    # Publish complete JSON only; an existing file (including the input) always wins.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        name = Path(temp.name)
    try:
        name.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        os.link(name, path)
    finally:
        name.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("inspect").add_argument("fact_id")
    review = commands.add_parser("decide")
    review.add_argument("fact_id")
    review.add_argument("decision", choices=("confirm", "correct", "defer"))
    review.add_argument("--reason", required=True)
    for field in ("subject", "predicate", "object", "source"):
        review.add_argument("--" + field)
    for sub in (review, commands.add_parser("undo")):
        sub.add_argument("--out", required=True, type=Path, help="new model file")
    args = parser.parse_args()
    try:
        data = json.loads(args.model.read_text(encoding="utf8"), object_pairs_hook=unique_keys)
        if args.command == "inspect":
            result = inspect_fact(data, args.fact_id)
        else:
            copy = undo(data) if args.command == "undo" else decide(
                data, args.fact_id, args.decision, args.reason, subject=args.subject,
                predicate=args.predicate, object_id=args.object, source=args.source)
            write_copy(args.out, copy)
            result = {"output": str(args.out), "model_id": model_id(copy)}
            if args.command == "decide":
                result["review"] = copy["seme_reviews"][-1]
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (KeyError, TypeError, AttributeError, ValueError, OSError) as exc:
        print(f"검토 실패: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
