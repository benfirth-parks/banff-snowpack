"""Past-pit reliability of the regional map's layers (ADR-440): the counts, the held-out rule, the file and the page's JS."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest

from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS
from snowagent.ops.deploy import STATIC_FILES
from snowagent.web import map_reliability as mr

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "web" / "research-data" / "region" / "reliability.json"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")


def _pit(*layers, hs=100):
    return {"header": {"hs_cm": hs}, "height_reference": "height_above_ground",
            "layers": [{"top_cm": t, "bottom_cm": b, "grain_form": g} for t, b, g in layers]}


def _slices(pit, winter, pg, hits):
    return [{"id": pit, "winter": winter, "pg": pg, "og": pg if h else "rounded", "band": "low", "hit": float(h)}
            for h in hits]


def test_slices_compare_at_the_same_share_of_the_depth():
    # the map's pack is half as deep; its layers cover the same shares, except that its top fifth is rounds
    rows, crusts, hs, hm = mr.pit_slices(_pit((100, 50, "DF"), (50, 0, "FC")), [[25, "DH", None], [15, "PP", None], [10, "RG", None]])
    assert (hs, hm, crusts) == (100.0, 50.0, [])
    assert sum(r["hit"] for r in rows) / len(rows) == pytest.approx(0.8)
    assert {r["og"] for r in rows if r["pg"] == "rounded"} == {"new"}


def test_a_crust_counts_when_the_pit_has_one_near_it():
    pit = _pit((100, 60, "DF"), (60, 58, "MFcr"), (58, 0, "FC"))
    near = [[50, "FC", None], [1, "MFcr", None], [49, "DF", None]]
    far = [[10, "FC", None], [1, "MFcr", None], [89, "DF", None]]
    assert mr.pit_slices(pit, near)[1] == [True] and mr.pit_slices(pit, far)[1] == [False]


def test_a_thin_layer_weighs_by_its_pits_and_never_by_its_own_winter():
    # one-slice wet layers at 20 pits, never right: the chance is close to zero although they hold little depth
    s = [x for i in range(20) for x in _slices(f"a{i}", "2016-2017", "facets", [1] * 9) + _slices(f"a{i}", "2016-2017", "melt", [0])]
    cells = pd.DataFrame({"pg": ["melt", "facets"], "band": ["low", "low"]})
    p = mr.predict(pd.DataFrame(s), cells)
    assert p[0] < 0.05 and p[1] > 0.95
    # a winter's own pits do not help it: facets wrong there are still said to be right by the other winter
    h = mr.held_out(pd.DataFrame(s + [x for i in range(3) for x in _slices(f"b{i}", "2017-2018", "facets", [0] * 9)]))
    assert h["winters"] == 2 and h["error_table"] > 0.05


def test_build_refuses_locked_and_blind_winters():
    spec = importlib.util.spec_from_file_location("build_map_reliability", ROOT / "scripts" / "build_map_reliability.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    for season in (sorted(LOCKED_TEST_WINTERS)[0], BLIND_FROM):
        with pytest.raises(ValueError, match="locked or blind"):
            b.load([{"id": "x", "season0": int(season[:4]), "layers": [[1, "FC", None]]}])


def test_the_file_matches_the_map_it_describes():
    d, index = json.loads(FILE.read_text()), json.loads((FILE.parent / "index.json").read_text())
    assert not set(d["seasons"]) & set(LOCKED_TEST_WINTERS) and max(d["seasons"]) < BLIND_FROM
    assert d["variant"] == index["default_variant"] and d["winters"] == index["winters"]
    assert d["model_config_sha256"] == index["model_config_sha256"]  # rebuild both together
    assert set(d["march"]) == {s["id"] for s in index["spots"]}
    assert sum(p["n"] for p in d["places"]) == d["pits"]
    assert d["held_out"]["error_table"] < d["held_out"]["error_one_number"]
    assert {"region-reliability.js", "research-data/region/reliability.json"} <= set(STATIC_FILES)


def _run(expr: str):
    code = (f"const R = require({json.dumps(str(ROOT / 'web' / 'region-reliability.js'))});"
            f"const T = require({json.dumps(str(FILE))}); console.log(JSON.stringify({expr}));")
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


@needs_node
def test_the_page_says_what_the_table_says():
    tab = json.loads(FILE.read_text())
    prof = [[30, "DH"], [0, "SH"], [25, "FCxr"], [1, "MFcr"], [20, "RG"], [12, "DF"], [2, "MF"]]
    assert _run(f"R.expected(T, {json.dumps(prof)})") == pytest.approx(mr.expected_match(tab["table"], prof))
    low = _run("R.layer(T, 'FC', 0, 30, 100)")
    assert low["p"] == pytest.approx(tab["table"]["facets|low"]["p"]) and low["n"] == tab["table"]["facets|low"]["n"]
    assert _run("R.layer(T, 'MFcr', 40, 41, 100).p") == tab["crust_near"]["p"]
    assert _run("[R.short(R.layer(T, 'PP', 0, 10, 100)), R.layer(T, 'XX', 0, 10, 100)]") == ["few pits", None]
    assert _run("['2026-12-22T14:00', '2027-04-30', '2026-11-29', '2027-05-02'].map((t) => R.covers(T, t))") == [True, True, False, False]


@needs_node
def test_a_spot_far_from_any_pit_says_so():
    w = _run("[R.placeWords(T, {lat: 52.18, lon: -117.1, elev: 2300}), R.placeWords(T, {lat: 51.4985, lon: -116.4961, elev: 1800})]")
    assert "largely unchecked" in w[0] and "2,250 m and up" in w[0]
    assert "unchecked" not in w[1] and "below 1,900 m" in w[1]
