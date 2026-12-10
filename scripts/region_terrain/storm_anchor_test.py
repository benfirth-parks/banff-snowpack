"""Storm-by-storm station anchor for the regional map's snowfall (exploratory, 2026-12-10; follows anchor_test.py).

A whole-winter anchor (anchor_test.py) barely reacts when one or two storms are missed. Here each day gets its own
snowfall scale: over a 3-day window around the day, the station sensor's new snow (sum of daily depth rises) over the
station check column's new snow, (obs + 2 cm) / (model + 2 cm), clipped 0.5-2.5, and 1 where neither saw 3 cm.
Two passes: the station column is rerun with the first scales and the remaining mismatch multiplies them. Spots
take the scale of their nearest station (storm_station) or the geometric mean over the stations reporting that day
(storm_pooled), on top of the old-winter station factors (anchor_test's fixed_other).

Training winters with station sensors only (2015-16..2017-18, 2021-22, 2022-23); locked and blind winters are not read.
Checks as anchor_test.py: Parks pits with sensor data (plots + away) and leave-one-station-out depth (the held-out
station's own sensor never enters its scales).

Usage: storm_anchor_test.py scales ; storm_anchor_test.py pits ; storm_anchor_test.py loso ; storm_anchor_test.py report
Needs anchor_test.py's station runs (data/raw/region_terrain/anchor_station_runs.pkl).
"""
import argparse
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import region_rules  # noqa: E402
from anchor_test import F, WINTERS, Anchors, hs_at  # noqa: E402
from anchor_test import OUT as BASE_PITS  # noqa: E402
from facet_check import pits  # noqa: E402
from frag_pits import metrics, pit_layers  # noqa: E402
from region_columns import winter_end  # noqa: E402
from snow_rule_loso import NEED  # noqa: E402
from spot_snow_test import near  # noqa: E402
from station_depth_test import ST  # noqa: E402

SCALES = Path("data/raw/region_terrain/storm_scales.pkl")
OUT = Path("data/raw/region_terrain/storm_pits.csv")
LOSO = Path("data/raw/region_terrain/storm_loso.csv")
import os
LO, HI, PAD, MIN_CM = 0.5, 2.5, float(os.environ.get("SA_PAD", 2.0)), float(os.environ.get("SA_MIN", 3.0))
WIN = int(os.environ.get("SA_WIN", 3))


def gains(s: pd.Series) -> pd.Series:
    d = s.diff().clip(lower=0.0)
    return d.where(d > 0.5, 0.0)


def storm_scale(model: pd.Series, obs: pd.Series) -> pd.Series:
    """Daily scale from 3-day windows of new snow; NaN where the sensor has no reading."""
    idx = model.index
    o = obs.reindex(idx)
    go = gains(o).rolling(WIN, center=True, min_periods=2).sum()
    gm = gains(model).rolling(WIN, center=True, min_periods=2).sum()
    s = ((go + PAD) / (gm + PAD)).clip(LO, HI)
    s = s.where((go + gm) >= MIN_CM, 1.0)
    return s.where(o.notna() & o.shift(1).notna())


def station_job(job):
    from carver_at_point import run_point
    k, y, base, scale = job
    lat, lon, elev, *_ = ST[k]
    s = run_point(lat, lon, elev, y, NEED[k] * base, genes=dict(region_rules.ALB), end_date=winter_end(y),
                  psum_scale=scale)
    s.index = s.index.tz_localize(None)
    return k, y, s * 100.0


def water_job(job):
    """Station column at its old-winter factor, (a) from precipitation, (b) in sensor mode (depth from the sensor
    when it rises during snowfall): daily snow water (mm) each way."""
    from carver_at_point import run_point
    k, y, base, obs_cm = job
    lat, lon, elev, *_ = ST[k]
    out = {}
    for mode in ("precip", "sensor"):
        tr = []
        hs = None
        if mode == "sensor":
            o = obs_cm[f"{y}-09-01":f"{y + 1}-07-01"] / 100.0
            o.index = (o.index + pd.Timedelta(hours=18)).tz_localize("UTC")
            hs = o.resample("h").interpolate(limit=48)
        run_point(lat, lon, elev, y, NEED[k] * base, genes=dict(region_rules.ALB), end_date=winter_end(y),
                  hs_obs=hs, trace=tr)
        t = pd.DataFrame(tr, columns=["t", "sensor_m", "precip_mm", "rho", "psum"]).set_index("t")
        t.index = t.index.tz_localize(None)
        w = t.sensor_m.diff().clip(lower=0).fillna(0) * t.rho if mode == "sensor" else t.precip_mm.diff().clip(lower=0).fillna(0)
        out[mode] = w.resample("D").sum()
    return k, y, out["precip"], out["sensor"]


