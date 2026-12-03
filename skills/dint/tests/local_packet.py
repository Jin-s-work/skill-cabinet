"""Exercise both packet scopes with synthetic text on disk."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples/polish/changes.json"


def invoke(script, *args):
    process = subprocess.run([sys.executable, "-B", ROOT / script, *args], capture_output=True, text=True)
    return process.returncode, process.stdout


class LocalPackets(unittest.TestCase):
    def test_private_revert_and_public_boundary(self):
        packet = json.loads(SOURCE.read_text())
        packet["synthetic"] = False
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            log = folder / "changes.json"
            log.write_text(json.dumps(packet))
            self.assertEqual(invoke("tools/polish.py", log)[0], 1)
            self.assertEqual(invoke("tools/polish.py", "--local", log)[0], 0)
            self.assertEqual(invoke("tests/public_exclude.py", folder)[0], 1)
            body = folder / "body.txt"
            body.write_text(packet["body"])
            code, output = invoke("tools/revert.py", "--local", log, body, "C2")
            self.assertEqual(code, 0, output)
            result = json.loads(output)
            self.assertEqual(result["body"], (ROOT / "examples/polish/reverted-C2.txt").read_text())
            self.assertIs(result["packet"]["synthetic"], False)
            self.assertEqual(json.loads(log.read_text()), packet)
            self.assertEqual(body.read_text(), packet["body"])

            packet["sample"] = {"synthetic": False, "authorship": "user"}
            packet.update(voice_basis="sample_style_only", style_features={"register": "해요체"}, assumptions="")
            log.write_text(json.dumps(packet))
            self.assertEqual(invoke("tools/polish.py", "--local", log)[0], 0)
            packet["sample"]["authorship"] = "unknown"
            log.write_text(json.dumps(packet))
            self.assertEqual(invoke("tools/polish.py", "--local", log)[0], 1)


if __name__ == "__main__":
    unittest.main()
