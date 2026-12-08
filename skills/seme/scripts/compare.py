"""Compare registered questions on two v1 models and export the reviewed snapshot."""
import argparse
import json
from pathlib import Path
import sys

from model import Model, ModelError, questions_by_id, unique_keys
from review import model_id, write_copy


def ordered(items):
    return sorted(items, key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False))


def snapshot(model, question):
    args = question["args"]
    try:
        if question["kind"] == "resolve":
            answer = model.resolve(*args, explain=True)
            return {"status": answer["status"], "candidates": sorted(answer["candidates"]),
                    "evidence": ordered(answer["evidence"] + answer["label_evidence"])}
        answer = model.ask(*args, explain=True)
    except ModelError as exc:
        return {"status": "invalid_query", "error": str(exc)}

    # Keep each premise and rule attached to its own citation and proof polarity.
    proofs = []
    for proof in answer["proofs"]:
        facts = []
        rule = None
        for step in proof["steps"]:
            entry = {"id": step["id"], **step["citation"]}
            if step["kind"] == "fact":
                facts.append({**entry, "triple": step["triple"]})
            else:
                rule = {**entry, "predicates": step["predicates"]}
        proofs.append({"value": proof["value"], "facts": sorted(facts, key=lambda fact: fact["id"]),
                       "rule": rule})
    state = {"status": answer["status"], "value": answer["value"], "evidence": ordered(proofs)}
    if answer.get("pending_facts"):
        state["pending_facts"] = ordered(answer["pending_facts"])
    return state


def compare(base, candidate, registry):
    before_model, after_model = Model(base), Model(candidate)
    registered = questions_by_id(registry)
    rows = []
    for key in sorted(registered):
        question = registered[key]
        before, after = snapshot(before_model, question), snapshot(after_model, question)
        changes = [field for field in ("status", "value", "candidates", "evidence", "pending_facts", "error")
                   if (field in before, before.get(field)) != (field in after, after.get(field))]
        rows.append({"id": key, "label": question["label"], "kind": question["kind"], "args": question["args"],
                     "before": before, "after": after, "changes": changes})
    report = {"base_model": model_id(base), "candidate_model": model_id(candidate),
              "registry_id": model_id(registered), "rows": rows}
    return {**report, "review_id": model_id(report)}


def confirm(base, candidate, registry, expected):
    report = compare(base, candidate, registry)
    if report["review_id"] != expected:
        return {"status": "stale", "comparison": report}
    return {"status": "confirmed", "model_id": report["candidate_model"], "model": candidate}


def load(path):
    return json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique_keys)


def emit(data):
    print(json.dumps(data, ensure_ascii=False, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("base", "candidate", "questions"):
        parser.add_argument(field, type=Path)
    modes = parser.add_subparsers(dest="action", required=True)
    modes.add_parser("preview")
    save = modes.add_parser("confirm")
    save.add_argument("review_id", help="review_id of the comparison you read")
    for sub in (save, modes.add_parser("review", help="compare, then choose confirm or cancel")):
        sub.add_argument("--out", required=True, type=Path, help="new version file")
    args = parser.parse_args()

    def inputs():
        return load(args.base), load(args.candidate), load(args.questions)

    try:
        if args.action != "confirm":
            report = compare(*inputs())
            emit(report)
            if args.action == "preview":
                return 0
            expected = report["review_id"]
        else:
            expected = args.review_id
        while True:
            if args.action == "review":
                print("새 파일로 확정하려면 confirm, 취소하려면 cancel을 입력하세요.", file=sys.stderr, flush=True)
                choice = sys.stdin.readline().strip()
                if choice in ("cancel", ""):
                    emit({"status": "cancelled"})
                    return 0
                if choice != "confirm":
                    continue
            result = confirm(*inputs(), expected)
            if result["status"] == "confirmed":
                write_copy(args.out, result.pop("model"))
                emit({**result, "output": str(args.out)})
                return 0
            emit(result)
            if args.action != "review":
                return 3
            print("비교 대상이 바뀌었습니다. 갱신된 차이를 확인하세요.", file=sys.stderr, flush=True)
            expected = result["comparison"]["review_id"]
    except (ValueError, KeyError, AttributeError, TypeError, OSError) as exc:
        print(f"비교 실패: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
