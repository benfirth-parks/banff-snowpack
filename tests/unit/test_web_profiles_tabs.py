"""ADR-1012: the profiles page: one comparison on top, every other card once, in one of four tabs."""

import re
from pathlib import Path

WEB = Path(__file__).parents[2] / "web"
PAGE = (WEB / "profiles.html").read_text()
APP = (WEB / "app.js").read_text()
CARDS = {
    "layers": ["check-card", "since-card", "break-card", "dates-card", "hoar-card"],
    "season": ["timeline-card", "season-card"],
    "weather": ["inputs-card", "whatif-card", "status-card"],
    "reports": ["scores-card", "public-card", "upload-card"],
}


def _panel(name: str) -> str:
    start = PAGE.index(f'id="panel-{name}"')
    at = [PAGE.index(f'id="panel-{n}"') for n in CARDS]
    ends = [i for i in at if i > start]
    return PAGE[start:min(ends, default=PAGE.index("</main>"))]


def test_every_card_is_in_its_tab_and_every_tab_has_a_panel():
    for name, cards in CARDS.items():
        panel = _panel(name)
        assert re.findall(r'<section class="[^"]*" id="([\w-]+)"', panel) == cards
        assert f'id="tab-{name}" aria-controls="panel-{name}"' in PAGE
        assert re.search(rf"\n  {name}: \(", APP)


def test_ids_are_unique_and_the_script_finds_what_it_fills():
    ids = re.findall(r'\bid="([\w-]+)"', PAGE)
    assert len(ids) == len(set(ids))
    asked = set(re.findall(r'\$\("([\w-]+)"\)', APP))
    assert asked <= set(ids), asked - set(ids)


def test_the_pit_and_the_cautions_stay_above_the_tabs():
    tabs = PAGE.index('id="tabs"')
    for i in ("label", "data-warnings", "sim-profile", "obs-profile", "sim-exp", "trust-card"):
        assert PAGE.index(f'id="{i}"') < tabs, i
