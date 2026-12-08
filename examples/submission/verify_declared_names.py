"""Exercise declared ZIP member names using synthetic, same-named source files."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[2] / "skills/parcel/scripts"
HEADER = "관찰표 CSV 1개를 제출하세요."
PACK = "꾸러미: ZIP survey.zip; 내부경로: log/"
NORTH = "지역,수량\n북쪽,7\n".encode()
SOUTH = "지역,수량\n남쪽,12\n".encode()


def run(tool, *args, code=0):
    result = subprocess.run([sys.executable, "-B", SCRIPTS / (tool + ".py"), *map(str, args)],
                            capture_output=True, text=True, check=False)
    assert result.returncode == code, (args, result.stdout, result.stderr)
    return json.loads(result.stdout)


def save(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def verify(root):
    project = root / "project"
    for side, data in [("north", NORTH), ("south", SOUTH)]:
        folder = project / side
        folder.mkdir(parents=True)
        (folder / "field.csv").write_bytes(data)
    examples = [
        ("space", [HEADER, "관찰표 파일명: 북쪽 관찰표.csv"], "북쪽 관찰표.csv", []),
        ("version", [HEADER, "관찰표 파일명: 제비.v2.csv"], "제비.v2.csv", []),
        ("inline", ["관찰표 CSV 1개를 파일명 제비.v2.csv로 제출하세요."], "제비.v2.csv", []),
        ("quoted", [HEADER, "관찰표 파일명: “북쪽, 바다.csv”"], "북쪽, 바다.csv", []),
        ("ambiguous", [HEADER, "관찰표 파일명: 북쪽 관찰표.csv 또는 남쪽 관찰표.csv"], None, [2]),
        ("comma", [HEADER, "관찰표 파일명: 북쪽.csv, 남쪽.csv"], None, [2]),
        ("incomplete", [HEADER, "관찰표 파일명: 담당자에게 문의"], None, [2]),
        ("conflicting", [HEADER, "관찰표 파일명: 북쪽 관찰표.csv", "관찰표 파일명: 제비.v2.csv"], None, [2, 3]),
        ("unassigned", [HEADER, "동영상 CSV 1개를 제출하세요.", "파일명: 제비.v2.csv"], None, [3]),
    ]
    checks = []
    for case, lines, name, problem in examples:
        dest = root / case
        dest.mkdir()
        notice = dest / "notice.txt"
        notice.write_text("\n".join([*lines, PACK, ""]), encoding="utf-8")
        requirements = run("requirements", "propose", "--input", notice, code=2 if problem else 0)
        state = dest / "state.json"
        scan = run("candidates", "scan", "--root", project, "--state", state, "--requirements",
                   save(dest / "requirements.json", requirements))
        row = scan["items"][0]
        run("candidates", "choose", "--state", state, "--id", row["id"], "--path", "north/field.csv",
            "--reason", "북쪽 원본 확인")
        archive = dest / "survey.zip"
        plan = run("bundle", "plan", "--state", state, "--output", archive, code=2 if problem else 0)
        if problem:
            assert all(str(n) + "행" in plan["error"] and lines[n-1] in plan["error"] for n in problem), plan
            assert not archive.exists()
            checks.append({"case": case, "exit": 2, "error": plan["error"]})
            continue
        assert not requirements["questions"] and row["requirement"]["filename"] == name
        plan_file = save(dest / "plan.json", plan)
        approval = run("bundle", "approve", "--plan", plan_file, "--hash", plan["plan_sha256"],
                       "--reviewer", "합성 QA", "--reason", "선택한 제출 경로 확인")
        run("bundle", "build", "--plan", plan_file, "--approval", save(dest / "approval.json", approval))
        member = "log/" + name
        with ZipFile(archive) as opened:
            assert opened.testzip() is None and opened.namelist() == [member]
            data = opened.read(member)
            assert data == NORTH
        checks.append({"case": case, "exit": 0, "member": member, "sha256": hashlib.sha256(data).hexdigest()})
    assert (project / "north/field.csv").read_bytes() == NORTH and (project / "south/field.csv").read_bytes() == SOUTH
    save(root / "cli.json", checks)
    print(f"PASS  Parcel  {len(checks)} declared-name cases with ZIP contents and cited notice lines")


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
