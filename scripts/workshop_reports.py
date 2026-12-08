"""Add the workshop reading view to public copies of the standalone Whet report."""
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "gallery" / "workshop"


def render(html):
    style = '<style id="workshop-report-style">'
    start, end = "/* workshop story start */", "/* workshop story end */"
    js = start + "\n" + (ASSETS / "report-story.js").read_text() + "\n" + end
    css = style + (ASSETS / "report-story.css").read_text() + "</style>"
    if style in html:
        first = html.index(style)
        html = html[:first] + css + html[html.index("</style>", first) + len("</style>"):]
        first = html.index(start)
        return html[:first] + js + html[html.index(end, first) + len(end):]
    module = '<script type="module">'
    if html.count(module) != 1:
        raise ValueError("Expected one report module")
    html = html.replace(module, module + js + "\n", 1)
    html = html.replace("</head>", css + "</head>", 1)
    tools_start = html.index('<p id="scope">')
    summary = html.index('<section id="decision-summary"', tools_start)
    layout = html.index('<div class="layout">', summary)
    html = html[:tools_start] + html[summary:layout] + '<div class="report-tools">' + html[tools_start:summary] + '</div>' + html[layout:]
    for text in ("Whet · 로컬 근거", "← 작업실로"):
        html = html.replace('href="../../index.html">'+text+'</a>', 'href="../../index.html">← Whet 작업실</a>')
    return html
