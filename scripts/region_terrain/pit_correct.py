"""Does a pit's correction carry to the regional map at nearby spots? (exploratory, 2026-12-22; analysis only)

For a target pit T the source S is the nearest other pit dug 0 to 14 days before T in the same winter. The map's
profile at T is corrected from S alone and scored against the pit at T (``obs.region_check.compare_pit``):
  D1  depth: map depth at T x (pit depth at S / map depth at S), ratio clipped to 0.5-2.0
  L1  layer types, error carry-over: at each 1% of height, where the map at S was wrong and the map at T shows the
      class the map showed at S, T takes the class the pit at S showed
  L2  transplant: the pit at S stretched to the map's depth at T
Each correction is also run with a placebo source (the pit of another winter nearest in day-of-season to S), which
can repair the map's general bias but carries no local information. G0 is the map as drawn, G2 the learned simple
guess of the region-blend test (leave one winter out).

Reads the map columns the region-blend test saved (blend_pits.json: training winters 2015-16..2022-23 only; locked and
blind winters are not touched). Test card: lab/analysis/pit-map-correction-2026-12-22/test-card.md (project files),
written before any correction was scored.

Usage: pit_correct.py --blend-json <blend_pits.json> --blend-scripts <dir with region_blend.py> --out <dir>
"""
import argparse
import glob
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.obs.region_check import _class_at, compare_pit, model_rows, pit_rows

MAX_LAG_D = 14
STEPS = 100
CODE = {"new": "DF", "rounded": "RG", "facets": "FC", "melt": "MF", "crust": "MFcr"}
BANDS = [("same spot", 0.0, 0.5), ("near", 0.5, 15.0), ("mid", 15.0, 40.0), ("far", 40.0, 1e9)]


