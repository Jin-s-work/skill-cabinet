"""Public CLI integration: retained synthetic runs, no provider environment."""
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PRODUCT = Path(__file__).resolve().parents[1]
BASE = PRODUCT.parent


class ShareCardV2(unittest.TestCase):
    def setUp(self):
        run_dir = BASE/'stage2-runs'
        run_dir.mkdir(exist_ok=True)
        self.run = Path(tempfile.mkdtemp(prefix=self._testMethodName+'-', dir=run_dir))
        self.team = self.run/'team'
        self.calls = []
        self.call('init', '--skills', PRODUCT/'examples/issues/skills')
        with (PRODUCT/'examples/issues/csv/after.csv').open() as f:
            self.rows = list(csv.DictReader(f))

    def call(self, action, *args, expected=0):
        argv = [sys.executable, '-B', str(PRODUCT/'whet-skills'), 'project', action, '--dir', str(self.team), *map(str,args)]
        env = {k: os.environ[k] for k in ('PATH','HOME','TMPDIR','LANG') if k in os.environ}
        r = subprocess.run(argv, cwd=self.run, env=env, capture_output=True, text=True)
        self.calls.append(dict(argv=argv, exit=r.returncode, stdout=r.stdout, stderr=r.stderr))
        (self.run/'cli.json').write_text(json.dumps(self.calls, ensure_ascii=False, indent=2))
        self.assertEqual(r.returncode, expected, r.stdout+r.stderr)
        return r

    def fill(self, name, rows, changed_model=False):
        d=self.team/'changes'/name
        with (d/'cases.csv').open('w', newline='') as f:
            w=csv.DictWriter(f, fieldnames=self.rows[0]);w.writeheader();w.writerows(rows)
        for side in ('before','after'):
            meta=json.loads((PRODUCT/f'examples/issues/csv/{side}-meta.json').read_text())
            if changed_model: meta['config']['model']='other-router'
            (d/f'{side}-meta.json').write_text(json.dumps(meta))

    def first(self, rows=None):
        self.fill('first', rows or self.rows)
        self.call('compare', '--change','first',expected=1)

    def child(self, rows, expected=0, changed_model=False):
        self.call('next','--from','first','--change','child')
        self.fill('child',rows,changed_model)
        self.call('compare','--change','child',expected=expected)

    def export(self, name='child', target=False, expected=0):
        out=self.run/(name+('-target' if target else '')+'.md')
        args=['--change',name,'--out',out]
        if target: args+=['--target','issue-label']
        self.call('export',*args,expected=expected)
        if expected:
            self.assertFalse(out.exists());return ''
        return out.read_text()

    def data(self):
        from whet import project as p
        from whet.project_repeat import completed,checked_conditions
        from whet.share_card import evidence
        root,cfg,_=p.context(self.team)
        card,pairs,source,_=completed(root,cfg,'child')
        return evidence(root,cfg,'child',card,pairs,source,checked_conditions(root,cfg,root/'changes/child',card,source))

    def test_selection_and_target(self):
        self.first(); parent=(self.team/'changes/first/card.json').read_bytes()
        rows=[dict(r) for r in self.rows];rows[3]['after']='issue-label'
        self.child(rows)
        for text in (self.export(),self.export(target=True)):
            top='\n'.join(text.splitlines()[:10])
            self.assertIn('T4 · 변경 후 선택 issue-route → issue-label · 허용 답 동일',top)
            self.assertIn('변경 후 선택만 바뀜',top);self.assertIn('2/4→4/4',top)
            self.assertIn('판정 · 제안 가능',top)
        self.assertEqual(parent,(self.team/'changes/first/card.json').read_bytes())

    def test_label_reference(self):
        self.first();rows=[dict(r) for r in self.rows];rows[3]['allowed']='issue-label|issue-route'
        self.child(rows);text=self.export();top='\n'.join(text.splitlines()[:10])
        self.assertIn('T4 · 선택 동일 · 허용 답에 issue-route 추가',top)
        self.assertIn('허용 답만 바뀜',top);self.assertIn('2/4→3/4',top)
        self.assertIn('판정 · 제안 가능',top);self.assertIn('정답 2→4',top)

    def test_both_same_reorder(self):
        self.first();rows=[dict(r) for r in self.rows]
        rows[2]['allowed']='issue-route|issue-label'
        rows[3].update(after='issue-label',allowed='issue-route|issue-label')
        self.child(rows);data=self.data()
        self.assertEqual([r['kind'] for r in data['rows']],['동일','동일','동일','둘다'])
        self.assertIn('둘다 1건',self.export())

    def test_forbidden_reorder_and_none_reason(self):
        rows=[dict(r) for r in self.rows]
        rows[0].update(allowed='NONE',none_reason='needs_info',forbidden='issue-label|issue-route')
        self.first(rows)
        new=[dict(r) for r in rows];new[0].update(none_reason='out_of_scope',forbidden='issue-route|issue-label')
        self.child(new,expected=1)
        data=self.data();self.assertEqual(data['rows'][0]['kind'],'라벨만')
        self.assertEqual(data['rows'][0]['delta']['forbidden_added'],[])
        self.assertIn('NONE 사유(정답표 작성자 근거) needs_info → out_of_scope',self.export())

    def test_add_remove_partial(self):
        self.first();rows=[dict(r) for r in self.rows[1:]]
        rows[-1]['after']='issue-label';rows.append(dict(self.rows[0],case_id='T5'))
        self.child(rows);data=self.data();self.assertEqual((data['common'],data['excluded_previous'],data['excluded_current']),(3,1,1))
        text=self.export();self.assertIn('공통 3 · 제외 직전 1/이번 1',text)
        self.assertIn('공식 판정에 사용하지 않음',text)

    def test_first_legacy_and_corrupt(self):
        self.first();self.assertIn('첫 변경 · 비교 대상 없음',self.export('first'))
        rows=[dict(r) for r in self.rows];rows[-1]['after']='issue-label';self.child(rows)
        path=self.team/'changes/child/card.json';card=json.loads(path.read_text())
        for key in ('record_hash','original_files','conditions'):card.pop(key,None)
        from whet.project_repeat import fingerprint
        _,cfg,_=__import__('whet.project',fromlist=['context']).context(self.team)
        card['input_fingerprint']=fingerprint(cfg,card['catalog'],card['input'])
        path.write_text(json.dumps(card))
        self.assertIn('근거 부족 · 확인 불가',self.export())
        parent=self.team/'changes/first/card.json';parent.write_bytes(parent.read_bytes()+b'\n')
        self.export(target=True,expected=2)

    def test_removed_parent_sensitive_row(self):
        rows=[dict(r) for r in self.rows];rows[0]['case_id']='secret-hidden'
        self.first(rows)
        new=[dict(r) for r in rows[1:]];new[-1]['after']='issue-label'
        self.child(new);self.export(expected=2)
        self.assertNotIn('secret-hidden',self.calls[-1]['stderr'])

    def test_p100_warning_priority(self):
        rows=[dict(self.rows[0],case_id=f'P{i}') for i in range(1,101)]
        rows[-1].update(allowed='issue-label',forbidden='issue-route',before='issue-label',after='issue-route')
        self.first(rows);self.child(rows,expected=1,changed_model=True)
        top='\n'.join(self.export(target=True).splitlines()[:10])
        for phrase in ('P100','새 오답 1','금지 선택 1','모델 변경','해석할 수 없음','판정 · 보류'):
            self.assertIn(phrase,top)

    def test_no_common(self):
        self.first();rows=[dict(r,case_id='X'+r['case_id']) for r in self.rows]
        rows[-1]['after']='issue-label';self.child(rows)
        text=self.export();self.assertIn('산정 불가 · 공통 0 · 제외 직전 4/이번 4',text)
        self.assertNotIn('0/0',text)

    def test_before_only_and_pure_reorder(self):
        self.first();rows=[dict(r) for r in self.rows]
        rows[2]['allowed']='issue-route|issue-label'
        rows[3]['before']='issue-route'
        self.child(rows)
        data=self.data();self.assertEqual(data['rows'][2]['kind'],'동일')
        self.assertEqual(data['rows'][3]['kind'],'선택만')
        text=self.export();self.assertIn('변경 전 선택 issue-label → issue-route',text)
        self.assertNotIn('변경 후 선택만 바뀜',text)

    def test_forbidden_only(self):
        self.first();rows=[dict(r) for r in self.rows];rows[0]['forbidden']='issue-route'
        self.child(rows,expected=1);data=self.data()
        self.assertEqual(data['rows'][0]['kind'],'라벨만')
        text=self.export();self.assertIn('금지 답에 issue-route 추가',text)
        self.assertIn('라벨만 바뀜',text);self.assertNotIn('허용 답만 바뀜',text)


if __name__ == '__main__':
    unittest.main(verbosity=2)
