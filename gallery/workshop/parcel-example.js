'use strict';

function startParcelExample() {
  const get = name => document.getElementById('parcel-' + name);
  const section = get('example');
  const include = get('include');
  const preview = get('preview');
  const download = get('download');
  const asset = path => 'examples/parcel/' + path.split('/').map(encodeURIComponent).join('/');
  let zip, csv, pdfName, selected, roster, revision = 0;

  function el(tag, text) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  async function readCandidate(candidate, path) {
    const response = await fetch(asset(path));
    if (!response.ok) throw Error('예시 파일을 열 수 없습니다.');
    const bytes = await response.arrayBuffer();
    const raw = await crypto.subtle.digest('SHA-256', bytes);
    const hash = [...new Uint8Array(raw)].map(n => n.toString(16).padStart(2, '0')).join('');
    if (hash !== candidate.sha256) throw Error('파일 내용이 검사 당시와 달라졌습니다. 페이지를 새로 열어 주세요.');
    return {bytes, hash};
  }

  function clearResult() {
    const url = download.getAttribute('href');
    download.hidden = true;
    download.removeAttribute('href');
    if (url) URL.revokeObjectURL(url);
    get('list').replaceChildren();
    get('list').hidden = true;
  }

  function update() {
    ++revision;
    clearResult();
    const mismatch = selected?.unfavorable.join(' · ');
    get('pdf-status').textContent = !selected ? '두 표지에서 Pine 팀 발표본을 골라 주세요.' :
      mismatch ? mismatch + ' · Pine 팀 발표본을 다시 골라 주세요.' : selected.path + ' 선택 · 표지 팀명 Pine';
    get('roster-status').textContent = !roster ? '팀원 명단이 빠져 있습니다.' :
      include.checked ? 'members.csv를 ZIP에 포함하도록 선택했습니다.' : 'members.csv를 보완했습니다. 내용을 확인하고 포함 여부를 선택하세요.';
    get('roster').hidden = !roster;
    get('add').hidden = !!roster;
    const blocked = !selected ? '발표본을 선택하세요.' : mismatch ? '발표본의 팀명이 안내와 다릅니다.' :
      !roster ? '필수 명단을 보완하세요.' : !include.checked ? '보완한 명단을 포함할지 확인하세요.' : '';
    preview.disabled = !!blocked;
    preview.hidden = !!blocked;
    get('status').textContent = blocked ? '' : '두 파일을 골랐습니다. ZIP 안의 경로를 확인하세요.';
  }

  function cover(candidate) {
    const figure = el('div');
    const label = el('label');
    const radio = el('input');
    radio.type = 'radio'; radio.name = 'parcel-presentation'; radio.value = candidate.path;
    radio.onchange = () => { selected = candidate; update(); };
    const img = el('img');
    img.src = asset(candidate.path.replace(/[^/]+$/, 'cover.png'));
    img.alt = candidate.cover.split('\n').join(' · ');
    img.width = 650; img.height = 276;
    const caption = el('span');
    const source = el('code', candidate.path);
    const folder = el('code', candidate.path.slice(0, candidate.path.lastIndexOf('/')));
    source.className = 'cover-path';
    folder.className = 'cover-folder';
    caption.append(radio, source, folder);
    const team = el('small', candidate.cover.split('\n')[1]);
    radio.setAttribute('aria-label', candidate.cover.replaceAll('\n', ' · ') + ' · ' + candidate.path);
    team.className = 'cover-team';
    label.append(img, team, caption);
    const original = el('a', '발표 PDF 열기');
    original.href = asset(candidate.path) + '#page=1';
    original.target = '_blank'; original.rel = 'noopener';
    original.setAttribute('aria-label', candidate.title + ' 발표 PDF 열기 (새 탭)');
    figure.append(label, original);
    return figure;
  }

  async function load() {
    get('retry').hidden = true;
    get('loading').textContent = '예시 폴더를 여는 중입니다.';
    try {
      const response = await fetch('examples/parcel-folder.json?v=choice1');
      if (!response.ok) throw Error();
      const example = await response.json();
      const pdf = example.initial.items.find(item => item.name === 'presentation.pdf');
      csv = example.supplemented.items.find(item => item.name === 'members.csv').candidates[0];
      zip = example.zip;
      pdfName = pdf.name;
      get('zip-name').textContent = zip.name;
      get('pdf-path').textContent = zip.prefix + '/' + pdfName;
      get('csv-path').textContent = zip.prefix + '/' + csv.path;
      if (!zip?.prefix || !zip.name || !csv || !pdf.candidates.length) throw Error();
      get('covers').replaceChildren(...pdf.candidates.map(cover));
      include.checked = false;
      get('loading').hidden = true;
      get('controls').hidden = false;
      update();
    } catch {
      get('loading').textContent = '예시 폴더를 열지 못했습니다.';
      get('retry').hidden = false;
    }
  }

  get('add').onclick = async () => {
    get('add').disabled = true;
    try {
      const file = await readCandidate(csv, 'additions/' + csv.path);
      get('csv').textContent = new TextDecoder('utf-8', {fatal:true}).decode(file.bytes).trimEnd();
      roster = file;
      include.checked = false;
      update();
      include.focus();
    } catch (error) {
      get('roster-status').textContent = '명단을 가져오지 못했습니다. ' + error.message;
    } finally {
      get('add').disabled = false;
    }
  };
  include.onchange = update;
  get('remove').onclick = () => {
    roster = null;
    include.checked = false;
    get('csv').textContent = '';
    update();
    get('add').focus();
  };
  preview.onclick = async () => {
    if (preview.disabled) return;
    const followResult = document.activeElement === preview;
    const ticket = ++revision;
    clearResult();
    const choice = selected;
    const includedRoster = roster;
    preview.disabled = true;
    get('status').textContent = '선택한 파일을 확인하고 ZIP을 준비하고 있습니다.';
    try {
      const pdf = await readCandidate(choice, choice.path);
      if (revision !== ticket) return;
      const rows = el('ul');
      const members = [];
      const hashes = el('details');
      hashes.append(el('summary', '파일별 SHA-256 확인'));
      for (const [source, name, file] of [[choice.path, pdfName, pdf], [csv.path, csv.path, includedRoster]]) {
        const row = el('li');
        const member = zip.prefix + '/' + name;
        members.push({name:member, bytes:Array.from(new Uint8Array(file.bytes))});
        row.dataset.member = member;
        row.dataset.source = source;
        row.dataset.sha256 = file.hash;
        row.dataset.bytes = String(file.bytes.byteLength);
        row.append(el('strong', member), el('small', file.bytes.byteLength.toLocaleString('ko-KR') + '바이트'),
          el('span', '원본 · ' + source));
        const fingerprint = el('p');
        fingerprint.append(el('span', member), el('code', file.hash));
        hashes.append(fingerprint);
        rows.append(row);
      }
      const data = await runCabinetExample({tool:'submission', action:'example_zip', members});
      if (revision !== ticket) return;
      download.href = URL.createObjectURL(new Blob([Uint8Array.from(data)], {type:'application/zip'}));
      download.download = zip.name;
      download.hidden = false;
      const heading = el('h4', zip.name);
      heading.append(el('small', '파일 ' + members.length + '개'));
      heading.tabIndex = -1;
      get('list').replaceChildren(heading, rows, hashes);
      get('list').hidden = false;
      get('status').textContent = zip.name + ' · 파일 ' + members.length + '개. ZIP을 내려받을 수 있습니다.';
      if (followResult && (document.activeElement === preview || document.activeElement === document.body)) heading.focus();
    } catch (error) {
      if (revision === ticket) {
        clearResult();
        get('status').textContent = 'ZIP을 준비하지 못했습니다. 선택한 파일 목록을 다시 확인해 주세요.';
      }
    } finally {
      if (revision === ticket) preview.disabled = false;
    }
  };
  section.hidden = false;
  get('retry').onclick = load;
  load();
}
