// Whet's offline browser contract. Use the same public build that visitors open.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright-core');

const site = path.resolve(process.argv[2], 'play/skills');
const home = pathToFileURL(path.join(site, 'index.html')).href;
const read = name => JSON.parse(fs.readFileSync(path.join(site, name), 'utf8'));
const scenarios = [
  ['neighbor-harm', 'HOLD'], ['both-improve', 'PROPOSAL'],
  ['zero-related', 'WAITING'], ['config-mismatch', 'INVALID'],
];

async function checkDecisions(page) {
  for (const [name, verdict] of scenarios) {
    await page.goto(home);
    const doc = read('whet/' + name + '/result.json');
    assert.equal(doc.decision.verdict, verdict);
    const link = page.locator('nav.outcomes a[href^="whet/' + name + '/index.html"]');
    await link.press('Enter');
    await page.locator('h1').filter({hasText: doc.presentation.verdict}).waitFor();
    if (verdict === 'HOLD') {
      const title = page.locator('#decision-case-title');
      assert.equal(await title.innerText(), '변경 보류 · DEC-C7 · 1회차');
      assert.equal(await page.locator(':focus').getAttribute('id'), 'decision-case-title');
      await page.locator('#detail button').first().press('Enter');
    }
    for (const name of ['total_before', 'total_after', 'neighbor_new_wrong', 'neighbor_forbidden']) {
      const metric = doc.metrics[name];
      const value = metric.numerator === null ? '미산정' : metric.numerator + ' / ' + metric.denominator;
      assert.equal(await page.locator('#metric-' + name + ' span').innerText(), value, name);
    }
    if (verdict === 'HOLD') {
      await page.locator('#metric-neighbor_new_wrong').press('Enter');
      assert.match(await page.locator('#detail').innerText(), /DEC-C7/);
    }
  }
}

async function checkReader(page) {
  await page.goto(home);
  const homepage = await page.locator('.workbench').innerText();
  assert.doesNotMatch(homepage, /통합 판독은 다음 단계|질문별 직접 진입은 다음 단계/);
  const link = page.locator('#whet-open');
  await link.press('Enter');
  async function choose(file) {
    const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.locator('.reader-open').press('Enter')]);
    await chooser.setFiles(file);
  }
  const sample = read('workshop-t4.json');
  await choose({name:'private-input.json', mimeType:'application/json', buffer:Buffer.from(JSON.stringify(sample))});
  const card = page.locator('.reader-card');
  await card.locator('.result-origin').filter({hasText:'사용자 제공 · 로컬 원장 미확인'}).waitFor();
  assert.deepEqual(await card.locator('.reading-score b').allTextContents(), ['2/4','3/4','3/3','3/3']);
  assert.match(await card.innerText(), /T4 제외/);
  await choose({name:'private-invalid.json', mimeType:'application/json', buffer:Buffer.from('{')});
  await page.locator('.reader-status').filter({hasText:'읽을 수 없는 결과'}).waitFor();
  assert.equal(await card.innerText(), '');
  await page.locator('.reader-reset').press('Enter');
  assert.doesNotMatch(page.url() + await page.evaluate(() => JSON.stringify(sessionStorage)), /private-(?:input|invalid)/);
  await page.goBack();
  await page.waitForFunction(() => document.activeElement?.id === 'whet-open');
  await page.reload();
  assert.notEqual(await page.evaluate(() => document.activeElement?.id), 'whet-open');
}

async function checkOperations(page) {
  const {navigation} = read('whet/operations/result.json');
  for (const tab of ['usage', 'changes']) {
    await page.goto(home);
    await page.locator('a[href*="whet/operations/"][href*="tab=' + tab + '"]').press('Enter');
    await page.locator(tab === 'usage' ? '#operations-counts' : '#removal-loss').waitFor();
    const params = new URLSearchParams(new URL(page.url()).hash.slice(1));
    for (const [key, value] of Object.entries(navigation.entries[tab])) assert.equal(params.get(key), value, key);
    const content = await page.locator(tab === 'usage' ? '#operations-counts' : '#removal-loss').innerText();
    assert.match(content, tab === 'usage' ? /실패 [1-9]\d*회/ : /유일 허용 소실 [1-9]\d*건/);
  }
}

