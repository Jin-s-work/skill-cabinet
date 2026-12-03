"""Independent-review regressions; all identities and events are synthetic."""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch
from html.parser import HTMLParser
from whet.telemetry import Store, safe_path, synthetic_events, report, validate
from whet.cli import main
from whet.review import forms, assess
import test_phase2
ROOT=Path(__file__).resolve().parents[1]
START,END='2026-11-01T00:00:00Z','2026-12-01T00:00:00Z'

class Tables(HTMLParser):
    def __init__(self,s):
        super().__init__();self.rows=[];self.row=None;self.cell=None;self.feed(s)
    def handle_starttag(self,tag,attrs):
        if tag=='tr':self.row=[]
        if tag=='td':self.cell=''
    def handle_data(self,data):
        if self.cell is not None:self.cell+=data
    def handle_endtag(self,tag):
        if tag=='td':self.row.append(self.cell);self.cell=None
        if tag=='tr' and self.row:self.rows.append(self.row);self.row=None

class Regressions(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'.tmp');self.addCleanup(self.tmp.cleanup)
        self.dir=Path(self.tmp.name)
    def test_write_allowlist_alias_links(self):
        for p in ['README.md','whet/cli.py','phase2-manifest.json','whet-skills','data/dev-seed.v3.ko.jsonl','artifacts/demo.db','artifacts/output/db/other.py','artifacts/output/html/other.db','artifacts/output/db/../../README.md']:
            with self.subTest(p=p),self.assertRaises(ValueError):safe_path(ROOT/p)
        target=self.dir/'events.db';target.write_bytes(b'untouched')
        alias=self.dir/'alias.db';alias.symlink_to(target)
        with self.assertRaises(ValueError):safe_path(alias)
        hard=self.dir/'hard.db';os.link(target,hard)
        with self.assertRaises(ValueError):safe_path(hard)
        directory=self.dir/'linked';directory.symlink_to(ROOT/'artifacts/output/db',target_is_directory=True)
        with self.assertRaises(ValueError):safe_path(directory/'new.db')
    def test_runtime_refuses_source_and_sidecar_alias(self):
        original=(ROOT/'README.md').read_bytes()
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(['adapter','--db',str(ROOT/'README.md')]),2)
        self.assertEqual((ROOT/'README.md').read_bytes(),original)
        target=self.dir/'untouched.html';target.write_text('untouched')
        db=self.dir/'sidecar.db'
        Path(str(db)+'-journal').symlink_to(target)
        with self.assertRaises(ValueError):Store(db)
        self.assertFalse(db.exists())
        self.assertEqual(target.read_text(),'untouched')

    def test_report_missing_db_not_created(self):
        db=self.dir/'missing.db'
        with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(['report','--db',str(db),'--html',str(self.dir/'out.html')]),2)
        self.assertFalse(db.exists())
    def test_combined_html_golden(self):
        with Store(self.dir/'events.db') as store:
            for e in synthetic_events():store.ingest(e)
            ops=next(r for r in store.summary(START,END) if r['source']=='ops')
            self.assertEqual([ops[k] for k in ['calls','successes','p50','p95','tokens_in','tokens_out']],[2,2,50,70,120,60])
            self.assertEqual(Tables(report(store,START,END)).rows,json.loads((ROOT/'tests/golden/html-rows.json').read_text()))
    def test_v4_and_local_prices(self):
        for e in synthetic_events():self.assertEqual(uuid.UUID(e['event_id']).version,4)
        e=synthetic_events()[0]
        with self.assertRaises(ValueError):validate(dict(e,event_id='00000000-0000-1000-8000-000000000001'))
        from whet.telemetry import load_prices
        rates=load_prices(ROOT/'config/prices.v1.json')
        self.assertEqual(rates['version'],'synthetic-usd-2026-11-v1')
    def test_adapter_call_canary(self):
        canary='CANARY_SECRET'
        for bad in [False,True]:
            events=synthetic_events()
            for e in events:e.update(request=canary,response=canary,tool_args=canary,exception=canary)
            if bad:events[0]['model']=canary
            out,err=io.StringIO(),io.StringIO()
            db=self.dir/('bad.db' if bad else 'good.db')
            with patch('whet.telemetry.synthetic_events',return_value=events),patch('socket.socket',side_effect=AssertionError('network')),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                self.assertEqual(main(['adapter','--db',str(db)]),2 if bad else 0)
                if not bad:self.assertEqual(main(['report','--db',str(db),'--html',str(self.dir/'report.html')]),0)
            self.assertNotIn(canary,out.getvalue()+err.getvalue())
            self.assertNotIn(str(db),out.getvalue()+err.getvalue())
            for p in self.dir.iterdir():self.assertNotIn(canary.encode(),p.read_bytes())

class ReviewRegressions(unittest.TestCase):
    setUp = test_phase2.ReviewTests.setUp
    evidence = test_phase2.ReviewTests.evidence
    def test_self_contained_blind_forms(self):
        for f in forms(self.cases):
            self.assertIn('instructions',f)
            self.assertIn('NONE',f['choices'])
            self.assertEqual(len(f['none_reasons']),4)
            self.assertTrue(all(r['label'] is None for r in f['labels']))
    def test_casefold_approver_types(self):
        a,b,dev,sealed,p=self.evidence()
        a['reviewer']='Straße';b['reviewer']=' STRASSE '
        self.assertEqual(assess(self.cases,a,b,dev,sealed,p)['state'],'waiting')
        for value in [None,False,123,[],{},'','  ']:
            a,b,dev,sealed,p=self.evidence();p['approver']=value
            with self.subTest(value=value):self.assertEqual(assess(self.cases,a,b,dev,sealed,p)['state'],'waiting')
    def test_positive_resolution_and_boundaries(self):
        for count in [1,2,3]:
            a,b,dev,sealed,p=self.evidence()
            p['resolutions']=[]
            for i in range(count):
                b['labels'][i]['allowed']=['mail-draft']
                p['resolutions'].append(dict(a['labels'][i],reason='Synthetic discussion',approved_by=[a['reviewer'].upper(),b['reviewer'].upper()]))
            r=assess(self.cases,a,b,dev,sealed,p)
            self.assertEqual(r['initial_agreement'],12-count)
            self.assertEqual(r['state'],'ready_for_manual_lock' if count<=2 else 'waiting')
