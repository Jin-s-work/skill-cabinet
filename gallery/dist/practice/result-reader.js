'use strict';

const resultLimit = 256 * 1024;
const exclusionNotes = new Map([
  ['버전 동일·본문 변경','요청 버전은 같지만 본문이 달라졌습니다.'],
  ['버전 미기록·본문 변경','버전이 없는 두 요청의 본문이 달라졌습니다.'],
  ['요청 변경','최초 기록과 요청 버전이 다릅니다.'],
  ['요청 버전 확인 불가','한쪽에 요청 버전이 없습니다.'],
  ['요청 본문 확인 불가','같은 요청인지 확인할 본문 근거가 부족합니다.']
]);

function readResult(value) {
  function requireValue(ok, message) {
    if (!ok) throw new Error(message);
  }
  function shape(obj, fields) {
    requireValue(obj && typeof obj === 'object' && !Array.isArray(obj) &&
      Object.keys(obj).length === fields.length && fields.every(k=>Object.hasOwn(obj,k)), '필수 항목이 없거나 지원하지 않는 항목이 있습니다.');
  }
  function count(n, max=Number.MAX_SAFE_INTEGER) {
    requireValue(Number.isSafeInteger(n) && n>=0 && n<=max, '건수나 분모가 올바르지 않습니다.');
  }
  function checkRows(rows, max, fields, validate) {
    requireValue(Array.isArray(rows) && rows.length<=max, '사례 목록의 건수를 확인하세요.');
    const seen = new Set();
    for (const row of rows) {
      shape(row,fields);
      requireValue(typeof row.alias==='string' && /^[TC][1-9][0-9]{0,9}$/.test(row.alias) &&
        Number.isSafeInteger(row.round) && row.round>0,'사례 별칭 또는 회차가 올바르지 않습니다.');
      const key=row.alias+'/'+row.round;
      requireValue(!seen.has(key),'중복된 사례·회차가 있습니다.'); seen.add(key);
      validate(row);
    }
  }
  requireValue(value?.schema==='whet.workshop.v1','이 버전은 열 수 없습니다. Whet 작업실용 JSON v1을 선택하세요.');
  shape(value,['schema','source','official','common','measurement']);
  requireValue(['synthetic','provided'].includes(value.source),'기록 출처를 확인하세요.');
  const o=value.official, c=value.common, m=value.measurement;
  shape(o,['verdict','total','before','after','regressed','forbidden','reasons','cases']);
  count(o.total); requireValue(o.total>0,'공식 판정의 분모가 비어 있습니다.');
  for (const n of [o.before,o.after,o.regressed,o.forbidden]) count(n,o.total);
  count(o.regressed,o.before); count(o.after,o.total-o.regressed);
  const reasons=o.reasons;
  requireValue(Array.isArray(reasons) && reasons.every(r=>typeof r==='string' &&
    /^(새 오답|금지 선택|[1-9][0-9]*회차 (개선 없음|동률|고쳐짐보다 새 오답이 많음))$/.test(r)) &&
    new Set(reasons).size===reasons.length,'판정 이유 형식을 확인하세요.');
  requireValue(o.verdict===(reasons.length?'보류':'제안 가능') &&
    reasons.includes('새 오답')===(o.regressed>0) && reasons.includes('금지 선택')===(o.forbidden>0) &&
    (reasons.length || o.after>o.before),'공식 판정과 근거가 서로 맞지 않습니다.');
  checkRows(o.cases,o.total,['alias','round','regressed','forbidden'],r=>{
    requireValue(typeof r.regressed==='boolean' && typeof r.forbidden==='boolean' && (r.regressed||r.forbidden),'검토 사례의 이유가 없습니다.');
  });
  requireValue(o.cases.filter(r=>r.regressed).length===o.regressed && o.cases.filter(r=>r.forbidden).length===o.forbidden,'사례 목록과 공식 건수가 다릅니다.');
  if (c!==null) {
    shape(c,['total','current','original','excluded_current','excluded_root','differences']);
    count(c.total,o.total); count(c.current,c.total); count(c.original,c.total); count(c.excluded_root);
    requireValue(c.excluded_current===o.total-c.total && c.current<=o.after && o.after-c.current<=c.excluded_current,'공통 비교 분모나 정답 수가 맞지 않습니다.');
    checkRows(c.differences,Math.min(c.excluded_current,c.excluded_root),['alias','round','reason'],r=>{
      requireValue(exclusionNotes.has(r.reason),'알 수 없는 제외 이유입니다.');
    });
  }
  shape(m,['state','changed']);
  requireValue(['same','changed','unknown','first_change'].includes(m.state) && Array.isArray(m.changed) &&
    m.changed.every(k=>['model','version','settings'].includes(k)) && new Set(m.changed).size===m.changed.length &&
    (m.state==='changed')===(m.changed.length>0),'조건 변경 근거가 올바르지 않습니다.');
  return value;
}

