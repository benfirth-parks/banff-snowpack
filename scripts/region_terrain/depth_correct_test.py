"""Daily depth correction of the regional map from nearby depth sensors (exploratory, 2026-12-23; list item 24).

The live map re-matches each station's season snowfall to its depth sensor and uses half of the change (ADR-242).
What is left at a station on a given day is a depth gap. This script asks whether carrying that leftover gap to the
spots near the station brings the map closer to Parks pits, on training winters only (2015-16..2022-23; locked 2023-26
and the blind 2026-27 winter are never read). The test card with the candidates and pass marks was written first:
/mnt/project-files/lab/analysis/map-depth-sensor-correction-2026-12-23/test-card.md

Baseline = anchor_test's anchor_station_half. Leftover ratio at station k on the day before the pit = sensor depth /
station run at the live rule's scale, limited to 0.5-2.0, skipped when either is under 10 cm.
  near_full / near_half   nearest station's ratio, full / square root
  idw_half                stations weighted exp(-km / 25), 0.3 weight on "no correction", square root
  pool_half               geometric mean of all stations, square root
Applied as "stretch" (all layers by the same share) or "top" (difference added or removed at the surface).

Usage: anchor_test.py stations (first) ; depth_correct_test.py pits ; depth_correct_test.py report
Output: data/raw/region_terrain/depth_correct_{pits.pkl,pits.csv,loso.csv}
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
from anchor_test import MIN_DAYS, WINTERS, Anchors, F, hs_at  # noqa: E402
from facet_check import pits  # noqa: E402
from frag_pits import at, cls, metrics, pit_layers  # noqa: E402
from region_columns import winter_end  # noqa: E402
from snow_rule_loso import NEED  # noqa: E402
from spot_snow_test import km, near  # noqa: E402
from station_depth_test import ST  # noqa: E402

RAW = Path("data/raw/region_terrain/depth_correct_pits.pkl")
OUT = Path("data/raw/region_terrain/depth_correct_pits.csv")
LOSO = Path("data/raw/region_terrain/depth_correct_loso.csv")
L_KM, W0, LO, HI, MIN_CM = 25.0, 0.3, 0.5, 2.0, 10.0
CANDS = [("near_full", "stretch"), ("near_half", "stretch"), ("idw_half", "stretch"), ("pool_half", "stretch"),
         ("near_half", "top"), ("idw_half", "top")]


def live_scale(an: Anchors, k: str, y: int, t: pd.Timestamp) -> float:
    lv = an.live(k, y, t)
    return an.other(k, y) * (float(np.sqrt(lv)) if lv else 1.0)


def leftover(an: Anchors, k: str, y: int, t: pd.Timestamp, scale: float | None = None) -> float | None:
    """Sensor / model depth at station k on the day before t, under the live rule (or a given scale)."""
    if (k, y, F[0]) not in an.runs:
        return None
    d = t.normalize() - pd.Timedelta(days=1)
    o = an.obs[k].get(d, np.nan)
    m, _ = hs_at(an, k, y, live_scale(an, k, y, t) if scale is None else scale, d)
    if not (np.isfinite(o) and np.isfinite(m)) or o < MIN_CM or m < MIN_CM:
        return None
    return float(np.clip(o / m, LO, HI))


def ratios(left: dict[str, float], dist: dict[str, float]) -> dict[str, float]:
    """Candidate depth ratios for a place, from the stations' leftover ratios and their distances (km)."""
    out = {"near_full": 1.0, "near_half": 1.0, "idw_half": 1.0, "pool_half": 1.0}
    if not left:
        return out
    kn = min(dist, key=dist.get)
    if kn in left:
        out["near_full"] = left[kn]
        out["near_half"] = float(np.sqrt(left[kn]))
    w = {k: float(np.exp(-dist[k] / L_KM)) for k in left}
    out["idw_half"] = float(np.exp(0.5 * sum(w[k] * np.log(left[k]) for k in left) / (sum(w.values()) + W0)))
    out["pool_half"] = float(np.exp(0.5 * np.mean([np.log(v) for v in left.values()])))
    return out


