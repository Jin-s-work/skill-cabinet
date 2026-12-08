"""Structure-preservation check for visual polish. Standard library only.

usage:
  python3 -B tests/visual_same.py BEFORE.html AFTER.html
  python3 -B tests/visual_same.py --controls

Exit codes
  0  The two local HTML files are byte-identical. External dependencies are not compared.
  1  Parsed markup differences found. This alone does not prove two task structures.
  2  Changed bytes without a parsed markup difference: browser comparison required.
Not checked here: focus order, contrast, rendered fonts, layout at 390/1440, 200% zoom (browser checks).
"""
import json, re, sys, tempfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
class Events(HTMLParser):
    """Ordered start/end/text/script events. Only <style> blocks and style attributes are set aside."""
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.events, self.locations, self.css, self.mode = [], [], [], None
        self.feed(text); self.close()
    def record(self, event):
        line, column = self.getpos()
        self.locations.append((line, column + 1))
        self.events.append(event)

    def location(self, index, path):
        if index >= len(self.locations):
            return None
        line, column = self.locations[index]
        return {'path': str(path), 'line': line, 'column': column}

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k == 'style' and v: self.css.append('x{' + v + '}')
        if tag == 'style': self.mode = 'style'; return
        if tag == 'script': self.mode = 'script'
        self.record(('start', tag, tuple(sorted((k, v or '') for k, v in attrs if k != 'style'))))
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs); self.record(('end', tag))
    def handle_endtag(self, tag):
        if tag == 'style': self.mode = None; return
        if tag == 'script': self.mode = None
        self.record(('end', tag))
    def handle_data(self, d):
        if self.mode == 'style': self.css.append(d); return
        if self.mode == 'script': self.record(('script', d)); return
        s = ' '.join(d.split())
        if s: self.record(('text', s))

def compare(before, after):
    try:
        a, b = Events(Path(before).read_text(encoding='utf-8')), Events(Path(after).read_text(encoding='utf-8'))
    except (OSError, UnicodeDecodeError) as e:
        return {'exit': 2, 'reason': f'unreadable: {e}'}
    not_run = ['focus order', 'contrast', 'rendered fonts', 'layout at 390/1440', '200% zoom']
    if a.events != b.events:
        i = next((n for n, (x, y) in enumerate(zip(a.events, b.events)) if x != y), min(len(a.events), len(b.events)))
        left, right = a.events[i:i + 1], b.events[i:i + 1]
        difference = {'index': i, 'before': repr(left)[:200], 'after': repr(right)[:200],
                      'before_location': a.location(i, before), 'after_location': b.location(i, after)}
        if left and right and left[0][:2] == right[0][:2] and left[0][0] == 'start':
            old, new = dict(left[0][2]), dict(right[0][2])
            difference['changed_attributes'] = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
        return {'exit': 1, 'structures': None, 'reason': 'markup changed',
                'first_difference': difference,
                'not_run': not_run}
    if Path(before).read_bytes() != Path(after).read_bytes():
        return {'exit': 2, 'reason': 'different source bytes; static parsing cannot certify rendered equivalence', 'not_run': not_run}
    return {'exit': 0, 'reason': 'identical HTML bytes only; external dependencies not compared', 'not_run': not_run}

