"""Regional map: north-end overshoot and valley floors, training winters only (exploratory, 2026-12-22).

Test card: lab/analysis/region-north-valley-2026-12-22/test-card.md (project files), written before any score.

Control casr_valley (the map's combined_v4, ADR-209/210). Reference casr_wet (no valley cut). Candidates:
  bb_sensor   N1: Big Bend (FTS360, 2125 m) as a sixth anchor station; its boost matches its own sensor on the other
              winters (leave-one-winter-out inside 2018-19..2022-23; all five for winters outside them)
  bb_pit      N2: as bb_sensor, fitted to 1.3 x the sensor (ADR-181: Parker plot pits read 1.3 x this sensor)
  valley_all  V1: valley cut (0.20/100 m below 1800 m) at every distance from the station (no 40 km gate)
  valley_wet  V2: valley cut at every distance, only where CaSR says the spot is no wetter than its station

Checks: GHCN-Daily snow depth (ghcn_check.sites(), Dec-Mar, Emerald Lake left out), the Big Bend sensor, Parker Ridge
plot pits (training winters), Parks field pits (facet_check.pits(), only the pits whose boost a variant changes are
rerun). No locked or 2026-27 data.

Usage: north_valley_test.py bigbend | ghcn | parker | pits | report
Output: data/raw/region_terrain/nv_*.csv
"""
import argparse
import glob
import gzip
import io
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import region_rules as rr  # noqa: E402
from region_columns import winter_end  # noqa: E402
from snow_rule_loso import NEED  # noqa: E402
from spot_snow_test import km, near  # noqa: E402
from station_depth_test import ST  # noqa: E402

OUT = Path("data/raw/region_terrain")
BB = (52.178288, -117.073326, 2125.0)
BB_WINTERS = (2018, 2019, 2020, 2021, 2022)
BB_GRID = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.45]
PIT_SCALE = 1.3
PARKER = (52.1916, -117.10982, 2010.0)
SKIP_GHCN = {"CAN0117R00G"}  # Emerald Lake: near-empty record (ADR-209)
CONTROL, REF = "casr_valley", "casr_wet"
VARIANTS = [CONTROL, REF, "bb_sensor", "bb_pit", "valley_all", "valley_wet"]


# ------------------------------------------------------------------------------------------------ rules
def _cut(z: float) -> float:
    return rr.VALLEY_PER_100M * max(rr.VALLEY_Z0 - z, 0.0) / 100.0


def valley_all(lat, lon, z, ez):
    return max(rr.RULES["casr_wet"](lat, lon, z, ez) - _cut(z), rr.MIN_BOOST)


def valley_wet(lat, lon, z, ez):
    from precip_clim import casr_ratio
    _, k = near(lat, lon)[0]
    q = casr_ratio(lat, lon) / casr_ratio(ST[k][0], ST[k][1])
    cut = _cut(z) if q <= 1.0 else 0.0
    return max(rr.RULES["casr_wet"](lat, lon, z, ez) - cut, rr.MIN_BOOST)


def bb_fit(target: str) -> dict:
    """Big Bend boost per held-out winter (key None = fitted on all five), from the bigbend grid runs."""
    d = pd.read_csv(OUT / "nv_bigbend.csv")
    col = "mae_pit" if target == "pit" else "mae"
    out = {}
    for y in list(BB_WINTERS) + [None]:
        g = d[d.winter != y].groupby("boost")[col].mean()
        out[y] = float(g.idxmin())
    return out


def bb_rule(target: str, season: int):
    fit = bb_fit(target)
    b_bb = fit.get(season, fit[None]) if season in BB_WINTERS else fit[None]

    def f(lat, lon, z, ez):
        from precip_clim import casr_ratio
        d_bb = km(lat, lon, BB[0], BB[1])
        d_st, _ = near(lat, lon)[0]
        if d_bb >= d_st:
            return rr.RULES["casr_valley"](lat, lon, z, ez)
        q = min(max(casr_ratio(lat, lon) / casr_ratio(BB[0], BB[1]), 1.0), rr.WET_CAP)
        b = b_bb * q + 0.14 * max(z - BB[2], 0.0) / 100.0
        return max(b - rr.valley_cut(z, d_bb), rr.MIN_BOOST)
    return f


