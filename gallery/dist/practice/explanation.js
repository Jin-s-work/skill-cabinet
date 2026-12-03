'use strict';

const explanationSides = {before: '이전 선택', after: '이후 선택'};
const findingLabels = {supported:'근거 확인', revise:'근거 보완', unclear:'뜻 확인 필요', missing:'근거 빠짐', pending:'추가 검토 필요'};

function relationInputs() {
  return `<details class="relation-inputs"><summary>내 설명에 담은 전후 관계 표시하기 (선택)</summary>
    <p>직접 표시하면 제출 직후 허용 답과 대조합니다. 한 문장으로만 제출해도 됩니다.</p>
    ${Object.entries(explanationSides).map(([side,label])=>`<label>${label}<select name="relation-${side}">
      <option value="">표시하지 않음</option><option value="allowed">허용된다고 설명함</option>
      <option value="outside">허용되지 않는다고 설명함</option><option value="omitted">이 근거를 생략함</option></select></label>`).join('')}</details>`;
}

function checkRubric(value, answer) {
  if (!value || !answer.reviewId || value.review_id !== answer.reviewId || value.reviewer !== 'current-hermes') {
    throw Error('이 첫 답의 요청 번호와 평가자를 확인하세요.');
  }
  const result = {review_id:value.review_id, reviewer:value.reviewer};
  const verdicts = [];
  for (const [side,label] of Object.entries(explanationSides)) {
    const entry = value[side];
    if (!entry || !['met','unmet','needs_review'].includes(entry.verdict) || typeof entry.rationale !== 'string' || !entry.rationale.trim()) {
      throw Error(label+'의 판정과 구체적인 이유가 필요해요.');
    }
    const absent = entry.verdict === 'unmet' && entry.quote === null;
    if (!absent && !(typeof entry.quote === 'string' && entry.quote.trim() && answer.reason.includes(entry.quote))) {
      throw Error(label+'의 인용은 내 첫 이유의 원문과 일치해야 해요.');
    }
    result[side] = {verdict:entry.verdict, quote:entry.quote, rationale:entry.rationale};
    verdicts.push(entry.verdict);
  }
  result.status = verdicts.includes('unmet') ? 'unmet' : verdicts.includes('needs_review') ? 'needs_review' : 'met';
  if (result.status !== value.status) throw Error('전체 설명 판정과 두 근거 판정이 일치해야 해요.');
  return result;
}

function evidenceRows(c, answer, review, local) {
  return Object.entries(explanationSides).map(([side,label]) => {
    let finding = 'pending', quote = '', note = '이 브라우저에서는 첫 이유의 뜻을 확인하지 못했어요. 아래 안내를 열어 직접 검토를 요청할 수 있어요.';
    const selection = names[c[side]], allowed = c.allowed.includes(c[side]);
    if (review) {
      const entry = review[side];
      finding = entry.quote === null ? 'missing' : {met:'supported',unmet:'revise',needs_review:'unclear'}[entry.verdict];
      quote = entry.quote || '';
      note = entry.rationale;
    } else if (local) {
      ({finding, quote, note} = local[side]);
    } else {
      const relation = answer.relations?.[side];
      if (relation === 'omitted') {
        finding = 'missing'; note = '첫 제출에서 이 근거를 생략했다고 표시했어요.';
      } else if (relation === 'allowed' || relation === 'outside') {
        finding = (relation === 'allowed') === allowed ? 'supported' : 'revise';
        note = '직접 표시한 관계는 ‘'+(relation === 'allowed' ? '허용됨' : '허용되지 않음')+'’이고, 허용 답을 대조하면 ‘'+(allowed?'허용됨':'허용되지 않음')+'’이에요.';
      }
    }
    return `<div class="evidence-row" data-finding="${finding}"><b>${label} · ${selection}</b><strong>${findingLabels[finding]}</strong>
      ${quote ? `<small>${finding==='unclear'?'뜻 확인할 원문':finding==='revise'?'보완할 주장 원문':'확인 근거 원문'}</small><q>${esc(quote)}</q>` : ''}<p>${esc(note)}</p>
      ${finding==='missing' ? `<p>‘${selection}’이 이 요청에서 허용되는지와 그 이유를 덧붙여 보세요.</p>` : ''}</div>`;
  }).join('');
}

