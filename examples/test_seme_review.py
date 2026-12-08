"""Run the Seme review CLI end to end using only public synthetic inputs."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from seme.scenarios import scenario

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills/seme/scripts"


def cli(tool, *args, ok=True):
    result = subprocess.run([sys.executable, "-B", SCRIPTS / (tool + ".py"), *args],
                            text=True, capture_output=True)
    assert result.returncode == (0 if ok else 2), (args, result.returncode, result.stderr)
    if ok:
        assert not result.stderr
        return json.loads(result.stdout)
    assert result.stderr and not result.stdout


def run(tmp):
    original = json.loads((HERE / "seme/model.json").read_text())
    base = tmp / "case.json"
    bad = scenario(original, "f4-fall")
    base.write_text(json.dumps(bad))
    frozen = base.read_bytes()

    def ask(path, season):
        return cli("model", path, "ask", "short", "eligible", season)

    before = ask(base, "fall")
    assert before["value"] is True and "F4" in before["proofs"][0]["facts"]
    info = cli("review", base, "inspect", "F4")
    assert info["fact"]["o"] == "fall" and info["citation"]["quote"] == "‘골목’은 봄 청음회의 순서다."
    assert set(info["choices_by_type"]["Event"]) == {"fall", "spring"}
    after = tmp / "reviewed.json"
    cmd = ("decide", "F4", "correct", "--reason", "L7에 적힌 행사와 대조", "--out", after)
    for extra in [(), ("--object", "recording"), ("--object", "typo"), ("--predicate", "listed"),
                  ("--subject", "short"), ("--object", "spring", "--source", "NEW")]:
        cli("review", base, *cmd, *extra, ok=False)
        assert not after.exists()
    cli("review", base, *cmd, "--reason", " ", "--object", "spring", ok=False)
    record = cli("review", base, *cmd, "--object", "spring", "--source", "L7")["review"]
    assert record["base_model"] == info["base_model"] and record["citation"] == info["citation"]
    assert record["before"] == bad["facts"]["F4"] and record["after"] == original["facts"]["F4"]
    assert record["fact_id"] == "F4" and record["decision"] == "correct" and record["reason"]
    assert cli("model", after, "validate")["status"] == "valid"
    assert ask(after, "spring") == ask_original(original, "spring", tmp)
    assert [c["source"] for c in ask(after, "spring")["proofs"][0]["sources"]] == ["L2", "L7", "L3"]
    assert ask(after, "fall")["status"] == "unknown" and ask(after, "fall")["proofs"] == []
    cli("review", base, *cmd, "--object", "spring", ok=False)
    cli("review", base, "decide", "F4", "confirm", "--reason", "재확인", "--out", base, ok=False)
    for choice in ("defer", "confirm"):
        copy = tmp / (choice + ".json")
        cli("review", base, "decide", "F4", choice, "--reason", "담당자 검토", "--out", copy)
        assert ask(copy, "fall") == before
        assert json.loads(copy.read_text())["seme_reviews"][-1]["decision"] == choice
    restored = tmp / "restored.json"
    cli("review", after, "undo", "--out", restored)
    assert json.loads(restored.read_text()) == bad and ask(restored, "fall") == before
    assert base.read_bytes() == frozen
    print("Seme review: correct, confirm, defer, undo, type/source checks, immutable base")


def ask_original(model, season, tmp):
    path = tmp / "original.json"
    path.write_text(json.dumps(model))
    return cli("model", path, "ask", "short", "eligible", season)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder))