def boost_fn(variant: str, season: int):
    if variant == "bb_sensor":
        return bb_rule("sensor", season)
    if variant == "bb_pit":
        return bb_rule("pit", season)
    if variant == "valley_all":
        return valley_all
    if variant == "valley_wet":
        return valley_wet
    return rr.RULES[variant]


def genes_at(lat, lon):
    return rr.genes_v2(lat, lon)


# ------------------------------------------------------------------------------------------------ helpers
def era5_z(lat, lon):
    from snowagent.baseline.assemble import era5_cell_series
    _, ez = era5_cell_series(lat, lon, pd.date_range("2016-01-01", periods=2, freq="h", tz="UTC"),
                             Path("data/interim/era5"))
    return ez


def flat_run(job):
    """Daily depth (cm) at a flat open spot for one winter and one boost."""
    from carver_at_point import run_point

    from snowagent.contracts import TerrainUnit
    from snowagent.terrain.units import site_unit
    key, lat, lon, z, y, b, genes = job
    u = site_unit(f"nv-{key}", "region", "flat-open-v1", lat, lon, z)
    try:
        hs = run_point(lat, lon, z, y, b, unit=TerrainUnit(**json.loads(u.model_dump_json())), genes=genes,
                       end_date=winter_end(y))
    except Exception as e:  # noqa: BLE001
        return job, None, str(e)[:80]
    d = (hs * 100).resample("D").mean()
    d.index = d.index.tz_localize(None)
    return job, d, None


def bb_observed() -> pd.Series:
    frames = []
    for f in sorted(glob.glob("archive/fts360/big_bend/*.csv.gz")):
        try:
            d = pd.read_csv(io.BytesIO(gzip.open(f).read()), low_memory=False)
        except Exception:  # noqa: BLE001
            continue
        col = next((c for c in ("SD", "SDcm", "HS") if c in d.columns), None)
        if col is None or d.empty:
            continue
        frames.append(pd.DataFrame({"t": pd.to_datetime(d["Date"], utc=True).dt.tz_localize(None),
                                    "hs": pd.to_numeric(d[col], errors="coerce")}))
    f = pd.concat(frames).dropna()
    s = pd.Series(f.hs.values, index=f.t).sort_index()
    s = s[(s > -5) & (s < 400)]
    s = s[~s.index.duplicated()]
    med = s.rolling("24h", center=True, min_periods=6).median()
    s = s[(s - med).abs() <= 30]
    d = s.resample("D")
    return d.median()[d.count() >= 12]


# ------------------------------------------------------------------------------------------------ parts
def bigbend():
    obs = bb_observed()
    lat, lon, z = BB
    jobs = [("big_bend", lat, lon, z, y, b, dict(rr.ALB)) for y in BB_WINTERS for b in BB_GRID]
    rows = []
    with ProcessPoolExecutor(4) as ex:
        for job, d, err in ex.map(flat_run, jobs):
            if d is None:
                print("fail", job[4], job[5], err, flush=True)
                continue
            y, b = job[4], job[5]
            o = obs[f"{y}-12-01":f"{y + 1}-03-31"]
            e = (d.reindex(o.index) - o).dropna()
            ep = (d.reindex(o.index) - PIT_SCALE * o).dropna()
            rows.append({"winter": y, "boost": b, "obs": o.mean(), "days": len(e), "bias": e.mean(),
                         "mae": e.abs().mean(), "mae_pit": ep.abs().mean()})
    r = pd.DataFrame(rows)
    r.to_csv(OUT / "nv_bigbend.csv", index=False)
    print(r.pivot(index="winter", columns="boost", values="bias").round(1).to_string())
    print("fit sensor", bb_fit("sensor"), "fit pit-scale", bb_fit("pit"))
    # Big Bend scored with each variant's rule (held out by winter)
    rows = []
    for v in VARIANTS:
        for y in BB_WINTERS:
            b = boost_fn(v, y)(lat, lon, z, era5_z(lat, lon))
            g = r[r.winter == y].sort_values("boost")
            rows.append({"variant": v, "winter": y, "boost": b,
                         "mae": float(np.interp(b, g.boost, g.mae)), "bias": float(np.interp(b, g.boost, g.bias))})
    s = pd.DataFrame(rows)
    s.to_csv(OUT / "nv_bigbend_variants.csv", index=False)
    print(s.groupby("variant")[["boost", "bias", "mae"]].mean().round(2).to_string())