def storm_ratio(wf: pd.Series, ws: pd.Series, valid: pd.Series) -> pd.Series:
    """Daily scale = sensor snow water / precipitation snow water over a centred window; NaN without sensor data."""
    a = ws.reindex(wf.index).rolling(WIN, center=True, min_periods=1).sum()
    b = wf.rolling(WIN, center=True, min_periods=1).sum()
    r = ((a + PAD) / (b + PAD)).clip(LO, HI).where((a + b) >= MIN_CM, 1.0)
    return r.where(valid.reindex(wf.index).fillna(False).astype(bool))


def scales(workers):
    """Per station-winter daily scales -> SCALES, with an in-sample sanity check at the station itself."""
    an = Anchors()
    sw = [(k, y) for k in NEED for y in WINTERS if an.full(k, y) is not None]
    with ProcessPoolExecutor(workers) as ex:
        water = list(ex.map(water_job, [(k, y, an.other(k, y), an.obs[k]) for k, y in sw]))
    out = {}
    for k, y, wf, ws in water:
        o = an.obs[k].reindex(wf.index)
        valid = o.notna() & o.shift(1).notna() & o.shift(-1).notna()
        out[(k, y)] = storm_ratio(wf, ws, valid)
    with ProcessPoolExecutor(workers) as ex:
        res = list(ex.map(station_job, [(k, y, an.other(k, y), out[(k, y)].fillna(1.0)) for k, y in sw]))
    check = []
    for k, y, m2 in res:
        o = an.o(k, f"{y}-12-01", f"{y + 1}-03-31")
        m1 = pd.Series({t: hs_at(an, k, y, an.other(k, y), t)[0] for t in o.index})
        check.append({"err_fixed": (m1 - o).abs().mean(), "err_storm": (m2.reindex(o.index) - o).abs().mean()})
    SCALES.write_bytes(pickle.dumps(out))
    print("station's own depth error (in-sample sanity, cm):", pd.DataFrame(check).mean().round(1).to_dict())
    allv = pd.concat(out.values()).dropna()
    print("daily scales: share != 1:", round(float((allv != 1).mean()), 2), "median where != 1:",
          round(float(allv[allv != 1].median()), 2))


def pooled(sc: dict, y: int, skip=None) -> pd.Series:
    cols = [np.log(v) for (k, yy), v in sc.items() if yy == y and k != skip]
    if not cols:
        return pd.Series(dtype=float)
    return np.exp(pd.concat(cols, axis=1).mean(axis=1))


def pit_one(job):
    from carver_at_point import run_point_detail
    p, v, mult, scale = job
    fn, genes = region_rules.setup("casr_valley", p["lat"], p["lon"])
    snap = pd.Timestamp(pd.Timestamp(p["t"]).date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap,
                             boost_fn=lambda la, lo, z, ez: fn(la, lo, z, ez) * mult, genes=genes,
                             end_date=winter_end(p["season0"]), psum_scale=scale)
        m = metrics(r["mar1_layers"], pit_layers(p["id"]))
    except Exception as e:  # noqa: BLE001
        return p | {"variant": v, "error": str(e)[:80]}
    return p | {"variant": v, "mult": mult, "hs_model": r.get("mar1_hs_cm")} | m


def run_pits(workers):
    an = Anchors()
    sc = pickle.loads(SCALES.read_bytes())
    jobs = []
    for p in pits():
        y = p["season0"]
        _, k = near(p["lat"], p["lon"])[0]
        if (k, y) not in sc:
            continue
        mult = float(an.other(k, y))
        jobs.append((p, "storm_station", mult, sc[(k, y)].fillna(1.0)))
        jobs.append((p, "storm_pooled", mult, pooled(sc, y).fillna(1.0)))
    print(f"{len(jobs)} pit runs", flush=True)
    with ProcessPoolExecutor(workers) as ex:
        pd.DataFrame(list(ex.map(pit_one, jobs, chunksize=2))).to_csv(OUT, index=False)