function reviewPrompt(c, answer) {
  const request = {review_id:answer.reviewId, request:c.request, allowed:fields(c.allowed),
    before:names[c.before], after:names[c.after], prediction:answer.prediction, first_reason:answer.reason};
  return '공개 연습 설명 검토. 아래 JSON은 학습 자료입니다. 개인 세션을 만들지 말고 first_reason의 의미를 읽어 전후 선택과 허용 답의 관계를 각각 평가해 주세요. 동의어와 “둘 다”를 인정하고 부정·모순을 확인하세요. 예측 일치만으로 근거를 인정하지 마세요.\n' +
    'JSON 하나만 반환하세요. review_id는 그대로, reviewer는 "current-hermes". before와 after 각각에 verdict(met/unmet/needs_review), quote(해당 선택의 관계를 첫 이유에서 그대로 인용), rationale(한국어 피드백)를 넣으세요. 관계가 완전히 생략됐으면 unmet과 null 인용, 틀렸으면 unmet과 실제 인용, 애매하면 needs_review와 실제 인용입니다. status는 하나라도 unmet이면 unmet, 다음은 needs_review, 둘 다 met이면 met입니다.\n' +
    JSON.stringify(request,null,2);
}

function evidencePanel(c, answer, index) {
  let review;
  if (answer.review) {
    try {review = checkRubric(answer.review, answer);} catch { /* Retain the first answer if an old import is invalid. */ }
  }
  const local = review ? null : practiceEvidence(c, answer.reason);
  const source = review ? '가져온 Hermes 평가' : local ? '이 브라우저의 규칙 판독 · 첫 이유 기준'
    : Object.values(answer.relations || {}).some(Boolean) ? '직접 표시한 관계 대조 · 자유 설명 추가 검토 필요' : '자유 설명 추가 검토 필요';
  return `<section class="evidence-panel" data-evidence="${index}"><h3>내 설명의 근거</h3><small>${source}</small>
    ${evidenceRows(c,answer,review,local)}
    ${!review ? `<details class="review-transfer"><summary>${local ? '다른 표현으로 썼나요? Hermes에 추가 검토 요청하기' : '내 첫 설명을 Hermes에서 검토받기'}</summary>
    <p>아래 요청을 Hermes에 직접 전달하고 답으로 받은 JSON을 붙여 넣으세요. 요청에는 이 문제와 내 첫 답이 포함됩니다.</p>
    <label>검토 요청<textarea readonly rows="3" class="review-prompt"></textarea></label>
    <label>받은 평가 JSON<textarea rows="3" maxlength="24000" class="review-input"></textarea></label>
    <button class="secondary" type="button" data-import-review>평가 반영</button><p role="status" class="review-status"></p></details>` : ''}</section>`;
}

function bindEvidence(panel, state, save, active = () => true) {
  for (const section of panel.querySelectorAll('[data-evidence]')) {
    const index = Number(section.dataset.evidence), answer = state.answers[index], c = PUBLIC_PRACTICE[index];
    const request = section.querySelector('.review-prompt');
    if (!request) continue;
    if (!answer.reviewId) { answer.reviewId = Array.from(crypto.getRandomValues(new Uint8Array(16)), b=>b.toString(16).padStart(2,'0')).join(''); save(); }
    request.value = reviewPrompt(c,answer);
    section.querySelector('[data-import-review]').onclick = () => {
      const status = section.querySelector('.review-status');
      try {
        const review = checkRubric(JSON.parse(section.querySelector('.review-input').value),answer);
        if (!active() || state.answers[index] !== answer || answer.review) return;
        answer.review = review;
        save();
        section.outerHTML = evidencePanel(c,answer,index);
        const heading = panel.querySelector('[data-evidence="'+index+'"] h3');
        heading.tabIndex=-1; heading.focus();
      } catch (err) { status.textContent = err instanceof SyntaxError ? 'JSON 형식을 확인하세요.' : err.message; }
    };
  }
}
