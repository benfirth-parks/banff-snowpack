"""ADR-330 weather-input experiment switches: off by default, reanalysis hours only."""

import json

import numpy as np
import pandas as pd

from snowagent.lab.agents import wx_adjust
from snowagent.lab.services.data import psum_blend


def _frames():
    idx = pd.date_range("2002-01-10", periods=4, freq="h", tz="UTC")
    f = pd.DataFrame({"vw": [1.0, 2.0, 1.0, 2.0], "rh": [0.9, 0.8, 0.9, 0.8]}, index=idx)
    h = pd.DataFrame({"vw_src": ["era5_cell_2000m", "era5_cell_2000m", "lookout", None],
                      "rh_src": ["era5_cell_2000m"] * 4}, index=idx)
    return f, h


def test_off_by_default(monkeypatch):
    monkeypatch.delenv(wx_adjust.ENV, raising=False)
    f, h = _frames()
    assert wx_adjust.adjust(f, h, "goats_eye").equals(f)


def test_maps_only_reanalysis_hours(monkeypatch, tmp_path):
    t = {"frac": 1.0, "vars": ["vw"], "table": {"goats_eye": {"vw": {"1": {"src": [0.0, 1.0, 2.0],
                                                                            "dst": [0.0, 3.0, 6.0]}}}}}
    p = tmp_path / "q.json"
    p.write_text(json.dumps(t))
    monkeypatch.setenv(wx_adjust.ENV, str(p))
    f, h = _frames()
    out = wx_adjust.adjust(f, h, "goats_eye")
    np.testing.assert_allclose(out["vw"], [3.0, 6.0, 1.0, 2.0])  # station and unlabelled hours unchanged
    assert out["rh"].equals(f["rh"])
    assert wx_adjust.adjust(f, h, "bow_summit").equals(f)  # no table for the plot


def test_psum_blend(monkeypatch, tmp_path):
    idx = pd.date_range("2005-01-01", periods=3, freq="h", tz="UTC")
    pd.DataFrame({"GOAT": [1.0, np.nan, 0.0]}, index=idx).to_parquet(tmp_path / "c.parquet")
    spec = tmp_path / "b.json"
    spec.write_text(json.dumps({"weight": 0.25, "file": str(tmp_path / "c.parquet"), "scale": {"GOAT": 2.0}}))
    s = pd.DataFrame({"precipitation_mm": [2.0, 2.0, 2.0]}, index=idx)
    monkeypatch.delenv("SNOWAGENT_E5_PSUM_BLEND", raising=False)
    assert psum_blend(s, "GOAT").equals(s)
    monkeypatch.setenv("SNOWAGENT_E5_PSUM_BLEND", str(spec))
    np.testing.assert_allclose(psum_blend(s, "GOAT")["precipitation_mm"], [2.0, 2.0, 1.5])
    assert psum_blend(s, "BOW").equals(s)