function resultMarkup(value, imported) {
  const o=value.official, c=value.common, m=value.measurement;
  const origin=imported?'가져온 기록 · '+(value.source==='synthetic'?'합성 예제':'사용자 제공'):'공개 합성 예제';
  const warning={same:'이전 변경과 모델·버전·설정이 같습니다.',first_change:'첫 변경입니다. 이전 측정 조건은 없습니다.',
    unknown:'이전 측정 조건을 확인할 수 없습니다.',changed:'이전 변경 대비 '+m.changed.map(k=>({model:'모델',version:'버전',settings:'설정'})[k]).join('·')+' 변경. 점수 차이를 설명 수정의 효과로 단정할 수 없습니다.'}[m.state];
  const score=(n,d)=>'<b>'+n+'/'+d+'</b>';
  const who=r=>r.alias+(r.round===1?'':' ('+r.round+'회차)');
  const alerts=o.cases.map(r=>who(r)+' · '+[r.regressed?'새 오답':'',r.forbidden?'금지 선택':''].filter(Boolean).join(' · '));
  const omissions=c ? c.differences.map(r=>who(r)+' 제외 · '+exclusionNotes.get(r.reason)) : [];
  if (c && (c.excluded_current>c.differences.length || c.excluded_root>c.differences.length))
    omissions.push('한쪽에만 있는 사례·회차 제외 · 이번 '+(c.excluded_current-c.differences.length)+'건, 최초 '+(c.excluded_root-c.differences.length)+'건.');
  function notes(items) {
    return items.length ? '<ul>'+items.slice(0,3).map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul>'+
      (items.length>3?'<details><summary>나머지 '+(items.length-3)+'건 보기</summary><ul>'+items.slice(3).map(t=>'<li>'+esc(t)+'</li>').join('')+'</ul></details>':'') : '';
  }
  return `<div class="result-verdict"><div class="result-origin">${origin}</div><h3>${o.verdict==='보류'?'변경 보류':'변경 제안 가능'}</h3>
    <p>${o.reasons.length?o.reasons.map(esc).join(' · '):'공식 비교 기준을 통과했습니다.'}</p></div>
    <p class="result-condition">측정 조건 · ${esc(warning)}</p>
    <div class="reading-columns"><section><h4>공식 판정 · 전체 ${o.total}건</h4><div class="reading-score">${score(o.before,o.total)} → ${score(o.after,o.total)}</div>
    <p>이번 변경 전후를 전체 사례로 채점합니다.</p><p>새 오답 ${o.regressed}건 · 금지 선택 ${o.forbidden}건</p>${notes(alerts)}</section>
    <section><h4>공통 점수${c?' · '+c.total+'건':''}</h4><div class="reading-score">${c && c.total ? '이번 '+score(c.current,c.total)+' · 최초 '+score(c.original,c.total) : c?'비교 불가':'미산정'}</div>
    <p>${c?'같은 요청에서 변경 후 선택을 이번·최초 정답표로 다시 채점합니다.':'최초 기록을 확인할 근거가 부족합니다.'}</p>${notes(omissions)}</section></div>`;
}

function mountResultReader(root) {
  const section=document.createElement('section');
  section.className='result-reader';
  section.innerHTML=`<h2>내 결과 열기</h2><p>Whet CLI에서 내보낸 JSON을 골라 보류 이유와 공통 점수를 확인하세요. 파일은 이 탭의 메모리에서만 읽습니다.</p>
    <div class="reader-controls"><button type="button" class="reader-open">결과 파일 선택</button><input type="file" accept=".json,application/json" hidden aria-label="작업실 결과 JSON">
    <button type="button" class="reader-reset">합성 예제로 돌아가기</button></div><p class="reader-status" role="status"></p>
    <div class="reader-card"></div><details class="reader-help"><summary>CLI에서 결과를 내보내려면</summary>
    <p>작업실 JSON을 지원하는 Whet에서 실행하세요. TEAM과 CHANGE는 내 프로젝트 경로와 변경 ID로 바꾸세요.</p>
    <pre>./whet-skills project export --dir TEAM --change CHANGE --format json --out review.json</pre>
    <a href="./workshop-t4.json" download>T4 합성 JSON 내려받기</a> · <a href="./workshop-t2.json" download>T2 대조 JSON 내려받기</a></details>
    <a class="reader-next" href="#skill/hunchrun">HunchRun에서 판정 설명 연습하기 →</a>`;
  root.append(section);
  const input=section.querySelector('input'), status=section.querySelector('.reader-status'), card=section.querySelector('.reader-card');
  const button=section.querySelector('.reader-open'), reset=section.querySelector('.reader-reset');
  let generation=0;
  function sample() {
    generation++;input.value='';button.textContent='결과 파일 선택';reset.hidden=true;status.textContent='';
    card.innerHTML=resultMarkup(readResult(WORKSHOP_EXAMPLE),false);
  }
  sample();
  // Discard private content if a page is restored from the back/forward cache.
  window.addEventListener('pagehide',sample);
  section.dispose=()=>{generation++;window.removeEventListener('pagehide',sample);};
  button.onclick=()=>input.click();
  reset.onclick=()=>{sample();button.focus();status.textContent='공개 합성 예제로 돌아왔습니다.';};
  input.onchange=async()=>{
    const f=input.files[0];if (!f) return;
    const ticket=++generation;input.value='';card.replaceChildren();reset.hidden=false;button.textContent='다른 파일 열기';status.textContent='파일 확인 중…';
    try {
      if(f.size>resultLimit) throw Error('256 KiB 이하의 작업실 JSON을 선택하세요.');
      const bytes=await f.arrayBuffer();
      const value=readResult(JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes)));
      if(ticket!==generation || !section.isConnected)return;
      card.innerHTML=resultMarkup(value,true);status.textContent='파일을 열었습니다.';
    } catch(err) {
      if(ticket!==generation || !section.isConnected)return;
      status.textContent=err instanceof SyntaxError || err instanceof TypeError ? '읽을 수 없는 JSON입니다. 완전한 UTF-8 파일을 다시 선택하세요.' : err.message;
    }
  };
}
