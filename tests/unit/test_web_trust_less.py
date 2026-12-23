"""When to trust the main model's profile less (ADR-458): web/trust-less.js run in node, and its numbers file."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from snowagent.lab.training.loop import LOCKED_TEST_WINTERS
from snowagent.ops.deploy import STATIC_FILES

ROOT = Path(__file__).resolve().parents[2]
TABLE = ROOT / "web" / "research-data" / "trust_less.json"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")


def _note(profile, site="bow_summit", from_pit=False):
    code = (f"const T = require({json.dumps(str(ROOT / 'web' / 'trust-less.js'))}); "
            f"const tab = require({json.dumps(str(TABLE))}); "
            f"console.log(JSON.stringify(T.note({json.dumps(profile)}, tab, {json.dumps(site)}, {json.dumps(from_pit)})));")
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


def _p(hs, temp=-6.0, water=0.0):
    """Two equal layers of a pack `hs` cm deep: [top, bottom, grain, hardness, density, temperature, water, flags]."""
    return {"hs": hs, "L": [[hs, hs / 2, "RG", 2, 200, temp, water, 0], [hs / 2, 0, "FC", 2, 300, temp, 0.0, 2]]}


@needs_node
def test_an_ordinary_cold_midwinter_pack_gets_no_note():
    assert _note(_p(110)) is None


@needs_node
def test_deep_snow_is_flagged_at_the_banff_plots_with_the_held_out_numbers():
    o = _note(_p(160))
    table = json.loads(TABLE.read_text())
    assert o["deep"] and not o["warm"] and o["key"] == "deep" and o["mode"] == "weather"
    assert o["past"] == table["banff"]["weather"]["deep"]["held_out"]
    assert _note(_p(160), from_pit=True)["past"] == table["banff"]["pit"]["deep"]["held_out"]
    assert _note(_p(149)) is None


@needs_node
def test_warm_or_wet_snow_is_flagged_but_not_in_thin_early_snow():
    assert _note(_p(100, temp=-2.5))["key"] == "warm"
    assert _note(_p(100, temp=-3.5)) is None
    wet = _note(_p(100, temp=-5.0, water=0.4))
    assert wet["warm"] and wet["wet"]
    assert _note(_p(40, temp=-1.0, water=2.0)) is None  # thin snow is warm near the ground: not tested, not flagged
    assert _note(_p(170, temp=-1.0))["key"] == "any"


@needs_node
def test_the_mean_temperature_is_weighted_by_mass():
    # a light cold layer over a heavy warm one: the plain mean is -3.5, the mass-weighted mean is -2.5
    p = {"hs": 100, "L": [[100, 50, "PP", 1, 100, -6.5, 0, 0], [50, 0, "RG", 3, 300, -0.5 - 2 / 3, 0, 0]]}
    code = f"const T = require({json.dumps(str(ROOT / 'web' / 'trust-less.js'))}); console.log(T.read({json.dumps(p)}).temp);"
    temp = float(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)
    assert temp == pytest.approx(-2.5, abs=1e-6)


@needs_node
def test_parker_ridge_flags_warm_snow_only_and_says_the_winters_were_learned_from():
    assert _note(_p(180), site="parker_ridge") is None  # deep snow did not lower scores there
    o = _note(_p(120, temp=-2.0), site="parker_ridge", from_pit=True)
    assert o["learned"] and o["past"] == json.loads(TABLE.read_text())["parker"]["pit"]["warm"]["all_winters"]
    assert _note(_p(160), site="tak_falls")["tested"] is False


def test_the_numbers_file_passes_the_cards_pass_mark_and_is_deployed():
    t = json.loads(TABLE.read_text())
    assert t["rules"] == {"deep_m": 1.5, "warm_c": -3.0, "thin_m": 0.6, "low_score": 50.0}
    for mode in ("weather", "pit"):
        for key in ("deep", "warm"):  # lines 1, 2 and 4 of the card
            for side in ("held_out", "all_winters"):
                g = t["banff"][mode][key][side]
                assert g["gap"] <= -3.0 and g["gap_hi"] < 0
            assert t["banff"][mode][key]["held_out"]["n"] >= 30 and t["banff"][mode][key]["held_out"]["pits"] >= 15
        whole = t["banff"][mode]["any"]["held_out"]  # line 6
        assert whole["gap"] <= -4.0 and whole["gap_hi"] < 0 and 0.05 <= whole["share"] <= 0.40
        assert whole["lead_over_snowpack"] > 0  # the note must not send people to a worse source
    assert {"trust-less.js", "research-data/trust_less.json"} <= set(STATIC_FILES)
    page = (ROOT / "web" / "profiles.html").read_text()
    assert page.index("trust-less.js") < page.index("app.js") and 'id="trust-card"' in page


def test_the_builder_drops_locked_winters_and_counts_flagged_against_the_rest():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("build_trust_less", ROOT / "scripts" / "build_trust_less.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    rows = []
    for w, winter in enumerate(["2010-2011", "2011-2012", "2012-2013", LOCKED_TEST_WINTERS[0]]):
        for i in range(6):
            deep = i < 2
            for model, base in (("heldout", 60.0), ("main", 64.0), ("best_snowpack", 50.0)):
                rows.append({"case_id": f"BOW_{w}_{i}", "pit": f"BOW_{w}_{i}", "season": winter, "area": "banff",
                             "mode": "hide", "model": model, "depth": 1.8 if deep else 1.0, "pack_T": -6.0,
                             "wet_share": 0.0, "score": base - (10.0 if deep else 0.0) + w})
    out = b.build(pd.DataFrame(rows))
    g = out["banff"]["weather"]["deep"]["held_out"]
    assert (g["n"], g["n_rest"], g["gap"], g["lead_over_snowpack"]) == (6, 12, -10.0, 10.0)  # the locked winter is gone
    assert out["banff"]["weather"]["warm"]["held_out"] is None and out["parker"]["pit"]["any"]["held_out"] is None
