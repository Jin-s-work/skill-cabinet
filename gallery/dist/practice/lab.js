'use strict';

const practiceTitles = ['사례 03', '사례 10', '10 변형'];
const predictions = ['정답 유지', '새 오답', '모름'];
const practiceKey = 'skill-cabinet.hunchrun.practice.v1';
const totalPractice = PUBLIC_PRACTICE.length;
const fields = items => items.map(key => names[key]).join(' · ');

function caseSheet(request, before, after, allowed) {
  return `${request ? `<blockquote>“${esc(request)}”</blockquote>` : ''}
    <dl class="case-sheet"><div><dt>허용 답</dt><dd>${fields(allowed)}</dd></div>
    <div><dt>이전 선택</dt><dd>${names[before]}</dd></div>
    <div><dt>이후 선택</dt><dd>${names[after]}</dd></div></dl>`;
}

function commandBox(title, context, command) {
  return `<details class="command-box"><summary>${title}</summary>
    <p>${context}</p><pre><code>${esc(command)}</code></pre></details>`;
}

function scoreBar(label, count, total, current) {
  return `<div class="score-line ${current ? 'latest' : ''}"><span>${label}</span>
    <strong>${count}<small> / ${total}</small></strong><span class="cells" aria-hidden="true">
    ${Array.from({length:total}, (_, i) => i < count ? '<i class="filled"></i>' : '<i></i>').join('')}</span></div>`;
}

