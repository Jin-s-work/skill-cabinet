'use strict';

(async function () {
  const el = id => document.getElementById(id);
  const say = text => { el('status').textContent = text; };
  const node = (tag, text) => {
    const element = document.createElement(tag);
    element.textContent = text;
    return element;
  };
  let py;
  try {
    const runtime = new URL('runtime/0.27.7/', location.href).href;
    py = await loadPyodide({indexURL:runtime, stdout:()=>{}, stderr:()=>{}});
    py.FS.mkdir('/parcel');
    const assets = ['requirements', 'candidates', 'bundle', 'parcel_personal'];
    await Promise.all(assets.concat('pypdf-6.21.4.zip').map(async name => {
      const pdf = name.endsWith('.zip');
      const version = {candidates:'?v=csv1', requirements:'?v=names2', bundle:'?v=names2', parcel_personal:'?v=csv1'};
      const response = await fetch(pdf ? 'vendor/' + name : 'engine/' + name + '.txt' + (version[name] || ''));
      if (!response.ok) throw Error('asset');
      py.FS.writeFile('/parcel/' + name + (pdf ? '' : '.py'), new Uint8Array(await response.arrayBuffer()));
    }));
    py.runPython("import sys, json\nsys.path[:0] = ['/parcel', '/parcel/pypdf-6.21.4.zip']\nfrom parcel_personal import inspect, review, write_member, OUTPUT, ZipFile");
    // Once initialized, the page cannot connect even to its own server.
    const seal = document.createElement('meta');
    seal.httpEquiv = 'Content-Security-Policy';
    seal.content = "connect-src 'none'; script-src 'none'; style-src 'none'; worker-src 'none'";
    document.head.append(seal);
  } catch {
    el('loading').textContent = '검사기를 열지 못했습니다. 인터넷 연결을 확인하고 새로고침해 주세요.';
    return;
  }

  let original = new Map(), additions = new Map(), choices = new Map(), files = new Map();
  let inspected = [], lastRows = [], lastPlan = null, revision = 0, noticeRevision = 0, readingNotice = false;
  // Textareas normalize CRLF. Analyze the decoded file verbatim until the user edits it.
  let importedNotice = null;
  const cache = new WeakMap();
  const memberNames = new Map();
  const statuses = {missing:'필수 자료 누락', needs_selection:'직접 선택하세요', selected:'선택됨',
    optional_excluded:'선택 자료 · 기본 제외', not_applicable:'해당 없음', condition_pending:'프로젝트 유형 확인 필요',
    unsupported:'지원하는 요구 형식인지 원문 확인 필요', needs_reconfirm:'파일이 달라졌습니다. 다시 선택하세요.'};
  const mib = 1024 * 1024;
  function revoke() {
    const a = el('download');
    if (a.hasAttribute('href')) URL.revokeObjectURL(a.href);
    a.removeAttribute('href'); a.hidden = true;
  }
  function invalidate() {
    ++revision; revoke(); lastPlan = null; el('build').disabled = true;
    el('members').replaceChildren(); el('planStatus').textContent = '';
    return revision;
  }
  function scanEnabled() {
    el('scan').disabled = readingNotice || !el('notice').value.trim();
  }
  function clearReview() {
    invalidate(); choices.clear(); memberNames.clear(); inspected = []; el('review').hidden = true;
    el('team').value = 'unknown'; el('items').replaceChildren(); say(''); scanEnabled();
  }
  function safePath(path) {
    return path && !/[\\:\x00-\x1f]/.test(path) && path.split('/').every(s => s && !s.startsWith('.'));
  }
  function sourceFiles() { return new Map([...original, ...additions]); }
  function listExtras() {
    el('extras').replaceChildren();
    for (const path of additions.keys()) {
      const li = node('li', path);
      const remove = node('button', '보완 취소');
      remove.type = 'button'; remove.setAttribute('aria-label', path + ' 보완 취소');
      remove.onclick = () => { additions.delete(path); listExtras(); scan(); };
      li.append(remove); el('extras').append(li);
    }
  }
  function call(code, args) {
    py.globals.set('params', JSON.stringify(args));
    try { return JSON.parse(py.runPython('json.dumps(' + code + ', ensure_ascii=False)')); }
    finally { py.globals.delete('params'); }
  }
  function packingChoices() {
    const result = {};
    if (el('zipName').value) result.name = el('zipName').value;
    if (el('zipRoot').checked) result.prefix = '.';
    else if (el('zipPrefix').value) result.prefix = el('zipPrefix').value;
    return result;
  }
  function showPacking(plan) {
    const refs = el('packRules');
    refs.replaceChildren();
    for (const rule of plan.packing_rules) {
      refs.append(node('p', '안내 ' + rule.evidence.line + '행 · ' + rule.evidence.quote));
    }
    if (!plan.packing_rules.length) refs.append(node('p', '안내에서 ZIP 이름과 내부 경로를 지정하지 않았습니다.'));
    if (plan.pack?.kind !== 'zip') { el('packSummary').textContent = ''; return; }
    const origin = key => plan.packing_rules.some(rule=>Object.hasOwn(rule,key)) ? '안내' : '직접 지정';
    el('packSummary').textContent = 'ZIP 이름 (' + origin('name') + ') ' + plan.pack.name +
      ' · 내부 경로 (' + origin('prefix') + ') ' + (plan.pack.prefix || 'ZIP 최상위');
  }
  function currentReview() {
    return call('review(*json.loads(params))', [importedNotice ?? el('notice').value, inspected,
      Object.fromEntries(choices), el('team').value, packingChoices(), Object.fromEntries(memberNames)]);
  }
  function nameInput(group, row) {
    const field = document.createElement('input');
    field.id = 'member-' + row.id; field.type = 'text'; field.autocomplete = 'off'; field.spellcheck = false;
    field.value = memberNames.get(row.id) || '';
    const label = node('label', 'ZIP 안의 파일명 · ' + row.subject);
    label.htmlFor = field.id;
    field.oninput = event => {
      invalidate();
      if (field.value) memberNames.set(row.id, field.value); else memberNames.delete(row.id);
      if (!event.isComposing) showPlan(currentReview());
    };
    field.oncompositionend = () => { invalidate(); showPlan(currentReview()); };
    const hint = node('p', '');
    hint.className = 'member-help'; hint.id = 'help-' + row.id; hint.hidden = true;
    group.append(label, field, hint);
  }
  function render(focusId) {
    invalidate();
    const plan = currentReview();
    el('review').dataset.noticeSha256 = plan.source_sha256;
    lastRows = plan.items;
    const rows = el('items'); rows.replaceChildren();
    el('teamRow').hidden = !plan.items.some(row => row.requirement.necessity === 'conditional');
    for (const row of plan.items) {
      const group = document.createElement('fieldset');
      group.id = 'item-' + row.id; group.tabIndex = -1;
      group.append(node('legend', row.requirement.filename || row.subject));
      const evidence = row.requirement.evidence[0];
      group.append(node('p', evidence.line + '행 · ' + evidence.quote), node('p', statuses[row.status] || row.status));
      for (const matches of row.aliases || []) {
        group.append(node('p', '내용이 같은 파일 · ' + matches.paths.join(' / ')));
      }
      for (const matches of row.same_name_different_content || []) {
        group.append(node('p', '이름이 같고 내용이 다른 후보 · ' + matches.paths.join(' / ')));
      }
      if (row.candidates.length) {
        const select = document.createElement('input');
        select.type = 'radio'; select.name = row.id; select.checked = !choices.has(row.id);
        const clear = node('label', '선택 보류'); clear.className = 'candidate'; clear.prepend(select);
        group.append(clear);
        select.id = row.id + '-none';
        select.onchange = () => { choices.delete(row.id); render(select.id); };
      }
      row.candidates.forEach((file, idx) => {
        const label = node('label', file.path);
        label.className = 'candidate';
        const radio = document.createElement('input');
        radio.id = row.id + '-' + idx; radio.name = row.id; radio.type = 'radio'; radio.value = file.path;
        radio.checked = choices.get(row.id)?.path === file.path && choices.get(row.id)?.sha256 === file.sha256;
        radio.disabled = !!file.unfavorable.length;
        radio.onchange = () => {
          choices.set(row.id, {decision:'file', path:file.path, sha256:file.sha256, reason:'상대경로와 파일 정보를 확인하고 직접 선택'});
          render(radio.id);
        };
        label.prepend(radio);
        label.append(node('small', [file.cover || file.preview, ...file.unfavorable, file.bytes.toLocaleString('ko-KR') + ' B · SHA-256 ' + file.sha256.slice(0,12)].filter(Boolean).join('\n')));
        group.append(label);
      });
      if (row.status === 'selected') {
        if (row.requirement.filename) group.append(node('p', '안내의 파일명 · ' + row.requirement.filename));
        else nameInput(group, row);
      }
      rows.append(group);
    }
    const notes = el('other'); notes.replaceChildren();
    for (const question of plan.questions) if (question.code !== 'condition') {
      if (question.code === 'conflict') continue; // Both cited lines appear below.
      const ev = question.evidence;
      const location = ev?.line ? ev.line + '행 · ' + ev.quote + ' — ' : '';
      notes.append(node('p', location + (question.message || '원문 요구사항을 확인하세요.')));
    }
    for (const form of plan.forms) notes.append(node('p', '별도 폼 제출 · ' + form.url));
    for (const file of inspected) if (file.parser_error) notes.append(node('p', file.path + ' · ' + file.parser_error));
    const skipped = [...files].filter(([path,file])=>!eligible(path,file)).length;
    if (skipped) notes.append(node('p', '지원 형식 또는 파일 크기 범위 밖 · ' + skipped + '개 제외'));
    for (const conflict of plan.conflicts) {
      const where = (conflict.evidence || []).map(ev => ev.line + '행 · ' + ev.quote);
      notes.append(node('p', [conflict.message || '제출 조건이 서로 다릅니다.', ...where].join(' / ')));
    }
    showPlan(plan);
    el('review').hidden = false;
    say('');
    if (focusId) el(focusId)?.focus();
  }
  function showPlan(plan) {
    showPacking(plan);
    const status = el('planStatus');
    const blocked = plan.blocker.startsWith('미해결 필수/선택 변경') ? '위 요구사항에서 빠진 자료를 보완하고 넣을 파일을 선택하세요.' : plan.blocker;
    status.textContent = blocked || plan.pack.name + ' · 아래 경로와 선택한 원본을 확인하세요.';
    for (const input of el('items').querySelectorAll('input[aria-invalid]')) {
      el(input.getAttribute('aria-describedby')).hidden = true;
      input.removeAttribute('aria-invalid'); input.removeAttribute('aria-describedby');
    }
    for (const field of plan.name_fields) {
      const input = el('member-' + field.id);
      if (input) {
        const hint = el('help-' + field.id);
        hint.textContent = plan.name_problem; hint.hidden = false;
        input.setAttribute('aria-invalid', 'true'); input.setAttribute('aria-describedby', hint.id);
      }
      const target = input || el('item-' + field.id);
      const link = node('a', field.line + '행 ' + field.subject + (input ? ' 파일명 고치기' : ' 원문 확인'));
      link.href = '#' + target.id;
      link.onclick = event => { event.preventDefault(); target.focus(); };
      status.append(' ', link);
    }
    for (const f of plan.members) el('members').append(node('li', f.source + ' → ' + f.member));
    if (!blocked && plan.members.length) { lastPlan = plan; el('build').disabled = false; }
  }
  function eligible(path, file) {
    return /\.(pdf|pptx|zip|csv|txt|md|markdown)$/i.test(path) && file.size <= 32*mib;
  }
  async function scan() {
    const ticket = invalidate();
    el('review').hidden = true; el('scan').disabled = true;
    say('파일 형식과 내용을 확인하고 있습니다.');
    files = sourceFiles();
    try {
      const observations = [];
      for (const [path,file] of files) {
        if (!eligible(path,file)) continue;
        let obs = cache.get(file);
        if (!obs) {
          const bytes = new Uint8Array(await file.arrayBuffer());
          if (ticket !== revision) return;
          py.FS.writeFile('/parcel-input', bytes);
          try { obs = call('inspect(json.loads(params))', path); }
          finally { py.FS.unlink('/parcel-input'); }
          cache.set(file, obs);
        }
        observations.push(obs);
      }
      if (ticket !== revision) return;
      inspected = observations;
      for (const [id,choice] of choices) {
        if (!observations.some(f => f.path === choice.path && f.sha256 === choice.sha256)) choices.delete(id);
      }
      render();
    } catch { if (ticket === revision) say('파일을 읽지 못했습니다. 안내와 폴더를 확인한 뒤 다시 대조하세요.'); }
    finally { scanEnabled(); }
  }
  function resetPacking() {
    el('zipName').value = ''; el('zipPrefix').value = ''; el('zipRoot').checked = false;
    el('zipPrefix').disabled = false;
  }
  function packingChanged() {
    invalidate();
    el('zipPrefix').disabled = el('zipRoot').checked;
    el('packSummary').textContent = 'ZIP 설정 적용을 눌러 이름과 내부 경로를 확인하세요.';
  }
  for (const id of ['zipName','zipPrefix','zipRoot']) el(id).oninput = packingChanged;
  el('packApply').onclick = () => render('packApply');
  el('notice').oninput = () => { ++noticeRevision; importedNotice = null; resetPacking(); readingNotice = false; el('noticeFile').value = ''; clearReview(); };
  el('noticeFile').onchange = async () => {
    const file = el('noticeFile').files[0]; if (!file) return;
    const id = ++noticeRevision; importedNotice = null; resetPacking();
    readingNotice = true; el('notice').value = ''; clearReview();
    try {
      if (!/\.(txt|md|markdown)$/i.test(file.name) || file.size > mib) throw Error();
      const text = new TextDecoder('utf-8', {fatal:true}).decode(await file.arrayBuffer());
      if (id === noticeRevision) { importedNotice = text; el('notice').value = text; }
    } catch { if (id === noticeRevision) say('안내 파일은 UTF-8 TXT 또는 Markdown 1 MiB까지 열 수 있습니다.'); }
    finally { if (id === noticeRevision) { readingNotice = false; scanEnabled(); } }
  };
  el('folder').onchange = () => {
    original = new Map(); additions.clear(); listExtras(); clearReview();
    const folderFiles = [...el('folder').files];
    for (const file of folderFiles) {
      const [root, ...parts] = file.webkitRelativePath.split('/');
      const path = parts.join('/');
      if (safePath(root) && safePath(path)) original.set(path,file);
    }
    el('folderInfo').textContent = '폴더 안 파일 ' + original.size + '개 · 하위 폴더 경로를 유지합니다.';
    scanEnabled();
  };
  el('extra').onchange = () => {
    const extra = [...el('extra').files]; el('extra').value = '';
    if (!extra.length) return;
    const merged = sourceFiles();
    for (const f of extra) {
      if (!safePath(f.name) || merged.has(f.name)) {
        say('같은 경로의 파일을 덮어쓸 수 없습니다. 폴더와 보완 목록을 확인하세요.'); return;
      }
      merged.set(f.name,f);
    }
    for (const f of extra) additions.set(f.name,f);
    listExtras(); scan();
  };
  el('team').onchange = () => {
    for (const row of lastRows) if (row.requirement.necessity === 'conditional') { choices.delete(row.id); memberNames.delete(row.id); }
    render();
  };
  el('scan').onclick = scan;
  el('build').onclick = async () => {
    const plan = lastPlan;
    if (!plan || el('build').disabled) return;
    const ticket = ++revision;
    revoke(); el('build').disabled = true; say('선택한 원본을 다시 확인하고 ZIP을 만들고 있습니다.');
    try {
      const buffers = [];
      for (const entry of plan.members) {
        buffers.push(new Uint8Array(await files.get(entry.source).arrayBuffer()));
        if (ticket !== revision) return;
      }
      py.runPython("archive = ZipFile(OUTPUT, 'w')");
      try {
        plan.members.forEach((entry, i) => {
          py.FS.writeFile('/parcel-input', buffers[i]);
          try { call('write_member(archive, json.loads(params))', entry); }
          finally { py.FS.unlink('/parcel-input'); }
        });
      } finally { py.runPython('archive.close(); del archive'); }
      const bytes = py.FS.readFile('/parcel-output.zip');
      const a = el('download');
      a.href = URL.createObjectURL(new Blob([bytes], {type:'application/zip'}));
      a.download = plan.pack.name; a.textContent = plan.pack.name + ' 내려받기'; a.hidden = false;
      say('ZIP을 준비했습니다. 파일 ' + plan.members.length + '개를 내려받을 수 있습니다.');
    } catch { if (ticket === revision) say('원본을 다시 읽지 못했습니다. 폴더를 다시 선택하고 대조하세요.'); }
    finally {
      if (py.FS.analyzePath('/parcel-output.zip').exists) py.FS.unlink('/parcel-output.zip');
      if (ticket === revision) el('build').disabled = false;
    }
  };
  window.addEventListener('pagehide', revoke);
  for (const id of ['notice','noticeFile','folder','extra']) el(id).value = '';
  resetPacking();
  el('workspace').disabled = false;
  el('loading').textContent = '준비됐습니다. 지금부터 인터넷 연결 없이 작업할 수 있습니다.';
})();
