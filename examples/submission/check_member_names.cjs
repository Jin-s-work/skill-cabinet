/* Use the fixture created by verify_member_names.py. The stored choices can be replayed by its CLI. */
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require('playwright');
const [base,root,dest]=process.argv.slice(2);
if(!dest)throw Error('Expected workshop URL, fixture folder and download directory');

async function trial(browser,width) {
  const context=await browser.newContext({viewport:{width,height:900},locale:'ko-KR'});
  try {
    const page=await context.newPage();
    const get=id=>page.locator('#'+id);
    const errors=[],requests=[],cases=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.goto(base+'/lab.html?skill=parcel');
    await page.getByRole('link',{name:'내 제출 안내와 폴더로 시작하기',exact:true}).click();
    await page.waitForFunction(()=>!document.getElementById('workspace').disabled);
    context.on('request',req=>{if (/^https?:/.test(req.url())) requests.push(req.url());});
    if(width===390)await context.setOffline(true);
    await get('folder').setInputFiles(path.resolve(root,'project'));
    for(const notice of ['same-dir','separate','declared']) {
      const file=path.resolve(root,notice+'.txt');
      const original=await fs.readFile(file,'utf8');
      await get('noticeFile').setInputFiles(file);
      await page.waitForFunction(text=>document.getElementById('notice').value===text,original.replaceAll('\r\n','\n'));
      await get('scan').click();
      const groups=get('items').locator(':scope > fieldset');
      const sources=['review/notes.txt','talk/notes.txt'];
      for(const [i,source] of sources.entries())await groups.nth(i).locator('input[value="'+source+'"]').check();
      const ids=await groups.evaluateAll(nodes=>nodes.map(n=>n.id.slice('item-'.length)));
      const names=ids.map(id=>get('member-'+id));
      const record={notice,ids,sources,sourceDigest:await get('review').getAttribute('data-notice-sha256'),blocked:[]};
      const values=async()=>Promise.all(names.map(async n=>(await n.count())?(await n.inputValue()||null):null));
      async function blocked(fields,needle) {
        assert.ok(await get('build').isDisabled());
        assert.equal(await get('download').getAttribute('href'),null);
        const message=await get('planStatus').evaluate(n=>n.firstChild.textContent);
        assert.ok(message.includes(needle),message);
        const links=get('planStatus').getByRole('link');
        assert.equal(await links.count(),fields.length);
        for(const [j,idx] of fields.entries()) {
          const target=await links.nth(j).getAttribute('href');
          const editable=await names[idx].count()>0;
          assert.equal(target,'#'+(editable?'member-':'item-')+ids[idx]);
          if(editable) {
            assert.equal(await names[idx].getAttribute('aria-invalid'),'true');
            const hint=get(await names[idx].getAttribute('aria-describedby'));
            assert.ok(await hint.isVisible());
            assert.ok((await hint.innerText()).includes(needle));
          }
          await links.nth(j).focus();await page.keyboard.press('Enter');
          assert.equal(await page.evaluate(()=>document.activeElement.id),target.slice(1));
        }
        record.blocked.push({names:await values(),fields:fields.map(i=>ids[i]),message});
      }
      let expected;
      if(notice==='same-dir') {
        await blocked([0],'비어');
        await names[0].fill('결과.txt');await names[1].fill('원고.pdf');
        await blocked([1],'.txt');
        await names[1].fill('결과.txt');await blocked([0,1],'겹칩니다');
        await names[1].fill('결과.TXT'.normalize('NFD'));await blocked([0,1],'겹칩니다');
        await names[1].fill('../원고.txt');await blocked([1],'폴더 경로');
        await names[0].fill('최종 보고서.txt');await names[1].fill('발표 원고.txt');
        expected=['심사/최종 보고서.txt','심사/발표 원고.txt'];
      } else if (notice==='separate') {
        await names[0].fill('결과.txt');await names[1].fill('결과.txt');
        expected=['심사/결과.txt','심사/별첨/결과.txt'];
      } else {
        assert.equal(await names[0].count(),0);
        await names[1].fill('FINAL.TXT');await blocked([0,1],'겹칩니다');
        await names[1].fill('요약.txt');
        expected=['심사/final.txt','심사/요약.txt'];
      }
      assert.ok(await get('build').isEnabled());
      assert.equal(await get('items').locator('[aria-invalid="true"]').count(),0);
      const paths=await get('members').getByRole('listitem').allTextContents();
      assert.deepEqual(paths,sources.map((src,i)=>src+' → '+expected[i]));
      assert.deepEqual(await groups.locator('input[type=radio]:checked').evaluateAll(ns=>ns.map(n=>n.value)),sources);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      record.members=expected;record.names=await values();
      await get('build').focus();await page.keyboard.press('Enter');await get('download').waitFor();
      const pending=page.waitForEvent('download');await get('download').focus();await page.keyboard.press('Enter');
      const received=await pending;assert.equal(received.suggestedFilename(),'제출.zip');
      await received.saveAs(path.join(dest,width+'-'+notice+'.zip'));
      await names[1].fill('틀린.csv');await blocked([1],'.txt');
      assert.equal(await get('notice').inputValue(),original.replaceAll('\r\n','\n'));
      cases.push(record);
    }
    assert.deepEqual(requests,[]);assert.deepEqual(errors,[]);
    return {width,url:page.url(),offline:width===390,requests,cases};
  } finally {await context.close();}
}

(async()=>{
  await fs.mkdir(dest,{recursive:true});
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN||undefined});
  try{
    const results=[];
    for(const width of [390,1440])results.push(await trial(browser,width));
    await fs.writeFile(path.join(dest,'browser.json'),JSON.stringify(results,null,2)+'\n');
    console.log('두 폭 · ZIP 여섯 건 다운로드, 잘못된 입력에서 수정 위치로 키보드 이동, 선택 보존 · 입력 후 HTTP 요청 0건');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
