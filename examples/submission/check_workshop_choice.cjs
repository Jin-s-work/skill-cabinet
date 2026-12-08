/* Run on a built or deployed workshop. The JSON record can be replayed with
   verify_parcel.py --from-workshop. Requires Playwright and Chromium. */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require('playwright');
const [base, directory] = process.argv.slice(2);
if (!base || !directory) throw Error('Expected workshop base URL and evidence directory');

async function trial(browser, width) {
  const context = await browser.newContext({locale:'ko-KR', viewport:{width, height:900}});
  const page = await context.newPage();
  page.setDefaultTimeout(35000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const get = suffix => page.locator('#parcel-' + suffix);
  const open = get('preview');
  const pine = page.locator('input[value="round-a/presentation.pdf"]');
  const cloud = page.locator('input[value="round-b/presentation.pdf"]');
  const states = {};
  const link = get('download');
  const downloads = [];
  const invalidations = {};
  page.on('download', file => downloads.push(file.suggestedFilename()));
  async function unavailable() {
    assert.ok(await link.isHidden());
    assert.equal(await link.getAttribute('href'), null);
  }
  async function revoked(label, url) {
    await unavailable();
    assert.ok(await page.evaluate(async oldUrl => {
      try { await fetch(oldUrl); return false; } catch { return true; }
    }, url));
    await link.evaluate(a => a.click());
    invalidations[label] = {hidden:true, href:null, blobRevoked:true};
  }
  async function saveSelected(filename) {
    assert.equal(await link.getAttribute('download'), 'archive.zip');
    const pending = page.waitForEvent('download');
    await link.focus(); await page.keyboard.press('Enter');
    const received = await pending;
    assert.equal(received.suggestedFilename(),'archive.zip');
    await received.saveAs(path.join(directory,filename));
  }
  async function blocked(label, expected) {
    await unavailable();
    assert.ok(await open.isDisabled());
    assert.ok(await get('list').isHidden());
    assert.equal(await get('list').locator('li').count(), 0);
    states[label] = await get('status').innerText();
    assert.ok(states[label].includes(expected), states[label]);
  }
  try {
    await page.goto(base + '/index.html');
    await page.getByRole('link',{name:/Parcel.*예시 제출 파일 고르기/}).click();
    await get('controls').waitFor();
    await blocked('start','발표본을 선택');
    assert.ok(!await pine.isChecked() && !await cloud.isChecked());
    const images = get('covers').locator('img');
    assert.equal(await images.count(),2);
    await images.evaluateAll(nodes=>Promise.all(nodes.map(node=>node.decode())));
    const covers = await images.evaluateAll(nodes => nodes.map(img => ({
      text:img.alt, src:img.currentSrc, pixels:[img.naturalWidth,img.naturalHeight]})));
    assert.match(covers[0].text,/River Study.*Team Pine/);
    assert.match(covers[1].text,/Sky Archive.*Team Cloud/);
    assert.ok(covers.every(c=>c.pixels[0]>0 && c.pixels[1]>0));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await get('covers').screenshot({path:path.join(directory,'covers-'+width+'.png')});
    await pine.focus(); await page.keyboard.press('Space');
    await blocked('pine_missing','보완');
    await page.keyboard.press('ArrowRight');
    assert.ok(await cloud.isChecked());
    await blocked('cloud_missing','팀명');
    await get('add').click();
    await get('include').waitFor();
    assert.ok(!await get('include').isChecked());
    assert.ok((await get('csv').innerText()).includes('Pine,가상하나,발표'));
    await get('include').focus();await page.keyboard.press('Space');
    await blocked('cloud_with_roster','팀명');
    await pine.check();
    await get('include').uncheck();
    await blocked('pine_unselected_csv','포함할지');
    await get('include').check();
    assert.ok(await open.isEnabled());
    await open.focus();await page.keyboard.press('Enter');
    await get('list').waitFor();
    assert.ok((await get('status').innerText()).includes('archive.zip'));
    const choice={pdf:await page.locator('input[name="parcel-presentation"]:checked').inputValue(),
                  includeRoster:await get('include').isChecked()};
    const rows = get('list').locator('li');
    assert.equal(await rows.count(),2);
    const manifest = {};
    for (const row of await rows.all()) {
      await row.locator('summary').click();
      const m = await row.evaluate(el=>({...el.dataset}));
      assert.equal(await row.locator('strong').innerText(), m.member);
      assert.equal(await row.locator('code').innerText(), m.sha256);
      assert.ok((await row.locator('span').innerText()).includes(m.source));
      assert.ok(!Object.hasOwn(manifest,m.member));
      manifest[m.member] = {source:m.source,bytes:Number(m.bytes),sha256:m.sha256};
    }
    const readyText = await get('list').innerText();
    const archiveFile = 'archive-' + width + '.zip';
    const firstUrl = await link.getAttribute('href');
    assert.ok(firstUrl.startsWith('blob:'));
    await saveSelected(archiveFile);
    await cloud.check();
    await blocked('changed_after_preview','팀명');
    await revoked('presentation_changed', firstUrl);
    await pine.check();await unavailable();await open.click();await get('list').waitFor();
    const uncheckedUrl = await link.getAttribute('href');
    await get('include').uncheck();
    await blocked('unchecked_after_preview','포함할지');
    await revoked('roster_unchecked', uncheckedUrl);
    await get('include').check();await unavailable();await open.click();await get('list').waitFor();
    const removedUrl = await link.getAttribute('href');
    await get('remove').click();
    assert.ok(await pine.isChecked());
    await blocked('removed_after_preview','보완');
    await revoked('roster_removed', removedUrl);
    await get('add').click();await get('include').waitFor();
    await blocked('readded_requires_selection','포함할지');
    await get('include').check();await open.click();await get('list').waitFor();
    assert.deepEqual(await rows.evaluateAll(nodes=>nodes.map(n=>n.dataset.member)),Object.keys(manifest));
    const rebuiltUrl = await link.getAttribute('href');
    assert.notEqual(rebuiltUrl, firstUrl);
    await saveSelected('rebuilt-' + width + '.zip');
    assert.deepEqual(downloads,['archive.zip','archive.zip']);
    const downloadNames = [];
    if(width===1440) {
      for (const [label,filename] of [['안내와 예시 폴더 받기','parcel-example.zip'],['Parcel 스킬 받기','parcel.zip']]) {
        const download=page.waitForEvent('download');
        await get('example').getByRole('link',{name:label}).click();
        const file=await download;
        assert.equal(file.suggestedFilename(),filename);
        await file.saveAs(path.join(directory,filename));
        downloadNames.push(filename);
      }
      await page.locator('#run').click();
      await page.locator('#outcome').waitFor();
      const parsed=JSON.parse(await page.locator('#raw').textContent());
      assert.equal(parsed.requirements.length,4);
    }
    assert.deepEqual(errors,[]);
    return {url:page.url(),width,choice,manifest,states,covers,readyText,downloadNames,archiveFile,invalidations};
  } finally {await context.close();}
}

(async()=>{
  await fs.mkdir(directory,{recursive:true});
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN || undefined});
  try {
    const desktop=await trial(browser,1440);
    const mobile=await trial(browser,390);
    assert.deepEqual(desktop.manifest,mobile.manifest);
    await fs.writeFile(path.join(directory,'browser.json'),JSON.stringify({...desktop,mobile},null,2)+'\n');
    console.log('공개 화면 두 폭 · 표지 선택, 명단 보완·해제, 보류, 파일 목록 및 다운로드 확인',base);
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
