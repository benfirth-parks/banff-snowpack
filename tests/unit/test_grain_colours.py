"""ADR-1000: one grain-colour table everywhere (Horton et al. 2020, as on the AWSOME dashboards)."""

import re
from pathlib import Path

import pytest

from snowagent.forecast.plots import GRAIN_COLOURS

WEB = Path(__file__).parents[2] / "web"
PAGES = {"common.js": "TABLE"}  # every page reads common.js (ADR-1011, ADR-1015)


@pytest.mark.parametrize("page", PAGES)
def test_page_uses_the_shared_grain_colours(page):
    text = (WEB / page).read_text()
    block = re.search(rf"const {PAGES[page]} = \{{(.*?)\}};", text, re.S).group(1)
    table = dict(re.findall(r'(\w+): \["(#[0-9a-f]{6})"', block))
    assert len(table) >= 11
    assert table == {k: GRAIN_COLOURS[k] for k in table}


def test_no_page_keeps_an_old_colour():
    old = re.compile(r"(?:#|%23)(?:00ff00|228b22|ffb6c1|add8e6|6495ed|0000ff|ff00ff|8b0000|00ffff)", re.I)
    hits = [p.name for p in sorted(WEB.glob("*.js")) + sorted(WEB.glob("*.html")) if old.search(p.read_text())]
    assert not hits


def test_weak_layer_page_key_uses_the_shared_colours():
    """ADR-1010: the tracker's colour key matches the profiles."""
    html = (WEB / "weak-layers.html").read_text()
    used = set(re.findall(r'class="wl-sw" style="background:(#[0-9a-f]{6})', html))
    assert used == {GRAIN_COLOURS[k] for k in ("FC", "DH", "SH", "MFcr")}


def test_common_js_is_the_only_colour_table():
    """ADR-1015: the page guards. No other script lists the grain colours again."""
    own = [p.name for p in sorted(WEB.glob("*.js")) if re.search(r'\bFC: \["#', p.read_text())]
    assert own == ["common.js"]
    assert '<script src="common.js"></script>' in (WEB / "region.html").read_text()
