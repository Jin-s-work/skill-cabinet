"""Offline CLI regressions with unique request markers supplied only through stdin."""
import json
import os
import secrets
import subprocess
import sys
import unittest

import test_request_versions as versions
import test_share_card_v2 as helpers


def encode(requests):
    return b''.join((json.dumps({'case_id': k, 'request': v}, ensure_ascii=False)+'\n').encode() for k,v in requests.items())


class RequestContent(unittest.TestCase):
    call = helpers.ShareCardV2.call
    write = versions.RequestVersions.write
    exported = versions.RequestVersions.exported

    def setUp(self):
        helpers.ShareCardV2.setUp(self)
        self.marker = secrets.token_hex(20)
        self.requests = {r['case_id']: self.marker + ' 항목 ' + r['case_id'] for r in self.rows}
        self.outputs = []

    def capture(self, change, payload, expected):
        args = [sys.executable, '-B', str(helpers.PRODUCT/'whet-skills'), 'project', 'compare',
                '--dir', str(self.team), '--change', change, '--requests-stdin']
        env = {k:os.environ[k] for k in ('PATH','HOME','TMPDIR','LANG') if k in os.environ}
        proc = subprocess.run(args, input=payload, capture_output=True, cwd=self.run, env=env)
        self.outputs.extend([proc.stdout,proc.stderr])
        self.assertNotIn(self.marker.encode(), proc.stdout + proc.stderr)
        self.assertEqual(proc.returncode, expected, proc.stderr.decode(errors='replace'))
        return proc

    def start(self, name, parent=None, version='v1', allow=False, requests=None):
        if parent:
            self.call('next','--from',parent,'--change',name)
        self.write(name,['v1']*3+[version],allow_route=allow)
        if requests is None:
            return self.call('compare','--change',name,expected=0 if allow else 1)
        return self.capture(name,encode(requests),0 if allow else 1)

    def test_same_version_changed_content_and_verified_chain(self):
        self.start('first',requests=self.requests)
        revised = dict(self.requests,T4=self.requests['T4'] + ' 담당 배정')
        r = self.start('changed','first',requests=revised)
        self.assertIn('버전 동일·본문 변경 1건',r.stdout.decode())
        for header,text in self.exported('changed'):
            self.assertIn('정답 2→3',header[0])
            self.assertIn('버전 동일·본문 변경 · T4 (v1)',header[1])
            self.assertIn('이번 정답표 3/3 · 최초 정답표 3/3',header[2])
            self.assertIn('부모 정답표에 적용 · 1/3→3/3 · 공통 3',text)
        self.start('third','changed',allow=True,requests=revised)
        for header,text in self.exported('third'):
            self.assertIn('최초 대비 버전 동일·본문 변경 · T4',header[2])
            self.assertIn('부모 정답표에 적용 · 2/4→3/4 · 공통 4',text)
            self.assertIn('최초 오답 → 이번 정답 0건',text)
        self.start('restored','third',allow=True,requests=self.requests)
        for header,text in self.exported('restored'):
            self.assertIn('버전 동일·본문 변경 · T4',header[1])
            self.assertIn('이번 정답표 4/4 · 최초 정답표 3/4',header[2])
        card = json.loads((self.team/'changes/first/card.json').read_text())
        proof = card['input']['request_proof']
        for p in self.run.rglob('*'):
            if not p.is_file(): continue
            data = p.read_bytes()
            self.assertFalse(self.marker.encode() in data,'request marker persisted')
            if p.suffix in {'.md','.html'} or p.name == 'cli.json':
                for token in [proof['key_id'],*proof['tags'].values()]:
                    self.assertFalse(token.encode() in data,'fingerprint in shared output')

    def test_official_and_common_populations_from_exports(self):
        revised = dict(self.requests, T4=self.requests['T4'] + ' 담당 배정')
        self.start('first', requests=self.requests)
        self.start('changed', 'first', requests=revised)
        self.start('third', 'changed', requests=revised)
        for name in ('changed', 'third'):
            for header, text in self.exported(name):
                top = text.split('<details>')[0].split('| 사례 ID |')[0]
                for fragment in ('공식 판정 · 전체 4건', '공통 점수 · 3건',
                                 'T1 · T2 · T3 · T4', '변경 전 2/4 → 변경 후 3/4',
                                 'T4에서 새 오답이 생겨 보류합니다.',
                                 'T4 제외 · 최초 기록과 요청 내용이 달라졌습니다.'):
                    self.assertIn(fragment, top)
                if text.startswith('<!doctype'):
                    from html.parser import HTMLParser
                    class Columns(HTMLParser):
                        def __init__(self):
                            super().__init__()
                            self.columns = []
                            self.inside = False
                        def handle_starttag(self, tag, attrs):
                            if tag == 'article':
                                self.columns.append([])
                                self.inside = True
                        def handle_endtag(self, tag):
                            if tag == 'article':
                                self.inside = False
                        def handle_data(self, data):
                            if self.inside and data.strip():
                                self.columns[-1].append(data.strip())
                    parser = Columns()
                    parser.feed(top)
                    left, right = parser.columns
                    self.assertIn('T1 · T2 · T3 · T4', left)
                    self.assertIn('T1 · T2 · T3', right)
                    self.assertNotIn('T1 · T2 · T3 · T4', right)
                    self.assertIn('이번 3/3 · 최초 3/3', right)
                else:
                    self.assertIn('| T1 · T2 · T3 · T4 | T1 · T2 · T3 |', top)

        # Keep the same regression, but edit a different request.
        self.start('other', 'first', requests=dict(self.requests, T2=self.requests['T2'] + ' 변경'))
        for header, text in self.exported('other'):
            top = text.split('<details>')[0].split('| 사례 ID |')[0]
            for fragment in ('T1 · T3 · T4', '이번 2/3 · 최초 2/3',
                             'T4에서 새 오답이 생겨 보류합니다.', 'T2 제외 · 최초 기록과'):
                self.assertIn(fragment, top)

    def test_scope_with_missing_evidence_does_not_invent_a_text_edit(self):
        self.start('first', requests=self.requests)
        self.start('missing', 'first')
        for header, text in self.exported('missing'):
            top = text.split('<details>')[0].split('| 사례 ID |')[0]
            self.assertIn('공통 점수 · 0건', top)
            self.assertIn('비교 불가', top)
            self.assertNotIn('0/0', top)
            self.assertIn('요청 내용이 같은지 확인할 수 없습니다.', top)
            self.assertNotIn('요청 내용이 달라졌습니다.', top)

    def test_same_changed_version_and_legacy(self):
        self.start('first',requests=self.requests)
        self.start('same','first',allow=True,requests=dict(reversed(list(self.requests.items()))))
        for header,_ in self.exported('same'):
            self.assertIn('이번 정답표 4/4 · 최초 정답표 3/4',header[2])
            self.assertNotIn('본문 변경',header[1])
        self.start('bumped','first',version='v2',requests=self.requests)
        for header,_ in self.exported('bumped'):
            self.assertIn('요청 변경 · T4 (v1 → v2)',header[1])
            self.assertIn('이번 정답표 3/3 · 최초 정답표 3/3',header[2])
        self.start('missing','first',allow=True)
        for header,_ in self.exported('missing'):
            self.assertIn('본문 확인 불가',header[1])
            self.assertIn('비교 불가 · 공통 사례·회차 0건',header[2])
        self.start('again','missing',requests=self.requests)
        for header,_ in self.exported('again'):
            self.assertIn('본문 확인 불가',header[1])
            self.assertIn('이번 정답표 3/4 · 최초 정답표 3/4',header[2])

    def test_invalid_stream_retry_and_immutable_card(self):
        self.write('first',['v1']*4)
        repeated = encode(self.requests) + encode({'T4':self.requests['T4']})
        missing = encode({'T1': self.requests['T1']})
        for payload in (repeated,missing,b'{'+self.marker.encode(),encode(dict(self.requests,extra=self.marker)),
                        b'{"case_id":"T1","request":"x","request":"y"}\n',b'\xff\n'):
            self.capture('first',payload,2)
            self.assertFalse((self.team/'changes/first/card.json').exists())
            self.assertFalse((self.team/'.request-content.key').exists())
        self.capture('first',encode(self.requests),1)
        path = self.team/'changes/first/card.json'
        original=path.read_bytes()
        self.capture('first',encode(self.requests),1)
        self.capture('first',encode(dict(self.requests,T4=self.requests['T4']+' ')),2)
        self.assertEqual(path.read_bytes(),original)
        self.call('compare','--change','first',expected=1)

    def test_separate_project_keys_and_missing_key(self):
        self.start('first',requests=self.requests)
        path=self.team/'.request-content.key'
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        proof=json.loads((self.team/'changes/first/card.json').read_text())['input']['request_proof']
        path.unlink()
        self.capture('first',encode(self.requests),2)
        self.assertFalse(path.exists())
        self.start('rekey','first',requests=self.requests)
        for header,_ in self.exported('rekey'):
            self.assertIn('본문 확인 불가',header[1])
            self.assertNotIn('본문 변경',header[1])
        self.team=self.run/'other'
        self.call('init','--skills',helpers.PRODUCT/'examples/issues/skills')
        self.start('first',requests=self.requests)
        other=json.loads((self.team/'changes/first/card.json').read_text())['input']['request_proof']
        self.assertNotEqual(proof['tags']['T4'],other['tags']['T4'])

    def test_no_version_and_exact_text(self):
        self.write('first',[''] * 4)
        self.capture('first',encode(self.requests),1)
        self.call('next','--from','first','--change','spaced')
        self.write('spaced',[''] * 4)
        changed = dict(self.requests,T4=self.requests['T4'] + ' ')
        self.capture('spaced',encode(changed),1)
        for header,_ in self.exported('spaced'):
            self.assertIn('버전 미기록·본문 변경 · T4',header[1])
            self.assertIn('이번 정답표 3/3 · 최초 정답표 3/3',header[2])

    def test_migration_and_all_requests_changed(self):
        self.start('first')
        self.start('tracked','first',requests=self.requests)
        for header,_ in self.exported('tracked'):
            self.assertIn('요청 본문 확인 불가',header[1])
            self.assertIn('비교 불가 · 공통 사례·회차 0건',header[2])
        changed = {k:v+'!' for k,v in self.requests.items()}
        self.start('all','tracked',requests=changed)
        for header,text in self.exported('all'):
            self.assertIn('버전 동일·본문 변경',header[1])
            self.assertIn('외 3건',header[1])
            self.assertIn('부모 정답표에 적용 · 산정 불가 · 공통 0',text)
            self.assertIn('최초 대비 요청 본문 확인 불가',header[2])
