"""Snowfall at a spot from nearby stations' snow-depth sensors (exploratory, 2026-12-05).

Each station's matching ERA5 snowfall boost (from its own depth sensor, station_depth_test.py) is spread to a pit:
- height rule: 1.42 + 0.14 per 100 m above the ERA5 square (no station),
- nearest station: the closest station's boost,
- height rule + station correction: height rule plus the distance-weighted leftover (station boost minus the
  height rule at that station) of the two nearest stations within 40 km.
Judged on Parks field pits away from the plots (and plot pits), ERA5 temperatures.
"""
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from facet_check import pits  # noqa: E402
from snow_rule_loso import DZ, NEED  # noqa: E402
from station_depth_test import ST  # noqa: E402

A, B = 1.42, 0.14


def km(a, b, c, d):
    return math.hypot((a - c) * 111.2, (b - d) * 111.2 * math.cos(math.radians(a)))


def near(lat, lon):
    return sorted((km(lat, lon, ST[k][0], ST[k][1]), k) for k in NEED)


def rule(name):
    def f(lat, lon, z, ez):
        h = A + B * (z - ez) / 100.0
        if name == "height rule":
            return h
        nn = near(lat, lon)
        if name == "nearest station":
            return NEED[nn[0][1]]
        w = [(1 / max(d, 2) ** 2, NEED[k] - (A + B * DZ[k] / 100.0)) for d, k in nn[:2] if d <= 40]
        return h + (sum(a * r for a, r in w) / sum(a for a, _ in w) if w else 0.0)
    return f


RULES = ["height rule", "nearest station", "height rule + station correction"]


def one(job):
    from carver_at_point import run_point_detail
    p, name = job
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=rule(name))
    return p | {"rule": name, "hs_model": r.get("mar1_hs_cm"), "facet_model": r.get("mar1_facet_cm"),
                "boost": r.get("boost"), "near_km": near(p["lat"], p["lon"])[0][0]}


def main():
    ps = list(pits())
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(one, [(p, v) for p in ps for v in RULES])))
    d = d.dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["depth_err"] = (d.hs_model - d.hs_obs).abs()
    d["depth_bias"] = d.hs_model - d.hs_obs
    d["where"] = d.group.where(d.group == "plot", "away")
    d["dist"] = pd.cut(d.near_km, [0, 10, 25, 1000], labels=["<10 km", "10-25 km", ">25 km"])
    d.to_csv("data/raw/region_terrain/spot_snow_test.csv", index=False)
    pd.set_option("display.width", 200)
    print(d.groupby(["where", "rule"])[["boost", "depth_bias", "depth_err"]].mean().round(2).to_string())
    print(d.groupby(["where", "rule"]).id.count().to_string())
    a = d[d["where"] == "away"]
    print(a.groupby(["dist", "rule"], observed=True)[["depth_bias", "depth_err"]].agg(["mean", "count"]).round(1).to_string())


if __name__ == "__main__":
    main()
