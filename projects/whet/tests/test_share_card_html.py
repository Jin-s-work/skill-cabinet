"""Real CLI HTML contracts. Initial text excludes closed details and head/style."""
from html.parser import HTMLParser
import json
import unittest
import test_share_card_v2 as helpers


class VisibleHTML(HTMLParser):
    def __init__(self):
        super().__init__(); self.stack=[]; self.visible=[]; self.tags=[]; self.attrs=[]
    def handle_starttag(self, tag, attrs):
        self.tags.append(tag); self.attrs.append((tag,dict(attrs)))
        if tag not in ('meta','br','hr','input','link'): self.stack.append(tag)
    def handle_endtag(self, tag):
        if tag in self.stack:
            self.stack=self.stack[:len(self.stack)-1-self.stack[::-1].index(tag)]
    def handle_data(self, text):
        hidden=any(t in self.stack for t in ('head','style','script'))
        hidden |= 'details' in self.stack and 'summary' not in self.stack
        if not hidden:self.visible.append(text)
    @property
    def text(self): return ' '.join(self.visible)


class HTMLCards(unittest.TestCase):
    setUp=helpers.ShareCardV2.setUp
    call=helpers.ShareCardV2.call
    fill=helpers.ShareCardV2.fill
    first=helpers.ShareCardV2.first
    child=helpers.ShareCardV2.child

    def html(self, name='child', expected=0, target=False):
        out=self.run/(name+('-target' if target else '')+'.html')
        args=['--change',name,'--format','html','--out',out]
        if target: args+=['--target','issue-label']
        self.call('export',*args,expected=expected)
        if expected:self.assertFalse(out.exists());return None
        parser=VisibleHTML();parser.feed(out.read_text());return parser,out

    def test_initial_selection_and_label(self):
        self.first();rows=[dict(r) for r in self.rows];rows[-1]['after']='issue-label'
        self.child(rows);parsed,out=self.html(target=True)
        for term in ('판정 · 제안 가능','정답 2→4','새 오답 0','금지 선택 0','모델·버전·설정 동일','T4 · 변경 후 선택 issue-route → issue-label','선택만 바뀜','2/4→4/4'):
            self.assertIn(term,parsed.text)
        self.assertIn('details',parsed.tags);self.assertIn('summary',parsed.tags)
        self.assertNotIn('직전 before / after',parsed.text)
        self.assertFalse(any('open' in attrs for tag,attrs in parsed.attrs if tag=='details'))
        self.call('next','--from','first','--change','label')
        rows=[dict(r) for r in self.rows];rows[-1]['allowed']='issue-label|issue-route'
        self.fill('label',rows);self.call('compare','--change','label')
        p,_=self.html('label');self.assertIn('허용 답만 바뀜',p.text);self.assertIn('2/4→3/4',p.text)

    def test_first_corrupt_and_no_overwrite(self):
        self.first();p,out=self.html('first')
        for term in ('보류','정답 2→3','T4','새 오답 1','첫 변경'):self.assertIn(term,p.text)
        old=out.read_bytes();self.call('export','--change','first','--format','html','--out',out,expected=2)
        self.assertEqual(old,out.read_bytes())
        rows=[dict(r) for r in self.rows];rows[-1]['after']='issue-label';self.child(rows)
        parent=self.team/'changes/first/card.json';parent.write_bytes(parent.read_bytes()+b'\n')
        self.html(expected=2)

    def test_markers_no_source_leak_and_fingerprints(self):
        self.first();rows=[dict(r) for r in self.rows];rows[-1]['after']='issue-label'
        self.call('next','--from','first','--change','child');self.fill('child',rows)
        for side in ('before','after'):
            path=self.team/f'changes/child/{side}-meta.json';meta=json.loads(path.read_text())
            meta['config']['settings']['note']='SECRET_TOKEN <img src=x onerror=alert(1)> person@example.test'
            path.write_text(json.dumps(meta))
        self.call('compare','--change','child')
        before={str(p):p.read_bytes() for p in self.team.rglob('*') if p.is_file()}
        parsed,out=self.html();source=out.read_text()
        for marker in ('SECRET_TOKEN','<img','person@example.test','issue-label|issue-route','"allowed"','temperature'):
            self.assertNotIn(marker,source)
        self.assertNotIn('script',parsed.tags)
        self.assertFalse(any('src' in a or 'href' in a for _,a in parsed.attrs))
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.team.rglob('*') if p.is_file()})

    def test_removed_parent_marker_refused(self):
        rows=[dict(r) for r in self.rows];rows[0]['case_id']='sealed-marker'
        self.first(rows);new=[dict(r) for r in rows[1:]];new[-1]['after']='issue-label'
        self.child(new);self.html(expected=2)

    def test_html_escaping(self):
        from whet.share_card_html import document
        source=document(['<img src=x onerror="x"> & test'],['<script>bad</script>'])
        parser=VisibleHTML();parser.feed(source)
        self.assertNotIn('img',parser.tags);self.assertNotIn('script',parser.tags)
        self.assertIn('&lt;img',source);self.assertIn('&lt;script&gt;',source)
