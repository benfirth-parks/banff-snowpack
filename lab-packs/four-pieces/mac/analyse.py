"""The four-pieces results against test-card.md. python analyse.py  (written while training ran, before any score was opened).
Reads ~/four-pieces/runs/TABLE-banff-four-{A,B}.parquet and TRAINING-*.csv; the pick's Parker part needs swap.py first (it prints how)."""
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

R = Path.home() / "four-pieces/runs"; rng = np.random.default_rng(20261226)
t = pd.concat([pd.read_parquet(R / f"TABLE-banff-four-{n}.parquet") for n in "AB"], ignore_index=True)
tr = pd.concat([pd.read_csv(R / f"TRAINING-banff-four-{n}.csv") for n in "AB"], ignore_index=True)
for d in (t, tr):
    d["block"] = d.block.astype(str); d["seed"] = d.seed.astype(int)
t["ours"] = 100 * t.composite; t["pub"] = 100 * t.herla  # stored 0-1
K = ["block", "seed", "area", "season", "case_id"]
assert not t.duplicated(["side", "mode", *K]).any()
assert not set(t.season) & {"2023-2024", "2024-2025", "2025-2026", "2026-2027"}
n = t.groupby("side").apply(lambda x: len(x[["block", "seed"]].drop_duplicates())).to_dict()
print("runs", n); assert n == {"Q": 12, "WS": 12, "W0": 12, "PS": 12}, "not all runs are in: no verdict"
print("forecasts with no score, ours/published:", t.groupby("side")[["ours", "pub"]].agg(lambda x: int(x.isna().sum())).to_dict())


def pairs(a, b, area, mode, col, plot=None):
    q = t[(t.area == area) & (t["mode"] == mode)]
    if plot: q = q[q.case_id.str.contains(plot, case=False)]
    x = q[q.side == a].merge(q[q.side == b], on=K, suffixes=("_a", "_b"), validate="1:1")
    x["d"] = x[col + "_a"] - x[col + "_b"]
    return x.dropna(subset=["d"])


def show(name, x, need=None):
    pv = x.groupby(["block", "seed"]).d.mean(); g = x.groupby(["block", "season", "seed"]).d.agg(["sum", "count"]); bl = []
    for b in sorted(x.block.unique()):
        bl.append((g.loc[b]["sum"].unstack(fill_value=0).to_numpy(), g.loc[b]["count"].unstack(fill_value=0).to_numpy()))
    draws = []
    for _ in range(4000):
        v = []
        for s, c in bl:
            i = rng.integers(0, s.shape[0], s.shape[0]); j = rng.integers(0, s.shape[1], s.shape[1])
            v += list(s[i].sum(0)[j] / np.maximum(c[i].sum(0)[j], 1))
        draws.append(np.mean(v))
    lo, hi = np.percentile(draws, [5, 95]); m = pv.mean()
    print(f"{name:44s} {m:+6.2f} [{lo:+.2f}..{hi:+.2f}] up {(pv > 0).sum()}/{len(pv)} blocks {' '.join(f'{v:+.2f}' for v in pv.groupby(level=0).mean())}"
          f" n={len(x)}" + ("" if need is None else f"  need {need:+.1f} {'PASS' if m >= need else 'FAIL'}"))
    return m


FOUR = [("hide", "ours"), ("pits", "ours"), ("hide", "pub"), ("pits", "pub")]
print("\n1. THE RECIPE: Q minus W0")
ok1 = all([show(f"Banff {c} {m}", pairs("Q", "W0", "banff", m, c), need) >= need for (m, c), need in zip(FOUR, (1.0, .5, .5, .5))]
          + [show(f"Parker ours {m}", pairs("Q", "W0", "parker", m, "ours"), -1.0) >= -1.0 for m in ("hide", "pits")])