def km(a, b):
    p = math.radians
    h = (math.sin(p(b["lat"] - a["lat"]) / 2) ** 2
         + math.cos(p(a["lat"])) * math.cos(p(b["lat"])) * math.sin(p(b["lon"] - a["lon"]) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(h))


def band(d):
    return next(n for n, lo, hi in BANDS if lo <= d < hi)


def load(blend_json):
    out = []
    for r in json.loads(Path(blend_json).read_text()):
        if "error" in r or not r.get("layers"):
            continue
        r["tr"] = json.load(open(glob.glob(f"observations/transcriptions/*/{r['id']}.json")[0]))
        r["t"] = pd.Timestamp(r["t"])
        r["month"] = r["t"].month
        r["dos"] = (r["t"] - pd.Timestamp(year=r["season0"], month=11, day=1)).days
        r["hs_pit"], r["prow"] = pit_rows(r["tr"])
        r["mrow"] = model_rows(r["layers"])
        r["hs_map"] = r["mrow"][-1]["top"] if r["mrow"] else 0.0
        if r["hs_pit"] and r["prow"] and r["hs_map"] > 0:
            out.append(r)
    return out


def classes(p):
    """(map class, pit class, map grain code) at each 1% of the height."""
    out = []
    for i in range(STEPS):
        rel = (i + 0.5) / STEPS
        m = next((r for r in p["mrow"] if r["bot"] <= rel * p["hs_map"] < r["top"]), p["mrow"][-1])
        out.append((_class_at(p["mrow"], rel * p["hs_map"]), _class_at(p["prow"], rel * p["hs_pit"]), m["g"]))
    return out


def carry(t, s):
    """L1: the map at T with the errors the map made at S carried over."""
    ct, cs = classes(t), classes(s)
    th = t["hs_map"] / STEPS
    out = []
    for (mt, _, gt), (ms, ps, _) in zip(ct, cs, strict=True):
        g = CODE[ps] if (ps is not None and ms != ps and mt == ms) else gt
        if out and out[-1][1] == g:
            out[-1][0] += th
        else:
            out.append([th, g, None])
    return out


def transplant(t, s):
    """L2: the pit at S stretched to the map's depth at T (gaps in the pit stay unlabelled)."""
    k = t["hs_map"] / s["hs_pit"]
    out, z = [], 0.0
    for r in s["prow"]:
        if r["bot"] > z + 1e-6:
            out.append([(r["bot"] - z) * k, None, None])
        if r["top"] > z:
            out.append([(r["top"] - max(r["bot"], z)) * k, "MFcr" if r["crust"] else r["g"], None])
            z = r["top"]
    if s["hs_pit"] > z + 1e-6:
        out.append([(s["hs_pit"] - z) * k, None, None])
    return out


def depth_fix(t, s):
    return t["hs_map"] * float(np.clip(s["hs_pit"] / s["hs_map"], 0.5, 2.0))


def sources(t, pits):
    """Other pits of the same winter dug 0-14 days before T, nearest first, then fewest days."""
    c = []
    for s in pits:
        lag = (t["t"] - s["t"]).days
        if s is not t and s["season0"] == t["season0"] and 0 <= lag <= MAX_LAG_D:
            c.append((km(t, s), lag, s))
    return sorted(c, key=lambda x: (x[0], x[1]))


def placebo(t, s, pits):
    c = [(abs(q["dos"] - s["dos"]), km(t, q), q) for q in pits if q["season0"] not in (t["season0"], s["season0"])]
    return min(c, key=lambda x: (x[0], x[1]))[2]


def score(t, layers):
    c = compare_pit(t["tr"], layers)
    w = c.get("weak_layers") or {}
    return {"match": c.get("layer_type_match"), "weak_pit": w.get("pit"), "found": w.get("found"),
            "extra": w.get("map_extra"), "crust_pit": (c.get("crusts") or {}).get("pit"),
            "crust_map": (c.get("crusts") or {}).get("map")}


def rows_for(t, s, d, lag, pits, g2_layers, which):
    pl = placebo(t, s, pits)
    base = {"id": t["id"], "winter": t["season0"], "month": t["month"], "where": "plot" if t["group"] == "plot" else
            "away", "set": which, "src": s["id"], "km": round(d, 2), "band": band(d), "lag": lag, "placebo": pl["id"]}
    ver = {"G0": (t["layers"], t["hs_map"]), "G2": (g2_layers, t["hs_map"]),
           "L1": (carry(t, s), depth_fix(t, s)), "L2": (transplant(t, s), depth_fix(t, s)),
           "L1p": (carry(t, pl), depth_fix(t, pl)), "L2p": (transplant(t, pl), depth_fix(t, pl))}
    return [base | {"v": k, "depth_err": abs(hs - t["hs_pit"])} | score(t, lay) for k, (lay, hs) in ver.items()]


def boot(d, a, b, col, n=2000, seed=7):
    """Paired difference a - b of ``col`` over targets, with a range from resampling whole winters."""
    x = d[d.v == a].set_index("id")[col] - d[d.v == b].set_index("id")[col]
    w = d[d.v == a].set_index("id").winter
    rng = np.random.default_rng(seed)
    ws = sorted(w.unique())
    by = {k: x[w == k].to_numpy() for k in ws}
    draws = [np.concatenate([by[k] for k in rng.choice(ws, len(ws))]).mean() for _ in range(n)]
    return float(x.mean()), float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def table(d, title):
    if d.empty:
        print(f"\n== {title}: no targets")
        return
    n = d.id.nunique()
    print(f"\n== {title}: {n} targets, {d.winter.nunique()} winters, median {d[d.v == 'G0'].km.median():.1f} km, "
          f"{d[d.v == 'G0'].lag.median():.0f} days")
    g = d.groupby("v")
    t = pd.DataFrame({"match %": (g.match.mean() * 100).round(1), "depth err cm": g.depth_err.mean().round(1),
                      "weak found": g.found.sum(), "weak extra": g.extra.sum(), "crusts drawn": g.crust_map.sum()})
    t["weak in pits"], t["crusts in pits"] = int(d[d.v == "G0"].weak_pit.sum()), int(d[d.v == "G0"].crust_pit.sum())
    print(t.loc[["G0", "G2", "L1", "L1p", "L2", "L2p"]].to_string())
    bw = d.pivot_table(index="v", columns="winter", values="match")
    bd = d.pivot_table(index="v", columns="winter", values="depth_err")
    big = [w for w in bw.columns if (d[d.v == "G0"].winter == w).sum() >= 3]
    print(f"winters with 3+ targets: {len(big)}; L1 better than map in {int((bw.loc['L1', big] > bw.loc['G0', big]).sum())}"
          f", depth fix better in {int((bd.loc['L1', big] < bd.loc['G0', big]).sum())}")
    if n >= 8:
        for a, b, col, lab in [("L1", "G0", "match", "L1 - map"), ("L1", "L1p", "match", "L1 - placebo"),
                               ("L1", "G2", "match", "L1 - learned guess"), ("L2", "G0", "match", "L2 - map"),
                               ("L2", "L2p", "match", "L2 - placebo"), ("L1", "G0", "depth_err", "depth fix - map"),
                               ("L1", "L1p", "depth_err", "depth fix - placebo")]:
            m, lo, hi = boot(d, a, b, col)
            k = 100 if col == "match" else 1
            print(f"  {lab:22s} {m * k:+6.1f}  ({lo * k:+.1f} to {hi * k:+.1f})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend-json", required=True)
    ap.add_argument("--blend-scripts", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    sys.path.insert(0, a.blend_scripts)
    import region_blend as rb

    pits = load(a.blend_json)
    print(len(pits), "pits with a map column")
    g2 = {}
    for w in sorted({p["season0"] for p in pits}):
        tab = rb.fit("G2", [p for p in pits if p["season0"] != w])
        for p in (q for q in pits if q["season0"] == w):
            g2[p["id"]] = rb.apply("G2", tab, p["layers"], p["month"])
    rows = []
    for t in pits:
        src = sources(t, pits)
        if not src:
            continue
        d, lag, s = src[0]
        rows += rows_for(t, s, d, lag, pits, g2[t["id"]], "nearest")
        for name, lo, hi in BANDS:  # the nearest source inside each distance class, for the class tables
            inb = [x for x in src if lo <= x[0] < hi]
            if inb:
                rows += rows_for(t, inb[0][2], inb[0][0], inb[0][1], pits, g2[t["id"]], name)
    d = pd.DataFrame(rows).dropna(subset=["match"])
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    d.to_csv(out / "pit_correct.csv", index=False)
    pd.set_option("display.width", 200)
    nn = d[d.set == "nearest"]
    table(nn[nn.band.isin(["near", "mid"])], "MAIN SET: nearest source at a different spot within 40 km")
    table(nn, "all targets, nearest source whatever the distance")
    for name, _, _ in BANDS:
        table(d[d.set == name], f"class '{name}': nearest source inside the class")
    wide = d[d.set.isin(["near", "mid"])].sort_values("km").drop_duplicates(["id", "v"])
    table(wide, "any source at a different spot within 40 km (nearest such)")
    table(wide[wide.lag <= 7], "  of which 0-7 days")
    table(wide[wide.lag > 7], "  of which 8-14 days")
    table(wide[wide["where"] == "away"], "  of which target away from the plots")
    table(wide[wide["where"] == "plot"], "  of which target at a plot")


if __name__ == "__main__":
    main()
