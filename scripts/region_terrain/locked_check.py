"""ONE-TIME check of the regional set-up on the locked test winters 2023-24, 2024-25, 2025-26 (owner approved
2026-12-05 "Ok, let's do all this" and 2026-12-07 "Yes, move ahead"). Run once; nothing is tuned on the results.
The 2026-27 blind winter is not touched.

Parts (``locked_check.py pits|stations|columns|s2|signal|report``):
  pits     Parks field pits of the locked winters: snow depth and facet share for
           shared (one ERA5 boost 1.3, standard faceting), nearest (nearest station's boost), combined (+0.14/100 m
           above the station, slower faceting on open slopes) and combined_v2 (+ 5 mm albedo refresh, the map's setting).
  stations snow depth at flat spots on the 5 Parks stations (their boosts were fitted on training winters) and at
           7 Avalanche Canada stations never used for fitting (Burstall, Mud Lake, Kicking Horse, Big Bend, Coleman,
           Boulder Creek, East End of Rundle), same settings.
  columns  combined and combined_v2 at the 192 region columns below 2200 m, springs 2024 and 2025 (melt-out).
  s2       Sentinel-2 melt-out at those columns, springs 2024 and 2025 (check only, ADR-122).
  signal   the persistent-slab signal (ADR-206) and the instability number at locked-winter pits >= 2200 m with
           stability tests.
Avalanche Canada's forecast archive has no Banff-Yoho-Kootenay bulletins after 2022-23, so no bulletin check.
Outputs: data/raw/region_terrain/locked_*.csv
"""
import glob
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import facet_check  # noqa: E402
from spot_combined_rule import SLOW, snow_rule, tree_share  # noqa: E402
from region_columns import winter_end  # noqa: E402
from station_depth_test import ST, qc_daily  # noqa: E402

LOCKED = (2023, 2024, 2025)
OUT = Path("data/raw/region_terrain")
ALB = {"col_albedo_refresh_mm": 5.0}
VARIANTS = ("shared", "nearest", "combined", "combined_v2")
AVCAN = {"burstall": (50.758183, -115.36667, 2300), "mud_lake": (50.794167, -115.30714, 1900),
         "kicking_horse": (51.31514, -116.87847, 1844), "big_bend": (52.178288, -117.073326, 2125),
         "coleman": (52.096912, -116.92602, 2170), "boulder_creek": (51.363525, -116.52637, 1280),
         "ee_rundle": (51.07323, -115.40978, 1700)}
PARKS = ("bow_summit", "simpson_lower", "sunshine_village_ab_env", "bosworth_lower", "stanley_lower")


def setup(variant: str, lat: float, lon: float):
    """(boost function, genes) for one variant at one place."""
    if variant == "shared":
        return (lambda la, lo, z, ez: 1.3), None
    if variant == "nearest":
        return snow_rule("nearest station"), None
    open_ = tree_share(lat, lon) < 0.5
    g = dict(SLOW) if open_ else {}
    if variant == "combined_v2":
        g |= ALB
    return snow_rule("station + height above it"), (g or None)


# ------------------------------------------------------------------ pits
def pit_one(job):
    from carver_at_point import run_point_detail
    p, v = job
    fn, genes = setup(v, p["lat"], p["lon"])
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=fn, genes=genes,
                             end_date=winter_end(p["season0"]))
    except Exception as e:  # noqa: BLE001
        return p | {"variant": v, "error": str(e)[:80]}
    return p | {"variant": v, "hs_model": r.get("mar1_hs_cm"), "facet_model": r.get("mar1_facet_cm")}


def pits():
    facet_check.SEASONS = {f"{y}-{y + 1}" for y in LOCKED}
    ps = facet_check.pits()
    done = pd.read_csv(OUT / "locked_pits.csv") if (OUT / "locked_pits.csv").exists() else None
    if done is not None and "error" in done:  # resume: redo only the runs that failed (2025-26 before the end-date fix)
        bad = set(done[done.error.notna()].id)
        keep = done[~done.id.isin(bad)]
        ps = [p for p in ps if p["id"] in bad]
    else:
        keep = None
    print(len(ps), "locked-winter pits", flush=True)
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(pit_one, [(p, v) for p in ps for v in VARIANTS])))
    if keep is not None:
        d = pd.concat([keep.drop(columns=["error"]), d], ignore_index=True)
    d.to_csv(OUT / "locked_pits.csv", index=False)


# ------------------------------------------------------------------ stations
def avcan_daily(key: str) -> pd.Series:
    rows = []
    for f in sorted(glob.glob(f"data/raw/avcan_locked/{key}/*.json")):
        for r in json.loads(Path(f).read_bytes()):
            rows.append((r["measurementDateTime"], r.get("snowHeight")))
    if not rows:
        return pd.Series(dtype=float)
    d = pd.DataFrame(rows, columns=["t", "hs"])
    t = pd.to_datetime(d.t, utc=True).dt.tz_localize(None)
    return qc_daily(t, pd.to_numeric(d.hs, errors="coerce") / 100) * 100  # cm


