'use strict';

const personalKey = 'skill-cabinet.ganeum.personal.v1';
const personalExample = {
  request: '회의 메모를 정리해 줘.',
  allowed: ['문서 요약', '할 일 추출'],
  before: '문서 요약',
  after: '할 일 추출'
};
let personalState;
let personalStorageWarning = '';

function validPersonalCase(c) {
  return c && [c.request, c.before, c.after].every(s => typeof s === 'string' && s.trim())
    && Array.isArray(c.allowed) && c.allowed.every(s => typeof s === 'string' && s.trim())
    && c.allowed.includes(c.before);
}

function pairedCase(c, operation, name) {
  if (typeof name !== 'string' || !name.trim() || /[\r\n]/.test(name)) {
    throw Error('기능 이름 하나를 한 줄로 입력해 주세요.');
  }
  if (operation === 'add') {
    if (c.allowed.includes(name)) throw Error('이미 허용하는 기능이에요. 새 기능 하나를 골라 주세요.');
    return {...c, allowed:[...c.allowed, name]};
  }
  if (operation !== 'remove') throw Error('더하기 또는 빼기를 골라 주세요.');
  if (name === c.before) throw Error('변경 전 선택은 허용 목록에 남겨 주세요.');
  if (!c.allowed.includes(name)) throw Error('허용 목록에 있는 기능 하나를 골라 주세요.');
  return {...c, allowed:c.allowed.filter(item => item !== name)};
}

function readPersonal() {
  if (personalState !== undefined) return personalState;
  let raw;
  try {
    raw = sessionStorage.getItem(personalKey);
  } catch {
    personalStorageWarning = '이 탭에서 저장소를 사용할 수 없어 새로고침하면 내 사례가 사라질 수 있어요.';
  }
  if (raw == null) return personalState = null;
  try {
    const data = JSON.parse(raw);
    if (data.schema === 'ganeum-personal-v1' && validPersonalCase(data.case)
        && (data.first_answer === null || validRecord(data.first_answer))) {
      if ('pair' in data) {
        if (!data.first_answer || !(data.pair.first_answer === null || validRecord(data.pair.first_answer))) {
          throw Error('짝문제 기록을 읽을 수 없어요.');
        }
        pairedCase(data.case, data.pair.operation, data.pair.label);
      }
      return personalState = data;
    }
  } catch { /* Keep the original until the user chooses to clear it. */ }
  return personalState = {unreadable:true};
}

function savePersonal(data) {
  personalState = data;
  try {
    if (data === null) sessionStorage.removeItem(personalKey);
    else sessionStorage.setItem(personalKey, JSON.stringify(data));
    personalStorageWarning = '';
  } catch {
    personalStorageWarning = '탭 저장소를 변경하지 못했어요. 새로고침하면 이전 기록이 보일 수 있어요.';
  }
}

function personalCategory(c) {
  return c.allowed.includes(c.after) ? '정답 유지' : '새 오답';
}

function personalFeedback(c, answer) {
  const afterAllowed = c.allowed.includes(c.after);
  const category = personalCategory(c);
  return `<section class="feedback"><h3>입력 기준 판정 · <span data-category>${category}</span></h3>
    <dl><dt>허용하는 기능</dt><dd>${c.allowed.map(esc).join(' · ')}</dd>
    <dt>변경 전 · ${esc(c.before)}</dt><dd>허용 목록에 있음</dd>
    <dt>변경 후 · ${esc(c.after)}</dt><dd>허용 목록에 ${afterAllowed ? '있음' : '없음'}</dd>
    <dt>내 첫 예측</dt><dd data-prediction>${esc(answer.prediction)}</dd>
    <dt>판정과 대조</dt><dd data-match>${answer.prediction === category ? '첫 예측과 일치' : '첫 예측과 다름'}</dd>
    <dt>내 첫 이유</dt><dd class="first-reason">${esc(answer.reason)}</dd></dl></section>`;
}

