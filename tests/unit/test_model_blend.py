"""Day-3 snowfall water from the average of several weather models (ADR-405)."""
import json

import pandas as pd
import pytest

from snowagent.ops import model_blend as mb

NOW = pd.Timestamp("2026-12-23T14:00Z")
ISSUE = pd.Timestamp("2026-12-23T00:00Z")


class _Answer:
    def __init__(self, cfg, missing=()):
        times = [t.strftime("%Y-%m-%dT%H:%M") for t in pd.date_range("2026-12-23", periods=96, freq="h")]
        self._json = [{"hourly": {"time": times, **{f"precipitation_{m}": [None if m in missing else 0.5] * 96
                                                    for m in cfg["models"]}}} for _ in cfg["plots"]]

    def raise_for_status(self):
        pass

    def json(self):
        return self._json


def test_fetch_keeps_one_raw_file_a_day_and_never_rewrites_it(tmp_path):
    cfg = mb.load_config()
    calls = []

    def get(url, params, timeout):
        calls.append(params)
        return _Answer(cfg)

    res = mb.fetch_blend(NOW, tmp_path, get=get)
    assert res["added"] == "2026-12-23" and res["models"] == len(cfg["models"]) and not res["warnings"]
    assert calls[0]["hourly"] == "precipitation" and calls[0]["latitude"].count(",") == len(cfg["plots"]) - 1
    assert mb.day_path(ISSUE, tmp_path).exists() and (tmp_path / "blend_20261223.provenance.json").exists()
    assert mb.fetch_blend(NOW, tmp_path, get=get)["added"] is None and len(calls) == 1
    summer = mb.fetch_blend(pd.Timestamp("2027-07-01T14:00Z"), tmp_path, get=get)  # outside the checked months
    assert summer["added"] is None and len(calls) == 1
    late = tmp_path / "from6.json"  # from_hour_utc 6: the old rule, not before the 00 UTC runs are out (ADR-845)
    late.write_text(json.dumps({**cfg, "from_hour_utc": 6}))
    evening = pd.Timestamp("2026-12-24T00:05Z")
    assert mb.fetch_blend(evening, tmp_path, late, get=get)["added"] is None and len(calls) == 1
    assert mb.fetch_blend(evening, tmp_path, get=get)["added"] == "2026-12-24" and len(calls) == 2


def test_a_failed_fetch_is_a_note_and_the_forecast_keeps_gfs(tmp_path):
    def get(url, params, timeout):
        raise ConnectionError("429 Too Many Requests")

    res = mb.fetch_blend(NOW, tmp_path, get=get)
    assert res["added"] is None and "GFS" in res["warnings"][0]["message"]
    assert mb.blend_psum(ISSUE, "bow_summit", tmp_path) is None


def test_blend_is_the_scaled_average_of_the_models_that_cover_every_hour(tmp_path):
    cfg = mb.load_config()
    mb.fetch_blend(NOW, tmp_path, get=lambda url, params, timeout: _Answer(cfg, missing=cfg["models"][:2]))
    psum, info = mb.blend_psum(ISSUE, "simpson", tmp_path)
    assert len(psum) == 24 and psum.index[0] == ISSUE + pd.Timedelta(hours=49)
    assert psum.index[-1] == ISSUE + pd.Timedelta(hours=72) and len(info["models"]) == len(cfg["models"]) - 2
    assert psum.iloc[0] == pytest.approx(0.5 * cfg["plots"]["simpson"]) and info["scale"] == cfg["plots"]["simpson"]
    assert mb.blend_psum(ISSUE, "parker_ridge", tmp_path) is None  # not a checked plot
    assert mb.blend_psum(ISSUE + pd.Timedelta(days=1), "simpson", tmp_path) is None  # no file of that day


def test_too_few_models_means_no_blend(tmp_path):
    cfg = mb.load_config()
    mb.fetch_blend(NOW, tmp_path, get=lambda url, params, timeout: _Answer(cfg, missing=cfg["models"][:5]))
    assert mb.blend_psum(ISSUE, "bow_summit", tmp_path) is None
