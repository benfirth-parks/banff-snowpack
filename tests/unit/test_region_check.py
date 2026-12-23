"""ADR-262: the regional map's live run beside this winter's pits and MIN reports (check only)."""

import gzip
import json

import pandas as pd

from snowagent.obs import region_check as rc

# region layers [thickness cm, grain, P(unstable)] bottom to top
LAYERS = [[20.0, "FC", 0.3], [0.5, "MFcr", 0.0], [19.5, "RG", 0.0], [20.0, "DF", 0.2], [0.5, "PP", None]]
SPOTS = [
    {"id": "a", "name": "Flat", "kind": "station", "lat": 51.0, "lon": -116.0, "elev_m": 2000.0, "aspect": None,
     "profiles": {"2026-12-13": LAYERS, "2026-12-20T20": LAYERS}, "hs_cm_daily": {"2026-12-14": 61.0}},
    {"id": "b", "name": "North", "kind": "tour", "lat": 51.0, "lon": -116.01, "elev_m": 2300.0, "aspect": "N",
     "profiles": {"2026-12-13": LAYERS}, "hs_cm_daily": {}},
    {"id": "c", "name": "South", "kind": "tour", "lat": 51.0, "lon": -116.012, "elev_m": 2300.0, "aspect": "S",
     "profiles": {"2026-12-13": LAYERS}, "hs_cm_daily": {}},
]
PIT = {"record_id": "2026-12-14_test_pit_000000", "readable": True, "is_snow_profile": True,
       "height_reference": "height_above_ground",
       "header": {"site_name_as_written": "Test", "date_local": "2026-12-14", "time_local": "12:00", "lat": 51.0,
                  "lon": -116.0005, "elevation_m": 2010, "aspect": None, "slope_deg": 0, "hs_cm": 60},
       "layers": [{"top_cm": 60, "bottom_cm": 40, "grain_form": "PP", "hardness": "F"},
                  {"top_cm": 40, "bottom_cm": 39, "grain_form": "SH", "hardness": "F"},
                  {"top_cm": 39, "bottom_cm": 20, "grain_form": "RG", "hardness": "1F"},
                  {"top_cm": 20, "bottom_cm": 0, "grain_form": "DH", "hardness": "4F"}],
       "tests": [{"raw": "CT12 SC", "type": "CT", "result": "CT12", "score": 12, "height_cm": 40}]}


def test_match_prefers_aspect_and_height():
    assert rc.match_spot(51.0, -116.0005, 2010, None, True, SPOTS)["spot"]["id"] == "a"  # flat pit, flat spot
    m = rc.match_spot(51.0, -116.011, 2300, "SSE", False, SPOTS)
    assert m["spot"]["id"] == "c" and m["aspect_diff_deg"] == 22.5 and m["close"]
    assert rc.match_spot(51.0, -116.011, 2300, "N", False, SPOTS)["spot"]["id"] == "b"


def test_nearest_profile_prefers_snapshot_and_limits_time():
    t = pd.Timestamp("2026-12-14T19:00Z")
    p = rc.nearest_profile(SPOTS[0], t, {})
    assert p["t"] == "2026-12-13" and p["source"] == "weekly rerun" and p["hours_off"] == -25.0
    snaps = {"a": {"2026-12-14T20": LAYERS}}
    assert rc.nearest_profile(SPOTS[0], t, snaps)["source"] == "snapshot"
    late = {"a": {"2026-12-13T01": LAYERS}}  # 42 h before the pit: the nearer weekly rerun is used
    assert rc.nearest_profile(SPOTS[0], t, late)["source"] == "weekly rerun"
    early = {"a": {"2026-12-13T13": LAYERS}}  # as shown 5 h before a pit at the weekly rerun's own hour
    assert rc.nearest_profile(SPOTS[0], pd.Timestamp("2026-12-13T18:00Z"), early)["source"] == "snapshot"
    assert rc.nearest_profile(SPOTS[1], pd.Timestamp("2026-12-25T00:00Z"), {}) is None


def test_compare_pit():
    c = rc.compare_pit(PIT, LAYERS, map_hs_day=61.0)
    assert c["pit_hs_cm"] == 60 and c["map_hs_cm"] == 61.0 and c["depth_diff_cm"] == 1.0
    assert c["map_profile_hs_cm"] == 60.5
    assert 0.9 < c["layer_type_match"] <= 1.0 and c["plain_guess_match"] < c["layer_type_match"]
    assert c["weak_layers"]["pit"] == 2 and c["weak_layers"]["found"] == 1  # the buried surface hoar is missed
    assert c["crusts"] == {"pit": 0, "map": 1, "pit_words": "no crust", "map_words": "crust 40-40 cm down"}
    assert c["surface_hoar"] == {"pit": 1, "map": 0}
    assert c["tests"] == [{"test": "CT12 SC", "depth_cm": 20, "map_has_weak_layer_near": False}]  # on the missed hoar


def test_pit_time_is_alberta_time():
    assert rc.pit_time(PIT) == pd.Timestamp("2026-12-14T18:00Z")


