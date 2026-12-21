"""Station-anchored snowfall for the regional map (exploratory, 2026-12-10).

Why: this winter the map's daily spots (RDPS forecast weather x an interim RDPS factor) run 9-23 cm short of all five
Parks snow stations after the 1-2 Dec and 8-9 Dec storms. A fixed weather factor fitted on old winters cannot see that a
new weather source (RDPS) is drier than expected. Anchoring: each day, the station check spots' snowfall scale is fitted
to the stations' own depth sensors over the season so far, and the spots near them get the same correction.

This script asks whether anchoring is safe AWAY from the stations, on training winters only (2015-16..2022-23; locked
2023-26 and blind 2026-27 winters are never read), with the map's rule casr_valley (combined_v4) on ERA5:

  fixed           the map's rule as it is (station boosts fitted on these same winters: flattering)
  fixed_other     station boosts fitted on the OTHER winters only (what a live winter really gets)
  anchor_station  nearest station's scale fitted to its sensor from 1 Nov to the day before (live_boost.py style)
  anchor_pooled   geometric mean of the five stations' season-so-far scales (one correction for the whole region)
  anchor_half     square root of anchor_pooled (half-way, shrunk towards no correction)
  anchor_station_half  square root of anchor_station (each station's own scale, half-way; the live rule tried 2026-12-19)
  anchor_station_recent  as anchor_station_half, but recent days count more in the fit (weight halves every 7 days back;
                  2026-12-21 Sunshine/Bosworth check)
  anchor_station_14d     as anchor_station_half, fitted to the last 14 days only
  e20 / e28       fixed rule with 0.20 / 0.28 per 100 m above the station instead of 0.14 (elevation term)

Anchored scales multiply fixed_other's boosts, so they correct the winter's departure from the old-winter fit. Because
the station runs use the same weather as the spots, an anchored scale also cancels any overall error in the weather
source's amount (the live RDPS problem); a fixed factor does not.

Checks: 193 Parks field pits (facet_check.pits(): plots + away), depth and grain agreement (frag_pits.metrics); and
leave-one-station-out depth at each station (anchors from the other four, rule with that station excluded), daily
1 Dec - 31 Mar, by interpolating station runs over a grid of scales.

Usage: anchor_test.py stations ; anchor_test.py pits ; anchor_test.py report
Output: data/raw/region_terrain/anchor_*.{pkl,csv}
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
from facet_check import pits  # noqa: E402
from frag_pits import metrics, pit_layers  # noqa: E402
from region_columns import winter_end  # noqa: E402
from snow_rule_loso import NEED  # noqa: E402
from spot_snow_test import near  # noqa: E402
from station_depth_test import ST, observed  # noqa: E402

WINTERS = list(range(2015, 2023))  # training winters only
F = [0.5, 0.65, 0.8, 0.9, 1.0, 1.1, 1.25, 1.45, 1.7, 2.0]  # scales on each station's fixed boost
MIN_DAYS = 20
RUNS = Path("data/raw/region_terrain/anchor_station_runs.pkl")
OUT = Path("data/raw/region_terrain/anchor_pits.csv")
LOSO = Path("data/raw/region_terrain/anchor_loso.csv")
VARIANTS = ["fixed", "fixed_other", "anchor_station", "anchor_pooled", "anchor_half", "anchor_station_half",
            "anchor_station_recent", "anchor_station_14d", "e20", "e28"]
HALF_LIFE_D = 7.0


def station_run(job):
    from carver_at_point import run_point
    k, y, f = job
    lat, lon, elev, *_ = ST[k]
    s = run_point(lat, lon, elev, y, NEED[k] * f, genes=dict(region_rules.ALB), end_date=winter_end(y))
    s.index = s.index.tz_localize(None)
    return k, y, f, s * 100.0  # cm


def stations(workers):
    runs = pickle.loads(RUNS.read_bytes()) if RUNS.exists() else {}
    todo = [(k, y, f) for k in NEED for y in WINTERS for f in F if (k, y, f) not in runs]
    print(f"{len(todo)} station runs", flush=True)
    with ProcessPoolExecutor(workers) as ex:
        for k, y, f, s in ex.map(station_run, todo):
            runs[(k, y, f)] = s
    RUNS.write_bytes(pickle.dumps(runs))


class Anchors:
    """Season-so-far scale per station (best of F by depth error, parabola refined), cached by (station, day)."""

    def __init__(self):
        self.runs = pickle.loads(RUNS.read_bytes())
        obs = observed()
        self.obs = {k: obs[k] * 100.0 for k in NEED}  # daily mean depth, m -> cm
        self._full = {}

    def o(self, k, a, b):
        s = self.obs[k]
        s = s[(s.index >= pd.Timestamp(a)) & (s.index <= pd.Timestamp(b))]
        return s.dropna()

    def best(self, k, y, upto=None, half_life=None, days=None):
        o = self.o(k, f"{y}-11-01", upto or f"{y + 1}-04-30")
        o = o[o > 0] if len(o[o > 0]) >= MIN_DAYS else o
        if len(o) < MIN_DAYS or (k, y, F[0]) not in self.runs:
            return None
        if days is not None:  # fit to the last `days` sensor days only
            o = o[o.index > o.index[-1] - pd.Timedelta(days=days)]
        w = np.ones(len(o)) if half_life is None else \
            0.5 ** ((o.index[-1] - o.index) / pd.Timedelta(days=1) / half_life).to_numpy(dtype=float)

        def werr(f):
            e = (self.runs[(k, y, f)].reindex(o.index) - o).abs().to_numpy(dtype=float)
            ok = ~np.isnan(e)
            return float(np.sum(e[ok] * w[ok]) / np.sum(w[ok])) if ok.any() else np.nan
        err = np.array([werr(f) for f in F])
        if np.all(np.isnan(err)):
            return None
        i = int(np.nanargmin(err))
        if 0 < i < len(F) - 1:
            x, e = np.array(F[i - 1:i + 2]), err[i - 1:i + 2]
            a, b, _ = np.polyfit(x, e, 2)
            if a > 0:
                return float(np.clip(-b / (2 * a), x[0], x[2]))
        return float(F[i])

    def full(self, k, y):
        if (k, y) not in self._full:
            self._full[(k, y)] = self.best(k, y)
        return self._full[(k, y)]

    def other(self, k, y):
        v = [self.full(k, yy) for yy in WINTERS if yy != y and self.full(k, yy)]
        return float(np.mean(v)) if v else 1.0

    def live(self, k, y, t, half_life=None, days=None):
        """Scale relative to the old-winter fit, from 1 Nov to the day before t (None: too few sensor days)."""
        b = self.best(k, y, t - pd.Timedelta(days=1), half_life, days)
        return None if b is None else b / self.other(k, y)

    def pooled(self, y, t, skip=None):
        v = [self.live(k, y, t) for k in NEED if k != skip]
        v = [x for x in v if x]
        return float(np.exp(np.mean(np.log(v)))) if v else None


def pit_jobs(an: Anchors):
    jobs = []
    for p in pits():
        y, t = p["season0"], pd.Timestamp(p["t"])
        if y not in WINTERS:
            continue
        _, k = near(p["lat"], p["lon"])[0]
        oth = an.other(k, y)  # relative to NEED
        live_k = an.live(k, y, t)
        live_r = an.live(k, y, t, half_life=HALF_LIFE_D)
        live_14 = an.live(k, y, t, days=14)
        pool = an.pooled(y, t)
        mult = {"fixed": 1.0, "fixed_other": oth,
                "anchor_station": oth * (live_k if live_k else 1.0),
                "anchor_pooled": oth * (pool if pool else 1.0),
                "anchor_half": oth * (float(np.sqrt(pool)) if pool else 1.0),
                "anchor_station_half": oth * (float(np.sqrt(live_k)) if live_k else 1.0),
                "anchor_station_recent": oth * (float(np.sqrt(live_r)) if live_r else 1.0),
                "anchor_station_14d": oth * (float(np.sqrt(live_14)) if live_14 else 1.0),
                "e20": 1.0, "e28": 1.0}
        for v in VARIANTS:
            extra = {"e20": 0.06, "e28": 0.14}.get(v, 0.0)
            jobs.append((p, v, k, mult[v], extra, live_k is not None, pool))
    return jobs


def pit_one(job):
    from carver_at_point import run_point_detail
    p, v, k, mult, extra, has_live, pool = job
    fn, genes = region_rules.setup("casr_valley", p["lat"], p["lon"])
    st_z = ST[k][2]

    def boost(la, lo, z, ez):
        return fn(la, lo, z, ez) * mult + extra * max(z - st_z, 0.0) / 100.0

    snap = pd.Timestamp(pd.Timestamp(p["t"]).date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=boost, genes=genes,
                             end_date=winter_end(p["season0"]))
        m = metrics(r["mar1_layers"], pit_layers(p["id"]))
    except Exception as e:  # noqa: BLE001
        return p | {"variant": v, "error": str(e)[:80]}
    return p | {"variant": v, "station": k, "mult": round(mult, 3), "pool": pool, "has_live": has_live,
                "boost": r.get("boost"), "hs_model": r.get("mar1_hs_cm")} | m


def run_pits(workers, only=None):
    an = Anchors()
    jobs = [j for j in pit_jobs(an) if only is None or j[1] in only]
    print(f"{len(jobs)} pit runs", flush=True)
    with ProcessPoolExecutor(workers) as ex:
        d = pd.DataFrame(list(ex.map(pit_one, jobs, chunksize=2)))
    if only and OUT.exists():
        old = pd.read_csv(OUT)
        d = pd.concat([old[~old.variant.isin(only)], d], ignore_index=True)
    d.to_csv(OUT, index=False)


def hs_at(an, k, y, f, t):
    """Station k's modelled depth on day t at scale f (relative to NEED), interpolated over the run grid."""
    fc = float(np.clip(f, F[0], F[-1]))
    vals = [float(an.runs[(k, y, g)].get(t, np.nan)) for g in F]
    return float(np.interp(fc, F, vals)), fc != f