def controls():
    sys.path.insert(0, str(ROOT / 'tests'))
    import check
    ex = ROOT / 'examples'; results = []
    def record(name, ok, detail):
        results.append(ok); print(('PASS ' if ok else 'FAIL ') + name + ' :: ' + json.dumps(detail, ensure_ascii=False)[:300])
    neg = compare(ex / 'controls/decor-a.html', ex / 'controls/decor-b.html')
    record('negative control: changed decoration requires browser confirmation', neg['exit'] == 2, neg)
    s = [check.signature((ex / f'controls/decor-{v}.html').read_text()) for v in 'ab']
    record('negative control: structure comparator also counts 1', check.compare(*s) == 1, {'compare': check.compare(*s)})
    pos = compare(ex / 'd-event/a-schedule/index.html', ex / 'd-event/b-reading/index.html')
    s2 = [check.signature((ex / f'd-event/{v}/index.html').read_text()) for v in ('a-schedule', 'b-reading')]
    record('positive control: two real structures (exit 1, compare 2)', pos['exit'] == 1 and check.compare(*s2) == 2, {'compare': check.compare(*s2)})
    pol = compare(ex / 'd-event/live/index.html', ex / 'visual-polish/index.html')
    record('visual-polish sample requires rendered comparison', pol['exit'] == 2, pol)
    live = (ex / 'd-event/live/index.html').read_text()
    css = lambda rule: live.replace('</head>', '<style>' + rule + '</style></head>', 1)
    cases = {
        'C1 display:none': (css('#reset-filters{display:none}'), {2}),
        'C2 visibility:hidden': (css('.filters{visibility:hidden}'), {2}),
        'C3 flex order': (css('.filter-controls>*:first-child{order:9}'), {2}),
        'C4 off-screen position': (css('h1{position:absolute;left:-9999px}'), {2}),
        'C5 ::before content': (css('#reset-filters::before{content:"지금 "}'), {2}),
        'C6 aria-hidden': (live.replace('<h1>', '<h1 aria-hidden="true">', 1), {1}),
        'C7 pointer-events:none': (css('button{pointer-events:none}'), {2}),
        'C8 inline hide': (live.replace('<h1>', '<h1 style="display:none">', 1), {2}),
        'C9 font-size:0': (css('h1{font-size:0}'), {2}),
        'C10 inert': (live.replace('<section class="filters"', '<section inert class="filters"', 1), {1}),
        'C11 onclick added': (live.replace('id="reset-filters"', 'id="reset-filters" onclick="return false"', 1), {1}),
        'C12 script type changed': (live.replace('<script>', '<script type="text/plain">', 1), {1}),
        'C13 external script src': (live.replace('<script>', '<script src="https://example.com/x.js"></script><script>', 1), {1}),
        'C14 viewport zoom blocked': (live.replace('width=device-width,initial-scale=1', 'width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no', 1), {1}),
        'C15 classes removed': (re.sub(r' class="[^"]*"', '', live), {1}),
        'C16 external @import': (css('@import url("https://example.com/a.css");'), {2}),
        'C17 nesting changed': (live.replace('</small></header><section class="filters"', '</small><section class="filters"', 1).replace('<nav aria-label="날짜 탐색">', '</header><nav aria-label="날짜 탐색">', 1), {1}),
        'C18 element removed': (live.replace('<p id="filter-summary" role="status"></p>', '', 1), {1}),
        'C19 control disabled': (live.replace('<select ', '<select disabled ', 1), {1}),
        'C20 script added in head': (live.replace('</head>', '<script>/*moved*/</script></head>', 1), {1}),
        'C21 button text changed': (live.replace('2026년 12월 전체 보기</button>', '전체</button>', 1), {1}),
        'C22 reversed flex': (css('main{display:flex;flex-direction:column-reverse}'), {2}),
    }
    with tempfile.TemporaryDirectory() as t:
        for label, (body, ok_exits) in cases.items():
            assert body != live, label + ' did not mutate'
            f = Path(t) / 'm.html'; f.write_text(body)
            r = compare(ex / 'd-event/live/index.html', f)
            if label == 'C6 aria-hidden':
                diff = r['first_difference']
                assert diff['changed_attributes'] == ['aria-hidden']
                for key, html in [('before_location', live), ('after_location', body)]:
                    loc = diff[key]
                    assert html.splitlines()[loc['line'] - 1][loc['column'] - 1:].startswith('<h1')
            record('bypass rejected: ' + label, r['exit'] in ok_exits, {'exit': r['exit'], 'reason': r.get('reason')})
    fails = results.count(False)
    print(f'controls: {len(results) - fails} pass, {fails} fail; browser checks not_run here')
    return 1 if fails else 0

if __name__ == '__main__':
    if sys.argv[1:] == ['--controls']: sys.exit(controls())
    if len(sys.argv) != 3: print(__doc__); sys.exit(2)
    r = compare(sys.argv[1], sys.argv[2]); print(json.dumps(r, ensure_ascii=False, indent=1)); sys.exit(r['exit'])
