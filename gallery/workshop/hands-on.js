'use strict';
const $ = id => document.getElementById(id);
const github = 'https://github.com/Jin-s-work/skill-cabinet/tree/main/';
const tools = {
  dint: ['Dint', '경험 원문과 고쳐 쓴 문장을 나란히 놓고, 누가 한 일인지와 성과 수치가 보존됐는지 확인하세요.', '두 문장 대조하기', 'skills/dint'],
  seme: ['Seme', '소리엽서 동아리에서 어떤 녹음이 봄 청음회 후보인지 묻고, 답을 뒷받침하는 운영 메모를 따라가세요.', '질문에 답하기', 'skills/seme'],
  submission: ['제출 꾸러미', '교육 프로젝트 공지를 붙여 넣으면 제출할 자료마다 형식과 근거 문장을 찾습니다.', '제출 항목 찾기', 'skills/submission-bundle']
};
const tool = new URL(location.href).searchParams.get('skill') || 'dint';
const questions = [
  ['짧은 편집본은 봄 청음회 후보인가요?', 'ask', 'short', 'eligible', 'spring'],
  ['그 파일을 봄 청음회에서 실제로 재생했나요?', 'ask', 'short', 'played', 'spring'],
  ['긴 편집본도 봄 청음회 후보인가요?', 'ask', 'long', 'eligible', 'spring'],
  ['문맥 없이 ‘종’이라고 하면 무엇인가요?', 'resolve', '종'],
  ['소리 목록에서 ‘종’이라고 하면 무엇인가요?', 'resolve', '종', 'L6']
];
let generation = 0, pending = false, pairs, entities;
async function read(path, json = false) {
  const res = await fetch('examples/' + path);
  if (!res.ok) throw Error();
  return json ? res.json() : res.text();
}
function preset() {
  [$('source').value, $('body').value] = pairs[$('preset').value];
}
function requestData() {
  if (tool === 'dint') return {tool, source:$('source').value, body:$('body').value};
  if (tool === 'submission') return {tool, notice:$('notice').value};
  const [,kind,...args] = questions[Number($('question').value)];
  return {tool, kind, args};
}
function show(result) {
  const lines = [];
  let title, summary;
  if (tool === 'dint') {
    title = ['대조 범위에서 사실 일치', '원문과 달라진 내용 발견', '사람의 확인 필요'][result.exit];
    summary = result.exit === 1 ? '원문에서 맡은 사람, 행동, 숫자와 바뀐 문장을 대조해 보세요.' : result.exit === 2 ? '현재 검사 규칙으로는 두 문장의 의미 보존을 확정하기 어렵습니다.' : '지원하는 표현 범위에서 역할과 사실을 대조했습니다.';
    lines.push('경험 원문 · ' + $('source').value, '다듬은 문장 · ' + $('body').value);
  } else if (tool === 'seme') {
    const names = (result.candidates || []).map(id => entities[id].labels[0]);
    title = result.status === 'ambiguous' ? '문맥이 더 필요합니다' : result.status === 'unknown' ? '기록에서 확인할 수 없습니다' : result.value === false ? '제외됐다는 근거가 있습니다' : '근거를 찾았습니다';
    summary = names.length ? '해당하는 개념 · ' + names.join(', ') : questions[Number($('question').value)][0];
    const citations = [...(result.evidence || []), ...(result.proofs || []).flatMap(p => p.sources)];
    for (const e of new Map(citations.map(c => [c.source, c])).values()) lines.push(e.source + ' · ' + e.quote);
    if (!citations.length) lines.push('이 질문에 결론을 내릴 만한 근거가 기록에 없습니다.');
  } else {
    title = '찾은 제출 항목 ' + result.requirements.length + '건';
    summary = '원문과 대조해 준비할 자료를 확인하세요.';
    for (const r of result.requirements) {
      const status = ({required:'필수',optional:'선택',conditional:'조건부'})[r.necessity] || '확인 필요';
      lines.push(status + ' · ' + (r.filename || r.url || r.subject) + ' — ' + r.evidence.map(e => e.line + '행 “' + e.quote + '”').join(' / '));
    }
    for (const q of result.questions || []) lines.push('확인할 내용 · ' + (q.question || q.message || q.code));
    if (!lines.length) lines.push('필수 자료와 형식이 적힌 원문을 확인해 주세요.');
  }
  $('result-title').textContent = title;
  $('summary').textContent = summary;
  $('evidence').replaceChildren(...lines.map(line => {const p = document.createElement('p');p.textContent = line;return p;}));
  $('raw').textContent = JSON.stringify(result, null, 2);
  $('outcome').hidden = false;
  $('outcome').focus({preventScroll:true});
  $('outcome').scrollIntoView({block:'nearest'});
}
function invalidate() {
  generation++;
  pending = false;
  $('outcome').hidden = true;
  $('progress').textContent = '';
  $('run').disabled = false;
}
async function execute(event) {
  event.preventDefault();
  if (pending) return;
  const token = ++generation;
  pending = true;
  $('run').disabled = true;
  $('outcome').hidden = true;
  $('progress').textContent = '검사기를 준비하고 입력을 처리하고 있습니다…';
  try {
    const result = await runCabinetExample(requestData());
    if (generation !== token) return;
    show(result);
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
  $('title').textContent = name;
  $('lead').textContent = lead;
  $('run').textContent = action;
  $('source-link').href = github + path;
  document.querySelector('[data-tool="' + tool + '"]').setAttribute('aria-current', 'page');
  for (const panel of document.querySelectorAll('[data-panel]')) {
    panel.hidden = panel.dataset.panel !== tool;
    for (const control of panel.querySelectorAll('textarea,select')) control.disabled = panel.hidden;
  }
  if (tool === 'dint') {pairs = await read('pairs.json', true);preset();$('preset').addEventListener('change', preset);}
  if (tool === 'submission') $('notice').value = await read('notice.txt');
  if (tool === 'seme') {
    const [memo, model] = await Promise.all([read('memo.txt'), read('club.json', true)]);
    $('memo').textContent = memo;entities = model.entities;
    questions.forEach(([q], i) => $('question').add(new Option(q, i)));
  }
  $('experiment').oninput = invalidate;
  $('experiment').onchange = invalidate;
  $('experiment').onsubmit = execute;
  $('activity').hidden = false;
  $('startup').hidden = true;
}
start().catch(() => {$('startup').textContent = '예제를 읽을 수 없습니다. 페이지를 다시 열어 주세요.';});