def apply(layers: list, r: float, how: str) -> list:
    """layers: [(thickness cm, class)] bottom to top."""
    if not layers or r == 1.0:
        return list(layers)
    if how == "stretch":
        return [(th * r, c, *rest) for th, c, *rest in layers]
    diff = sum(x[0] for x in layers) * (r - 1.0)
    out = [list(x) for x in layers]
    if diff >= 0:
        out[-1][0] += diff
    else:
        while out and diff < 0:
            cut = min(out[-1][0], -diff)
            out[-1][0] -= cut
            diff += cut
            if out[-1][0] <= 1e-9:
                out.pop()
    return [tuple(x) for x in out]


def same_depth(model: list, pit: list) -> float:
    """Share of the pack, in 1 cm steps below the surface over the shallower of the two, where the class agrees."""
    mz = np.cumsum([0.0] + [m[0] for m in model])
    mlay = [(mz[i], mz[i + 1], cls(model[i][1])) for i in range(len(model))]
    hm, hp = float(mz[-1]), max(t for _, t, _ in pit)
    ok = []
    for dd in np.arange(0.5, max(hm, hp), 1.0):
        a = at(mlay, hm - dd) if dd < hm else "none"
        b = at(pit, hp - dd) if dd < hp else "none"
        if a and b:
            ok.append(a == b)
    return float(np.mean(ok)) if ok else np.nan


def pit_one(job):
    from carver_at_point import run_point_detail
    p, k, mult = job
    fn, genes = region_rules.setup("casr_valley", p["lat"], p["lon"])
    snap = pd.Timestamp(pd.Timestamp(p["t"]).date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, genes=genes,
                             boost_fn=lambda la, lo, z, ez: fn(la, lo, z, ez) * mult,
                             end_date=winter_end(p["season0"]))
    except Exception as e:  # noqa: BLE001
        return p | {"error": str(e)[:80]}
    return p | {"station": k, "mult": mult, "layers": [tuple(x) for x in r["mar1_layers"]]}


def run_pits(workers):
    an = Anchors()
    jobs = []
    for p in pits():
        if p["season0"] in WINTERS:
            _, k = near(p["lat"], p["lon"])[0]
            jobs.append((p, k, live_scale(an, k, p["season0"], pd.Timestamp(p["t"]))))
    print(f"{len(jobs)} pit runs", flush=True)
    with ProcessPoolExecutor(workers) as ex:
        rows = list(ex.map(pit_one, jobs, chunksize=2))
    RAW.write_bytes(pickle.dumps(rows))


def score_pits():
    an = Anchors()
    rows = []
    for p in pickle.loads(RAW.read_bytes()):
        if "layers" not in p or not p["layers"]:
            continue
        y, t = p["season0"], pd.Timestamp(p["t"])
        pl = pit_layers(p["id"])
        dist = {k: km(p["lat"], p["lon"], ST[k][0], ST[k][1]) for k in NEED}
        left = {k: v for k in NEED if (v := leftover(an, k, y, t)) is not None}
        rr = ratios(left, dist)
        base = {kk: v for kk, v in p.items() if kk != "layers"} | {"near_km": min(dist.values()), "n_st": len(left)}
        for name, how in [("live", "stretch")] + CANDS:
            r = rr.get(name, 1.0)
            ly = apply(p["layers"], r, how)
            hs = sum(x[0] for x in ly)
            m = metrics([(x[0], x[1]) for x in ly], pl) if hs >= 5 else {}
            rows.append(base | {"variant": name if name == "live" else f"{name}/{how}", "ratio": r, "hs_model": hs,
                                "rel": m.get("rel"), "same_depth": same_depth(ly, pl) if hs >= 5 else np.nan})
    d = pd.DataFrame(rows)
    d.to_csv(OUT, index=False)
    return d


