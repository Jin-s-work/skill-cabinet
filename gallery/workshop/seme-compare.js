'use strict';

function startSemeComparison({sample, model, read, questionsFile, baselineKey, restore, download}) {
  const id = name => document.getElementById(name);
  const panel = id('seme-compare');
  const message = id('compare-message');
  const preview = id('compare-preview');
  const save = id('compare-confirm');
  const cancel = id('compare-cancel');
  const labels = {status:'상태', value:'값', candidates:'후보', evidence:'근거', pending_facts:'확인 전 사실', error:'질문 오류'};
  const states = {supported:'근거 있음', unknown:'자료 부족', conflict:'근거 충돌',
    ambiguous:'여러 후보', invalid_query:'실행할 수 없는 질문'};
  let revision = 0;
  let reviewed;

  function node(tag, text) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    return el;
  }

  function passage(entry) {
    const details = node('details');
    details.append(node('summary', [entry.id, entry.source, entry.locator].filter(Boolean).join(' · ') + ' 원문 열기'),
      node('blockquote', entry.quote));
    if (entry.triple) details.append(node('p', entry.triple.join(' → ')));
    if (entry.predicates) {
      const [left, right, then] = entry.predicates;
      details.append(node('p', left + ' + ' + right + ' → ' + then));
    }
    return details;
  }

  function side(heading, answer) {
    const section = node('div');
    section.append(node('h4', heading));
    let text = states[answer.status];
    if (typeof answer.value === 'boolean') text += answer.value ? ' · 참' : ' · 거짓';
    if (answer.candidates) text += ' · 후보 ID ' + (answer.candidates.join(', ') || '없음');
    section.append(node('p', text));
    if (answer.error) section.append(node('p', answer.error));
    for (const entry of answer.evidence || []) {
      if (!entry.facts) {
        if (entry.entity) section.append(node('p', '별칭 용례 · ' + entry.entity));
        section.append(passage(entry));
        continue;
      }
      section.append(node('p', (entry.value ? '참 근거' : '거짓 근거') + (entry.rule ? ' · 규칙 ' + entry.rule.id : ' · 직접 사실')));
      for (const fact of entry.facts) section.append(passage(fact));
      if (entry.rule) section.append(passage(entry.rule));
    }
    for (const fact of answer.pending_facts || []) {
      section.append(node('p', '확인 전 사실 · ' + fact.id), passage(fact.citation));
    }
    return section;
  }

  function render(report) {
    reviewed = report;
    const changed = report.rows.filter(row => row.changes.length);
    id('compare-total').textContent = '등록 질문 ' + report.rows.length + '개 · 변경 ' + changed.length +
      '개 · 유지 ' + (report.rows.length - changed.length) + '개';
    id('compare-versions').textContent = '기준 ' + report.base_model.slice(0,12) + ' → 후보 ' + report.candidate_model.slice(0,12);
    const rows = [...changed, ...report.rows.filter(row => !row.changes.length)];
    id('compare-rows').replaceChildren(...rows.map(row => {
      const details = node('details');
      details.dataset.questionId = row.id;
      const fields = row.changes.map(field => labels[field]).join('·');
      details.append(node('summary', row.label + ' · ' + (fields ? fields + ' 변경' : '유지')));
      details.append(node('p', row.id + ' · ' + [row.kind, ...row.args].join(' ')));
      const pair = node('div');
      pair.className = 'compare-pair';
      pair.append(side('기존 모델', row.before), side('수정 후보', row.after));
      details.append(pair);
      return details;
    }));
    id('compare-results').hidden = false;
  }

  function reset(available) {
    revision++;
    reviewed = null;
    panel.hidden = !available;
    id('compare-results').hidden = true;
    id('compare-rows').replaceChildren();
    message.textContent = '';
    preview.disabled = cancel.disabled = false;
    save.disabled = true;
  }

  async function run(action) {
    if (action === 'confirm' && !reviewed) return;
    const ticket = ++revision;
    const key = sample.value;
    const candidate = model();
    const active = () => ticket === revision && key === sample.value && candidate === model();
    const baseFile = baselineKey(key) + '.json';
    const expected = reviewed?.review_id;
    preview.disabled = save.disabled = cancel.disabled = true;
    message.textContent = '현재 기준 모델을 확인하고 있습니다.';
    try {
      const fresh = {cache:'no-store'};
      const base = await read(baseFile, true, fresh);
      if (!active()) return;
      if (action === 'cancel') {
        await restore(key, base);
        return;
      }
      const questions = await read(questionsFile(key), true, fresh);
      if (!active()) return;
      const response = await runCabinetExample({tool:'seme', model:base, candidate, questions,
        comparison_action:action, review_id:expected});
      if (!active()) return;
      if (action === 'preview') {
        render(response);
        message.textContent = '질문을 펼쳐 전후 답과 원문을 확인하세요.';
      } else if (response.status === 'stale') {
        render(response.comparison);
        message.textContent = '기준 또는 후보·질문이 바뀌어 다시 비교했습니다. 확정하면 현재 후보 전체가 저장됩니다. 새 차이를 확인하세요.';
      } else {
        reviewed = null;
        download(response.model, 'seme-' + key + '-' + response.model_id.slice(0,12) + '.json');
        message.textContent = '검토한 후보를 새 버전 파일로 저장했습니다.';
      }
    } catch {
      if (active()) {
        reviewed = null;
        id('compare-results').hidden = true;
        message.textContent = '현재 버전을 확인할 수 없습니다. 후보는 이 탭에 있습니다. 다시 비교하세요.';
      }
    } finally {
      if (active()) {
        preview.disabled = cancel.disabled = false;
        save.disabled = !reviewed;
      }
    }
  }
  preview.onclick = () => run('preview');
  save.onclick = () => run('confirm');
  cancel.onclick = () => run('cancel');
  return {reset};
}
