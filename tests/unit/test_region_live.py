"""Daily run of the main model at the named regional spots (ADR-201), on synthetic GFS and RDPS extracts (ADR-205)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pandas as pd
import pytest

from snowagent.lab.agents import fastcol
from snowagent.ops import region_live as rl


def _cfg(tmp_path) -> dict:
    cfg = rl.settings()
    return cfg | {"archive_dir": str(tmp_path / "archive"), "gfs_dir": str(tmp_path / "gfs"), "rdps_dir": str(tmp_path / "rdps"), "out_dir": str(tmp_path / "out"),
                  "min_dir": str(tmp_path / "min"), "transcriptions_dir": str(tmp_path / "tr"),
                  "weather_archive": str(tmp_path / "weather"),
                  "min_profiles_dir": str(tmp_path / "mp"),
                  "hrdps_dir": str(tmp_path / "hrdps")}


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
    # ADR-209: a spot wetter than its station (CaSR/ERA5) scales the station's boost
    assert rl.spot_boost(s | {"elev_m": 2000.0, "wetness": 1.3}, cfg) == pytest.approx(1.54 * 1.3 * 0.96)
    assert all(1.0 <= sp.get("wetness", 1.0) <= 1.5 for sp in rl.spots())
    # ADR-210: valley floor near the station gets less, far from any station no change
    low = s | {"elev_m": 1600.0, "station_km": 10.0}
    assert rl.spot_boost(low, cfg) == pytest.approx((1.54 - 0.4) * 0.96)
    assert rl.spot_boost(low | {"station_km": 60.0}, cfg) == pytest.approx(1.54 * 0.96)
    # ADR-402: open slopes facet like forest spots (the 2.5x slow-down is gone); the hook still works when set
    assert "col_facet_gradient_k_m" not in rl.spot_genes(s, cfg)
    slow = cfg | {"open_slope_genes": {"col_facet_gradient_k_m": 29.9}}
    assert "col_facet_gradient_k_m" in rl.spot_genes(s, slow)
    assert "col_facet_gradient_k_m" not in rl.spot_genes(s | {"tree_share": 0.8}, slow)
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
    # ADR-341: day surfaces are saved with every nowcast profile (none yet: tracking starts 1 October)
    assert rec["surfaces_from"] == "2026-10-01" and rec["surfaces"] == {k: [] for k in rec["profiles"]}
    assert rec["sk38_days"] == []  # ADR-1025: SK38-CCL by day is kept from 1 November


def test_sk38_days_from_november_with_forecast_days_marked(tmp_path):
    cfg = _cfg(tmp_path)
    spot = rl.spots()[0]
    now = pd.Timestamp("2026-11-03 12:00", tz="UTC")
    rl.fetch_region_gfs(pd.Timestamp("2026-09-15", tz="UTC"), now, cfg, workers=2, extract=_fake_extract)
    rec = rl.run_spot(spot, 2026, now, cfg)
    days = rec["sk38_days"]
    assert [d[0] for d in days][:3] == ["2026-11-01", "2026-11-02", "2026-11-03"]
    assert [d[3] for d in days][:3] == [0, 0, 1] and days[-1][3] == 1  # 18 UTC on 3 Nov is after the last measured hour
    assert all(len(x) == 3 for d in days for x in d[2]) and all(d[2][-1][2] is None for d in days)


def test_build_writes_index_and_spots(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    now = pd.Timestamp("2026-09-18 06:00", tz="UTC")
    rl.fetch_region_gfs(pd.Timestamp("2026-09-15", tz="UTC"), now, cfg, workers=2, extract=_fake_extract)
    ids = [s["id"] for s in rl.spots()[:2]]
    res = rl.build_region_live(2026, now, cfg, workers=1, only=ids)
    assert res["spots"] == 2 and not res["failed"]
    idx = json.loads((tmp_path / "out" / "index.json").read_text())
    assert idx["format"] == rl.FORMAT and "not checked" in idx["label"]
    assert idx["run_id"].startswith("region-live-2026-") and len(idx["config_sha256"]) == 64  # ADR-232
    assert idx["forcing_hash"] and idx["model"]["genome_hash"] and idx["model"]["code_version"]
    recs = json.loads(gzip.decompress((tmp_path / "out" / "spots.json.gz").read_bytes()))
    assert [r["id"] for r in recs] == ids
    slab = json.loads((tmp_path / "out" / rl.DEEP_SLAB_FILE).read_text())  # ADR-255
    assert slab["run"]["run_id"] == idx["run_id"] and "not an avalanche forecast" in slab["label"]
    ours = json.loads((tmp_path / "out" / "instability.json").read_text())  # ADR-883: too few spots, and September
    assert ours["run"]["run_id"] == idx["run_id"] and ours["latest"] is None and "error" not in res["instability"]
    assert all("deep_slab" not in r and "unsure" not in r and "instability" not in r and "sk38_days" not in r for r in recs)  # the map's spot file is unchanged
    sk = json.loads((tmp_path / "out" / "sk38" / "index.json").read_text())  # ADR-1025: none in September
    assert sk["run_id"] == idx["run_id"] and sk["spots"] == []
    un = json.loads((tmp_path / "out" / "unsure.json").read_text())  # ADR-743: ten weather runs, "now" only
    assert un["run_id"] == idx["run_id"] and un["copies"] == 10 and res["unsure_spots"] == len(un["spots"])
    if fastcol.library() is not None:  # needs a C compiler
        assert set(un["spots"]) == set(ids)
        assert all(v["t"] == "2026-09-18T06" and len(v["d"]) == 50 for v in un["spots"].values())
    assert res["issued"] is None and not (tmp_path / "archive").exists()  # ADR-470: a partial run is not an issue
    assert res["deep_slab"]["latest"] is None  # two spots: under the 20 needed for a regional reading
    hoar = json.loads((tmp_path / "out" / "reported_hoar.json").read_text())  # ADR-341: no reports here
    assert hoar["layers"] == [] and hoar["run"]["run_id"] == idx["run_id"] and "error" not in res["reported_hoar"]


def test_full_run_is_kept_as_issued_once(tmp_path, monkeypatch):
    """ADR-470: every full build leaves a write-once record that gives back the numbers the map showed."""
    from snowagent.ops import region_issued as ri

    cfg = _cfg(tmp_path)
    now = pd.Timestamp("2026-10-03 06:00", tz="UTC")
    rl.fetch_region_gfs(pd.Timestamp("2026-09-30", tz="UTC"), now, cfg, workers=2, extract=_fake_extract)
    monkeypatch.setattr("snowagent.web.build.season_start", lambda y: pd.Timestamp("2026-10-01", tz="UTC"))
    two = rl.spots()[:2]
    monkeypatch.setattr(rl, "spots", lambda: two)
    monkeypatch.setattr(rl, "check_spots", lambda cfg=None: [])
    res = rl.build_region_live(2026, now, cfg, workers=1)
    f = tmp_path / "archive" / "2026-2027" / "issued" / "2026-10-03T06.json.gz"
    assert res["issued"] == str(f) and not res["warnings"]
    live = json.loads(gzip.decompress((tmp_path / "out" / "spots.json.gz").read_bytes()))
    [rec] = ri.load(tmp_path / "archive", "2026-2027")
    assert rec["run"] == json.loads((tmp_path / "out" / "index.json").read_text()) and rec["kept"]["by"] == "daily build"
    for s in live:
        got, k = rec["spots"][s["id"]], s["nowcast_end"]
        assert got["nowcast"]["layers"] == s["profiles"][k] and got["nowcast"]["ccl"] == s["ccl"].get(k)
        assert got["nowcast"]["hs_cm_day"] == s["hs_cm_daily"][k[:10]] and got["nowcast"]["surfaces"] == s["surfaces"][k]
        assert got["forecast"] == s["forecast"] and got["forecast"] and got["forcing_hash"] == s["forcing_hash"]
    before = f.read_bytes()
    again = rl.build_region_live(2026, now, cfg, workers=1)
    assert again["issued"] is None and f.read_bytes() == before and not again["warnings"]
    # a later run the same day is kept too, but the first one counts
    idx = rec["run"] | {"nowcast_end": "2026-10-03T19"}
    assert ri.keep(idx, live, tmp_path / "archive") and len(ri.load(tmp_path / "archive", "2026-2027", False)) == 2
    assert [r["run"]["nowcast_end"] for r in ri.load(tmp_path / "archive", "2026-2027")] == ["2026-10-03T06"]

    def broken(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(ri, "keep", broken)  # the map still publishes and the run says so
    w = rl.build_region_live(2026, now, cfg, workers=1)["warnings"]
    assert [x["source"] for x in w] == ["region:issued"] and w[0]["level"] == "warning"


def test_station_check_spots_are_flat_and_sheltered():
    cs = rl.check_spots()
    assert {c["station"] for c in cs} == set(rl.settings()["station_boost"])
    for c in cs:
        assert c["kind"] == "station" and c["unit"]["slope_deg"] == 0.0
        assert "col_facet_gradient_k_m" not in rl.spot_genes(c, rl.settings())  # forest share 1: standard faceting


def _fake_rdps(first_run: pd.Timestamp):
    def extract(run, leads, points):
        if pd.Timestamp(run) < first_run:  # older runs are no longer on the Datamart
            return [], []
        rows = [{"run_utc": run.isoformat(), "lead_h": lead, "point": k, "tmp2m_k": 265.0, "rh2m_pct": 90.0,
                 "wind10m_ms": 3.0, "wdir10m_deg": 270.0, "pres_pa": 76000.0, "model_elev_m": 2100.0,
                 "apcp_kgm2": 0.4 * lead, "snow_kgm2": 0.4 * lead, "dswrf_jm2": 3600 * 100.0 * lead,
                 "dlwrf_jm2": 3600 * 240.0 * lead} for lead in leads for k in points]
        return rows, [{"url": "test"}]
    return extract


def test_rdps_hourly_spreads_three_hour_amounts():
    from snowagent.ops.rdps import rdps_hourly

    rows, _ = _fake_rdps(pd.Timestamp("2026-01-01", tz="UTC"))(
        pd.Timestamp("2026-09-20", tz="UTC").to_pydatetime(), list(range(0, 13, 3)), {"p": (51.0, -116.0)})
    h, e = rdps_hourly(pd.DataFrame(rows), "p")
    assert e == 2100.0 and len(h) == 12 and h.index[0] == pd.Timestamp("2026-09-20 01:00", tz="UTC")
    assert h["psum"].to_numpy() == pytest.approx([0.4] * 12)
    assert h["iswr"].to_numpy() == pytest.approx([100.0] * 12) and h["ilwr"].iloc[0] == pytest.approx(240.0)
    assert h["dw"].to_numpy() == pytest.approx([270.0] * 12)


def test_rdps_where_published_gfs_before(tmp_path):
    cfg = _cfg(tmp_path)
    spot = rl.spots()[0]
    now = pd.Timestamp("2026-09-20 12:00", tz="UTC")
    start = pd.Timestamp("2026-09-15", tz="UTC")
    rl.fetch_region_gfs(start, now, cfg, workers=2, extract=_fake_extract)
    r = rl.fetch_region_rdps(start, now, cfg, workers=2, extract=_fake_rdps(pd.Timestamp("2026-09-17", tz="UTC")))
    assert not r["failed"] and len(r["runs_added"]) == 4 and len(r["not_published"]) == 3  # 17-20 Sep kept
    assert rl.fetch_region_rdps(start, now, cfg, workers=2,
                                extract=_fake_rdps(pd.Timestamp("2026-09-17", tz="UTC")))["runs_added"] == []
    rec = rl.run_spot(spot, 2026, now, cfg)
    assert rec["weather_hours"]["rdps"] == 3 * 24 + 12  # 17 Sep 01 UTC to 20 Sep 12 UTC
    assert rec["weather_hours"]["gfs"] > 0  # the days before the oldest RDPS run
    assert rec["forecast_source"] == "RDPS" and rec["forecast_issue"] == "2026-09-20T00"
    assert set(rec["boost_by_source"]) == {"gfs", "rdps", "hrdps"}  # hrdps_ratio set, no HRDPS runs here
    assert "+48h" in rec["forecast"]


def test_hrdps_first_then_rdps_then_gfs(tmp_path):
    """ADR-221: HRDPS day-1 where it has the hour, RDPS where only RDPS has it, GFS before both."""
    cfg = _cfg(tmp_path) | {"hrdps_dir": str(tmp_path / "hrdps")}
    spot = rl.spots()[0]
    now = pd.Timestamp("2026-09-20 12:00", tz="UTC")
    start = pd.Timestamp("2026-09-15", tz="UTC")
    rl.fetch_region_gfs(start, now, cfg, workers=2, extract=_fake_extract)
    rl.fetch_region_rdps(start, now, cfg, workers=2, extract=_fake_rdps(pd.Timestamp("2026-09-17", tz="UTC")))
    r = rl.fetch_region_hrdps(start, now, cfg, workers=2, extract=_fake_rdps(pd.Timestamp("2026-09-19", tz="UTC")))
    assert not r["failed"] and len(r["runs_added"]) == 2  # 19-20 Sep
    assert sorted(p.name for p in (tmp_path / "hrdps").glob("*.csv"))[0] == "hrdps_2026091900.csv"
    rec = rl.run_spot(spot, 2026, now, cfg)
    assert rec["weather_hours"]["hrdps"] == 24 + 12  # 19 Sep 01 UTC to 20 Sep 12 UTC
    assert rec["weather_hours"]["rdps"] == 2 * 24  # 17-18 Sep
    assert rec["weather_hours"]["gfs"] > 0
    assert set(rec["boost_by_source"]) == {"gfs", "rdps", "hrdps"}
    assert rec["boost_by_source"]["hrdps"] == pytest.approx(rl.spot_boost(spot, cfg, "hrdps"), abs=1e-3)


def test_weather_kept_once_and_restored_in_a_fresh_container(tmp_path):
    """ADR-514: complete runs are archived once; a fresh container gets back runs the Datamart no longer has."""
    cfg = _cfg(tmp_path)
    now = pd.Timestamp("2026-09-20 12:00", tz="UTC")
    start = pd.Timestamp("2026-09-15", tz="UTC")
    published = _fake_rdps(pd.Timestamp("2026-09-17", tz="UTC"))
    for fetch, source in ((rl.fetch_region_rdps, "rdps"), (rl.fetch_region_hrdps, "hrdps")):
        r = fetch(start, now, cfg, workers=2, extract=published)
        assert r["kept"] == ["2026-09-17", "2026-09-18", "2026-09-19", "2026-09-20"] and not r["restored"]
        kept = tmp_path / "weather" / source / f"{source}_2026091700.csv.gz"
        first = kept.read_bytes()
        local = tmp_path / source / f"{source}_2026091700.csv"
        before = pd.read_csv(local)
        for f in (tmp_path / source).iterdir():  # fresh container
            f.unlink()
        r = fetch(start, now, cfg, workers=2, extract=_fake_rdps(pd.Timestamp("2026-09-30", tz="UTC")))  # all gone
        assert r["restored"] == ["2026-09-17", "2026-09-18", "2026-09-19", "2026-09-20"]
        assert not r["kept"] and not r["runs_added"] and kept.read_bytes() == first
        pd.testing.assert_frame_equal(pd.read_csv(local), before, rtol=1e-5, check_dtype=False)
        assert (tmp_path / "weather" / source / f"{source}_2026091700.provenance.json.gz").exists()
        assert (tmp_path / source / f"{source}_2026091700.provenance.json").exists()


def test_weather_not_kept_until_the_forecast_hours_are_complete(tmp_path):
    cfg = _cfg(tmp_path)
    now = pd.Timestamp("2026-09-20 12:00", tz="UTC")
    start = pd.Timestamp("2026-09-15", tz="UTC")
    full = _fake_rdps(pd.Timestamp("2026-09-19", tz="UTC"))

    def day_one_only(run, leads, points):  # the newest runs still publishing: nothing past 24 h
        return full(run, [x for x in leads if x <= 24], points)

    assert rl.fetch_region_rdps(start, now, cfg, workers=2, extract=day_one_only)["kept"] == []
    assert rl.fetch_region_rdps(start, now, cfg, workers=2, extract=full)["kept"] == ["2026-09-19", "2026-09-20"]


def test_hrdps_factor_matched_half_way_to_station_sensor(tmp_path, monkeypatch):
    """ADR-242: each station's HRDPS factor is refitted to its sensor every run, then moved half-way to the prior."""
    cfg = _cfg(tmp_path) | {"hrdps_anchor": {"from": "09-15", "grid": [0.5, 1.5, 0.5], "weight": 0.5, "prior": 1.0,
                                             "min_days": 3}}
    now = pd.Timestamp("2026-09-20 12:00", tz="UTC")
    start = pd.Timestamp("2026-09-15", tz="UTC")
    rl.fetch_region_gfs(start, now, cfg, workers=2, extract=_fake_extract)
    assert rl.anchor_hrdps(2026, now, cfg, workers=1) == {}  # no HRDPS on disk yet: configured factors stay
    rl.fetch_region_hrdps(start, now, cfg, workers=2, extract=_fake_rdps(pd.Timestamp("2026-09-15", tz="UTC")))
    # a "sensor" that reads what the check spot gives at factor 1.5 (Bow) or 0.5 (every other station)
    truth = {}
    for s in rl.check_spots(cfg):
        st, f = s["station"], 1.5 if s["station"] == "bow_summit" else 0.5
        truth[st] = rl._hs_at((s, 2026, now.isoformat(), cfg, [f]))[0][2]
    res = rl.anchor_hrdps(2026, now, cfg, workers=1, obs_fn=lambda st, a, b: truth[st])
    assert res["bow_summit"]["fit"] == 1.5 and res["bow_summit"]["used"] == pytest.approx(1.25)
    assert res["simpson_lower"]["fit"] == 0.5 and res["simpson_lower"]["used"] == pytest.approx(0.75)
    assert res["bow_summit"]["configured"] == cfg["hrdps_ratio"]["bow_summit"] and res["bow_summit"]["days"] >= 3
    short = rl.anchor_hrdps(2026, now, cfg | {"hrdps_anchor": cfg["hrdps_anchor"] | {"min_days": 30}}, workers=1,
                            obs_fn=lambda st, a, b: truth[st])
    assert short["bow_summit"]["fit"] is None and short["bow_summit"]["used"] == cfg["hrdps_ratio"]["bow_summit"]
    # the build uses the matched factors for this run and records them; the config hash is the file's
    monkeypatch.setattr(rl, "station_depth", lambda st, a, b: truth[st])
    rl.build_region_live(2026, now, cfg, workers=1, only=["station-bow_summit"])
    idx = json.loads((tmp_path / "out" / "index.json").read_text())
    assert idx["settings"]["hrdps_ratio"]["bow_summit"] == pytest.approx(1.25)
    assert idx["settings"]["hrdps_anchor"]["bow_summit"]["fit"] == 1.5


