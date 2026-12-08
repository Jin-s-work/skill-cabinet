"""Regression checks for the club's traceable answers. Run with python3 -B."""
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "skills/seme/scripts"))
from model import Model, ModelError


class TraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((HERE / "model.json").read_text(encoding="utf-8"))
        cls.lines = dict(line.split(" | ", 1) for line in
                         (HERE / "source.txt").read_text(encoding="utf-8").splitlines()[1:])

    def test_chain_preserves_direction_and_each_passage(self):
        model = Model(self.data)
        answer = model.ask("short", "eligible", "spring", explain=True)
        self.assertIs(answer["value"], True)
        steps = answer["proofs"][0]["steps"]
        self.assertEqual([s["id"] for s in steps], ["F3", "F4", "R1"])
        self.assertEqual([s["triple"] for s in steps[:2]],
                         [["short", "listed", "lane"], ["lane", "partOf", "spring"]])
        self.assertEqual(steps[2]["predicates"], ["listed", "partOf", "eligible"])
        for step, line in zip(steps, ["L2", "L7", "L3"]):
            self.assertEqual(step["citation"], {"source": line, "locator": "운영 메모 " + line,
                                                 "quote": self.lines[line]})
        for query in [("short", "played", "spring"), ("recording", "eligible", "spring")]:
            self.assertEqual(model.ask(*query, explain=True)["proofs"], [])
        with self.assertRaises(ModelError):
            model.check_triple("recording", "listed", "lane")

    def test_alias_attestation_and_context_remain_distinct(self):
        model = Model(self.data)
        answer = model.resolve("종", explain=True)
        self.assertEqual(answer["status"], "ambiguous")
        self.assertEqual({(x["entity"], x["source"]) for x in answer["label_evidence"]},
                         {("bell", "L5"), ("recording", "L5")})
        scoped = model.resolve("종", "L6", explain=True)
        self.assertEqual(scoped["candidates"], ["recording"])
        self.assertEqual([c["source"] for c in scoped["evidence"]], ["L6"])
        self.assertEqual([c["entity"] for c in scoped["label_evidence"]], ["recording"])
        data = deepcopy(self.data)
        data["sources"]["L5"]["confirmed"] = False
        self.assertEqual(Model(data).resolve("종", explain=True)["label_evidence"], [])

    def test_equipment_registered_questions_and_return_evidence(self):
        fixture = HERE / "equipment"
        data = json.loads((fixture / "model.json").read_text(encoding="utf8"))
        registry = json.loads((fixture / "questions.json").read_text(encoding="utf8"))
        model = Model(data)
        rows = {q["id"]: model.question(registry, q["id"]) for q in registry}
        pending = rows["return-tripod"]
        self.assertEqual((pending["status"], pending["value"], pending["proofs"]), ("unknown", None, []))
        self.assertEqual(pending["pending_facts"], [f for f in model.describe("returned")["facts"] if f["id"] == "B3"])
        self.assertEqual(pending["pending_facts"][0]["citation"]["source"], "E6")
        self.assertEqual(rows["return-recorder"]["status"], "unknown")
        self.assertNotIn("pending_facts", rows["return-recorder"])
        self.assertIs(rows["reserve-recorder"]["value"], True)
        self.assertIs(rows["return-light"]["value"], False)
        conflict = rows["return-camera"]
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual({(p["value"], p["sources"][0]["source"]) for p in conflict["proofs"]},
                         {(True, "E7"), (False, "E8")})
        self.assertEqual(set(rows["member-alias"]["candidates"]), {"kim", "park"})
        self.assertEqual(rows["member-context"]["candidates"], ["kim"])
        self.assertEqual(rows["recorder-alias"]["candidates"], ["recorder"])
        self.assertEqual(model.question(list(reversed(registry)), "return-camera"), conflict)
        with self.assertRaises(ModelError):
            model.question(registry, "spring-played")
        with self.assertRaises(ModelError):
            model.question(registry + registry[:1], "return-camera")

        # A confirmed fact with an unreviewed source still cannot prove a return.
        data["sources"]["E7"]["confirmed"] = False
        answer = Model(data).question(registry, "return-camera")
        self.assertIs(answer["value"], False)
        self.assertEqual([p["value"] for p in answer["proofs"]], [False])
        self.assertFalse(answer["pending_facts"][0]["source_confirmed"])



if __name__ == "__main__":
    unittest.main()
