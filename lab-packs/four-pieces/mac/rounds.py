"""Rounds 60 (Q) against 12 and 30 of the same trainings, against rounds-card.md. Written before any R12 or R30 score was opened."""
from pathlib import Path

import numpy as np
import pandas as pd

R = Path.home() / "four-pieces/runs"; rng = np.random.default_rng(20261226)
t = pd.concat([pd.read_parquet(R / f"TABLE-{p}-{n}.parquet") for p in ("banff-four", "rounds") for n in "AB"], ignore_index=True)
tr = pd.concat([pd.read_csv(R / f"TRAINING-{p}-{n}.csv") for p in ("banff-four", "rounds") for n in "AB"], ignore_index=True)
t = t[t.side.isin(["Q", "R12", "R30"])].copy(); t["ours"] = 100 * t.composite; t["pub"] = 100 * t.herla
for d in (t, tr): d["block"] = d.block.astype(str); d["seed"] = d.seed.astype(int)
K = ["block", "seed", "area", "season", "case_id"]
assert not t.duplicated(["side", "mode", *K]).any() and not set(t.season) & {"2023-2024", "2024-2025", "2025-2026", "2026-2027"}
n = {s: len(x[["block", "seed"]].drop_duplicates()) for s, x in t.groupby("side")}; assert n == {"Q": 12, "R12": 12, "R30": 12}, n


def show(a, b, area, mode, col, need=None, plot=None):
    q = t[(t.area == area) & (t["mode"] == mode)]
    if plot: q = q[q.case_id.str.contains(plot)]
    x = q[q.side == a].merge(q[q.side == b], on=K, suffixes=("_a", "_b"), validate="1:1"); x["d"] = x[col + "_a"] - x[col + "_b"]; x = x.dropna(subset=["d"])
    pv = x.groupby(["block", "seed"]).d.mean(); g = x.groupby(["block", "season", "seed"]).d.agg(["sum", "count"]); v = 0
    for z in sorted(x.block.unique()):
        s = g.loc[z]["sum"].unstack(fill_value=0).to_numpy(); c = g.loc[z]["count"].unstack(fill_value=0).to_numpy()
        i = rng.integers(0, s.shape[0], (4000, s.shape[0])); j = rng.integers(0, s.shape[1], (4000, s.shape[1])); r = np.arange(4000)[:, None]
        v = v + (s[i].sum(1)[r, j] / np.maximum(c[i].sum(1)[r, j], 1)).mean(1) / 2
    lo, hi = np.percentile(v, [5, 95]); m = pv.mean()
    print(f"{a}-{b} {area} {plot or ''} {col} {mode:5s} {m:+.2f} [{lo:+.2f}..{hi:+.2f}] up {(pv > 0).sum()}/{len(pv)} blocks "
          f"{' '.join(f'{w:+.2f}' for w in pv.groupby(level=0).mean())}" + ("" if need is None else f"  need {need:+.1f} {'PASS' if m >= need else 'FAIL'}"))
    return need is None or m >= need


FOUR = [("hide", "ours", .5), ("pits", "ours", -.3), ("hide", "pub", -.3), ("pits", "pub", -.3)]
ok = [show("Q", "R12", "banff", m, c, x) for m, c, x in FOUR] + [show("Q", "R12", "parker", m, "ours", -1.) for m in ("hide", "pits")]
print("60 rounds against 12:", "PASS" if all(ok) else "FAIL"); print("\nshown only")
for a, b in (("Q", "R30"), ("R30", "R12")):
    for m, c, _ in FOUR: show(a, b, "banff", m, c)
    for m in ("hide", "pits"): show(a, b, "parker", m, "ours")
for p in ("BOW_", "GOAT", "SIM"):
    for m, c, _ in FOUR: show("Q", "R12", "banff", m, c, plot=p)
w = tr[tr.side.isin(n)].pivot(index=["block", "seed"], columns="side", values="score"); print("training score", w.mean().round(2).to_dict(), "60 minus 12:", round((w.Q - w.R12).mean(), 2))
