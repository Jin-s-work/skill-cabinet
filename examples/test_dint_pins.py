"""Synthetic document pin regressions, including CLI output gating."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples/dint"
TOOLS = ROOT / "skills/dint/tools"
sys.path.insert(0, str(TOOLS))
from pins import edit_pins, inspect_pins, occurrences
from polish import apply_choices, select_changes


def command(tool, *args):
    return subprocess.run([sys.executable, "-B", TOOLS / tool, *args], capture_output=True)


class DocumentPins(unittest.TestCase):
    def setUp(self):
        self.packet = json.loads((EXAMPLES / "packet.json").read_bytes())

    def test_legacy_empty_and_repeated(self):
        self.assertNotIn("pins", self.packet)
        self.assertEqual(select_changes(self.packet, ["C2"])["verified_body"].encode(),
                         (EXAMPLES / "cli-approved.txt").read_bytes())
        for bad in ("", "  "):
            with self.assertRaises(ValueError):
                occurrences(self.packet["draft"], bad)
        snippet = "😀한글"
        draft = "이전 " + snippet + " 다음. 다른 " + snippet + " 끝."
        doc = {"draft": draft, "changes": []}
        ambiguous = edit_pins(doc, "add", text=snippet)
        self.assertTrue(ambiguous["needs_choice"])
        first, second = ambiguous["matches"]
        self.assertNotEqual(first["left"], second["left"])
        self.assertNotEqual(first["right"], second["right"])
        self.assertEqual(second["start"], draft.rindex(snippet))
        self.assertNotEqual(second["start"], len(draft[:second["start"]].encode("utf-16-le")) // 2)
        doc.update(edit_pins(doc, "add", text=snippet, start=second["start"]))
        pin, = doc["pins"]
        self.assertEqual(draft[pin["start"]:pin["end"]], snippet)
        self.assertEqual(pin["end"] - pin["start"], 3)
        self.assertEqual(inspect_pins(doc)["pins"][0]["status"], "fixed")
        broken = {**doc, "pins": [{**pin, "start": pin["start"] - 1}]}
        self.assertEqual(inspect_pins(broken)["pins"][0]["status"], "reselect")

    def test_overlap_keeps_other_choices_and_checks_facts_after_release(self):
        p = self.packet
        snapshot = copy.deepcopy(p)
        for phrase in (p["changes"][0]["before"], "쪽지를 펼쳐"):
            pinned = {**p, **edit_pins(p, "add", text=phrase)}
            result = select_changes(pinned, ["C1", "C2"])
            self.assertEqual(result["exit"], 0)
            self.assertEqual(result["conflicts"], {"C1": ["P1"]})
            self.assertEqual([c["selected"] for c in result["choices"]], [False, True])
            self.assertEqual(result["verified_body"].encode(), (EXAMPLES / "cli-approved.txt").read_bytes())
            self.assertEqual(select_changes(pinned, [])["verified_body"], p["draft"])
            # A second independent pin still blocks C1 after only P1 is released.
            twice = {**pinned, **edit_pins(pinned, "add", text="책 제목을 모르는 경우와")}
            once = {**twice, **edit_pins(twice, "release", pin_id="P1")}
            self.assertEqual(select_changes(once, ["C1", "C2"])["conflicts"], {"C1": ["P2"]})
            unpinned = {**once, **edit_pins(once, "release", pin_id="P2")}
            undecided = select_changes(unpinned, ["C1", "C2"])
            self.assertEqual(undecided["exit"], 2)
            self.assertNotIn("verified_body", undecided)
        self.assertEqual(snapshot, p)

    def test_insertions_and_adjacent_intervals(self):
        doc = {"draft": "가😀나다", "changes": []}
        doc.update(edit_pins(doc, "add", text="😀나"))
        ranges = [(0, 1), (1, 1), (2, 2), (3, 3), (3, 4), (0, 2), (2, 4)]
        doc["changes"] = [{"id": str(i), "position": {"draft_start": a, "draft_end": b}}
                          for i, (a, b) in enumerate(ranges)]
        self.assertEqual(set(inspect_pins(doc)["conflicts"]), {"2", "5", "6"})

    def test_followup_proposal_for_opening_sentence(self):
        # A later packet on the same draft proposes changing an already pinned phrase.
        p = self.packet
        opening = "저는 빈칸부터 봅니다."
        pins = edit_pins(p, "add", text=opening)
        for i, c in enumerate(p["changes"], start=2):
            c["id"] = f"C{i}"
        p["changes"].insert(0, {"id":"C1", "before":opening, "after":"빈칸부터 봅니다.",
                                 "rule_ids":["R15"], "reason":"첫 문장의 주어 생략 제안",
                                 "position":{"draft_start":0, "draft_end":len(opening)}})
        p["highlights"] = ["C1", "C2", "C3"]
        later = {**apply_choices(p, {"C1", "C2", "C3"}), **pins}
        result = select_changes(later, ["C1", "C3"])
        self.assertEqual(result["exit"], 0)
        self.assertTrue(result["verified_body"].startswith(opening))
        self.assertEqual(result["choices"][2]["selected"], True)
        later.update(edit_pins(later, "release", pin_id="P1"))
        failed = select_changes(later, ["C1", "C3"])
        self.assertEqual(failed["exit"], 1)
        self.assertNotIn("verified_body", failed)

    def test_cli_release_remembers_unrelated_decisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            pinned, released = folder / "p.json", folder / "r.json"
            original = EXAMPLES / "packet.json"
            self.assertEqual(command("pins.py", original, "add", "쪽지를 펼쳐", "--keep", "C1",
                                     "--output", pinned).returncode, 0)
            self.assertEqual(command("pins.py", pinned, "release", "P1", "--output", released).returncode, 0)
            self.assertEqual(command("polish.py", released, "--body-only").stdout, self.packet["draft"].encode())
            self.assertEqual(command("polish.py", released, "--keep", "C1", "--body-only").returncode, 2)

    def test_saved_revert_reopens_with_the_same_pinned_selection(self):
        original = EXAMPLES / "conservative-packet.json"
        packet = json.loads(original.read_bytes())
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            pinned = folder / "pinned.json"
            saved = folder / "reverted.json"
            result = folder / "body.txt"
            self.assertEqual(command("pins.py", original, "add", "저는 빈칸부터 봅니다.",
                                     "--output", pinned).returncode, 0)
            result.write_bytes(packet["body"].encode())
            reverted = command("revert.py", pinned, result, "C1", "--log-output", saved)
            self.assertEqual(reverted.returncode, 0)
            reopened = command("polish.py", saved, "--body-only")
            self.assertEqual((reopened.returncode, reopened.stdout), (0, packet["draft"].encode()))
            self.assertEqual(json.loads(saved.read_bytes())["pins"], json.loads(pinned.read_bytes())["pins"])

    def test_cli_carry_and_rebind(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            original = EXAMPLES / "packet.json"
            frozen = original.read_bytes()
            term = "저는"
            found = command("pins.py", original, "add", term, "--output", dest / "bad")
            self.assertEqual(found.returncode, 2)
            self.assertFalse((dest / "bad").exists())
            hit = json.loads(found.stdout)["matches"][1]
            pinned, next_packet, carried, rebound = (dest / n for n in ("p.json", "new.json", "carried.json", "bound.json"))
            result = command("pins.py", original, "add", term, "--start", str(hit["start"]), "--output", pinned)
            self.assertEqual(result.returncode, 0)
            shifted = copy.deepcopy(self.packet)
            for key in ("draft", "facts", "body"):
                shifted[key] = "😀 " + shifted[key]
            for c in shifted["changes"]:
                c["position"] = {k: v + 2 for k, v in c["position"].items()}
            shifted["body_sha256"] = hashlib.sha256(shifted["body"].encode()).hexdigest()
            shifted["reported_count"] += 2
            next_packet.write_text(json.dumps(shifted, ensure_ascii=False), encoding="utf-8")
            moved = command("pins.py", next_packet, "carry", pinned, "--output", carried)
            self.assertEqual(json.loads(moved.stdout)["pins"][0]["status"], "reselect")
            for flags in ([], ["--keep"], ["--keep","C2"]):
                denied = command("polish.py", carried, *flags, "--body-only")
                self.assertEqual((denied.returncode, denied.stdout), (2, b""))
            bad = command("pins.py", carried, "rebind", "P1", "--start", str(hit["start"]), "--output", rebound)
            self.assertEqual(bad.returncode, 2)
            self.assertFalse(rebound.exists())
            ok = command("pins.py", carried, "rebind", "P1", "--start", str(hit["start"] + 2), "--output", rebound)
            self.assertEqual(json.loads(ok.stdout)["pins"][0]["status"], "fixed")
            direct = command("polish.py", rebound, "--body-only")
            self.assertEqual(direct.returncode, 0)
            self.assertEqual(direct.stdout, "😀 ".encode() + (EXAMPLES / "cli-approved.txt").read_bytes())
            self.assertEqual(original.read_bytes(), frozen)


if __name__ == "__main__":
    unittest.main()