def loso():
    """Each station held out: the rule from its nearest other station (with wetness), x anchors from the others."""
    an = Anchors()
    rows = []
    for k in NEED:
        lat, lon, z, *_ = ST[k]
        rule = region_rules.casr_transfer(1.0, exclude=k, wet_only=True, cap=1.5)
        b_rule = rule(lat, lon, z, 0.0)
        kn = next(kk for _, kk in near(lat, lon) if kk != k)
        for y in WINTERS:
            o = an.o(k, f"{y}-12-01", f"{y + 1}-03-31")
            if len(o) < MIN_DAYS or (k, y, F[0]) not in an.runs:
                continue
            base = b_rule / NEED[k] * an.other(kn, y)  # nearest other station's old-winter fit carried over
            for t, ov in o.resample("7D").mean().dropna().items():
                t = t.normalize()
                ln = an.live(kn, y, t)
                lr = an.live(kn, y, t, half_life=HALF_LIFE_D)
                l14 = an.live(kn, y, t, days=14)
                pl = an.pooled(y, t, skip=k)
                for v, f in {"fixed": b_rule / NEED[k], "fixed_other": base,
                             "anchor_station": base * (ln or 1.0), "anchor_pooled": base * (pl or 1.0),
                             "anchor_half": base * (np.sqrt(pl) if pl else 1.0),
                             "anchor_station_half": base * (np.sqrt(ln) if ln else 1.0),
                             "anchor_station_recent": base * (np.sqrt(lr) if lr else 1.0),
                             "anchor_station_14d": base * (np.sqrt(l14) if l14 else 1.0)}.items():
                    h, clipped = hs_at(an, k, y, f, t)
                    rows.append({"station": k, "winter": y, "t": t, "variant": v, "scale": f, "clipped": clipped,
                                 "hs_obs": ov, "hs_model": h})
    d = pd.DataFrame(rows)
    d.to_csv(LOSO, index=False)
    return d


