/* Compare real workshop operations with verify_versions.py output on an isolated static build. */
'use strict';
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const readline = require('node:readline');
const [site, nativeDir, output] = process.argv.slice(2);
const load = async file => JSON.parse(await fs.readFile(file, 'utf8'));

async function verify(url, browser, copyRoot) {
  const expected = await load(path.join(nativeDir, 'cli.json'));
  const ctx = await browser.newContext({locale:'ko-KR', viewport:{width:1180, height:850}});
  const page = await ctx.newPage();
  page.setDefaultTimeout(10000);
  const errors = [], downloads = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('requestfailed', request => console.error('Request failed', request.url(), request.failure().errorText));
  page.on('download', download => downloads.push(download.suggestedFilename()));
  const result = {rows:{}, downloads};
  const byId = id => page.locator('#' + id);
  const sample = byId('seme-sample');
  const ask = async (id, answers) => {
    await byId('question').selectOption(id);
    await byId('run').click();
    await byId('outcome').waitFor();
    assert.deepEqual(JSON.parse(await byId('raw').textContent()), answers[id]);
  };
  async function openSample(key) {
    await page.goto(url + '/lab.html?skill=seme&sample=' + key);
    try {
      await byId('activity').waitFor();
    } catch (error) {
      console.error('Startup:', await byId('startup').textContent(), errors);
      throw error;
    }
    assert.equal(await sample.inputValue(), key);
    // Capture the real Pyodide return value while the UI still renders it normally.
    await page.evaluate(() => {
      const engine = window.runCabinetExample;
      window.comparisons = [];
      window.runCabinetExample = async request => {
        const response = await engine(request);
        if (request.comparison_action) window.comparisons.push(response);
        return response;
      };
    });
  }
  async function correct() {
    await ask('return-recorder', expected.before);
    await page.getByRole('button', {name:'B4 검토'}).click();
    assert.match(await byId('review-citation').innerText(), /E7.*카메라 3호/);
    await byId('review-decision').selectOption('correct');
    await byId('review-o').selectOption('camera');
    assert.equal(await byId('review-source').inputValue(), 'E7');
    await byId('review-reason').fill(expected.reason);
    await byId('review-save').click();
    await byId('seme-history').waitFor();
    await byId('outcome').waitFor();
    assert.equal(await byId('result-title').innerText(), '자료 부족 · 기록에서 확인할 수 없습니다');
  }
  async function checkTable(key, stale=false) {
    const report = expected[key];
    if (!stale) await byId('compare-preview').click();
    await page.waitForFunction(hash => window.comparisons.some(r =>
      (r.comparison || r).review_id === hash), report.review_id);
    const actual = await page.evaluate(() => window.comparisons.at(-1));
    assert.deepEqual(stale ? actual.comparison : actual, report);
    const changeCount = report.rows.filter(r => r.changes.length).length;
    assert.equal(await byId('compare-total').innerText(), '등록 질문 8개 · 변경 ' + changeCount + '개 · 유지 ' + (8-changeCount) + '개');
    result.rows[key] = {};
    for (const row of report.rows) {
      const details = page.locator('#compare-rows > details[data-question-id="' + row.id + '"]');
      const heading = await details.locator(':scope > summary').innerText();
      if (!row.changes.length) {
        assert.match(heading, /유지$/);
        continue;
      }
      await details.locator(':scope > summary').click();
      const sides = details.locator('.compare-pair > div');
      for (const [i, answer] of [row.before, row.after].entries()) {
        const side = sides.nth(i);
        const stateLabel = {supported:answer.value ? '근거 있음 · 참' : '근거 있음 · 거짓',
                            conflict:'근거 충돌', unknown:'자료 부족'}[answer.status];
        assert.equal(await side.locator(':scope > p').first().innerText(), stateLabel);
        for (const proof of answer.evidence) {
          for (const fact of proof.facts) {
            const summary = side.getByText(fact.id + ' · ' + fact.source + ' · ' + fact.locator + ' 원문 열기', {exact:true});
            await summary.click();
            const block = summary.locator('..');
            assert.equal(await block.locator('blockquote').innerText(), fact.quote);
            assert.equal(await block.locator('p').innerText(), fact.triple.join(' → '));
          }
        }
      }
      result.rows[key][row.id] = await sides.allInnerTexts();
    }
  }
  async function download(button, file) {
    const event = page.waitForEvent('download');
    await button.click();
    const received = await event;
    const target = path.join(copyRoot, file);
    await received.saveAs(target);
    return target;
  }

  await openSample('equipment-mismatch');
  for (const id of Object.keys(expected.before)) await ask(id, expected.before);
  await byId('equipment-versions').locator('summary').click();
  const previous = await download(byId('equipment-base'), 'old-download.json');
  assert.deepEqual(await load(previous), await load(path.join(nativeDir, 'before.json')));
  await correct();
  for (const id of Object.keys(expected.after)) await ask(id, expected.after);
  await checkTable('correction');
  const current = await download(byId('compare-confirm'), 'confirmed-download.json');
  assert.deepEqual(await load(current), await load(path.join(nativeDir, 'confirmed.json')));
  assert.ok(await byId('compare-confirm').isDisabled());

  // Open the files from disk in a fresh tab/session state, with no prior candidate.
  const reader = await ctx.newPage();
  await reader.goto(url + '/lab.html?skill=seme&sample=equipment&question=return-camera');
  await reader.locator('#activity').waitFor();
  await reader.locator('#equipment-versions > summary').click();
  for (const [file, answers] of [[current, expected.after], [previous, expected.before]]) {
    await reader.locator('#equipment-file').setInputFiles(file);
    await reader.waitForFunction(name => document.querySelector('#summary').textContent.includes(name) &&
      !document.querySelector('#outcome').hidden, path.basename(file));
    for (const id of ['return-camera','return-recorder']) {
      await reader.locator('#question').selectOption(id);
      await reader.locator('#run').click();
      await reader.locator('#outcome').waitFor();
      assert.deepEqual(JSON.parse(await reader.locator('#raw').textContent()), answers[id]);
      assert.equal(await reader.locator('#evidence button').count(),0);
    }
  }
  await reader.locator('#equipment-file').setInputFiles({name:'invalid.json', mimeType:'application/json', buffer:Buffer.from('{}')});
  await reader.getByText('이 파일을 열 수 없습니다.', {exact:false}).waitFor();
  assert.match(await reader.locator('#summary').innerText(), /old-download.json/);
  await reader.close();
  result.reopened = ['confirmed-download.json', 'old-download.json'];

  await openSample('equipment-locator');
  await checkTable('locator');
  const n = downloads.length;
  await byId('compare-cancel').click();
  await page.getByText('후보를 취소했습니다.', {exact:false}).waitFor();
  assert.ok(await byId('seme-compare').isHidden());
  assert.equal(downloads.length, n);
  assert.deepEqual(JSON.parse(await byId('raw').textContent()), expected.after['return-camera']);
  await openSample('equipment-mismatch');
  await correct();
  await byId('compare-preview').click();
  await byId('compare-results').waitFor();
  await byId('compare-cancel').click();
  await page.getByText('후보를 취소했습니다.', {exact:false}).waitFor();
  assert.deepEqual(JSON.parse(await byId('raw').textContent()), expected.before['return-recorder']);
  assert.equal(downloads.length, n);
  result.cancelled = ['equipment-locator', 'equipment-mismatch'];

  await correct();
  await byId('compare-preview').click();
  await byId('compare-results').waitFor();
  // Only replace the served file in this test's private build copy.
  await fs.copyFile(path.join(nativeDir, 'active-base.json'), path.join(copyRoot,'examples/equipment-mismatch.json'));
  await byId('compare-confirm').click();
  await checkTable('stale', true);
  assert.match(await byId('compare-message').innerText(), /다시 비교/);
  result.staleDownloadCount = downloads.length - n;
  assert.equal(result.staleDownloadCount, 0);
  await byId('compare-confirm').waitFor();
  const renewed = await download(byId('compare-confirm'), 'reconfirmed-download.json');
  assert.deepEqual(await load(renewed), await load(path.join(nativeDir, 'reconfirmed.json')));
  result.parity = {registered:8, queriedBefore:8, queriedAfter:8, fullComparisonRows:24};
  const club = await load(path.join(copyRoot, 'examples/club.json'));
  const conflict = await load(path.join(copyRoot, 'examples/conflict.json'));
  const draft = structuredClone(club);
  draft.rules.R1.confirmed = false;
  const cases = await load(path.join(__dirname, '../expect.json'));
  result.clubRegression = [];
  for (const [name, command, status, value, sources] of cases) {
    const [variant, query] = command.includes(':') ? command.split(':') : ['main', command];
    const [kind, ...terms] = query.split(' ');
    const args = terms.filter(arg => arg !== '--source');
    const answer = await page.evaluate(input => window.runCabinetExample(input),
      {tool:'seme', model:{main:club, conflict, draft}[variant], kind, args});
    assert.equal(answer.status, status);
    assert.deepEqual(kind === 'ask' ? answer.value : answer.candidates, value);
    const quotes = [...(answer.evidence || []), ...(answer.proofs || []).flatMap(proof => proof.sources)];
    assert.deepEqual(new Set(quotes.map(quote => quote.source)), new Set(sources));
    result.clubRegression.push(name);
  }
  assert.deepEqual(errors, []);
  result.pageErrors = errors;
  await ctx.close();
  await fs.writeFile(output, JSON.stringify(result, null, 2) + '\n');
  console.log('브라우저 · 질문 8 × 2, 비교표 8 × 3, 취소·버전 다운로드·다시 열기 통과');
}