def test_north_end_spots_follow_big_bend_scaled_to_plot_depth():
    """ADR-289: Parker Ridge, Hilda Peak and Saskatchewan Glacier spots are matched to Big Bend (1-9 km away), whose
    sensor reads are scaled 1.3x to plot depth; every other spot keeps its station; past-winter fields untouched."""
    cfg = rl.settings()
    raw = rl.spots()
    north = [s for s in raw if s.get("live_station")]
    assert {s["live_station"] for s in north} == {"big_bend"} and len(north) == 12
    assert all(s["station"] == "bow_summit" for s in north)  # the past-winter map's station stays
    live = [rl.live_spot(s, cfg) for s in raw]
    assert sum(s["station"] == "big_bend" for s in live) == 12
    assert all(s["station_km"] < 10 and s["wetness"] == 1.0 for s in live if s["station"] == "big_bend")
    assert [rl.live_spot(s, cfg) for s in raw if not s.get("live_station")] == [s for s in raw if not s.get("live_station")]
    assert rl.live_spot(north[0], {**cfg, "station_boost": {}}) is north[0]  # not configured: unchanged
    assert rl.depth_scale("big_bend", cfg) == 1.3 and rl.depth_scale("bow_summit", cfg) == 1.0
    assert rl.scaled_depth({"2026-12-01": 50.0}, "big_bend", cfg) == {"2026-12-01": 65.0}
    assert "station-big_bend" in {c["id"] for c in rl.check_spots(cfg)}


def test_the_map_keeps_the_main_model_without_the_plot_only_rules():
    """ADR-680: the eight small rules were tested at the plots only, so the map pins them as they were before."""
    from snowagent.lab.schemas.genome import default_spec
    from snowagent.ops.main_model import load_main

    now, before = (load_main(Path("config") / f).genome["genes"]
                   for f in ("site_main_model.json", "site_main_model_previous.json"))
    spec, pins = default_spec().family_genes("process_settle"), rl.settings()["genes"]
    changed = {k for k, v in now.items() if before.get(k) != v}
    assert changed and {k: pins.get(k) for k in changed} == {k: before.get(k, spec[k][1].default) for k in changed}
