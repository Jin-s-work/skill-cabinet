"""Compose the workshop routes from the bookshop's original, standalone examples."""
from html import escape
from pathlib import Path

GALLERY = Path(__file__).resolve().parent
EXAMPLES = GALLERY.parent / "skills/anmok/examples/d-event"


def original_page():
    return (EXAMPLES / "live/index.html").read_text()


def monthly_page():
    return (EXAMPLES / "monthly/index.html").read_text()


def reading_page():
    live = original_page()
    link = '<p><a id="compare-start" href="anmok-compare.html">두 시안 비교하기</a></p>'
    return live.replace("</header>", link + "</header>", 1)


def comparison_page():
    page = (GALLERY / "workshop/anmok-compare.html").read_text()
    for key, folder in (("A", "a-schedule"), ("B", "b-reading")):
        original = (EXAMPLES / folder / "index.html").read_text()
        page = page.replace("{{" + key + "}}", escape(original, quote=True), 1)
    return page


PAGES = {
    "anmok-original.html": original_page,
    "anmok-monthly.html": monthly_page,
    "anmok-reading.html": reading_page,
    "anmok-compare.html": comparison_page,
}
