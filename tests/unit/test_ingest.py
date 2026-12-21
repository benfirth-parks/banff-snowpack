"""External-data ingest: ISD parsing (QC codes, sentinels), DEM tile names, GFS interpolation weights."""

from __future__ import annotations

import pytest

from snowagent.ingest.copernicus_dem import tile_name
from snowagent.ingest.gfs_archive import _weights
from snowagent.ingest.noaa_isd import parse

ISD = '''"STATION","DATE","REPORT_TYPE","TMP","DEW","WND","MA1","AA1"
"71122099999","2020-01-01T00:00:00","FM-12","-0041,1","-0060,1","230,1,N,0036,1","99999,9,08440,1","06,0012,9,1"
"71122099999","2020-01-01T00:00:00","SAO  ","-0041,1","-0060,1","230,1,9,0036,1",,
"71122099999","2020-01-01T01:00:00","SAO  ","+9999,9","-0061,1","999,9,9,9999,9",,
"71122099999","2020-01-01T02:00:00","SAO  ","-0050,3","-0070,1","250,1,9,0020,2",,
'''


def test_isd_parse_units_qc_and_sentinels(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text(ISD)
    d = parse([f]).set_index("time_utc")
    assert len(d) == 3  # the FM-12 synoptic report is merged into the hourly row
    r0 = d.iloc[0]
    assert r0["ta_k"] == pytest.approx(269.05) and r0["vw_ms"] == pytest.approx(3.6) and r0["p_pa"] == 84400
    assert r0["psum_mm"] == pytest.approx(1.2) and r0["psum_period_h"] == 6
    assert 0.8 < r0["rh_frac"] < 0.9
    r1 = d.iloc[1]
    assert r1["ta_qc"] == "missing" and r1["vw_ms"] != r1["vw_ms"]  # NaN, never filled
    assert d.iloc[2]["ta_qc"] == "bad"


def test_dem_tile_name():
    assert tile_name(51, -116) == "Copernicus_DSM_COG_10_N51_00_W116_00_DEM"


def test_gfs_bilinear_weights():
    idx, w = _weights(51.1, -115.8)
    assert sum(w) == pytest.approx(1.0) and len(idx) == 4 and all(0 <= x <= 1 for x in w)
    assert idx[0] == (int((90 - 51.1) // 0.25), int((360 - 115.8) // 0.25))


def test_fts360_month_windows_cover_range_without_gaps():
    from snowagent.ingest.fts360 import month_windows

    w = month_windows("2020-01-15", "2020-03-10")
    assert [(str(a.date()), str(b.date())) for a, b in w] == [
        ("2020-01-15", "2020-02-01"), ("2020-02-01", "2020-03-01"), ("2020-03-01", "2020-03-10")]


def test_fts360_parse_units_flags_and_gauge_increments(tmp_path):
    from snowagent.ingest.fts360 import parse_station

    f = tmp_path / "s_2024-01.csv"
    f.write_text("Station name,Station ID,Date,Temp,Rh,Wspd,HS,PC\n"
                 "X,1,2024-01-01T00:00:00Z,-10.0,80,36,100.0,400.0\n"
                 "X,1,2024-01-01T00:15:00Z,-10.0,80,36,100.0,400.5\n"
                 "X,1,2024-01-01T01:00:00Z,-11.0,85,18,//////,401.0\n"
                 "X,1,2024-01-01T02:00:00Z,-12.0,90,0,-50.0,300.0\n")
    d = parse_station([f]).set_index("time_utc")
    assert len(d) == 3  # 15-min rows dropped, top of hour kept
    assert d["ta_k"].iloc[0] == 263.15 and d["rh_frac"].iloc[0] == 0.8 and d["vw_ms"].iloc[0] == 10.0
    assert d["hs_m_qc"].tolist() == ["ok", "missing", "bad"]
    assert d["psum_1h_mm"].iloc[1] == 1.0 and d["psum_1h_mm_qc"].iloc[2] == "bad"  # gauge reset flagged


def test_casr_nearest_cell_handles_0_360_longitudes():
    import numpy as np

    from snowagent.ingest.casr import nearest_cell

    lat = np.array([[51.0, 51.0], [51.1, 51.1]])
    lon = np.array([[244.0, 244.2], [244.0, 244.2]])  # = -116.0, -115.8
    i, j, d = nearest_cell(lat, lon, 51.09, -115.79)
    assert (i, j) == (1, 1) and d < 2.0


def test_byk_csv_export_shifts_mst_to_utc_and_masks_sentinels():
    from snowagent.ingest.byk_export import read_csv_export

    raw = (b"StationName,DateTime,Mx_Dir,Mx_Spd,Temp,Wspd,H2O_Eq_1hr_mm,HS,Dir\n"
           b"Avi - BYK Bow Summit,2016/01/01 05:00:00,6999,6999,-2.9,6999,6999,52,-999\n")
    d = read_csv_export(raw)
    assert str(d["time_utc"].iloc[0]) == "2016-01-01 12:00:00+00:00"
    assert d["Temp"].iloc[0] == -2.9 and d["HS"].iloc[0] == 52
    assert d[["Wspd", "Dir", "H2O_Eq_1hr_mm"]].isna().all(axis=None)


def test_byk_xml_export_reads_access_records():
    from snowagent.ingest.byk_export import read_xml_export

    raw = (b'<?xml version="1.0" encoding="UTF-8"?><dataroot generated="2019-06-13T08:33:11">'
           b"<Avi__BYK_Bow_Summit_Precip_Gauge><DateTimeNum>2016-03-22T14:00:00</DateTimeNum><PC>517.8</PC>"
           b"<TA>2.4</TA><VB>14.1</VB></Avi__BYK_Bow_Summit_Precip_Gauge>"
           b"<Avi__BYK_Bow_Summit_Precip_Gauge><DateTimeNum>2016-03-22T15:00:00</DateTimeNum><PC>518.3</PC>"
           b"</Avi__BYK_Bow_Summit_Precip_Gauge></dataroot>")
    d = read_xml_export(raw)
    assert d["logger"].unique().tolist() == ["Avi__BYK_Bow_Summit_Precip_Gauge"]
    assert str(d["time_utc"].iloc[1]) == "2016-03-22 22:00:00+00:00"
    assert d["PC"].tolist() == [517.8, 518.3] and "VB" not in d


def test_byk_convert_merges_files_and_load_station_combines_archives(tmp_path):
    from snowagent.ingest.byk_export import convert
    from snowagent.ingest.fts360 import load_station

    raw, interim, fts = tmp_path / "raw", tmp_path / "interim", tmp_path / "fts"
    raw.mkdir()
    (raw / "all.csv").write_text("StationName,DateTime,Temp,H2O_Eq_1hr_mm,HS\n"
                                 "Avi - BYK Simpson Lower,2016/01/01 05:00:00,-3.0,6999,100\n"
                                 "Avi - BYK Simpson Lower,2016/01/01 06:00:00,-4.0,6999,101\n")
    (raw / "simpson_lower.csv").write_text("StationName,DateTime,Temp,Rh,HS\n"
                                           "Avi - BYK Simpson Lower,2016/01/01 06:00:00,-4.0,80,101\n"
                                           "Avi - BYK Simpson Lower,2016/01/01 07:00:00,-5.0,85,101\n")
    s = convert(raw, interim)
    assert s["simpson_lower"]["rows"] == 3 and s["simpson_lower"]["overlap_disagreements"] == 0
    (fts / "simpson_lower").mkdir(parents=True)
    (fts / "simpson_lower" / "simpson_lower_2021-06.csv").write_text(
        "Station name,Station ID,Date,Temp,Rh,HS\nX,1,2021-06-01T00:00:00Z,5.0,50,0.0\n")
    d = load_station("simpson_lower", fts, interim, tmp_path / "no_dashboard").set_index("time_utc")
    assert len(d) == 4 and str(d.index[0]) == "2016-01-01 12:00:00+00:00"
    assert d["rh_frac"].isna().tolist() == [True, False, False, False]  # humidity only in the full table
    assert (d["ta_k_qc"] == "ok").all()


def test_parse_frame_uses_hourly_gauge_increment_without_cumulative_pc():
    import pandas as pd

    from snowagent.ingest.fts360 import parse_frame

    d = parse_frame(pd.DataFrame({"Date": ["2016-01-01T00:00:00Z", "2016-01-01T01:00:00Z", "2016-01-01T02:00:00Z"],
                                  "H2O_Eq_1hr_mm": [0.5, -574.4, None]})).set_index("time_utc")
    assert d["psum_1h_mm"].iloc[0] == 0.5
    assert d["psum_1h_mm_qc"].tolist() == ["ok", "bad", "missing"]


def test_stuck_gauge_while_snow_depth_rises_is_suspect():
    import numpy as np
    import pandas as pd

    from snowagent.ingest.fts360 import parse_frame

    # Bow Summit 2026-10-22 on: the reading stays at exactly 200.0 mm for days while the depth sensor gains 15 cm
    t = pd.date_range("2026-10-22", periods=24 * 5, freq="h", tz="UTC")
    sd = np.linspace(1.0, 16.0, len(t))
    stuck = parse_frame(pd.DataFrame({"Date": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "PC": 200.0, "SD": sd}))
    assert (stuck["psum_1h_mm_qc"].iloc[1:] == "suspect").all()
    assert stuck["psum_1h_mm_qc"].iloc[0] == "missing"
    # a dry spell: same flat gauge, depth noisy but no net gain (Sunshine swings 20-30 cm day to day), and Sunshine's
    # own snow pillow flat -> still ok (ADR-240: the pillow vetoes a rise from a low inside the run)
    noisy = 30.0 + 15.0 * np.sin(np.arange(len(t)) / 7.0)
    dry = parse_frame(pd.DataFrame({"Date": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "PC": 200.0, "SD": noisy, "SW": 150.0}))
    assert (dry["psum_1h_mm_qc"].iloc[1:] == "ok").all()
    # a working gauge in the same storm: increments stay ok
    pc = 200.0 + np.linspace(0, 12, len(t)).round(1)
    good = parse_frame(pd.DataFrame({"Date": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "PC": pc, "SD": sd}))
    assert (good["psum_1h_mm_qc"].iloc[1:] == "ok").all()


def test_gauge_stuck_after_a_storm_is_caught_by_the_rise_from_the_low():
    import numpy as np
    import pandas as pd

    from snowagent.ingest.fts360 import parse_frame

    # ADR-240, Bow Summit 11-19 Dec 2026: the gauge stops right after a storm; the fresh pack settles 75 -> 55 cm over
    # six days, then the next storm adds 14 cm while the gauge stays flat. Start-to-end shows a loss (ADR-113 missed it).
    settle = np.linspace(75.0, 55.0, 24 * 6)
    storm = np.linspace(55.0, 69.0, 12)
    after = np.full(24, 69.0)
    sd = np.concatenate([settle, storm, after])
    t = pd.date_range("2026-12-11T22:00", periods=len(sd), freq="h", tz="UTC")
    d = parse_frame(pd.DataFrame({"Date": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "PC": 266.1, "SD": sd}))
    assert (d["psum_1h_mm_qc"].iloc[1:] == "suspect").all()
    # the same settling with no second storm stays ok
    calm = parse_frame(pd.DataFrame({"Date": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "PC": 266.1,
                                     "SD": np.linspace(75.0, 52.0, len(sd))}))
    assert (calm["psum_1h_mm_qc"].iloc[1:] == "ok").all()
    # a pillow that does rise does not veto a real storm
    sw = np.concatenate([np.full(24 * 6, 120.0), np.linspace(120.0, 135.0, 12), np.full(24, 135.0)])
    pil = parse_frame(pd.DataFrame({"Date": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "PC": 266.1, "SD": sd, "SW": sw}))
    assert (pil["psum_1h_mm_qc"].iloc[1:] == "suspect").all()


def test_snow_pillow_reading_implausible_for_snow_depth_is_suspect():
    import pandas as pd

    from snowagent.ingest.fts360 import parse_frame

    d = parse_frame(pd.DataFrame({"Date": ["2024-01-01T00:00:00Z", "2025-01-01T00:00:00Z", "2025-08-01T00:00:00Z"],
                                  "SD": ["140", "65", "0"], "SW": ["1", "222", "1"]})).set_index("time_utc")
    assert d["swe_mm_qc"].tolist() == ["suspect", "ok", "ok"]  # 7 kg/m3 under 1.4 m is a dead pillow


def test_fts_dashboard_convert_maps_columns_to_stations_and_shifts_mst(tmp_path):
    import gzip

    import pandas as pd

    from snowagent.ingest.fts_dashboard import convert

    arch = tmp_path / "arch"
    arch.mkdir()
    csv = ("DateTime,Station,Temp_Low,Temp_High,Rh_High,HS,H2O_Total,Wspd\n"
           "2019-01-01 05:00:00,Sunshine-Lookout,-5.0,-9.0,80,120.0,400.0,18\n"
           "2019-01-01 06:00:00,Sunshine-Lookout,-5.5,-9.5,82,121.0,401.5,36\n")
    (arch / "data_historic.csv.gz").write_bytes(gzip.compress(csv.encode()))
    s = convert(arch, tmp_path / "out")
    assert set(s) == {"sunshine_village_ab_env", "lookout"}
    sun = pd.read_csv(tmp_path / "out" / "sunshine_village_ab_env.csv")
    look = pd.read_csv(tmp_path / "out" / "lookout.csv")
    assert sun["Date"].iloc[0] == "2019-01-01T12:00:00Z"  # MST + 7 h
    assert sun["TA"].tolist() == [-5.0, -5.5] and sun["PC"].tolist() == [400.0, 401.5]
    assert look["Temp"].tolist() == [-9.0, -9.5] and look["Wspd"].iloc[1] == 36


def test_web_layers_merge_similar_neighbours_and_keep_flags():
    from snowagent.contracts import Layer
    from snowagent.web.build import _as_observed, web_layers

    def ly(top, bot, g, h, crust=False, weak=False):
        return Layer(index_from_bottom=0, top_vertical_m=top, bottom_vertical_m=bot, thickness_vertical_m=top - bot,
                     thickness_slope_normal_m=top - bot, depth_top_vertical_m=1.0 - top, density_kg_m3=200.0,
                     temperature_c=-5.0, lwc_vol_frac=0.0, grain_form_primary=g, hand_hardness_index=h,
                     is_crust=crust, is_candidate_weak_layer=weak)

    rows = web_layers([ly(1.0, 0.9, "PP", 1.0), ly(0.9, 0.8, "PP", 1.2), ly(0.8, 0.75, "MFcr", 5.0, crust=True),
                       ly(0.75, 0.5, "FC", 2.0, weak=True), ly(0.5, 0.0, "FC", 3.5, weak=True)])
    assert [r[2] for r in rows] == ["PP", "MFcr", "FC", "FC"]  # FC hardness 2.0 vs 3.5 stays split
    assert rows[0][:2] == [100.0, 80.0] and abs(rows[0][3] - 1.1) < 1e-9
    assert rows[1][7] == 1 and rows[2][7] == 2
    obs = _as_observed(rows)
    assert obs["hs_cm"] == 100.0 and obs["layers"][1]["grain_class"] == "MF"


def test_web_layers_show_depth_hoar_only_at_the_base():
    """ADR-154: the site shows SNOWPACK's depth hoar above the base (bottom half, at most 0.5 m up) as facets."""
    from snowagent.contracts import Layer
    from snowagent.web.build import web_layers

    def ly(top, bot, g):
        return Layer(index_from_bottom=0, top_vertical_m=top, bottom_vertical_m=bot, thickness_vertical_m=top - bot,
                     thickness_slope_normal_m=top - bot, depth_top_vertical_m=0.2 - top, density_kg_m3=200.0,
                     temperature_c=-5.0, lwc_vol_frac=0.0, grain_form_primary=g, hand_hardness_index=1.0,
                     is_crust=False, is_candidate_weak_layer=True)

    pack = [ly(0.20, 0.112, "DH"), ly(0.112, 0.05, "RG"), ly(0.05, 0.0, "DH")]  # Bow Summit, 2026-11-24 nowcast
    assert [r[2] for r in web_layers(pack)] == ["FC", "RG", "DH"]
    assert [r[2] for r in web_layers(pack, dh_base=False)] == ["DH", "RG", "DH"]


def test_byk_station_tables_coalesce_logger_aliases_and_fill_from_exports(tmp_path):
    import gzip
    import json

    import pandas as pd

    from snowagent.ingest.byk_export import convert

    raw = tmp_path / "raw"
    (raw / "station_tables").mkdir(parents=True)
    table = ("DateTimeStr,DateTimeNum,Temp,TA,HS,SD,PC,H2O_Eq_1hr_mm,TA_Raw_\n"
             "x,2016-01-01 05:00:00,-3.0,-3.0,100,100,500.0,0.5,-30\n"
             "x,2016-01-01 05:15:00,,,,100.5,500.5,,\n"
             "x,2016-01-01 06:00:00,-4.0,,101,,501.0,0.5,\n")
    (raw / "station_tables" / "sunshine_village.csv.gz").write_bytes(gzip.compress(table.encode()))
    (raw / "station_tables" / "manifest.jsonl").write_text(json.dumps(
        {"path": "archive/byk_export/station_tables/sunshine_village.csv.gz",
         "logger_table": "Avi__BYK_Sunshine_Village"}) + "\n")
    (raw / "all.csv").write_text("StationName,DateTime,Temp,H2O_Eq_1hr_mm,HS\n"
                                 "Avi - BYK Sunshine Village,2016/01/01 06:00:00,-4.0,0.5,101\n"
                                 "Avi - BYK Sunshine Village,2016/01/01 07:00:00,-5.0,0.4,102\n")
    s = convert(raw, tmp_path / "interim")
    assert s["sunshine_village_ab_env"]["overlap_disagreements"] == 0
    d = pd.read_csv(tmp_path / "interim" / "sunshine_village_ab_env.csv")
    assert sorted(c for c in d.columns if c != "Date") == ["PC", "SD", "TA"]  # aliases merged, increment dropped
    assert d["Date"].tolist() == ["2016-01-01T12:00:00Z", "2016-01-01T12:15:00Z", "2016-01-01T13:00:00Z",
                                  "2016-01-01T14:00:00Z"]
    assert d["TA"].tolist()[2:] == [-4.0, -5.0] and d["SD"].tolist()[2:] == [101.0, 102.0]  # alias, then export


def test_web_profiles_skip_contract_failures_with_reason(monkeypatch, tmp_path):
    from types import SimpleNamespace

    import pandas as pd

    import snowagent.engine.profiles as prof
    import snowagent.engine.snowpack as sp
    from snowagent.contracts import Layer
    from snowagent.web.build import _profiles

    t0, t1 = pd.Timestamp("2018-05-30T12:00Z"), pd.Timestamp("2018-05-30T18:00Z")
    monkeypatch.setattr(sp, "parse_pro", lambda _p: ({}, [SimpleNamespace(time=t0, T=-1.0),
                                                         SimpleNamespace(time=t1, T=0.91)]))

    def convert(p, _slope, _unit):
        ly = Layer(index_from_bottom=0, top_vertical_m=0.01, bottom_vertical_m=0.0, thickness_vertical_m=0.01,
                   thickness_slope_normal_m=0.01, depth_top_vertical_m=0.0, density_kg_m3=400.0,
                   temperature_c=p.T, lwc_vol_frac=0.0, grain_form_primary="MF", hand_hardness_index=2.0)
        return [ly], SimpleNamespace(hs_vertical_m=0.01, swe_kg_m2_per_horizontal_area=4.0), None, None

    monkeypatch.setattr(prof, "convert_profile", convert)
    skipped: list = []
    out = _profiles(tmp_path / "x.pro", 0.0, None, skipped)
    assert [p["t"] for p in out] == ["2018-05-30T12"]
    assert skipped[0]["t"] == "2018-05-30T18" and skipped[0]["reason"].startswith("temperature_c:")


def test_flat_lined_humidity_is_suspect():
    import numpy as np
    import pandas as pd

    from snowagent.ingest.fts360 import STUCK_RH_MIN_H, parse_frame

    # Lookout from 2026-03-23: exactly 100% for weeks (ADR-272)
    t = pd.date_range("2026-11-01", periods=STUCK_RH_MIN_H + 48, freq="h", tz="UTC")
    rh = np.full(len(t), 100.0)
    rh[:24] = 80.0 + np.arange(24) % 7
    d = parse_frame(pd.DataFrame({"Date": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "Rh": rh, "Temp": -10.0}))
    assert (d["rh_frac_qc"].iloc[24:] == "suspect").all()
    assert (d["rh_frac_qc"].iloc[:23] == "ok").all()
    # ten days saturated in cloud (the longest believable flat run in the archive) stays ok
    short = rh.copy()
    short[24 + 240:] = 90.0 + np.arange(len(t) - 24 - 240) % 5
    d = parse_frame(pd.DataFrame({"Date": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "Rh": short, "Temp": -10.0}))
    assert (d["rh_frac_qc"] == "ok").all()
    # a gap in the record ends a run
    gapped = pd.DataFrame({"Date": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "Rh": 100.0, "Temp": -10.0})
    gapped = gapped.drop(index=range(200, 210))
    assert (parse_frame(gapped)["rh_frac_qc"] == "ok").all()
