/* Run after verify_personal.py has created a synthetic folder. */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require('playwright');
const [base, input, dest] = process.argv.slice(2);
if (!dest) throw Error('Expected workshop base URL, fixture directory, evidence directory');

async function trial(browser,width) {
  const context = await browser.newContext({viewport:{width,height:900},locale:'ko-KR'});
  const page = await context.newPage();
  page.setDefaultTimeout(25000);
  const id = s => page.locator('#'+s);
  const events=[], errors=[], downloads=[];
  let privatePhase = false;
  context.on('request', req => {
    if (privatePhase && /^https?:/.test(req.url())) events.push([req.method(),req.url()]);
  });
  page.on('pageerror', e=>errors.push(e.message));
  page.on('download', d=>downloads.push(d.suggestedFilename()));
  try {
    await page.goto(base+'/lab.html?skill=parcel');
    await page.getByRole('link',{name:'내 제출 안내와 폴더로 시작하기',exact:true}).click();
    await page.waitForFunction(()=>!document.querySelector('#workspace').disabled);
    await page.evaluate(()=>{
      window.violations=[];
      document.addEventListener('securitypolicyviolation', e=>window.violations.push(e.effectiveDirective));
    });
    // A same-origin reader can resolve a current blob without the private page's fetch policy.
    const reader=await context.newPage();
    await reader.goto(base+'/parcel-choice.css');
    await page.bringToFront();
    const readable=url=>reader.evaluate(async value=>{
      try {const res=await fetch(value);return res.ok && (await res.arrayBuffer()).byteLength>0;}
      catch {return false;}
    },url);
    privatePhase=true;
    if (width===390) await context.setOffline(true);
    if (width===390) await id('notice').fill(await fs.readFile(path.join(input,'notice.txt'),'utf8'));
    else await id('noticeFile').setInputFiles(path.join(input,'notice.txt'));
    await id('folder').setInputFiles(path.resolve(input,'project'));
    await id('scan').click();
    await id('items').getByText('필수 자료 누락').waitFor();
    const revised = page.locator('input[value="교정본/brief.pdf"]');
    const draft = page.locator('input[value="초안/brief.pdf"]');
    await revised.check();
    assert.ok(await id('build').isDisabled());
    await id('extra').setInputFiles(path.join(input,'roster.csv'));
    const roster=page.locator('input[value="roster.csv"]');
    await roster.waitFor();
    assert.ok(await revised.isChecked() && !await roster.isChecked());
    assert.ok(await id('build').isDisabled());
    await roster.check();
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const choices=[];
    async function revoked(old) {
      assert.equal(await id('download').getAttribute('href'),null);
      assert.equal(await readable(old),false,'previous blob URL still resolves');
    }
    for (const [i,radio] of [revised,draft].entries()) {
      if (i) {
        const old=await id('download').getAttribute('href');
        await radio.check(); await revoked(old);
      }
      assert.ok((await id('members').innerText()).includes(await radio.inputValue()));
      await id('build').focus(); await page.keyboard.press('Enter');
      await id('download').waitFor(); assert.ok(await readable(await id('download').getAttribute('href')));
      await id('download').focus();
      const pending=page.waitForEvent('download'); await page.keyboard.press('Enter');
      const received=await pending; await received.saveAs(path.join(dest,width+'-'+i+'.zip'));
      choices.push(await radio.inputValue());
    }
    const old=await id('download').getAttribute('href');
    await page.getByRole('button',{name:'roster.csv 보완 취소'}).click();
    await id('items').getByText('필수 자료 누락').waitFor();
    await revoked(old); assert.ok(await id('build').isDisabled());
    assert.deepEqual(downloads,['handoff.zip','handoff.zip']);
    const notice=await id('notice').inputValue();
    await id('notice').fill(notice.replace('꾸러미: ZIP handoff.zip; 내부경로: review/',''));
    await id('scan').click();
    await id('planStatus').getByText(/꾸러미 규정/).waitFor();
    assert.ok(await id('build').isDisabled());
    assert.deepEqual(events,[]);assert.deepEqual(errors,[]);
    const violations=await page.evaluate(()=>window.violations);
    assert.deepEqual(violations,[]);
    privatePhase=false;
    const connectionBlocked=await page.evaluate(async()=>{
      try { await fetch('parcel-personal.css'); return false; } catch { return true; }
    });
    assert.ok(connectionBlocked);
    await page.waitForFunction(()=>window.violations.includes('connect-src'));

    return {width,online:width!==390,url:page.url(),choices,downloads,httpRequestsAfterReady:events,
            policyViolations:violations,sameOriginProbeBlockedByCSP:connectionBlocked,missingBlocked:true,supplementRequiresChoice:true,
            oldUrlRevokedOnSwitchAndRemove:true,ambiguousPackingBlocked:true};
  }finally{await context.close();}
}
(async()=>{
  await fs.mkdir(dest,{recursive:true});
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN||undefined});
  try {
    const trials=[];
    for(const width of [390,1440]) trials.push(await trial(browser,width));
    await fs.writeFile(path.join(dest,'browser.json'),JSON.stringify(trials,null,2));
    console.log('개인 입력 · 두 폭 · ZIP 네 건 · 파일 선택 이후 HTTP 요청 0건');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
