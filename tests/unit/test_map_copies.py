"""Ten weather runs on the regional map (ADR-743): the counts, the fit, the live file and the page's JS."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS
from snowagent.ops.deploy import STATIC_FILES
from snowagent.web import map_copies as mc

ROOT = Path(__file__).resolve().parents[2]
REGION = ROOT / "web" / "research-data" / "region"
FIT, REL = json.loads((REGION / "weather_copies.json").read_text()), json.loads((REGION / "reliability.json").read_text())
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")
SHOWN = [[50, "FC", None], [50, "DF", None]]


def test_differ_counts_runs_with_another_type_at_the_same_share_of_the_depth():
    same_deeper = [[100, "DH"], [100, "PP"]]  # facets and depth hoar are one type, and depth is not compared
    rounds_below = [[50, "RG"], [50, "DF"]]
    d = mc.differ(SHOWN, [same_deeper] * 7 + [rounds_below] * 2 + [[]])
    assert d == "3" * 25 + "1" * 25  # the run with no snow differs everywhere
    assert mc.differ(SHOWN, [rounds_below] * 10)[:25] == "a" * 25
    assert mc.differ([[10, "XX", None]], [same_deeper])[0] == mc.NO_TYPE


def _slices(n=12, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for w in ("2015-2016", "2016-2017", "2017-2018"):
        for p in range(n):
            for _ in range(20):
                dis = rng.choice([0.0, 0.5])
                rows.append({"id": f"{w}-{p}", "winter": w, "pg": "facets", "band": "low", "dis": dis,
                             "hit": float(rng.random() < (0.9 if dis == 0 else 0.4))})
    return pd.DataFrame(rows)


def test_fit_learns_that_disagreement_means_less_sure():
    s = _slices()
    b = mc.coef(s)
    assert b[2] < -2
    h = mc.held_out(mc.judged(s))
    assert h["winters_better"] == 3 and h["error_with_runs"] < h["error_table"]
    assert h["right"]["agree"] == pytest.approx(0.9, abs=0.05) and h["right"]["disagree"] == pytest.approx(0.4, abs=0.05)


def test_the_file_matches_the_map_and_uses_open_winters_only():
    assert not set(FIT["seasons"]) & set(LOCKED_TEST_WINTERS) and max(FIT["seasons"]) < BLIND_FROM
    assert (FIT["variant"], FIT["model_config_sha256"], FIT["pits"]) == (REL["variant"], REL["model_config_sha256"], REL["pits"])
    assert FIT["held_out"]["error_table"] == REL["held_out"]["error_table"]
    assert "research-data/region/weather_copies.json" in STATIC_FILES


def test_a_spot_without_the_compiled_column_has_no_runs(monkeypatch):
    from snowagent.lab.agents import fastcol

    monkeypatch.setattr(fastcol, "handles", lambda ext: False)
    assert mc.spot(None, lambda: ({}, None), "x", "VIRT", 1.0, SHOWN) is None


def _run(expr: str):
    code = (f"const R = require({json.dumps(str(ROOT / 'web' / 'region-reliability.js'))});"
            f"const T = require({json.dumps(str(REGION / 'reliability.json'))}), F = require({json.dumps(str(REGION / 'weather_copies.json'))});"
            f"console.log(JSON.stringify({expr}));")
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


@needs_node
def test_the_page_does_the_same_sum():
    prof = [[30, "DH"], [25, "FCxr"], [20, "RG"], [12, "DF"], [2, "MF"]]
    dig = "0123456789a" * 4 + "000000"
    file = mc.live_file({"s": {"t": "2026-12-24T06", "d": dig}, "none": None}, {"run_id": "r1"})
    assert set(file["spots"]) == {"s"}
    u = json.dumps(file)
    got = _run(f"R.expected(T, {json.dumps(prof)}, R.runsAt({u}, F, 'r1', 's', '2026-12-24T06'))")
    assert got == pytest.approx(mc.expected_match(REL["table"], prof, dig, FIT["coef"]))
    assert _run(f"[R.runsAt({u}, F, 'r2', 's', '2026-12-24T06'), R.runsAt({u}, F, 'r1', 's', '2026-12-23T06')]") == [None, None]


@needs_node
def test_the_page_lowers_a_layer_the_runs_disagree_on_and_leaves_crusts():
    runs = "{d: Array(50).fill(8), n: 10, coef: F.coef}"
    low, plain = _run(f"R.layer(T, 'FC', 0, 30, 100, {runs})"), _run("R.layer(T, 'FC', 0, 30, 100)")
    assert low["p"] < plain["p"] - 0.3 and low["table"] == plain["p"] and low["differ"] == 8
    crust = _run(f"R.layer(T, 'MFcr', 40, 40.4, 100, {runs})")  # thinner than a height step
    assert crust["p"] == REL["crust_near"]["p"] and crust["differ"] == 8
    assert "8 of 10 runs on slightly different weather" in _run(f"R.words(R.layer(T, 'FC', 0, 30, 100, {runs}))")
