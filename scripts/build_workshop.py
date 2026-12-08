"""Build a static Skill Cabinet for royces.space; no credentials or visitor data."""
import argparse
import base64
import hashlib
import re
import json
from io import BytesIO
from pathlib import Path
import shutil
import sys
import tarfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "gallery"))
from anmok_pages import PAGES
sys.path.insert(0, str(ROOT / "examples"))
from seme.scenarios import scenario

WEB = ROOT / "gallery/workshop"
REPO = "https://github.com/Jin-s-work/skill-cabinet"
ACTIONS = REPO + "/actions/workflows/verify.yml"
VERSION = "0.27.7"
PACKAGE = f"https://registry.npmjs.org/pyodide/-/pyodide-{VERSION}.tgz"
SHA512 = "RUSVJlhQdfWfgO9hVHCiXoG+nVZQRS5D9FzgpLJ/VcgGBLSAKoPL8kTiOikxbHQm1kRISeWUBdulEgO26qpSRA=="
RUNTIME = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"]


def links(home, source):
    return ('<nav aria-label="체험 자료" class="workshop-resources">'
            f'<a href="{home}">스킬 목록</a><a href="{REPO}/tree/main/{source}">소스 코드</a>'
            f'<a href="{ACTIONS}">공개 검증 결과</a></nav>')


def write_anmok_zip(source, destination):
    patterns = ("SKILL.md", "references/*.md", "assets/OFL-SUIT.txt", "assets/suit-portfolio.woff2",
                "examples/**/*.md", "examples/**/*.html", "examples/**/*.css", "tests/*.py", "tests/local-click.js", "tests/fixtures/*.json")
    files = sorted(path for pattern in patterns for path in source.glob(pattern) if path.is_file())
    with ZipFile(destination, "w") as archive:
        for path in files:
            info = ZipInfo("anmok/" + path.relative_to(source).as_posix())
            info.compress_type = ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, path.read_bytes())