def loso():
    """Each station held out: live-rule baseline from its nearest other station (anchor_test.loso), then the other
    stations' leftover ratios applied to its depth. Weekly, Dec-Mar."""
    an = Anchors()
    rows = []
    for k in NEED:
        lat, lon, z, *_ = ST[k]
        b_rule = region_rules.casr_transfer(1.0, exclude=k, wet_only=True, cap=1.5)(lat, lon, z, 0.0)
        dist = {kk: km(lat, lon, ST[kk][0], ST[kk][1]) for kk in NEED if kk != k}
        kn = min(dist, key=dist.get)
        for y in WINTERS:
            o = an.o(k, f"{y}-12-01", f"{y + 1}-03-31")
            if len(o) < MIN_DAYS or (k, y, F[0]) not in an.runs:
                continue
            for t, ov in o.resample("7D").mean().dropna().items():
                t = t.normalize()
                ln = an.live(kn, y, t)
                f = b_rule / NEED[k] * an.other(kn, y) * (np.sqrt(ln) if ln else 1.0)
                h, _ = hs_at(an, k, y, f, t)
                left = {kk: v for kk in dist if (v := leftover(an, kk, y, t)) is not None}
                rr = ratios(left, dist)
                rows.append({"station": k, "winter": y, "t": t, "variant": "live", "hs_obs": ov, "hs_model": h})
                for name, r in rr.items():
                    rows.append({"station": k, "winter": y, "t": t, "variant": name, "hs_obs": ov, "hs_model": h * r})
    d = pd.DataFrame(rows)
    d.to_csv(LOSO, index=False)
    return d


def boot(j: pd.DataFrame, col: str, n=4000, seed=7) -> tuple[float, float]:
    """90% range of the mean difference, winters resampled."""
    rng = np.random.default_rng(seed)
    g = [x[col].to_numpy() for _, x in j.groupby("season0")]
    m = [np.concatenate([g[i] for i in rng.integers(0, len(g), len(g))]).mean() for _ in range(n)]
    return float(np.percentile(m, 5)), float(np.percentile(m, 95))


def report():
    pd.set_option("display.width", 220)
    d = score_pits()
    d = d[d.hs_obs > 0].copy()
    d["err"] = (d.hs_model - d.hs_obs).abs()
    d["bias"] = d.hs_model - d.hs_obs
    d["where"] = d.group.where(d.group == "plot", "away")
    print(d.groupby("where").id.nunique().to_dict(), "pits; with a station ratio:",
          d[(d.variant == "live") & (d.n_st > 0)].groupby("where").id.nunique().to_dict())
    print(d.groupby(["where", "variant"])[["err", "bias", "rel", "same_depth", "ratio"]].mean().round(3).to_string())
    base = d[d.variant == "live"].set_index("id")
    for v in [f"{a}/{b}" for a, b in CANDS]:
        x = d[d.variant == v].set_index("id")
        j = x[["err", "rel", "same_depth", "season0", "where", "near_km"]].join(
            base[["err", "rel", "same_depth"]], rsuffix="_b", how="inner")
        j["de"], j["dr"], j["ds"] = j.err - j.err_b, j.rel - j.rel_b, j.same_depth - j.same_depth_b
        for w, g in j.groupby("where"):
            per = g.groupby("season0").de.mean()
            lo, hi = boot(g, "de")
            print(f"{v:18s} {w:5s} n={len(g)} depth miss {g.de.mean():+.2f} cm [{lo:+.2f}..{hi:+.2f}] winters better "
                  f"{int((per < 0).sum())}/{len(per)}; pits better {int((g.de < -0.5).sum())} worse "
                  f"{int((g.de > 0.5).sum())}; share-of-depth match {100 * g.dr.mean():+.2f} pt; same-depth match "
                  f"{100 * g.ds.mean():+.2f} pt")
        a = j[j["where"] == "away"]
        for lab, g in [("<15 km", a[a.near_km < 15]), (">=15 km", a[a.near_km >= 15])]:
            if len(g):
                print(f"    away {lab}: n={len(g)} depth miss {g.de.mean():+.2f} cm")
    s = loso()
    s["err"] = (s.hs_model - s.hs_obs).abs()
    s["bias"] = s.hs_model - s.hs_obs
    print("\nSTATION LEFT OUT (weekly, Dec-Mar, cm)")
    print(s.groupby(["station", "variant"]).err.mean().round(1).unstack().to_string())
    print(s.groupby("variant")[["err", "bias"]].mean().round(1).to_string())
    b = s[s.variant == "live"].groupby(["station", "winter"]).err.mean()
    print("station-winters better than live:", {v: int((s[s.variant == v].groupby(["station", "winter"]).err.mean() < b).sum())
                                                 for v in ["near_full", "near_half", "idw_half", "pool_half"]}, "of", len(b))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["pits", "report"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.cmd == "pits":
        run_pits(a.workers)
    report()
