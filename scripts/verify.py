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


def run(*args, cwd=ROOT, code=0, stderr=False):
    env = {name: os.environ[name] for name in ("PATH", "LANG", "LC_ALL", "TMPDIR") if name in os.environ}
    process = subprocess.run([sys.executable, "-B", *map(str, args)], cwd=cwd,
                             env=env, capture_output=True, text=True, timeout=60)
    check(process.returncode == code, f"{args[:3]}: expected {code}, got {process.returncode}\n{(process.stderr or process.stdout)[-1500:]}")
    return process.stderr if stderr else process.stdout


def whet():
    run("whet-skills", "check", "--skills", "skills", cwd=WHET)
    baseline = run("whet-skills", "demo", cwd=WHET, code=1)
    check(all(s in baseline for s in ("새 오답 · dev-seed-10", "고쳐짐 2 · 새 오답 1", "정답 10 → 11")), "Whet baseline")
    improved = run("whet-skills", "demo", "--scenario", "improved", cwd=WHET)
    check("정답 유지 · dev-seed-03" in improved and "정답 10 → 12" in improved, "Whet improved")
    for scenario, code in [("settings-mismatch", 2), ("budget-exceeded", 3), ("incomplete", 4)]:
        check(run("whet-skills", "demo", "--scenario", scenario, cwd=WHET, code=code) == "", scenario)
    print("PASS  Whet     catalog, case 10 hold, case 03 retained, exit 2/3/4")


def ganum(directory):
    bank = directory / "qa-bank.json"
    bank.write_text(json.dumps(dict(case_id="public-qa", request="요약본을 작성해 주세요.",
                                    allowed=["doc-summary"], before="doc-summary", after="action-extract")))
    common = ["--session", directory / "session.json", "--state-root", directory,
              "--source", "qa", "--whet-root", WHET, "--learner", "cabinet-qa"]
    def session(command, *args):
        return json.loads(run("skills/ganum/scripts/session.py", command, *common, *args))
    start = session("start", "--qa-bank", bank)
    check(start["case"]["case_id"] == "dev-seed-03" and start["first_submission"] is None, "가늠 start")
    token = ["--question-token", start["question_token"]]
    first = session("submit", *token, "--prediction", "정답 유지", "--reason", "요약과 할 일 추출이 모두 허용됐다.")
    second = session("submit", *token, "--prediction", "새 오답", "--reason", "두 번째 예측")
    check(first["prediction_correct"] and first["first_submission"]["reason"] == "요약과 할 일 추출이 모두 허용됐다.", "가늠 grade")
    check(first["first_submission"] == second["first_submission"] == session("resume")["first_submission"], "가늠 first answer")
    legacy = json.loads(run("skills/hunchrun/scripts/session.py", "resume", *common))
    check(legacy["first_submission"] == first["first_submission"], "legacy Ganum session")
    print("PASS  Ganum case 03, first answer retained through both CLI paths")


