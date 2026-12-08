"""Regression cases for the Korean quantity scanner and public project fixtures."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills/dint'
sys.path.insert(0, str(SKILL / 'tests'))
sys.path.insert(0, str(SKILL))
from check import numbers
from tools.polish import select_changes

SAMPLES = SKILL / 'examples/workshop'

class DintWorkshop(unittest.TestCase):
    def test_adnominal_and_quantified_geon(self):
        for text in ['연결한 건 동료였다', '확인한 건 아직 없다', '중요한 건 역할이다']:
            with self.subTest(text=text):
                self.assertEqual(numbers(text), {})
        for text, expected in [('한 건', '1건'), ('문의 한 건을 접수했다', '1건'), ('한건', '1건'),
                               ('총한 건', '1건'), ('담당한 한 건', '1건'), ('추가한 두 건', '2건'),
                               ('스물한 건', '21건'), ('21건', '21건')]:
            with self.subTest(text=text):
                self.assertEqual(numbers(text), {expected: 1})
        self.assertEqual(numbers('처리한 건 한 건, 남은 건 두 건'), {'1건': 1, '2건': 1})

    def test_same_project_pinned_review(self):
        projects = json.loads((SAMPLES / 'projects.json').read_text())
        for key, project in projects.items():
            self.assertEqual(set(project['questions']), {'decision', 'team'})
            for doc in ['mail', 'retro']:
                packet = json.loads((SAMPLES / f'{key}-{doc}.json').read_text())
                self.assertEqual(packet['facts'], project['note'])
                review = select_changes(packet, packet['selected_change_ids'])
                self.assertEqual(review['exit'], 2)
                self.assertIn(packet['pins'][0]['text'], review['review_body'])
                self.assertNotIn('verified_body', review)
        packet = json.loads((SAMPLES / 'market-retro.json').read_text())
        final = select_changes(packet, ['C2', 'C4'])
        self.assertIn('연결한 건 동료였다', final['review_body'])
        self.assertEqual(final['preservation']['failures'], [])
        self.assertEqual(final['exit'], 2)

    def test_role_control_copy_contract(self):
        packet = json.loads((SAMPLES / 'booking-role.json').read_text())
        for ids, code in [(['C1'], 0), (['C1','C2'], 1), (['C1','C3'], 2), ([], 0)]:
            with self.subTest(ids=ids):
                result = select_changes(packet, ids)
                self.assertEqual(result['exit'], code)
                self.assertEqual('verified_body' in result, code == 0)
                if code == 0:
                    self.assertEqual(result['verified_body'], result['review_body'])

if __name__ == '__main__':
    unittest.main()
