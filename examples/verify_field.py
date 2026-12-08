"""Repeat the independent, synthetic check against the frozen Step 4 bundle."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from seme.scenarios import scenario

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
SKILLS = ROOT / "skills"
D, S = BASE / "dint", BASE / "seme"


def load(p):
    return json.loads(p.read_text())


def write(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def run(*args):
    process = subprocess.run([sys.executable, "-B", *map(str,args)], capture_output=True)
    return process.returncode, process.stdout, process.stderr


def check(source, candidate):
    code,out,err=run(SKILLS/"dint/tests/check.py",source,candidate)
    data=json.loads(out)
    assert data["exit"]==code and not err, (source,candidate)
    return {"exit": code, "failures": data["failures"], "undecided": data["unknown"]}


def writing(tmp):
    result={}
    for name in ("unchanged","edited","peer_credit","invented_number","invented_outcome","invented_ownership"):
        result[name]=check(D/"source.txt",D/(name+".json"))
    original=(D/"source.txt").read_text()
    for change in load(D/"packet.json")["changes"]:
        standalone=original.replace(change["before"],change["after"],1)
        write(tmp/"one-edit.json",{"body":standalone,"mode":"minimal"})
        result["only_"+change["id"]]=check(D/"source.txt",tmp/"one-edit.json")
    pairs=load(D/"pairs.json")
    for name,(before,after) in pairs.items():
        (tmp/"clause.txt").write_text(before)
        for key,clause in [("literal",before),("mutation",after)]:
            write(tmp/"clause.json",{"body":clause,"mode":"minimal"})
            result[name+"_"+key]=check(tmp/"clause.txt",tmp/"clause.json")
    code,out,err=run(SKILLS/"dint/tools/polish.py",D/"packet.json")
    details=json.loads(out)
    bodycode,body,bodyerr=run(SKILLS/"dint/tools/polish.py",D/"packet.json","--body-only")
    assert code==bodycode==details["exit"]
    if code:
        assert not body and bodyerr
    else:
        assert body==(D/"edited.txt").read_bytes()
    result["packet"]={"exit":code, "body_bytes":len(body),"failures":details["failures"],
                      "unknown":details["unknown"],"checker":details["preservation"]["exit"]}
    clean_packet=D/"conservative-packet.json"
    code,out,err=run(SKILLS/"dint/tools/polish.py",clean_packet,"--body-only")
    matches=out==load(clean_packet)["body"].encode()
    result["conservative_packet"]={"exit":code,"body_bytes":len(out),"matches_body":matches}
    if code==0 and matches:
        assert (D/"cli-approved.txt").read_bytes() == out
    source=(D/"source.txt").read_text();edited=(D/"edited.txt").read_text()
    pack=load(D/"packet.json")
    result["text"]={"source_chars":len(source),"edited_chars":len(edited),"changes":len(pack["changes"]),
                    "anchors":{anchor:(anchor in edited and anchor in source) for anchor in pack["protected_terms"]},
                    "peer_sentence_preserved":"동료가 장부 양식을 수정했습니다." in edited,
                    "style_sample_only_terms_excluded":all(w not in edited for w in ("악보","월요일","젖어"))}
    return result


def check_selections(tmp):
    original = D / "packet.json"
    frozen = original.read_bytes()
    clean = (D / "cli-approved.txt").read_bytes()
    draft = (D / "source.txt").read_bytes()
    tool = SKILLS / "dint/tools/polish.py"
    for keep, expected, body in [
        (["C2"], 0, clean), (["C1"], 2, b""), (["C1", "C2"], 2, b""),
        ([], 0, draft), (["C2"], 0, clean), ([], 0, draft)
    ]:
        code, output, error = run(tool, original, "--keep", *keep, "--body-only")
        assert (code, output, bool(error)) == (expected, body, bool(expected)), keep
        code, output, _ = run(tool, original, "--keep", *keep)
        review = json.loads(output)
        assert code == review["exit"] == expected
        notes = review["voice_notes"]
        assert [note["phrase"] for note in notes] == ([] if "C2" in keep else ["분류를 진행했습니다"])
        assert all(review["review_body"][n["start"]:n["end"]] == n["phrase"] for n in notes)
        assert [c["id"] for c in review["choices"] if c["selected"]] == keep
        assert review.get("verified_body", "").encode() == body
    # The author may be describing a colleague. Keep the ending and leave the actor open.
    sys.path.insert(0, str(SKILLS / "dint/tools"))
    from polish import voice_notes
    from check import numbers
    peer = "동료는 음원 파일 점검을 진행했어요."
    note, = voice_notes(peer)
    assert peer[note["start"]:note["end"]] == "점검을 진행했어요"
    assert note["suggestion"] == "점검했어요" and "내가" not in note["question"]
    assert voice_notes("동료는 회의를 진행했어요.") == []
    assert numbers("제가 직접 한 일은 두 건이다. 검토는 하루, 수정은 2일 걸렸다.") == {"2건":1, "1일":1, "2일":1}
    assert numbers("담당자가 한 일이 끝났다.") == {}
    assert original.read_bytes() == frozen
    stale = load(original)
    stale["body_sha256"] = "0" * 64
    write(tmp / "stale.json", stale)
    assert run(tool, tmp / "stale.json", "--keep", "--body-only")[:2] == (1, b"")
    assert run(tool, original, "--keep", "C9", "--body-only")[:2] == (2, b"")
    code, out, _ = run(SKILLS / "dint/tools/revert.py", D / "conservative-packet.json",
                       D / "cli-approved.txt", "C1", "--output", tmp / "restored.txt")
    assert code == json.loads(out)["exit"] == 0 and (tmp / "restored.txt").read_bytes() == draft
    print("Dint selection: C2=0, C1=2, both=2, original=0; approved bytes and single revert match")


def knowledge(tmp):
    model=load(S/"model.json")
    raw=dict(line.split(" | ",1) for line in (S/"source.txt").read_text().splitlines()[1:])
    raw["X1"]="추가 기록에서는 짧은 편집본을 봄 청음회 재생 후보에서 제외했다고 명시했다."
    versions={"main":model,"draft":copy.deepcopy(model),"conflict":scenario(model, "conflict")}
    versions["draft"]["rules"]["R1"]["confirmed"]=False
    for version,m in versions.items():
        path=tmp/(version+".json")
        write(path,m)
        code,stdout,_=run(SKILLS/"seme/scripts/model.py",path,"validate")
        assert code==0 and json.loads(stdout)["status"]=="valid"
    results=[]
    for label,cmd,expected,value,expected_sources in load(S/"expect.json"):
        version,_,command=cmd.partition(":") if ":" in cmd else ("main",":",cmd)
        args=command.split()
        code,out,err=run(SKILLS/"seme/scripts/model.py",tmp/(version+".json"),*args)
        assert code==0 and not err
        data=json.loads(out)
        citations=data.get("evidence",[])+[c for p in data.get("proofs",[]) for c in p["sources"]]
        actual=data["value"] if args[0]=="ask" else data["candidates"]
        matches=(
            expected==data["status"] and actual==value
            and set(c["source"] for c in citations)==set(expected_sources)
            and all(c["quote"]==raw[c["source"]] and c["locator"]==(
                "대조 자료 X1" if c["source"]=="X1" else "운영 메모 "+c["source"]) for c in citations)
        )
        results.append({"label":label,"command":cmd,"matches":matches,"result":data})
    cli = SKILLS / "seme/scripts/model.py"
    memo = tmp / "excerpt-source.txt"
    text = (S / "source.txt").read_text().replace("L1 | ", "L1 | 첫 기록. ")
    memo.write_text(text)
    args = (cli, S / "model.json", "case", S / "questions.json", memo, "--title", "기록 대조")
    code, out, _ = run(*args)
    assert code == 0 and json.loads(out)["memo"] == text
    for invalid in (text.replace("L1 | ", "다른위치 | "), text + "\nL1 | 중복 위치"):
        memo.write_text(invalid)
        code, _, error = run(*args)
        assert code == 2 and b"L1" in error
    equipment = S / "equipment/model.json"
    def related(entity):
        code, out, _ = run(cli, equipment, "related", entity)
        assert code == 0
        return json.loads(out)["facts"]
    camera = related("camera")
    assert {(f["id"], f["value"], f["citation"]["source"]) for f in camera} == {("B4", True, "E7"), ("B5", False, "E8")}
    assert all(f["conflict"] and f["direction"] == "incoming" for f in camera)
    assert related("tripod")[0]["approved"] is False and related("park") == []
    assert {f["direction"] for f in related("r17")} == {"incoming", "outgoing"}
    assert run(cli, equipment, "related", "없는 ID")[0] == 2
    corrupt=scenario(model, "f4-fall")
    path=tmp/"contradicts-the-source.json"
    write(path,corrupt)
    v,vo,_=run(SKILLS/"seme/scripts/model.py",path,"validate")
    c,out,_=run(SKILLS/"seme/scripts/model.py",path,"ask","short","eligible","fall")
    return {"cases":results,"source_mismatch_probe":{"changed":"F4.o: spring -> fall (L7 unchanged)",
            "validate_exit":v,"validation":json.loads(vo),"query_exit":c,"answer":json.loads(out)}}


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        tmp=Path(folder)
        code, _, err = run(BASE / "test_dint_workshop.py")
        assert code == 0, err.decode()
        print("Dint workshop: native counts, shared project packets and copy gate")
        code, _, err = run(BASE / "test_dint_pins.py")
        assert code == 0, err.decode()
        print("Dint pins: document scope, overlap, release, rebind and verified export")
        code, out, err = run(BASE / "test_seme_review.py")
        assert code == 0, err.decode()
        print(out.decode().strip())
        code, _, err = run(BASE / "test_seme_compare.py")
        assert code == 0, err.decode()
        print("Seme comparison: registered questions, evidence, order, stale review and new-file export")
        check_selections(tmp)
        results={
                 "dint":writing(tmp),"seme":knowledge(tmp)}

    print("Dint", {key:val["exit"] for key,val in results["dint"].items() if "exit" in val})
    print("Dint text",results["dint"]["text"])
    print("Seme",sum(c["matches"] for c in results["seme"]["cases"]),"/",len(results["seme"]["cases"]))
    probe=results["seme"]["source_mismatch_probe"]
    print("Seme wrong mapping:",probe["validation"]["status"],probe["answer"]["status"],probe["answer"]["value"])
    expected = {"unchanged":0, "edited":2, "peer_credit":1, "invented_number":1,
                "invented_outcome":1, "invented_ownership":2, "only_C1":2, "only_C2":0,
                "packet":2, "conservative_packet":0}
    passed = all(results["dint"][key]["exit"] == code for key, code in expected.items())
    passed &= results["dint"]["packet"]["body_bytes"] == 0
    passed &= results["dint"]["conservative_packet"]["matches_body"]
    passed &= len(results["seme"]["cases"]) == 12 and all(c["matches"] for c in results["seme"]["cases"])
    sys.exit(0 if passed else 1)
