"""Deep slab flags (ADR-251): the Conlan and Jamieson (2017) tool read from model layers and hourly weather."""
import json

import numpy as np

from snowagent.web import deep_slab as ds

# rows surface first: top cm, bottom cm, grain, hardness index, density, temp, water %, flags
DEEP = [[150, 60, "RG", 3.0, 250, -5, 0, 0], [60, 50, "FCxr", 2.0, 280, -3, 0, 2],
        [50, 45, "MFcr", 4.5, 350, -2, 0, 1], [45, 0, "DH", 2.0, 300, -1, 0, 2]]


def quiet(n=24 * 40):
    return np.full(n, -10.0), np.zeros(n), np.zeros(n)


def test_points_are_the_papers():
    assert sum(p for _k, g, p, _q in ds.QUESTIONS if g == "snowpack") == 9
    assert sum(p for _k, g, p, _q in ds.QUESTIONS if g == "weather") == 11
    assert sum(p for _k, g, p, _q in ds.QUESTIONS if g == "observations") == 3
    assert (ds.band(5), ds.band(6), ds.band(7), ds.band(8)) == ("unlikely", "possible", "possible", "likely")


def test_weak_layer_over_a_hard_crust():
    ans, layer = ds.snowpack_answers(DEEP)
    assert ans == {"weak_layer": True, "softer": True, "crust_bed": True, "sudden": None}
    assert layer.grain == "FC" and layer.depth_cm == 90.0 and layer.below_grain == "MFcr"
    assert layer.points == 6


def test_shallow_or_basal_layers():
    shallow = [[100, 40, "RG", 3.0, 250, -5, 0, 0], [40, 30, "FC", 2.0, 280, -3, 0, 2], [30, 0, "RG", 4.0, 300, -1, 0, 0]]
    assert ds.snowpack_answers(shallow)[0]["weak_layer"] is False
    basal = [[150, 20, "RG", 3.0, 250, -5, 0, 0], [20, 0, "DH", 2.0, 300, -1, 0, 2]]
    ans, layer = ds.snowpack_answers(basal)  # on the ground: nothing under it to be harder
    assert ans["weak_layer"] and not ans["softer"] and not ans["crust_bed"] and layer.below_grain is None


def test_quiet_weather_answers_no():
    ta, p, sw = quiet()
    ans, _num = ds.weather_answers(ta, p, sw, len(ta) - 1)
    assert ans == {"loading": False, "rain": False, "warming": False, "cooling": False, "no_freeze": False, "sun": False}


def test_loading_rain_warming_cooling():
    ta, p, sw = quiet()
    p[-20:] = 1.0  # 20 mm of snow in 20 h
    assert ds.weather_answers(ta, p, sw, len(ta) - 1)[0]["loading"] is True
    ta2, p2, _ = quiet()
    ta2[-24:] = 3.0
    p2[-10:] = 2.0
    ans, num = ds.weather_answers(ta2, p2, sw, len(ta2) - 1)
    assert ans["rain"] and not ans["loading"] and num["rain_mm_24h"] == 20.0
    assert ans["warming"] and ans["no_freeze"]  # high up 13 C to +3 C; first day above freezing
    ta3, p3, _ = quiet()
    ta3[-30:-10] = 0.0
    ta3[-10:] = -16.0
    assert ds.weather_answers(ta3, p3, sw, len(ta3) - 1)[0]["cooling"] is True


def test_first_sun_after_a_storm():
    ta, p, sw = quiet()
    sw[:] = 100.0
    sw[: 24 * 30] = np.where(np.arange(24 * 30) % 24 == 12, 500.0, 50.0)  # clear days a month back
    sw[-72:-24] = 80.0
    p[-72:-24] = 0.5  # 24 cm in the two dull days
    sw[-12] = 480.0
    assert ds.weather_answers(ta, p, sw, len(ta) - 1)[0]["sun"] is True
    p[:] = 0.0
    assert ds.weather_answers(ta, p, sw, len(ta) - 1)[0]["sun"] is False  # no storm before it


