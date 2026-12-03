const button = document.querySelector('#parse');
const statusText = document.querySelector('#status');
const list = document.querySelector('#items');
button.addEventListener('click', async () => {
  button.disabled = true;
  statusText.textContent = '안내를 읽고 있습니다.';
  list.replaceChildren();
  try {
    const response = await fetch('/api/query', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({tool:'submission'})});
    if (!response.ok) throw new Error();
    const result = await response.json();
    if (result.exit !== 0) throw new Error();
    for (const req of result.requirements) {
      const li = document.createElement('li');
      const ref = document.createElement('small');
      const tag = req.necessity === 'optional' ? '선택' : '필수';
      li.textContent = tag + ' · ' + (req.filename || req.url || req.subject);
      ref.textContent = req.evidence.map(e => e.line + '행 · ' + e.quote).join(' / ');
      li.append(ref);
      list.append(li);
    }
    statusText.textContent = 'CLI에서 찾은 제출 항목 ' + result.requirements.length + '건';
  } catch {
    statusText.textContent = '예제를 실행할 수 없습니다. 저장소에서 python3 -B gallery/server.py --port 8765로 시작해 주세요.';
  } finally {
    button.disabled = false;
  }
});
