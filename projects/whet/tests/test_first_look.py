"""Exercise the public exports with fresh records, including changes to the case set."""
import unittest
from html.parser import HTMLParser

import test_share_card_v2 as helpers


class FirstLook(unittest.TestCase):
    setUp = helpers.ShareCardV2.setUp
    call = helpers.ShareCardV2.call
    fill = helpers.ShareCardV2.fill
    first = helpers.ShareCardV2.first

    def branch(self, name, rows, parent='first', expected=0):
        self.call('next', '--from', parent, '--change', name)
        self.fill(name, rows)
        self.call('compare', '--change', name, expected=expected)

    def exports(self, name):
        for fmt, suffix in [('markdown', 'md'), ('html', 'html')]:
            path = self.run / f'{name}.{suffix}'
            self.call('export', '--change', name, '--format', fmt, '--out', path)
            yield fmt, path.read_text()

    def header(self, name, reason, scores, *also):
        for fmt, text in self.exports(name):
            with self.subTest(change=name, format=fmt):
                if fmt == 'markdown':
                    lines = [line.strip() for line in text.splitlines()]
                    verdict = next(i for i, line in enumerate(lines) if line.startswith('판정 · '))
                    self.assertIn(reason, lines[verdict + 1])
                    self.assertTrue(lines[verdict + 1].startswith('**') and lines[verdict + 1].endswith('**'))
                    self.assertIn(scores, lines[verdict + 2])
                else:
                    parser = Overview()
                    parser.feed(text)
                    verdict = next(i for i, (_, line) in enumerate(parser.rows) if line.startswith('판정 · '))
                    bold, line = parser.rows[verdict + 1]
                    self.assertTrue(bold)
                    self.assertIn(reason, line)
                    self.assertIn(scores, parser.rows[verdict + 2][1])
                for fragment in also:
                    self.assertIn(fragment, text)

    def test_exports(self):
        self.first()
        selected = [dict(r) for r in self.rows]
        selected[-1]['after'] = 'issue-label'
        self.branch('selection', selected)
        self.header('selection', 'issue-route → issue-label', '이번 정답표 4/4 · 최초 정답표 4/4')
        revised = [dict(r) for r in self.rows]
        revised[-1]['allowed'] = 'issue-label|issue-route'
        self.branch('label', revised)
        self.header('label', '허용 답에 issue-route가 추가', '이번 정답표 4/4 · 최초 정답표 3/4')
        self.branch('third', revised, parent='label')
        self.header('third', '직전 대비 변화 없음', '이번 정답표 4/4 · 최초 정답표 3/4',
                    '최초 오답 → 이번 정답 1건', '최초 정답 → 이번 오답 0건')

    def test_reference_scores_use_identical_rows_through_three_changes(self):
        self.first()
        rows = [dict(r) for r in self.rows[1:]]
        rows[-1]['allowed'] += '|issue-route'
        rows.extend(dict(self.rows[0], case_id=name) for name in ('T5', 'T6'))
        self.branch('mixed', rows)
        self.header('mixed', '허용 답에 issue-route가 추가', '이번 정답표 3/3 · 최초 정답표 2/3',
                    '정답 2→5', '제외 최초 1/이번 2', '최초 오답 → 이번 정답 1건')
        self.branch('third', rows, parent='mixed')
        self.header('third', '직전 대비 변화 없음', '이번 정답표 3/3 · 최초 정답표 2/3',
                    '부모 정답표에 적용 · 2/5→5/5', '제외 최초 1/이번 2')

    def test_disjoint_and_membership_only(self):
        self.first()
        rows = [dict(r, case_id='X' + r['case_id']) for r in self.rows]
        self.branch('disjoint', rows, expected=1)
        self.header('disjoint', '추가 4건 · 제외 4건', '비교 불가 · 공통 사례·회차 0건',
                    '제외 최초 4/이번 4', '정답 2→3')
        self.branch('subset', self.rows[1:], expected=1)
        self.header('subset', '추가 0건 · 제외 1건', '이번 정답표 2/3 · 최초 정답표 2/3',
                    '제외 최초 1/이번 0')

    def test_opposite_label_flips_do_not_cancel(self):
        self.first()
        rows = [dict(r) for r in self.rows]
        rows[0]['allowed'] = 'issue-route'
        rows[-1]['allowed'] += '|issue-route'
        self.branch('swapped', rows, expected=1)
        self.header('swapped', 'T1', '이번 정답표 3/4 · 최초 정답표 3/4',
                    '최초 오답 → 이번 정답 1건', '최초 정답 → 이번 오답 1건',
                    '판정 · 보류', '그 밖의 변경 1건')
        md = (self.run / 'swapped.md').read_text()
        detail = md.split('최초와 이번 정답표에서 채점이 달라진 변경 후 선택')[1]
        self.assertIn('| T1 · 1 | issue-label | 정답 | 오답 |', detail)
        self.assertIn('| T4 · 1 | issue-route | 오답 | 정답 |', detail)
        self.assertNotIn('| T2 · 1 |', detail)
        html = (self.run / 'swapped.html').read_text()
        self.assertIn('최초와 이번 정답표에서 채점이 달라진 변경 후 선택', html.split('<details>')[1])


class Overview(HTMLParser):
    """Read actual paragraphs and emphasis from the initially visible section."""
    def __init__(self):
        super().__init__()
        self.section = False
        self.parts = None
        self.rows = []
        self.bold = False

    def handle_starttag(self, tag, attrs):
        if tag == 'section':
            self.section = True
        elif self.section and tag == 'p':
            self.parts = []
            self.bold = False
        elif self.parts is not None and tag == 'strong':
            self.bold = True

    def handle_endtag(self, tag):
        if tag == 'p' and self.parts is not None:
            self.rows.append((self.bold, ''.join(self.parts)))
            self.parts = None
        elif tag == 'section':
            self.section = False

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append(data)
