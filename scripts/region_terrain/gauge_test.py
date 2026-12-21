"""Measured gauge snowfall for the regional map's past days (exploratory, 2026-12-21).

Why: on 18-19 Dec 2026 the live map ran 11 cm deep at Sunshine (forecast x a station factor fitted to earlier storms gave
28.5 mm; Sunshine's own gauge caught 21.7 mm) and 9 cm short at Bosworth (the forecast missed a burst that the Lake
Louise valley gauge caught: 8.6 mm in one hour). The forecast's error changes from storm to storm, so one factor per
station cannot follow it. Idea: for hours already past, take the water from a nearby weighing gauge instead.

Old-winter analogue (ERA5 stands in for the live forecast), map rule casr_valley (combined_v4):
  fixed_other          ERA5 x station boosts fitted on the other winters (what a live winter gets with no re-match)
  anchor_station_half  fixed_other x the station's own season-so-far depth scale, half-way (the live rule, ADR-242)
  gauge_<g>            spots whose nearest station is the gauge's station: hourly QC-ok gauge water x G, times the
                       map's spot pattern relative to that station (rule(spot) / rule(station)); G = the gauge factor
                       that matches the station's own depth sensor on the OTHER winters (leave-one-winter-out); hours
                       without an ok gauge reading keep ERA5 x the rule
  gauge_sun_simpson    gauge_sun, and Simpson-area spots also from Sunshine's gauge (no gauge at Simpson)
  gauge_half_*         the gauge factor also re-matched to the station's sensor up to the day before, half-way
                       (geometric) from the other winters' factor, as the live rule does for the forecast

Gauges: Sunshine Village AB Env (2015-), Bow Summit AB Env precip gauge (2015-), Lake Louise fire station (Nov 2024-;
valley, 11 km from Bosworth Lower, so only a station check on 2024-25 and 2025-26: those winters were never used to fit
the map, but the main model calls them locked/check winters). Pits: Parks transcriptions 2015-16..2022-23 (training
winters) whose nearest station is Sunshine, Bow or Simpson. No 2026-27 data.

Usage: gauge_test.py stations | gauge_runs | pits | report       (after anchor_test.py stations)
Output: data/raw/region_terrain/gauge_*.{pkl,csv}
"""
import argparse
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import anchor_test as at  # noqa: E402
import region_rules  # noqa: E402
from facet_check import pits  # noqa: E402
from frag_pits import metrics, pit_layers  # noqa: E402
from region_columns import winter_end  # noqa: E402
from snow_rule_loso import NEED  # noqa: E402
from spot_snow_test import near  # noqa: E402
from station_depth_test import ST  # noqa: E402

GAUGES = {"sun": ("sunshine_village_ab_env", "sunshine_village_ab_env"),  # name: (gauge station, depth station)
          "bow": ("bow_summit_precip_ab_env", "bow_summit"),
          "ll": ("lake_louise", "bosworth_lower")}
WINTERS = {"sun": list(range(2015, 2023)), "bow": list(range(2015, 2023)), "ll": [2024, 2025]}
G = [0.6, 0.75, 0.9, 1.0, 1.1, 1.25, 1.4, 1.6, 1.85, 2.1, 2.5]
RUNS = Path("data/raw/region_terrain/gauge_station_runs.pkl")
ERA_LL = Path("data/raw/region_terrain/gauge_ll_era5_runs.pkl")
OUT = Path("data/raw/region_terrain/gauge_pits.csv")
ST_OUT = Path("data/raw/region_terrain/gauge_stations.csv")
VARIANTS = ["fixed_other", "anchor_station_half", "gauge_sun", "gauge_bow", "gauge_sun_simpson", "gauge_half_sun",
            "gauge_half_bow", "gauge_half_sun_simpson"]
_GAUGE = {}


def gauge(name: str) -> pd.Series:
    """Hourly QC-ok gauge water (mm), UTC; hours not ok are missing."""
    if name not in _GAUGE:
        from snowagent.ingest.fts360 import load_station

        d = load_station(GAUGES[name][0])
        ok = d[d["psum_1h_mm_qc"] == "ok"]
        s = pd.Series(ok["psum_1h_mm"].to_numpy(dtype=float), index=pd.DatetimeIndex(ok["time_utc"]).round("h"))
        if s.index.tz is None:
            s.index = s.index.tz_localize("UTC")
        _GAUGE[name] = s[~s.index.duplicated()].clip(lower=0.0).sort_index()
    return _GAUGE[name]


