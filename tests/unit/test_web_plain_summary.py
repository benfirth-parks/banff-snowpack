"""The day in plain sentences (ADR-522): web/plain-summary.js in node, on small hand-made profiles."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from snowagent.ops.deploy import STATIC_FILES

WEB = Path(__file__).resolve().parents[2] / "web"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")

# top, bottom, grain, hardness, density, temperature, water, flags
OLD = [[60, 40, "DF", 2, 200, -5, 0, 0], [40, 0, "FC", 2, 250, -3, 0, 2]]
NOW = [[80, 60, "PP", 1, 100, -9, 0, 0], [60, 40, "DF", 2, 200, -5, 0, 0], [40, 0, "FC", 2, 250, -3, 0, 2]]
PIT = {"id": "p1", "t": "2027-01-05T19:00", "hs": 60, "L": [[60, 40, "DF", 3, 200], [40, 10, "FC", 1, 250], [10, 0, "RG", 3, 250]]}


def _weak(day="2027-01-09", depth=20.0, load=0.0, **kw):
    layer = {"id": 1, "grain": "FC", "depth": depth, "signs": 2, "weak": True, "load3_mm": load, **kw}
    return {"tracks": [{"id": 1, "name": "x"}], "days": [{"t": day, "layers": [layer]}]}


def _lines(now=NOW, weak=None, pits=(), t="2027-01-10T12", site="bow_summit", before=OLD):
    prof = lambda t, L: {"t": t, "hs": L[0][0], "L": L}  # noqa: E731
    main = {"nowcast": [prof("2027-01-05T20", before), prof("2027-01-09T18", before), prof(t, now)],
            "restarts": {"pits": [{"id": p["id"], "t": p["t"]} for p in pits]}}
    d = {"site": site, "main": main, "pits": list(pits), "weak": weak}
    code = f"""
      global.SincePit = require({json.dumps(str(WEB / 'since-pit.js'))});
      global.TrustLess = require({json.dumps(str(WEB / 'trust-less.js'))});
      const P = require({json.dumps(str(WEB / 'plain-summary.js'))}), d = {json.dumps(d)};
      d.trust = require({json.dumps(str(WEB / 'research-data' / 'trust_less.json'))});
      const utc = (t) => new Date(t.length === 13 ? t + ":00:00Z" : t.slice(0, 16) + ":00Z");
      const r = P.lines(d, {{ fmtDay: (x) => x.toISOString().slice(5, 10), dayNo: (x) => Math.floor(x / 86400e3), utc }});
      console.log(JSON.stringify(r));"""
    r = json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)
    return None if r is None else {x["key"]: x["text"] for x in r}


def test_weather_only_day_places_the_weak_layer_in_todays_profile():
    r = _lines(weak=_weak(load=20))
    assert r["pack"] == "About 40 cm of new and settling snow over 40 cm of facets."
    # 20 cm down in yesterday's 60 cm profile; 20 cm of new snow since puts the same layer 40 cm down
    assert r["weak"] == ("The weak layer to watch first is facets 40 cm down. The snow above it gained 20 mm of water in the "
                         "3 days to 01-09.")
    assert "weather alone" in r["pit"] and "since" not in r and "trust" not in r


def test_since_the_pit_and_a_weak_layer_is_never_called_healed():
    r = _lines(weak=_weak(), pits=[PIT])
    assert r["since"] == "Since the 01-05 pit (5 days ago) the snow is 20 cm deeper."
    assert "Treat it as still there" in r["healed"] and "(facets)" in r["healed"]


def test_hardening_is_said_and_softening_is_not():
    harder = [NOW[0], [60, 40, "DF", 3, 200, -5, 0, 0], NOW[2]]
    softer = [NOW[0], [60, 40, "DF", 1, 200, -5, 0, 0], NOW[2]]
    assert "20 cm of the older snow has got harder" in _lines(harder, pits=[PIT])["since"]
    assert not re.search("harder|softer", _lines(softer, pits=[PIT])["since"])


def test_thin_layers_are_folded_and_bands_add_up():
    L = [[80, 60, "DF", 1, 100, -5, 0, 0], [60, 58, "MFcr", 4, 300, -4, 0, 1], [58, 30, "RG", 3, 250, -4, 0, 0],
         [30, 10, "FCxr", 3, 250, -3, 0, 4], [10, 0, "DH", 2, 250, -2, 0, 2]]
    text = _lines(L)["pack"]
    assert "melt" not in text and "rounding facets" in text and text.endswith("with depth hoar at the ground.")
    assert sum(int(x) for x in re.findall(r"(\d+) cm", text)) == 80


def test_tracker_too_old_or_from_before_a_new_pit_is_not_used():
    assert "weak" not in _lines(weak=_weak(day="2027-01-01"))
    late = {**PIT, "t": "2027-01-09T21:00"}
    assert "next update" in _lines(weak=_weak(), pits=[late])["weak"]


def test_no_weak_layer_no_snow_and_warm_snow():
    assert _lines(weak=_weak(weak=False))["weak"] == "The model has no buried weak layer."
    assert _lines([[0, 0, "PP", 1, 100, -5, 0, 0]]) is None
    wet = [[80, 0, "MF", 2, 350, 0, 2.0, 0]]
    r = _lines(wet, pits=[PIT])
    assert "warm or wet" in r["trust"] and r["pack"] == "Nearly the whole pack is melt-freeze snow."
    assert "healed" not in r  # the pit's weak layer has turned to melt forms


def test_the_today_page_loads_it_and_the_deploy_ships_it():
    html = (WEB / "index.html").read_text()
    order = [html.index(f'src="{f}"') for f in ("since-pit.js", "trust-less.js", "plain-summary.js", "today.js")]
    assert order == sorted(order)
    assert {"plain-summary.js", "trust-less.js", "research-data/trust_less.json"} <= set(STATIC_FILES)
