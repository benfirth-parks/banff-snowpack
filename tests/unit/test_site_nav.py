"""Every snowpack-site page carries the same top menu, marking itself as current."""

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web"
# page -> the menu item it marks as current (ADR-1010: five items; weak layers and deep slab sit under Instability,
# "How it works" under Research)
PAGES = {
    "index.html": "./",
    "profiles.html": "profiles.html",
    "research.html": "research.html",
    "how-it-works.html": "research.html",
    "test-record.html": "research.html",
    "region.html": "region.html",
    "weak-layers.html": "instability.html",
    "deep-slab.html": "instability.html",
    "instability.html": "instability.html",
}


def _nav(name: str) -> str:
    html = (WEB / name).read_text(encoding="utf-8")
    m = re.search(r'<nav class="site-nav".*?</nav>', html, re.S)
    assert m, f"{name}: no site menu"
    return m.group(0)


def test_menu_links_every_page_and_marks_current() -> None:
    for name, href in PAGES.items():
        nav = _nav(name)
        for other in set(PAGES.values()):
            assert f'href="{other}"' in nav, f"{name}: menu misses {other}"
        current = re.findall(r'<a href="([^"]+)" aria-current="page"', nav)
        assert current == [href], f"{name}: current page marked as {current}"


def test_menu_identical_apart_from_current_marker() -> None:
    menus = {re.sub(r' aria-current="page"', "", _nav(n)) for n in PAGES}
    assert len(menus) == 1


def test_every_page_shows_the_update_stamp() -> None:
    """The shared site.js fills the menu's "Updated" stamp from data/status.json, and is deployed."""
    from snowagent.ops.deploy import STATIC_FILES

    assert "site.js" in STATIC_FILES and (WEB / "site.js").is_file()
    for name in PAGES:
        html = (WEB / name).read_text(encoding="utf-8")
        assert 'id="site-upd"' in _nav(name), f"{name}: no update stamp in the menu"
        assert '<script src="site.js" defer></script>' in html, f"{name}: does not load site.js"


def test_old_front_page_links_still_land() -> None:
    """ADR-256: the front page is now "Today"; old profile links and method anchors are sent on."""
    html = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'location.replace("profiles.html"' in html and 'location.replace("how-it-works.html"' in html
    for anchor in ("agent-lab", "modules", "about"):
        assert f'id="{anchor}"' in (WEB / "how-it-works.html").read_text(encoding="utf-8")
    prof = (WEB / "profiles.html").read_text(encoding="utf-8")
    for el in ('id="model"', 'id="view"', 'id="mode"', 'id="upload-form"', 'src="app.js"'):
        assert el in prof


def test_instability_pages_share_tabs() -> None:
    """ADR-1010, ADR-1025: the four instability pages carry the same tabs, each marking itself."""
    pages = ("instability.html", "weak-layers.html", "deep-slab.html", "sk38.html")
    for name in pages:
        tabs = re.search(r'<nav class="tabs".*?</nav>', (WEB / name).read_text(encoding="utf-8"), re.S).group(0)
        assert re.findall(r'href="([^"]+)"', tabs) == list(pages)
        assert re.findall(r'<a href="([^"]+)" aria-current="page"', tabs) == [name]


def test_research_pages_share_tabs() -> None:
    """ADR-1014: summary, how it works and the full record carry the same tabs, each marking itself."""
    pages = ("research.html", "how-it-works.html", "test-record.html")
    for name in pages:
        tabs = re.search(r'<nav class="tabs".*?</nav>', (WEB / name).read_text(encoding="utf-8"), re.S).group(0)
        assert re.findall(r'href="([^"]+)"', tabs) == list(pages)
        assert re.findall(r'<a href="([^"]+)" aria-current="page"', tabs) == [name]


def test_dates_are_written_one_way() -> None:
    """ADR-1010: "30 Dec 2026" on every page that shares common.js, never the browser's own order."""
    for name in ("weak-layers", "deep-slab", "instability", "judge"):
        assert "toLocaleDateString" not in (WEB / f"{name}.js").read_text(encoding="utf-8")
        assert '<script src="common.js"></script>' in (WEB / f"{name}.html").read_text(encoding="utf-8")
