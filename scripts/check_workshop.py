"""Smoke-test the built public site in Chromium using the W3C WebDriver API."""
import argparse
from contextlib import ExitStack
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import socket
import subprocess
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


def verify(root):
    with ExitStack() as stack:
        files = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(QuietFiles, directory=str(root)))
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

        def open_tool(tool):
            send(endpoint + '/url', {'url':base + 'lab.html?skill=' + tool})
            wait_for(lambda:js("return !document.querySelector('#activity').hidden"), tool)

        def evaluate():
            js("document.querySelector('#run').click()")
            wait_for(lambda:js("return !document.querySelector('#outcome').hidden"), "browser Python result")
            return json.loads(js("return document.querySelector('#raw').textContent"))

        def edit(selector, value):
            js("const el=document.querySelector(arguments[0]);el.value=arguments[1];el.dispatchEvent(new Event('input',{bubbles:true}));", selector, value)

        open_tool('dint')
        assert evaluate()['exit'] == 1
        edit('#body', js("return document.querySelector('#source').value"))
        assert evaluate()['exit'] == 0
        open_tool('seme')
        answer = evaluate()
        assert answer['status'] == 'supported' and answer['value'] is True
        assert {'L2','L3','L7'} == {s['source'] for p in answer['proofs'] for s in p['sources']}
        edit('#question','1')
        assert evaluate()['status'] == 'unknown'
        open_tool('submission')
        assert len(evaluate()['requirements']) == 4
        edit('#notice', '발표 PDF 1개를 파일명 handin.pdf로 제출하세요.')
        items = evaluate()['requirements']
        assert len(items) == 1 and items[0]['filename'] == 'handin.pdf'
        for suffix, selector in [('cabinet.html#skill/whet','.details h1'),
                                 ('practice/index.html#skill/hunchrun','.details h1'),
                                 ('anmok-reading.html','[data-apply]')]:
            send(endpoint + '/url', {'url':base+suffix})
            assert js("return !!document.querySelector(arguments[0])", selector), suffix
        for scenario, verdict in [('neighbor-harm', 'HOLD'), ('both-improve', 'PROPOSAL'),
                                  ('config-mismatch', 'INVALID'), ('zero-related', 'WAITING')]:
            send(endpoint + '/url', {'url':base})
            selector = f'a[href="whet/{scenario}/index.html"]'
            js("document.querySelector(arguments[0]).click()", selector)
            wait_for(lambda:js("return document.querySelector('#actions-title')?.textContent.includes(arguments[0])", verdict), scenario)
            if scenario == 'neighbor-harm':
                js("document.querySelector('#metric-neighbor_new_wrong').click()")
                assert js("return document.querySelector('#detail').innerText.includes('DEC-C7')")
        send(endpoint + '/url', {'url':base + 'whet/operations/index.html'})
        assert js("return document.querySelector('#rows').children.length > 0")
        print('PASS  public workshop: six entries, browser Python, edited inputs and evidence')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site_root', type=Path, help='directory containing play/skills/')
    verify(parser.parse_args().site_root)