(async () => {
  if (!output) throw Error('Usage: node workshop_versions.cjs BUILD CLI_DIRECTORY OUTPUT_JSON');
  const tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'seme-workshop-'));
  let server, browser;
  try {
    await fs.cp(site,tmp,{recursive:true});
    const serve = [
      'from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer',
      'ThreadingHTTPServer.request_queue_size = 64',
      'SimpleHTTPRequestHandler.protocol_version = "HTTP/1.1"',
      'server = ThreadingHTTPServer(("127.0.0.1", 0), SimpleHTTPRequestHandler)',
      'print("port", server.server_port, flush=True)',
      'server.serve_forever()'
    ].join('\n');
    server = spawn('python3', ['-u', '-c', serve], {cwd:tmp, stdio:['ignore','pipe','ignore']});
    const lines = readline.createInterface({input:server.stdout});
    const [first] = await once(lines,'line');
    const port = first.match(/port (\d+)/)[1];
    browser = await chromium.launch({executablePath:process.env.CHROME_BIN || undefined});
    await verify('http://127.0.0.1:' + port, browser, tmp);
  } finally {
    if (browser) await browser.close();
    if (server) server.kill();
    await fs.rm(tmp, {recursive:true, force:true});
  }
})().catch(err => {console.error(err); process.exitCode = 1;});
