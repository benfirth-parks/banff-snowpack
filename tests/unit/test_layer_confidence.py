"""Layer confidence for the profiles page (ADR-288): the table, its build rules and the page's lookup."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS
from snowagent.ops.deploy import STATIC_FILES
from snowagent.web import layer_confidence as lc

ROOT = Path(__file__).resolve().parents[2]
TABLE = ROOT / "web" / "research-data" / "layer_confidence.json"
APP = ROOT / "web" / "app.js"
NODE = shutil.which("node")


def _slices(n_ok: int, n_bad: int, pred="FC", obs_bad="RG", mode="pits", z=0.5, month=1, season="2010-2011",
            area="banff") -> pd.DataFrame:
    rows = [dict(pred=pred, obs=pred, mode=mode, z=z, month=month, season=season, area=area)] * n_ok
    rows += [dict(pred=pred, obs=obs_bad, mode=mode, z=z, month=month, season=season, area=area)] * n_bad
    return pd.DataFrame(rows)


def test_groups_bands_and_parts():
    assert lc.grain_group("FCxr") == lc.grain_group("DH") == "facets"
    assert lc.grain_group("DFdc") == lc.grain_group("PPgp") == "new"
    assert lc.grain_group("MFcr") == lc.grain_group("IF") == "melt"
    assert lc.grain_group(None) is None and lc.grain_group("??") is None
    assert [lc.band(x) for x in (0.0, 0.33, 0.34, 0.66, 0.67, 1.0)] == ["top", "top", "mid", "mid", "low", "low"]
    assert [lc.season_part(m) for m in (11, 12, 1, 2, 3, 5)] == ["early", "early", "mid", "mid", "spring", "spring"]


def test_cells_count_past_pits_and_sum_to_one():
    d = pd.concat([_slices(80, 20), _slices(10, 90, pred="RG", obs_bad="FC", z=0.1)])
    cells = lc.grain_cells(d)
    assert len(cells) == len(lc.GROUP_ORDER) * len(lc.MODES) * len(lc.BANDS) * len(lc.SEASON_PARTS)
    for c in cells.values():
        assert abs(sum(c["p"]) - 1.0) < 0.01
    fc = cells["facets|pits|mid|mid"]
    assert fc["n"] == 100 and fc["p"][lc.GROUP_ORDER.index("facets")] == pytest.approx(0.8, abs=0.01)
    rg = cells["rounds|pits|top|mid"]
    assert rg["p"][lc.GROUP_ORDER.index("facets")] == pytest.approx(0.9, abs=0.01)
    # a cell with no slice borrows from its parents (same grain): facets in another part of the winter
    assert cells["facets|pits|mid|spring"]["n"] == 0
    assert cells["facets|pits|mid|spring"]["p"][lc.GROUP_ORDER.index("facets")] == pytest.approx(0.8, abs=0.01)


def test_shrinks_thin_cells_towards_the_parent():
    d = pd.concat([_slices(900, 100, month=1), _slices(1, 2, month=4)])  # 3 spring slices, 1 of 3 agree
    p = lc.grain_cells(d)["facets|pits|mid|spring"]["p"][lc.GROUP_ORDER.index("facets")]
    assert 0.33 < p < 0.9 and p > 0.75  # pulled most of the way back to 0.9 by 30 pseudo-counts


def test_weak_outcomes_faceted_and_clear():
    w = pd.DataFrame([
        dict(kind="forecast", case_id="a", cls="facets", fam="faceted", mid=0.5, status="hit", area="banff", season="x"),
        dict(kind="forecast", case_id="a", cls="facets", fam="faceted", mid=0.1, status="false", area="banff", season="x"),
        dict(kind="forecast", case_id="b", cls="depth_hoar", fam="faceted", mid=0.9, status="neutral", area="banff", season="x"),
        dict(kind="observed", case_id="a", cls="facets", fam="faceted", mid=0.6, status=None, area="banff", season="x"),
    ])
    f = lc.weak_outcomes(w)
    assert list(f["faceted"]) == [1.0, 0.0, 1.0]
    assert list(f["clear"]) == [1.0, 0.0, 0.0]  # 0.6 is within 0.15 of 0.5 only; case b has no clear pit layer
    assert list(f["code"]) == ["FC", "FC", "DH"]


def test_build_drops_locked_and_blind_winters(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_layer_confidence as b

    df = pd.DataFrame({"season": ["2010-2011", LOCKED_TEST_WINTERS[0], BLIND_FROM, "2030-2031"]})
    assert list(b.open_winters(df)["season"]) == ["2010-2011"]


def test_committed_table():
    t = json.loads(TABLE.read_text())
    assert t["decision"] == "ADR-288" and t["order"] == list(lc.GROUP_ORDER)
    assert not set(t["seasons"]) & set(LOCKED_TEST_WINTERS)
    assert all(s < BLIND_FROM for s in t["seasons"])
    assert len(t["grain"]) == 90 and set(t["weak"]) == {"FC", "DH", "SH"}
    for area in ("banff", "parker"):
        h = t["held_out"][area]
        assert h["brier_table"] < h["brier_one_number"]  # sorts layers better than one number for every layer
        for b in h["bins"]:
            if b["n"] >= 1000:
                assert abs(b["said"] - b["seen"]) < 0.08  # said versus seen in winters it was not counted on
    assert "research-data/layer_confidence.json" in STATIC_FILES


def _block() -> str:
    m = re.search(r"// -+ layer confidence \(ADR-288\)\n(.*?)// -+ end layer confidence", APP.read_text(), re.S)
    assert m, "layer confidence block not found in web/app.js"
    return m.group(1)


@pytest.mark.skipif(NODE is None, reason="node not installed")
@pytest.mark.parametrize(("row", "hs", "t", "from_pit"), [
    ([120, 110, "FCxr", 2.0, 200, -5, 0, 2], 120.0, "2026-01-10T18:00:00Z", True),   # top third, mid winter
    ([60, 0, "DH", 3.0, 300, -1, 0, 2], 120.0, "2026-12-10T18:00:00Z", False),       # low third, early, weather only
    ([80, 50, "RG", 3.0, 300, -3, 0, 0], 120.0, "2027-03-20T18:00:00Z", True),       # middle, spring
    ([100, 99, "MFcr", 5.0, 400, -3, 0, 1], 100.0, "2026-11-10T18:00:00Z", True),
])
def test_page_lookup_matches_python(row, hs, t, from_pit):
    table = json.loads(TABLE.read_text())
    expr = f"layerConf({json.dumps(table)}, {json.dumps(row)}, {hs}, new Date({json.dumps(t)}), {json.dumps(from_pit)})"
    out = subprocess.run([NODE, "-e", _block() + f"\nconsole.log(JSON.stringify({expr}));"],
                         capture_output=True, text=True, check=True)
    js = json.loads(out.stdout)
    rel = (hs - (row[0] + row[1]) / 2) / hs
    want = lc.lookup(table, row[2], "pits" if from_pit else "hide", rel, int(t[5:7]))
    assert js["own"] == want[lc.GROUP_ORDER.index(lc.grain_group(row[2]))]
    assert sorted(d["p"] for d in js["dist"]) == sorted(want)
    assert (js["weak"] is not None) == bool(row[7] & 2)


def test_hard_range_is_one_step_and_stops_at_fist_and_ice():
    assert lc.hard_range(3.0) == (2.0, 4.0)
    assert lc.hard_range(1.06) == (1.0, pytest.approx(2.06))
    assert lc.hard_range(5.5) == (4.5, 6.0)
    assert lc.hard_range(None) is None and lc.hard_range(float("nan")) is None


def test_hardness_rates_count_pits_inside_one_step():
    d = _slices(1000, 0).assign(ph=3.0, oh=[4.0] * 800 + [4.34] * 200)  # one step off is inside, a third more is not
    d = pd.concat([d, d.assign(season="2011-2012"), _slices(5, 0, pred="SH").assign(ph=float("nan"), oh=2.0)])
    r = lc.hardness_rates(d)
    assert r["slices"] == 2000 and r["inside"] == 0.8  # points without a model hardness are not counted
    assert r["by_group"]["facets"] == {"n": 2000, "inside": 0.8}
    assert r["by_group"]["hoar"] == {"n": 0, "inside": 0.8}  # no points: the overall rate
    assert r["held_out"]["banff"] == {"slices": 2000, "said": 0.8, "seen": 0.8}


def test_committed_hardness_rates_match_the_page_text():
    h = json.loads(TABLE.read_text())["hardness"]
    assert h["step"] == lc.HARD_STEP
    for r in h["held_out"].values():
        assert abs(r["said"] - r["seen"]) < 0.05
    page = (ROOT / "web" / "profiles.html").read_text()
    note = page[page.index('id="sim-hard"'):page.index('id="sim-table"')]
    for g, words in {"rounds": "rounds", "new": "new or decomposing", "facets": "facets", "melt": "melt forms"}.items():
        assert f"{round(100 * h['by_group'][g]['inside'])}% " in note and words in note
    assert "{:.0f}% to {:.0f}%".format(*(100 * x for x in h["winter_range"])) in note
    assert f"only {h['by_group']['hoar']['n']} points" in note


@pytest.mark.skipif(NODE is None, reason="node not installed")
@pytest.mark.parametrize("h", [1.06, 2.61, 3.0, 5.5, None])
def test_page_hard_range_matches_python(h):
    table = json.loads(TABLE.read_text())
    row = [80, 50, "FCxr", h, 300, -3, 0, 0]
    out = subprocess.run([NODE, "-e", _block() + f"\nconsole.log(JSON.stringify(hardRange({json.dumps(table)}, "
                          f"{json.dumps(row)})));"], capture_output=True, text=True, check=True)
    js, want = json.loads(out.stdout), lc.hard_range(h)
    if want is None:
        assert js is None
    else:
        assert (js["lo"], js["hi"]) == pytest.approx(want)
        assert js["inside"] == table["hardness"]["by_group"]["facets"]["inside"]
