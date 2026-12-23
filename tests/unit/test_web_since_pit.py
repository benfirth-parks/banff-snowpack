"""What changed since the last pit (ADR-420): web/since-pit.js run in node on hand-made profiles, and its rates file."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from snowagent.lab.training.loop import LOCKED_TEST_WINTERS
from snowagent.ops.deploy import STATIC_FILES

ROOT = Path(__file__).resolve().parents[2]
RATES = ROOT / "web" / "research-data" / "since_pit.json"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")


def _run(expr: str):
    code = f"const S = require({json.dumps(str(ROOT / 'web' / 'since-pit.js'))}); console.log(JSON.stringify({expr}));"
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


def _p(hs, *layers):
    return {"hs": hs, "L": [[t, b, g, h, rho, -5, 0, f] for t, b, g, h, rho, f in layers]}


PIT = _p(100, (100, 60, "DF", 1, None, 0), (60, 30, "RG", 3, None, 0), (30, 0, "DH", 1, None, 0))
# on day one the model reads the pit's rounds as facets and its depth hoar a step harder: neither is a change
START = _p(100, (100, 60, "DF", 1, 100, 0), (60, 30, "FCxr", 3, 200, 4), (30, 0, "DH", 2, 300, 2))


def _summary(now, pit=PIT, start=START):
    return _run(f"S.summary({json.dumps(pit)}, {json.dumps(start)}, {json.dumps(now)})")


@needs_node
def test_nothing_changed_says_nothing_even_where_the_model_redrew_the_pit():
    s = _summary(START)
    assert s["depth"]["change"] == 0 and s["hard"] == [] and s["facets"] == [] and s["hints"] == []
    assert [(b["was"], b["bottom"], b["top"]) for b in s["redrawn"]] == [("rounds", 30, 60)]


@needs_node
def test_snow_is_followed_as_it_settles_under_new_snow():
    # the top 40 cm settles to 20 (same water), hardens by 1.5 steps; 30 cm falls, whose lowest 10 cm turn to facets
    now = _p(110, (110, 90, "PP", 1, 80, 0), (90, 80, "FC", 1.5, 100, 2), (80, 60, "DF", 2.5, 200, 0),
             (60, 30, "FCxr", 3, 200, 4), (30, 0, "DH", 2, 300, 2))
    s = _summary(now)
    assert s["depth"] == {"from": 100, "to": 110, "change": 10}
    assert [(b["dir"], b["bottom"], b["top"], b["by"]) for b in s["hard"]] == [("harder", 60, 80, 1.5)]
    assert s["facets"] == [{"was": "snow that fell since the pit", "bottom": 80, "top": 90}]


@needs_node
def test_facets_in_the_pits_own_snow_are_named_by_what_they_were():
    now = _p(100, (100, 80, "DF", 1, 100, 0), (80, 60, "FC", 1, 100, 2), (60, 30, "FCxr", 3, 200, 4), (30, 0, "DH", 2, 300, 2))
    assert _summary(now)["facets"] == [{"was": "decomposing snow", "bottom": 60, "top": 80}]


@needs_node
def test_pit_weak_layers_need_a_slab_a_harder_bed_and_a_sharp_change():
    pit = _p(100, (100, 70, "RG", 3, None, 0), (70, 60, "FC", 1, None, 0), (60, 30, "RG", 4, None, 0), (30, 20, "FC", 3.5, None, 0),
             (20, 0, "RG", 4, None, 0))
    assert [L[0] for L in _run(f"S.pitWeak({json.dumps(pit)})")] == [70]


@needs_node
def test_thin_surface_hoar_the_model_did_not_keep_is_marked():
    pit = _p(100, (100, 60, "RG", 3, None, 0), (60, 59, "SH", 1, None, 0), (59, 0, "RG", 4, None, 0))
    start = _p(100, (100, 60, "RG", 3, 250, 0), (60, 59, "FC", 2, 250, 2), (59, 0, "RG", 4, 300, 0))
    assert _summary(start, pit, start)["weak"] == [{"name": "surface hoar", "top": 60, "bottom": 59, "thinHoar": True}]


@needs_node
def test_starts_from_the_latest_pit_the_run_knew():
    prof = [{"t": t, **START} for t in ("2026-12-01T18", "2026-12-02T00", "2026-12-10T00")]
    main = {"restarts": {"pits": [{"id": "a", "t": "2026-12-01T20:15"}, {"id": "b", "t": "2026-12-09T19:00"}]}, "nowcast": prof}
    pits = [{"id": "a", "t": "2026-12-01T20:15", **PIT}, {"id": "b", "t": "2026-12-09T19:00", **PIT}]
    got = lambda ref: _run(f"(({{pit, start}}) => [pit.id, start.t])(S.startOf({json.dumps(main)}, {json.dumps(pits)}, new Date('{ref}')) "  # noqa: E731
                           "|| {pit: {}, start: {}})")
    assert got("2026-12-05T00:00:00Z") == ["a", "2026-12-02T00"]
    assert got("2026-12-12T00:00:00Z") == ["b", "2026-12-10T00"]
    assert got("2026-12-01T18:00:00Z") == [None, None]  # before any pit
    assert got("2026-12-09T20:00:00Z") == [None, None]  # just dug: no profile after it yet


def test_rates_file():
    t = json.loads(RATES.read_text())
    main = json.loads((ROOT / "config" / "site_main_model.json").read_text())
    assert t["decision"] == "ADR-420" and len(t["model_genome_hash"]) == 64 and main["genome"]
    assert t["banff"]["pairs"] == 408 and t["parker"]["pairs"] == 92 and t["hidden"]["winters"] == 6
    for area in ("banff", "parker", "hidden"):  # what the page shows as fairly reliable must have held
        a = t[area]
        assert a["hard_harder_harder"]["rate"] > a["hard_same_harder"]["rate"] + 0.2 and a["lead"]["harder"][0] > 0
        assert a["facet_new_fallen"]["rate"] > a["facet_none_fallen"]["rate"]
    assert {"since-pit.js", "research-data/since_pit.json"} <= set(STATIC_FILES)
    for page in ("profiles.html", "index.html"):
        assert 'src="since-pit.js"' in (ROOT / "web" / page).read_text()


def test_only_open_winters_are_counted(tmp_path):
    import importlib.util

    import pandas as pd

    spec = importlib.util.spec_from_file_location("build_since_pit", ROOT / "scripts" / "build_since_pit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.open_season("2010-2011") and not mod.open_season(LOCKED_TEST_WINTERS[0]) and not mod.open_season("2026-2027")
    f = tmp_path / "x.parquet"
    pd.DataFrame([{"pair": "a", "season": LOCKED_TEST_WINTERS[0], "lag_d": 14.0}]).to_parquet(mod.pairs_file(f))
    with pytest.raises(ValueError, match="locked or blind"):
        mod.as_pairs([f])
