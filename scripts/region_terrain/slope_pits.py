"""Slope snowfall fix (ADR-231, outside audit R7) checked against Parks field pits of the training winters
2015-16..2022-23 (facet_check.pits(): plots and away pits), 2026-12-14. Locked and blind winters are not touched.

Before the fix a sloped spot's snowfall was cut by cos(slope) (snow per slope-parallel area) and the column's depth
then shown as vertical depth. Each pit runs at its 30 m DEM slope and aspect, as a map spot there would, with the map's
snowfall rule (casr_valley = combined_v4):
  cut     the old behaviour
  fix     snowfall per horizontal area (no cut)
  scaled  the cut run's layers and depth divided by cos(slope) (a slope-normal column read vertically; no extra run)
Metrics as frag_pits.py (grain agreement rel/top) plus depth error and bias against the pit's snow depth.

Usage: slope_pits.py run [--workers 4] [--variants cut,fix,cut_a0.5,fix_a0.5] ; slope_pits.py report|pick
Output: data/raw/region_terrain/slope_pits.csv
"""
import argparse
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import region_rules  # noqa: E402
from facet_check import pits  # noqa: E402
from frag_pits import RULE, metrics, pit_layers  # noqa: E402
from region_columns import winter_end  # noqa: E402

OUT = Path("data/raw/region_terrain/slope_pits.csv")


def pit_slope(pid: str) -> float | None:
    import glob
    import json
    h = json.load(open(glob.glob(f"observations/transcriptions/*/{pid}.json")[0])).get("header") or {}
    v = h.get("slope_deg")
    return float(v) if isinstance(v, (int, float)) else None


def wet_rule(alpha: float):
    """The map's rule (casr_valley) with the CaSR wetness exponent ``alpha`` (the map uses 1.0, picked on these pits
    while the slope cut was in)."""
    wet = region_rules.casr_transfer(alpha, wet_only=True, cap=region_rules.WET_CAP)

    def f(lat, lon, z, ez):
        from spot_snow_test import near
        dk, _ = near(lat, lon)[0]
        return max(wet(lat, lon, z, ez) - region_rules.valley_cut(z, dk), region_rules.MIN_BOOST)
    return f


def one(job):
    from carver_at_point import run_point_detail
    p, v = job
    fn, genes = region_rules.setup(RULE, p["lat"], p["lon"])
    if "_a" in v:  # e.g. fix_a0.5: another wetness exponent
        fn = wet_rule(float(v.split("_a")[1]))
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=fn, genes=genes or None,
                             end_date=winter_end(p["season0"]), slope_cut=v.startswith("cut"))
        pl = pit_layers(p["id"])
        rows = [(v, r["mar1_layers"], r.get("mar1_hs_cm"))]
        if v == "cut":  # the scaled variant only for the map's own rule
            k = 1.0 / math.cos(math.radians(r["slope_deg"]))
            rows.append(("scaled", [(t * k, c) for t, c in r["mar1_layers"]], (r.get("mar1_hs_cm") or 0) * k))
    except Exception as e:  # noqa: BLE001
        return [p | {"variant": v, "error": str(e)[:80]}]
    base = p | {"dem_slope": r["slope_deg"], "pit_slope": pit_slope(p["id"])}
    return [base | {"variant": name, "hs_model": hs} | metrics(lay, pl) for name, lay, hs in rows]


def run(workers, variants):
    ps = list(pits())
    with ProcessPoolExecutor(workers) as ex:
        out = [row for rows in ex.map(one, [(p, v) for p in ps for v in variants], chunksize=2) for row in rows]
    d = pd.DataFrame(out)
    if OUT.exists():
        old = pd.read_csv(OUT)
        d = pd.concat([old[~old.variant.isin(set(d.variant))], d], ignore_index=True)
    d.to_csv(OUT, index=False)
    report()


