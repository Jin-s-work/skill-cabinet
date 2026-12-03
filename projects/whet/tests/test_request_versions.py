"""Exercise request identity using the same project CLI used to generate review cards."""
import csv
import unittest

import test_share_card_v2 as helpers
from test_first_look import Overview


class RequestVersions(unittest.TestCase):
    setUp = helpers.ShareCardV2.setUp
    call = helpers.ShareCardV2.call

    def write(self, name, versions, *, allow_route=False):
        rows = [dict(row) for row in self.rows]
        if allow_route:
            rows[-1]['allowed'] += '|issue-route'
        if versions is not None:
            for row, version in zip(rows, versions, strict=True):
                row['request_version'] = version
        directory = self.team / 'changes' / name
        with (directory / 'cases.csv').open('w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
        for side in ('before', 'after'):
            src = helpers.PRODUCT / f'examples/issues/csv/{side}-meta.json'
            (directory / src.name).write_bytes(src.read_bytes())

    def compare(self, name, versions, parent=None, allow_route=False):
        if parent:
            self.call('next', '--from', parent, '--change', name)
        self.write(name, versions, allow_route=allow_route)
        return self.call('compare', '--change', name, expected=0 if allow_route else 1)

    def exported(self, name):
        for fmt, suffix in [('markdown', 'md'), ('html', 'html')]:
            path = self.run / f'{name}.{suffix}'
            self.call('export', '--change', name, '--format', fmt, '--out', path)
            text = path.read_text()
            if fmt == 'html':
                p = Overview()
                p.feed(text)
                verdict = next(i for i, (_, line) in enumerate(p.rows) if line.startswith('판정 · '))
                self.assertTrue(p.rows[verdict + 1][0])
                summary = [line for _, line in p.rows[verdict:]]
            else:
                lines = [s.strip() for s in text.splitlines()]
                verdict = next(i for i, line in enumerate(lines) if line.startswith('판정 · '))
                summary = lines[verdict:]
                self.assertTrue(summary[1].startswith('**') and summary[1].endswith('**'))
            yield summary, text

    def test_version_only_and_next_template(self):
        self.compare('first', ['v1'] * 4)
        self.call('next', '--from', 'first', '--change', 'second')
        with (self.team/'changes/second/cases.csv').open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([r['request_version'] for r in rows], ['v1'] * 4)
        self.assertTrue(all(r['before'] == r['after'] == '' for r in rows))
        self.write('second', ['v1'] * 3 + ['v2'])
        r = self.call('compare', '--change', 'second', expected=1)
        self.assertIn('요청 변경 1건', r.stdout)
        for lines, text in self.exported('second'):
            self.assertIn('정답 2→3', lines[0])
            self.assertIn('요청 변경 · T4 (v1 → v2)', lines[1])
            self.assertIn('이번 정답표 3/3 · 최초 정답표 3/3', lines[2])
            self.assertIn('제외 최초 1/이번 1', lines[2])
            self.assertIn('부모 정답표에 적용 · 1/3→3/3 · 공통 3', text)
            self.assertNotIn('사례·회차 추가 1건', lines[1])
            self.assertNotIn('직전 대비 변화 없음', lines[1])

    def test_root_parent_and_reclassification(self):
        self.compare('first', ['v1'] * 4)
        changed = ['v1'] * 3 + ['v2']
        self.compare('second', changed, 'first', allow_route=True)
        self.compare('third', changed, 'second', allow_route=True)
        for lines, text in self.exported('third'):
            self.assertIn('직전 대비 변화 없음', lines[1])
            self.assertIn('최초 대비 요청 변경 · T4', lines[2])
            self.assertIn('이번 정답표 3/3 · 최초 정답표 3/3', lines[2])
            self.assertIn('부모 정답표에 적용 · 2/4→4/4 · 공통 4', text)
            self.assertIn('최초 오답 → 이번 정답 0건', text)
        self.compare('restored', ['v1'] * 4, 'third', allow_route=True)
        for lines, text in self.exported('restored'):
            self.assertIn('T4 (v2 → v1)', lines[1])
            self.assertIn('이번 정답표 4/4 · 최초 정답표 3/4', lines[2])
            self.assertIn('부모 정답표에 적용 · 1/3→3/3 · 공통 3', text)

    def test_legacy_and_one_sided_versions(self):
        self.compare('first', None)
        self.compare('legacy', None, 'first', allow_route=True)
        for lines, _ in self.exported('legacy'):
            self.assertIn('이번 정답표 4/4 · 최초 정답표 3/4', lines[2])
            self.assertIn('버전 미기록 4건', lines[2])
        self.compare('introduced', ['', '', '', 'v1'], 'legacy', allow_route=True)
        for lines, _ in self.exported('introduced'):
            self.assertIn('요청 버전 확인 불가 · T4', lines[1])
            self.assertNotIn('요청 변경', lines[1])
            self.assertIn('이번 정답표 3/3 · 최초 정답표 3/3', lines[2])
            self.assertIn('버전 미기록 3건', lines[2])
        self.compare('removed', None, 'introduced', allow_route=True)
        for lines, text in self.exported('removed'):
            self.assertIn('요청 버전 확인 불가 · T4', lines[1])
            self.assertIn('이번 정답표 4/4 · 최초 정답표 3/4', lines[2])
            self.assertIn('부모 정답표에 적용 · 1/3→3/3 · 공통 3', text)

    def test_all_changed_excludes_all_and_lists_every_case(self):
        self.compare('first', ['r1'] * 4)
        self.compare('all', ['r2'] * 4, 'first', allow_route=True)
        for lines, text in self.exported('all'):
            self.assertIn('정답 2→4', lines[0])
            self.assertIn('요청 변경', lines[1])
            self.assertIn('비교 불가 · 공통 사례·회차 0건', lines[2])
            self.assertIn('제외 최초 4/이번 4', lines[2])
            self.assertIn('산정 불가 · 공통 0', text)
            self.assertNotIn('0/0', lines[2])
            if '**' in lines[1]:
                for case in ('T1', 'T2', 'T3', 'T4'):
                    self.assertIn(f'| {case} · 1 | r1 | r2 | 요청 변경 |', text)

    def test_strict_input_and_fixed_records(self):
        self.write('first', ['v1'] * 3 + ['secret <bad>'])
        failure = self.call('compare', '--change', 'first', expected=2)
        self.assertIn('request_version', failure.stderr)
        self.assertNotIn('secret <bad>', failure.stderr)
        self.compare('first', ['v1'] * 4)
        self.write('first', ['v1'] * 3 + ['v2'])
        out = self.run / 'bad.html'
        self.call('export', '--change', 'first', '--format', 'html', '--out', out, expected=2)
        self.assertFalse(out.exists())

    def test_opt_in_template(self):
        self.team = self.run/'versioned-template'
        self.call('init', '--skills', helpers.PRODUCT/'examples/issues/skills', '--request-versions')
        path = self.team/'changes/first/cases.csv'
        self.assertEqual(path.read_text().strip().split(',')[-1], 'request_version')

    def test_adopt_column_without_changing_parent(self):
        self.compare('first', None)
        directory = self.team/'changes/first'
        original = {p.name: p.read_bytes() for p in directory.iterdir() if p.is_file()}
        self.call('next', '--from', 'first', '--change', 'adopt', '--request-versions')
        with (self.team/'changes/adopt/cases.csv').open() as f:
            new_rows = list(csv.DictReader(f))
        self.assertEqual([r['request_version'] for r in new_rows], [''] * 4)
        self.assertEqual(original, {p.name: p.read_bytes() for p in directory.iterdir() if p.is_file()})

    def test_sensitive_version_rejected_even_when_excluded(self):
        self.compare('first', ['v1'] * 3 + ['private-revision'])
        self.compare('child', ['v1'] * 4, 'first', allow_route=True)
        dest = self.run/'refused.html'
        r = self.call('export', '--change', 'child', '--format', 'html', '--out', dest, expected=2)
        self.assertNotIn('private-revision', r.stdout + r.stderr)
        self.assertFalse(dest.exists())
