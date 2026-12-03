"""All event and review evidence in these tests is synthetic."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from whet.telemetry import Store, synthetic_events, report, safe_path
from whet.review import forms, assess

ROOT = Path(__file__).resolve().parents[1]

class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / '.tmp')
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'events.db'

    def test_golden_duplicates_boundary(self):
        with Store(self.db) as store:
            events = synthetic_events()
            for e in events + events:
                store.ingest(e)
            actual = store.summary('2026-11-01T00:00:00Z', '2026-12-01T00:00:00Z')
            self.assertEqual(actual, json.loads((ROOT/'tests/golden/metrics.json').read_text()))
            self.assertEqual(store.summary('2026-11-02T00:00:00Z', '2026-11-03T00:00:00Z'), [])
            changed = dict(events[0], tokens_in=999)
            with self.assertRaisesRegex(ValueError, "event conflict"):
                store.ingest(changed)
            self.assertEqual(actual, store.summary('2026-11-01T00:00:00Z', '2026-12-01T00:00:00Z'))
            html = report(store, '2026-11-01T00:00:00Z', '2026-12-01T00:00:00Z')
            self.assertIn('—', html)
            for forbidden in ['<script', 'src=', 'event_id', 'CANARY_SECRET']:
                self.assertNotIn(forbidden, html)

    def test_boundary_canary_and_strict_values(self):
        e = synthetic_events()[0]
        with Store(self.db) as store:
            store.ingest(dict(e, request='CANARY_SECRET', response='CANARY_SECRET', exception='CANARY_SECRET'))
            for key in e:
                bad = dict(e, **{key: 'CANARY_SECRET'})
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, '^invalid event$'):
                    store.ingest(bad)
            for key in ['latency_ms','tokens_in','tokens_out']:
                for value in [True, -1, 1.5, float('nan'), 10**20]:
                    with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                        store.ingest(dict(e, **{key:value}))
        for p in Path(self.tmp.name).iterdir():
            self.assertNotIn(b'CANARY_SECRET', p.read_bytes())

    def test_half_open_period_and_version_separation(self):
        with Store(self.db) as store:
            events=synthetic_events()
            store.ingest(events[0])
            store.ingest(dict(events[1],ts='2026-12-01T00:00:00Z'))
            store.ingest(dict(events[2],version='v2',source='mock',model='local-a'))
            rows=store.summary('2026-11-01T00:00:00Z','2026-12-01T00:00:00Z')
            self.assertEqual([r['version'] for r in rows],['v1','v2'])
            self.assertEqual([r['calls'] for r in rows],[1,1])
            self.assertEqual(len(store.summary('2026-12-01T00:00:00Z','2026-12-02T00:00:00Z')),1)
            with self.assertRaises(ValueError): store.summary('bad','bad')

    def test_invalid_first_does_not_reserve_uuid(self):
        with Store(self.db) as store:
            event=synthetic_events()[0]
            with self.assertRaises(ValueError): store.ingest(dict(event,model='CANARY_SECRET'))
            store.ingest(event)
            self.assertEqual(store.summary('2026-11-01T00:00:00Z','2026-12-01T00:00:00Z')[0]['calls'],1)

    def test_paths(self):
        for path in ['/tmp/escape.db', '../escape.db']:
            with self.assertRaises(ValueError): safe_path(path)

class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.cases = [json.loads(s) for s in (ROOT/'data/dev-seed.v3.ko.jsonl').read_text().splitlines()]

    def test_blind_forms_wait(self):
        a,b = forms(self.cases)
        self.assertEqual(len(a['labels']),12)
        self.assertTrue(all(r['label'] is None for r in a['labels']))
        self.assertTrue(all(r['label'] is None for r in b['labels']))
        self.assertEqual(assess(self.cases,a,b,[],[],{})['state'],'waiting')

    def evidence(self):
        a,b = forms(self.cases)
        for f, name in [(a,'synthetic-person-a'),(b,'synthetic-person-b')]:
            f.update(reviewer=name, human_attested=True, independent=True)
            f['labels']=[{k:c[k] for k in ['case_id','allowed','forbidden','none_reason']} for c in self.cases]
        dev=copy.deepcopy(self.cases)
        for i in range(36):
            dev.append(dict(self.cases[0],case_id=f'dev-extra-{i}',family=f'dev-family-{i}'))
        sealed=[dict(self.cases[0],case_id=f'sealed-{i}',family=f'sealed-family-{i}',split='sealed') for i in range(48)]
        approval={'approved':True,'approver':'synthetic-person-c','resolutions':[]}
        return a,b,dev,sealed,approval

    def test_gate_and_fail_closed(self):
        a,b,dev,sealed,approval=self.evidence()
        result=assess(self.cases,a,b,dev,sealed,approval)
        self.assertEqual(result['state'],'ready_for_manual_lock')
        self.assertEqual(result['initial_agreement'],12)
        for mutate in ['person','ids','family','count','forbidden','none','approval','first12']:
            aa,bb,dd,ss,pp=copy.deepcopy((a,b,dev,sealed,approval))
            if mutate=='person': bb['reviewer']=aa['reviewer']
            if mutate=='ids': bb['labels'][0]['case_id']='bad'
            if mutate=='family': ss[0]['family']=dd[0]['family']
            if mutate=='count': ss.pop()
            if mutate=='forbidden': bb['labels'][0]['forbidden']=['mail-send']
            if mutate=='none': bb['labels'][0]['none_reason']='needs_info'
            if mutate=='approval': pp={}
            if mutate=='first12': dd[0]['request']='changed'
            with self.subTest(mutate=mutate):
                self.assertNotEqual(assess(self.cases,aa,bb,dd,ss,pp)['state'],'ready_for_manual_lock')

    def test_initial_stats_not_replaced(self):
        a,b,dev,sealed,p=self.evidence()
        for i in range(3): b['labels'][i]['allowed']=['mail-draft']
        p['resolutions']=[{'case_id':self.cases[i]['case_id'],'allowed':self.cases[i]['allowed'],'forbidden':self.cases[i]['forbidden'],'none_reason':self.cases[i]['none_reason'],'reason':'synthetic discussion','approved_by':['synthetic-person-a','synthetic-person-b']} for i in range(3)]
        r=assess(self.cases,a,b,dev,sealed,p)
        self.assertEqual(r['initial_agreement'],9)
        self.assertNotEqual(r['state'],'ready_for_manual_lock')

class PrivacyTests(unittest.TestCase):
    def test_no_network_or_canary_in_any_output(self):
        import contextlib
        import io
        import socket
        from unittest.mock import patch
        with tempfile.TemporaryDirectory(dir=ROOT/'.tmp') as directory:
            out,err=io.StringIO(),io.StringIO()
            with patch.object(socket,'socket',side_effect=AssertionError('network forbidden')), contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                with Store(Path(directory)/'events.db') as store:
                    e=synthetic_events()[0]
                    store.ingest(dict(e,request='CANARY_SECRET',response='CANARY_SECRET',tool_args='CANARY_SECRET',exception='CANARY_SECRET'))
                    for k in ['event_id','skill_id','version','model','error_code','ts']:
                        try: store.ingest(dict(e,**{k:'CANARY_SECRET'}))
                        except ValueError as exc: print(str(exc),file=err)
                    (Path(directory)/'report.html').write_text(report(store,'2026-11-01T00:00:00Z','2026-12-01T00:00:00Z'))
                    for p in Path(directory).iterdir(): self.assertNotIn(b'CANARY_SECRET',p.read_bytes())
            self.assertNotIn('CANARY_SECRET',out.getvalue()+err.getvalue())

    def test_cli_error_fixed_and_no_stdout(self):
        import subprocess
        import os
        proc=subprocess.run([str(ROOT/'whet-skills'),'report','--db',str(ROOT/'artifacts/CANARY_SECRET/missing.db'),'--html',str(ROOT/'artifacts/error.html')],capture_output=True,text=True,env={'PATH':os.environ['PATH'],'TMPDIR':str(ROOT/'.tmp')})
        self.assertEqual(proc.returncode,2)
        self.assertEqual(proc.stdout,'')
        self.assertNotIn('CANARY_SECRET',proc.stderr)