def report():
    pd.set_option("display.width", 220)
    d = pd.read_csv(OUT).dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["err"] = (d.hs_model - d.hs_obs).abs()
    d["bias"] = d.hs_model - d.hs_obs
    d["where"] = d.group.where(d.group == "plot", "away")
    cols = ["err", "bias", "rel", "top", "facet_err"]
    print("PITS (training winters, depth cm; rel/top = grain agreement share)")
    print(d.groupby(["where", "variant"])[cols].mean().round(3).to_string())
    print(d.groupby(["group", "variant"])[["err", "bias"]].mean().round(1).unstack(0).to_string())
    d["band"] = pd.cut(d.elev, [0, 2000, 2250, 2500, 3500])
    print(d[d["where"] == "away"].groupby(["band", "variant"], observed=True)["bias"].mean().round(1).unstack().to_string())
    base = d[d.variant == "fixed_other"].set_index("id")
    for v in VARIANTS:
        if v == "fixed_other":
            continue
        x = d[d.variant == v].set_index("id")
        j = x[["err", "rel", "season0", "where"]].join(base[["err", "rel"]], rsuffix="_b", how="inner")
        for w, g in j.groupby("where"):
            de = g.err - g.err_b
            per = g.assign(de=de).groupby("season0").de.mean()
            print(f"{v} vs fixed_other, {w}: n={len(g)} depth err {de.mean():+.1f} cm (pits better "
                  f"{int((de < -0.5).sum())}, worse {int((de > 0.5).sum())}; winters better {int((per < 0).sum())}/"
                  f"{len(per)}), grain rel {(g.rel - g.rel_b).mean():+.3f}")
    if LOSO.exists():
        s = pd.read_csv(LOSO)
        s["err"] = (s.hs_model - s.hs_obs).abs()
        s["bias"] = s.hs_model - s.hs_obs
        print("\nLEAVE-ONE-STATION-OUT depth (weekly, Dec-Mar, cm)")
        print(s.groupby(["station", "variant"])["err"].mean().round(1).unstack().to_string())
        print(s.groupby("variant")[["err", "bias"]].mean().round(1).to_string())
        print("winters better than fixed_other:",
              {v: int((s[s.variant == v].groupby(["station", "winter"]).err.mean()
                       < s[s.variant == "fixed_other"].groupby(["station", "winter"]).err.mean()).sum())
               for v in ["anchor_station", "anchor_pooled", "anchor_half", "anchor_station_half",
                         "anchor_station_recent", "anchor_station_14d", "fixed"]},
              "of", s[s.variant == "fixed"].groupby(["station", "winter"]).ngroups)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["stations", "pits", "loso", "report"])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--only", default=None, help="comma list of pit variants to (re)run")
    a = ap.parse_args()
    if a.cmd == "stations":
        stations(a.workers)
    elif a.cmd == "pits":
        run_pits(a.workers, a.only.split(",") if a.only else None)
    elif a.cmd == "loso":
        loso()
    report() if a.cmd != "stations" else None
