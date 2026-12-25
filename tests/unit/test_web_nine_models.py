"""The Today page's nine-model spread (ADR-611): web/nine-models.js in node."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from snowagent.ops.deploy import STATIC_FILES

WEB = Path(__file__).resolve().parents[2] / "web"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _issue(depths, issue="2026-12-23T00", of=None):
    runs = [{"model": f"m{k}", "label": f"M{k}", "from": "x <y>", "hs": [90.0, 91.0, v]} for k, v in enumerate(depths)]
    return {"issue": issue, "P": [{"t": "2026-12-26T00", "hs": 97.4}],
            "models": {"issue": of or issue, "leads_h": [24, 48, 72], "hs0": 90.0, "runs": runs}}


def _html(issue):
    code = f"console.log(JSON.stringify(require({json.dumps(str(WEB / 'nine-models.js'))}).html({json.dumps(issue)})))"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def test_range_dots_and_table():
    h = _html(_issue([95.2, 95.4, 96, 97, 98, 99, 100, 104, 108.6]))
    assert "Nine weather models put the depth in 3 days between <b>95 and 109 cm</b>." in h
    assert h.count('class="nm-dot"') == 9 and h.count("<tr>") == 10 and "outside the nine models' range about half" in h and "the forecast used here, 97 cm" in h
    assert "x &lt;y&gt;" in h and "x <y>" not in h


def test_agreement_and_fewer_models_are_said_as_they_are():
    assert "Six weather models all put the depth in 3 days at 95 cm." in _html(_issue([95] * 6))


def test_nothing_is_drawn_without_a_spread_of_this_forecast():
    assert _html({"issue": "2026-12-23T00", "P": []}) == ""
    assert _html(_issue([95] * 4)) == ""
    assert _html(_issue([95] * 9, of="2026-12-22T00")) == ""


def test_the_page_loads_and_publishes_it():
    page = (WEB / "index.html").read_text()
    assert page.index("nine-models.js") < page.index("today.js") and "nine-models.js" in STATIC_FILES
