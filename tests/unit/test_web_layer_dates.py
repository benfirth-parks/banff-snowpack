"""When each layer was buried, and why, on the profiles page (ADR-466): web/layer-dates.js run in node."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from snowagent.ops.deploy import STATIC_FILES

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")


def _prof(day, *layers):
    """A daily profile; layers from the ground up: (cm, density, grain, temperature, water %, flags)."""
    rows, z = [], 0.0
    for dz, rho, *rest in layers:
        grain, temp, lwc, flags = (*rest, *("RG", -5, 0, 0)[len(rest):])
        rows.insert(0, [z + dz, z, grain, 1, rho, temp, lwc, flags])
        z += dz
    return {"t": f"{day}T18", "hs": z, "L": rows}


def _layers(nowcast, pits=(), hourly=None):
    code = (f"const D = require({json.dumps(str(ROOT / 'web' / 'layer-dates.js'))});"
            f"console.log(JSON.stringify(D.layers(D.history({json.dumps(nowcast)}, {json.dumps(list(pits))}), {json.dumps(hourly)})));")
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


def _hourly(start, days, ta, rain_at=None):
    n = 24 * days
    return {"t0": f"{start}T00", "ta": [ta] * n, "psum": [1.0 if rain_at and rain_at[0] <= i < rain_at[1] else 0 for i in range(n)]}


OLD = [_prof("2026-11-01", (20, 200)), _prof("2026-11-05", (16, 250)),  # settles, no new snow
       _prof("2026-11-06", (15, 266.7), (30, 100)), _prof("2026-11-20", (14, 285.7), (20, 150))]


@needs_node
def test_a_layer_is_buried_on_the_last_day_the_surface_stood_at_its_top():
    top, old = _layers(OLD)
    assert top["buried"]["how"] == "top"
    assert old["buried"]["how"] == "about" and old["buried"]["t"].startswith("2026-11-05")


@needs_node
def test_later_than_the_tested_early_pits_the_date_is_a_range():
    late = [*OLD, _prof("2027-01-20", (12, 333.3), (18, 166.7))]
    b = _layers(late)[1]["buried"]
    assert b["how"] == "between" and (b["from"][:10], b["to"][:10]) == ("2026-10-22", "2026-11-19")


@needs_node
def test_after_a_pit_older_snow_gets_a_range_and_newer_snow_no_date():
    # the pit's column holds twice the water: the old layer is found again by its share of the depth, not its water
    run = [*OLD, _prof("2026-11-21", (14, 500), (20, 400)), _prof("2026-11-25", (14, 500), (20, 400), (10, 100)),
           _prof("2026-11-26", (14, 500), (20, 400), (10, 100), (10, 80))]
    top, new, mid, old = _layers(run, [{"t": "2026-11-21T17:00"}])
    assert top["buried"]["how"] == "top"
    assert new["buried"]["how"] == "since" and "from" not in new["buried"]
    assert mid["buried"]["how"] == "since"  # the pit's own surface, buried by the first snow after it
    b = old["buried"]
    assert b["how"] == "between" and b["from"].startswith("2026-10-19")
    assert b["to"].startswith("2026-11-21")  # never later than the pit it was seen in
    assert old["cause"] == {"kind": "rounds", "inPit": True}


@needs_node
def test_facets_carry_the_temperature_change_and_the_air_of_the_days_they_formed_in():
    cold = [_prof(f"2026-11-{d:02d}", (10, 200, "RG", -2), (10, 200, "FC" if d >= 8 else "DF", -4), (10, 200, "RG", -6))
            for d in range(3, 15)]
    cold.insert(0, _prof("2026-11-02", (10, 200, "RG", -2)))
    c = _layers(cold, hourly=_hourly("2026-11-01", 14, -12.0))[1]["cause"]
    assert c["kind"] == "facets" and c["gradient"] == pytest.approx(20)
    assert c["air"]["mean"] == pytest.approx(-12)


@needs_node
def test_a_crust_carries_the_warmth_and_rain_that_wet_it():
    days = [_prof("2026-11-02", (20, 200)), _prof("2026-11-03", (18, 230, "MF", 0, 2.0)),
            _prof("2026-11-04", (17, 250, "MFcr", -3, 0, 1)), _prof("2026-11-10", (17, 250, "MFcr", -3, 0, 1))]
    h = _hourly("2026-11-01", 11, 2.5, rain_at=(50, 62))
    c = _layers(days, hourly=h)[0]["cause"]
    assert c["kind"] == "crust" and c["air"]["max"] == 2.5 and c["air"]["rain"] == 12
    assert _layers(days)[0]["cause"]["air"] is None  # no weather on file: none is made up
    h["ta"][30:60] = [None] * 30
    assert _layers(days, hourly=h)[0]["cause"]["air"] is None


@needs_node
def test_a_layer_whose_snow_melted_away_and_an_empty_run_do_not_fail():
    start = datetime(2026, 10, 1)
    run = [{"t": f"{start + timedelta(days=i):%Y-%m-%d}T18", "hs": 0, "L": []} for i in range(3)]
    assert _layers([*run, _prof("2026-10-05", (5, 100, "PP"))])[0]["buried"]["how"] == "top"


def test_the_page_loads_it_and_it_is_deployed():
    page = (ROOT / "web" / "profiles.html").read_text()
    assert page.index("layer-dates.js") < page.index('src="app.js"') and 'id="dates-card"' in page
    assert "layer-dates.js" in STATIC_FILES
