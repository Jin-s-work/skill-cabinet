"""Exercise stable question comparison and publication on synthetic model copies."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills/seme/scripts"
sys.path.insert(0, str(SCRIPTS))
from compare import compare, confirm
from review import decide
from seme.scenarios import scenario


class CompareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = json.loads((HERE / "seme/model.json").read_text())
        cls.registry = json.loads((HERE / "seme/questions.json").read_text())

    def setUp(self):
        self.base = scenario(self.original, "f4-fall")
        self.candidate = decide(self.base, "F4", "correct", "L7에는 봄으로 적혀 있다.", object_id="spring")

    def rows(self, base, candidate):
        return {r["id"]: r for r in compare(base, candidate, self.registry)["rows"]}

    def test_spring_fall_played(self):
        rows = self.rows(self.base, self.candidate)
        self.assertEqual({k for k,v in rows.items() if v["changes"]}, {"spring-eligible","fall-eligible"})
        spring, fall = rows["spring-eligible"], rows["fall-eligible"]
        self.assertEqual(spring["changes"], ["status", "value", "evidence"])
        self.assertEqual(spring["before"], fall["after"])
        for row, side, event in ((spring, "after", "spring"), (fall, "before", "fall")):
            premise = next(f for f in row[side]["evidence"][0]["facts"] if f["id"] == "F4")
            self.assertEqual((premise["triple"], premise["source"]), (["lane", "partOf", event], "L7"))
        self.assertEqual(spring["before"]["status"], "unknown")
        self.assertIs(spring["after"]["value"], True)
        self.assertEqual(rows["spring-played"]["after"]["status"], "unknown")
        self.assertFalse(rows["long-eligible"]["after"]["value"])

    def test_evidence_and_candidates(self):
        for field, new_value in (("locator","개정판 2쪽"), ("quote","봄 청음회 순서에 골목을 넣었다.")):
            model = deepcopy(self.original)
            model["sources"]["L7"][field] = new_value
            row = self.rows(self.original, model)["spring-eligible"]
            self.assertEqual(row["changes"], ["evidence"])
            self.assertEqual(row["after"]["evidence"][0]["facts"][1][field], new_value)
        model = deepcopy(self.original)
        model["entities"]["lane"]["labels"].append("종")
        row = self.rows(self.original, model)["bell-alias"]
        self.assertEqual(row["changes"], ["candidates"])
        self.assertEqual(row["after"]["status"], "ambiguous")
        # Changing which premise owns which citation still changes the proof.
        model["facts"]["F3"]["source"], model["facts"]["F4"]["source"] = "L7","L2"
        self.assertEqual(self.rows(self.original, model)["spring-eligible"]["changes"], ["evidence"])
        for section, key in (("rules","R1"), ("facts","F4"), ("sources","L7")):
            model = deepcopy(self.original)
            model[section]["new-id"] = model[section].pop(key)
            if section == "sources":
                model["facts"]["F4"]["source"] = "new-id"
            row = self.rows(self.original, model)["spring-eligible"]
            self.assertEqual(row["changes"], ["evidence"])

    def test_same_ids_and_citations_different_middle_entity(self):
        changed = deepcopy(self.original)
        changed["entities"]["lane2"] = deepcopy(changed["entities"]["lane"])
        changed["facts"]["F3"]["o"] = changed["facts"]["F4"]["s"] = "lane2"
        row = self.rows(self.original, changed)["spring-eligible"]
        self.assertEqual(row["changes"], ["evidence"])
        self.assertTrue(row["before"]["value"] and row["after"]["value"])

    def test_order(self):
        model = scenario(self.original, "conflict")
        model["facts"]["N2"] = deepcopy(model["facts"]["N1"])
        model["facts"]["F0"] = deepcopy(model["facts"]["F3"])
        shuffled = deepcopy(model)
        for key in ("facts","entities","rules","sources"):
            shuffled[key] = dict(reversed(list(shuffled[key].items())))
        report = compare(model, shuffled, self.registry)
        self.assertFalse(any(row["changes"] for row in report["rows"]))
        self.assertEqual(report, compare(model, shuffled, list(reversed(self.registry))))
        self.assertEqual(self.rows(model,shuffled)["spring-eligible"]["after"]["status"], "conflict")
        with self.assertRaisesRegex(ValueError, "중복"):
            compare(model, shuffled, self.registry + self.registry[:1])

    def test_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            base, candidate, out = [Path(folder)/s for s in ("base.json","candidate.json","new.json")]
            def write(file, data):
                file.write_text(json.dumps(data, ensure_ascii=False))
            write(base, self.base)
            write(candidate, self.candidate)
            def cli(*cmd, input=None):
                return subprocess.run([sys.executable, "-B", SCRIPTS/"compare.py", base, candidate,
                                       HERE/"seme/questions.json", *cmd], input=input, capture_output=True, text=True)
            report = json.loads(cli("preview").stdout)
            revised = scenario(self.base, "locator")
            write(base,revised)
            stale = cli("confirm",report["review_id"],"--out",out)
            self.assertEqual(stale.returncode,3)
            latest = json.loads(stale.stdout)["comparison"]
            self.assertEqual(latest,compare(revised,self.candidate,self.registry))
            self.assertNotEqual(latest["review_id"],report["review_id"])
            self.assertEqual(latest["candidate_model"],report["candidate_model"])
            self.assertFalse(out.exists())
            self.assertEqual(cli("review","--out",out,input="cancel\n").returncode,0)
            self.assertFalse(out.exists())
            self.assertEqual(cli("confirm",latest["review_id"],"--out",out).returncode,0)
            self.assertEqual(json.loads(out.read_text()),self.candidate)
            self.assertEqual(cli("confirm",latest["review_id"],"--out",out).returncode,2)
            self.assertEqual(json.loads(base.read_text()),revised)
            self.assertEqual(json.loads(candidate.read_text()),self.candidate)
            self.assertEqual(confirm(revised,self.base,self.registry,latest["review_id"])["status"],"stale")
            self.assertEqual(confirm(revised,self.candidate,self.registry[1:],latest["review_id"])["status"],"stale")


if __name__ == "__main__":
    unittest.main()