function personalComparison(original, paired, first, second, changedLabel) {
  const column = (label, c) => `<th scope="col">${label}<strong data-category>${personalCategory(c)}</strong></th>`;
  const cells = (attr, a, b) => [a,b].map(value => `<td ${attr}>${esc(value)}</td>`).join('');
  const membership = (c, name) => c.allowed.includes(name) ? '허용' : '불허';
  const match = (c, a) => a.prediction === personalCategory(c) ? '일치' : '다름';
  const prior = personalCategory(original), next = personalCategory(paired);
  const reason = prior !== next
    ? `변경 후 선택 ‘${original.after}’의 허용 상태는 ${membership(original, original.after)} → ${membership(paired, paired.after)}, 판정은 ‘${prior}’ → ‘${next}’입니다.`
    : `‘${changedLabel}’을 바꿔도 변경 후 선택 ‘${original.after}’은 계속 ${membership(paired, paired.after)} 상태여서 ‘${prior}’ 판정이 유지됩니다.`;
  return `<p data-pair-effect>${esc(reason)}</p><table class="personal-comparison" aria-labelledby="personal-heading">
    <thead><tr><td></td>${column('원본', original)}${column('짝문제', paired)}</tr></thead>
    <tbody><tr><th scope="row">첫 예측</th>${cells('data-prediction', first.prediction, second.prediction)}</tr>
      <tr><th scope="row">판정과 대조</th>${cells('data-match', match(original, first), match(paired, second))}</tr>
      <tr><th scope="row">첫 이유</th>${cells('class="first-reason"', first.reason, second.reason)}</tr>
      <tr><th scope="row">허용 목록</th>${cells('', original.allowed.join(' · '), paired.allowed.join(' · '))}</tr>
      <tr><th scope="row">변경 전<br>${esc(original.before)}</th>${cells('', membership(original, original.before), membership(paired, paired.before))}</tr>
      <tr><th scope="row">변경 후<br>${esc(original.after)}</th>${cells('', membership(original, original.after), membership(paired, paired.after))}</tr></tbody></table>`;
}

function appendPersonalAnswer(body, state, render) {
  const pair = state.pair;
  body.insertAdjacentHTML('beforeend', `<form id="personal-answer"><fieldset><legend>${pair ? '짝문제 예측' : '내 예측'}</legend>
    <div class="choices">${predictions.map(p => `<label><input type="radio" name="prediction" value="${p}" required><span>${p}</span></label>`).join('')}</div></fieldset>
    <label>이유 한 문장<textarea name="reason" required rows="2" maxlength="1000"></textarea></label>
    <button class="primary">${pair ? '짝문제 제출하고 비교하기' : '첫 답 제출하고 판정 보기'}</button></form>`);
  const form = body.querySelector('#personal-answer'), reason = form.elements.reason;
  const current = pair || state;
  const draft = current.draft_answer;
  for (const radio of form.querySelectorAll('[name=prediction]')) {
    radio.checked = radio.value === draft?.prediction;
  }
  reason.value = typeof draft?.reason === 'string' ? draft.reason : '';
  form.oninput = () => {
    if (!form.isConnected || readPersonal() !== state || current.first_answer) return;
    current.draft_answer = {prediction:form.elements.prediction.value, reason:reason.value};
    savePersonal(state);
  };
  reason.oninput = () => reason.setCustomValidity('');
  form.onsubmit = event => {
    event.preventDefault();
    if (!form.isConnected || readPersonal() !== state || current.first_answer) return;
    const first = {prediction:new FormData(form).get('prediction'), reason:reason.value};
    if (!validRecord(first)) {
      reason.setCustomValidity('이유 한 문장을 입력해 주세요.');
      return reason.reportValidity();
    }
    delete current.draft_answer;
    current.first_answer = first;
    savePersonal(state);
    render(true);
  };
}

