// A comma-delimited field reader. Line numbers refer to the source, including multiline fields.
const CSV_LIMIT = 128 * 1024;
const CSV_SAMPLE = '주문번호,연락처,상품코드\n000417,01012345678,A-21\n1234567890123456,021234567,8E12\nA-203,연락처 없음,B-17';
function inspectCsv(input) {
  if (new TextEncoder().encode(input).length > CSV_LIMIT) throw Error('128 KiB 이하의 CSV를 선택해 주세요.');
  const text = input.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
  const rows = [];
  let cells = [], field = '', quoted = false, closed = false, line = 1, start = 1;
  function endField() { cells.push(field); field = ''; closed = false; }
  function endRow() {
    endField(); rows.push({cells, line:start}); cells = [];
    if (rows.length > 1001) throw Error('헤더 이외의 데이터는 1,000행까지 점검할 수 있습니다.');
  }
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i+1] === '"') { field += '"'; i++; }
      else if (ch === '"') { quoted = false; closed = true; }
      else { field += ch; if (ch === '\n') line++; }
    } else if (ch === ',') endField();
    else if (ch === '\n') { endRow(); line++; start = line; }
    else if (ch === '"' && field === '' && !closed) quoted = true;
    else if (closed || ch === '"') throw Error(line + '줄의 따옴표 위치를 확인해 주세요.');
    else field += ch;
  }
  if (quoted) throw Error(start + '줄에서 시작한 따옴표가 닫히지 않았습니다.');
  if (text && !text.endsWith('\n')) endRow();
  if (rows.length < 2) throw Error('열 이름이 있는 첫 줄과 데이터 한 줄 이상이 필요합니다.');
  const headers = rows[0].cells;
  const warnings = [];
  for (const row of rows.slice(1)) {
    if (row.cells.length !== headers.length) throw Error(row.line + '줄의 열 수가 첫 줄과 다릅니다.');
    row.cells.forEach((value, idx) => {
      const risks = [];
      if (/^0\d+$/.test(value)) risks.push('앞자리 0');
      if (/^\d{16,}$/.test(value)) risks.push('16자리 이상 정수');
      if (/^[+-]?(?:\d+\.?\d*|\.\d+)[eE][+-]?\d+$/.test(value)) risks.push('지수 표기 모양');
      if (risks.length) warnings.push({line:row.line, column:idx+1, header:headers[idx], value, risks});
    });
  }
  return {count:rows.length-1, warnings};
}
