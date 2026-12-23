"""Reported surface hoar beside the model's facets (ADR-482): web/weak-beside.js run in node on a hand-made tracker day."""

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


def _run(expr: str):
    code = f"const W = require({json.dumps(str(ROOT / 'web' / 'weak-beside.js'))}); console.log(JSON.stringify({expr}));"
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


def _day(reported, layers=None, hs=100.0):
    layers = layers if layers is not None else [
        {"id": 0, "grain": "FC", "depth": 40.0, "dz": 10.0}, {"id": 1, "grain": "CR", "depth": 60.0, "dz": 5.0},
        {"id": 2, "grain": "DH", "depth": 80.0, "dz": 25.0}]  # dz runs past the ground: cut at the snow depth
    tr = {"tracks": [{"id": 0, "name": "Nov 25 facets"}, {"id": 1, "name": "Nov 9 crust"}, {"id": 2, "name": "basal depth hoar"}],
          "days": [{"t": "2026-12-20", "hs": hs, "layers": layers}], "reported": {"layers": reported}}
    return _run(f"W.day({json.dumps(tr)}, 0)")


def _rep(depth, grain="RG", first="2026-12-05"):
    return {"name": "Dec 7 surface hoar (reported)", "about": False, "first_seen": first,
            "depth": [] if depth is None else [[0, depth, grain]]}


@needs_node
def test_crusts_are_left_out_and_the_share_is_of_the_snow_depth():
    out = _day([])
    assert [(x["name"], x["top"], x["bottom"]) for x in out["model"]] == [("Nov 25 facets", 40, 50), ("basal depth hoar", 80, 100)]
    assert out["share"] == pytest.approx(0.30)
    assert _day([], layers=[], hs=0)["share"] == 0


@needs_node
def test_a_reported_layer_lies_in_a_model_layer_or_near_one():
    inside, top, above, below = _day([_rep(45, "FC"), _rep(39.6), _rep(30), _rep(62, "MFcr")])["reported"]
    assert inside["inside"]["name"] == top["inside"]["name"] == "Nov 25 facets"  # hoar lies on top of the old surface
    assert (above["nearest"]["name"], above["gap"]) == ("Nov 25 facets", 10)  # the model's layer is deeper
    assert (below["nearest"]["name"], below["gap"]) == ("Nov 25 facets", -12)  # and here higher


@needs_node
def test_not_buried_melted_not_reported_yet_and_no_model_layer():
    assert [x["state"] for x in _day([_rep(1.0), _rep(None), _rep(30, first="2026-12-21")])["reported"]] == ["surface", "gone"]
    [x] = _day([_rep(30)], layers=[])["reported"]
    assert x["state"] == "buried" and "inside" not in x and "nearest" not in x


@needs_node
def test_labels_keep_their_distance_and_stay_in_the_picture():
    assert _run("W.spread([50, 52, 200], 15, 10, 300)") == [50, 65, 200]
    assert _run("W.spread([299, 295], 15, 10, 300)") == [300, 285]


def test_the_page_loads_the_script_and_the_deploy_checks_it():
    page = (ROOT / "web" / "weak-layers.html").read_text()
    assert page.index("weak-beside.js") < page.index("weak-layers.js")
    assert "weak-beside.js" in STATIC_FILES