function mountWhetLab(root, initialDataset) {
  const datasets = {
    meetings:{runs:WHET_DEMO, ids:['10','03']}, issues:{runs:ISSUE_DEMO,ids:['T4','T3','T2','T1']},
    returns:{runs:RETURNS_DEMO,ids:['R4','R3','R2','R1']}
  };
  let scenario = 'baseline', dataset = initialDataset === 'returns' ? 'returns' : 'meetings', example = '';
  root.insertAdjacentHTML('beforeend', `<details class="how-guide"><summary>언제 쓰고 무엇을 준비하나요?</summary>
    <ol class="guide-steps"><li><b>기준 정하기</b>요청마다 허용할 스킬과 금지할 스킬을 적습니다.</li>
    <li><b>선택 대조하기</b>같은 요청을 같은 모델·설정에서 실행한 두 기록을 맞춥니다.</li>
    <li><b>변경 검토하기</b>고친 오답과 새 오답을 확인하고 문제가 생긴 요청부터 살펴봅니다.</li></ol>
    <p>스킬 설명 수정이나 라우팅 규칙 변경을 리뷰할 때 쓸 수 있어요. 웹에서는 고정된 합성 기록을 탐색하고, 내 팀의 기록은 아래 입력 예제로 로컬에서 비교합니다.</p></details>
    <section class="bench" aria-labelledby="whet-title">
    <div class="bench-cap"><span class="pilot-dot"></span> Whet <span>합성 실행 기록</span></div>
    <div class="bench-header"><h2 id="whet-title">어떤 요청이 새로 틀렸을까요?</h2>
    <p>업무와 변경안을 고르면 전체 판정이 바뀝니다. 아래 사례에서 그 이유를 확인하세요.</p>
    <div class="lab-picker"><b id="dataset-label">비교할 업무</b><div class="switch" id="dataset" role="group" aria-labelledby="dataset-label"><button data-dataset="meetings">회의 도구 · 12건</button><button data-dataset="issues">이슈 분류 · 4건</button><button data-dataset="returns">반품 상담 · 4건</button></div></div>
    <div class="switch" id="scenarios" role="group" aria-label="변경안"><button data-s="baseline">기본 변경</button><button data-s="improved">개선 변경</button></div></div>
    <div id="verdict" aria-live="polite"></div></section>
    <section class="worksheet"><div class="sheet-heading"><h2>한 요청을 따라가 보기</h2>
    <div class="switch" id="examples" role="group" aria-label="대표 사례"></div></div>
    <div id="example" aria-live="polite"></div></section>
    <div class="lab-foot"><div class="kit"><a id="kit-download" href="./whet-example.zip?v=returns1" download>이슈 분류 입력 예제 내려받기 (.zip)</a>
      <p>스킬 2개, 허용 답 4건, 전후 선택 기록과 실행 안내가 들어 있어요. Whet의 compare 명령이 있는 프로젝트에 압축을 풀어 사용하세요.</p></div>
    ${commandBox('내 기록으로 비교하기', 'Whet 프로젝트 폴더에 예제를 푼 뒤 실행하세요. 이후 사례와 선택 기록을 내 데이터로 교체할 수 있어요.',
    './whet-skills compare --skills whet-example/skills --cases whet-example/cases.jsonl --before whet-example/before.json --after whet-example/after.json')}
    ${commandBox('회의 도구 데모 재현하기', 'Whet 프로젝트 폴더에서 실행하세요. 첫 명령의 종료코드 1은 변경 보류, 두 번째의 0은 통과입니다.',
    './whet-skills demo\n./whet-skills demo --scenario improved')}
    <a href="#skill/ganum">Ganum에서 내 판정 연습하기 →</a></div>`);
  function render() {
    const data = datasets[dataset].runs[scenario];
    const ex = data.examples.find(row => row.id === example);
    const folder = dataset === 'returns' ? 'whet-returns' : 'whet-example';
    const kit = $('#kit-download');
    kit.href = './'+folder+'.zip?v=returns1';
    kit.textContent = (dataset === 'returns' ? '반품 상담' : '이슈 분류')+' 입력 예제 내려받기 (.zip)';
    root.querySelector('.lab-foot .command-box code').textContent =
      './whet-skills compare --skills '+folder+'/skills --cases '+folder+'/cases.jsonl --before '+folder+'/before.json --after '+folder+'/after.json';
    for (const button of root.querySelectorAll('[data-dataset]')) button.setAttribute('aria-pressed', String(button.dataset.dataset === dataset));
    for (const button of root.querySelectorAll('[data-s]')) button.setAttribute('aria-pressed', String(button.dataset.s === scenario));
    for (const button of root.querySelectorAll('[data-id]')) button.setAttribute('aria-pressed', String(button.dataset.id === example));
    const difference = data.after - data.before;
    $('#verdict').innerHTML = `<div class="measure-grid"><div class="score-panel"><h3>같은 ${data.total}건의 정답 수</h3>
      ${scoreBar('변경 전',data.before,data.total,false)}${scoreBar('변경 후',data.after,data.total,true)}</div>
      <div class="decision ${data.exit ? 'hold' : 'pass'}"><span>변경 판정 · exit ${data.exit}</span>
      <strong>${data.exit ? '보류' : '통과'}</strong><p>고친 오답 <b>${data.fixed}건</b> · 새 오답 <b>${data.regressed}건</b>${dataset === 'returns' ? ` · 금지 선택 <b>${data.forbidden}건</b>` : ''}</p></div></div>
      <p class="readout">정답이 ${difference}건 늘었어요. ${data.exit ? '그 과정에서 원래 맞던 요청을 새로 틀려 이 변경을 보류해요.' : '원래 맞던 요청도 모두 유지해 이 변경은 통과해요.'}</p>`;
    $('#example').innerHTML = caseSheet(ex.text,ex.before,ex.after,ex.allowed) +
      `<p class="receipt"><strong>${ex.category}</strong> ${ex.allowed.includes(ex.before) ? '이전 선택은 허용됐고, ' : '이전 선택은 허용 목록 밖이었고, '}${ex.allowed.includes(ex.after) ? '이후 선택은 허용됐어요.' : '이후 선택은 허용 목록 밖이에요.'}${ex.forbidden ? ' 이 요청에서 명시적으로 금지한 선택이에요.' : ''}</p>`;
  }
  function setExamples() {
    const ids = datasets[dataset].ids;
    example = ids[0];
    $('#examples').innerHTML = ids.map(id => `<button data-id="${id}">사례 ${id}</button>`).join('');
  }
  $('#dataset').onclick = event => {
    if (event.target.dataset.dataset) {dataset = event.target.dataset.dataset; setExamples(); render();}
  };
  setExamples();
  $('#scenarios').onclick = event => {if(event.target.dataset.s){scenario = event.target.dataset.s;render();}};
  $('#examples').onclick = event => {if(event.target.dataset.id){example = event.target.dataset.id;render();}};
  render();
}

