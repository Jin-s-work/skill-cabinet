"""Build a static Skill Cabinet for royces.space; no credentials or visitor data."""
import argparse
import base64
import hashlib
from io import BytesIO
from pathlib import Path
import shutil
import tarfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "gallery/workshop"
REPO = "https://github.com/Jin-s-work/skill-cabinet"
ACTIONS = REPO + "/actions/workflows/verify.yml"
VERSION = "0.27.7"
PACKAGE = f"https://registry.npmjs.org/pyodide/-/pyodide-{VERSION}.tgz"
SHA512 = "RUSVJlhQdfWfgO9hVHCiXoG+nVZQRS5D9FzgpLJ/VcgGBLSAKoPL8kTiOikxbHQm1kRISeWUBdulEgO26qpSRA=="
RUNTIME = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"]


def links(home, source):
    return (f'<nav aria-label="체험 자료" style="display:flex;align-items:center;flex-wrap:wrap;gap:1.2rem;'
            f'max-width:72rem;margin:1rem auto;padding:1rem;color:#23474a;background:#f4f7f3">'
            f'<a href="{home}">스킬 목록</a><a href="{REPO}/tree/main/{source}">소스 코드</a>'
            f'<a href="{ACTIONS}">공개 검증 결과</a></nav>')


def build(out, package):
    # Never overlay an unrelated site or remove a prior release.
    if out.exists() and any(out.iterdir()):
        raise ValueError("choose an empty output directory")
    if base64.b64encode(hashlib.sha512(package).digest()).decode() != SHA512:
        raise ValueError("unexpected Pyodide package digest")
    shutil.copytree(ROOT / "gallery/dist", out, dirs_exist_ok=True)
    shutil.copyfile(ROOT / "docs/workshop-preview.webp", out / "assets/workshop-preview.webp")
    for name in ("lab.html", "hands-on.css", "hands-on.js", "browser-engine.js", "legacy-links.js"):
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
    engine = out / "engine"
    engine.mkdir()
    modules = {"bridge":WEB / "bridge.py", "model":ROOT / "skills/seme/scripts/model.py",
               "requirements":ROOT / "skills/submission-bundle/scripts/requirements.py"}
    for name in ("check", "closed_grammar", "file_grammar"):
        modules[name] = ROOT / "skills/dint/tests" / (name + ".py")
    for name, src in modules.items():
        shutil.copyfile(src, engine / (name + ".txt"))
    examples = out / "examples"
    examples.mkdir()
    for dest, src in [("pairs.json", "dint/pairs.json"), ("club.json", "seme/model.json"),
                      ("memo.txt", "seme/source.txt"), ("notice.txt", "submission/notice.txt")]:
        shutil.copyfile(ROOT / "examples" / src, examples / dest)
    index = out / "index.html"
    html = index.read_text().replace("</head>", '<script src="legacy-links.js"></script></head>')
    for before, after in [("dint-seme.html#dint","lab.html?skill=dint"),
                          ("dint-seme.html#seme","lab.html?skill=seme"), ("submission.html","lab.html?skill=submission")]:
        if before not in html:
            raise ValueError("missing local entry " + before)
        html = html.replace(before, after)
    index.write_text(html)
    for name, home, source in [("cabinet.html", "./", "projects/whet"), ("practice/index.html", "../", "skills/hunchrun")]:
        p = out / name
        p.write_text(p.read_text().replace("</body>", links(home, source) + "</body>"))
    demo = (ROOT / "skills/anmok/examples/d-event/live/index.html").read_text()
    (out / "anmok-reading.html").write_text(demo.replace("<body>", "<body>" + links("./", "skills/anmok"), 1))
    # Preserve direct URLs formerly served by the local Python gallery.
    for name, target in [("dint-seme.html","dint"), ("submission.html","submission")]:
        (out / name).write_text(f'<!doctype html><html lang="ko"><meta charset="utf-8"><title>스킬 체험</title>'
                                f'<a href="lab.html?skill={target}">체험 열기</a><script>'
                                f'location.replace("lab.html?skill="+(location.hash==="#seme"?"seme":"{target}"))'
                                '</script></html>')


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
