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
