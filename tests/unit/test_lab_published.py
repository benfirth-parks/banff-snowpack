"""ADR-237: the published similarity column in checks (reporting only)."""

import pandas as pd
import pytest

from snowagent.lab.cli import published_line
from snowagent.lab.training import published


def _pred(layers, hs=1.0, status="ok"):
    return {"status": status, "bulk_state": {"snow_depth_m": {"p50": hs}},
            "layers": [{"top_depth_m": {"p50": d}, "grain_form": [g], "hardness": h, "probability_present": p}
                       for d, g, h, p in layers]}


def test_gtype_reduces_to_main_class_and_keeps_crusts():
    assert published.gtype("FCxr") == "FC"
    assert published.gtype("MFcr") == "MFcr"
    assert published.gtype("MFpc") == "MF"
    assert published.gtype("UNKNOWN") is None
    assert published.gtype(None) is None


def test_forecast_profile_heights_above_ground_and_drops_unlikely_layers():
    p = published.forecast_profile(_pred([(0.0, "PP", "F", 0.9), (0.3, "FC", "4F", 0.9), (0.3, "RG", "1F", 0.8),
                                          (0.6, "DH", "P", 0.2)]))
    assert p["hs"] == 100.0
    tops = [x["top"] for x in p["layers"]]
    assert tops == [100.0, 70.0]  # duplicate height kept once, the 0.2-likely layer dropped
    assert published.forecast_profile(_pred([], status="failed")) is None
    assert published.forecast_profile(_pred([(0.0, "PP", "F", 1.0)], hs=0.0)) is None


def test_unavailable_when_switched_off(monkeypatch):
    published.unavailable_reason.cache_clear()
    monkeypatch.setenv("SNOWAGENT_PUBLISHED", "off")
    try:
        sims, why = published.score_pairs([], [], ctx=None)
        assert sims == {} and "switched off" in why
    finally:
        published.unavailable_reason.cache_clear()


def test_summarise_means_and_differences():
    rows = []
    for i in range(10):
        rows += [{"case_id": f"c{i}", "role": "evolved", "published_sim": 0.60},
                 {"case_id": f"c{i}", "role": "incumbent", "published_sim": 0.55},
                 {"case_id": f"c{i}", "role": "main", "published_sim": None}]
    s = published.summarise(pd.DataFrame(rows))
    assert s["roles"]["evolved"] == {"mean": 60.0, "cases": 10}
    assert s["evolved_minus_incumbent"]["mean"] == pytest.approx(5.0)
    assert "evolved_minus_main" not in s
    assert "not used for picking" in s["note"]
    assert published.summarise(pd.DataFrame({"case_id": ["a"], "role": ["evolved"]})) == {}


def test_published_line_shown_and_unavailable():
    r = {"published": {"roles": {"evolved": {"mean": 55.1, "cases": 66}, "incumbent": {"mean": 53.2, "cases": 66}},
                       "evolved_minus_incumbent": {"mean": 1.9, "cases": 66, "range90": [-0.8, 4.6]}}}
    line = published_line(r)
    assert "evolved 55.1" in line and "SNOWPACK 53.2" in line and "+1.9" in line and "not used for picking" in line
    assert published_line({"published": {"unavailable": "R is not installed"}}).endswith("(R is not installed)")
    assert published_line({}) is None


def test_align_identical_profiles_with_r():
    published.unavailable_reason.cache_clear()
    if published.unavailable_reason():
        pytest.skip("R or sarp.snowprofile.alignment not installed")
    prof = {"hs": 100.0, "layers": [{"top": 100.0, "gtype": "PP", "hardness": 1.0},
                                    {"top": 60.0, "gtype": "FC", "hardness": 2.0},
                                    {"top": 20.0, "gtype": "DH", "hardness": 2.5}]}
    other = {"hs": 100.0, "layers": [{"top": 100.0, "gtype": "MFcr", "hardness": 5.0}]}
    res = published.align([{"id": "same", "ref": prof, "query": prof}, {"id": "diff", "ref": prof, "query": other}],
                          chunks=1)
    assert res["same"]["sim"] == pytest.approx(1.0, abs=1e-6)
    assert res["diff"]["sim"] < res["same"]["sim"]


# --------------------------------------------------------------------------------------------- ADR-281


def test_train_weight_off_by_default_and_checked(monkeypatch):
    monkeypatch.delenv(published.TRAIN_ENV, raising=False)
    assert published.train_weight() == 0.0
    monkeypatch.setenv(published.TRAIN_ENV, "1.5")
    with pytest.raises(ValueError):
        published.train_weight()
    published.unavailable_reason.cache_clear()
    monkeypatch.setenv("SNOWAGENT_PUBLISHED", "off")
    monkeypatch.setenv(published.TRAIN_ENV, "0.5")
    try:
        with pytest.raises(RuntimeError):  # never trains on our score alone without saying so
            published.train_weight()
    finally:
        published.unavailable_reason.cache_clear()


def test_blend_falls_back_to_ours_without_a_published_value():
    assert published.blend(0.6, 0.4, 0.5) == pytest.approx(0.5)
    assert published.blend(0.6, None, 0.5) == 0.6
    assert published.blend(None, 0.4, 0.5) is None
    assert published.blend(0.6, 0.4, 1.0) == pytest.approx(0.4)


def test_blend_rows_aligns_once_and_caches(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from snowagent.lab.competition import truth as T
    from snowagent.lab.training.cache import TrainingCache

    cache = TrainingCache(tmp_path)
    pred = _pred([(0.0, "PP", "F", 0.9), (0.4, "FC", "4F", 0.9)])
    cache.put("k1", {"prediction": pred})
    cache.put("k2", {"prediction": _pred([], status="failed")})
    ref = SimpleNamespace(case_id="c1", case_hash="h", case_dir=tmp_path, manifest=None)
    genomes = [SimpleNamespace(genome_hash="g1"), SimpleNamespace(genome_hash="g2")]
    keys = {("g1", "h"): "k1", ("g2", "h"): "k2"}
    ctx = SimpleNamespace(cache=cache)
    monkeypatch.setattr(published, "truth_profile", lambda p: {"hs": 100.0, "layers": [{"top": 100.0, "gtype": "PP",
                                                                                     "hardness": 1.0}]})
    monkeypatch.setattr(T, "scoring_truth", lambda d, m: SimpleNamespace(truth_profile=None))
    calls = []

    def fake_align(payload, chunks=4, native_only=False):
        calls.append([p["id"] for p in payload])
        assert native_only
        return {p["id"]: {"sim": 0.4} for p in payload}

    monkeypatch.setattr(published, "align", fake_align)
    rows = [{"case_id": "c1", "genome_hash": "g1", "composite": 0.6},
            {"case_id": "c1", "genome_hash": "g2", "composite": 0.2}]
    out = published.blend_rows(rows, [ref], genomes, ctx, keys, 0.5)
    assert calls == [["k1"]]  # the failed forecast has nothing to align
    assert out[0]["composite"] == pytest.approx(0.5) and out[0]["composite_ours"] == 0.6
    assert out[0]["published_sim"] == 0.4
    assert out[1]["composite"] == 0.2 and out[1]["published_sim"] is None
    assert rows[0]["composite"] == 0.6  # the caller's rows are not changed
    published.blend_rows(rows, [ref], genomes, ctx, keys, 0.5)
    assert calls == [["k1"]]  # second round: read from the cache, no R run