def with_gauge(name: str, raw_scale: float, gap_scale: float = 1.0):
    """Patch carver_at_point so run_point(precip='casr') reads the gauge: raw = gauge x raw_scale; gauge gaps keep
    ERA5 x gap_scale (the caller's snow factor then applies to both)."""
    import carver_at_point as cap

    g = gauge(name)

    def src(lat, lon, idx):
        return g.reindex(idx) * raw_scale

    cap.casr_precip = src
    if not hasattr(cap, "_orig_run_point"):
        cap._orig_run_point = cap.run_point
    orig = cap._orig_run_point

    def rp(*a, **k):
        k["precip"] = "casr"
        if gap_scale != 1.0:
            k["psum_scale"] = None
        return orig(*a, **k)

    cap.run_point = rp
    return cap


def gauge_share(name, y):
    g = gauge(name)
    idx = pd.date_range(f"{y}-11-01", f"{y + 1}-03-31 23:00", freq="h", tz="UTC")
    return float(g.reindex(idx).notna().mean())


# --------------------------------------------------------------------------------------------- station runs
def station_run(job):
    name, y, gf = job
    st = GAUGES[name][1]
    lat, lon, elev, *_ = ST[st]
    cap = with_gauge(name, 1.0)  # effective water = gauge x gf (snow factor gf); ERA5 gaps x gf too
    s = cap.run_point(lat, lon, elev, y, gf, genes=dict(region_rules.ALB), end_date=winter_end(y))
    s.index = s.index.tz_localize(None)
    return name, y, gf, s * 100.0


def era5_ll_run(job):
    """Bosworth on ERA5 for the Lake Louise winters (anchor_test covers 2015-22 only)."""
    import carver_at_point as cap

    y, f = job
    lat, lon, elev, *_ = ST["bosworth_lower"]
    s = cap.run_point(lat, lon, elev, y, NEED["bosworth_lower"] * f, genes=dict(region_rules.ALB), end_date=winter_end(y))
    s.index = s.index.tz_localize(None)
    return y, f, s * 100.0


def stations(workers):
    runs = pickle.loads(RUNS.read_bytes()) if RUNS.exists() else {}
    todo = [(n, y, g) for n in GAUGES for y in WINTERS[n] for g in G if (n, y, g) not in runs]
    print(f"{len(todo)} gauge station runs", flush=True)
    with ProcessPoolExecutor(workers) as ex:
        for n, y, g, s in ex.map(station_run, todo):
            runs[(n, y, g)] = s
    RUNS.write_bytes(pickle.dumps(runs))
    er = pickle.loads(ERA_LL.read_bytes()) if ERA_LL.exists() else {}
    todo = [(y, f) for y in WINTERS["ll"] for f in at.F if (y, f) not in er]
    with ProcessPoolExecutor(workers) as ex:
        for y, f, s in ex.map(era5_ll_run, todo):
            er[(y, f)] = s
    ERA_LL.write_bytes(pickle.dumps(er))


class Fits:
    """Gauge factor per (gauge, winter) matching the depth station Nov-Apr; leave-one-winter-out mean."""

    def __init__(self):
        self.runs = pickle.loads(RUNS.read_bytes())
        self.an = at.Anchors()
        self.an.runs.update({("bosworth_lower", y, f): s for (y, f), s in pickle.loads(ERA_LL.read_bytes()).items()})
        from station_depth_test import observed

        if "bosworth_lower" not in self.an.obs or self.an.obs["bosworth_lower"].index.max() < pd.Timestamp("2025-01-01"):
            self.an.obs["bosworth_lower"] = observed()["bosworth_lower"] * 100.0
        self._b = {}

    def best(self, n, y, upto=None):
        key = (n, y, upto)
        if key in self._b:
            return self._b[key]
        st = GAUGES[n][1]
        o = self.an.o(st, f"{y}-11-01", upto or f"{y + 1}-04-30")
        o = o[o > 0] if len(o[o > 0]) >= at.MIN_DAYS else o
        if len(o) < at.MIN_DAYS or (n, y, G[0]) not in self.runs:
            self._b[key] = None
            return None
        err = np.array([(self.runs[(n, y, g)].reindex(o.index) - o).abs().mean() for g in G])
        i = int(np.nanargmin(err))
        v = float(G[i])
        if 0 < i < len(G) - 1:
            x, e = np.array(G[i - 1:i + 2]), err[i - 1:i + 2]
            a, b, _ = np.polyfit(x, e, 2)
            if a > 0:
                v = float(np.clip(-b / (2 * a), x[0], x[2]))
        self._b[key] = v
        return v

    def other(self, n, y):
        v = [self.best(n, yy) for yy in WINTERS[n] if yy != y]
        v = [x for x in v if x]
        return float(np.mean(v)) if v else 1.0

    def hs(self, n, y, g, t):
        gc = float(np.clip(g, G[0], G[-1]))
        vals = [float(self.runs[(n, y, x)].get(t, np.nan)) for x in G]
        return float(np.interp(gc, G, vals))


