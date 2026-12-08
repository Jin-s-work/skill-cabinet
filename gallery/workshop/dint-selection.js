'use strict';

// Rows keep their original IDs, including when an earlier suggestion is declined.
async function startDintSelection(packet, compareForm, storageKey = 'dint.book-return.pins.v1') {
  const editor = document.getElementById('dint-editor');
  const rows = document.getElementById('dint-rows');
  const summary = document.getElementById('dint-verdict');
  const explanation = document.getElementById('dint-note');
  const voice = document.getElementById('dint-voice');
  const copy = document.getElementById('dint-copy');
  const text = document.getElementById('dint-body');
  const feedback = document.getElementById('dint-feedback');
  const retry = document.getElementById('dint-retry');
  const modes = document.querySelectorAll('#dint-modes button');
  let revision = 0;
  let approved = null;
  const preview = document.getElementById('dint-preview');
  const previewText = document.getElementById('dint-preview-text');
  let saved;
  try { saved = JSON.parse(sessionStorage.getItem(storageKey)); } catch { /* This tab can still edit. */ }
  let pins = saved?.pins ?? packet.pins ?? [];
  const initial = await runCabinetExample({tool:'dint', packet, pin_action:'resume', memory:saved?.memory || {}});
  if (!initial.keys) throw Error('수정 선택을 읽을 수 없습니다.');
  let searchVersion = 0;
  let pinBusy = false;
  const fields = new Map();
  const pinText = document.getElementById('pin-text');
  const pinMessage = document.getElementById('pin-message');
  const matches = document.getElementById('pin-matches');
  const pinList = document.getElementById('pin-list');
  document.getElementById('pin-draft').textContent = packet.draft;
  document.getElementById('pin-open').onclick = () => document.getElementById('draft-reader').showModal();

  function selectedIds() {
    return [...rows.querySelectorAll('input[value="use"]:checked')].map(input => input.name);
  }

  function storeDocument() {
    const keep = selectedIds();
    const memory = Object.fromEntries(Object.entries(initial.keys).map(([id, key]) => [key, keep.includes(id)]));
    try { sessionStorage.setItem(storageKey, JSON.stringify({pins, memory})); }
    catch { pinMessage.textContent = '이 탭에서만 적용했습니다. 새로 열면 다시 지정해 주세요.'; }
  }

  function firstChangedWords(before, after) {
    const parts = [before, after].map(line => line.match(/\s+|\S+/gu) || []);
    const [left, right] = parts;
    const common = Math.min(left.length, right.length);
    let start = 0;
    while (start < common && left[start] === right[start]) start++;
    let end = 0;
    while (start + end < common && left[left.length - end - 1] === right[right.length - end - 1]) end++;
    return parts.map(words => {
      const line = document.createElement('span');
      const first = words.findIndex((word, i) => i >= start && i < words.length - end && /\S/u.test(word));
      if (first < 0) line.textContent = words.join('');
      else {
        const accent = document.createElement('strong');
        accent.textContent = words[first];
        line.append(words.slice(0, first).join(''), accent, words.slice(first + 1).join(''));
      }
      return line;
    });
  }

  for (const change of packet.changes) {
    const row = document.createElement('fieldset');
    const title = document.createElement('legend');
    const reference = document.createElement('small');
    reference.className = 'rule-ref';
    reference.textContent = [change.id, ...change.rule_ids].join(' · ');
    title.append(reference, change.reason);
    const options = document.createElement('div');
    options.className = 'word-options';
    row.append(title, options);
    const [before, after] = firstChangedWords(change.before, change.after);
    for (const [caption, excerpt, chosen] of [
      ['원문 유지', before, false], ['수정문 사용', after, true]
    ]) {
      const label = document.createElement('label');
      const radio = document.createElement('input');
      radio.type = 'radio';
      radio.name = change.id;
      radio.value = chosen ? 'use' : 'original';
      const use = initial.keep.includes(change.id);
      radio.checked = chosen === use;
      const name = document.createElement('b');
      name.textContent = caption;
      label.append(radio, name, excerpt);
      options.append(label);
    }
    const conflict = document.createElement('p');
    conflict.hidden = true;
    row.append(conflict);
    fields.set(change.id, {row, conflict});
    rows.append(row);
  }
  if (!packet.changes.length) rows.textContent = '제안된 수정이 없습니다. 원문을 검사합니다.';

  function actionButton(caption, handler) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = caption;
    button.onclick = handler;
    return button;
  }

  function renderPins(result) {
    pinList.replaceChildren();
    for (const pin of result.pins || []) {
      const li = document.createElement('li');
      const stale = pin.status === 'reselect';
      li.append(pin.id + ' · “' + pin.text + '” · ' +
        (stale ? '초안 변경 · 재지정 필요' : '위치 ' + pin.start + '–' + pin.end));
      if (stale) li.append(actionButton('다시 지정', () => find(pin.text, pin.id)));
      li.append(actionButton('고정 해제', () => changePin('release', {pin_id:pin.id})));
      pinList.append(li);
    }
    for (const [id, {row, conflict}] of fields) {
      const fixed = result.conflicts?.[id] || [];
      const use = row.querySelector('[value="use"]');
      use.disabled = fixed.length > 0;
      if (use.disabled) row.querySelector('[value="original"]').checked = true;
      conflict.hidden = !use.disabled;
      conflict.textContent = fixed.map(key => {
        const pin = result.pins.find(p => p.id === key);
        return key + ' “' + pin.text + '”';
      }).join(', ') + (use.disabled ? ' 고정으로 원문을 유지합니다. 수정문을 쓰려면 먼저 고정을 해제하세요.' : '');
    }
  }

  function resetSearch() {
    searchVersion++;
    matches.replaceChildren();
    pinMessage.textContent = '';
  }

  async function find(value, pinId) {
    if (pinBusy) return;
    resetSearch();
    const version = searchVersion;
    if (pinId) pinText.value = value;
    try {
      const result = await runCabinetExample({tool:'dint', packet:{...packet, pins}, pin_action:'find', args:{text:value}});
      if (version !== searchVersion) return;
      if (result.error || !result.matches.length) {
        pinMessage.textContent = result.error || '현재 초안에 이 구절이 없습니다.';
        return;
      }
      pinMessage.textContent = result.matches.length + '곳을 찾았습니다. 고정할 위치를 고르세요.';
      for (const hit of result.matches) {
        const button = actionButton('', () => changePin(pinId ? 'rebind' : 'add',
          pinId ? {pin_id:pinId, start:hit.start} : {text:value, start:hit.start}));
        const mark = document.createElement('mark');
        mark.textContent = value;
        button.append('위치 ' + hit.start + ' · ' + hit.left, mark, hit.right);
        matches.append(button);
      }
    } catch {
      if (version === searchVersion) pinMessage.textContent = '위치를 찾지 못했습니다. 다시 시도하세요.';
    }
  }

  async function changePin(action, args) {
    if (pinBusy) return;
    pinBusy = true;
    clear();
    resetSearch();
    try {
      const result = await runCabinetExample({tool:'dint', packet:{...packet, pins}, pin_action:action, args});
      if (result.error) {
        pinMessage.textContent = result.error;
      } else {
        pins = result.pins;
        pinMessage.textContent = action === 'release' ? '고정을 해제했습니다.' : '선택한 위치를 고정했습니다.';
        storeDocument();
      }
    } catch {
      pinMessage.textContent = '고정 목록을 변경하지 못했습니다. 다시 시도하세요.';
    } finally {
      pinBusy = false;
      if (!editor.hidden) evaluateSelection();
    }
  }

  document.getElementById('pin-search').onsubmit = event => {
    event.preventDefault();
    find(pinText.value);
  };
  pinText.oninput = resetSearch;

  function clear() {
    revision++;
    approved = null;
    copy.disabled = true;
    text.hidden = true;
    text.textContent = '';
    preview.hidden = true;
    previewText.textContent = '';
    explanation.textContent = '';
    voice.replaceChildren();
    voice.hidden = true;
    feedback.textContent = '';
    retry.hidden = true;
    delete summary.dataset.exit;
    summary.textContent = '';
  }

  async function evaluateSelection() {
    clear();
    if (pinBusy) return;
    const version = revision;
    const keep = selectedIds();
    summary.textContent = '선택한 문장을 검사하는 중…';
    try {
      const result = await runCabinetExample({tool:'dint', packet:{...packet, pins}, keep});
      if (version !== revision) return;
      if (result.pins) {
        renderPins(result);
        storeDocument();
      }
      const verdict = ['대조 범위에서 사실 일치', '원문과 달라진 내용 발견', '사람의 확인 필요'][result.exit];
      summary.textContent = verdict + ' · 검사값 ' + result.exit;
      summary.dataset.exit = String(result.exit);
      for (const note of result.voice_notes || []) {
        const li = document.createElement('li');
        li.textContent = '‘' + note.phrase + '’ · ' + note.question;
        voice.append(li);
      }
      voice.hidden = !voice.childElementCount;
      if (result.exit === 0) {
        approved = result.verified_body;
        text.textContent = approved;
        text.hidden = false;
        copy.disabled = false;
      } else {
        if (typeof result.review_body === 'string') {
          previewText.textContent = result.review_body;
          preview.hidden = false;
        }
        const checks = result.preservation || result;
        const clauses = (checks.unknown || []).filter(s => s.startsWith('closed unparsed clause: '));
        const findings = result.exit === 2 && clauses.length
          ? ['원문과 대응을 확인할 구절', ...clauses.map(s => s.slice('closed unparsed clause: '.length))]
          : [...(checks.failures || []), ...(checks.unknown || [])];
        explanation.textContent = findings.join('\n');
      }
    } catch {
      if (version !== revision) return;
      summary.textContent = '검사기를 실행할 수 없습니다. 같은 선택으로 다시 시도하세요.';
      retry.hidden = false;
    }
  }

  function chooseMode(selection) {
    invalidate();
    editor.hidden = !selection;
    compareForm.hidden = selection;
    for (const mode of modes) {
      mode.setAttribute('aria-pressed', String((mode.value === 'select') === selection));
    }
    if (selection) evaluateSelection();
    else { clear(); resetSearch(); }
  }
  for (const mode of modes) mode.onclick = () => chooseMode(mode.value === 'select');
  rows.addEventListener('change', evaluateSelection);
  retry.onclick = evaluateSelection;
  copy.onclick = async () => {
    if (approved === null) return;
    const version = revision;
    try {
      await navigator.clipboard.writeText(approved);
      if (version === revision) feedback.textContent = '검증된 본문을 복사했습니다.';
    } catch {
      if (version === revision) feedback.textContent = '클립보드 접근이 제한되어 있습니다. 아래 검증된 본문을 선택해 복사하세요.';
    }
  };
  document.getElementById('dint-modes').hidden = false;
  chooseMode(true);
}
