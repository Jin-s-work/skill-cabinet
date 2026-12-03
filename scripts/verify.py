"""Exercise six distributable tools using synthetic inputs and their public commands."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WHET = ROOT / "projects/whet"


class VerificationError(RuntimeError):
    pass


def check(condition, message):
    if not condition:
        raise VerificationError(message)


def run(*args, cwd=ROOT, code=0):
    env = {name: os.environ[name] for name in ("PATH", "LANG", "LC_ALL", "TMPDIR") if name in os.environ}
    process = subprocess.run([sys.executable, "-B", *map(str, args)], cwd=cwd,
                             env=env, capture_output=True, text=True, timeout=60)
    check(process.returncode == code, f"{args[:3]}: expected {code}, got {process.returncode}\n{(process.stderr or process.stdout)[-1500:]}")
    return process.stdout


def whet():
    run("whet-skills", "check", "--skills", "skills", cwd=WHET)
    baseline = run("whet-skills", "demo", cwd=WHET, code=1)
    check(all(s in baseline for s in ("새 오답 · dev-seed-10", "고쳐짐 2 · 새 오답 1", "정답 10 → 11")), "Whet baseline")
    improved = run("whet-skills", "demo", "--scenario", "improved", cwd=WHET)
    check("정답 유지 · dev-seed-03" in improved and "정답 10 → 12" in improved, "Whet improved")
    for scenario, code in [("settings-mismatch", 2), ("budget-exceeded", 3), ("incomplete", 4)]:
        check(run("whet-skills", "demo", "--scenario", scenario, cwd=WHET, code=code) == "", scenario)
    print("PASS  Whet     catalog, case 10 hold, case 03 retained, exit 2/3/4")


def hunchrun(directory):
    bank = directory / "qa-bank.json"
    bank.write_text(json.dumps(dict(case_id="public-qa", request="요약본을 작성해 주세요.",
                                    allowed=["doc-summary"], before="doc-summary", after="action-extract")))
    common = ["--session", directory / "session.json", "--state-root", directory,
              "--source", "qa", "--whet-root", WHET, "--learner", "cabinet-qa"]
    def session(command, *args):
        return json.loads(run("skills/hunchrun/scripts/session.py", command, *common, *args))
    start = session("start", "--qa-bank", bank)
    check(start["case"]["case_id"] == "dev-seed-03" and start["first_submission"] is None, "HunchRun start")
    token = ["--question-token", start["question_token"]]
    first = session("submit", *token, "--prediction", "정답 유지", "--reason", "요약과 할 일 추출이 모두 허용됐다.")
    second = session("submit", *token, "--prediction", "새 오답", "--reason", "두 번째 예측")
    check(first["prediction_correct"] and first["first_submission"]["reason"] == "요약과 할 일 추출이 모두 허용됐다.", "HunchRun grade")
    check(first["first_submission"] == second["first_submission"] == session("resume")["first_submission"], "HunchRun first answer")
    print("PASS  HunchRun case 03, original answer retained after retry and resume")


def submission(directory):
    notice = ROOT / "examples/submission/notice.txt"
    data = json.loads(run("skills/submission-bundle/scripts/requirements.py", "propose", "--input", notice))
    requirements = data["requirements"]
    required = {r["filename"] for r in requirements if r["kind"] == "file" and r["necessity"] == "required"}
    check(required == {"presentation.pdf", "members.csv"}, "submission required names")
    check(len(requirements) == 4 and any(r["kind"] == "url" for r in requirements), "submission URL and count")
    for requirement in requirements:
        for evidence in requirement["evidence"]:
            check(evidence["quote"] in notice.read_text().splitlines()[evidence["line"] - 1], "submission evidence")
    project = directory / "empty-project"
    project.mkdir()
    proposal = directory / "requirements.json"
    proposal.write_text(json.dumps(data, ensure_ascii=False))
    state = directory / "state.json"
    scan = json.loads(run("skills/submission-bundle/scripts/candidates.py", "scan", "--root", project,
                          "--requirements", proposal, "--state", state))
    check(state.is_file() and scan, "submission scan")
    plan = json.loads(run("skills/submission-bundle/scripts/bundle.py", "check", "--state", state, code=2))
    check(plan.get("files_ready") is False and plan["status"] == "blocked", "missing files must block")
    print("PASS  제출 꾸러미  four requirements with line evidence, missing documents blocked")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--whet-tests", action="store_true", help="also run the bundled Whet unittest suite")
    args = parser.parse_args()
    local = ROOT / "verify-work"
    local.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=local) as temp:
        directory = Path(temp)
        os.environ["TMPDIR"] = temp
        whet()
        hunchrun(directory)
        controls = run("skills/anmok/tests/visual_same.py", "--controls")
        check("26 pass, 0 fail" in controls, "Anmok visual controls")
        print("PASS  안목     26 structural and visual control cases")
        evidence = run("examples/verify_field.py")
        check("Seme 12 / 12" in evidence, "field tests")
        print("PASS  Dint     attribution, fabricated outcomes, edit preservation")
        print("PASS  Seme     12 query results with source excerpts")
        submission(directory)
        if args.whet_tests:
            print("Running bundled Whet unittests …", flush=True)
            (WHET / ".tmp").mkdir(exist_ok=True)
            result = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
                                    cwd=WHET, env={"PATH":os.environ["PATH"], "TMPDIR": str(WHET / ".tmp")})
            check(result.returncode == 0, "Whet unittest suite failed")


if __name__ == "__main__":
    try:
        main()
    except (VerificationError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
