'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require('playwright');
const [base, root, out] = process.argv.slice(2);
if (!out) throw Error('Expected workshop URL, synthetic fixture folder and output folder');

async function trial(browser, width, cases) {
  const context = await browser.newContext({viewport:{width,height:900}, locale:'ko-KR'});
  try {
    const page = await context.newPage();
    const get = id => page.locator('#' + id);
    const errors = [], requests = [], records = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(base+'/lab.html?skill=parcel');
    await page.getByRole('link',{name:'내 제출 안내와 폴더로 시작하기',exact:true}).click();
    await page.waitForFunction(()=>!document.getElementById('workspace').disabled);
    context.on('request', r => {if (/^https?:/.test(r.url())) requests.push(r.url());});
    if (width===390) await context.setOffline(true);
    await get('folder').setInputFiles(path.resolve(root,'project'));
    for (const t of cases) {
      const displayedNotice=t.notice.replace(/\r\n/g,'\n');
      if (width===1440 || t.id==='prefix') {
        await get('noticeFile').setInputFiles(path.join(root,t.id+'.txt'));
        await page.waitForFunction(s=>document.getElementById('notice').value===s,displayedNotice);
      } else await get('notice').fill(t.notice);
      await get('scan').click();
      const selected=page.locator('input[value="최종/report.txt"]');
      await selected.check();
      if (['name','prefix','both','root'].includes(t.id)) assert.ok(await get('build').isDisabled());
      if(t.name) await get('zipName').fill(t.name);
      if(t.prefix==='.') await get('zipRoot').check();
      else if(t.prefix) await get('zipPrefix').fill(t.prefix);
      await get('packApply').focus(); await page.keyboard.press('Enter');
      const record={id:t.id, file:await selected.inputValue(), name:await get('zipName').inputValue(),
                    prefix:(await get('zipRoot').isChecked()) ? '.' : await get('zipPrefix').inputValue(),
                    status:await get('planStatus').innerText(), unchanged:(await get('notice').inputValue())===displayedNotice,
                    noticeSha256:await get('review').getAttribute('data-notice-sha256')};
      assert.ok(record.unchanged && await selected.isChecked());
      if (t.error) {
        assert.ok(t.error.every(word=>record.status.includes(word)),record.status);
        assert.ok(await get('build').isDisabled() && await get('download').isHidden());
        if(t.id==='name-conflict') {
          await get('zipName').fill(''); await get('packApply').click();
          assert.ok(await get('build').isEnabled() && await selected.isChecked());
        }
      } else {
        assert.ok(await get('build').isEnabled(),record.status);
        record.summary=await get('packSummary').innerText();
        if(t.name || t.prefix) assert.match(record.summary,/직접 지정/);
        assert.ok((await get('members').innerText()).includes(t.member));
        await get('build').click(); await get('download').waitFor();
        const pending=page.waitForEvent('download'); await get('download').focus(); await page.keyboard.press('Enter');
        const download=await pending; record.downloadName=download.suggestedFilename();
        assert.equal(record.downloadName,t.result);
        await download.saveAs(path.join(out,width+'-'+t.id+'.zip'));
        await get('zipName').fill('바뀐.zip');
        assert.ok(await get('download').isHidden() && !await get('download').getAttribute('href') && await get('build').isDisabled());
      }
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      records.push(record);
    }
    assert.deepEqual(requests,[]);assert.deepEqual(errors,[]);
    return {width,url:page.url(),offline:width===390,requests,cases:records};
  } finally {await context.close();}
}

(async()=>{
  const cases=JSON.parse(await fs.readFile(path.join(root,'cases.json'),'utf8'));
  await fs.mkdir(out,{recursive:true});
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN||undefined});
  try {
    const rows=[];
    for(const width of [390,1440]) rows.push(await trial(browser,width,cases));
    await fs.writeFile(path.join(out,'browser.json'),JSON.stringify(rows,null,2)+'\n');
    console.log('두 폭 · ZIP 10건 다운로드 · 충돌/잘못된 값 12건 보류 · 입력 후 HTTP 요청 0건');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