def station_check():
    """Weekly depth Dec-Mar at each gauge's depth station: gauge (factor from other winters) vs ERA5 fixed_other and
    the live re-match rule (own sensor to the day before, half-way)."""
    fz = Fits()
    an = fz.an
    rows = []
    for n, (gs, st) in GAUGES.items():
        for y in WINTERS[n]:
            o = an.o(st, f"{y}-12-01", f"{y + 1}-03-31")
            if len(o) < at.MIN_DAYS or (n, y, G[0]) not in fz.runs or (st, y, at.F[0]) not in an.runs:
                continue
            go = fz.other(n, y)
            if n == "ll":  # only two winters: ERA5 boost from 2015-22 (what the map has) stands as fixed_other
                oth = an.other(st, 9999) if any(an.full(st, yy) for yy in at.WINTERS) else 1.0
            else:
                oth = an.other(st, y)
            for t, ov in o.resample("7D").mean().dropna().items():
                t = t.normalize()
                if n != "ll":
                    lv = an.live(st, y, t)
                else:
                    b0 = an.best(st, y, t - pd.Timedelta(days=1))
                    lv = None if b0 is None else b0 / oth
                hv = {"fixed_other": at.hs_at(an, st, y, oth, t)[0],
                      "anchor_station_half": at.hs_at(an, st, y, oth * (np.sqrt(lv) if lv else 1.0), t)[0],
                      "gauge": fz.hs(n, y, go, t)}
                gb = fz.best(n, y, str((t - pd.Timedelta(days=1)).date()))
                hv["gauge_half"] = fz.hs(n, y, go * (np.sqrt(gb / go) if gb else 1.0), t)
                for v, h in hv.items():
                    rows.append({"gauge": n, "station": st, "winter": y, "t": t, "variant": v, "hs_obs": ov,
                                 "hs_model": h, "g_other": round(go, 3), "gauge_share": round(gauge_share(n, y), 2)})
    d = pd.DataFrame(rows)
    d.to_csv(ST_OUT, index=False)
    return d


# ---------------------------------------------------------------------------------------------------- pits
def pit_jobs(fz: Fits):
    an = fz.an
    jobs = []
    for p in pits():
        y, t = p["season0"], pd.Timestamp(p["t"])
        _, k = near(p["lat"], p["lon"])[0]
        if y not in at.WINTERS or k not in ("sunshine_village_ab_env", "bow_summit", "simpson_lower"):
            continue
        oth = an.other(k, y)
        lk = an.live(k, y, t)
        base = {"fixed_other": (oth, None), "anchor_station_half": (float(oth * (np.sqrt(lk) if lk else 1.0)), None)}
        gname = {"sunshine_village_ab_env": "sun", "bow_summit": "bow"}.get(k)
        def half(gn):  # gauge factor from the other winters, re-matched half-way to the sensor up to the day before
            go = fz.other(gn, y)
            gb = fz.best(gn, y, str((t - pd.Timedelta(days=1)).date()))
            return go * (float(np.sqrt(gb / go)) if gb else 1.0)

        if gname:
            base[f"gauge_{gname}"] = (1.0, (gname, fz.other(gname, y)))
            base[f"gauge_half_{gname}"] = (1.0, (gname, half(gname)))
        if k in ("sunshine_village_ab_env", "simpson_lower"):
            base["gauge_sun_simpson"] = (1.0, ("sun", fz.other("sun", y)))
            base["gauge_half_sun_simpson"] = (1.0, ("sun", half("sun")))
        for v, (mult, gg) in base.items():
            jobs.append((p, v, k, mult, gg))
    return jobs