def test_grain_classes():
    assert [rc.grain_class(g) for g in ("PP", "DF", "RG", "FCxr", "DH", "SH", "MF", "MFcr", "IF", None)] == [
        "new", "new", "rounded", "facets", "facets", "facets", "melt", "crust", "crust", None]


def test_snapshot_is_written_once(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    (live / "index.json").write_text(json.dumps({"season": "2026-2027", "nowcast_end": "2026-12-20T20",
                                                 "run_id": "r1"}))
    spots = [dict(SPOTS[0], nowcast_end="2026-12-20T20")]
    (live / "spots.json.gz").write_bytes(gzip.compress(json.dumps(spots).encode()))
    f = rc.snapshot(live, tmp_path / "snap")
    rec = json.loads(gzip.decompress(f.read_bytes()))
    assert f.name == "2026-12-20T20.json.gz" and rec["run_id"] == "r1" and rec["spots"]["a"]["layers"] == LAYERS
    (live / "index.json").write_text(json.dumps({"season": "2026-2027", "nowcast_end": "2026-12-20T20",
                                                 "run_id": "r2"}))
    assert json.loads(gzip.decompress(rc.snapshot(live, tmp_path / "snap").read_bytes()))["run_id"] == "r1"
    assert rc.load_issued(tmp_path / "snap", "2026-2027")[0] == {"a": {"2026-12-20T20": LAYERS}}


def test_check_uses_the_map_as_issued(tmp_path):
    """ADR-470: depth and layers come from the first run kept on the pit's day, not from today's rerun."""
    from snowagent.ops.region_issued import keep, load

    live = tmp_path / "live"
    live.mkdir()
    rerun = [s | {"nowcast_end": "2026-12-20T20", "hs_cm_daily": {"2026-12-14": 99.0}} for s in SPOTS]
    (live / "index.json").write_text(json.dumps({"season": "2026-2027", "nowcast_end": "2026-12-20T20"}))
    (live / "spots.json.gz").write_bytes(gzip.compress(json.dumps(rerun).encode()))
    for end, hs in (("2026-12-14T13", 40.0), ("2026-12-14T18", 70.0)):
        shown = [s | {"nowcast_end": end, "profiles": {end: LAYERS}, "hs_cm_daily": {"2026-12-14": hs}} for s in SPOTS]
        assert keep({"season": "2026-2027", "nowcast_end": end}, shown, tmp_path / "snap")
    tr = tmp_path / "tr" / "2026-2027"
    tr.mkdir(parents=True)
    (tr / "p.json").write_text(json.dumps(PIT))
    res = rc.check_season("2026-2027", live, tmp_path / "snap", tmp_path / "min", tmp_path / "tr", tmp_path / "mp",
                          load(tmp_path / "snap", "2026-2027"))
    p = res["pits"][0]
    assert p["profile"]["t"] == "2026-12-14T13" and p["profile"]["source"] == p["profile"]["depth_source"] == "snapshot"
    assert p["compare"]["map_hs_cm"] == 40.0 and res["snapshots"] == 1


def test_check_season_end_to_end(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    (live / "index.json").write_text(json.dumps({"season": "2026-2027", "nowcast_end": "2026-12-20T20"}))
    (live / "spots.json.gz").write_bytes(gzip.compress(json.dumps(SPOTS).encode()))
    tr = tmp_path / "tr" / "2026-2027"
    tr.mkdir(parents=True)
    (tr / "p.json").write_text(json.dumps(PIT))
    res = rc.check_season("2026-2027", live, tmp_path / "snap", tmp_path / "min", tmp_path / "tr")
    assert res["summary"]["pits_compared"] == 1 and res["pits"][0]["match"]["spot"] == "a"
    assert res["summary"]["min_reports"] == 0
    md = rc.season_summary(res)
    assert "plain guess" in md and "Test" in md


def test_min_profile_photos_are_compared_like_pits(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    (live / "index.json").write_text(json.dumps({"season": "2026-2027", "nowcast_end": "2026-12-20T20"}))
    (live / "spots.json.gz").write_bytes(gzip.compress(json.dumps(SPOTS).encode()))
    mp = tmp_path / "mp" / "2026-2027"
    mp.mkdir(parents=True)
    (mp / "m.json").write_text(json.dumps(PIT | {"record_id": "2026-12-14_min_00000000_0",
                                                 "transcriber": {"method": "snowpilot-chart-1"}}))
    (mp / "n.json").write_text(json.dumps(PIT | {"record_id": "2026-12-14_min_00000001_0",
                                                 "transcriber": {"method": "vision_model"}}))
    res = rc.check_season("2026-2027", live, tmp_path / "snap", tmp_path / "min", tmp_path / "tr", tmp_path / "mp")
    assert res["summary"]["pits_compared"] == 2
    assert [p["source"] for p in res["pits"]] == ["MIN profile photo, machine-read", "MIN profile photo, read by eye"]
    assert "machine-read" in rc.season_summary(res)
