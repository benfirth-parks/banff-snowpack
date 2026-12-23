"""What to check when you dig (ADR-474): the past-pit counts, the page's web/what-to-check.js in node, and its table."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest

from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS
from snowagent.ops.deploy import STATIC_FILES
from snowagent.web import what_to_check as wc

ROOT = Path(__file__).resolve().parents[2]
TABLE = ROOT / "web" / "research-data" / "what_to_check.json"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")


def _case(case, pred, obs, season="2010-2011", month="01"):
    return [{"area": "banff", "mode": "hide", "case_id": case, "season": season, "month": month, "side": s, "major": m,
             "top": t, "bottom": b} for s, rows in (("pred", pred), ("obs", obs)) for m, t, b in rows]


def _note(layers, hs, site="bow_summit", from_pit=False, t="2027-01-10T12:00Z", table=None):
    tab = json.dumps(table) if table else f"require({json.dumps(str(TABLE))})"
    code = (f"const W = require({json.dumps(str(ROOT / 'web' / 'what-to-check.js'))}); console.log(JSON.stringify("
            f"W.note({json.dumps({'hs': hs, 'L': layers})}, {tab}, {json.dumps(site)}, {json.dumps(from_pit)}, new Date({json.dumps(t)}))));")
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


def test_a_layer_is_wrong_only_when_its_kind_is_neither_there_nor_near():
    pred = [("DF", 0, 0.4), ("RG", 0.4, 0.5), ("FC", 0.5, 1.0)]
    drawn, tests = wc.outcomes(pd.DataFrame(
        _case("far", pred, [("DF", 0, 0.4), ("FC", 0.4, 1.0)]) +  # no rounds in the pit
        _case("near", pred, [("DF", 0, 0.5), ("RG", 0.5, 0.6), ("DH", 0.6, 1.0)])))  # rounds 10% lower
    wrong = drawn.set_index(["case_id", "g"])["wrong"]
    assert wrong["far", "rounds"] == 1 and wrong["near", "rounds"] == 0
    assert drawn.set_index(["case_id", "g"])["there"]["far", "rounds"] == "facets"
    assert wrong["far", "facets"] == wrong["near", "facets"] == 0
    assert len(tests) == 2 and tests["crust"].sum() == 0


def test_left_out_counts_missed_crusts_and_buried_hoar_only():
    pred = [("DF", 0, 0.5), ("FC", 0.5, 1.0)]
    _, t = wc.outcomes(pd.DataFrame(
        _case("a", pred, [("SH", 0, 0.01), ("DF", 0.01, 0.5), ("MF", 0.5, 0.55), ("FC", 0.55, 1.0)]) +  # hoar on the surface
        _case("b", pred, [("DF", 0, 0.3), ("SH", 0.3, 0.31), ("FC", 0.31, 1.0)])))
    t = t.set_index("case_id")
    assert (t.loc["a", "crust"], t.loc["a", "hoar"]) == (1, 0)
    assert (t.loc["b", "crust"], t.loc["b", "hoar"]) == (0, 1)


def test_named_layers_keep_to_the_cut_and_the_maximum():
    d = pd.DataFrame({"area": "banff", "mode": "hide", "case_id": ["a"] * 5 + ["b"] * 2})
    p = pd.Series([0.5, 0.4, 0.3, 0.26, 0.1, 0.2, 0.1])
    assert wc.named(p, d).tolist() == [True, True, True, False, False, False, False]


@needs_node
def test_page_and_python_read_the_same_cell():
    table = json.loads(TABLE.read_text())
    # 100 cm: a 3 cm crust at 20 cm above the ground, a 6 cm band of rounds in the middle
    layers = [[100, 60, "DF"], [60, 54, "RG"], [54, 23, "FC"], [23, 20, "MFcr"], [20, 0, "DH"]]
    o = _note(layers, 100)
    assert all(x["chance"] >= table["cut"] for x in o["layers"]) and len(o["layers"]) <= table["max"]
    got = {x["group"]: x["chance"] for x in o["layers"]}
    for g, top, bottom in (("rounds", 60, 54), ("melt", 23, 20)):
        mid = 1 - (top + bottom) / 200
        key = "|".join([g, wc.thickness_class((top - bottom) / 100), wc.band(mid), "hide", "mid"])
        assert got[g] == table["wrong"][key]
    assert [x["kind"] for x in o["leftOut"]] == ["hoar"] and o["past"] == table["held_out"]["banff|hide"]


@needs_node
def test_note_without_doubtful_layers_untested_plot_and_no_profile():
    o = _note([[50, 0, "FC"]], 50, site="tak_falls", from_pit=True)
    assert o["layers"] == [] and o["leftOut"] == [] and o["tested"] is False and o["area"] == "banff"
    assert _note([], 0) is None


def test_the_table_uses_open_winters_and_its_named_layers_were_wrong_more_often():
    t = json.loads(TABLE.read_text())
    assert not set(t["seasons"]) & set(LOCKED_TEST_WINTERS) and max(t["seasons"]) < BLIND_FROM
    assert len(t["wrong"]) == 5 * 3 * 3 * 2 * 3 and all(0 <= v <= 1 for v in t["wrong"].values())
    for r in t["held_out"].values():
        assert r["named_wrong"] > 2 * r["rest_wrong"]


def test_the_pages_load_it_and_the_deploy_ships_it():
    assert {"what-to-check.js", "research-data/what_to_check.json"} <= set(STATIC_FILES)
    for page, user in (("profiles.html", "app.js"), ("index.html", "today.js")):
        html = (ROOT / "web" / page).read_text()
        assert html.index('src="what-to-check.js"') < html.index(f'src="{user}')