def pit_one(job):
    import carver_at_point as cap

    p, v, k, mult, gg = job
    fn, genes = region_rules.setup("casr_valley", p["lat"], p["lon"])
    if gg is not None:
        gname, gf = gg
        gst = GAUGES[gname][1]
        from snowagent.baseline.assemble import era5_cell_series

        slat, slon, sz, *_ = ST[gst]
        _, sez = era5_cell_series(slat, slon, pd.date_range("2016-01-01", periods=2, freq="h", tz="UTC"),
                                  Path("data/interim/era5"))
        r_st = fn(slat, slon, sz, sez)  # the rule at the gauge's station
        cap = with_gauge(gname, gf / r_st)  # effective = gauge x gf x rule(spot) / rule(station)
    elif hasattr(cap, "_orig_run_point"):
        cap.run_point = cap._orig_run_point

    def boost(la, lo, z, ez):
        return fn(la, lo, z, ez) * mult

    snap = pd.Timestamp(pd.Timestamp(p["t"]).date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    try:
        r = cap.run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=boost, genes=genes,
                                 end_date=winter_end(p["season0"]))
        m = metrics(r["mar1_layers"], pit_layers(p["id"]))
    except Exception as e:  # noqa: BLE001
        return p | {"variant": v, "error": str(e)[:80]}
    return p | {"variant": v, "station": k, "mult": round(mult, 3), "gauge_f": gg[1] if gg else None,
                "boost": r.get("boost"), "hs_model": r.get("mar1_hs_cm")} | m


def run_pits(workers):
    fz = Fits()
    jobs = pit_jobs(fz)
    print(f"{len(jobs)} pit runs", flush=True)
    with ProcessPoolExecutor(workers) as ex:
        d = pd.DataFrame(list(ex.map(pit_one, jobs, chunksize=2)))
    d.to_csv(OUT, index=False)


def report():
    pd.set_option("display.width", 220)
    fz = Fits()
    print("Gauge factor per winter (matches the depth sensor Nov-Apr):")
    for n in GAUGES:
        print(" ", n, {y: (round(fz.best(n, y), 2) if fz.best(n, y) else None, round(gauge_share(n, y), 2))
                       for y in WINTERS[n]})
    if ST_OUT.exists():
        s = pd.read_csv(ST_OUT)
        s["err"] = (s.hs_model - s.hs_obs).abs()
        s["bias"] = s.hs_model - s.hs_obs
        print("\nSTATION depth, weekly Dec-Mar (cm): mean abs error / bias")
        print(s.groupby(["gauge", "variant"])[["err", "bias"]].mean().round(1).unstack().to_string())
        w = s.groupby(["gauge", "winter", "variant"]).err.mean().unstack()
        print(w.round(1).to_string())
    if OUT.exists():
        d = pd.read_csv(OUT).dropna(subset=["hs_model"])
        d = d[d.hs_obs > 0]
        d["err"] = (d.hs_model - d.hs_obs).abs()
        d["bias"] = d.hs_model - d.hs_obs
        d["where"] = d.group.where(d.group == "plot", "away")
        cols = ["err", "bias", "rel", "top", "facet_err"]
        print("\nPITS (training winters; depth cm; rel/top = grain agreement share)")
        print(d.groupby(["station", "where", "variant"])[cols].mean().round(3).to_string())
        base = d[d.variant == "fixed_other"].set_index("id")
        for v in VARIANTS[1:]:
            x = d[d.variant == v].set_index("id")
            j = x[["err", "rel", "season0", "where"]].join(base[["err", "rel"]], rsuffix="_b", how="inner")
            for w, g in j.groupby("where"):
                de = g.err - g.err_b
                per = g.assign(de=de).groupby("season0").de.mean()
                print(f"{v} vs fixed_other, {w}: n={len(g)} depth err {de.mean():+.1f} cm (pits better "
                      f"{int((de < -0.5).sum())}, worse {int((de > 0.5).sum())}; winters better {int((per < 0).sum())}/"
                      f"{len(per)}), grain rel {(g.rel - g.rel_b).mean():+.3f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["stations", "check", "pits", "report"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.cmd == "stations":
        stations(a.workers)
    elif a.cmd == "check":
        station_check()
    elif a.cmd == "pits":
        run_pits(a.workers)
    report()