def test_too_few_hours_is_unanswered_and_future_is_unused():
    ta, p, sw = quiet(200)
    assert ds.weather_answers(ta, p, sw, 10)[0]["loading"] is None
    a = ds.weather_answers(ta, p, sw, 150)[0]
    ta[151:] = 5.0
    p[151:] = 9.0
    assert ds.weather_answers(ta, p, sw, 150)[0] == a


def test_assess_sum_bands_and_open_questions():
    ta, p, sw = quiet()
    p[-20:] = 1.0
    r = ds.assess(DEEP, ta, p, sw, len(ta) - 1)
    assert r["groups"] == {"snowpack": 6, "weather": 2, "observations": 0}
    assert r["sum"] == 8 and r["band"] == "likely" and r["sum_max"] == 14 and r["triggered_possible"]
    assert r["answers"]["sudden"] is None and r["answers"]["avalanches"] is None
    r2 = ds.assess(DEEP, ta, p, sw, len(ta) - 1, sudden=True, avalanches=True)
    assert r2["sum"] == 14 and r2["sum_max"] == 14
    none = ds.assess([[50, 0, "RG", 3.0, 250, -5, 0, 0]], ta, p, sw, len(ta) - 1, sudden=True)
    assert none["groups"]["snowpack"] == 0 and none["answers"]["sudden"] is False and none["band"] == "unlikely"


def test_chance_reads_the_table():
    t = {"sums": [0, 4, 8], "share": [0.1, 0.3, 0.5]}
    assert ds.chance(6, t) == 0.4 and ds.chance(20, t) == 0.5 and ds.chance(3, None) is None


def test_softer_study_options():
    rows = [[150, 60, "RG", 3.0, 250, -5, 0, 0], [60, 50, "FC", 2.0, 280, -3, 0, 2], [50, 0, "RG", 2.4, 300, -1, 0, 0]]
    assert ds.snowpack_answers(rows)[0]["softer"] is False  # 0.4 of a step under it: not the paper's full step
    assert ds.snowpack_answers(rows, step=0.34)[0]["softer"] is True
    assert ds.snowpack_answers(rows, softer="above")[0]["softer"] is True  # the slab above is a full step harder


def test_season_files_and_index(tmp_path):
    import json
    from types import SimpleNamespace

    import pandas as pd

    times = pd.date_range("2025-10-01", periods=24 * 40, freq="h", tz="UTC")
    ta, p, sw = quiet(len(times))
    p[-30:] = 1.0
    wx = SimpleNamespace(ta=ta, psum=p, sw=sw)
    key = times[-6].strftime("%Y-%m-%dT%H")
    assert key.endswith("T18")
    days = ds.season_days([{"t": key, "hs": 150.0, "L": DEEP}, {"t": key[:-2] + "12", "hs": 150.0, "L": DEEP}], wx, times, {})
    assert len(days) == 1 and days[0]["t"] == key[:10] and len(days[0]["a"]) == 11
    a = dict(zip(ds.KEYS, days[0]["a"], strict=True))
    assert a["weak_layer"] == 1 and a["loading"] == 1 and a["avalanches"] is None and a["sudden"] is None
    name = ds.write_season(tmp_path, "bow_summit", "2025-2026", {"run_id": "r", "restarts": {"profile_ids": ["p1"]}}, days)
    index = ds.write_index(tmp_path, {"bow_summit": "Bow Summit"})
    assert index["files"] == {"bow_summit": {"2025-2026": name}} and index["sites"] == {"bow_summit": "Bow Summit"}
    f = json.loads((tmp_path / name).read_text())
    assert f["profile_ids"] == ["p1"] and f["tool"] == ds.VERSION and len(index["questions"]) == 11
    assert index["chance"]["likely"]["share"][0] < index["chance"]["likely"]["share"][-1]


