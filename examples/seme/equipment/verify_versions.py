"""Run the equipment handoff through the CLI and save evidence in a new directory."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[2] / "skills/seme/scripts"
REGISTRY = HERE / "questions.json"
REASON = "창구 인수표 E7에 반납 장비가 카메라 3호로 적혀 있다."


def run(script, *args, code=0, stdin=None):
    result = subprocess.run([sys.executable, "-B", str(script), *map(str, args)], input=stdin,
                            text=True, capture_output=True)
    assert result.returncode == code, (args, result.returncode, result.stderr)
    return result.stdout


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def questions(path):
    return {q["id"]: json.loads(run(SCRIPTS / "model.py", path, "question", REGISTRY, q["id"]))
            for q in load(REGISTRY)}


def changed(report):
    return {row["id"]: row["changes"] for row in report["rows"] if row["changes"]}


def verify(out):
    out.mkdir(exist_ok=False, parents=True)
    canonical = HERE / "model.json"
    source_bytes = canonical.read_bytes()
    old, locator = out / "before.json", out / "locator.json"
    for name, path in [("equipment-mismatch", old), ("equipment-locator", locator)]:
        path.write_text(run(HERE.parent / "scenarios.py", name), encoding="utf8")
    old_bytes = old.read_bytes()
    assert json.loads(run(SCRIPTS / "model.py", old, "validate"))["status"] == "valid"
    inspected = json.loads(run(SCRIPTS / "review.py", old, "inspect", "B4"))
    assert (inspected["fact"]["o"], inspected["citation"]["source"]) == ("recorder", "E7")
    assert "카메라 3호" in inspected["citation"]["quote"]
    candidate, confirmed = out / "candidate.json", out / "confirmed.json"
    run(SCRIPTS / "review.py", old, "decide", "B4", "correct", "--object", "camera", "--source", "E7",
        "--reason", REASON, "--out", candidate)
    assert load(candidate)["facts"] == load(canonical)["facts"]
    assert load(candidate)["seme_reviews"][0]["base_model"] == inspected["base_model"]

    def compare(base, draft, *args, **kwargs):
        return run(SCRIPTS / "compare.py", base, draft, REGISTRY, *args, **kwargs)

    main = json.loads(compare(old, candidate, "preview"))
    assert changed(main) == {q: ["status", "value", "evidence"] for q in ("return-camera", "return-recorder")}
    cancelled = out / "cancelled.json"
    assert '"cancelled"' in compare(old, candidate, "review", "--out", cancelled, stdin="cancel\n")
    assert not cancelled.exists()
    compare(old, candidate, "confirm", main["review_id"], "--out", confirmed)
    compare(old, candidate, "confirm", main["review_id"], "--out", confirmed, code=2)
    assert load(confirmed) == load(candidate)
    undo = out / "restored.json"
    run(SCRIPTS / "review.py", candidate, "undo", "--out", undo)
    assert load(undo) == load(old)
    before, after = questions(old), questions(confirmed)
    for key, state, value in [("return-camera", "supported", False), ("return-recorder", "supported", True)]:
        assert (before[key]["status"], before[key]["value"]) == (state, value)
    assert after["return-recorder"]["status"] == "unknown" and not after["return-recorder"]["proofs"]
    assert after["return-camera"]["status"] == "conflict"
    assert {(p["value"], p["facts"][0], p["sources"][0]["source"]) for p in after["return-camera"]["proofs"]} == {
        (True, "B4", "E7"), (False, "B5", "E8")}
    assert before == questions(undo)
    position = json.loads(compare(canonical, locator, "preview"))
    assert changed(position) == {"return-camera": ["evidence"]}
    one_field = load(canonical)
    one_field["sources"]["E7"]["locator"] = "창구 인수표 개정본 2쪽 7행"
    assert load(locator) == one_field

    active = out / "active-base.json"
    active.write_bytes(old_bytes)
    initial = json.loads(compare(active, candidate, "preview"))
    replacement = deepcopy(load(active))
    replacement["sources"]["E9"]["locator"] = "창고 점검표 개정본 9행"
    write(active, replacement)
    stale_out = out / "reconfirmed.json"
    stale = json.loads(compare(active, candidate, "confirm", initial["review_id"], "--out", stale_out, code=3))
    assert not stale_out.exists() and stale["status"] == "stale"
    fresh = stale["comparison"]
    assert fresh == json.loads(compare(active, candidate, "preview"))
    assert main["candidate_model"] == fresh["candidate_model"] and main["review_id"] != fresh["review_id"]
    assert changed(fresh) == {**changed(main), "return-light": ["evidence"]}
    compare(active, candidate, "confirm", fresh["review_id"], "--out", stale_out)
    assert load(stale_out) == load(candidate)
    assert old.read_bytes() == old_bytes and canonical.read_bytes() == source_bytes
    write(out / "cli.json", {"reason": REASON, "before": before, "after": after, "correction": main,
                             "locator": position, "stale": fresh, "stale_exit": 3, "overwrite_exit": 2,
                             "cancel_creates_file": False, "old_restored": True})
    print("장비 8문항 · 정정 2/8 · 위치만 1/8 · 기준 교체 3/8 · 취소·확정·재확정·옛 파일 재열기 통과")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_output_directory", type=Path)
    verify(parser.parse_args().new_output_directory)