function appendPairEditor(body, state, render) {
  body.insertAdjacentHTML('beforeend', `<form id="personal-pair-form"><h3>조건 하나를 바꾼 짝문제</h3>
    <p>요청과 전후 선택을 그대로 두고, 허용하는 기능 하나를 더하거나 빼 보세요.</p>
    <div class="personal-pair"><label>바꿀 조건<select name="operation"><option value="remove">기능 빼기</option>
    <option value="add">기능 더하기</option></select></label>
    <label data-remove>뺄 기능<select name="remove" required><option value="">기능 선택</option>
    ${state.case.allowed.map(name => `<option value="${esc(name)}">${esc(name)}</option>`).join('')}</select></label>
    <label data-add hidden>더할 기능 <small>기능 하나를 한 줄로 입력</small><textarea name="add" rows="2" required disabled></textarea></label></div>
    <p id="pair-input-message" role="status" hidden></p>
    <button class="primary">짝문제 만들기</button></form>`);
  const form = body.querySelector('#personal-pair-form'), fields = form.elements;
  const message = form.querySelector('#pair-input-message');
  const draft = state.pair_edit;
  fields.operation.value = ['add', 'remove'].includes(draft?.operation)
    ? draft.operation : (state.case.allowed.length === 1 ? 'add' : 'remove');
  fields.add.value = draft?.add || '';
  fields.remove.value = draft?.remove || '';
  function updateFields() {
    message.hidden = true;
    for (const op of ['add','remove']) {
      fields[op].disabled = fields.operation.value !== op;
      fields[op].closest('label').hidden = fields[op].disabled;
      fields[op].setCustomValidity('');
      fields[op].removeAttribute('aria-describedby');
    }
  }
  updateFields();
  form.oninput = () => {
    if (!form.isConnected || readPersonal() !== state || state.pair) return;
    updateFields();
    state.pair_edit = {operation:fields.operation.value, add:fields.add.value, remove:fields.remove.value};
    savePersonal(state);
  };
  form.addEventListener('invalid', event => {
    const field = event.target;
    message.textContent = field.validity.customError ? field.validationMessage :
      (field === fields.remove ? '뺄 기능을 하나 골라 주세요.' : '더할 기능을 하나 입력해 주세요.');
    message.hidden = false;
    field.setAttribute('aria-describedby', message.id);
  }, true);
  form.onsubmit = event => {
    event.preventDefault();
    if (!form.isConnected || readPersonal() !== state || state.pair) return;
    const operation = fields.operation.value, field = fields[operation];
    const label = field.value.trim().normalize('NFC');
    try {
      pairedCase(state.case, operation, label);
    } catch (error) {
      field.setCustomValidity(error.message);
      return field.reportValidity();
    }
    delete state.pair_edit;
    savePersonal({...state, pair:{operation, label, first_answer:null}});
    render(true);
  };
}

function mountPersonal(root) {
  root.insertAdjacentHTML('beforeend', `<section class="bench personal" aria-labelledby="personal-heading">
    <div class="personal-body"></div></section>
    <p class="privacy">내 사례는 이 탭에 보관해요. 공개 연습과 독립시험 진도는 따로 기록합니다.</p>`);
  renderPersonal(root.querySelector('.personal-body'));
}

