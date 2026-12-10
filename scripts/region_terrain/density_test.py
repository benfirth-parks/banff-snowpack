"""New-snow density for the regional map in cold storms (exploratory, 2026-12-10).

On 8-9 Dec 2026 the station sensors rose 13-17 cm from 4-6 mm of forecast water (about 30-40 kg m-3), while the main
model makes new snow at 80 + 4 (T + 10) + 4 x wind kg m-3 (about 100-130 at -7 degC in a breeze). Variants (existing
genes, no code change):
  base   the main model's line
  w0     no wind term (model 10 m wind overstates wind at sheltered sensors and slopes)
  t8w2   colder = lighter (temperature 8 per degC), half the wind term
  hed    Hedstrom and Pomeroy (1998), temperature only (proc_sw_newsnow = hedstrom)

Lighter new snow makes deeper snow for the same water, so each variant's station boosts are refitted (best scale per
station-winter by depth error; a winter is judged with the mean of its OTHER winters' fits, as a live winter would be).
Training winters with sensors only (2015-16..2017-18, 2021-22, 2022-23); locked and blind winters are not read.

Checks: station depth Dec-Mar with other-winter boosts (all days, and the 7 days after each storm), daily depth rises
on storm days (model vs sensor), and the Parks pits (frag_pits metrics), with the map's rule casr_valley scaled by the
variant's refit at the nearest station.

Usage: density_test.py stations ; density_test.py pits ; density_test.py report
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
from anchor_test import WINTERS  # noqa: E402
from facet_check import pits  # noqa: E402
from frag_pits import metrics, pit_layers  # noqa: E402
from region_columns import winter_end  # noqa: E402
from snow_rule_loso import NEED  # noqa: E402
from spot_snow_test import near  # noqa: E402
from station_depth_test import ST, observed  # noqa: E402

VARIANTS = {"base": {}, "w0": {"new_snow_density_wind_coeff": 0.0},
            "t8w2": {"new_snow_density_temp_coeff": 8.0, "new_snow_density_wind_coeff": 2.0},
            "hed": {"proc_sw_newsnow": "hedstrom"}}
F = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.25, 1.45]
SW = [(k, y) for k in NEED for y in (2015, 2016, 2017, 2021, 2022)]
RUNS = Path("data/raw/region_terrain/density_station_runs.pkl")
OUT = Path("data/raw/region_terrain/density_pits.csv")


def genes(v):
    return dict(region_rules.ALB) | VARIANTS[v]


def station_run(job):
    from carver_at_point import run_point
    v, k, y, f = job
    lat, lon, elev, *_ = ST[k]
    s = run_point(lat, lon, elev, y, NEED[k] * f, genes=genes(v), end_date=winter_end(y))
    s.index = s.index.tz_localize(None)
    return v, k, y, f, s * 100.0


def stations(workers):
    runs = pickle.loads(RUNS.read_bytes()) if RUNS.exists() else {}
    todo = [(v, k, y, f) for v in VARIANTS for k, y in SW for f in F if (v, k, y, f) not in runs]
    print(f"{len(todo)} station runs", flush=True)
    with ProcessPoolExecutor(workers) as ex:
        for v, k, y, f, s in ex.map(station_run, todo, chunksize=2):
            runs[(v, k, y, f)] = s
    RUNS.write_bytes(pickle.dumps(runs))


class Fit:
    def __init__(self):
        self.runs = pickle.loads(RUNS.read_bytes())
        obs = observed()
        self.obs = {k: obs[k] * 100.0 for k in NEED}
        self.cache = {}

    def o(self, k, y, a="11-01", b="04-30"):
        s = self.obs[k]
        return s[(s.index >= pd.Timestamp(f"{y}-{a}")) & (s.index <= pd.Timestamp(f"{y + 1}-{b}"))].dropna()

    def series(self, v, k, y, f):
        vals = pd.DataFrame({g: self.runs[(v, k, y, g)] for g in F})
        return vals.apply(lambda r: np.interp(np.clip(f, F[0], F[-1]), F, r.values), axis=1)

    def best(self, v, k, y):
        if (v, k, y) not in self.cache:
            o = self.o(k, y)
            err = [(self.runs[(v, k, y, g)].reindex(o.index) - o).abs().mean() for g in F]
            fine = np.arange(F[0], F[-1] + 1e-9, 0.02)
            e = np.interp(fine, F, err)
            self.cache[(v, k, y)] = float(fine[int(np.argmin(e))])
        return self.cache[(v, k, y)]

    def other(self, v, k, y):
        return float(np.mean([self.best(v, k, yy) for kk, yy in SW if kk == k and yy != y]))

    def mean_fit(self, v, k):
        return float(np.mean([self.best(v, k, yy) for kk, yy in SW if kk == k]))


def station_report(fit: Fit):
    rows = []
    for v in VARIANTS:
        for k, y in SW:
            o = fit.o(k, y, "12-01", "03-31")
            m = fit.series(v, k, y, fit.other(v, k, y)).reindex(o.index)
            rise_o, rise_m = o.diff(), m.diff()
            storm = rise_o > 3.0  # sensor days rising more than 3 cm
            after = pd.Series(False, index=o.index)
            for t in o.index[storm.to_numpy()]:
                after |= (o.index > t) & (o.index <= t + pd.Timedelta(days=7))
            rows.append({"variant": v, "station": k, "winter": y, "fit": fit.best(v, k, y),
                         "err": (m - o).abs().mean(), "err_after_storms": (m - o)[after].abs().mean(),
                         "rise_obs": rise_o[storm].sum(), "rise_model": rise_m[storm].sum(),
                         "settle_obs": rise_o[after & (rise_o < 0)].sum(), "settle_model": rise_m[after & (rise_m < 0)].sum()})
    d = pd.DataFrame(rows)
    print("STATIONS (other-winter boosts, Dec-Mar, cm; rise/settle = summed daily change on/after sensor storm days)")
    g = d.groupby("variant")
    print(pd.DataFrame({"refit_scale": g.fit.mean(), "err": g.err.mean(), "err_after_storms": g.err_after_storms.mean(),
                        "storm_rise_model/obs": g.rise_model.sum() / g.rise_obs.sum(),
                        "settle_model/obs": g.settle_model.sum() / g.settle_obs.sum()}).round(3).to_string())
    b = d[d.variant == "base"].set_index(["station", "winter"]).err
    for v in VARIANTS:
        if v != "base":
            x = d[d.variant == v].set_index(["station", "winter"]).err
            print(f"{v}: station-winters better than base {int((x < b - 0.2).sum())}, worse {int((x > b + 0.2).sum())} of {len(b)}")
    return d


def pit_one(job):
    from carver_at_point import run_point_detail
    p, v, mult = job
    fn, g0 = region_rules.setup("casr_valley", p["lat"], p["lon"])
    g = dict(g0 or {}) | VARIANTS[v]
    snap = pd.Timestamp(pd.Timestamp(p["t"]).date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap,
                             boost_fn=lambda la, lo, z, ez: fn(la, lo, z, ez) * mult, genes=g,
                             end_date=winter_end(p["season0"]))
        m = metrics(r["mar1_layers"], pit_layers(p["id"]))
    except Exception as e:  # noqa: BLE001
        return p | {"variant": v, "error": str(e)[:80]}
    return p | {"variant": v, "mult": mult, "hs_model": r.get("mar1_hs_cm")} | m


def run_pits(workers):
    fit = Fit()
    jobs = []
    for p in pits():
        if p["season0"] not in WINTERS:
            continue
        _, k = near(p["lat"], p["lon"])[0]
        for v in VARIANTS:  # each variant's own station fit relative to base's (base keeps the map's boosts)
            jobs.append((p, v, float(fit.mean_fit(v, k) / fit.mean_fit("base", k))))
    print(f"{len(jobs)} pit runs", flush=True)
    with ProcessPoolExecutor(workers) as ex:
        pd.DataFrame(list(ex.map(pit_one, jobs, chunksize=2))).to_csv(OUT, index=False)


def report():
    pd.set_option("display.width", 220)
    station_report(Fit())
    if not OUT.exists():
        return
    d = pd.read_csv(OUT).dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["err"] = (d.hs_model - d.hs_obs).abs()
    d["bias"] = d.hs_model - d.hs_obs
    d["where"] = d.group.where(d.group == "plot", "away")
    print("\nPITS (training winters; depth cm; grain agreement share)")
    print(d.groupby(["where", "variant"])[["mult", "err", "bias", "rel", "top", "df_fc", "fc_x", "facet_err"]].mean()
          .round(3).to_string())
    base = d[d.variant == "base"].set_index("id")
    for v in VARIANTS:
        if v == "base":
            continue
        x = d[d.variant == v].set_index("id")
        j = x[["err", "rel", "top", "season0", "where"]].join(base[["err", "rel", "top"]], rsuffix="_b", how="inner")
        for w, g in j.groupby("where"):
            dr = g.rel - g.rel_b
            per = g.assign(dr=dr).groupby("season0").dr.mean()
            print(f"{v} vs base, {w}: n={len(g)} depth {(g.err - g.err_b).mean():+.1f} cm, grain rel {dr.mean():+.3f} "
                  f"(pits better {int((dr > 0.005).sum())}, worse {int((dr < -0.005).sum())}; winters better "
                  f"{int((per > 0).sum())}/{len(per)}), top {(g.top - g.top_b).mean():+.3f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["stations", "pits", "report"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    {"stations": stations, "pits": run_pits}.get(a.cmd, lambda w: report())(a.workers)
