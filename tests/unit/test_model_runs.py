"""The main model's forecast on each of nine weather models (ADR-611)."""
import numpy as np
import pandas as pd
import pytest

from snowagent.ops import main_model as mm
from snowagent.ops import model_runs as mr
from snowagent.web.build import SITES

NOW = pd.Timestamp("2026-12-23T14:00Z")
ISSUE = pd.Timestamp("2026-12-23T00:00Z")
HOURS = pd.date_range(ISSUE + pd.Timedelta(hours=1), periods=72, freq="h")


class _Answer:
    """Every model alike but for its precipitation (0.1 mm an hour more for each next one); HRDPS ends at 48 h."""

    def __init__(self, cfg, gone=()):
        t = pd.date_range("2026-12-23", periods=96, freq="h")
        h = {"time": [x.strftime("%Y-%m-%dT%H:%M") for x in t]}
        for k, m in enumerate(cfg["models"]):
            n = 0 if m in gone else 49 if m == "gem_hrdps_continental" else 96
            for var, v in (("temperature_2m", -8.0), ("relative_humidity_2m", 90), ("wind_speed_10m", 2.0),
                           ("shortwave_radiation", 0.0), ("precipitation", round(0.1 * (k + 1), 1))):
                h[f"{var}_{m}"] = [v] * n + [None] * (96 - n)
        h["relative_humidity_2m_jma_gsm"][5] = None
        self._json = [{"hourly": h} for _ in SITES]

    def raise_for_status(self):
        pass

    def json(self):
        return self._json


def _fetch(tmp_path, **kw):
    return mr.fetch_runs(NOW, tmp_path, get=lambda url, params, timeout: _Answer(mr.load_config(), **kw))


def test_one_raw_file_a_day_for_every_plot(tmp_path):
    cfg, calls = mr.load_config(), []

    def get(url, params, timeout):
        calls.append(params)
        return _Answer(cfg)

    res = mr.fetch_runs(NOW, tmp_path, get=get)
    assert res["added"] == "2026-12-23" and res["models"] == 9 and not res["warnings"]
    assert calls[0]["latitude"].count(",") == len(SITES) - 1 and calls[0]["wind_speed_unit"] == "ms"
    assert (tmp_path / "runs_20261223.provenance.json").exists()
    assert mr.fetch_runs(NOW, tmp_path, get=get)["added"] is None and len(calls) == 1
    assert mr.fetch_runs(pd.Timestamp("2027-07-01T14:00Z"), tmp_path, get=get)["added"] is None and len(calls) == 1


def test_a_failed_fetch_is_only_a_note(tmp_path):
    def get(url, params, timeout):
        raise ConnectionError("429 Too Many Requests")

    res = mr.fetch_runs(NOW, tmp_path, get=get)
    assert res["added"] is None and res["warnings"][0]["level"] == "info"
    assert mr.spread("simpson", ISSUE, None, None, None, {}, None, "SIMP", archive=tmp_path) is None


def test_a_short_model_is_continued_and_a_variable_with_a_gap_is_left_to_the_site(tmp_path):
    cfg = mr.load_config()
    _fetch(tmp_path)
    d = pd.read_csv(mr.day_path(ISSUE, tmp_path))
    w = mr.model_weather(d[d.point == "simpson"], HOURS, cfg["models"])
    assert set(w) == set(cfg["models"]) and "rh_pct" not in w["jma_gsm"] and "rh_pct" in w["gfs_global"]
    names = list(cfg["models"])
    hrdps, gfs = 0.1 * (names.index("gem_hrdps_continental") + 1), 0.1 * (names.index("gfs_global") + 1)
    p = w["gem_hrdps_continental"].precip_mm
    assert p.iloc[:48].tolist() == pytest.approx([hrdps] * 48) and p.iloc[48:].tolist() == pytest.approx([gfs] * 24)


def _forcing(n0=30):
    from snowagent.lab.agents.column import Forcing

    n = n0 + 72
    full = lambda v: np.full(n, float(v))  # noqa: E731
    wx = Forcing(t=np.arange(n, dtype=float), ta=full(-8), rh=full(0.9), vw=full(2), sw=full(0), lw=full(240),
                 psum=full(0.5), measured=np.arange(n) < n0, hs=None, dw=None)
    return wx, pd.date_range(end=HOURS[-1], periods=n, freq="h")


