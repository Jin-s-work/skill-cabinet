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
  const origin=imported?'사용자 제공 · 로컬 원장 미확인 · 파일의 출처 표기 '+(value.source==='synthetic'?'합성':'제공 기록'):'공개 합성 예제';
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
    <p>${o.reasons.length?o.reasons.map(esc).join(' · '):imported?'파일에는 비교 기준을 통과했다고 기재돼 있습니다. 로컬 원장은 미확인입니다.':'공식 비교 기준을 통과했습니다.'}</p></div>
    <p class="result-condition">측정 조건 · ${esc(warning)}</p>
    <div class="reading-columns"><section><h4>공식 판정 · 전체 ${o.total}건</h4><div class="reading-score">${score(o.before,o.total)} → ${score(o.after,o.total)}</div>
    <p>이번 변경 전후를 전체 사례로 채점합니다.</p><p>새 오답 ${o.regressed}건 · 금지 선택 ${o.forbidden}건</p>${notes(alerts)}</section>
    <section><h4>공통 점수${c?' · '+c.total+'건':''}</h4><div class="reading-score">${c && c.total ? '이번 '+score(c.current,c.total)+' · 최초 '+score(c.original,c.total) : c?'비교 불가':'미산정'}</div>
    <p>${c?'같은 요청에서 변경 후 선택을 이번·최초 정답표로 다시 채점합니다.':'최초 기록을 확인할 근거가 부족합니다.'}</p>${notes(omissions)}</section></div>`;
}

async function classifyWhetResult(value,bytes=new TextEncoder().encode(JSON.stringify(value)).length) {
  const kind=WhetImport.kind(value);
  if(!Number.isSafeInteger(bytes)||bytes>WhetImport.limits[kind])throw Error('형식별 파일 크기 한도 초과');
  if(kind==='workshop')return {kind,value:readResult(value)};
  if(kind==='decision'){await WhetImport.verify(value,true);return {kind,value};}
  // A local allowlist is generated from exact public exports, never upload paths.
  const digest=await WhetImport.hash(value), match=(globalThis.WHET_PUBLIC_REPORTS||{})[digest];
  return {kind,value,report:match && /^whet\/(neighbor-harm|both-improve|zero-related|config-mismatch)\/index\.html$/.test(match)?match:null};
}
function mountResultReader(root) {
  const section=document.createElement('section');section.className='result-reader';
  section.innerHTML=`<h2 tabindex="-1">이미 결과 파일이 있음</h2><p>파일명 대신 내용을 확인합니다. 프로젝트 요약/공개 발췌 256 KiB, 전체 결정 export 20 MiB 이하 UTF-8 JSON을 이 탭의 메모리에서 읽습니다. 서버·모델 호출은 없습니다.</p>
    <div class="reader-controls"><button type="button" class="reader-open">결과 파일 선택</button><input type="file" accept=".json,application/json" hidden aria-label="작업실 결과 JSON">
    <button type="button" class="reader-reset">합성 예제로 돌아가기</button></div><p class="reader-status" role="status" tabindex="-1"></p>
    <div class="reader-card"></div><details class="reader-help"><summary>지원 형식과 로컬 재생성</summary>
    <ul><li>whet.workshop.v1: 기존 공식 판정·공통 점수 판독기.</li><li>whet.dashboard.v3 + whet.decision.v1 완전한 export: 실제 결정 판독기의 읽기 전용 참고 보기. 로컬 원장·승인·재채점 권한은 확인되지 않습니다.</li><li>공개 근거 발췌: schema/source/target/decision/metrics/cases/candidate/configuration/fingerprints의 구 9키 또는 현재 공개 계약. 정확히 같은 자료가 번들에 있는 경우에만 해당 보고서를 연결합니다.</li></ul>
    <p>공개 발췌의 원장을 이 브라우저에서 복원할 수는 없습니다. 원래 설치에 등록된 실험·DB와 동일 소스가 남아 있고 사용자가 직접 확인한 경로라면 다음 고정 명령으로 새 로컬 보고서를 만드세요. 파일 속 명령·경로를 복사해 실행하지 않습니다.</p><pre>python3 -B projects/whet/whet-skills improve decision --experiment ORIGINAL_EXPERIMENT --out NEW_REPORT_DIR</pre><p>ORIGINAL_EXPERIMENT와 NEW_REPORT_DIR는 원래 설치 안의 확인한 경로와 새 경로로 직접 바꾸세요. 원장/원본이 없거나 소스 지문이 다르면 CLI가 거절하며, 이 파일은 미검증 참고 자료로만 남습니다.</p><p>단순 compare stdout과 프로젝트 summary JSON은 다릅니다. 설치 위치·허용 경로가 맞는 전체 절차는 <a href="whet-start.html">처음 시작</a> 또는 내려받은 ZIP의 README를 따르세요.</p>
    <a href="./workshop-t4.json" download>T4 합성 JSON</a> · <a href="./workshop-t2.json" download>T2 대조 JSON</a></details>
    <a class="reader-next" href="#skill/ganum">Ganum에서 판정 설명 연습하기 →</a>`;
  root.append(section);
  const input=section.querySelector('input'),status=section.querySelector('.reader-status'),card=section.querySelector('.reader-card'),button=section.querySelector('.reader-open'),reset=section.querySelector('.reader-reset');
  let generation=0,port=null;const cancel=()=>{generation++;port?.close();port=null;input.value='';card.replaceChildren();};
  function sample(){cancel();button.textContent='결과 파일 선택';reset.hidden=true;status.textContent='공개 합성 예제';card.innerHTML=resultMarkup(readResult(WORKSHOP_EXAMPLE),false);}
  function pending(){cancel();reset.hidden=false;button.textContent='다른 파일 열기';status.textContent='파일 선택/확인 중…';}
  const hide=()=>{cancel();status.textContent='개인 자료를 지웠습니다. 다시 파일을 선택하세요.';};
  const show=e=>{if(e.persisted){hide();button.focus({preventScroll:true});}};
  section.dispose=()=>{hide();window.removeEventListener('pagehide',hide);window.removeEventListener('pageshow',show);};window.addEventListener('pagehide',hide);window.addEventListener('pageshow',show);
  button.onclick=()=>{pending();input.click();};reset.onclick=()=>{sample();button.focus();};
  input.oncancel=()=>{cancel();status.textContent='선택을 취소했습니다. 파일을 다시 선택하세요.';button.focus();};
  input.onchange=async()=>{
    const f=input.files?.[0];let claimed=null;pending();const ticket=generation;if(!f){status.textContent='파일을 다시 선택하세요.';return;}
    const current=()=>ticket===generation&&section.isConnected;
    try{
      if(!Number.isSafeInteger(f.size)||f.size<=0||f.size>WhetImport.limits.absolute)throw Error('비어 있지 않은 20 MiB 이하 JSON을 선택하세요.');
      const bytes=await f.arrayBuffer();if(!current())return;if(bytes.byteLength!==f.size||bytes.byteLength>WhetImport.limits.absolute)throw Error('파일 크기 또는 읽기 상태를 확인하세요.');
      const parsed=WhetImport.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));claimed=parsed?.input_contract==='whet.decision.v1'&&['HOLD','PROPOSAL','WAITING','INVALID'].includes(parsed?.decision?.verdict)?parsed.decision.verdict:null;const found=await classifyWhetResult(parsed,bytes.byteLength);if(!current())return;
      if(found.kind==='workshop'){card.innerHTML=resultMarkup(found.value,true);status.textContent='사용자 제공 자료 · 로컬 원장 미확인 · 프로젝트 요약을 열었습니다.';status.focus();return;}
      if(found.kind==='excerpt'){
        const h=document.createElement('h3');h.textContent='공개 근거 발췌 · 전체 export가 아닙니다.';card.append(h);const note=document.createElement('p');note.textContent='파일의 replay·승인·원장 권한을 보충하지 않습니다.';card.append(note);
        if(found.report){const a=document.createElement('a');a.href=found.report;a.textContent='내용이 정확히 같은 로컬 공개 보고서 열기';card.append(a);}else{const note=document.createElement('p');note.textContent='이 파일과 정확히 같은 로컬 보고서는 없습니다. 다른 예제로 연결하지 않습니다. 원래 설치에서 기록을 확인하고 공개 근거를 다시 생성하세요. 아래 처음 시작 절차는 새 합성 예제 전용이며 이 파일의 재채점이 아닙니다.';card.append(note);}status.textContent='공개 발췌로 식별 · 파일 자체는 로컬 재현 미확인';status.focus();return;
      }
      status.textContent='사용자 제공 · 로컬 원장 미확인 · 판단/승인/재채점 권한 없음';
      const frame=document.createElement('iframe');frame.title='사용자 제공 결정 자료 · 미검증 참고 보기';frame.src='whet-decision-reference.html';frame.setAttribute('sandbox','allow-scripts');frame.style.cssText='width:100%;height:850px;border:1px solid #b8c8c0';
      frame.onload=()=>{if(!current())return;const channel=new MessageChannel();port=channel.port1;port.onmessage=e=>{if(!current())return;if(e.data?.state==='error'){cancel();status.textContent='미확인 · 결정 차트 차단 · 새 완전한 export를 선택하세요.';}else if(e.data?.state==='ready'){status.textContent='사용자 제공 · 로컬 원장 미확인 · 결정 참고 보기를 열었습니다.';}status.focus();};frame.contentWindow.postMessage({type:'whet-reference'},'*',[channel.port2]);port.postMessage(found.value);};card.append(frame);
    }catch(_){if(!current())return;card.replaceChildren();status.textContent=(claimed?'미확인 · 원래 파일 판정 표기 '+claimed+' (로컬 원장 미확인) · 차트 차단. ':'')+'읽을 수 없는 결과입니다. UTF-8·형식별 한도(요약/발췌 256 KiB, 전체 20 MiB)·지원 버전·중복/누락/모순 여부를 확인하세요. 이전 결과는 지웠습니다.';status.focus();}
  };sample();
  // Only acknowledge the actual route. Nothing from the selected file enters history.
  try {
    const key = 'whet-return-focus-v1';
    const visit = JSON.parse(sessionStorage.getItem(key) || 'null');
    if (visit?.id === 'whet-open' && visit.target === location.href && !visit.arrived) {
      sessionStorage.setItem(key, JSON.stringify({...visit, arrived: true}));
    }
  } catch { /* Reading files also works with session storage disabled. */ }
}
function mountWhetStart(root){
 const section=document.createElement('section');section.className='whet-start';const action=globalThis.WHET_STARTER_UNPACKED===true?'<a class="starter-readme" href="../../../README.md">이미 내려받은 이 번들의 루트 README 열기</a>':'<a class="primary starter-download" href="whet-first-result.zip" download>명시적으로 합성 예제 ZIP 내려받기</a> · <a href="whet-first-result/README.md">복사할 전체 README</a>';section.innerHTML=`<h2 tabindex="-1">처음 시작</h2><p>영수증에서 금액 읽기와 경비 등록을 나눈 작은 합성 예제입니다. 조회만 허용한 요청과 두 답을 모두 허용한 요청을 비교합니다.</p><p>전후 선택은 고정합니다. 정답표의 허용 답 한 셀만 바꿔 새 오답이 정답 유지로 바뀌고 보류가 제안 가능으로 바뀝니다. 모델 개선이 아닌 규칙 변화입니다. 실제 사용자 자료를 채우거나 보내지 않습니다.</p><p>${action}</p><ol><li>ZIP을 새 빈 설치 폴더에 풉니다.</li><li>README의 설치 경로와 명령으로 빈 init을 만듭니다. init 자체는 비어 있습니다.</li><li>샘플 입력을 명시적으로 복사하고 기존 CLI로 compare → project export JSON.</li><li><a href="whet-open.html">이미 결과 파일이 있음</a>에서 만든 JSON을 고릅니다.</li></ol><p>CLI compare의 exit1은 보류, 제안 가능은 exit0입니다. export 종료0은 파일 생성 성공이며 판정 통과를 뜻하지 않습니다. 기존 파일과 카드는 덮어쓰지 않습니다.</p>`;root.append(section);
}
