'use strict';
const $ = id => document.getElementById(id);
const github = 'https://github.com/Jin-s-work/skill-cabinet/tree/main/';
const tools = {
  dint: ['Dint', '프로젝트 메모를 하나 고르세요. 자기소개서 문항을 바꾸면 같은 경험에서 첫 문장이 어떻게 달라지는지 볼 수 있습니다.', '두 문장 대조하기', 'skills/dint'],
  seme: ['Seme', '운영 메모에 물어볼 질문을 고르세요. 답을 열면 어떤 기록에서 나온 판단인지 따라갈 수 있습니다.', '답과 근거 보기', 'skills/seme'],
  submission: ['Parcel', '표지에서 Pine 팀의 발표본을 고르세요. 빠진 팀원 명단을 보완하면 두 파일을 ZIP으로 받을 수 있습니다.', '제출 항목 찾기', 'skills/parcel']
};
const address = new URL(location.href);
const route = address.searchParams.get('skill') || 'dint';
if (route === 'submission') {
  address.searchParams.set('skill', 'parcel');
  history.replaceState(null, '', address);
}
const tool = route === 'parcel' ? 'submission' : route;
let generation = 0, pending = false, pairs, seme;
async function read(path, json = false, options) {
  const res = await fetch('examples/' + path, options);
  if (!res.ok) throw Error();
  return json ? res.json() : res.text();
}
function projectLink(group, label, project, doc, active) {
  const link = document.createElement('a');
  const url = new URL(location.href);
  url.searchParams.set('project', project);
  if (doc) {
    url.searchParams.set('doc', doc);
    url.hash = 'dint-heading';
  } else {
    url.searchParams.delete('doc');
    url.searchParams.delete('question');
    url.hash = 'writing-desk';
  }
  link.href = url;
  link.textContent = label;
  if (active) link.setAttribute('aria-current', 'true');
  group.append(link);
}

