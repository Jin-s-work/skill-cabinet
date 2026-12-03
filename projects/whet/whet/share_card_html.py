"""Offline presentation only. Receives the same redacted evidence as Markdown."""
from html import escape


def blocks(lines):
    result=[]; table=False
    for line in lines:
        value=line.strip()
        if value.startswith('|'):
            cells=[c.strip() for c in value.strip('|').split('|')]
            if all(c and set(c)<=set('-: ') for c in cells):continue
            if not table:
                result.append('<div class="table-scroll" tabindex="0" role="region" aria-label="비교 표 가로 스크롤"><table>')
                table=True;tag='th'
            else:tag='td'
            result.append('<tr>'+''.join(f'<{tag}>'+escape(c)+f'</{tag}>' for c in cells)+'</tr>')
        else:
            if table:result.append('</table></div>');table=False
            if not value:continue
            if value.startswith('#'):
                result.append('<h2>'+escape(value.lstrip('# '))+'</h2>')
            elif value.startswith('**') and value.endswith('**'):result.append('<p><strong>'+escape(value[2:-2])+'</strong></p>')
            else:result.append('<p>'+escape(value)+'</p>')
    if table:result.append('</table></div>')
    return '\n'.join(result)


def scope_columns(scopes):
    columns = []
    captions = ('보류 여부를 결정합니다.', '변경 후 선택만 두 정답표로 채점합니다.')
    for col, caption in zip(scopes, captions):
        columns.append(
            '<article><h3>' + escape(col.title) + '</h3>'
            '<div class="members">' + escape(col.members) + '</div>'
            '<div class="result">' + escape(col.result) + '</div>'
            '<div class="why">' + escape(col.explanation) + '</div>'
            '<div class="caption">' + caption + '</div></article>')
    return '<div class="score-scopes" role="group" aria-label="두 점수에 사용한 사례">' + ''.join(columns) + '</div>'


def document(overview, detail, *, scopes=None, scope_position=0):
    # All dynamic strings cross one HTML escaping boundary. No source JSON,
    # requests, complete labels, browser scoring, scripts, or external resources.
    header = blocks(overview)
    if scopes:
        header = '\n'.join((blocks(overview[:scope_position]), scope_columns(scopes), blocks(overview[scope_position:])))
    return '''<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Whet 변경 검토</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f5f2;color:#20241f;font-family:system-ui,sans-serif;font-size:15px;line-height:1.45}
main{max-width:960px;margin:0 auto;padding:20px}section,details{background:white;border:1px solid #d5d9d2;border-radius:12px;padding:16px;margin-bottom:16px}
h1,h2{font-size:21px;margin:0 0 12px}p{margin:0 0 9px;overflow-wrap:anywhere}p:last-child{margin-bottom:0}
summary{font-weight:650;cursor:pointer;padding:4px}summary:focus-visible,.table-scroll:focus-visible{outline:3px solid #245bcb;outline-offset:4px}
details[open] summary{margin-bottom:16px}.table-scroll{max-width:100%;overflow-x:auto;margin:12px 0}table{border-collapse:collapse;width:100%;font-size:14px}th,td{border:1px solid #cdd2c9;padding:8px;text-align:left;min-width:95px;overflow-wrap:anywhere}th{background:#edf1e9}
footer{font-size:13px;color:#485044;padding:0 8px 16px}
.score-scopes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:14px 0;line-height:1.45}
.score-scopes article{min-width:0;padding:12px;border:1px solid #c9d2c9;border-radius:8px;background:#f5f8f4;overflow-wrap:anywhere;word-break:keep-all}
.score-scopes article+article{background:#f3f6fb;border-color:#c7d4e4}
.score-scopes h3{font-size:1.05em;margin:0 0 6px}
.score-scopes .members{font-size:.94em;color:#374337}
.score-scopes .result{font-weight:700;margin:9px 0 4px;font-variant-numeric:tabular-nums}
.score-scopes .caption{margin-top:8px;font-size:.92em;color:#43505b}
@media(max-width:480px){.score-scopes{gap:6px}.score-scopes article{padding:9px}}
@media(max-width:480px){main{padding:10px}section,details{padding:12px;border-radius:8px}body{font-size:14px}h2{font-size:19px}}
@media print{body{background:white}main{padding:0}section,details{border-color:#444}}
</style></head><body><main>
<section aria-label="이번 판정과 직전 카드 대비 요약">
'''+header+'''
</section>
<details><summary>상세 근거 펼치기 · 공식 사례와 직전 대비</summary>
'''+blocks(detail)+'''
</details>
<footer>읽기 전용 · 발행 자격 false · 사람 검수·승인·실모델 실행의 증거가 아닙니다.</footer>
</main></body></html>
'''
