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
    if (value && Array.isArray(value.answers) && value.answers.length <= totalPractice &&
        value.answers.every(validRecord) && Number.isInteger(value.index) && value.index >= 0 &&
        value.index <= value.answers.length && value.index >= value.answers.length - 1) {
      for (const answer of value.answers) {
        if (answer.review) {
          try {answer.review = checkRubric(answer.review, answer);}
          catch {delete answer.review;}
        }
      }
      return value;
    }
  } catch { /* A tab with storage disabled can still practice in memory. */ }
  return freshPractice();
}
let practiceState;
function mountPracticeLab(root) {
  const state = practiceState ||= loadPractice();
  let storageAvailable = true;
  function save() {
    try { sessionStorage.setItem(practiceKey,JSON.stringify(state)); }
    catch { storageAvailable = false; }
  }
  root.insertAdjacentHTML('beforeend', `<details class="how-guide"><summary>혼자 연습할 때와 에이전트와 진행할 때</summary>
    <ol class="guide-steps"><li><b>요청 읽기</b>허용된 답과 변경 전후에 고른 스킬을 확인해요.</li><li><b>첫 판단 남기기</b>예측과 이유를 한 문장으로 써요. 헷갈린 지점도 답이 됩니다.</li><li><b>근거 복습하기</b>판정과 내 첫 설명을 대조해요. 마지막에 세 답을 다시 펼칠 수 있어요.</li></ol>
    <p>웹에서는 03번·10번·허용 답을 바꾼 10번을 순서대로 풉니다. 첫 이유를 보존해 같은 탭에서 이어 풀고 완료 화면에서 다시 읽을 수 있어요. 03번은 첫 이유에서 이전과 이후 선택이 각각 허용된다고 설명했는지 이 브라우저에서 바로 확인해요. 규칙이 읽기 어려운 표현은 ‘뜻 확인 필요’로 표시해요. 다른 문제도 제출할 때 직접 표시한 전후 관계를 바로 대조할 수 있어요. Ganum이 설치된 Hermes에서는 힌트·사전 열람과 첫 제출을 따로 기록하고, 처음 보는 시험 한 건에서 예측과 전후 근거를 평가합니다. 힌트를 본 기록과 무도움 첫 답을 구분하고 연습은 미뤄 둔 문제로 돌아오거나 일시정지 후 같은 단계에서 이어갈 수 있어요.</p></details>
    <section class="bench practice" aria-labelledby="practice-heading">
    <div class="bench-cap"><strong lang="en">Ganum</strong><span>공개 연습</span><a href="practice/index.html#skill/ganum/personal">내 사례 예측하기</a></div>
    <div id="practice-panel"></div></section><div class="lab-foot">
    ${commandBox('Hermes에서 독립시험까지 이어가기', 'Ganum과 Whet이 준비된 Hermes 프로필에서 아래 내용을 보내세요. 웹 연습과 Hermes 개인 세션은 별도로 진행됩니다.',
    '/ganum\n내 기존 연습을 재개해 줘. 해설을 본 사례는 사전 열람으로 표시하고, 매번 내 예측과 이유를 기다려 줘. 연습 뒤에는 처음 보는 사례 한 건으로 확인해 줘.')}
    <a href="#skill/whet">Whet의 전체 변경 판정 보기 →</a></div>`);
  const panel = $('#practice-panel');
  function render(moveFocus = false) {
    const index = state.index, done = index === totalPractice, count = state.answers.length;
    const steps = practiceTitles.map((name, i) => `<li class="${i < count ? 'complete' : ''}" ${i === index ? 'aria-current="step"' : ''}>
      <span>${i < count ? '✓' : String(i+1).padStart(2,'0')}</span>${name}<small>${i === index ? '현재' : i < count ? '완료' : '대기'}</small></li>`).join('');
    const stepper = `<div class="practice-meta"><b>연습 진행</b><span>첫 답 제출 <strong>${count} / ${totalPractice}</strong></span></div>
      <ol class="progress-rail" aria-label="공개 연습 진행">${steps}</ol>`;
    if (done) {
      const matches = state.answers.filter((answer,i) => answer.prediction === PUBLIC_PRACTICE[i].category).length;
      panel.innerHTML = stepper + `<div class="completion"><h2 id="practice-heading" tabindex="-1">공개 연습을 마쳤어요.</h2>
        <p>첫 예측 일치 <b>${matches} / ${totalPractice}</b></p>
        <p>자신의 설명에서 이전·이후 선택이 각각 왜 허용되는지 짚어 보세요. 처음 보는 사례와 설명 평가는 Hermes의 독립시험에서 확인할 수 있어요.</p>
        <ul>${state.answers.map((a,i)=>`<li><details><summary>${practiceTitles[i]} · 내 예측 ${a.prediction} · 실제 ${PUBLIC_PRACTICE[i].category}</summary>
        <p><strong>내가 처음 쓴 이유</strong></p><div class="recap-text">${esc(a.reason)}</div>
        ${caseSheet(PUBLIC_PRACTICE[i].request,PUBLIC_PRACTICE[i].before,PUBLIC_PRACTICE[i].after,PUBLIC_PRACTICE[i].allowed)}${evidencePanel(PUBLIC_PRACTICE[i],a,i)}${revisionPanel(PUBLIC_PRACTICE[i],a,i)}</details></li>`).join('')}</ul>
        <button class="secondary" id="restart">새 연습 시작</button></div>`;
      $('#restart').onclick = () => {
        Object.assign(state,freshPractice());
        save();render(true);
      };
    } else {
      const c = PUBLIC_PRACTICE[index], answer = state.answers[index];
      panel.innerHTML = stepper + `<div class="question"><h2 id="practice-heading" tabindex="-1">${practiceTitles[index]} · 어떤 판정을 내릴까요?</h2>
        ${caseSheet(c.request,c.before,c.after,c.allowed)}
        ${answer ? '<div id="feedback"></div>' : `<form id="prediction-form">
        <fieldset><legend>내 예측</legend><div class="choices">${predictions.map(p=>`<label><input type="radio" name="prediction" value="${p}" required><span>${p}</span></label>`).join('')}</div></fieldset>
        <label class="reason-title" for="reason">이유 한 문장</label><textarea id="reason" rows="2" maxlength="1000" required placeholder="이전과 이후 선택을 허용 답과 비교해 보세요."></textarea>
        ${isPractice03(c) ? '' : relationInputs()}<p class="privacy">${isPractice03(c) ? '제출하면 쓴 이유에서 전후 근거를 바로 짚어 드려요.' : '모르겠다면 헷갈린 지점을 적어 주세요.'} 답변은 이 탭에만 남습니다.</p><button class="primary" type="submit">내 예측 제출하고 판정 보기</button></form>`}</div>`;
      if (answer) {
        const same = answer.prediction === c.category;
        $('#feedback').innerHTML = `<div class="feedback"><span>첫 제출 · ${same ? '예측 일치' : answer.prediction === '모름' ? '모름으로 제출' : '예측과 다름'}</span>
          <h3>실제 판정은 ${c.category}예요.</h3><p>이전의 ${names[c.before]}은 허용 답에 들어 있어요. 이후의 ${names[c.after]}${c.allowed.includes(c.after) ? '도 허용돼요.' : '은 허용 목록에 없어요.'}</p>
          <dl><dt>내 첫 예측</dt><dd>${answer.prediction}</dd><dt>내가 쓴 이유</dt><dd class="first-reason">${esc(answer.reason)}</dd></dl>
          </div>${evidencePanel(c,answer,index)}${revisionPanel(c,answer,index)}
          <button class="primary" id="next-case">${index + 1 === totalPractice ? '연습 결과 보기' : '다음 연습으로'} →</button>`;
        $('#next-case').onclick = () => {state.index++;save();render(true);};
      } else {
        const form = $('#prediction-form'), reason = $('#reason');
        reason.oninput = () => reason.setCustomValidity('');
        form.onsubmit = event => {
          event.preventDefault();
          const submission = {prediction: new FormData(form).get('prediction'), reason:reason.value};
          if (!validRecord(submission)) {reason.setCustomValidity('이유를 한 문장 적어 주세요.');reason.reportValidity();return;}
          if (state.answers[index]) return;
          const formData = new FormData(form);
          submission.relations = {before:formData.get('relation-before'), after:formData.get('relation-after')};
          state.answers.push(submission);save();render(true);
        };
      }
    }
    bindEvidence(panel,state,save);
    bindRevisions(panel,state,save);
    if (!storageAvailable) panel.insertAdjacentHTML('beforeend','<p>이 브라우저에서는 새로고침하면 기록이 사라집니다.</p>');
    if (moveFocus) {
      const target = panel.querySelector('.feedback h3') || $('#practice-heading');
      target.tabIndex = -1; target.focus();
    }
  }
  render();
}