def test_the_spread_is_the_season_run_on_each_models_weather(tmp_path, monkeypatch):
    genome = mm.load_main().checked_genome()
    g, new_ext, _v = mm.model_parts(genome)
    _fetch(tmp_path)
    wx, times = _forcing()
    s = mr.spread("simpson", ISSUE, wx, times, None, g, new_ext, "SIMP", archive=tmp_path)
    assert len(s["runs"]) == 9 and s["issue"] == "2026-12-23T00" and s["leads_h"] == [24, 48, 72]
    by = {r["model"]: r for r in s["runs"]}
    assert by["jma_gsm"]["hs"][2] > by["gem_regional"]["hs"][2] > s["hs0"] > 0  # more precipitation, more snow
    assert by["jma_gsm"]["water_mm"] == pytest.approx(72 * 0.9, abs=0.1)
    # the same numbers as the site's own way of stepping a season, compiled or not
    d = pd.read_csv(mr.day_path(ISSUE, tmp_path))
    x = mr.model_weather(d[d.point == "simpson"], HOURS, mr.load_config()["models"])["icon_global"]
    _p, hs, _u = mm.step_season(mr.with_weather(wx, 30, x), times, [], g, new_ext, "SIMP", lambda t: False)
    want = [round(float(hs[ISSUE + pd.Timedelta(hours=h)]) * 100, 1) for h in (24, 48, 72)]
    assert by["icon_global"]["hs"] == want
    monkeypatch.setenv("SNOWAGENT_FASTCOL", "off")
    assert mr.spread("simpson", ISSUE, wx, times, None, g, new_ext, "SIMP", archive=tmp_path) == s


def test_too_few_models_means_no_spread(tmp_path):
    gone = tuple(mr.load_config()["models"])[:5]
    _fetch(tmp_path, gone=gone)
    wx, times = _forcing()
    assert mr.spread("simpson", ISSUE, wx, times, None, {}, None, "SIMP", archive=tmp_path) is None


def test_the_evening_run_stores_the_new_day_once_and_reports_a_refusal(tmp_path, monkeypatch):
    """ADR-845: just after 00 UTC both requests are made for the day that has begun; the morning does not ask again."""
    from snowagent.ops import model_blend as mb
    from snowagent.ops import update

    now, asked = pd.Timestamp("2026-12-26T00:05Z"), []
    for m in (mb, mr):
        cfg = m.load_config()
        assert cfg["from_hour_utc"] == 0

    def store(module, name):
        def run(at):
            asked.append((name, at))
            return {"added": f"{at:%Y-%m-%d}", "warnings": []}
        monkeypatch.setattr(module, name, run)

    store(mb, "fetch_blend")
    store(mr, "fetch_runs")
    res = update.fetch_models(now)
    assert res["ok"] and res["model_runs"]["added"] == "2026-12-26" and [a[0] for a in asked] == ["fetch_blend", "fetch_runs"]
    monkeypatch.setattr(mr, "fetch_runs", lambda at: {"added": None, "failed": "HTTPError: 429", "warnings": [{"level": "info"}]})
    res = update.fetch_models(now)
    assert not res["ok"] and res["failed_steps"] == [{"step": "model_runs", "error": "HTTPError: 429"}]
    assert len(res["warnings"]) == 1


@pytest.mark.parametrize("failed, asks", [("HTTPError: 429 Client Error", 1), ("ConnectionError: reset by peer", 2)])
def test_only_a_dropped_connection_is_tried_again_once(monkeypatch, failed, asks):
    from snowagent.ops import model_blend as mb
    from snowagent.ops import update

    calls = []
    monkeypatch.setattr(mb, "fetch_blend", lambda at: {"added": None, "warnings": []})
    monkeypatch.setattr(mr, "fetch_runs", lambda at: calls.append(at) or {"added": None, "failed": failed, "warnings": []})
    assert not update.fetch_models(pd.Timestamp("2026-12-26T00:05Z"))["ok"] and len(calls) == asks


def test_the_earliest_hour_comes_from_the_config(tmp_path):
    import json

    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({**mr.load_config(), "from_hour_utc": 6}))
    calls = []

    def get(*a, **k):
        calls.append(k)
        raise OSError("refused")

    at = pd.Timestamp("2026-12-26T00:05Z")
    assert mr.fetch_runs(at, archive=tmp_path, config=cfg, get=get) == {"added": None, "warnings": []} and not calls
    assert mr.fetch_runs(at, archive=tmp_path, get=get)["failed"] and len(calls) == 1
