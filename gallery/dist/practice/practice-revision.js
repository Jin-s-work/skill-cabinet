'use strict';

function validRevision(text) {
  return typeof text==='string' && text.trim().length>0 && text.length<=1000;
}

function revisionPanel(c, answer, index) {
  if (!practiceEvidence(c, answer.reason)) return '';
  const header='<h3>다시 설명하기</h3>';
  if (!validRevision(answer.secondReason)) {
    return `<section class="revision" data-revision="${index}">${header}<p>첫 답은 그대로 두고, 근거를 보완하거나 뜻을 분명히 해 내 말로 한 번 더 써 보세요.</p>
      <details><summary>두 번째 설명 쓰기</summary><form><label>다시 쓴 이유<textarea required maxlength="1000" rows="3"></textarea></label>
      <button class="reader-open" type="submit">두 설명 비교하기</button></form></details></section>`;
  }
  let before=practiceEvidence(c,answer.reason);
  if(answer.review) {
    try {
      const review=checkRubric(answer.review,answer);
      before=Object.fromEntries(Object.entries(explanationSides).map(([side])=>[side,{
        finding:review[side].quote===null?'missing':{met:'supported',unmet:'revise',needs_review:'unclear'}[review[side].verdict],quote:review[side].quote||''}]));
    } catch { /* Invalid imports do not replace the local first reading. */ }
  }
  const after=practiceEvidence(c,answer.secondReason);
  function extract(label, text, result) {
    return `<div class="revision-text"><h4>${label}</h4><p class="revision-original">${esc(text)}</p>${Object.entries(result).map(([side,r])=>
      `<div><b>${explanationSides[side]} · ${findingLabels[r.finding]}</b>${r.quote?'<q>'+esc(r.quote)+'</q>':'<small>인용할 구절 없음</small>'}</div>`).join('')}</div>`;
  }
  const changes=Object.entries(explanationSides).map(([side,label])=>{
    const a=before[side].finding,b=after[side].finding;
    const difference=a===b ? findingLabels[b]+' 유지' : b==='supported' ? '근거 보완됨' : findingLabels[a]+' → '+findingLabels[b];
    return '<li>'+label+' · <strong>'+difference+'</strong></li>';
  }).join('');
  return `<section class="revision" data-revision="${index}">${header}<p>선택·허용 관계 판독으로 비교했어요. 첫 예측과 진도는 첫 제출을 기준으로 합니다.</p>
    <ul class="revision-delta">${changes}</ul><div class="reading-columns">${extract('처음 쓴 이유',answer.reason,before)}${extract('다시 쓴 이유',answer.secondReason,after)}</div></section>`;
}

function bindRevisions(panel, state, save, active = () => true) {
  for(const box of panel.querySelectorAll('[data-revision]')) {
    const form=box.querySelector('form');
    if(!form) continue;
    const index=Number(box.dataset.revision), answer=state.answers[index], field=form.querySelector('textarea');
    field.oninput=()=>field.setCustomValidity('');
    form.onsubmit=e=>{
      e.preventDefault();
      if(!active() || state.answers[index] !== answer || validRevision(answer.secondReason)) return;
      if(!validRevision(field.value)) {field.setCustomValidity('두 번째 이유를 한 문장 적어 주세요.');field.reportValidity();return;}
      answer.secondReason=field.value; save();
      box.outerHTML=revisionPanel(PUBLIC_PRACTICE[index],answer,index);
      const title=panel.querySelector('[data-revision="'+index+'"] h3');focusPracticeResult(title);
    };
  }
}


// Shared by first submission, pair comparison, and rewrite results.
function focusPracticeResult(target) {
  if(!target) return;
  if(typeof document!=='undefined' && target.style) {
    const header=document.querySelector('.mast');
    const position=header && typeof getComputedStyle==='function'?getComputedStyle(header).position:'';
    const overlap=header && ['sticky','fixed'].includes(position)?Math.max(0,header.getBoundingClientRect().bottom):0;
    target.style.scrollMarginTop=(overlap+16)+'px';
  }
  target.tabIndex=-1;
  target.focus({preventScroll:true});
  if(target.scrollIntoView) target.scrollIntoView({block:'start'});
}