function startWritingDesk(samples, useRadios = false) {
  const select = $('writing-example');
  samples.forEach(sample => select.add(new Option(sample.label, sample.id)));
  const requested = new URL(location.href).searchParams.get('question');
  if (samples.some(item => item.id === requested)) select.value = requested;
  function render() {
    const sample = samples.find(item => item.id === select.value);
    $('writing-title').textContent = sample.question;
    $('writing-note').textContent = sample.note;
    $('writing-source-label').textContent = sample.id === 'mail' ? '메일 초안' : '프로젝트 메모';
    $('writing-body').textContent = sample.body;
    $('writing-reason').textContent = sample.reason;
    $('writing-call').textContent = sample.id === 'mail'
      ? '“$dint 이 메일을 부드럽게 다듬어줘. 상대와의 거리감은 유지하고, 내가 부탁하는 일이 먼저 보이면 좋겠어.” 초안과 받는 사람을 함께 건네세요.'
      : '“$dint 이 문항에 답하는 자기소개서 한 문단을 써줘. 내가 한 일과 동료가 한 일을 구분하고, 메모에 없는 결과는 빼줘.” 문항과 프로젝트 메모를 함께 건네세요.';
  }
  select.onchange = () => {
    render();
    const url = new URL(location.href);
    url.searchParams.set('question', select.value);
    history.replaceState(null, '', url);
    for (const link of $('writing-documents').querySelectorAll('a')) {
      const href = new URL(link.href);
      href.searchParams.set('question', select.value);
      link.href = href;
    }
  };
  if (useRadios) {
    const group = $('writing-questions');
    for (const sample of samples) {
      const label = document.createElement('label');
      const radio = document.createElement('input');
      radio.type = 'radio';
      radio.name = 'writing-question';
      radio.value = sample.id;
      radio.checked = select.value === sample.id;
      radio.onchange = () => {
        select.value = sample.id;
        select.onchange();
      };
      label.append(radio, ' ' + sample.label);
      group.append(label);
    }
    $('writing-picker').hidden = true;
    group.hidden = false;
  }
  render();
  $('writing-desk').hidden = false;
}
function preset() {
  [$('source').value, $('body').value] = pairs[$('preset').value];
}
function requestData() {
  if (tool === 'dint') return {tool, source:$('source').value, body:$('body').value};
  if (tool === 'submission') return {tool, notice:$('notice').value};
  return {tool, kind:'question', question_id:$('question').value, questions:seme.questions(),
    model:seme.model(), with_model_id:true};
}
function show(result, modelId) {
  const lines = [];
  let title, summary, metadata, identifiers;
  if (tool === 'dint') {
    title = ['대조 범위에서 사실 일치', '원문과 달라진 내용 발견', '사람의 확인 필요'][result.exit];
    summary = result.exit === 1 ? '원문에서 맡은 사람, 행동, 숫자와 바뀐 문장을 대조해 보세요.' : result.exit === 2 ? '현재 검사 규칙으로는 두 문장의 의미 보존을 확정하기 어렵습니다.' : '지원하는 표현 범위에서 역할과 사실을 대조했습니다.';
    lines.push('경험 원문 · ' + $('source').value, '다듬은 문장 · ' + $('body').value);
  } else if (tool === 'seme') {
    ({title, summary, metadata, identifiers} = seme.answer(result, $('question').selectedOptions[0].textContent, modelId));
  } else {
    title = '찾은 제출 항목 ' + result.requirements.length + '건';
    summary = '원문과 대조해 준비할 자료를 확인하세요.';
    for (const q of result.questions || []) lines.push('확인할 내용 · ' + (q.question || q.message || q.code));
    if (!result.requirements.length && !lines.length) lines.push('필수 자료와 형식이 적힌 원문을 확인해 주세요.');
  }
  $('result-title').textContent = title;
  $('summary').textContent = summary;
  $('seme-question-id').hidden = Boolean(identifiers);
  $('result-reference').hidden = !identifiers;
  $('result-reference').textContent = identifiers || '';
  if (metadata) {
    const source = document.createElement('small');
    source.textContent = metadata;
    $('summary').append(source);
  }
  if (tool === 'submission') {
    const items = document.createElement('ol');
    for (const requirement of result.requirements) {
      const row = document.createElement('li');
      const name = document.createElement('strong');
      name.textContent = (({required:'필수',optional:'선택',conditional:'조건부'})[requirement.necessity] || '확인 필요') +
        ' · ' + (requirement.filename || requirement.url || requirement.subject);
      const source = document.createElement('p');
      source.textContent = requirement.evidence.map(e => e.line + '행 “' + e.quote + '”').join(' / ');
      row.append(name, source); items.append(row);
    }
    $('evidence').replaceChildren(items);
    for (const line of lines) {
      const paragraph = document.createElement('p'); paragraph.textContent = line; $('evidence').append(paragraph);
    }
  } else if (tool !== 'seme') $('evidence').replaceChildren(...lines.map(line => {const p = document.createElement('p');p.textContent = line;return p;}));
  const json = JSON.stringify(result, null, 2);
  const download = $('raw-download');
  if (download.hasAttribute('href')) URL.revokeObjectURL(download.href);
  download.href = URL.createObjectURL(new Blob([json], {type:'application/json'}));
  download.download = tool + '-result.json';
  $('raw').textContent = json;
  $('outcome').hidden = false;
  const target = tool === 'seme' ? $('result-title') : $('outcome');
  target.focus({preventScroll:true});
  target.scrollIntoView({block:tool === 'seme' ? 'start' : 'nearest'});
}
function invalidate() {
  const download = $('raw-download');
  if (download.hasAttribute('href')) {
    URL.revokeObjectURL(download.href);
    download.removeAttribute('href');
  }
  generation++;
  $('seme-question-id').hidden = false;
  $('result-reference').hidden = true;
  $('result-reference').textContent = '';
  seme?.close();
  pending = false;
  $('outcome').hidden = true;
  $('progress').textContent = '';
  $('run').disabled = false;
}
async function execute(event) {
  event?.preventDefault();
  if (pending) return;
  seme?.close();
  const token = ++generation;
  pending = true;
  $('run').disabled = true;
  $('outcome').hidden = true;
  $('progress').textContent = '검사기를 준비하고 입력을 처리하고 있습니다…';
  try {
    const result = await runCabinetExample(requestData());
    if (generation !== token) return;
    if (tool === 'seme') show(result.answer, result.model_id);
    else show(result);
    $('progress').textContent = '브라우저에서 실행 완료';
  } catch {
    if (generation === token) $('progress').textContent = '검사기를 실행할 수 없습니다. 연결을 확인하고 다시 눌러 주세요.';
  } finally {
    if (generation === token) {pending = false;$('run').disabled = false;}
  }
}
async function start() {
  if (!Object.hasOwn(tools, tool)) { $('startup').textContent = '목록에서 체험할 도구를 선택해 주세요.';return; }
  const [name, lead, action, path] = tools[tool];
  document.title = name + ' 체험 · Skill Cabinet';
  document.body.dataset.tool = tool;
  $('title').textContent = name;
  $('lead').textContent = lead;
  $('run').textContent = action;
  if (tool === 'submission') {
    $('source-link').href = 'parcel.zip?v=names2';
    $('source-link').textContent = 'Parcel 스킬 받기';
  } else $('source-link').href = github + path;
  for (const panel of document.querySelectorAll('[data-panel]')) {
    panel.hidden = panel.dataset.panel !== tool;
    for (const control of panel.querySelectorAll('textarea,select')) control.disabled = panel.hidden;
  }
  if (tool === 'dint') {
    const [clauses, packet, peer, projects] = await Promise.all(
      ['pairs.json', 'packet.json', 'peer_credit.json', 'dint-projects.json'].map(name => read(name, true))
    );
    const params = new URL(location.href).searchParams;
    const key = Object.hasOwn(projects, params.get('project')) ? params.get('project') : 'book';
    const project = projects[key];
    projectLink($('writing-projects'), '반납 장부', 'book', null, key === 'book');
    for (const [id, entry] of Object.entries(projects)) {
      projectLink($('writing-projects'), entry.label, id, null, id === key);
    }
    let editing = packet;
    let storageKey;
    if (project) {
      startWritingDesk(Object.entries(project.questions).map(([id, q]) => ({...q, id, note:project.note})), true);
      const doc = Object.hasOwn(project.documents, params.get('doc')) ? params.get('doc') : 'mail';
      for (const [id, label] of Object.entries(project.documents)) {
        projectLink($('writing-documents'), label, key, id, id === doc);
      }
      $('writing-documents').hidden = false;
      $('editing-document').textContent = project.label + ' · ' + project.documents[doc];
      $('editing-document').hidden = false;
      editing = await read(key + '-' + doc + '.json', true);
      storageKey = 'dint.' + key + '.' + doc + '.pins.v1';
    } else {
      startWritingDesk(await read('writing-desk.json', true));
    }
    pairs = {...clauses, peer_paragraph: [packet.facts, peer.body]};
    preset();
    $('preset').addEventListener('change', preset);
    await startDintSelection(editing, $('comparison'), storageKey);
  }
  if (tool === 'submission') {
    $('notice').value = await read('notice.txt');
    startParcelExample();
  }
  if (tool === 'seme') {
    $('ontology-call').hidden = false;
    seme = await startSemeReview({read, invalidate, execute});
  }
  function inputChanged(event) {
    if (!event.target.closest('#relation-book, #equipment-versions')) invalidate();
  }
  $('experiment').oninput = inputChanged;
  $('experiment').onchange = inputChanged;
  $('experiment').onsubmit = execute;
  $('activity').hidden = false;
  $('startup').hidden = true;
}
start().catch(() => {$('startup').textContent = '예제를 읽을 수 없습니다. 페이지를 다시 열어 주세요.';});