function validRecord(record) {
  return record && predictions.includes(record.prediction) && typeof record.reason === 'string' &&
    record.reason.trim().length > 0 && record.reason.length <= 1000;
}
function freshPractice() { return {index:0, answers:[]}; }
function loadPractice() {
  try {
    const value = JSON.parse(sessionStorage.getItem(practiceKey));
    if (value && Array.isArray(value.answers)) {
      // Preserve the contiguous valid prefix without shifting positional case IDs.
      // Keep all unknown/help fields, and leave the original storage untouched here.
      const answers=[];
      for(const answer of value.answers.slice(0,totalPractice)) {
        if(!validRecord(answer)) break;
        answers.push(answer);
      }
      const originalCount=value.answers.length;
      if(answers.length!==originalCount) {value.recoveryOriginal ||= JSON.parse(JSON.stringify(value)); value.recoveryNotice='불완전한 기록에서 유효한 첫 답까지만 복원했어요. 원래 저장 기록도 별도로 보존했어요.';}
      value.answers=answers;
      value.index=Number.isInteger(value.index) && value.index>=Math.max(0,answers.length-1) && value.index<=answers.length
        ? value.index : answers.length;
      for (const answer of answers) {
        if (answer.review) {
          try {checkRubric(answer.review, answer);}
          catch {delete answer.review;}
        }
      }
      return value;
    }
  } catch { /* A tab with storage disabled can still practice in memory. */ }
  return freshPractice();
}
function practicePairs(state) {
  const pairs=[];
  for(let j=0;j<PUBLIC_PRACTICE.length;j++) for(let i=0;i<j;i++) {
    const a=PUBLIC_PRACTICE[i], b=PUBLIC_PRACTICE[j];
    if(a.request===b.request && a.before===b.before && a.after===b.after &&
       (a.allowed.some(id=>!b.allowed.includes(id)) || b.allowed.some(id=>!a.allowed.includes(id))) &&
       validRecord(state.answers[i]) && validRecord(state.answers[j])) pairs.push([i,j]);
  }
  return pairs;
}
function pairComparison(state) {
  return practicePairs(state).map(([i,j])=>{
    const a=PUBLIC_PRACTICE[i],b=PUBLIC_PRACTICE[j];
    const added=b.allowed.filter(id=>!a.allowed.includes(id));
    const removed=a.allowed.filter(id=>!b.allowed.includes(id));
    return `<section class="condition-comparison" aria-labelledby="comparison-heading-${j}">
      <h2 id="comparison-heading-${j}" data-comparison-heading tabindex="-1">조건 비교 · ${esc(conditionChanges(a,b))}</h2>
      <p><strong>같은 선택: ${esc(names[a.before])} → ${esc(names[a.after])}</strong></p>
      <p>추가 허용 답: ${esc(fields(added)) || '없음'}${removed.length?' · 제외: '+esc(fields(removed)):''}</p>
      <p><strong>실제 판정 · ${esc(practiceTitles[i])}: ${esc(a.category)} → ${esc(practiceTitles[j])}: ${esc(b.category)}</strong></p>
      <p>내 두 첫 답을 비교해요. 예측 일치와 설명의 근거 충족은 따로 확인합니다.</p>
      <details><summary>두 첫 예측·이유와 전후 근거 확인</summary><div class="pair-columns">${[i,j].map(k=>`<article><h3>${esc(practiceTitles[k])} · 내 첫 예측 ${esc(state.answers[k].prediction)}</h3><p class="pair-first-reason">${esc(state.answers[k].reason)}</p>${evidencePanel(PUBLIC_PRACTICE[k],state.answers[k],k)}</article>`).join('')}</div></details></section>`;
  }).join('');
}
let practiceState;
let practiceMountVersion=0;
function mountPracticeLab(root, {freshShipping=false} = {}) {
  const shell=root.innerHTML;
  const state = practiceState ||= loadPractice();
  const mountVersion=++practiceMountVersion;
  let renderEpoch=0, reviewIndex=null;
  let storageAvailable = true;
  function save() {
    try { sessionStorage.setItem(practiceKey,JSON.stringify(state)); }
    catch { storageAvailable = false; }
  }
  root.insertAdjacentHTML('beforeend', `
    <section class="bench practice" aria-labelledby="practice-heading">
    <div class="bench-cap"><strong lang="en">Ganum</strong><span>공개 연습</span></div>
    <div id="practice-panel"></div></section><details class="how-guide"><summary>혼자 연습할 때와 에이전트와 진행할 때</summary>
    <ol class="guide-steps"><li><b>요청 읽기</b>허용된 답과 변경 전후에 고른 스킬을 확인해요.</li><li><b>첫 판단 남기기</b>예측과 이유를 한 문장으로 써요. 헷갈린 지점도 답이 됩니다.</li><li><b>근거 복습하기</b>판정과 내 첫 설명을 대조해요. 마지막에 세 답을 다시 펼칠 수 있어요.</li></ol>
    <p>웹에서는 03번·10번·허용 답을 바꾼 10번을 순서대로 풉니다. 첫 이유를 보존해 같은 탭에서 이어 풀고 완료 화면에서 다시 읽을 수 있어요. 각 문제는 첫 이유에서 이전과 이후 선택이 각각 허용되는지 설명했는지 이 브라우저에서 바로 확인해요. 규칙이 읽기 어려운 표현은 ‘뜻 확인 필요’로 표시해요. 첫 예측의 일치와 이유의 근거 충족은 별개로 표시해요. Ganum이 설치된 Hermes에서는 힌트·사전 열람과 첫 제출을 따로 기록하고, 처음 보는 시험 한 건에서 예측과 전후 근거를 평가합니다. 힌트를 본 기록과 무도움 첫 답을 구분하고 연습은 미뤄 둔 문제로 돌아오거나 일시정지 후 같은 단계에서 이어갈 수 있어요.</p></details><div class="lab-foot">
    ${commandBox('Hermes에서 독립시험까지 이어가기', 'Ganum과 Whet이 준비된 Hermes 프로필에서 아래 내용을 보내세요. 웹 연습과 Hermes 개인 세션은 별도로 진행됩니다.',
    '/ganum\n내 기존 연습을 재개해 줘. 해설을 본 사례는 사전 열람으로 표시하고, 매번 내 예측과 이유를 기다려 줘. 연습 뒤에는 처음 보는 사례 한 건으로 확인해 줘.')}
    <a href="#skill/whet">Whet의 전체 변경 판정 보기 →</a></div>`);
  const panel = $('#practice-panel');
  function render(moveFocus = false) {
    const epoch=++renderEpoch;
    const active=()=>epoch===renderEpoch && mountVersion===practiceMountVersion;
    const index = reviewIndex ?? state.index, done = index === totalPractice, count = state.answers.length;
    const steps = practiceTitles.map((name, i) => `<li class="${i < count ? 'complete' : ''}" ${i === index ? 'aria-current="step"' : ''}>
      <span>${i < count ? '✓' : String(i+1).padStart(2,'0')}</span>${name}<small>${i === index ? '현재' : i < count ? '완료' : '대기'}</small></li>`).join('');
    const stepper = `<div class="practice-meta"><b>연습 진행</b><span>첫 답 제출 <strong>${count} / ${totalPractice}</strong></span></div>
      <ol class="progress-rail" aria-label="공개 연습 진행">${steps}</ol>`;
    if (done) {
      const matches = state.answers.filter((answer,i) => answer.prediction === PUBLIC_PRACTICE[i].category).length;
      panel.innerHTML = pairComparison(state) + stepper + `<div class="completion"><h2 id="practice-heading" tabindex="-1">공개 연습을 마쳤어요.</h2>
        <p>첫 예측 일치 <b>${matches} / ${totalPractice}</b></p>
        <p>자신의 설명에서 이전·이후 선택이 각각 허용되는지와 그 이유를 짚어 보세요. 처음 보는 사례와 설명 평가는 Hermes의 독립시험에서 확인할 수 있어요.</p>
        <ul>${state.answers.map((a,i)=>`<li><details><summary>${practiceTitles[i]} · 내 예측 ${a.prediction} · 실제 ${PUBLIC_PRACTICE[i].category}</summary>
        <p><strong>내가 처음 쓴 이유</strong></p><div class="recap-text">${esc(a.reason)}</div>
        ${caseSheet(PUBLIC_PRACTICE[i].request,PUBLIC_PRACTICE[i].before,PUBLIC_PRACTICE[i].after,PUBLIC_PRACTICE[i].allowed)}${evidencePanel(PUBLIC_PRACTICE[i],a,i)}${revisionPanel(PUBLIC_PRACTICE[i],a,i)}<button data-practice-reopen="${i}">해당 문제와 내 원문 다시 열기</button></details></li>`).join('')}</ul>
        <p>기본 새 연습은 기본 기록의 원문·재작성·리뷰·복구본까지 초기화해요. 배송 기록은 유지해요.</p><button class="secondary" id="restart">기본 새 연습 시작</button></div>`;
      $('#restart').onclick = () => {
        if(!active() || state.index!==index || state.answers.length!==totalPractice) return;
        for(const key of Object.keys(state))delete state[key];
        Object.assign(state,freshPractice());
        save();render(true);
      };
    } else {
      const c = PUBLIC_PRACTICE[index], answer = state.answers[index];
      panel.innerHTML = pairComparison(state) + stepper + `<div class="question"><div class="case-brief"><h2 id="practice-heading" tabindex="-1">${practiceTitles[index]} · 어떤 판정을 내릴까요?</h2>
        ${caseSheet(c.request,c.before,c.after,c.allowed)}</div>
        ${answer ? '<div id="feedback"></div>' : `<form id="prediction-form">
        <fieldset><legend>내 예측</legend><div class="choices">${predictions.map(p=>`<label><input type="radio" name="prediction" value="${p}" required><span>${p}</span></label>`).join('')}</div></fieldset>
        <label class="reason-title" for="reason">이유 한 문장</label><textarea id="reason" rows="2" maxlength="1000" required placeholder="이전과 이후 선택을 허용 답과 비교해 보세요."></textarea>
        <p class="privacy">제출하면 이 브라우저의 규칙으로 첫 이유의 전후 근거를 확인해요. 저장이 가능하면 같은 탭에서 이어 볼 수 있어요.</p><button class="primary" type="submit">내 예측 제출하고 판정 보기</button></form>`}</div>`;
      if (answer) {
        const same = answer.prediction === c.category;
        $('#feedback').innerHTML = `<div class="feedback"><span>첫 제출 · ${same ? '예측 일치' : answer.prediction === '모름' ? '모름으로 제출' : '예측과 다름'}</span>
          <h3>실제 판정은 ${c.category}예요.</h3><p>이전의 ${names[c.before]}은 허용 답에 들어 있어요. 이후의 ${names[c.after]}${c.allowed.includes(c.after) ? '도 허용돼요.' : '은 허용 목록에 없어요.'}</p>
          <dl><dt>내 첫 예측</dt><dd>${answer.prediction}</dd><dt>내가 쓴 이유</dt><dd class="first-reason">${esc(answer.reason)}</dd></dl>
          </div>${evidencePanel(c,answer,index)}${revisionPanel(c,answer,index)}
          <button class="primary" id="next-case">${reviewIndex!==null ? '복습 목록으로' : index + 1 === totalPractice ? '연습 결과 보기' : '다음 연습으로'} →</button>`;
        $('#next-case').onclick = () => {if(reviewIndex!==null){if(!active())return;reviewIndex=null;render(true);return;}if(!active() || state.index!==index || state.answers[index]!==answer) return; state.index=index+1;save();render(true);};
      } else {
        const form = $('#prediction-form'), reason = $('#reason');
        reason.oninput = () => reason.setCustomValidity('');
        form.onsubmit = event => {
          event.preventDefault();
          if(!active() || state.index!==index || state.answers[index] || state.answers.length!==index) return;
          const submission = {prediction: new FormData(form).get('prediction'), reason:reason.value};
          if (!validRecord(submission)) {reason.setCustomValidity('이유를 한 문장 적어 주세요.');reason.reportValidity();return;}
          if (state.answers[index]) return;
          const formData = new FormData(form);
          submission.relations = {before:formData.get('relation-before'), after:formData.get('relation-after')};
          state.answers.push(submission);clearPracticeEraseNotice();save();render(true);
        };
      }
    }
    if(state.recoveryNotice) panel.insertAdjacentHTML('beforeend','<p role="status">'+esc(state.recoveryNotice)+'</p>');
    for(const button of panel.querySelectorAll('[data-practice-reopen]')) button.onclick=()=>{
      if(!active())return;reviewIndex=Number(button.dataset.practiceReopen);render(true);
    };
    bindEvidence(panel,state,save,active);
    bindRevisions(panel,state,save,active);
    if (!storageAvailable) panel.insertAdjacentHTML('beforeend','<p>현재 변경을 저장하지 못했어요. 새 문서로 새로고침하면 이전 저장 기록이 복원될 수 있어요. 필요한 원문은 새로고침 전에 따로 복사해 주세요.</p>');
    if (moveFocus) {
      const target = panel.querySelector('[data-comparison-heading]') || panel.querySelector('.feedback h3') || $('#practice-heading');
      focusPracticeResult(target);
    }
  }
  render();
  const clearShippingMemory=mountShippingPractice(root, freshShipping);
  root.insertAdjacentHTML('beforeend', `<section class="practice-privacy"><h2>이 탭의 연습 기록 관리</h2>
    <p>첫 원문·재작성·도움·평가·손상 복구본은 정상 학습 중 보존해요. 탭 복원 시 기록이 남을 수 있으며 탭 종료로 영구 삭제를 보장하지 않아요.</p>
    <p>전체 삭제는 이 탭의 기본·배송 연습과 내 사례를 지워요. 다른 앱의 기록, localStorage, 서버나 외부 Hermes에 직접 복사한 기록의 삭제를 보장하지 않아요. 기본 연습의 Hermes 검토는 사용자가 직접 전달하는 흐름이에요.</p>
    <button type="button" id="erase-tab-practice">이 탭의 연습 기록 모두 지우기</button><p role="status" id="erase-practice-status" tabindex="-1"></p><button type="button" id="practice-after-erase" hidden>새 첫 예측으로 이동</button></section>`);
  $('#erase-practice-status').textContent=practiceEraseWarning();
  $('#practice-after-erase').onclick=()=>{if(mountVersion!==practiceMountVersion)return;focusPracticeResult($('#practice-heading'));};
  $('#erase-tab-practice').onclick=()=>{
    if(mountVersion!==practiceMountVersion || !confirm('이 탭의 기본·배송 연습, 내 사례와 첫 답, 재작성·도움·평가·복구본을 모두 지울까요?'))return;
    const failures=[];
    for(const [key,label] of [[practiceKey,'기본'],[shippingKey,'배송']]) {
      try {sessionStorage.removeItem(key);} catch {failures.push(label);}
    }
    savePersonal(null);
    if (personalStorageWarning) failures.push('내 사례');
    practiceEraseFailures=failures;
    // Clear memory regardless of storage access and never reload failed removals.
    clearShippingMemory();
    for(const key of Object.keys(state))delete state[key];
    Object.assign(state,freshPractice());practiceState=state;
    root.innerHTML=shell;mountPracticeLab(root,{freshShipping:true});
    const status=$('#erase-practice-status');
    status.textContent=failures.length
      ? practiceEraseWarning()
      : '이 탭의 기본·배송 연습 기록과 내 사례를 지웠어요.';
    $('#practice-after-erase').hidden=false;
    focusPracticeResult(status);
  };
}

