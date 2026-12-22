"""Chance of a big snow day from GEFS (ADR-352)."""
import json

import pandas as pd
import pytest

from snowagent.ingest import gefs
from snowagent.ops import storm_chance as sc

RUN = pd.Timestamp("2026-12-22T00:00Z")
NOW = pd.Timestamp("2026-12-22T14:00Z")


def _rows(mm_per_step=0.0, wet_members=0, wet_mm=5.0):
    return [{"run_utc": RUN.isoformat(), "member": m, "lead_h": ld, "point": p,
             "apcp_kgm2": wet_mm if i < wet_members and ld <= 24 else mm_per_step}
            for p in sc.load_config()["plots"] for i, m in enumerate(gefs.MEMBERS) for ld in gefs.LEADS]


def _archive(tmp_path, rows, run=RUN):
    gefs.write_run(rows, [], tmp_path / "gefs", run.to_pydatetime())
    return tmp_path / "gefs"


def test_precip_range_picks_the_six_hour_window():
    idx = ("1:0:d=2026122200:TMP:2 m above ground:24 hour fcst:ENS=+1\n"
           "2:100:d=2026122200:APCP:surface:18-24 hour acc fcst:ENS=+1\n"
           "3:250:d=2026122200:CSNOW:surface:18-24 hour ave fcst:ENS=+1\n")
    assert gefs.precip_range(idx, 24)[0] == "bytes=100-249"
    with pytest.raises(ValueError):
        gefs.precip_range(idx, 30)


def test_bilinear_weights():
    ij, w = gefs.bilinear(51.25, -115.75)  # the middle of a cell
    assert ij[0] == (77, 488) and w == pytest.approx([0.25] * 4)
    assert gefs.bilinear(51.0, -116.0)[1] == pytest.approx([1, 0, 0, 0])


def test_config_chances_rise_with_more_wet_runs():
    cfg = sc.load_config()
    for days in cfg["plots"].values():
        assert len(days) == 3
        for fit in days:
            c = [sc.chance(k, 31, fit) for k in range(32)]
            assert c == sorted(c) and 0 < c[0] < 0.05 < c[-1] < 1


def test_build_uses_each_days_own_water(tmp_path):
    a = _archive(tmp_path, _rows(wet_members=31))
    res = sc.build_storm_chance(tmp_path / "web", NOW, a)
    d = json.loads((tmp_path / "web" / sc.FILE).read_text())
    assert res["warnings"] == [] and d["run_id"] == "gefs_20261222T00Z" and d["forcing_hash"] and d["config_hash"]
    for days in d["plots"].values():
        assert [x["runs_over"] for x in days] == [31, 0, 0]
        assert days[0]["chance"] > 0.2 > 0.05 > days[1]["chance"]
        assert days[0]["end_utc"] == "2026-12-23T00:00:00+00:00"


def test_partial_or_old_run_is_not_shown(tmp_path):
    rows = _rows()
    a = _archive(tmp_path, rows[:-1])
    assert not gefs.run_complete(a / "gefs_2026122200.csv.gz", sc.load_config()["plots"])
    old = _archive(tmp_path, rows, RUN - pd.Timedelta(days=2))
    res = sc.build_storm_chance(tmp_path / "web", NOW, old)
    assert res["run_id"] is None and len(res["warnings"]) == 1
    assert json.loads((tmp_path / "web" / sc.FILE).read_text())["plots"] == {}


def test_yesterdays_run_until_todays_is_out(tmp_path):
    a = _archive(tmp_path, _rows(), RUN - pd.Timedelta(days=1))
    assert sc.build_storm_chance(tmp_path / "w", RUN + pd.Timedelta(hours=4), a)["run_id"] == "gefs_20261221T00Z"


def test_outside_the_checked_months(tmp_path, monkeypatch):
    monkeypatch.setattr(gefs, "extract_run", lambda *a, **k: pytest.fail("no fetch outside November-April"))
    july = pd.Timestamp("2026-07-01T14:00Z")
    assert sc.fetch_gefs(july, tmp_path)["runs_added"] == []
    assert sc.build_storm_chance(tmp_path / "w", july, tmp_path)["warnings"] == []


def test_fetch_keeps_whole_runs_and_reports_failures(tmp_path, monkeypatch):
    calls = []

    def extract(run, points, workers=24):
        calls.append(run.day)
        if run.day == 22:
            raise ValueError("not published")
        return [{**r, "run_utc": run.isoformat()} for r in _rows()], []

    monkeypatch.setattr(gefs, "extract_run", extract)
    r = sc.fetch_gefs(NOW, tmp_path)
    assert r["runs_added"] == ["2026-12-19", "2026-12-20", "2026-12-21"] and len(r["warnings"]) == 1
    calls.clear()
    sc.fetch_gefs(NOW, tmp_path)
    assert calls == [22]
