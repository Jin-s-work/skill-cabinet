'use strict';

async function startSemeReview({read, invalidate, execute}) {
  const id = name => document.getElementById(name);
  const sample = id('seme-sample');
  const panel = id('seme-review');
  const history = id('seme-history');
  const models = new Map();
  const isEquipment = key => key === 'equipment' || key.startsWith('equipment-');
  const equipment = () => isEquipment(sample.value);
  const fileKey = 'equipment-file';
  const locatorBases = new Map([['locator', 'club'], ['equipment-locator', 'equipment']]);
  const baselineKey = key => locatorBases.get(key) || key;
  let openRequest = 0;
  let fileId = '';
  const caseKey = 'local-case';
  const readOnly = () => sample.value === fileKey || sample.value === caseKey;
  const domain = () => sample.value === caseKey ? caseKey : equipment() ? 'equipment' : 'club';
  const domains = {};
  function questionsFile(key) {
    return isEquipment(key) ? 'equipment-questions.json' : 'questions.json';
  }
  await Promise.all(['club','equipment'].map(async key => {
    const [questions, memo] = await Promise.all([read(questionsFile(key), true),
      read(key === 'club' ? 'memo.txt' : 'equipment-memo.txt')]);
    domains[key] = {questions, memo};
  }));
  const extraMemo = await read('club-conflict.txt');
  const questions = () => domains[domain()].questions;
  await Promise.all(Array.from(sample.options, async option => {
    models.set(option.value, await read(option.value + '.json', true));
  }));
  const model = () => models.get(sample.value);
  const initialLocatorDrafts = new Set(locatorBases.keys());
  const drafts = new Set(initialLocatorDrafts);
  const comparison = startSemeComparison({sample, model, read, questionsFile, baselineKey, download, restore:async (key, base) => {
    drafts.delete(key);
    initialLocatorDrafts.delete(key);
    models.set(key, base);
    invalidate();
    displayHistory();
    await execute();
    if (sample.value === key && model() === base) id('progress').textContent = '후보를 취소했습니다. 현재 기준 모델로 질문을 실행했습니다.';
  }});
  const names = {from:'원본 녹음', listed:'등록된 순서', partOf:'속한 행사', eligible:'재생 후보', played:'실제 재생'};
  const decisions = {confirm:'원문과 일치', correct:'연결 정정', defer:'검토 보류'};
  const label = key => model().entities[key].labels.join(' / ') + ' (' + key + ')';
  const relation = key => {
    const name = model().predicate_labels?.[key] || (sample.value !== caseKey && names[key]);
    return name ? name + ' (' + key + ')' : key;
  };
  const cite = c => c.source + ' · ' + c.locator + ' · “' + c.quote + '”';
  const activeName = () => sample.selectedOptions[0].textContent;
  const version = () => {
    if (readOnly()) return activeName() + ' · 읽기 전용';
    const log = model().seme_reviews || [];
    return activeName() + (log.length ? ' · 검토 사본 ' + log.length + '회 · ' + log.at(-1).fact_id : drafts.has(sample.value) ? ' · 수정 후보' : ' · 시작 모델');
  };
  const node = (tag, text) => {
    const el = document.createElement(tag);
    el.textContent = text;
    return el;
  };
  let revision = 0;
  let inspected, opener;

  function close() {
    revision++;
    inspected = null;
    opener = null;
    panel.hidden = true;
  }

  const library = id('seme-library');
  const relationKey = id('relation-key');
  const description = id('relation-description');
  let relationRequest = 0;
  async function describe() {
    const request = ++relationRequest;
    if (!library.open) return;
    const active = model();
    description.textContent = '관계를 읽고 있습니다.';
    try {
      const option = relationKey.selectedOptions[0];
      if (!option) { description.textContent = '등록된 관계와 개체가 없습니다.'; return; }
      const entity = option.dataset.entity;
      const r = await runCabinetExample({tool:'seme', model:active, kind:entity === undefined ? 'describe' : 'related', args:[entity ?? option.value]});
      if (request !== relationRequest || active !== model()) return;
      const signature = node('p', entity !== undefined ? label(entity) + ' · ' + r.type + ' · 직접 연결 ' + r.facts.length + '건' : '주어 타입 ' + r.subject_type + ' → ' + relation(r.predicate) + ' → 대상 타입 ' + r.object_type);
      signature.className = 'signature';
      description.replaceChildren(signature);
      for (const f of r.facts) {
        const quote = node('blockquote', '');
        addCitation(quote, f.citation);
        const direction = {incoming:'들어오는 관계', outgoing:'나가는 관계', self:'자기 참조'}[f.direction];
        description.append(node('p', [f.id, direction, f.conflict && '근거 충돌'].filter(Boolean).join(' · ') + ' · ' + label(f.subject) + ' → ' + relation(f.predicate) + ' → ' + label(f.object) +
          ' · ' + (f.approved ? (f.value ? '확인된 참' : '명시적 거짓') : '확인 전 사실 · 기재값 ' + (f.value ? '참' : '거짓'))), quote);
      }
      if (!r.facts.length) description.append(node('p', '등록된 직접 사실이 없습니다.'));
      for (const rule of r.rules || []) {
        const quote = node('blockquote', '');
        addCitation(quote, rule.citation);
        description.append(node('p', rule.id + ' · ' + relation(rule.left) + ' + ' +
          relation(rule.right) + ' → ' + relation(rule.then) + (rule.approved ? ' · 확인된 규칙' : ' · 확인 전 규칙')), quote);
      }
    } catch {
      if (request === relationRequest) description.textContent = '관계를 읽지 못했습니다. 자료집을 다시 열어 주세요.';
    }
  }
  relationKey.onchange = describe;
  function openLibrary() {
    if (!library.open) {
      library.showModal();
      library.scrollTop = 0;
      describe();
    }
  }
  id('open-library').onclick = openLibrary;
  id('close-library').onclick = () => library.close();
  function displayHistory() {
    const priorEntity = relationKey.selectedOptions[0]?.dataset.entity;
    const prior = Object.hasOwn(model().predicates, relationKey.value) ? relationKey.value :
      sample.value === caseKey ? Object.keys(model().predicates)[0] : equipment() ? 'returned' : 'partOf';
    const relations = document.createElement('optgroup'), entities = document.createElement('optgroup');
    relations.label = '관계별로 읽기';
    entities.label = '개체별로 읽기';
    for (const key of Object.keys(model().predicates)) relations.append(new Option(relation(key), key));
    for (const key of Object.keys(model().entities)) {
      const option = new Option(label(key) + ' · ' + key, 'entity:' + key);
      option.dataset.entity = key;
      entities.append(option);
    }
    relationKey.replaceChildren(relations, entities);
    if (prior !== undefined) relationKey.value = prior;
    if (priorEntity !== undefined && Object.hasOwn(model().entities, priorEntity)) {
      Array.from(entities.children).find(option => option.dataset.entity === priorEntity).selected = true;
    }
    describe();
    comparison.reset(drafts.has(sample.value));
    const task = id('seme-task');
    const instructions = {
      'equipment-mismatch': drafts.has(sample.value) ? '등록 질문 전후 비교에서 바뀐 답과 인수표를 확인하세요.' :
        '녹음기 반납을 물어본 뒤 B4 검토를 열고, 연결된 장비와 창구 인수표 E7의 장비를 대조하세요.',
      'equipment-locator': drafts.has(sample.value) ? '등록 질문 전후 비교에서 카메라의 두 인용을 펼쳐 위치를 대조하세요.' : ''
    };
    task.textContent = instructions[sample.value] || '';
    task.hidden = !task.textContent;
    id('equipment-versions').hidden = !equipment();
    const baseLink = id('equipment-base');
    baseLink.hidden = sample.value === fileKey;
    if (equipment() && !baseLink.hidden) baseLink.href = 'examples/' + baselineKey(sample.value) + '.json';
    const log = readOnly() ? [] : model().seme_reviews || [];
    history.hidden = !log.length;
    id('review-log').replaceChildren(...log.map(entry => {
      const format = fact => [fact.s, fact.p, fact.o, fact.source].join(' / ');
      const change = entry.decision === 'correct' ? format(entry.before) + ' → ' + format(entry.after) : format(entry.after);
      return node('li', decisions[entry.decision] + ' · ' + entry.fact_id + ' · ' + change +
        ' · ' + entry.reason + ' · 기준 모델 SHA-256 ' + entry.base_model);
    }));
    const lines = domains[domain()].memo.trimEnd().split(/\r\n|[\n\r]/);
    if (sample.value === 'conflict') lines.push(...extraMemo.trimEnd().split('\n'));
    const passage = id('memo');
    passage.replaceChildren();
    for (const line of lines) {
      const span = node('span', line);
      const match = /^(\S+) \| (.*)$/.exec(line);
      if (match) {
        span.id = 'memo-' + match[1];
        span.dataset.quote = match[2];
        span.tabIndex = -1;
      }
      passage.append(span, '\n');
    }
    const firstLine = passage.querySelector('[data-quote]');
    id('memo-excerpt').textContent = firstLine?.dataset.quote || '';
    id('memo-position').textContent = firstLine ? firstLine.id.slice(5) : '';
    id('memo-name').textContent = sample.value === caseKey ? domains[caseKey].title : equipment() ? '장비실 예약 장부' : '소리엽서 운영 메모';
  }

  function options(select, entries, current) {
    select.replaceChildren(...entries.map(([key, text]) => new Option(text, key)));
    if (entries.some(([key]) => key === current)) select.value = current;
  }
  function endpoints(subject, object) {
    const types = inspected.predicates[id('review-p').value];
    for (const [field, type, current] of [['s', types[0], subject], ['o', types[1], object]]) {
      options(id('review-' + field), inspected.choices_by_type[type].map(key => [key, label(key)]), current);
    }
  }
  function selectedQuote() {
    id('review-quote').textContent = cite(inspected.sources.find(c => c.source === id('review-source').value));
  }

  async function openFact(key, button) {
    close();
    const ticket = revision;
    let info;
    try {
      info = await runCabinetExample({tool:'seme', model:model(), review_action:'inspect', fact_id:key});
    } catch {
      if (ticket === revision) id('progress').textContent = '사실을 열 수 없습니다. 사실 ID를 다시 선택하세요.';
      return;
    }
    if (ticket !== revision) return;
    inspected = info;
    opener = button;
    const f = info.fact;
    id('review-heading').textContent = key + ' · 사실 검토';
    id('review-triple').textContent = label(f.s) + ' → ' + relation(f.p) + ' → ' + label(f.o) + ' · ' + (f.value ? '참' : '명시적 거짓');
    id('review-citation').textContent = cite(info.citation);
    id('review-base').textContent = version() + ' · 구조 검사 통과 · 기준 모델 SHA-256 ' + info.base_model;
    id('review-form').reset();
    id('review-fields').hidden = true;
    options(id('review-p'), Object.keys(info.predicates).map(k => [k,relation(k)]), f.p);
    endpoints(f.s, f.o);
    options(id('review-source'), info.sources.map(c => [c.source, c.source + ' · ' + c.locator]), f.source);
    selectedQuote();
    id('review-message').textContent = '';
    panel.hidden = false;
    id('review-heading').focus();
  }

  function addCitation(row, citation, actions) {
    if (actions) {
      const quote = node('blockquote', '“' + citation.quote + '”');
      row.append(quote);
    } else row.append(document.createTextNode(cite(citation)));
    const target = id('memo-' + citation.source);
    if (!target || !target.dataset.quote?.includes(citation.quote)) {
      if (actions) actions.append(node('small', citation.source + ' · ' + citation.locator));
      return;
    }
    const link = node('a', citation.source === 'X1' ? '추가 기록 X1 열기' : '기준 메모 ' + citation.source + ' 열기');
    if (actions) {
      link.textContent = citation.locator.includes(citation.source)
        ? citation.locator + ' 열기' : citation.source + ' · ' + citation.locator + ' 열기';
    }
    link.href = '#' + target.id;
    link.onclick = event => {
      event.preventDefault();
      openLibrary();
      target.focus();
    };
    (actions || row).append(' ', link);
  }

  function answer(result, question, modelId) {
    const evidence = id('evidence');
    evidence.replaceChildren();
    const pending = result.pending_facts || [];
    const titles = {ambiguous:'모호한 별칭 · 문맥이 필요합니다', conflict:'충돌 · 참과 거짓의 근거가 함께 있습니다',
      unknown:pending.length ? '확인 전 사실 · 판정 보류' : '자료 부족 · 기록에서 확인할 수 없습니다',
      supported:result.value === false ? '명시적 거짓 · 반대 기록이 있습니다' : result.value === true ? '답은 참입니다' : '근거를 찾았습니다'};
    if (result.candidates?.length) {
      evidence.append(node('p', '해당하는 개념 · ' + result.candidates.map(label).join(', ')));
      if (result.status === 'ambiguous') evidence.append(node('p', '어느 뜻인지 좁히려면 이 표현이 나온 문맥이 필요합니다.'));
    }
    const aliasPassages = new Map();
    for (const origin of result.label_evidence || []) {
      if (!aliasPassages.has(origin.source)) aliasPassages.set(origin.source, {origin, names:[]});
      aliasPassages.get(origin.source).names.push(label(origin.entity));
    }
    for (const {origin, names} of aliasPassages.values()) {
      const row = node('p', '별칭 용례 · ' + names.join(', ') + ' · ');
      addCitation(row, origin);
      evidence.append(row);
    }
    for (const citation of result.evidence || []) {
      const row = node('p', '문맥에서 가리키는 대상 · ');
      addCitation(row, citation);
      evidence.append(row);
    }
    for (const fact of pending) {
      const row = node('p', fact.id + ' · ' + label(fact.subject) + ' → ' + relation(fact.predicate) +
        ' → ' + label(fact.object) + ' · ' + (!fact.fact_confirmed ? '연결 확인 전' : '출처 확인 전') +
        ' · 기재값 ' + (fact.value ? '참' : '거짓') + ' · 판정에서 제외');
      row.append(document.createElement('br'));
      addCitation(row, fact.citation);
      evidence.append(row);
    }
    if (result.status === 'unknown' && !pending.length) {
      const [subject, predicate, obj] = result.query || [];
      const needed = sample.value === caseKey ? '‘' + relation(predicate) + '’ 여부를 적은 원문' : {played:'실제 재생 여부가 적힌 재생 기록', eligible:'후보 포함·제외 또는 행사의 순서 배정 기록',
        returned:'해당 장비의 반납 여부가 적힌 인수 기록'}[predicate] || '해당 관계를 확인할 운영 기록';
      evidence.append(node('p', subject ? label(subject) + ' · ' + label(obj) + '에 대해 ' + needed + '이 필요합니다.' : '이 표현이 나온 문장과 지시 대상이 필요합니다.'));
    }
    for (const proof of result.proofs || []) {
      const group = node('section', '');
      group.className = 'proof';
      group.append(node('h3', (proof.value ? '참 근거' : '거짓 근거') + (proof.rule ? ' · 규칙 ' + proof.rule : ' · 직접 사실')));
      const steps = node('ol', '');
      for (const step of proof.steps) {
        const row = node('li', '');
        const head = node('div', '');
        head.className = 'proof-relation';
        const actions = node('div', '');
        actions.className = 'proof-actions';
        addCitation(row, step.citation, actions);
        if (step.kind === 'fact') {
          head.append(node('strong', step.labels.join(' → ')));
          if (readOnly()) head.append(node('small', step.id));
          else {
            const button = node('button', step.id + ' 검토');
            button.type = 'button';
            button.onclick = () => openFact(step.id, button);
            actions.append(button);
          }
        } else {
          const [left, right, conclusion] = step.labels;
          head.append(node('strong', left + ' + ' + right + ' → ' + conclusion), node('small', step.id));
        }
        row.append(head, actions);
        steps.append(row);
      }
      group.append(steps);
      evidence.append(group);
    }
    return {title:titles[result.status], summary:question, metadata:version(), identifiers:'질문 ID · ' + result.question_id + ' / 모델 · ' + modelId.slice(0, 12)};
  }

  async function change(action, decision) {
    const ticket = revision;
    const submit = action === 'undo' ? id('review-undo') : id('review-save');
    comparison.reset(drafts.has(sample.value));
    submit.disabled = true;
    try {
      const updated = await runCabinetExample({tool:'seme', model:model(), review_action:action, decision});
      if (ticket !== revision) return;
      models.set(sample.value, updated);
      if (updated.seme_reviews?.length || initialLocatorDrafts.has(sample.value)) drafts.add(sample.value);
      else drafts.delete(sample.value);
      invalidate();
      displayHistory();
      await execute();
    } catch (error) {
      if (ticket === revision) {
        const message = String(error.message).split('\n').find(line => line.includes('ModelError:'));
        (action === 'undo' ? id('progress') : id('review-message')).textContent =
          message ? message.split('ModelError:').pop().trim() : '검토를 적용할 수 없습니다. 입력을 확인하고 다시 시도하세요.';
      }
    } finally {
      submit.disabled = false;
    }
  }
  id('review-p').onchange = () => endpoints(id('review-s').value, id('review-o').value);
  id('review-source').onchange = selectedQuote;
  id('review-decision').onchange = () => { id('review-fields').hidden = id('review-decision').value !== 'correct'; };
  id('review-close').onclick = () => { const button = opener; close(); button?.focus(); };
  id('review-form').onsubmit = event => {
    event.preventDefault();
    if (!inspected || id('review-save').disabled) return;
    const decision = {fact_id:inspected.fact_id, decision:id('review-decision').value, reason:id('review-reason').value};
    if (decision.decision === 'correct') Object.assign(decision, {subject:id('review-s').value,
      predicate:id('review-p').value, object_id:id('review-o').value, source:id('review-source').value});
    change('decide', decision);
  };
  id('review-undo').onclick = () => change('undo');
  function download(dataModel, filename) {
    const data = new Blob([JSON.stringify(dataModel, null, 2) + '\n'], {type:'application/json'});
    const url = URL.createObjectURL(data);
    const a = document.createElement('a');
    a.download = filename; a.href = url; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  id('review-download').onclick = () => download(model(), 'seme-' + sample.value + '-reviewed.json');
  const question = id('question');
  function selectQuestions(requested) {
    const initial = {'f4-fall':'fall-eligible', pending:'short-listed', equipment:'reserve-recorder',
      'equipment-mismatch':'return-recorder', 'equipment-locator':'return-camera', 'equipment-file':'return-camera'}[sample.value] || 'spring-eligible';
    const entries = questions().map(q => [q.id, q.label]);
    options(question, entries, entries.some(([key]) => key === requested) ? requested : initial);
    id('current-question').textContent = question.selectedOptions[0]?.textContent || '';
    id('seme-question-id').textContent = '질문 ID · ' + question.value;
  }
  function updateAddress() {
    const url = new URL(location.href);
    if (readOnly()) {
      url.searchParams.delete('sample');
      url.searchParams.delete('question');
      window.history.replaceState(null, '', url);
      return;
    }
    url.searchParams.set('sample', sample.value);
    url.searchParams.set('question', question.value);
    window.history.replaceState(null, '', url);
  }
  function versionMessage() {
    id('version-message').textContent = sample.value === fileKey ? '읽기 전용 · 모델 SHA-256 ' + fileId :
      '파일을 열면 이 탭에서 같은 질문으로 답과 근거를 다시 읽을 수 있습니다.';
  }
  id('case-file').onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    event.target.value = '';
    const ticket = ++openRequest;
    const message = id('case-message');
    message.textContent = '자료를 열고 있습니다.';
    try {
      const result = await runCabinetExample({tool:'seme', kind:'open_case', text:await file.text()});
      if (ticket !== openRequest) return;
      if (result.error) {
        message.textContent = '사례 파일을 확인하세요. ' + result.error;
        return;
      }
      let option = Array.from(sample.options).find(item => item.value === caseKey);
      if (!option) { option = new Option('', caseKey); sample.add(option); }
      option.textContent = result.title;
      domains[caseKey] = {title:result.title, questions:result.questions, memo:result.memo};
      models.set(caseKey, result.model);
      sample.value = caseKey;
      invalidate();
      selectQuestions();
      updateAddress();
      displayHistory();
      message.textContent = result.title + ' · 질문 ' + result.questions.length + '개를 열었습니다.';
      await execute();
    } catch {
      if (ticket === openRequest) message.textContent = '자료를 열 수 없습니다. JSON 파일과 검사기 연결을 확인하세요.';
    }
  };
  id('equipment-file').onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    event.target.value = '';
    const ticket = ++openRequest;
    try {
      const result = await runCabinetExample({tool:'seme', kind:'open_version', text:await file.text(),
        questions:domains.equipment.questions});
      if (ticket !== openRequest) return;
      const previousQuestion = question.value;
      let option = Array.from(sample.options).find(item => item.value === fileKey);
      if (!option) {
        option = new Option('', fileKey);
        sample.querySelector('optgroup[label="장비실"]').append(option);
      }
      option.textContent = file.name;
      fileId = result.model_id;
      models.set(fileKey, result.model);
      sample.value = fileKey;
      invalidate();
      selectQuestions(previousQuestion);
      displayHistory();
      versionMessage();
      await execute();
    } catch {
      if (ticket === openRequest) id('version-message').textContent = '이 파일을 열 수 없습니다. 장비 장부의 모델 JSON을 선택하세요.';
    }
  };
  sample.onchange = () => {
    openRequest++;
    id('case-message').textContent = '';
    versionMessage();
    selectQuestions();
    updateAddress();
    displayHistory();
  };
  question.onchange = () => {
    id('current-question').textContent = question.selectedOptions[0]?.textContent || '';
    id('seme-question-id').textContent = '질문 ID · ' + question.value;
    updateAddress();
  };
  const requested = new URL(location.href).searchParams;
  if (models.has(requested.get('sample'))) sample.value = requested.get('sample');
  selectQuestions(requested.get('question'));
  displayHistory();
  return {model, questions, answer, close};
}
