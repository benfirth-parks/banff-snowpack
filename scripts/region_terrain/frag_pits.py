"""New-snow fragments rule (ADR-216, col_df_facet_frac) on the regional map's setting, checked against Parks field pits
of the training winters 2015-16..2022-23 (facet_check.pits(): plots and away pits), exploratory 2026-12-09.
Locked and blind winters are not touched.

The map draws the raw column grains (no hardness fix, no weak-layer presence), so only the earlier-facets part of the
lab winner f80y85 reaches it: fragments and new snow turn to facets at 80% of the usual faceting progress.

Grain agreement per pit (model profile on the pit day at 18 UTC vs the pit's layers):
  rel    share of 50 points spread over the height of the pack (relative height) where the grain class agrees
  top    the same over the top 60 cm by depth below the surface (1 cm steps), where fragments and young facets live
  df_fc  share of that top 60 cm where the model says fragments/new snow but the pit says facets (the error the rule
         targets); fc_x = model facets where the pit says fragments/new snow/rounds (false facets)
  facet_err  |model facet share - pit facet share| over the whole pack

Usage: frag_pits.py run --variants base,f80 ; frag_pits.py report
Output: data/raw/region_terrain/frag_pits.csv
"""
import argparse
import glob
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import region_rules  # noqa: E402
from facet_check import pits  # noqa: E402
from region_columns import winter_end  # noqa: E402

OUT = Path("data/raw/region_terrain/frag_pits.csv")
RULE = "casr_valley"  # the map's snowfall rule (combined_v4)
VARIANTS = {"base": {}, "f80": {"col_df_facet_frac": 0.8}, "f70": {"col_df_facet_frac": 0.7},
            "f90": {"col_df_facet_frac": 0.9}}


def cls(code: str | None) -> str | None:
    c = (code or "")[:2]
    if c in ("PP", "DF", "RG", "FC", "DH", "SH"):
        return c
    if c in ("MF", "IF"):
        return "MF"
    return None


def pit_layers(pid: str) -> list[tuple[float, float, str | None]]:
    f = glob.glob(f"observations/transcriptions/*/{pid}.json")[0]
    d = json.load(open(f))
    return [(float(x["bottom_cm"]), float(x["top_cm"]), cls(x.get("grain_form"))) for x in d["layers"]
            if x.get("top_cm") is not None and x.get("bottom_cm") is not None]


def at(layers, h):
    for b, t, c in layers:
        if b <= h <= t:
            return c
    return None


def metrics(model: list, pit: list) -> dict:
    """model: [(thickness cm, class)] bottom to top; pit: [(bottom cm, top cm, class)] heights above ground."""
    mz = np.cumsum([0.0] + [m[0] for m in model])
    mlay = [(mz[k], mz[k + 1], cls(model[k][1])) for k in range(len(model))]
    hm, hp = float(mz[-1]), max(t for _, t, _ in pit)
    if hm < 5 or hp < 5:
        return {}
    rel = []
    for f in np.linspace(0.01, 0.99, 50):
        a, b = at(mlay, f * hm), at(pit, f * hp)
        if a and b:
            rel.append(a == b)
    top, dffc, fcx = [], [], []
    for dd in np.arange(0.5, 60.0, 1.0):
        if dd > min(hm, hp):
            break
        a, b = at(mlay, hm - dd), at(pit, hp - dd)
        if not (a and b):
            continue
        top.append(a == b)
        dffc.append(a in ("PP", "DF") and b == "FC")
        fcx.append(a == "FC" and b in ("PP", "DF", "RG"))
    fm = sum(t - b for b, t, c in mlay if c in ("FC", "DH")) / hm
    fp = sum(t - b for b, t, c in pit if c in ("FC", "DH")) / hp
    return {"rel": np.mean(rel) if rel else np.nan, "top": np.mean(top) if top else np.nan,
            "df_fc": np.mean(dffc) if dffc else np.nan, "fc_x": np.mean(fcx) if fcx else np.nan,
            "facet_err": abs(fm - fp), "facet_model": fm, "facet_pit": fp}


def one(job):
    from carver_at_point import run_point_detail
    p, v = job
    fn, genes = region_rules.setup(RULE, p["lat"], p["lon"])
    genes = dict(genes or {}) | VARIANTS[v]
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=snap, boost_fn=fn, genes=genes or None,
                             end_date=winter_end(p["season0"]))
        m = metrics(r["mar1_layers"], pit_layers(p["id"]))
    except Exception as e:  # noqa: BLE001
        return p | {"variant": v, "error": str(e)[:80]}
    return p | {"variant": v, "hs_model": r.get("mar1_hs_cm")} | m


def run(variants, workers):
    ps = list(pits())
    with ProcessPoolExecutor(workers) as ex:
        d = pd.DataFrame(list(ex.map(one, [(p, v) for p in ps for v in variants], chunksize=2)))
    if OUT.exists():
        old = pd.read_csv(OUT)
        d = pd.concat([old[~old.variant.isin(variants)], d], ignore_index=True)
    d.to_csv(OUT, index=False)
    report()


def report():
    d = pd.read_csv(OUT).dropna(subset=["rel"])
    d["where"] = d.group.where(d.group == "plot", "away")
    pd.set_option("display.width", 220)
    cols = ["rel", "top", "df_fc", "fc_x", "facet_err"]
    print(d.groupby(["where", "variant"])[cols].mean().round(3).to_string())
    print(d.groupby(["group", "variant"])[cols].mean().round(3).to_string())
    base = d[d.variant == "base"].set_index("id")
    for v in sorted(set(d.variant) - {"base"}):
        x = d[d.variant == v].set_index("id")
        j = x[cols + ["season0", "where"]].join(base[cols], rsuffix="_b", how="inner")
        for w, g in j.groupby("where"):
            dt = g.top - g.top_b
            dr = g.rel - g.rel_b
            per = g.assign(dt=dt).groupby("season0").dt.mean()
            print(f"{v} {w}: n={len(g)} top {dt.mean():+.3f} (pits better {int((dt > 0).sum())}, worse "
                  f"{int((dt < 0).sum())}), rel {dr.mean():+.3f}, winters better {int((per > 0).sum())}/{len(per)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report"])
    ap.add_argument("--variants", default="base,f80")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    run(a.variants.split(","), a.workers) if a.cmd == "run" else report()