function renderPersonal(body) {
  function render(focus = false) {
    const state = readPersonal();
    if (state === null) {
      body.innerHTML = `<div class="case-intro"><h2 id="personal-heading" tabindex="-1">내 사례 한 문제</h2>
        <p>요청을 한 줄로 적어 보세요. 선택한 기능이 바뀌면 결과도 달라질까요?</p>
        </div><div class="personal-fields">
        <div class="request-head"><label for="case-request">요청</label>
          <button type="button" class="secondary" id="personal-example">회의 메모 예시 넣기</button></div>
        <form id="personal-case">
          <textarea id="case-request" name="request" required rows="2" placeholder="예: 회의 메모를 정리해 줘."></textarea>
          <label>허용하는 기능 <small>한 줄에 하나씩</small><textarea name="allowed" required rows="2" placeholder="문서 요약&#10;할 일 추출"></textarea></label>
          <div class="personal-pair"><label>변경 전 선택<input name="before" required></label>
          <label>변경 후 선택<input name="after" required></label></div>
          <p id="personal-input-message" role="status" hidden></p>
          <button class="primary">이 사례로 예측하기</button></form></div>`;
      const form = body.querySelector('form');
      const fields = form.elements;
      const message = form.querySelector('#personal-input-message');
      const missing = {request:'요청을 입력해 주세요.', allowed:'허용하는 기능을 입력해 주세요.',
        before:'변경 전 선택을 입력해 주세요.', after:'변경 후 선택을 입력해 주세요.'};
      function clearErrors() {
        message.hidden = true;
        for (const field of form.querySelectorAll('input,textarea')) {
          field.setCustomValidity('');
          field.removeAttribute('aria-describedby');
        }
      }
      form.addEventListener('invalid', event => {
        const field = event.target;
        if (field !== form.querySelector(':invalid')) return;
        message.textContent = field.validity.customError ? field.validationMessage : missing[field.name];
        message.hidden = false;
        field.setAttribute('aria-describedby', message.id);
      }, true);
      body.querySelector('#personal-example').onclick = () => {
        for (const [key, value] of Object.entries(personalExample)) {
          fields[key].value = Array.isArray(value) ? value.join('\n') : value;
        }
        clearErrors();
        fields.request.focus();
      };
      form.oninput = clearErrors;
      form.onsubmit = event => {
        event.preventDefault();
        if (!form.isConnected || readPersonal() !== null) return;
        const clean = name => fields[name].value.trim().normalize('NFC');
        const c = {request:fields.request.value.trim(), before:clean('before'), after:clean('after'),
          allowed:[...new Set(fields.allowed.value.split(/\r?\n/).map(s => s.trim().normalize('NFC')).filter(Boolean))]};
        for (const name of ['request', 'allowed', 'before', 'after']) {
          if (!c[name].length) {
            fields[name].setCustomValidity(missing[name]);
            return fields[name].reportValidity();
          }
        }
        if (!c.allowed.includes(c.before)) {
          fields.before.setCustomValidity('변경 전 선택이 허용 목록에 있는 사례로 시작해 주세요.');
          return fields.before.reportValidity();
        }
        savePersonal({schema:'ganeum-personal-v1', case:c, first_answer:null});
        render(true);
      };
    } else if (state.unreadable) {
      body.innerHTML = '<h2 id="personal-heading" tabindex="-1">내 사례를 읽을 수 없어요</h2><p>저장된 원문을 보존했어요. 새로 시작하려면 이 사례를 지워 주세요.</p>';
    } else {
      const c = state.case, pair = state.pair;
      const current = pair ? pairedCase(c, pair.operation, pair.label) : c;
      const answer = (pair || state).first_answer;
      const title = pair ? (answer ? '원본과 짝문제 비교' : '짝문제의 결과를 예상해 보세요')
                         : (answer ? '내 예측과 판정' : '어떤 결과를 예상하나요?');
      body.innerHTML = `<h2 id="personal-heading" tabindex="-1">${title}</h2>
        <blockquote>${esc(c.request)}</blockquote><dl class="personal-facts">
        <dt>변경 전 → 변경 후</dt><dd>${esc(c.before)} → ${esc(c.after)}</dd>
        ${pair ? `<dt>바꾼 조건</dt><dd><span data-change>${esc(pair.label)} · ${pair.operation === 'add' ? '허용 목록에 추가' : '허용 목록에서 제거'}</span>
          ${answer ? `<br><span data-membership>원본 ${c.allowed.includes(pair.label) ? '허용' : '불허'} → 짝문제 ${current.allowed.includes(pair.label) ? '허용' : '불허'}</span>` : ''}</dd>` : ''}
        ${answer ? '' : `<dt>허용하는 기능</dt><dd>${current.allowed.map(esc).join(' · ')}</dd>`}</dl>`;
      if (!answer) {
        body.insertAdjacentHTML('beforeend', '<p>같은 탭에서 다시 열면 쓰던 예측과 이유를 이어갈 수 있어요.</p>');
        appendPersonalAnswer(body, state, render);
      } else if (pair) {
        body.insertAdjacentHTML('beforeend', personalComparison(c, current, state.first_answer, answer, pair.label));
      } else {
        body.insertAdjacentHTML('beforeend', personalFeedback(c, answer));
        appendPairEditor(body, state, render);
      }
      if (!pair) {
        body.insertAdjacentHTML('beforeend', `<details><summary>로컬 대화에서 이 사례 열기</summary>
          <label>Hermes에 붙여 넣을 요청<textarea readonly rows="5" name="localPrompt"></textarea></label></details>`);
        body.querySelector('[name=localPrompt]').value =
          '/ganum 이 사례로 가늠 연습하자. 내 첫 예측과 이유를 기다려 줘.\n' + JSON.stringify(c, null, 2);
      }
    }
    if (state !== null) {
      body.insertAdjacentHTML('beforeend', '<button type="button" class="text-button" id="personal-clear">내 사례 지우기</button>');
      body.querySelector('#personal-clear').onclick = () => {
        if (confirm('이 탭의 내 사례와 짝문제, 저장한 첫 답을 지울까요?')) {
          savePersonal(null);
          render(true);
        }
      };
    }
    if (personalStorageWarning) {
      const notice = document.createElement('p');
      notice.setAttribute('role', 'status');
      notice.textContent = personalStorageWarning;
      body.append(notice);
    }
    if (focus) focusPracticeResult(body.querySelector('h2'));
  }
  render();
}

// A restored document can predate an answer submitted in another history entry of this tab.
window.addEventListener('pageshow', event => {
  if (!event.persisted || personalState === undefined || personalStorageWarning) return;
  let stored;
  try {
    stored = sessionStorage.getItem(personalKey);
  } catch {
    return;
  }
  if (stored === (personalState === null ? null : JSON.stringify(personalState))) return;
  personalState = undefined;
  const body = document.querySelector('.personal-body');
  if (body) renderPersonal(body);
});
