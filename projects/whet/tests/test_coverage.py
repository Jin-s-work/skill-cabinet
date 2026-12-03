import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CoverageCLI(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.skills = self.directory / 'skills'
        self.cases = self.directory / 'cases.jsonl'
        for name in ('alpha', 'beta', 'unused'):
            path = self.skills / name / 'SKILL.md'
            path.parent.mkdir(parents=True)
            path.write_text(f'---\nname: {name}\ndescription: PRIVATE_DESCRIPTION\n---\n')
        self.rows = [
            dict(case_id='PRIVATE_ID_1', allowed=['alpha'], forbidden=['beta'], none_reason=None),
            dict(case_id='PRIVATE_ID_2', allowed=['beta', 'alpha'], forbidden=[], none_reason=None),
            dict(case_id='PRIVATE_ID_3', allowed=['NONE'], forbidden=['alpha'], none_reason='user_forbade'),
            dict(case_id='PRIVATE_ID_4', allowed=['beta', 'NONE'], forbidden=[], none_reason='needs_info'),
        ]
        self.write_cases()

    def write_cases(self):
        self.cases.write_text(''.join(json.dumps(dict(row, request='PRIVATE_REQUEST')) + '\n'
                                      for row in self.rows))

    def snapshot(self):
        return {path.relative_to(self.directory): hashlib.sha256(path.read_bytes()).digest()
                for path in self.directory.rglob('*') if path.is_file()}

    def cli(self, *flags, code=0, cases='cases.jsonl'):
        before = self.snapshot()
        run = subprocess.run(
            [str(ROOT / 'whet-skills'), 'coverage', '--skills', 'skills', '--cases', cases, *flags],
            cwd=self.directory, text=True, capture_output=True, check=False,
            env={'PATH': os.environ['PATH'], 'PYTHONDONTWRITEBYTECODE': '1'},
        )
        self.assertEqual(run.returncode, code, run.stderr)
        self.assertNotIn('PRIVATE_', run.stdout + run.stderr)
        self.assertEqual(before, self.snapshot())
        if code == 2:
            self.assertEqual(run.stdout, '')
        else:
            self.assertEqual(run.stderr, '')
        return run

    def test_all_skills_and_overlapping_counts(self):
        report = json.loads(self.cli('--json').stdout)
        self.assertEqual((report['case_count'], report['none_only']), (4, 1))
        self.assertEqual(list(report['skills']), ['alpha', 'beta', 'unused'])
        self.assertEqual(report['skills']['alpha'],
                         dict(required=1, optional=1, not_allowed=2, explicitly_forbidden=1))
        self.assertEqual(report['skills']['beta'],
                         dict(required=0, optional=2, not_allowed=2, explicitly_forbidden=1))
        self.assertEqual(report['skills']['unused'],
                         dict(required=0, optional=0, not_allowed=4, explicitly_forbidden=0))
        self.assertIsNone(report['minimum'])

    def test_threshold_counts_only_required(self):
        for minimum, code, missing in [(0, 0, 0), (1, 0, 0), (2, 1, 1)]:
            with self.subTest(minimum=minimum):
                report = json.loads(self.cli('--target', 'alpha', '--min-required', str(minimum),
                                             '--json', code=code).stdout)
                self.assertEqual(list(report['skills']), ['alpha'])
                self.assertEqual(report['minimum'], dict(target='alpha', required=minimum,
                                 observed=1, missing=missing, met=(missing == 0)))

    def test_human_readable_and_action(self):
        output = self.cli('--target', 'alpha', '--min-required', '3', code=1).stdout
        for value in ['사례 4건', 'alpha', '단독 정답', '복수 허용', '명시적 금지', '2건 부족']:
            self.assertIn(value, output)
        self.assertNotIn('제안 가능', output)

    def test_invalid_target_and_minimum(self):
        for flags in [('--target', 'unknown'), ('--target', 'NONE'), ('--min-required', '3'),
                      ('--target', 'alpha', '--min-required', '-1')]:
            with self.subTest(flags=flags):
                self.cli(*flags, code=2)

    def test_invalid_input_precedes_shortfall_and_has_no_partial_report(self):
        for changes in [dict(case_id='PRIVATE_ID_1'), dict(allowed=['PRIVATE_UNKNOWN']),
                        dict(forbidden=['alpha']), dict(allowed=['NONE'], none_reason=None)]:
            with self.subTest(changes=changes):
                self.rows[-1] = dict(self.rows[0], case_id='PRIVATE_ID_4')
                self.rows[-1].update(changes)
                self.write_cases()
                error = self.cli('--target', 'unused', '--min-required', '5', '--json', code=2)
                self.assertIn(':4', error.stderr)

    def test_empty_duplicate_keys_and_truncated_input(self):
        for contents in ['', '{"case_id":"PRIVATE_ID","case_id":"duplicate"}\n', '{"request":']:
            with self.subTest(contents=contents):
                self.cases.write_text(contents)
                self.assertIn('cases.jsonl', self.cli('--json', code=2).stderr)

    def test_missing_inputs(self):
        self.cases.unlink()
        self.assertIn('cases.jsonl', self.cli('--json', code=2).stderr)
        self.write_cases()
        self.skills.rename(self.directory / 'moved')
        self.assertIn('skills', self.cli('--json', code=2).stderr)

    def test_project_csv_before_any_predictions_and_without_metadata(self):
        path = self.directory / 'cases.csv'
        with path.open('w', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['case_id', 'allowed', 'forbidden', 'none_reason', 'before', 'after'])
            for row in self.rows:
                writer.writerow([row['case_id'], '|'.join(row['allowed']), '|'.join(row['forbidden']),
                                 row['none_reason'], '', ''])
        self.assertEqual(self.cli('--json').stdout, self.cli('--json', cases='cases.csv').stdout)

    def test_project_csv_errors_reveal_only_structure(self):
        path = self.directory / 'cases.csv'
        header = 'case_id,allowed,forbidden,none_reason,before,after\n'
        for contents in [header, header + 'P,PRIVATE_BAD,,,,\n',
                         header + 'P,alpha,,,,\nP,beta,,,,\n', header + '"PRIVATE_UNCLOSED']:
            with self.subTest(contents=contents):
                path.write_text(contents)
                self.assertIn('cases.csv', self.cli('--json', cases='cases.csv', code=2).stderr)