def _spot_rec(i, sums, fc=None):
    mk = lambda v: {"sum": v, "a": [1 if v >= 6 else 0] * len(ds.KEYS), "layer": None, "hs": 120.0}  # noqa: E731
    return {"id": f"s{i}", "name": f"Spot {i}", "park": "Banff", "aspect": "N", "elev_m": 2400.0,
            "deep_slab": {"days": {d: mk(v) for d, v in sums.items()},
                          "forecast": {d: mk(v) for d, v in (fc or {}).items()}}}


def test_region_spot_is_steep_and_high():
    assert ds.region_spot({"steep": "steep", "elev_m": 2300.0, "kind": "tour"})
    assert not ds.region_spot({"steep": "steep", "elev_m": 2100.0, "kind": "tour"})
    assert not ds.region_spot({"steep": "gentle", "elev_m": 2600.0, "kind": "tour"})
    assert not ds.region_spot({"steep": "steep", "elev_m": 2600.0, "kind": "station"})


def test_region_ladder_steps_follow_the_past_winter_check():
    assert [ds.region_step(v) for v in (0.0, 0.05, 0.1, 0.29, 0.3, 1.0)] == [0, 1, 2, 2, 3, 3]
    assert [x["chance"] for x in ds.REGION_LADDER] == [0.01, 0.031, 0.133, 0.365]  # ADR-254, never refitted here
    # ADR-261: each step carries the spread between the two halves of the check, and it brackets the pooled share
    assert all(x["half_lo"] <= x["chance"] <= x["half_hi"] for x in ds.REGION_LADDER)
    assert [x["half_hi"] for x in ds.REGION_LADDER] == sorted(x["half_hi"] for x in ds.REGION_LADDER)


def test_region_summary_counts_the_share_of_spots_at_six_points():
    recs = [_spot_rec(i, {"2026-12-18": 6 if i < 5 else 2, "2026-12-19": 0}, {"2026-12-20": 8 if i < 10 else 0})
            for i in range(25)]
    recs.append({"id": "low", "name": "Valley", "deep_slab": None})  # not a steep high spot: not counted
    out = ds.region_summary(recs, {"run_id": "r1"})
    d = {x["t"]: x for x in out["days"]}
    assert out["spots_counted"] == 25 and out["run"]["run_id"] == "r1"
    assert d["2026-12-18"]["share"] == 0.2 and d["2026-12-18"]["step"] == 2 and d["2026-12-18"]["at"] == 5
    assert d["2026-12-19"]["share"] == 0.0 and d["2026-12-19"]["step"] == 0
    assert d["2026-12-20"]["forecast"] and d["2026-12-20"]["step"] == 3
    assert out["latest"] == "2026-12-19"  # the newest day that is not a forecast
    assert len(out["spots"]) == 25 and out["spots"][0]["sum"] == 0


def test_region_summary_gives_no_reading_with_few_spots():
    out = ds.region_summary([_spot_rec(i, {"2026-11-01": 6}) for i in range(5)], {})
    assert out["days"][0]["share"] is None and out["days"][0]["n"] == 5 and out["latest"] is None


def test_the_daily_regional_reading_is_kept_once_as_issued(tmp_path):
    """ADR-263: one file per nowcast day, the first reading kept, never rewritten; nothing kept without a reading."""
    from snowagent.ops.region_live import archive_deep_slab

    slab = {"latest": "2026-12-20", "run": {"run_id": "r1", "season": "2026-2027"}, "days": [{"t": "2026-12-20",
                                                                                                "share": 0.1}]}
    f = archive_deep_slab(slab, tmp_path, {"weather": "HRDPS"})
    assert f == tmp_path / "2026-2027" / "deep_slab" / "2026-12-20.json"
    kept = json.loads(f.read_text())
    assert kept["run"]["run_id"] == "r1" and kept["days"][0]["share"] == 0.1 and "archived_utc" in kept
    assert kept["weather"] == "HRDPS"
    later = {**slab, "run": {"run_id": "r2", "season": "2026-2027"}}
    assert archive_deep_slab(later, tmp_path) is None
    assert json.loads(f.read_text())["run"]["run_id"] == "r1"  # the reading as issued stays
    assert archive_deep_slab({**slab, "latest": None}, tmp_path) is None
