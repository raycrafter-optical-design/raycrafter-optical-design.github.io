"""Put the top bar, the section's contents list and the previous/next links into every page.

The site has five sections (about, install, user guide, teaching, validation), each with its own
contents list in ``nav.html``. A page belongs to the section whose list links to it, and shows that
list, with its own entry marked, beside the text. A section of one page (install) shows no list.
A page that no list links to can be given a section in ``UNLISTED``.

Each page of the user guide ends with links to the pages before and after it (the "pager"), in the
order of the guide's list and with the list's titles.

The pages each carry a copy of their list, so that they stay plain HTML with no build step. The top
bar itself is drawn by ``theme/topbar.js``; this script only sets the section it marks. Edit
``nav.html``, then run this from anywhere:

    python3 scripts/set_nav.py

It rewrites the top bar's ``<script>``, the ``<nav class="side">`` and the ``<nav class="pager">`` of
each ``.html`` page and of the sources of the generated pages (``scripts/*_source.html``); a source
is treated as its page. The home page (``index.html``) has no section and no list.
"""

from __future__ import annotations

import re
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent
NAV_FILE = (DOCS / "scripts" / "nav.html").read_text(encoding="utf-8")
SOURCES = {"api_page_source.html": "python-api.html", "seidel_lens_source.html": "seidel-lens.html"}
NAVS = {
    match.group(1): match.group(0).replace(f' data-section="{match.group(1)}"', "")
    for match in re.finditer(r'<nav class="side" data-section="(\w+)">.*?</nav>', NAV_FILE, flags=re.S)
}
TOPBAR = re.compile(r'<script src="theme/topbar\.js"[^>]*></script>')
# sidenav.js, straight after the list, keeps the list's place from page to page.
SIDE_SCRIPT = '<script src="sidenav.js"></script>'
SIDE = re.compile(rf'<nav class="side">.*?</nav>(?:\n{re.escape(SIDE_SCRIPT)})?', flags=re.S)
PAGER = re.compile(r'<nav class="pager">.*?</nav>\n?', flags=re.S)
# Pages that belong to a section without being in its list: tour.html only redirects old links.
UNLISTED = {"tour.html": "guide"}
# The guide's pages in reading order, as (file name, title).
GUIDE_PAGES = re.findall(r'<a href="([\w-]+\.html)">(.*?)</a>', NAVS["guide"])


def section_of(page_name: str) -> str | None:
    """The section whose list links to ``page_name``, or else its section in ``UNLISTED``, or None."""
    for section, nav in NAVS.items():
        if f'href="{page_name}"' in nav:
            return section
    return UNLISTED.get(page_name)


def nav_for(page_name: str, section: str) -> str:
    """The section's list with ``page_name``'s own entry, if it has one, marked as the current page.
    Empty for a section of one page."""
    nav = NAVS[section]
    if nav.count("<a ") < 2:
        return '<nav class="side"></nav>'
    nav = nav.replace(f'<a href="{page_name}">', f'<a href="{page_name}" class="here">', 1)
    return f"{nav}\n{SIDE_SCRIPT}"


def pager_for(page_name: str) -> str:
    """Links to the guide pages before and after ``page_name``. Empty for a page not in the guide's list."""
    names = [name for name, _ in GUIDE_PAGES]
    if page_name not in names:
        return ""
    index = names.index(page_name)
    links = []
    if index > 0:
        name, title = GUIDE_PAGES[index - 1]
        links.append(f'  <a href="{name}" rel="prev">← {title}</a>\n')
    if index < len(names) - 1:
        name, title = GUIDE_PAGES[index + 1]
        links.append(f'  <a href="{name}" rel="next">{title} →</a>\n')
    return f'<nav class="pager">\n{"".join(links)}</nav>\n'


def set_pager(text: str, page_name: str) -> str:
    """``text`` with its previous/next links, if it has any, replaced by those of ``page_name``."""
    return PAGER.sub("", text).replace("</main>", f"{pager_for(page_name)}</main>", 1)


def main() -> None:
    pages = {path: path.name for path in DOCS.glob("*.html")}
    pages |= {DOCS / "scripts" / source: page for source, page in SOURCES.items()}
    for path, page_name in sorted(pages.items()):
        text = path.read_text(encoding="utf-8")
        section = section_of(page_name)
        attribute = f' data-section="{section}"' if section else ""
        new = TOPBAR.sub(lambda _: f'<script src="theme/topbar.js"{attribute}></script>', text, count=1)
        if section:
            new = SIDE.sub(lambda _: nav_for(page_name, section), new, count=1)
        new = set_pager(new, page_name)
        if new != text:
            path.write_text(new, encoding="utf-8")
            print("updated", path.relative_to(DOCS))
        if "theme/topbar.js" not in new:
            print("no top bar in", path.relative_to(DOCS))


if __name__ == "__main__":
    main()