def parks_daily(key: str) -> pd.Series:
    import io
    frames = []
    for f in sorted(glob.glob(f"archive/fts360/{key}/*.csv.gz")):
        try:
            d = pd.read_csv(io.BytesIO(gzip.open(f).read()), low_memory=False)
        except Exception:  # noqa: BLE001
            continue
        col = next((c for c in ("HS", "SDcm", "SD") if c in d.columns), None)
        if col is None or d.empty:
            continue
        frames.append(pd.DataFrame({"t": pd.to_datetime(d["Date"], utc=True).dt.tz_localize(None),
                                    "hs": pd.to_numeric(d[col], errors="coerce") / 100}))
    if not frames:
        return pd.Series(dtype=float)
    a = pd.concat(frames)
    return qc_daily(a.t, a.hs) * 100


def station_one(job):
    from carver_at_point import run_point

    from snowagent.baseline.assemble import era5_cell_series
    from snowagent.contracts import TerrainUnit
    from snowagent.terrain.units import site_unit
    key, (lat, lon, z), y, v = job
    fn, genes = setup(v, lat, lon)
    _, ez = era5_cell_series(lat, lon, pd.date_range("2016-01-01", periods=2, freq="h", tz="UTC"),
                             Path("data/interim/era5"))
    u = site_unit(f"st-{key}", "region", "flat-open-v1", lat, lon, z)
    try:
        hs = run_point(lat, lon, z, y, fn(lat, lon, z, ez), unit=TerrainUnit(**json.loads(u.model_dump_json())),
                       genes=genes, end_date=winter_end(y))
    except Exception as e:  # noqa: BLE001
        return [{"station": key, "winter": y, "variant": v, "error": str(e)[:80]}]
    d = (hs * 100).resample("D").mean()
    d.index = d.index.tz_localize(None)
    return [{"station": key, "winter": y, "variant": v, "date": str(k.date()), "model": round(float(x), 1)}
            for k, x in d.items() if k.month in (12, 1, 2, 3, 4)]


def stations():
    pts = {k: AVCAN[k] for k in AVCAN} | {k: ST[k][:3] for k in PARKS}
    jobs = [(k, p, y, v) for k, p in pts.items() for y in LOCKED for v in ("shared", "nearest", "combined_v2")]
    with ProcessPoolExecutor(4) as ex:
        rows = [r for rs in ex.map(station_one, jobs) for r in rs]
    m = pd.DataFrame(rows)
    obs = []
    for k in pts:
        s = avcan_daily(k) if k in AVCAN else parks_daily(k)
        obs += [{"station": k, "date": str(t.date()), "obs": round(float(x), 1)} for t, x in s.items()]
    m = m.merge(pd.DataFrame(obs), on=["station", "date"], how="left")
    m["kind"] = np.where(m.station.isin(PARKS), "Parks (boost fitted)", "Avalanche Canada (independent)")
    m.to_csv(OUT / "locked_stations.csv", index=False)


# ------------------------------------------------------------------ columns + Sentinel-2
def col_one(job):
    import region_columns as rc
    c, y, v = job
    out = Path(f"data/raw/region_terrain/locked_columns/{v}")
    out.mkdir(parents=True, exist_ok=True)
    return rc.one((c, y, str(out), v, False, False))


def columns():
    cols = [c for c in json.loads(Path("scripts/region_terrain/region_columns.json").read_text())
            if c["z_band"] in ("1600-1900", "1900-2200")]
    jobs = [(c, y, v) for c in cols for y in (2023, 2024) for v in ("combined", "combined_v2")]
    with ProcessPoolExecutor(4) as ex:
        list(ex.map(col_one, jobs))


def s2_all():
    sys.path.insert(0, str(Path(__file__).parent.parent / "site_terrain"))
    from aspect_meltout import s2
    cols = [c for c in json.loads(Path("scripts/region_terrain/region_columns.json").read_text())
            if c["z_band"] in ("1600-1900", "1900-2200")]

    def one(job):
        c, y = job
        try:
            r = s2(c["lat"], c["lon"], y)
        except Exception as e:  # noqa: BLE001
            r = {"error": str(e)[:80]}
        return {"id": c["id"], "spring": y, **r}
    with ThreadPoolExecutor(8) as ex:
        pd.DataFrame(list(ex.map(one, [(c, y) for c in cols for y in (2024, 2025)]))).to_csv(
            OUT / "locked_s2.csv", index=False)


# ------------------------------------------------------------------ persistent-slab signal at high pits
def signal():
    import inst_pits as ip
    rows = ip.pit_rows(LOCKED)
    print(len(rows), "locked high pits with tests", flush=True)
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(ip.one, rows)))
    from snowagent.web import ps_signal
    d["signal"] = [ps_signal.score({k: r[k] for k in ("pwl_cm", "slab_cm", "dry_spell_d")})
                   if pd.notna(r.get("pwl_cm")) else np.nan for r in d.to_dict("records")]
    d.to_csv(OUT / "locked_signal.csv", index=False)


if __name__ == "__main__":
    {"pits": pits, "stations": stations, "columns": columns, "s2": s2_all, "signal": signal}[sys.argv[1]]()