async function checkReportStories(page) {
  const decision = read('whet/neighbor-harm/result.json');
  const {metric, alias, round} = decision.presentation.primary;
  const row = decision.metrics[metric].cases.find(r=>r.alias===alias && r.round===round);
  async function openFromHome(selector) {
    await page.goto(home);
    await page.locator(selector).first().press('Enter');
    await page.locator('.report-lead:visible').waitFor();
  }
  async function inspectProof(titleId) {
    const lead = page.locator('.report-lead:visible');
    const first = await lead.locator('.report-headline').boundingBox();
    const last = await lead.locator('dd').last().boundingBox();
    assert.ok(first.y>=0 && last.y+last.height<=page.viewportSize().height, 'title and proof should fit in first viewport');
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth), true);
    if(titleId) assert.equal(await page.evaluate(()=>document.activeElement.id),titleId);
    return lead;
  }
  await openFromHome('a[href^="whet/neighbor-harm/index.html#"]');
  let lead=await inspectProof('decision-case-title');
  assert.ok((await lead.locator('h2').innerText()).includes(alias));
  assert.deepEqual(await lead.locator('dd').allTextContents(),[
    decision.catalog[row.before],decision.catalog[row.after],row.allowed.map(k=>decision.catalog[k]).join(' / '),row.category]);
  await openFromHome('a[href*="whet/operations/"][href*="tab=usage"]');
  lead=await inspectProof('operations-title');
  const ops=read('whet/operations/result.json');
  const usage=ops.navigation.entries.usage;
  const totals=ops.views[[usage.group,usage.date,usage.skill].join('|')].totals.metrics;
  assert.deepEqual(await lead.locator('dd').allTextContents(),[totals.successes,totals.failures,totals.incomplete].map(n=>n+'회'));
  await page.locator('#report-switch').press('Enter');
  lead=await inspectProof('operations-title');
  const state=ops.navigation.entries.changes;
  const view=ops.views[[state.group,state.date,state.skill].join('|')];
  const target=[...view.rows,...view.removal_options].find(r=>r.row_id===state.row);
  const loss=target.evidence.impact.preview.find(p=>p.kind==='unique-loss');
  assert.ok((await lead.innerText()).includes(loss.alias));
  assert.deepEqual(await lead.locator('dd').allTextContents(),[loss.allowed.map(k=>ops.catalog[k]).join(' / '),'남는 허용 답 없음',target.evidence.impact.unique_loss.length+'건']);
  const all=ops.views[[state.group,state.date,''].join('|')];
  const alternate=all.removal_options.find(r=>r.evidence.impact.preview.some(p=>p.kind==='alternate'));
  await page.locator('#report-removal-choice').selectOption({label:ops.catalog[alternate.skill]});
  lead=await inspectProof('operations-title');
  const replacement=alternate.evidence.impact.preview.find(p=>p.kind==='alternate');
  assert.equal(await lead.locator('dd').nth(1).innerText(),replacement.remaining.map(k=>ops.catalog[k]).join(' / '));
  assert.equal(await lead.locator('dd').last().innerText(),alternate.evidence.impact.unique_loss.length+'건');
  await page.goBack();
  assert.ok((await page.locator('.report-lead:visible').innerText()).includes('남는 허용 답 없음'));
}

(async () => {
  const browser = await chromium.launch({executablePath: process.env.WHET_CHROMIUM || undefined, headless:true});
  try {
    for (const [width, height] of [[360,800],[390,844],[1440,900]]) {
      const context = await browser.newContext({viewport:{width,height}});
      const outside = [], errors = [];
      await context.route(/^https?:/, route => {outside.push(route.request().url()); return route.abort();});
      const page = await context.newPage();
      page.setDefaultTimeout(10000);
      page.on('pageerror', error => errors.push(String(error)));
      await checkReader(page);
      await checkDecisions(page);
      await checkOperations(page);
      await checkReportStories(page);
      assert.deepEqual(outside, []); assert.deepEqual(errors, []);
      console.log(width + '×' + height + ' PASS · 판독·초점, 네 판정, 운영·제거');
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode = 1;});
