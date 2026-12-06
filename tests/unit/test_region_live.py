"""Daily run of the main model at the named regional spots (ADR-201), on synthetic GFS extracts."""

from __future__ import annotations

import gzip
import json

import pandas as pd
import pytest

from snowagent.ops import region_live as rl


def _cfg(tmp_path) -> dict:
    cfg = rl.settings()
    return cfg | {"gfs_dir": str(tmp_path / "gfs"), "out_dir": str(tmp_path / "out")}


def _fake_extract(run, leads, points):
    rows = []
    for lead in leads:
        base = 6 * ((lead - 1) // 6) if lead else 0
        win = f"{base}-{lead} hour"
        for k in points:
            rows.append({"run_utc": run.isoformat(), "lead_h": lead, "point": k, "pres_pa": 75000.0,
                         "model_elev_m": 1900.0, "tmp2m_k": 263.0, "rh2m_pct": 85.0, "u10_ms": 2.0, "v10_ms": 1.0,
                         "apcp_kgm2": 0.0 if lead == 0 else (lead - base) * 0.5, "apcp_kgm2_desc": f"{win} acc",
                         "dswrf_wm2": 0.0 if lead == 0 else 120.0, "dswrf_wm2_desc": f"{win} ave",
                         "dlwrf_wm2": 0.0 if lead == 0 else 230.0, "dlwrf_wm2_desc": f"{win} ave",
                         "csnow": 1.0, "csnow_desc": f"{win} ave"})
    return rows, [{"url": "test"}]


def test_spot_boost_and_genes():
    cfg = rl.settings()
    s = {"station": "bosworth_lower", "elev_m": 2410.0, "tree_share": 0.2}
    # Bosworth's ERA5 boost x the nearest GFS ratio (Bow's), + 0.14 per 100 m above the station
    assert rl.spot_boost(s, cfg) == pytest.approx(1.54 * 0.96 + 0.14 * 2.0)
    assert rl.spot_boost(s | {"elev_m": 2000.0}, cfg) == pytest.approx(1.54 * 0.96)  # never less below the station
    assert "col_facet_gradient_k_m" in rl.spot_genes(s, cfg)
    assert "col_facet_gradient_k_m" not in rl.spot_genes(s | {"tree_share": 0.8}, cfg)
    assert rl.spot_genes(s, cfg)["col_albedo_refresh_mm"] == 5.0


def test_fetch_then_run_one_spot(tmp_path):
    cfg = _cfg(tmp_path)
    spot = rl.spots()[0]
    now = pd.Timestamp("2026-09-20 12:00", tz="UTC")
    start = pd.Timestamp("2026-09-15", tz="UTC")
    r = rl.fetch_region_gfs(start, now, cfg, workers=2, extract=_fake_extract)
    assert not r["failed"] and len(r["runs_added"]) == 7  # 14-20 Sep
    again = rl.fetch_region_gfs(start, now, cfg, workers=2, extract=_fake_extract)
    assert again["runs_added"] == []  # complete runs are not redone
    rec = rl.run_spot(spot, 2026, now, cfg)
    assert rec["nowcast_end"] == "2026-09-20T12"
    assert rec["forecast_issue"] == "2026-09-20T00"
    depth = list(rec["hs_cm_daily"].values())
    assert depth[-1] > depth[0] > 0  # cold and snowing: depth grows
    last = rec["profiles"]["2026-09-20T12"]
    assert all(len(x) == 3 for x in last) and last[-1][2] is None  # [cm, grain, P], none at the surface
    assert "+24h" in rec["forecast"] and rec["forecast"]["+24h"]["hs_cm"] > 0


def test_build_writes_index_and_spots(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    now = pd.Timestamp("2026-09-18 06:00", tz="UTC")
    rl.fetch_region_gfs(pd.Timestamp("2026-09-15", tz="UTC"), now, cfg, workers=2, extract=_fake_extract)
    ids = [s["id"] for s in rl.spots()[:2]]
    res = rl.build_region_live(2026, now, cfg, workers=1, only=ids)
    assert res["spots"] == 2 and not res["failed"]
    idx = json.loads((tmp_path / "out" / "index.json").read_text())
    assert idx["format"] == rl.FORMAT and "Not yet checked" in idx["label"]
    recs = json.loads(gzip.decompress((tmp_path / "out" / "spots.json.gz").read_bytes()))
    assert [r["id"] for r in recs] == ids


def test_station_check_spots_are_flat_and_sheltered():
    cs = rl.check_spots()
    assert {c["station"] for c in cs} == set(rl.settings()["station_boost"])
    for c in cs:
        assert c["kind"] == "station" and c["unit"]["slope_deg"] == 0.0
        assert "col_facet_gradient_k_m" not in rl.spot_genes(c, rl.settings())  # forest share 1: standard faceting
