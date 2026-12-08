'use strict';
const $ = selector => document.querySelector(selector);
const esc = value => String(value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const displayState = item => item.state === 'live' ? '체험 가능' : '기획 중';
let filter = 'all';
const category = $('#category'), query = $('#query'), details = $('#details');
for (const area of new Set(CATALOG.map(item => item.area))) category.add(new Option(area,area));

function displayName(item) {
  return item.id === 'anmok' ? '<span lang="en">Anmok</span><small class="name-ko" lang="ko">안목</small>' : esc(item.name);
}
function artwork(item) {
  if (item.id === 'whet') return '<div class="art art-whet" aria-hidden="true"><div class="score-tile old"><small>BEFORE</small><b>10<span>/12</span></b></div><i>→</i><div class="score-tile"><small>AFTER</small><b>11<span>/12</span></b></div><span class="flag">새 오답 1</span></div>';
  if (item.id === 'ganum') return '<div class="art art-hunch" aria-hidden="true"><span class="paper-note back-note">허용 답</span><span class="paper-note front-note">내 예측<b>?</b></span></div>';
  if (item.id === 'csv') return '<div class="art art-csv" aria-hidden="true"><div class="sheet"><span>주문번호</span><span>상품코드</span><b>000417</b><em>A-21</em><em>184932</em><em>B-17</em></div><span class="loupe">0</span></div>';
  return '<div class="idea-art '+item.theme+'" aria-hidden="true"><b>'+item.symbol+'</b><span>'+item.brand+'</span></div>';
}
function cards() {
  const term = query.value.trim().toLocaleLowerCase('ko');
  const list = CATALOG.filter(item => (filter === 'all' || item.state === filter) && (!category.value || item.area === category.value) &&
    [item.id,...(item.aliases || []),item.name,item.brand,item.pain,item.lead,item.area,item.input,item.output,
      ...(item.id==='whet' ? whetTopics.flatMap(topic=>[topic.label,...topic.tasks.flat()]) : [])].join(' ').toLocaleLowerCase('ko').includes(term));
  $('#cards').innerHTML = list.map(item => `<a class="card ${item.state}" href="#skill/${item.id}">
    ${artwork(item)}<div class="card-body"><div class="meta"><span class="state ${item.state}">${displayState(item)}</span><span>${item.area}</span></div>
    <h3>${displayName(item)}</h3><p>${item.pain}</p><div class="card-foot"><span>${item.steps.join(' · ')}</span><b aria-hidden="true">↗</b></div></div></a>`).join('');
  $('#empty').hidden = !!list.length;
  $('#found').textContent = list.length+'개 도구';
  for (const btn of document.querySelectorAll('[data-filter]')) btn.setAttribute('aria-pressed',String(filter === btn.dataset.filter));
}
function resetFilters(state) {filter=state; category.value=''; query.value=''; cards();}
for (const btn of document.querySelectorAll('[data-filter]')) btn.addEventListener('click', () => {filter=btn.dataset.filter; cards();});
category.addEventListener('change',cards); query.addEventListener('input',cards);
$('#clear').addEventListener('click',()=>{resetFilters('all');query.focus();});
const names = {'doc-summary':'문서 요약','action-extract':'할 일 추출','issue-route':'담당 배정','issue-label':'라벨 지정','return-guide':'반품 안내','return-register':'반품 접수'};
const coverData = WHET_DEMO.baseline;
$('#cover-scores').innerHTML = [['변경 전',coverData.before],['변경 후',coverData.after]].map(([label,score]) =>
  `<div class="mini-score"><span>${label}</span><span class="mini-bars" aria-hidden="true">${Array.from({length:coverData.total},(_,i)=>i<score?'<i class="on"></i>':'<i></i>').join('')}</span><b>${score}/${coverData.total}</b></div>`
).join('') + `<div class="mini-conclusion">새 오답 ${coverData.regressed}건 <strong>변경 보류</strong></div>`;
function csv() {
  details.insertAdjacentHTML('beforeend',`<section class="tool"><h2>내 CSV 점검하기</h2><p>이 페이지 안에서만 파일을 읽습니다. 첫 줄은 열 이름이며 UTF-8 CSV, 128 KiB·데이터 1,000행까지 지원합니다.</p><label class="input-title" for="csv-input">CSV 내용</label><textarea id="csv-input" rows="6" spellcheck="false"></textarea>
  <div class="actions"><button class="primary" id="inspect">셀 점검</button><label class="secondary file-label">파일 열기<input id="file" type="file" accept=".csv,text/csv"></label><button class="text-button" id="sample">예시 넣기</button></div><div id="result" role="status"></div></section>`);
  const input=$('#csv-input'), out=$('#result'), file=$('#file'); let stamp=0;
  function run(){
    try {
      const {count,warnings}=inspectCsv(input.value);
      out.innerHTML=`<h3>데이터 ${count}행 · 주의할 셀 ${warnings.length}개</h3>`+
      (warnings.length?`<p>값을 그대로 보존하려면 가져오기 단계에서 해당 열의 형식을 텍스트로 지정하세요. 아래 값은 원본에 적힌 그대로입니다.</p><div class="tablewrap"><table><thead><tr><th>시작 줄 · 열</th><th>원본 값</th><th>확인할 점</th></tr></thead><tbody>${warnings.slice(0,100).map(w=>`<tr><td>${w.line}줄 · ${w.column}열 ${esc(w.header)}</td><td><code>${esc(w.value)}</code></td><td>${w.risks.join(' · ')}</td></tr>`).join('')}</tbody></table></div>${warnings.length>100?'<p>처음 100개만 표시합니다.</p>':''}`:'<p>앞자리 0, 16자리 이상 정수, 지수 표기 모양에 해당하는 셀이 없습니다.</p>');
    } catch(err){out.replaceChildren();out.textContent=err.message;}
  }
  function example(){stamp++;file.value='';input.value=CSV_SAMPLE;run();}
  input.oninput=()=>{stamp++;out.textContent='내용이 바뀌었습니다. 다시 점검해 주세요.';};
  file.onchange=async()=>{const f=file.files[0];if(!f)return;const ticket=++stamp;out.textContent='';input.value='';
    try {if(f.size>CSV_LIMIT)throw Error('128 KiB 이하의 파일을 선택해 주세요.');
      const value=new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer());
      if(ticket!==stamp)return;input.value=value;run();
    }catch(err){if(ticket===stamp)out.textContent=err instanceof TypeError?'UTF-8로 저장한 CSV를 열어 주세요.':err.message;}
  };
  $('#sample').onclick=example;$('#inspect').onclick=run;example();
}
showWhetGuide($('#home-guide'));
function navigate(focus=false) {
  if (/^#skill\/(?:ganum|hunchrun)(?:\/|$)/.test(location.hash)) {
    location.replace('practice/index.html' + location.hash.replace('#skill/hunchrun', '#skill/ganum'));
    return;
  }
  if(location.hash === '#skill/weft' || location.hash.startsWith('#skill/weft/')) {
    location.replace(location.href.replace('#skill/weft', '#skill/anmok')); return;
  }
  const hash=location.hash.slice(1), id=hash.startsWith('skill/')?hash.slice(6).split('/')[0]:null;
  const section = hash.split('/')[2];
  const item=CATALOG.find(entry=>entry.id===id);
  details.querySelector('.result-reader')?.dispose();
  $('#gallery').hidden=!!id; details.hidden=!id; details.replaceChildren();
  document.title=(item?item.name+' · ':'')+'스킬 서랍 · Royce 작업실';
  if(id) {
    details.innerHTML='<a class="return" href="#library">← 도구 컬렉션</a>';
    if(item){
      details.insertAdjacentHTML('beforeend',`<div class="detail-head"><div class="meta"><span class="state ${item.state}">${displayState(item)}</span> ${item.area}</div><h1>${displayName(item)}</h1><p>${item.lead}</p></div>`);
      if(id==='anmok') {
        details.insertAdjacentHTML('beforeend', `<section class="tool"><h2>물결서점 낭독회</h2>
          <p><a class="primary" href="anmok-before-after.html">서점 화면 전후 보기</a></p>
          <p><a href="anmok-before-after.html#local">내 화면 다듬기 · 로컬 호출 예</a> · <a href="anmok.zip?v=9ddd61496800" download>안목 설치 ZIP 받기</a></p></section>`);
      } else if(id==='whet'){
        details.insertAdjacentHTML('beforeend','<nav aria-label="Whet 둘러보기" class="lab-nav"><a href="#skill/whet/start">처음 시작</a><a href="#skill/whet/open">내 결과 열기</a><a href="#skill/whet/demo">비교 데모</a><a href="#skill/whet/guide">전체 기능 안내</a></nav>');
        if (section === 'open') mountResultReader(details);
        else if(section === 'start') mountWhetStart(details);
        else {mountWhetLab(details, section); showWhetGuide(details, section);}
      } else if(id==='ganum')mountPracticeLab(details); else if(id==='csv')csv(); else details.insertAdjacentHTML('beforeend',`<section class="tool"><h2>${item.pain}</h2><dl class="facts"><dt>준비할 입력</dt><dd>${item.input}</dd><dt>기획한 결과물</dt><dd>${item.output}</dd></dl><ol class="steps">${item.steps.map(s=>'<li>'+s+'</li>').join('')}</ol>${item.trial ? `<p class="idea-test"><strong>첫 검증 예제</strong> ${item.trial}</p>` : ''}${item.source ? `<a class="ref" href="${item.source[1]}" target="_blank" rel="noopener noreferrer">${item.source[0]} ↗</a>` : ''}</section>`);
    }else details.insertAdjacentHTML('beforeend','<h1>이 도구를 찾을 수 없습니다.</h1>');
    const practiceGuide = id === 'ganum' && (section === 'method' ? details.querySelector('.how-guide') :
      section === 'exam' ? details.querySelector('.lab-foot .command-box') : null);
    if (practiceGuide) practiceGuide.open = true;
    const jump = practiceGuide ? practiceGuide.querySelector('summary') : id === 'whet' && item && ((section === 'guide' || whetTopics.some(topic=>topic.id===section)) ? details.querySelector('.cap-title h2') :
      section === 'open' ? details.querySelector('.result-reader h2') : ['returns','demo'].includes(section) ? details.querySelector('#whet-title') : null);
    if (jump) jump.scrollIntoView({block:'start'}); else window.scrollTo(0,0);
    if(focus){const h=jump || details.querySelector('h1');h.tabIndex=-1;h.focus({preventScroll:true});}
  } else {
    const practice = practiceState || loadPractice();
    $('#cover-progress').textContent = `이 탭에서 제출한 첫 답 ${practice.answers.length} / ${totalPractice}`;
    $('#practice-cta').textContent = practice.index === totalPractice ? '내 연습 복습하기' : practice.answers.length ? '연습 이어가기' : '첫 예측 해보기';
    if(hash==='ideas'||hash==='catalog'||hash==='home')resetFilters(hash==='ideas'?'idea':'all'); else cards();
    if(['catalog','ideas','library'].includes(hash)){$('#library').scrollIntoView();if(focus){$('#library-title').tabIndex=-1;$('#library-title').focus({preventScroll:true});}}
    else if(hash!=='main')window.scrollTo(0,0);
  }
}
window.addEventListener('hashchange',()=>navigate(true));
document.addEventListener('click',event=>{
  if(event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  const link=event.target.closest('a[href^="#"]');
  if(link?.getAttribute('href') === '#main') { event.preventDefault(); $('#main').focus({preventScroll:false}); return; }
  if(link && link.hash===location.hash && !event.ctrlKey && !event.metaKey){event.preventDefault();navigate(true);}
});
navigate();