def personal_practice(directory):
    script = "skills/ganum/scripts/personal.py"
    case = ["--request", "회의 메모를 정리해 줘.", "--before", "문서 요약", "--after", "할 일 추출"]
    invalid_path = directory / "invalid-personal.json"
    fields = dict(request=" 회의 메모를 정리해 줘. ", allowed=["문서 요약", "할 일 추출"],
                  before="문서 요약", after="할 일 추출")
    for field, value in [("request", "  "), ("allowed", []), ("before", ""), ("after", ""), ("before", "일정 조회")]:
        draft = {**fields, field: value}
        args = []
        for key in ("request", "before", "after"):
            if draft[key]:
                args.extend(["--" + key, draft[key]])
        for allowed_name in draft["allowed"]:
            args.extend(["--allow", allowed_name])
        error = json.loads(run(script, "start", "--session", invalid_path, *args, code=2, stderr=True))
        check(error["field"] == field and error["draft"] == draft and not invalid_path.exists(),
              "invalid personal input returns original fields without creating a session")
    for expected, allowed in [("새 오답", []), ("정답 유지", ["--allow", "할 일 추출"])]:
        session = ["--session", directory / f"personal-{expected}.json"]
        start = json.loads(run(script, "start", *session, *case, "--allow", "문서 요약", *allowed))
        waiting = json.loads(run(script, "submit", *session, "--prediction", "새 오답", "--reason", "  "))
        check(waiting.pop("draft") == dict(prediction="새 오답", reason="  ") and waiting.pop("field") == "reason"
              and start == waiting == json.loads(run(script, "resume", *session))
              and waiting["status"] == "waiting" and "category" not in waiting,
              "personal practice waits for first reason")
        run(script, "pair", *session, "--add", "일정 조회", code=2)
        answer = json.loads(run(script, "submit", *session, "--prediction", "새 오답", "--reason", "첫 이유"))
        retry = json.loads(run(script, "submit", *session, "--prediction", "모름", "--reason", "다른 이유"))
        check(answer["category"] == expected and answer["before_allowed"] and
              answer["after_allowed"] == (expected == "정답 유지"), "personal practice verdict")
        check(answer == retry == json.loads(run(script, "resume", *session)), "personal first answer frozen")
        for field, invalid in [("operation", []), ("remove", ["--remove", "문서 요약"]),
                               ("add", ["--add", "문서 요약"]), ("add", ["--add", "A\nB"]),
                               ("add", ["--add", "A", "--add", "B"]),
                               ("operation", ["--add", "A", "--remove", "B"])]:
            error = json.loads(run(script, "pair", *session, *invalid, code=2, stderr=True))
            check(error["field"] == field and "draft" in error, "point to the rejected pair field")
        check(json.loads(run(script, "resume", *session)) == answer, "invalid edits must preserve original")
        change = ["--remove" if allowed else "--add", "할 일 추출"]
        draft = json.loads(run(script, "pair", *session, *change))
        check(draft["pair"]["status"] == "waiting" and "category" not in draft["pair"] and "effect" not in draft["pair"], "pair verdict hidden")
        check(json.loads(run(script, "submit", *session, "--reason", "원본 재시도")) == draft,
              "original retry must not answer the pair")
        check(json.loads(run(script, "submit-pair", *session, "--prediction", "모름", "--reason", "  ")) == draft,
              "blank pair reason must wait")
        completed = json.loads(run(script, "submit-pair", *session, "--prediction", "모름", "--reason", "두 번째 이유"))
        pair = completed.pop("pair")
        check(pair["membership"] == dict(original_allowed=bool(allowed), paired_allowed=not allowed),
              "changed feature membership from both actual allowlists")
        check(pair["effect"]["verdict_changed"] and "할 일 추출" in pair["effect"]["reason"], "pair decision explained")
        check(completed == answer and pair["category"] == ("새 오답" if allowed else "정답 유지") and
              pair["first_answer"]["reason"] == "두 번째 이유", "pair must preserve both answers")
        for cmd in (["resume"], ["pair", *change], ["submit-pair", "--prediction", "새 오답", "--reason", "재시도"]):
            check(json.loads(run(script, cmd[0], *session, *cmd[1:])) == dict(answer, pair=pair), "pair retry/resume")
    extra = ["--session", directory / "personal-unrelated.json"]
    run(script, "start", *extra, *case, "--allow", "문서 요약")
    run(script, "submit", *extra, "--prediction", "새 오답", "--reason", "원본 이유")
    run(script, "pair", *extra, "--add", "번역")
    same = json.loads(run(script, "submit-pair", *extra, "--prediction", "정답 유지", "--reason", "짝문제 이유"))
    check(not same["pair"]["effect"]["verdict_changed"] and "계속 불허" in same["pair"]["effect"]["reason"],
          "unrelated allowlist addition must preserve the verdict")
    old = directory / "session.json"
    original = old.read_bytes()
    run(script, "start", "--session", old, *case, "--allow", "문서 요약", code=2)
    check(old.read_bytes() == original, "personal practice must preserve original v4 session")
    print("PASS  가늠     내 사례 두 판정, 대기, 첫 답 보존, v4 기록 분리")


def submission(directory):
    notice = ROOT / "examples/submission/notice.txt"
    data = json.loads(run("skills/parcel/scripts/requirements.py", "propose", "--input", notice))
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
    scan = json.loads(run("skills/parcel/scripts/candidates.py", "scan", "--root", project,
                          "--requirements", proposal, "--state", state))
    check(state.is_file() and scan, "submission scan")
    plan = json.loads(run("skills/parcel/scripts/bundle.py", "check", "--state", state, code=2))
    check(plan.get("files_ready") is False and plan["status"] == "blocked", "missing files must block")
    # Three candidates separate same bytes, same name, and the operator's decision.
    for folder, name, content in [("a", "members.csv", "id,name\n1,A"), ("b", "members.csv", "id,name\n2,B"),
                                  ("c", "copy.csv", "id,name\n1,A")]:
        (project / folder).mkdir()
        (project / folder / name).write_text(content)
    scan = json.loads(run("skills/parcel/scripts/candidates.py", "rescan", "--state", state))
    row = next(item for item in scan["items"] if item["requirement"].get("filename") == "members.csv")
    check(row["aliases"][0]["paths"] == ["a/members.csv", "c/copy.csv"] and
          row["same_name_different_content"] == [{"name":"members.csv", "paths":["a/members.csv","b/members.csv"]}]
          and row["selection"] is None, "group candidates within the requirement without choosing")
    print("PASS  Parcel  four requirements with line evidence, missing documents blocked")
    print(run("examples/submission/verify_declared_names.py", directory / "declared-names").strip())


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
        ganum(directory)
        personal_practice(directory)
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