def pick():
    """Leave one winter out: for each winter, the wetness exponent with the lowest depth error on the other winters'
    pits (plots and away together), separately for the cut and the fix; then the held-out winter's error."""
    d = pd.read_csv(OUT).dropna(subset=["rel"])
    d = d[(d.hs_obs > 0) & (d.variant != "scaled")]
    d["err"] = (d.hs_model - d.hs_obs).abs()
    d["where"] = d.group.where(d.group == "plot", "away")
    d["mode"] = d.variant.str.split("_").str[0]
    d["alpha"] = d.variant.str.split("_a").str[1].astype(float).fillna(1.0)
    ids = set.intersection(*[set(g.id) for _, g in d.groupby("variant")])
    d = d[d.id.isin(ids)]
    for mode, g in d.groupby("mode"):
        rows = []
        for w in sorted(g.season0.unique()):
            train = g[g.season0 != w].groupby("alpha").err.mean()
            a = float(train.idxmin())
            test = g[(g.season0 == w) & (g.alpha == a)]
            rows.append(test.assign(picked=a))
        t = pd.concat(rows)
        print(f"{mode}: picked {t.groupby('season0').picked.first().to_dict()}")
        print(f"  held-out depth err: all {t.err.mean():.2f}, away {t[t['where'] == 'away'].err.mean():.2f}, "
              f"plot {t[t['where'] == 'plot'].err.mean():.2f}; bias away "
              f"{(t[t['where'] == 'away'].hs_model - t[t['where'] == 'away'].hs_obs).mean():+.2f}; grain rel "
              f"{t.rel.mean():.3f}, top {t.top.mean():.3f} (n={len(t)})")
    print(d.groupby(["where", "variant"]).err.mean().round(2).unstack(0).to_string())


def report():
    d = pd.read_csv(OUT).dropna(subset=["rel"])
    d = d[d.hs_obs > 0]
    d["where"] = d.group.where(d.group == "plot", "away")
    d["bias"] = d.hs_model - d.hs_obs
    d["err"] = d.bias.abs()
    d["band"] = pd.cut(d.dem_slope, [-1, 15, 25, 35, 90], labels=["0-15", "15-25", "25-35", "35+"])
    pd.set_option("display.width", 220)
    cols = ["err", "bias", "rel", "top", "fc_x", "facet_err"]
    print("pits:", d[d.variant == "cut"].groupby("where").size().to_dict())
    print(d.groupby(["where", "variant"])[cols].mean().round(3).to_string())
    print(d.groupby(["band", "variant"], observed=True)[cols].mean().round(3).to_string())
    print(d[d.variant == "cut"].groupby("band", observed=True).size().to_string())
    base = d[d.variant == "cut"].set_index("id")
    for v in ("fix", "scaled"):
        x = d[d.variant == v].set_index("id")
        j = x[cols + ["season0", "where"]].join(base[cols], rsuffix="_b", how="inner")
        for w, g in j.groupby("where"):
            de = g.err - g.err_b
            dt = g.rel - g.rel_b
            per = g.assign(de=de).groupby("season0").de.mean()
            print(f"{v} {w}: n={len(g)} depth err {de.mean():+.2f} cm (pits better {int((de < 0).sum())}, worse "
                  f"{int((de > 0).sum())}), grain rel {dt.mean():+.3f}, top {(g.top - g.top_b).mean():+.3f}, "
                  f"winters better {int((per < 0).sum())}/{len(per)}")
    s = d[d.variant == "cut"].dropna(subset=["pit_slope"])
    print("pit's own slope vs DEM slope: mean pit", round(s.pit_slope.mean(), 1), "mean DEM", round(s.dem_slope.mean(), 1),
          "corr", round(np.corrcoef(s.pit_slope, s.dem_slope)[0, 1], 2), "n", len(s))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report", "pick"])
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--variants", default="cut,fix")
    a = ap.parse_args()
    {"run": lambda: run(a.workers, a.variants.split(",")), "report": report, "pick": pick}[a.cmd]()