// Only failed key labels are retained here; no answer or recovery text copies.
let practiceEraseFailures=[];
function practiceEraseWarning() {
  return practiceEraseFailures.length
    ? '주의: 저장소의 '+practiceEraseFailures.join('·')+' 기록은 삭제하지 못했어요. 새 문서로 새로고침하면 이전 저장 기록이 복원될 수 있어요. 브라우저 저장 설정을 확인하세요.'
    : '';
}
function clearPracticeEraseNotice() {
  const status=$('#erase-practice-status'), button=$('#practice-after-erase');
  if(status)status.textContent=practiceEraseWarning();
  if(button)button.hidden=true;
}
let shippingState;
const shippingKey = 'skill-cabinet.hunchrun.shipping.v1';
function conditionChanges(a,b) {
  const changes=[];
  if(a.request!==b.request) changes.push('요청');
  if(a.allowed.length!==b.allowed.length || a.allowed.some(id=>!b.allowed.includes(id))) changes.push('허용 답');
  if(a.before!==b.before || a.after!==b.after) changes.push('선택');
  return changes.length ? changes.join('과 ')+(changes.length>1?'이 모두 바뀌었어요':'만 바뀌었어요') : '변경된 조건이 없어요';
}
function loadShipping() {
  let raw;
  try { raw=sessionStorage.getItem(shippingKey); } catch {return null;}
  if(raw===null)return null;
  let saved;
  try {saved=JSON.parse(raw);} catch {return {index:0,answers:[],started:false,recoveryOriginal:raw,recoveryNotice:'손상된 원본을 보존했어요.'};}
  if(!saved || typeof saved!=='object' || Array.isArray(saved)) return {index:0,answers:[],started:false,recoveryOriginal:saved,recoveryNotice:'손상된 원본을 보존했어요.'};
  const original=JSON.parse(JSON.stringify(saved)), answers=[];
  if(Array.isArray(saved.answers)) for(const [i,a] of saved.answers.entries()) {
    if(i>=SHIPPING_PRACTICE.length || !validRecord(a) || a.case_id!==SHIPPING_PRACTICE[i].case_id)break;
    answers.push(a);
  }
  const helpValid=saved.help===undefined || (saved.help!==null && typeof saved.help==='object' && !Array.isArray(saved.help));
  const invalidRevision=answers.some(a=>Object.hasOwn(a,'secondReason') && !validRevision(a.secondReason));
  saved.started=Object.hasOwn(saved,'started') ? saved.started===true || answers.length>0 : answers.length>0 || (Array.isArray(original.answers) && original.answers.length===0 && original.index===0);
  if(!Array.isArray(saved.answers) || answers.length!==saved.answers.length || !helpValid || invalidRevision) {
    if(!Object.hasOwn(saved,'recoveryOriginal'))saved.recoveryOriginal=original;
    saved.recoveryNotice='불완전한 배송 기록에서 유효한 첫 답을 복원하고 손상 원본을 보존했어요.';
  }
  saved.answers=answers;
  if(!helpValid)saved.help={};
  saved.index=Number.isInteger(saved.index) && saved.index>=0 && saved.index<=answers.length ? saved.index : answers.length;
  return saved;
}
function shippingEvidence(c,reason) {
  const result=practiceEvidence(c,reason);
  for(const row of Object.values(result))row.note=row.note.replace('다시 설명하거나 아래 안내를 열어 Hermes에 직접 검토를 요청할 수 있어요.','허용 답과 대조해 다시 설명해 보세요.');
  return result;
}
function mountShippingPractice(root, fresh=false) {
  const mountVersion=practiceMountVersion;
  const state=shippingState ||= (fresh ? {index:0,answers:[]} : loadShipping() || {index:0,answers:[]});
  let started=state.started===true, epoch=0, available=true;
  function save(){try{sessionStorage.setItem(shippingKey,JSON.stringify(state));}catch{available=false;}}
  root.insertAdjacentHTML('beforeend','<section class="bench shipping-practice"><button id="shipping-open" class="secondary">배송 문의 공개 연습 선택</button><p>합성 선택 기록 · 별도 연습 2문제. 기존 3/3과 Hermes 이력·독립시험 자격은 별개예요.</p><div id="shipping-panel"></div></section>');
  $('#shipping-open').onclick=()=>{if(started || mountVersion!==practiceMountVersion)return;started=true;state.started=true;save();render('shipping-heading');};
  function render(focusId){
    const current=++epoch, index=state.index, c=SHIPPING_PRACTICE[index], a=state.answers[index], panel=$('#shipping-panel');
    const active=()=>current===epoch && mountVersion===practiceMountVersion;
    if(!started)return;
    let html='<h2 tabindex="-1" id="shipping-heading">배송 문의 · 공개 연습</h2><p>첫 답 '+state.answers.length+' / 2 · 합성 사례</p>';
    if(c){
      html+=caseSheet(c.request,c.before,c.after,c.allowed);
      if(!a) html+=`<form id="shipping-form"><fieldset><legend>내 예측</legend>${predictions.map(p=>`<label><input required type="radio" name="prediction" value="${p}">${p}</label>`).join('')}</fieldset><label for="shipping-reason">이유 한 문장</label><textarea id="shipping-reason" required maxlength="1000"></textarea><button type="submit">첫 답 제출</button></form><button id="shipping-help">비교 도움 보기</button><p id="shipping-help-text"></p>`;
      else html+=`<h3 id="shipping-result" tabindex="-1">실제 판정은 ${c.category}</h3><p>내 첫 예측: ${esc(a.prediction)}</p><p>내 첫 원문: ${esc(a.reason)}</p><section class="shipping-evidence"><h3>내 설명의 근거</h3>${evidenceRows(c,a,null,shippingEvidence(c,a.reason))}</section>${validRevision(a.secondReason)?revisionPanel(c,a,index).replace('<h3>','<h3 id="shipping-revision-result" tabindex="-1">'):'<form id="shipping-rewrite"><label>다시 쓴 이유<textarea id="shipping-second" required maxlength="1000"></textarea></label><button type="submit">두 설명 비교하기</button></form>'}<button id="shipping-next">${index===1?'배송 결과 보기':'다음 배송 사례'}</button>`;
    }
    if(state.answers.length===2) html+=`<section class="shipping-comparison"><h3 id="shipping-comparison-heading" tabindex="-1">조건 비교 · ${esc(conditionChanges(...SHIPPING_PRACTICE))}</h3><p>10번: ${esc(conditionChanges(PUBLIC_PRACTICE[1],PUBLIC_PRACTICE[2]))}. ${SHIPPING_PRACTICE[0].before===SHIPPING_PRACTICE[1].before && SHIPPING_PRACTICE[0].after===SHIPPING_PRACTICE[1].after?'같은 선택':'이전 사례 선택'}: ${esc(names[SHIPPING_PRACTICE[0].before])} → ${esc(names[SHIPPING_PRACTICE[0].after])}</p>${SHIPPING_PRACTICE.map((x,i)=>`<article>${caseSheet(x.request,x.before,x.after,x.allowed)}<b>${x.category}</b><p>내 첫 원문: ${esc(state.answers[i].reason)}</p></article>`).join('')}</section>`;
    html+='<h3>내 복습 · 틀림과 선택별 근거</h3>';
    state.answers.forEach((answer,i)=>{
      const item=SHIPPING_PRACTICE[i], evidence=shippingEvidence(item,answer.reason);
      const gaps=Object.entries(evidence).filter(([,r])=>r.finding!=='supported');
      if(answer.prediction!==item.category || gaps.length) html+=`<article><p>${answer.prediction!==item.category?'예측과 다름 · ':''}${gaps.map(([side,r])=>esc((side==='before'?'이전':'이후')+' 선택 '+names[item[side]]+' · '+r.note)).join(' / ')}</p><p>내 첫 원문: ${esc(answer.reason)}</p><button id="shipping-review-${i}">해당 배송 문제 다시 열기</button></article>`;
    });
    if(state.recoveryNotice)html+='<p role="status">'+esc(state.recoveryNotice)+'</p>';
    panel.innerHTML=html;
    if(!available)panel.insertAdjacentHTML('beforeend','<p role="status">현재 변경을 저장하지 못했어요. 새 문서로 새로고침하면 이전 저장 기록이 복원될 수 있어요. 필요한 원문은 새로고침 전에 따로 복사해 주세요.</p>');
    if(c&&!a){
      $('#shipping-help').onclick=()=>{if(!active())return;if(!state.help || typeof state.help!=='object' || Array.isArray(state.help))state.help={};state.help[c.case_id]=true;save();$('#shipping-help-text').textContent='이전·이후 선택을 각각 허용 답과 비교해 보세요.';};
      const form=$('#shipping-form'), field=$('#shipping-reason');
      field.oninput=()=>field.setCustomValidity('');
      form.onsubmit=e=>{e.preventDefault();if(!active()||state.answers[index])return;
        const answer={case_id:c.case_id,prediction:new FormData(form).get('prediction'),reason:field.value,assisted:!!state.help?.[c.case_id]};
        if(!validRecord(answer)){field.setCustomValidity('이유를 공백 없이 한 문장 적어 주세요. (최대 1000자)');field.focus();field.reportValidity();return;}state.answers.push(answer);clearPracticeEraseNotice();save();render('shipping-result');};
    }else if(c){
      $('#shipping-next').onclick=()=>{if(!active())return;state.index=index+1;save();render(state.index===SHIPPING_PRACTICE.length?'shipping-comparison-heading':'shipping-heading');};
      if(!validRevision(a.secondReason)) $('#shipping-second').oninput=()=>$('#shipping-second').setCustomValidity('');
      if(!validRevision(a.secondReason)) $('#shipping-rewrite').onsubmit=e=>{e.preventDefault();if(!active()||validRevision(a.secondReason))return;const value=$('#shipping-second').value;if(!validRevision(value)){const field=$('#shipping-second');field.setCustomValidity('두 번째 이유를 공백 없이 한 문장 적어 주세요. (최대 1000자)');field.focus();field.reportValidity();return;}if(Object.hasOwn(a,'secondReason'))a.recoverySecondReason={original:a.secondReason,...(Object.hasOwn(a,'recoverySecondReason')?{previous:a.recoverySecondReason}:{})};a.secondReason=value;save();render('shipping-revision-result');};
    }
    if(focusId)focusPracticeResult($('#'+focusId));
    state.answers.forEach((_,i)=>{const button=$('#shipping-review-'+i);if(!button)return;button.onclick=()=>{if(!active())return;state.index=i;save();render('shipping-heading');};});
  }
  render();
  return ()=>{epoch++;for(const key of Object.keys(state))delete state[key];Object.assign(state,{index:0,answers:[]});started=false;};
}
