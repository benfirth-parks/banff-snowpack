"""ADR-1015: guards that keep the site short and plain. A page over its limit needs something folded or moved, not a
higher limit."""

import re
from pathlib import Path

import pytest

WEB = Path(__file__).parents[2] / "web"
# words in view when the page opens (folded sections, tab panels that start hidden and scripts are not counted)
LIMITS = {"index.html": 80, "profiles.html": 500, "region.html": 150, "instability.html": 250, "weak-layers.html": 400,
          "deep-slab.html": 280, "sk38.html": 200, "research.html": 400, "how-it-works.html": 330}


def in_view(html: str) -> str:
    html = html.split("<body", 1)[1]
    for tag in ("script", "style", "svg"):
        html = re.sub(rf"<{tag}\b.*?</{tag}>", " ", html, flags=re.S)
    while re.search(r"<details\b(?:(?!<details\b).)*?</details>", html, re.S):  # inner folds first
        html = re.sub(r"<details\b(?:(?!<details\b).)*?</details>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


@pytest.mark.parametrize("page", LIMITS)
def test_pages_stay_short(page):
    words = len(in_view((WEB / page).read_text()).split())
    assert words <= LIMITS[page], f"{page}: {words} words in view"


@pytest.mark.parametrize("page", LIMITS)
def test_no_internal_wording_in_view(page):
    text = in_view((WEB / page).read_text())
    assert not re.search(r"ADR-\d|sha256|genome|\bproc_|\bcol_[a-z]", text), page
