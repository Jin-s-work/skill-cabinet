"""Check a built workshop in Chromium. The Whet-only route also works offline with Playwright."""
import argparse
from contextlib import ExitStack
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


def wait_for(probe, label, timeout=50):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            result = probe()
        except (URLError, ConnectionError):
            result = None
        if result:
            return result
        time.sleep(.12)
    raise RuntimeError("Timed out: " + label)


class QuietFiles(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class WorkshopServer(ThreadingHTTPServer):
    # Chromium can open a burst of connections for the deferred practice scripts.
    request_queue_size = socket.SOMAXCONN


def check_shelf_alignment(send, endpoint, js):
    cdp = endpoint + '/goog/cdp/execute'
    try:
        for width in (390, 1440):
            send(cdp, {'cmd': 'Emulation.setDeviceMetricsOverride', 'params': {
                'width': width, 'height': 900, 'mobile': False, 'deviceScaleFactor': 1}})
            rows = js("""
                function textBounds(link) {
                    const range = document.createRange();
                    range.selectNodeContents(link);
                    return range.getBoundingClientRect();
                }
                return Array.from(document.querySelectorAll('#shelf li'), row => {
                    const [primary, resource] = row.querySelectorAll('a');
                    const first = textBounds(primary), second = textBounds(resource);
                    return [row.offsetHeight, Math.abs(first.top - second.top),
                            Math.abs(first.bottom - second.bottom), first.right <= second.left,
                            primary.offsetHeight >= 44 && resource.offsetHeight >= 44];
                });
            """)
            assert len(rows) == 5, (width, rows)
            assert max(row[0] for row in rows) - min(row[0] for row in rows) <= 1, (width, rows)
            assert all(top <= 1 and bottom <= 1 and separate and tappable
                       for _, top, bottom, separate, tappable in rows), (width, rows)
    finally:
        send(cdp, {'cmd': 'Emulation.clearDeviceMetricsOverride', 'params': {}})


def check_skill_navigation(send, endpoint, base, js):
    cdp = endpoint + '/goog/cdp/execute'
    names = ['Ganum', 'Anmok', 'Dint', 'Seme', 'Parcel']
    try:
        for width in (320, 390, 1440):
            send(cdp, {'cmd': 'Emulation.setDeviceMetricsOverride', 'params': {
                'width': width, 'height': 900, 'mobile': False, 'deviceScaleFactor': 1}})
            send(endpoint + '/url', {'url': base + 'practice/index.html#skill/hunchrun/personal'})
            first = None
            for index, name in enumerate(names):
                if index:
                    js("document.querySelectorAll('.ws-skills a')[arguments[0]].click()", index)
                wait_for(lambda: js("return document.querySelector('.ws-skills [aria-current]')?.textContent") == name, name)
                if name in ("Dint", "Seme", "Parcel"):
                    wait_for(lambda: js("return !document.getElementById('activity').hidden"), name + " ready")
                geometry = js("""
                    const links = [...document.querySelectorAll('.ws-skills a')];
                    return links.map(a => {
                        const r = a.getBoundingClientRect();
                        return [a.textContent, r.x, r.y, r.width, r.height];
                    });
                """)
                assert [row[0] for row in geometry] == names
                assert all(w >= 44 and h >= 44 for _, x, y, w, h in geometry), (width, geometry)
                first = first or geometry
                assert all(abs(a[1]-b[1]) <= 1 and abs(a[2]-b[2]) <= 1
                           for a, b in zip(first, geometry)), (width, name, first, geometry)
                assert js("return document.documentElement.scrollWidth <= innerWidth"), (width, name)
                if name == 'Ganum':
                    assert js("""
                        const field = document.querySelector('#case-request');
                        const heading = document.querySelector('.request-head');
                        return heading.querySelector('label').control === field &&
                               Math.abs(heading.clientWidth - field.offsetWidth) <= 2;
                    """), (width, "요청 입력 폭")
                if name == 'Seme':
                    assert js("""
                        const select = document.querySelector('#question');
                        const text = document.querySelector('#current-question');
                        const rect = select.getBoundingClientRect();
                        const line = text.getBoundingClientRect();
                        return select.labels[0].contains(text) && rect.height >= 44 &&
                               rect.left <= line.left + 1 && rect.right >= line.right - 1 &&
                               text.textContent === select.selectedOptions[0].textContent;
                    """), (width, "질문 선택 영역")
                if name == 'Anmok':
                    if width < 701:
                        js("document.querySelector('[aria-controls=monthly-figure]').click()")
                        assert js("return document.querySelector('#original-figure').hidden && !document.querySelector('#monthly-figure').hidden")
                    else:
                        assert js("return !document.querySelector('#monthly-figure').hidden && !document.querySelector('#original-figure').hidden")
            send(endpoint + '/back', {})
            assert js("return document.querySelector('.ws-skills [aria-current]').textContent") == 'Seme'
    finally:
        send(cdp, {'cmd': 'Emulation.clearDeviceMetricsOverride', 'params': {}})
        send(endpoint + '/url', {'url': base})
    print('PASS  다섯 작업실 메뉴 이동·배치와 안목 전후 전환 (320, 390, 1440px)')


def check_anmok(send, endpoint, js):
    def element_id(selector):
        node = send(endpoint + '/element', {'using':'css selector', 'value':selector})
        return node['element-6066-11e4-a52e-4f735466cecf']

    def click(selector):
        send(endpoint + '/element/' + element_id(selector) + '/click', {})

    def type_in(selector, text):
        send(endpoint + '/element/' + element_id(selector) + '/value', {'text':text})

    click('a[href="anmok-before-after.html"]')
    assert js("return document.querySelector('h1').textContent") == 'Anmok'
    assert js("return document.querySelector('h1 + p').textContent") == '안목'
    assert js("return !!document.querySelector('a[href^=\"anmok.zip?v=\"][download]')")
    click('a[href="anmok-monthly.html"]')
    click('a[href="#day-2026-12-06"]')
    assert js("return document.activeElement.dataset.apply") == 'R2'
    send(endpoint + '/back', {})

    click('#compare-start')
    click('[data-start="B"]')
    assert js("return document.querySelector('#task-progress').textContent.startsWith('진행 중')")
    for key, target in [('B','R6'), ('A','R2')]:
        frame = js("return document.querySelector('#screens iframe:not([hidden])')")
        send(endpoint + '/frame', {'id':frame})
        click('[data-apply="' + target + '"]')
        original = js("return document.getElementById('result-'+arguments[0]).textContent", target)
        assert bool(original) == (target == 'R2')
        send(endpoint + '/frame', {'id':None})
        click('[data-review]')
        card = '[data-variant="' + key + '"]'
        assert target in js("return document.querySelector(arguments[0]+' dd').textContent", card)
        if key == 'B':
            type_in('#note-B', '마감 사유를 읽고 중단했다.')
            click(card + ' button:last-child')
            click('[data-variant="A"] button')
    assert js("return !document.querySelector('#decision').hidden")
    assert js("return document.querySelector('[data-variant=B] h3').textContent.startsWith('중단')")
    click('input[value="A"]')
    type_in('[name="reason"]', '날짜로 대기를 찾기 쉬웠다.')
    click('#decision button')
    assert js("return document.querySelector('#saved-text').textContent") == 'A 일정안 · 날짜로 대기를 찾기 쉬웠다.'
    assert js("return document.querySelector('#note-B').value") == '마감 사유를 읽고 중단했다.'
    record = js("return sessionStorage.getItem('anmok.r2-comparison.v1')")
    send(endpoint + '/back', {})
    assert js("return document.querySelector('h1').textContent") == 'Anmok'
    assert js("return document.querySelector('h1 + p').textContent") == '안목'
    click('#compare-start')
    assert js("return sessionStorage.getItem('anmok.r2-comparison.v1')") == record
    assert js("return document.querySelector('#saved-text').textContent") == 'A 일정안 · 날짜로 대기를 찾기 쉬웠다.'
    send(endpoint + '/url', {'url':js("return location.href") + '?revisit'})
    type_in('#note-B', ' 다음 방문에서 보충.')
    revised = js("return document.querySelector('#note-B').value")
    assert revised == '마감 사유를 읽고 중단했다. 다음 방문에서 보충.'
    send(endpoint + '/back', {})
    assert js("return document.querySelector('#note-B').value") == revised
    assert js("return document.querySelector('#saved-text').textContent") == 'A 일정안 · 날짜로 대기를 찾기 쉬웠다.'
    print('PASS  안목 B 먼저, R6 중단, A의 R2 선택과 뒤로 가기 메모 복원')


def verify(root, ganeum_only=False, anmok_only=False):
    with ExitStack() as stack:
        files = WorkshopServer(('127.0.0.1', 0), functools.partial(QuietFiles, directory=str(root)))
        stack.callback(files.server_close)
        threading.Thread(target=files.serve_forever, daemon=True).start()
        stack.callback(files.shutdown)
        with socket.socket() as port_probe:
            port_probe.bind(('127.0.0.1', 0))
            port = port_probe.getsockname()[1]
        driver = subprocess.Popen(['chromedriver', '--port=' + str(port)], stdout=subprocess.DEVNULL)
        stack.callback(driver.wait, 10)
        stack.callback(driver.terminate)

        def send(route, data=None, method=None):
            body = None if data is None else json.dumps(data).encode()
            req = Request(f'http://127.0.0.1:{port}' + route, data=body, method=method,
                          headers={'Content-Type':'application/json'})
            with urlopen(req, timeout=40) as response:
                return json.load(response)['value']

        wait_for(lambda:send('/status')['ready'], 'ChromeDriver startup')
        chrome = shutil.which('google-chrome') or shutil.which('chromium')
        options = {'args':['--headless=new', '--disable-dev-shm-usage', '--window-size=1280,900']}
        if chrome:
            options['binary'] = chrome
        session = send('/session', {'capabilities':{'alwaysMatch':{'browserName':'chrome','goog:chromeOptions':options}}})
        endpoint = '/session/' + session['sessionId']
        stack.callback(send, endpoint, None, 'DELETE')
        base = f'http://127.0.0.1:{files.server_port}/play/skills/'
        def js(code, *args):
            return send(endpoint + '/execute/sync', {'script':code, 'args':args})

        if anmok_only:
            send(endpoint + '/url', {'url':base})
            check_anmok(send, endpoint, js)
            return

        def open_tool(tool):
            send(endpoint + '/url', {'url':base + 'lab.html?skill=' + tool})
            wait_for(lambda:js("return !document.querySelector('#activity').hidden"), tool)

        def evaluate():
            js("document.querySelector('#run').click()")
            wait_for(lambda:js("return !document.querySelector('#outcome').hidden"), "browser Python result")
            return json.loads(js("return document.querySelector('#raw').textContent"))

        def edit(selector, value):
            js("const el=document.querySelector(arguments[0]);el.value=arguments[1];el.dispatchEvent(new Event('input',{bubbles:true}));", selector, value)

        if not ganeum_only:
            open_tool('dint')
            def choose(change, use):
                js("document.querySelector(arguments[0]).click()",
                   f'#dint-rows input[name="{change}"][value="{use}"]')

            def verdict(code):
                wait_for(lambda:js("return document.querySelector('#dint-verdict').dataset.exit") == str(code),
                         'Dint selection ' + str(code))
                assert js("return document.querySelector('#dint-copy').disabled") == (code != 0)
                return js("return document.querySelector('#dint-body').textContent")

            assert verdict(2) == ''
            assert js("return document.querySelector('#dint-preview-text').getClientRects().length > 0")
            js("document.querySelector('#pin-open').click()")
            assert js("return document.querySelector('#draft-reader').open && document.querySelector('#pin-draft').textContent.length > 0")
            js("document.querySelector('#draft-reader button').click()")
            edit('#pin-text', '쪽지를 펼쳐')
            js("document.querySelector('#pin-search button').click()")
            wait_for(lambda:js("return !!document.querySelector('#pin-matches button')"), "Dint pin context")
            js("document.querySelector('#pin-matches button').click()")
            verdict(0)
            assert js("return document.querySelector('#dint-rows [name=C1][value=use]').disabled")
            assert js("return document.querySelector('#dint-rows [name=C2][value=use]').checked")
            js("document.querySelector('#pin-list button').click()")
            wait_for(lambda:js("return !document.querySelector('#dint-rows [name=C1][value=use]').disabled"), "Dint release")
            choose('C1', 'original')
            examples = Path(__file__).resolve().parents[1] / 'examples/dint'
            packet = json.loads((examples / 'packet.json').read_text())
            shown = js("return [...document.querySelectorAll('#dint-rows .word-options label > span')].map(n => n.textContent)")
            assert shown == [change[key] for change in packet['changes'] for key in ('before', 'after')]
            assert verdict(0).encode() == (examples / 'cli-approved.txt').read_bytes()
            choose('C1', 'use')
            choose('C2', 'original')
            assert verdict(2) == ''
            choose('C2', 'use')
            choose('C2', 'original')
            choose('C1', 'original')
            assert verdict(0).encode() == (examples / 'source.txt').read_bytes()
            js("document.querySelector('#dint-modes [value=compare]').click()")
            assert js("return document.querySelector('#dint-copy').disabled")
            assert evaluate()['exit'] == 1
            edit('#preset', 'peer_paragraph')
            js("document.querySelector('#preset').dispatchEvent(new Event('change', {bubbles:true}))")
            assert evaluate()['exit'] == 1
            edit('#body', js("return document.querySelector('#source').value"))
            assert evaluate()['exit'] == 0
            open_tool('seme')
            answer = evaluate()
            assert answer['status'] == 'supported' and answer['value'] is True
            assert js("return document.activeElement.id") == 'result-title'
            quotes = js("return [...document.querySelectorAll('#evidence .proof blockquote')].map(n => n.textContent)")
            assert quotes == ['“' + step['citation']['quote'] + '”' for proof in answer['proofs'] for step in proof['steps']]
            assert {'L2','L3','L7'} == {s['source'] for p in answer['proofs'] for s in p['sources']}
            assert js("return document.querySelector('#memo-excerpt').textContent === document.querySelector('#memo-L1').dataset.quote")
            js("document.querySelector('#evidence a[href*=memo-L2]').click()")
            assert js("return document.querySelector('#seme-library').open && document.activeElement.id === 'memo-L2'")
            js("document.querySelector('#close-library').click()")
            assert not js("return document.querySelector('#seme-library').open")
            edit('#question','spring-played')
            assert evaluate()['status'] == 'unknown'
            open_tool('submission')
            assert len(evaluate()['requirements']) == 4
            edit('#notice', '발표 PDF 1개를 파일명 handin.pdf로 제출하세요.')
            items = evaluate()['requirements']
            assert len(items) == 1 and items[0]['filename'] == 'handin.pdf'
        send(endpoint + '/url', {'url':base})
        if not ganeum_only:
            check_shelf_alignment(send, endpoint, js)
            check_skill_navigation(send, endpoint, base, js)
        assert js("return document.querySelector('a[href$=\"#skill/ganum/personal\"]').closest('li').querySelector('b').textContent") == 'Ganum · 실행 결과 예측 연습'
        js("document.querySelector('a[href$=\"#skill/ganum/personal\"]').click()")
        wait_for(lambda:js("return !!document.querySelector('#personal-example')"), "가늠 내 사례")
        js("document.querySelector('#personal-example').click()")
        edit('#personal-case [name=before]', '일정 조회')
        js("document.querySelector('#personal-case').requestSubmit()")
        assert js("return document.querySelector('#personal-input-message').textContent").startswith('변경 전')
        assert js("return Object.fromEntries(new FormData(document.querySelector('#personal-case')))") == {
            'request':'회의 메모를 정리해 줘.', 'allowed':'문서 요약\n할 일 추출', 'before':'일정 조회', 'after':'할 일 추출'}
        edit('#personal-case [name=before]', '문서 요약')
        js("document.querySelector('#personal-case').requestSubmit()")
        assert js("return !!document.querySelector('#personal-answer') && !document.querySelector('.personal .feedback')")
        prompt = js("return document.querySelector('.personal [name=localPrompt]').value")
        assert prompt.startswith('/ganum ') and json.loads(prompt.split('\n', 1)[1])['allowed'] == ['문서 요약','할 일 추출']
        js("document.querySelector('#personal-answer input[value=\"새 오답\"]').click()")
        js("document.querySelector('#personal-answer').requestSubmit()")
        assert js("return !document.querySelector('.personal [data-category]') && document.querySelector('#personal-answer :checked').value === '새 오답'")
        edit('#personal-answer textarea', '허용하는 기능을 비교했어요.')
        send(endpoint + '/refresh', {})
        assert js("return document.querySelector('#personal-answer :checked').value") == '새 오답'
        assert js("return document.querySelector('#personal-answer textarea').value") == '허용하는 기능을 비교했어요.'
        assert js("return !document.querySelector('.personal [data-category]')")
        js("document.querySelector('#personal-answer').requestSubmit()")
        assert js("return document.querySelector('.personal .feedback h3').textContent.includes('정답 유지')")
        assert js("return document.querySelector('.personal [data-match]').textContent") == '첫 예측과 다름'
        send(endpoint + '/refresh', {})
        assert js("return document.querySelector('.personal .first-reason').textContent") == '허용하는 기능을 비교했어요.'
        edit('#personal-pair-form [name=operation]', 'add')
        edit('#personal-pair-form [name=add]', '일정 조회\n메일 초안')
        js("document.querySelector('#personal-pair-form').requestSubmit()")
        assert js("return document.activeElement.name === 'add' && !document.querySelector('#pair-input-message').hidden")
        send(endpoint + '/refresh', {})
        assert js("return document.querySelector('#personal-pair-form [name=add]').value") == '일정 조회\n메일 초안'
        edit('#personal-pair-form [name=operation]', 'remove')
        edit('#personal-pair-form [name=remove]', '할 일 추출')
        js("const f=document.querySelector('#personal-pair-form'); f.requestSubmit(); f.requestSubmit()")
        send(endpoint + '/refresh', {})
        assert js("return !!document.querySelector('#personal-answer') && !document.querySelector('.personal [data-category]')")
        js("document.querySelector('#personal-answer input[value=\"새 오답\"]').click()")
        edit('#personal-answer textarea', '이제 변경 후 선택이 허용 목록 밖입니다.')
        send(endpoint + '/url', {'url':base + 'practice/index.html#skill/hunchrun'})
        send(endpoint + '/url', {'url':base + 'practice/index.html#skill/ganum/personal'})
        assert js("return !document.querySelector('.personal [data-category]') && document.querySelector('#personal-answer :checked').value === '새 오답'")
        assert js("return document.querySelector('#personal-answer textarea').value") == '이제 변경 후 선택이 허용 목록 밖입니다.'
        js("const f=document.querySelector('#personal-answer'); f.requestSubmit(); f.requestSubmit()")
        assert js("return document.querySelector('[data-membership]').textContent") == '원본 허용 → 짝문제 불허'
        script = Path(__file__).resolve().parents[1] / 'skills/ganum/scripts/personal.py'
        with tempfile.TemporaryDirectory() as directory:
            def personal(command, *args):
                return json.loads(subprocess.check_output([sys.executable, '-B', str(script), command,
                    '--session', str(Path(directory) / 'meeting.json'), *args]))
            personal('start', '--request', '회의 메모를 정리해 줘.', '--before', '문서 요약', '--after', '할 일 추출',
                     '--allow', '문서 요약', '--allow', '할 일 추출')
            personal('submit', '--prediction', '새 오답', '--reason', '허용하는 기능을 비교했어요.')
            personal('pair', '--remove', '할 일 추출')
            local = personal('submit-pair', '--prediction', '새 오답', '--reason', '이제 변경 후 선택이 허용 목록 밖입니다.')
        both = [local, local['pair']]
        assert js("return [...document.querySelectorAll('.personal [data-category]')].map(el=>el.textContent)") == [
            item['category'] for item in both] == ['정답 유지','새 오답']
        assert js("return [...document.querySelectorAll('.personal .first-reason')].map(el=>el.textContent)") == [
            item['first_answer']['reason'] for item in both]
        print('PASS  가늠 작업실 진입, 입력 수정, 첫 답 대기·복원, 로컬 판정 대조')
        if ganeum_only:
            return
        for suffix, selector in [('cabinet.html#skill/whet','.details h1'),
                                 ('practice/index.html#skill/hunchrun','.details h1'),
                                 ('anmok-reading.html','[data-apply]')]:
            send(endpoint + '/url', {'url':base+suffix})
            assert js("return !!document.querySelector(arguments[0])", selector), suffix
        send(endpoint + '/url', {'url':base})
        check_anmok(send, endpoint, js)
        for scenario, verdict in [('neighbor-harm', 'HOLD'), ('both-improve', 'PROPOSAL'),
                                  ('config-mismatch', 'INVALID'), ('zero-related', 'WAITING')]:
            send(endpoint + '/url', {'url':base})
            path = f'whet/{scenario}/index.html'
            selector = f'nav.outcomes a[href="{path}"], nav.outcomes a[href^="{path}#"]'
            link = js("return document.querySelector(arguments[0])", selector)
            assert link, f"작업실에서 {path} 링크를 찾을 수 없습니다."
            send(endpoint + '/element/' + link['element-6066-11e4-a52e-4f735466cecf'] + '/click', {})
            evidence = json.loads((root / 'play/skills/whet' / scenario / 'result.json').read_text())
            assert evidence['decision']['verdict'] == verdict
            title = evidence['presentation']['verdict']
            wait_for(lambda:js("return document.querySelector('h1')?.textContent.split(' · ')[0] === arguments[0]", title), scenario)
            if scenario == 'neighbor-harm':
                witness = f'{title} · DEC-C7 · 1회차'
                wait_for(lambda:js("return document.querySelector('#decision-case-title')?.textContent === arguments[0]", witness), witness)
                js("document.querySelector('#detail button').click()")
            wait_for(lambda:js("return !!document.querySelector('#metric-neighbor_new_wrong')"), '전체 지표')
            for key in ('total_before', 'total_after', 'neighbor_new_wrong', 'neighbor_forbidden'):
                metric = evidence['metrics'][key]
                expected = '미산정' if metric['numerator'] is None else f"{metric['numerator']} / {metric['denominator']}"
                assert js("return document.querySelector(arguments[0]).textContent", f'#metric-{key} span') == expected, key
            if scenario == 'neighbor-harm':
                js("document.querySelector('#metric-neighbor_new_wrong').click()")
                assert js("return document.querySelector('#detail').innerText.includes('DEC-C7')")
        send(endpoint + '/url', {'url':base + 'whet/operations/index.html'})
        assert js("return document.querySelector('#rows').children.length > 0")
        print('PASS  public workshop: six entries, browser Python, edited inputs and evidence')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site_root', type=Path, help='directory containing play/skills/')
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument('--anmok-only', action='store_true', help='run the 안목 entry and comparison checks')
    checks.add_argument('--ganum-only', '--ganeum-only', dest='ganeum_only', action='store_true', help='run the 가늠 practice checks')
    checks.add_argument('--whet-only', action='store_true', help='check Whet in offline Chromium with playwright-core')
    args = parser.parse_args()
    if args.whet_only:
        script = Path(__file__).with_name("check_whet_workshop.cjs")
        sys.exit(subprocess.run(["node", str(script), str(args.site_root)]).returncode)
    verify(args.site_root, args.ganeum_only, args.anmok_only)
