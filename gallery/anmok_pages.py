"""Compose the workshop routes from the bookshop's original, standalone examples."""
from html import escape
from pathlib import Path

GALLERY = Path(__file__).resolve().parent
EXAMPLES = GALLERY.parent / "skills/anmok/examples/d-event"


def archived_page():
    return (EXAMPLES / "live/index.html").read_text()


def workshop_example(page):
    back = '<a class="back-to-comparison" href="anmok-before-after.html#event">← Anmok 전후 비교</a>'
    style = '<style>.back-to-comparison {display:inline-flex; align-items:center; min-height:44px; font:500 .9rem/1.45 system-ui,sans-serif; color:inherit; text-underline-offset:.2em; margin-bottom:.45rem;}</style>'
    return page.replace("<main>", "<main>" + back, 1).replace("</head>", style + "</head>", 1)


def original_page():
    page = archived_page()
    stylesheet = (EXAMPLES / "live/workshop.css").read_text()
    return workshop_example(page.replace("</head>", f"<style>{stylesheet}</style></head>", 1))


def monthly_page():
    return workshop_example((EXAMPLES / "monthly/index.html").read_text())


def reading_page():
    live = archived_page()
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