print("   test 1", "PASS" if ok1 else "FAIL")
print("\n2. FROM THE START against SWITCHED ON: Q minus WS")
v = [show(f"Banff {c} {m}", pairs("Q", "WS", "banff", m, c), -.5) for m, c in FOUR]; mean = np.mean(v)
print(f"   mean of the four {mean:+.2f} (need +0.5), lowest {min(v):+.2f} (need -0.5):",
      "PASS" if mean >= .5 and min(v) >= -.5 else "TIE" if abs(mean) <= .5 else "FAIL")
for m in ("hide", "pits"): show(f"Parker ours {m} (shown)", pairs("Q", "WS", "parker", m, "ours"))

print("\n3. THE BANFF PUBLISHED PICK among the six Q runs of a block")
q = t[t.side == "Q"]; score = tr[tr.side == "Q"].set_index(["block", "seed"]).score; out = []; swaps = set()
bh = q[(q.area == "banff") & (q["mode"] == "hide")]
for b in ("1", "2"):
    for g in sorted(bh[bh.block == b].group.unique()):
        other = bh[(bh.block == b) & (bh.group != g)].groupby("seed").pub.mean()
        for five in itertools.combinations(range(41, 47), 5):
            old = max(five, key=lambda s: score[(b, s)]); new = max(five, key=lambda s: other[s]); swaps.add((b, new, old))
            out.append({"b": b, "g": g, "old": old, "new": new})
sw = R.parent / "swap/TABLE-swap.parquet"; need = sorted(x for x in swaps if x[1] != x[2])
json.dump(need, open(R.parent / "swaps.json", "w"))
S = pd.read_parquet(sw) if sw.exists() else None
if S is None: print("   Parker with the kept snowfall setting is not scored yet: run swap.py, then this again.", len(need), "pairs")


def level(b, g, s, area, mode, col):
    return q[(q.block == b) & (q.group == g) & (q.seed == s) & (q.area == area) & (q["mode"] == mode)].set_index("case_id")[col]


bad = False
for area, cols in (("banff", FOUR), ("parker", [("hide", "ours"), ("pits", "ours")] if S is not None else [])):
    for m, c in cols:
        d = []
        for o in out:
            old = level(o["b"], o["g"], o["old"], area, m, c)
            if area == "banff" or o["new"] == o["old"]: new = level(o["b"], o["g"], o["new"], area, m, c)
            else:
                z = S[(S.block == o["b"]) & (S.new == o["new"]) & (S.old == o["old"]) & (S["mode"] == m) & (S.group == o["g"])]
                new = z.set_index("case_id").ours
            d.append((new - old).dropna().mean())
        lim = .5 if (area, m, c) == ("banff", "hide", "pub") else -.5; x = float(np.nanmean(d)); bad |= x < lim
        by = pd.Series(d).groupby([f"{o['b']}{o['g']}" for o in out]).mean()
        print(f"{area} {c} {m:5s} {x:+6.2f} need {lim:+.1f} {'PASS' if x >= lim else 'FAIL'}  by group", by.round(2).to_dict())
print("   test 3", "FAIL" if bad else "PASS" if S is not None else "Banff part passes, Parker still to score")
print("   another training was picked in", sum(o["old"] != o["new"] for o in out), "of", len(out), "tries")

print("\nSHOWN ONLY")
for p in ("BOW_", "GOAT", "SIM", "TAK"):
    for m, c in FOUR:
        for a, b in (("Q", "W0"), ("Q", "WS")):
            x = pairs(a, b, "banff", m, c, p)
            if len(x): show(f"{p} {a}-{b} {c} {m}", x)
for m, c in FOUR: show(f"Q-PS Banff {c} {m}", pairs("Q", "PS", "banff", m, c))
for a, b in (("Q", "W0"), ("Q", "WS")):
    for m in ("hide", "pits"): show(f"{a}-{b} Parker published {m}", pairs(a, b, "parker", m, "pub"))
print(t.groupby(["area", "mode", "side"])[["ours", "pub"]].mean().round(2).to_string())
