"""Every snowpack-site page carries the same top menu, marking itself as current."""

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web"
PAGES = {
    "index.html": "./",
    "research.html": "research.html",
    "region.html": "region.html",
    "weak-layers.html": "weak-layers.html",
    "deep-slab.html": "deep-slab.html",
}


def _nav(name: str) -> str:
    html = (WEB / name).read_text(encoding="utf-8")
    m = re.search(r'<nav class="site-nav".*?</nav>', html, re.S)
    assert m, f"{name}: no site menu"
    return m.group(0)


def test_menu_links_every_page_and_marks_current() -> None:
    for name, href in PAGES.items():
        nav = _nav(name)
        for other in PAGES.values():
            assert f'href="{other}"' in nav, f"{name}: menu misses {other}"
        current = re.findall(r'<a href="([^"]+)" aria-current="page"', nav)
        assert current == [href], f"{name}: current page marked as {current}"


def test_menu_identical_apart_from_current_marker() -> None:
    menus = {re.sub(r' aria-current="page"', "", _nav(n)) for n in PAGES}
    assert len(menus) == 1