def ghcn():
    import ghcn_check as gc
    S = {k: v for k, v in gc.sites().items() if k not in SKIP_GHCN}
    jobs, keys = {}, []
    for k, s in S.items():
        ez = era5_z(s["lat"], s["lon"])
        g = genes_at(s["lat"], s["lon"])
        for y in s["winters"]:
            for v in VARIANTS:
                b = round(boost_fn(v, y)(s["lat"], s["lon"], s["elev"], ez), 3)
                jk = (k, s["lat"], s["lon"], s["elev"], y, b, json.dumps(g, sort_keys=True))
                jobs[jk] = None
                keys.append((k, y, v, b, jk))
    print(len(S), "sites,", len(jobs), "distinct runs", flush=True)
    res = {}
    with ProcessPoolExecutor(4) as ex:
        for job, d, err in ex.map(flat_run, [(a, b, c, dd, y, bb, json.loads(gg)) for a, b, c, dd, y, bb, gg in jobs]):
            jk = job[:6] + (json.dumps(job[6], sort_keys=True),)
            res[jk] = d
            if d is None:
                print("fail", job[0], job[4], err, flush=True)
    rows = []
    for k, y, v, b, jk in keys:
        d = res.get(jk)
        if d is None:
            continue
        o = S[k]["obs"]
        o = o[(o.index >= f"{y}-12-01") & (o.index < f"{y + 1}-04-01")]
        m = d.reindex(o.index.normalize())
        e = (m.values - o.values)
        e = e[np.isfinite(e)]
        if len(e):
            rows.append({"site": k, "name": S[k]["name"], "elev": S[k]["elev"], "lat": S[k]["lat"],
                         "station_km": round(near(S[k]["lat"], S[k]["lon"])[0][0], 1), "winter": y, "variant": v,
                         "boost": b, "days": len(e), "obs": float(o.mean()), "bias": float(e.mean()),
                         "mae": float(np.abs(e).mean())})
    pd.DataFrame(rows).to_csv(OUT / "nv_ghcn.csv", index=False)


def _parker_pits():
    p = pd.read_csv("/mnt/project-files/lab/plans/wider-region-2026-12-05/north-end-2026-12-07/parker_pits.csv")
    p = p.drop_duplicates("id")[["id", "t", "season0", "hs_obs"]]
    p["t"] = pd.to_datetime(p.t, utc=True)
    return p[p.season0 <= 2022].to_dict("records")


def parker_one(job):
    from carver_at_point import run_point_detail
    p, v = job
    lat, lon, _ = PARKER
    snap = p["t"].floor("D") + pd.Timedelta(hours=18)
    try:
        r = run_point_detail(lat, lon, p["season0"], snap=snap, boost_fn=boost_fn(v, p["season0"]),
                             genes=genes_at(lat, lon), end_date=winter_end(p["season0"]))
    except Exception as e:  # noqa: BLE001
        return p | {"variant": v, "error": str(e)[:80]}
    return p | {"variant": v, "hs_model": r.get("mar1_hs_cm"), "boost": r.get("boost")}


def parker():
    ps = _parker_pits()
    vs = [CONTROL, "bb_sensor", "bb_pit"]
    print(len(ps), "Parker pits", flush=True)
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(parker_one, [(p, v) for p in ps for v in vs])))
    d.to_csv(OUT / "nv_parker.csv", index=False)


def pit_one(job):
    from carver_at_point import run_point_detail
    p, v = job
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=boost_fn(v, p["season0"]),
                             genes=genes_at(p["lat"], p["lon"]), end_date=winter_end(p["season0"]))
    except Exception as e:  # noqa: BLE001
        return {"id": p["id"], "variant": v, "error": str(e)[:80]}
    return {"id": p["id"], "variant": v, "hs_model": r.get("mar1_hs_cm"), "boost": r.get("boost")}