def build(out, package):
    from workshop_reports import render as render_whet_report
    # Never overlay an unrelated site or remove a prior release.
    if out.exists() and any(out.iterdir()):
        raise ValueError("choose an empty output directory")
    if base64.b64encode(hashlib.sha512(package).digest()).decode() != SHA512:
        raise ValueError("unexpected Pyodide package digest")
    shutil.copytree(ROOT / "gallery/dist", out, dirs_exist_ok=True)
    shutil.copyfile(ROOT / "docs/workshop-preview.webp", out / "assets/workshop-preview.webp")
    for name in ("lab.html", "hands-on.css", "hands-on.js", "dint-selection.js", "seme-review.js", "seme-compare.js", "parcel-example.js", "parcel-choice.css", "parcel-personal.html", "parcel-personal.css", "parcel-personal.js", "browser-engine.js"):
        shutil.copyfile(WEB / name, out / name)
    runtime = out / "runtime" / VERSION
    runtime.mkdir(parents=True)
    with tarfile.open(fileobj=BytesIO(package), mode="r:gz") as archive:
        for name in RUNTIME:
            item = archive.getmember("package/" + name)
            if not item.isfile():
                raise ValueError(name)
            (runtime / name).write_bytes(archive.extractfile(item).read())
    shutil.copyfile(WEB / "PYODIDE-LICENSE.txt", runtime / "LICENSE.txt")
    (out / "vendor").mkdir(exist_ok=True)
    shutil.copyfile(WEB / "vendor/pypdf-6.21.4.zip", out / "vendor/pypdf-6.21.4.zip")
    engine = out / "engine"
    engine.mkdir()
    modules = {"pins": ROOT / "skills/dint/tools/pins.py",
               "polish": ROOT / "skills/dint/tools/polish.py", "bridge":WEB / "bridge.py", "model":ROOT / "skills/seme/scripts/model.py",
               "review": ROOT / "skills/seme/scripts/review.py", "compare": ROOT / "skills/seme/scripts/compare.py",
               "parcel_personal": WEB / "parcel_personal.py",
               "candidates": ROOT / "skills/parcel/scripts/candidates.py", "bundle": ROOT / "skills/parcel/scripts/bundle.py",
               "requirements":ROOT / "skills/parcel/scripts/requirements.py"}
    for name in ("check", "closed_grammar", "file_grammar"):
        modules[name] = ROOT / "skills/dint/tests" / (name + ".py")
    for name, src in modules.items():
        shutil.copyfile(src, engine / (name + ".txt"))
    examples = out / "examples"
    examples.mkdir()
    for dest, src in [("packet.json", "dint/packet.json"), ("peer_credit.json", "dint/peer_credit.json"),
                      ("pairs.json", "dint/pairs.json"), ("club.json", "seme/model.json"), ("questions.json", "seme/questions.json"),
                      ("memo.txt", "seme/source.txt"), ("club-conflict.txt", "seme/conflict-source.txt"),
                      ("equipment.json", "seme/equipment/model.json"), ("equipment-memo.txt", "seme/equipment/source.txt"),
                      ("equipment-questions.json", "seme/equipment/questions.json"), ("notice.txt", "submission/notice.txt")]:
        shutil.copyfile(ROOT / "examples" / src, examples / dest)
    shutil.copyfile(ROOT / "skills/dint/examples/writing-desk.json", examples / "writing-desk.json")
    workshop = ROOT / "skills/dint/examples/workshop"
    catalog = json.loads((workshop / "projects.json").read_text())
    shutil.copyfile(workshop / "projects.json", examples / "dint-projects.json")
    for project, entry in catalog.items():
        for doc in entry["documents"]:
            filename = f"{project}-{doc}.json"
            shutil.copyfile(workshop / filename, examples / filename)
    for base_name, names in [("club", ("f4-fall", "conflict", "locator", "pending")),
                             ("equipment", ("equipment-mismatch", "equipment-locator"))]:
        base = json.loads((examples / (base_name + ".json")).read_text(encoding="utf8"))
        for name in names:
            (examples / (name + ".json")).write_text(json.dumps(scenario(base, name), ensure_ascii=False), encoding="utf8")
    index = out / "index.html"
    html = index.read_text()
    for before, after in [("dint-seme.html#dint","lab.html?skill=dint"),
                          ("dint-seme.html#seme","lab.html?skill=seme"), ("submission.html","lab.html?skill=parcel")]:
        if before not in html:
            raise ValueError("missing local entry " + before)
        html = html.replace(before, after)
    index.write_text(html)
    for name, home, source in [("cabinet.html", "./", "projects/whet"), ("practice/index.html", "../", "skills/ganum")]:
        p = out / name
        p.write_text(p.read_text().replace("</body>", links(home, source) + "</body>"))
    for name, render in PAGES.items():
        page = render()
        if name == "anmok-reading.html":
            page = page.replace("<body>", "<body>" + links("./", "skills/anmok"), 1)
        (out / name).write_text(page)
    write_anmok_zip(ROOT / "skills/anmok", out / "anmok.zip")
    # The public CDN caches ZIP and JS assets. Version both installation entry points.
    archive_version = hashlib.sha256((out / "anmok.zip").read_bytes()).hexdigest()[:12]
    for name in ("anmok-before-after.html", "app.js"):
        entry = out / name
        entry.write_text(re.sub(r'href="anmok\.zip(?:\?v=[^"]+)?"',
                                f'href="anmok.zip?v={archive_version}"', entry.read_text()))
    cabinet = out / "cabinet.html"
    script_version = hashlib.sha256((out / "app.js").read_bytes()).hexdigest()[:12]
    cabinet.write_text(re.sub(r'src="\./app\.js\?v=[^"]+"',
                              f'src="./app.js?v={script_version}"', cabinet.read_text()))
    parcel_example = ROOT / "examples/submission"
    shutil.copyfile(parcel_example / "parcel-folder.json", examples / "parcel-folder.json")
    for edition in ("round-a", "round-b"):
        target = examples / "parcel" / edition
        target.mkdir(parents=True)
        shutil.copyfile(parcel_example / "project" / edition / "presentation.pdf", target / "presentation.pdf")
        shutil.copyfile(parcel_example / "covers" / (edition + ".png"), target / "cover.png")
    (examples / "parcel/additions").mkdir()
    shutil.copyfile(parcel_example / "additions/members.csv", examples / "parcel/additions/members.csv")
    archives = [
        (out / "parcel.zip", ROOT / "skills", ["parcel/SKILL.md", "parcel/scripts/requirements.py",
         "parcel/scripts/candidates.py", "parcel/scripts/bundle.py"]),
        (examples / "parcel-example.zip", parcel_example, ["notice.txt", "project/round-a/presentation.pdf",
         "project/round-b/presentation.pdf", "project/source/presentation.pptx",
         "project/supplement/notes.md", "additions/members.csv"]),
    ]
    for destination, directory, members in archives:
        with ZipFile(destination, "w") as archive:
            for member in members:
                info = ZipInfo(member)
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, (directory / member).read_bytes())
    # Preserve direct URLs formerly served by the local Python gallery.
    for name, target in [("dint-seme.html","dint"), ("submission.html","parcel")]:
        (out / name).write_text(f'<!doctype html><html lang="ko"><meta charset="utf-8"><title>스킬 체험</title>'
                                f'<a href="lab.html?skill={target}">체험 열기</a><script>'
                                f'location.replace("lab.html?skill="+(location.hash==="#seme"?"seme":"{target}"))'
                                '</script></html>')


    # Preserve the original bookshop and its archived visual comparisons.
    for page in out.rglob("*.html"):
        if page.name in {"anmok-original.html", "anmok-reading.html"}:
            continue
        html = page.read_text(encoding="utf-8")
        if page.parent.parent == out / "whet" and page.name == "index.html":
            html = render_whet_report(html)
        if "</head>" in html:
            css = "../" * (len(page.relative_to(out).parts) - 1) + "workshop-type.css"
            styles = f'<link rel="stylesheet" href="{css}">'
            if 'workshop-layout.css' not in html:
                layout = css.replace("workshop-type.css", "workshop-layout.css?v=ganum1")
                styles += f'<link rel="stylesheet" href="{layout}">'
            page.write_text(html.replace("</head>", styles + "</head>", 1), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runtime-archive", type=Path, help="use an already downloaded, checksum-verified archive")
    args = parser.parse_args()
    if args.runtime_archive:
        data = args.runtime_archive.read_bytes()
    else:
        with urlopen(PACKAGE, timeout=60) as response:
            data = response.read()
    build(args.output, data)
