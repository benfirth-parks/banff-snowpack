"""Snowfall from this winter's station depth so far (exploratory, 2026-12-06).

For a spot on day t, the nearest station's ERA5 snowfall boost is fitted only on that station's own depth sensor
from 1 November up to the day before t, in the same winter (what a forecaster would have). Station runs at
factors F are cached once per station-winter; the boost is the parabola minimum of the depth error over F.
Fallbacks: fewer than 20 sensor days -> the station's mean full-winter boost from OTHER winters ("other winters"),
no other winters -> one shared boost. Spot boost then follows the combined rule (+0.14 per 100 m above the station,
slower faceting on open slopes). Compared at Parks field pits with:
  - "all winters": the station's boost fitted over all station winters (incl. this one; spot_combined_rule.py),
  - "other winters": the station's boost from other winters only (fair, no live data),
  - "this winter so far": live.
"""
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from facet_check import pits  # noqa: E402
from snow_rule_loso import NEED  # noqa: E402
from spot_combined_rule import SLOW, tree_share  # noqa: E402
from spot_snow_test import near  # noqa: E402
from station_depth_test import ST, observed  # noqa: E402

F = [0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0, 2.3]
CACHE = Path("data/raw/region_terrain/live_boost_station_runs.pkl")
MIN_DAYS = 20


def station_run(job):
    from carver_at_point import run_point
    k, y, f = job
    lat, lon, elev, *_ = ST[k]
    s = run_point(lat, lon, elev, y, f)
    s.index = s.index.tz_localize(None)
    return k, y, f, s


def best_factor(runs: dict, o: pd.Series) -> float | None:
    if len(o) < MIN_DAYS:
        return None
    err = np.array([(runs[f].reindex(o.index) - o).abs().mean() for f in F])
    i = int(np.nanargmin(err))
    if 0 < i < len(F) - 1:  # parabola through the three points around the minimum
        x, e = np.array(F[i - 1:i + 2]), err[i - 1:i + 2]
        a, b, _ = np.polyfit(x, e, 2)
        if a > 0:
            return float(np.clip(-b / (2 * a), x[0], x[2]))
    return float(F[i])


def main():
    obs = observed()
    ps = list(pits())
    winters = sorted({p["season0"] for p in ps})
    need = [(k, y) for k in NEED for y in winters if len(obs[k][f"{y}-11-01":f"{y + 1}-04-30"]) >= MIN_DAYS]
    runs = pickle.loads(CACHE.read_bytes()) if CACHE.exists() else {}
    todo = [(k, y, f) for k, y in need for f in F if (k, y, f) not in runs]
    print(f"{len(need)} station-winters with sensor data, {len(todo)} station runs to do", flush=True)
    with ProcessPoolExecutor(4) as ex:
        for k, y, f, s in ex.map(station_run, todo):
            runs[(k, y, f)] = s
    CACHE.write_bytes(pickle.dumps(runs))
    per = {(k, y): {f: runs[(k, y, f)] for f in F} for k, y in need}
    full = {(k, y): best_factor(per[(k, y)], obs[k][f"{y}-11-01":f"{y + 1}-04-30"]) for k, y in need}
    print(pd.Series(full).round(2).unstack().to_string(), flush=True)
    shared = float(np.mean([v for v in full.values() if v]))

    def other(k, y):
        v = [b for (kk, yy), b in full.items() if kk == k and yy != y and b]
        return float(np.mean(v)) if v else shared

    jobs = []
    for p in ps:
        _, k = near(p["lat"], p["lon"])[0]
        y, t = p["season0"], p["t"]
        live = None
        if (k, y) in per:
            live = best_factor(per[(k, y)], obs[k][f"{y}-11-01":t - pd.Timedelta(days=1)])
        base = {"all winters": NEED[k], "other winters": other(k, y),
                "this winter so far": live if live is not None else other(k, y)}
        up = 0.14 * max(p["elev"] - ST[k][2], 0.0) / 100.0
        for name, b in base.items():
            jobs.append((p, name, b + up, live is not None, k))
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(pit_run, jobs)))
    d = d.dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["depth_err"] = (d.hs_model - d.hs_obs).abs()
    d["depth_bias"] = d.hs_model - d.hs_obs
    d["facet_err"] = (d.facet_model / d.hs_model.clip(lower=1) - d.facet_obs / d.hs_obs).abs()
    d["where"] = d.group.where(d.group == "plot", "away")
    d.to_csv("data/raw/region_terrain/live_boost.csv", index=False)
    pd.set_option("display.width", 200)
    print(d.groupby(["where", "rule"])[["boost", "depth_bias", "depth_err", "facet_err"]].mean().round(2).to_string())
    print(d.groupby(["where", "live", "rule"])[["depth_bias", "depth_err"]].agg(["mean", "count"]).round(1).to_string())


def pit_run(job):
    from carver_at_point import run_point_detail
    p, name, boost, live, k = job
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=lambda *a: boost,
                         genes=SLOW if tree_share(p["lat"], p["lon"]) < 0.5 else None)
    return p | {"rule": name, "boost": boost, "live": live, "station": k, "hs_model": r.get("mar1_hs_cm"),
                "facet_model": r.get("mar1_facet_cm")}


if __name__ == "__main__":
    main()