def pits():
    """Parks field pits: rerun only where a variant's boost differs from the control's."""
    import facet_check
    ps = facet_check.pits()
    jobs, info = [], []
    for p in ps:
        z = p.get("elev") or p.get("z") or p.get("elev_m")
        ez = era5_z(p["lat"], p["lon"])
        b0 = rr.RULES[CONTROL](p["lat"], p["lon"], z, ez) if z else None
        for v in VARIANTS[2:]:
            b = boost_fn(v, p["season0"])(p["lat"], p["lon"], z, ez) if z else None
            changed = z is None or abs(b - b0) > 1e-6
            info.append({"id": p["id"], "variant": v, "changed": changed, "boost0": b0, "boost": b})
            if changed:
                jobs.append((p, v))
    print(len(ps), "pits;", len(jobs), "changed pit-runs", pd.DataFrame(info).groupby("variant").changed.sum().to_dict(),
          flush=True)
    rows = []
    if jobs:
        jobs = jobs + [(p, CONTROL) for p in {j[0]["id"]: j[0] for j in jobs}.values()]
        with ProcessPoolExecutor(4) as ex:
            rows = list(ex.map(pit_one, jobs))
    pd.DataFrame(info).to_csv(OUT / "nv_pits_changed.csv", index=False)
    pd.DataFrame(rows).to_csv(OUT / "nv_pits.csv", index=False)


def report():
    pd.set_option("display.width", 220)
    g = pd.read_csv(OUT / "nv_ghcn.csv")
    g["valley"] = g.elev < 1800
    print("GHCN per site (mean over winters, Dec-Mar depth error cm):")
    t = g.groupby(["name", "elev", "station_km", "variant"]).mae.mean().unstack("variant")[VARIANTS]
    print(t.round(1).to_string())
    print("\nbias:")
    print(g.groupby(["name", "variant"]).bias.mean().unstack("variant")[VARIANTS].round(1).to_string())
    for lab, sub in (("valley (< 1800 m)", g[g.valley]), ("mountain", g[~g.valley])):
        print(f"\n{lab}: mean over site-winters", sub.groupby("variant").mae.mean()[VARIANTS].round(1).to_dict())
        print(f"{lab}: mean of site means", sub.groupby(["name", "variant"]).mae.mean().unstack()[VARIANTS].mean()
              .round(1).to_dict())
    if (OUT / "nv_bigbend_variants.csv").exists():
        print("\nBig Bend sensor (held out by winter):")
        print(pd.read_csv(OUT / "nv_bigbend_variants.csv").groupby("variant")[["boost", "bias", "mae"]].mean()
              .round(2).to_string())
    if (OUT / "nv_parker.csv").exists():
        p = pd.read_csv(OUT / "nv_parker.csv").dropna(subset=["hs_model"])
        p["bias"] = p.hs_model - p.hs_obs
        p["err"] = p.bias.abs()
        print("\nParker plot pits:", p.id.nunique())
        print(p.groupby("variant")[["boost", "bias", "err"]].mean().round(2).to_string())
    if (OUT / "nv_pits.csv").exists() and (OUT / "nv_pits.csv").stat().st_size > 5:
        import facet_check
        obs = {p["id"]: p for p in facet_check.pits()}
        d = pd.read_csv(OUT / "nv_pits.csv").dropna(subset=["hs_model"])
        d["hs_obs"] = d.id.map(lambda i: obs[i].get("hs_obs") or obs[i].get("hs_cm"))
        d["err"] = (d.hs_model - d.hs_obs).abs()
        print("\nParks pits whose boost changes (depth error cm):")
        print(d.pivot_table(index="id", columns="variant", values="err").mean().round(1).to_string())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["bigbend", "ghcn", "parker", "pits", "report"])
    a = ap.parse_args()
    {"bigbend": bigbend, "ghcn": ghcn, "parker": parker, "pits": pits, "report": report}[a.cmd]()