def loso(workers):
    """Held-out station: rule from its nearest other station x that station's (or the others' pooled) storm scales."""
    an = Anchors()
    sc = pickle.loads(SCALES.read_bytes())
    jobs, meta = [], []
    for k in NEED:
        lat, lon, z, *_ = ST[k]
        b_rule = region_rules.casr_transfer(1.0, exclude=k, wet_only=True, cap=1.5)(lat, lon, z, 0.0)
        kn = next(kk for _, kk in near(lat, lon) if kk != k)
        for y in WINTERS:
            if (k, y) not in sc or (kn, y) not in sc:
                continue
            base = float(b_rule / NEED[k] * an.other(kn, y))
            for v, s in {"storm_station": sc[(kn, y)], "storm_pooled": pooled(sc, y, skip=k)}.items():
                jobs.append((k, y, base, s.fillna(1.0)))
                meta.append(v)
    with ProcessPoolExecutor(workers) as ex:
        res = list(ex.map(station_job, jobs))
    rows = []
    for v, (k, y, m) in zip(meta, res):
        o = an.o(k, f"{y}-12-01", f"{y + 1}-03-31").resample("7D").mean().dropna()
        for t, ov in o.items():
            rows.append({"station": k, "winter": y, "t": t, "variant": v, "hs_obs": ov,
                         "hs_model": float(m.get(t.normalize(), np.nan))})
    pd.DataFrame(rows).to_csv(LOSO, index=False)


def report():
    pd.set_option("display.width", 220)
    b = pd.read_csv(BASE_PITS)
    s = pd.read_csv(OUT)
    ids = set(s.id)
    d = pd.concat([b[b.id.isin(ids) & b.variant.isin(["fixed", "fixed_other", "anchor_pooled", "anchor_station"])], s])
    d = d.dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["err"] = (d.hs_model - d.hs_obs).abs()
    d["bias"] = d.hs_model - d.hs_obs
    d["where"] = d.group.where(d.group == "plot", "away")
    print("PITS with station sensor data (depth cm, grain agreement share)")
    print(d.groupby(["where", "variant"])[["err", "bias", "rel", "top", "facet_err"]].mean().round(3).to_string())
    base = d[d.variant == "fixed_other"].set_index("id")
    for v in ["storm_station", "storm_pooled", "anchor_pooled"]:
        x = d[d.variant == v].set_index("id")
        j = x[["err", "rel", "season0", "where"]].join(base[["err", "rel"]], rsuffix="_b", how="inner")
        for w, g in j.groupby("where"):
            de = g.err - g.err_b
            per = g.assign(de=de).groupby("season0").de.mean()
            print(f"{v} vs fixed_other, {w}: n={len(g)} depth {de.mean():+.1f} cm (pits better {int((de < -0.5).sum())},"
                  f" worse {int((de > 0.5).sum())}; winters better {int((per < 0).sum())}/{len(per)}), grain rel "
                  f"{(g.rel - g.rel_b).mean():+.3f}")
    a = pd.read_csv("data/raw/region_terrain/anchor_loso.csv")
    lz = pd.concat([a[a.variant.isin(["fixed", "fixed_other", "anchor_pooled"])], pd.read_csv(LOSO)])
    lz["err"] = (lz.hs_model - lz.hs_obs).abs()
    lz["bias"] = lz.hs_model - lz.hs_obs
    keep = lz[lz.variant == "storm_pooled"][["station", "winter"]].drop_duplicates()
    lz = lz.merge(keep)
    print("\nLEAVE-ONE-STATION-OUT depth (weekly Dec-Mar, cm)")
    print(lz.groupby(["station", "variant"]).err.mean().round(1).unstack().to_string())
    print(lz.groupby("variant")[["err", "bias"]].mean().round(1).to_string())
    g = lz.groupby(["station", "winter", "variant"]).err.mean().unstack()
    print({v: f"{int((g[v] < g['fixed_other']).sum())} of {len(g)}" for v in g.columns if v != "fixed_other"})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["scales", "pits", "loso", "report"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    {"scales": scales, "pits": run_pits, "loso": loso}.get(a.cmd, lambda w: report())(a.workers)
