"""Reported surface hoar on the profiles page (ADR-437): web/reported-hoar.js run in node on hand-made profiles."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from snowagent.ops.deploy import STATIC_FILES

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")

# 60 cm of old snow (120 mm of water) under 40 cm of new snow (40 mm)
P = {"hs": 100, "L": [[100, 60, "PP", 1, 100, -5, 0, 0], [60, 0, "FC", 1, 200, -3, 0, 2]]}


def _layer(mass, day="2026-12-07", first="2026-12-05T19:00Z"):
    return {"name": "Dec 7 surface hoar (reported)", "buried": day, "seen_on_surface": True, "about": False, "mass": mass,
            "sightings": [{"t": first, "src": "min", "title": "Bowl", "where": "surface"}]}


def _at(layers, ref="2026-12-20T18:00Z", p=P, mentions=()):
    rep = json.dumps({"layers": layers, "mentions": list(mentions)})
    code = (f"const R = require({json.dumps(str(ROOT / 'web' / 'reported-hoar.js'))}); const rep = {rep}, ref = new Date({json.dumps(ref)});"
            f"console.log(JSON.stringify([R.at(rep, {json.dumps(p)}, ref), R.unplaced(rep, ref)]));")
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


@needs_node
def test_a_layer_is_found_by_the_water_below_it():
    [[r], _] = _at([_layer([["2026-12-05T00", 120]])])
    assert (r["state"], r["height"], r["depth"], r["grain"], r["about"]) == ("buried", 60, 40, "FC", False)
    # after a restart the newer mass height counts; before it, the older one
    two = [_layer([["2026-12-05T00", 120], ["2026-12-10T00", 60]])]
    assert _at(two)[0][0]["height"] == 30
    assert _at(two, ref="2026-12-09T18:00Z")[0][0]["height"] == 60


@needs_node
def test_a_layer_without_a_date_can_be_buried_and_the_page_names_it_by_when_it_was_seen():
    [[r], _] = _at([_layer([["2026-12-05T00", 120]], day=None)])
    assert (r["state"], r["day"], r["seen"][0]["t"]) == ("buried", None, "2026-12-05T19:00Z")
    app = (ROOT / "web" / "app.js").read_text()
    start = app.index("const hoarDay")
    code = (f"const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];{app[start:app.index(chr(10) + '};', start) + 3]}"
            f"console.log(hoarDay({json.dumps(r)}));")
    assert subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout == "seen 5 Dec\n"


@needs_node
def test_on_the_surface_melted_and_not_reported_yet():
    assert _at([_layer([["2026-12-05T00", 160]])])[0][0]["state"] == "surface"
    assert _at([_layer([["2026-12-05T00", 160.4]])])[0][0]["state"] == "surface"  # rounding
    assert _at([_layer([["2026-12-05T00", 200]])])[0][0]["state"] == "gone"
    assert _at([_layer([["2026-12-05T00", 120]])], ref="2026-12-04T18:00Z")[0] == []
    # a report is dated by the day: it shows on that day's profiles
    assert len(_at([_layer([["2026-12-05T00", 120]])], ref="2026-12-05T18:00Z")[0]) == 1


@needs_node
def test_layers_come_surface_first_and_unplaced_reports_by_date():
    rows, loose = _at([_layer([["2026-12-05T00", 60]]), _layer([["2026-12-05T00", 120]])],
                      mentions=[{"t": "2026-12-19T19:00Z", "title": "A"}, {"t": "2026-12-22T19:00Z", "title": "B"}])
    assert [r["height"] for r in rows] == [60, 30] and [x["title"] for x in loose] == ["A"]


def test_the_page_loads_the_script_and_the_deploy_checks_it():
    page = (ROOT / "web" / "profiles.html").read_text()
    assert page.index("reported-hoar.js") < page.index("app.js")
    assert "reported-hoar.js" in STATIC_FILES
