"""ADR-1013: the instability pages keep the answer in view and fold the tests and reading help, with every id once."""

import re
from pathlib import Path

import pytest

WEB = Path(__file__).parents[2] / "web"
PAGES = {
    "instability": (["in-cards", "in-charts"], ["in-ladder", "in-tests", "in-scores"]),
    "weak-layers": (["wl-summary", "wl-table", "wl-chart", "wl-beside"], ["wl-rep", "wl-rep-other"]),
    "deep-slab": (["dr-share", "dr-chart", "ds-sum", "ds-chart"], ["dr-ladder", "ds-table"]),
}


@pytest.mark.parametrize("page", PAGES)
def test_answers_show_and_tests_fold(page):
    html = (WEB / f"{page}.html").read_text()
    open_part = re.sub(r"<details.*?</details>", "", html, flags=re.S)
    shown, folded = PAGES[page]
    for i in shown:
        assert f'id="{i}"' in open_part, i
    for i in folded:
        assert f'id="{i}"' in html and f'id="{i}"' not in open_part, i
    assert re.search(r'<p class="warn">.*?[Nn]ot an avalanche forecast', open_part, re.S)
    assert html.count("<details") == html.count("</details>")
    ids = re.findall(r'\bid="([\w-]+)"', html)
    assert len(ids) == len(set(ids))
    assert "How much to trust this</summary>" in html
