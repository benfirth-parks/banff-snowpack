"""P minus W on the hidden winters against the test card. python analyse.py  (reads the tables in ~/pieces-retrain and ~/long-retrain).
Pair = same block and start. A pair's number is the mean over forecasts both sides scored; a line is the mean over pairs.
90% range: winters redrawn within each block, starts redrawn, 4000 times."""
from pathlib import Path

import numpy as np
import pandas as pd

H = Path.home(); PR = H / "pieces-retrain"; rng = np.random.default_rng(20261225)
rd = lambda fs: pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True)  # noqa: E731
tr = rd([PR / "runs/TABLE-banff-pieces-P.parquet", PR / "runs/TABLE-banff-pieces-W.parquet",
         H / "long-retrain/runs/TABLE-W.parquet", H / "long-retrain/runs/TABLE-B.parquet"])
on = rd([PR / "rescore/TABLE-P-side.parquet", PR / "rescore/TABLE-W-side.parquet", PR / "rescore/TABLE-B-side.parquet"])
for d in (tr, on):
    d["block"] = d.block.astype(str); d["seed"] = d.seed.astype(int); d["pub"] = 100 * d.herla; d["composite"] = 100 * d.composite  # stored 0-1
K = ["block", "seed", "area", "season", "case_id"]
assert not tr.duplicated(["side", "mode", *K]).any() and not on.duplicated(["side", "mode", *K]).any()
bad = {"2023-2024", "2024-2025", "2025-2026", "2026-2027"}
assert not set(tr.season) & bad and not set(on.season) & bad
print("runs", tr.groupby("side").apply(lambda x: x[["block", "seed"]].drop_duplicates().shape[0]).to_dict(),
      "| rule on", on.groupby("side").apply(lambda x: x[["block", "seed"]].drop_duplicates().shape[0]).to_dict())
print("unscored ours/published by side", tr.groupby("side")[["composite", "pub"]].agg(lambda x: x.isna().sum()).to_dict())


def pairs(d, a, b, area, mode, col, seeds, plot=None):
    q = d[(d.area == area) & (d["mode"] == mode) & d.seed.isin(seeds)]
    if plot: q = q[q.case_id.str.contains(plot, case=False)]
    x = q[q.side == a].merge(q[q.side == b], on=K, suffixes=("_a", "_b"), validate="1:1")
    x["d"] = x[col + "_a"] - x[col + "_b"]
    return x.dropna(subset=["d"])


def line(x):
    pv = x.groupby(["block", "seed"]).d.mean()
    t = x.groupby(["block", "season", "seed"]).d.agg(["sum", "count"])
    blocks = []
    for b in sorted(x.block.unique()):
        s = t.loc[b]["sum"].unstack(fill_value=0).to_numpy(); n = t.loc[b]["count"].unstack(fill_value=0).to_numpy()
        blocks.append((s, n))
    draws = []
    for _ in range(4000):
        v = []
        for s, n in blocks:
            i = rng.integers(0, s.shape[0], s.shape[0]); j = rng.integers(0, s.shape[1], s.shape[1])
            v += list(s[i].sum(0)[j] / np.maximum(n[i].sum(0)[j], 1))
        draws.append(np.mean(v))
    lo, hi = np.percentile(draws, [5, 95])
    return pv, lo, hi, len(x)


def show(name, x, need=None):
    pv, lo, hi, n = line(x); m = pv.mean()
    print(f"{name:52s} {m:+6.2f} [{lo:+.2f}..{hi:+.2f}] pairs up {(pv > 0).sum()}/{len(pv)} blocks "
          f"{' '.join(f'{v:+.2f}' for v in pv.groupby(level=0).mean())} n={n}" + ("" if need is None else f"  need {need:+.1f} {'PASS' if m >= need else 'FAIL'}"))
    return m


S = range(41, 47)
print("\nP minus W, 12 pairs. DECIDING lines (from a pit with the second-opinion rule on)")
show("Banff ours weather-only", pairs(tr, "P", "W", "banff", "hide", "composite", S), 0.7)
show("Banff ours from a pit, rule on", pairs(on, "P", "W", "banff", "pits", "composite", S), 0.0)
show("Banff published weather-only", pairs(tr, "P", "W", "banff", "hide", "pub", S), 0.0)
show("Banff published from a pit, rule on", pairs(on, "P", "W", "banff", "pits", "pub", S), 0.0)
show("Parker ours weather-only", pairs(tr, "P", "W", "parker", "hide", "composite", S), -1.0)
show("Parker ours from a pit, rule on", pairs(on, "P", "W", "parker", "pits", "composite", S), -1.0)
print("\nas trained (rule off)")
show("Banff ours from a pit, rule off", pairs(tr, "P", "W", "banff", "pits", "composite", S), 0.0)
show("Banff published from a pit, rule off", pairs(tr, "P", "W", "banff", "pits", "pub", S), 0.0)
show("Parker ours from a pit, rule off", pairs(tr, "P", "W", "parker", "pits", "composite", S), -1.0)
print("\nshown only")
for m, d in (("hide", tr), ("pits", on)):
    show(f"Parker published {m}", pairs(d, "P", "W", "parker", m, "pub", S))
print("case ids look like", tr[tr.area == "banff"].case_id.head(2).tolist())
for p in ("BOW_", "GOAT", "SIM", "TAK"):
    for m, d in (("hide", tr), ("pits", on)):
        for c in ("composite", "pub"):
            x = pairs(d, "P", "W", "banff", m, c, S, p)
            if len(x): show(f"{p} {m} {c}", x)
print("\nP against the bundle side B, starts 41-43 (pits with the rule on); P minus B, and each minus W")
for a, b in (("P", "B"), ("P", "W"), ("B", "W")):
    v = [show(f"{a}-{b} Banff {m} {c}", pairs(d, a, b, "banff", m, c, (41, 42, 43))) for m, d in (("hide", tr), ("pits", on)) for c in ("composite", "pub")]
    print(f"   mean of the four {a}-{b}: {np.mean(v):+.2f}")
    for m, d in (("hide", tr), ("pits", on)): show(f"{a}-{b} Parker {m} composite", pairs(d, a, b, "parker", m, "composite", (41, 42, 43)))
print("\nlevels (mean score, rule on from a pit)")
print(pd.concat([tr[tr["mode"] == "hide"], on]).groupby(["area", "mode", "side"])[["composite", "pub"]].mean().round(2).to_string())
