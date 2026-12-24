"""Today against the same date in past winters (ADR-747): web/unusual.js in node, its table and the table's builder."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from snowagent.ops.deploy import STATIC_FILES

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
TABLE = WEB / "research-data" / "past_winters.json"
_spec = importlib.util.spec_from_file_location("build_past_winters", ROOT / "scripts" / "build_past_winters.py")
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

ROWS = [[60, 40, "DF", 2, 200, -5, 0, 0], [40, 10, "RG", 3, 250, -3, 0, 0], [10, 0, "DH", 1, 250, -1, 0, 2]]


def _node(expr: str):
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    code = f"const U = require({json.dumps(str(WEB / 'unusual.js'))}); console.log(JSON.stringify({expr}));"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def _table(depths, bases, days=181):
    winters = {f"{2015 + i}-{16 + i}": {"depth_cm": [d] * days, "base_hardness": [b] * days}
               for i, (d, b) in enumerate(zip(depths, bases, strict=True))}
    return {"model": "m1", "days": days, "plots": {"bow_summit": {"station": "Bow Summit", "winters": winters}}}


def _note(table, depth=50.0, model="m1", d0="2026-12-20", now="2026-12-23T18:00:00Z", rows=ROWS, daily=None):
    daily = daily or {"d0": d0, "hs_station": [depth, depth, depth, depth]}
    main = {"id": model, "nowcast": [{"t": now[:13], "hs": 60, "L": rows}]}
    return _node(f"(() => {{ const o = U.note({json.dumps(table)}, 'bow_summit', {json.dumps(main)}, {json.dumps(daily)}, "
                 f"Date.parse('{now}')); return o && {{ o, depth: U.depthText(o, '23 Dec'), base: U.baseText(o) }}; }})()")


def test_thin_and_soft_against_past_winters():
    r = _note(_table([60, 70, 80, 90, 40], [2, 3, 3, 4, 3]))
    assert r["o"]["depth"]["side"] == "low" and r["depth"]["head"] == "Thin for the date"
    assert r["depth"]["rest"] == "the Bow Summit sensor reads 50 cm. On 23 Dec it read more in 4 of 5 past winters."
    # bottom fifth of 60 cm: 10 cm of hardness 1 and 2 cm of hardness 3 = 1.33, softer than all five
    assert r["o"]["base"]["value"] == pytest.approx(16 / 12)
    assert r["base"]["rest"] == "the model's bottom fifth of the pack is softer than in all 5 past winters."


def test_an_ordinary_day_is_not_called_unusual():
    r = _note(_table([40, 45, 55, 60, 70], [1, 1.2, 1.5, 2, 3]))
    assert r["depth"]["head"] == "Usual depth for the date" and r["base"] is None


def test_deep_side_and_ties():
    assert _note(_table([10, 20, 30, 40, 60], [2] * 5))["depth"]["head"] == "Deep for the date"
    assert _note(_table([50] * 5, [2] * 5))["depth"]["head"] == "Usual depth for the date"


def test_nothing_is_said_without_a_fair_comparison():
    past = _table([60, 70, 80, 90, 40], [2, 3, 3, 4, 3])
    assert _note(past, model="another")["base"] is None  # the table is another model's
    assert _note(_table([60, 70, 80, 90], [2, 3, 3, 4])) is None  # four winters are too few
    assert _note(past, d0="2026-12-10")["depth"] is None  # an old reading
    jump = {"d0": "2026-12-22", "hs_station": [50, 150]}
    assert _note(past, daily=jump)["depth"] is None  # a jump the snow can't make
    assert _note(past, now="2027-07-10T18:00:00Z", d0="2027-07-07") is None  # outside November to April


@pytest.mark.parametrize("y", [2026, 2027])  # 2028 has a 29 February
def test_page_and_table_count_days_alike(y):
    days = build.winter_days(y)
    assert len(days) == 181
    ms = [int(d.timestamp() * 1000) for d in days]
    assert _node(f"{json.dumps(ms)}.map((t) => U.dayIndex(t, 181))") == list(range(181))
    if y == 2027:
        assert _node("U.dayIndex(Date.UTC(2028, 1, 29, 12), 181)") == list(days.strftime("%m-%d")).index("02-28")


def test_page_and_table_measure_the_ground_layer_alike():
    gap = [[60, 11, "DF", 2, 0, 0, 0, 0], [11, 0, "DH", None, 0, 0, 0, 0]]
    for rows in (ROWS, gap, []):
        want = build.base_hardness(rows)
        got = _node(f"U.baseHardness({json.dumps(rows)})")
        assert got == (None if want is None else pytest.approx(want))
    assert build.base_hardness(gap) is None


def test_ground_layer_median_stops_at_the_last_pit():
    soft, hard = [[50, 0, "DH", 1, 0, 0, 0, 0]], [[50, 0, "RG", 4, 0, 0, 0, 0]]
    now = [{"t": f"2027-01-{d:02d}T{h:02d}", "L": hard if d < 10 else soft} for d in (7, 8, 9, 10) for h in (6, 18)]
    for pits, want in (([], 4), (["2027-01-10T01:00"], 1)):
        assert build.ground_hardness(now, pits, "2027-01-10T18") == want
        main = {"nowcast": now, "restarts": {"pits": [{"t": t} for t in pits]}}
        assert _node(f"U.groundHardness({json.dumps(main)})") == want


def test_builder_drops_a_stuck_sensor_and_smooths_one_bad_day():
    t = pd.date_range("2026-01-01", periods=24 * 10, freq="h", tz="UTC")
    hs = pd.Series(1.0 + 0.001 * (np.arange(len(t)) % 7), index=t)
    hs.iloc[24:120] = 3.75
    kept, starts = build.drop_stuck(hs)
    assert kept.max() < 1.1 and starts == [t[24]]
    hs = pd.Series(1.0, index=t)
    hs.iloc[48:72] = 2.0
    assert build.daily_depth(hs, t.floor("D").unique()).max() == 100


def test_the_published_table_and_the_page():
    d = json.loads(TABLE.read_text())
    assert d["schema"] == "past-winters/1" and set(d["plots"]) == set(build.STATIONS)
    for p in d["plots"].values():
        assert len(p["winters"]) >= 8 and "2026-27" not in p["winters"]  # finished winters only
        for w in p["winters"].values():
            assert len(w["depth_cm"]) == len(w["base_hardness"]) == d["days"]
            assert all(v is None or 0 <= v <= 300 for v in w["depth_cm"])
            assert all(v is None or 1 <= v <= 6 for v in w["base_hardness"])
    assert {"unusual.js", "research-data/past_winters.json"} <= set(STATIC_FILES)
    html = (WEB / "index.html").read_text()
    assert html.index('src="unusual.js"') < html.index('src="today.js"')
