"""Snowfall guide for the map's north end: Bow Summit (70 km away) or the Big Bend sensor (3 km from Parker Ridge)?
(exploratory, 2026-12-22; training winters only, never the locked or blind winters).

Parker Ridge study-plot pits in the winters the Big Bend depth sensor covers (2019-20..2022-23), the plot run as a
regional spot from ERA5 alone with three snowfall guides:

  bow       the map's rule today (combined_v4: Bow Summit's boost x wetness + height above Bow)
  bb_fixed  Big Bend's own boost: the flat-spot boost that matches its sensor x 1.3 (the main model's Big Bend to
            plot depth factor, ADR-181), fitted on the OTHER winters (leave one winter out)
  bb_half   bb_fixed re-matched half-way to this winter's Big Bend sensor x 1.3 so far (1 Nov to the day before the
            pit), as the live map re-matches its stations each day (ADR-242)

Usage: north_end_test.py [--workers 2]   Output: data/raw/region_terrain/north_end_test.csv
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from region_columns import winter_end  # noqa: E402

PARKER = (52.1916, -117.10982, 2010.0)
BB = (52.178288, -117.073326, 2125.0)
SCALE = 1.3  # Big Bend sensor -> Parker plot depth (site_main_model.json sensor_scale_park, ADR-181)
WINTERS = (2019, 2020, 2021, 2022)
GRID = [round(float(v), 2) for v in np.arange(0.5, 1.81, 0.05)]
OUT = Path("data/raw/region_terrain/north_end_test.csv")


def sensor() -> pd.Series:
    """Big Bend daily depth (cm, QC ok), scaled to plot depth."""
    from snowagent.ingest.fts360 import load_station
    d = load_station("big_bend")
    d = d[d["hs_m_qc"] == "ok"]
    s = pd.Series(d["hs_m"].to_numpy(float) * 100, index=pd.DatetimeIndex(d["time_utc"]).tz_convert(None))
    return s.resample("D").median().dropna() * SCALE


def pits() -> list[dict]:
    out = []
    for line in open("data/interim/obs/observed_profiles.jsonl"):
        r = json.loads(line)
        if r.get("site_key") != "parker_ridge" or r.get("duplicate_of") or not r.get("hs_cm") or not r.get("obs_time_utc"):
            continue
        t = pd.Timestamp(r["obs_time_utc"])
        y = t.year - (t.month < 9)
        if y in WINTERS and t.month in (11, 12, 1, 2, 3, 4):
            out.append({"id": r["profile_id"], "t": t, "season0": y, "hs_obs": float(r["hs_cm"])})
    return out


def bb_run(job):
    from carver_at_point import run_point

    from snowagent.contracts import TerrainUnit
    from snowagent.terrain.units import site_unit
    y, b = job
    u = site_unit("st-big-bend", "region", "flat-open-v1", *BB)
    hs = run_point(*BB, y, b, unit=TerrainUnit(**json.loads(u.model_dump_json())), end_date=winter_end(y),
                   genes={"col_albedo_refresh_mm": 5.0})
    d = (hs * 100).resample("D").mean()
    d.index = d.index.tz_localize(None)
    return y, b, d


def plot_run(job):
    import region_rules
    from carver_at_point import run_point_detail
    p, guide, boost = job
    fn, genes = region_rules.setup("casr_valley", *PARKER[:2])
    if boost is not None:
        def fn(la, lo, z, ez, b=boost):  # Big Bend's boost + 0.14 per 100 m above Big Bend
            return b + 0.14 * max(z - BB[2], 0.0) / 100.0
    snap = p["t"].floor("D") + pd.Timedelta(hours=18)
    r = run_point_detail(*PARKER[:2], p["season0"], snap=snap, boost_fn=fn, genes=genes,
                         end_date=winter_end(p["season0"]))
    return p | {"guide": guide, "boost": r.get("boost"), "hs_model": r.get("mar1_hs_cm")}


def fit(series: dict, obs: pd.Series, y: int, a: str, b: str) -> float | None:
    o = obs[a:b]
    if len(o) < 20:
        return None
    errs = {f: float((s.reindex(o.index) - o).abs().mean()) for (yy, f), s in series.items() if yy == y}
    return min(errs, key=errs.get)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    obs = sensor()
    ps = pits()
    print(len(ps), "Parker pits", {y: sum(p["season0"] == y for p in ps) for y in WINTERS}, flush=True)
    with ProcessPoolExecutor(a.workers) as ex:
        series = {(y, b): d for y, b, d in ex.map(bb_run, [(y, b) for y in WINTERS for b in GRID])}
    whole = {y: fit(series, obs, y, f"{y}-11-01", f"{y + 1}-04-30") for y in WINTERS}
    print("Big Bend boost matching sensor x1.3, whole winter:", whole, flush=True)
    jobs = []
    for p in ps:
        others = [whole[y] for y in WINTERS if y != p["season0"] and whole[y] is not None]
        fixed = float(np.mean(others))
        so_far = fit(series, obs, p["season0"], f"{p['season0']}-11-01", str((p["t"] - pd.Timedelta(days=1)).date()))
        half = float(0.5 * so_far + 0.5 * fixed) if so_far is not None else fixed
        jobs += [(p, "bow", None), (p, "bb_fixed", fixed), (p, "bb_half", half)]
    with ProcessPoolExecutor(a.workers) as ex:
        d = pd.DataFrame(list(ex.map(plot_run, jobs)))
    d.to_csv(OUT, index=False)
    d["bias"] = d.hs_model - d.hs_obs
    d["err"] = d.bias.abs()
    print(d.groupby("guide")[["boost", "bias", "err"]].mean().round(1))
    print(d.groupby(["season0", "guide"]).err.mean().round(1).unstack())


if __name__ == "__main__":
    main()
