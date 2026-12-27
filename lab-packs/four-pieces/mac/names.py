"""P (22 settings free) minus N (all 65), against names-card.md. Written before any N or P score was opened.
python names.py [CLOUD.parquet]   the cloud's six pairs, same columns (side, block, seed, area, mode, season, case_id, composite, herla)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

R = Path.home() / "four-pieces/runs"; A, B = (sys.argv[2:4] if len(sys.argv) > 3 else ("P", "N")); FILES = sys.argv[4:] or ["names-A", "names-B"]
K = ["block", "seed", "area", "mode", "season", "case_id"]; rng = np.random.default_rng(20261227)
FOUR = [("ours", "hide"), ("ours", "pits"), ("pub", "hide"), ("pub", "pits")]


def load(files):
    t = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True); t = t[t.side.isin([A, B])].copy()
    t["ours"], t["pub"], t["block"], t["seed"] = 100 * t.composite, 100 * t.herla, t.block.astype(str), t.seed.astype(int)
    assert not t.duplicated(["side", *K]).any() and not set(t.season) & {"2023-2024", "2024-2025", "2025-2026", "2026-2027"}
    x = t[t.side == A].merge(t[t.side == B], on=K, suffixes=("_a", "_b"), validate="1:1")
    assert 2 * len(x) == len(t), "a case is missing on one side"
    for c in ("ours", "pub"): x[c] = x[c + "_a"] - x[c + "_b"]
    return x[[*K, "ours", "pub"]]


def cell(x, area, col, mode, plot=None):
    q = x[(x.area == area) & (x["mode"] == mode)].dropna(subset=[col]); q = q[q.case_id.str.contains(plot)] if plot else q
    return q.groupby(["block", "seed"])[col].mean()


def judge(x, name, full=True):
    n = len(x[["block", "seed"]].drop_duplicates()); print(f"\n== {name}: {n} pairs, {A} minus {B}")
    c = {k: cell(x, "banff", *k) for k in FOUR}; mean = float(np.mean([v.mean() for v in c.values()]))
    q = x[x.area == "banff"]; four = 0  # 90% range: winters and starts drawn again inside each block, the same draw for all four numbers
    for b in sorted(q.block.unique()):
        z = q[q.block == b]; se, sd = sorted(z.season.unique()), sorted(z.seed.unique())
        i, j, r = rng.integers(0, len(se), (4000, len(se))), rng.integers(0, len(sd), (4000, len(sd))), np.arange(4000)[:, None]
        for col, mode in FOUR:
            g = z[z["mode"] == mode].groupby(["season", "seed"])[col].agg(["sum", "count"])
            s, m = (g[k].unstack().reindex(index=se, columns=sd).fillna(0).to_numpy() for k in ("sum", "count"))
            four = four + (s[i].sum(1)[r, j].sum(1) / np.maximum(m[i].sum(1)[r, j].sum(1), 1)) / 8
    lo, hi = np.percentile(four, [5, 95]); ok = [mean >= .5, lo > 0]
    print(f"mean of the four {mean:+.2f} [{lo:+.2f}..{hi:+.2f}]  need +0.5 and range above 0: {all(ok)}")
    for (col, mode), v in c.items():
        need = .5 if (col, mode) == ("ours", "hide") else -.3; ok.append(v.mean() >= need)
        print(f"banff {col} {mode} {v.mean():+.2f} need {need:+.1f} {ok[-1]}  up {(v > 0).sum()}/{len(v)}  blocks {v.groupby(level=0).mean().round(2).to_dict()}")
    for mode in ("hide", "pits"):
        v = cell(x, "parker", "ours", mode); ok.append(v.mean() >= -1); print(f"parker ours {mode} {v.mean():+.2f} need -1.0 {ok[-1]}   published {cell(x, 'parker', 'pub', mode).mean():+.2f}")
    for p in ("BOW_", "GOAT", "SIM"): print("  plot", p, {f"{c} {m}": round(cell(x, "banff", c, m, p).mean(), 2) for c, m in FOUR})
    tie = -.5 < mean < .5 and min(v.mean() for v in c.values()) >= -.5
    return mean, all(ok), tie


mac = load([R / f"TABLE-{f}.parquet" for f in FILES]); m, ok, tie = judge(mac, "Mac's six")
tr = pd.concat([pd.read_csv(R / f"TRAINING-{f}.csv") for f in FILES]); print("training score", tr[tr.side.isin([A, B])].groupby("side").score.mean().round(2).to_dict())
if len(sys.argv) > 1 and sys.argv[1] != "-":
    _, ok, tie = judge(pd.concat([load([sys.argv[1]]), mac], ignore_index=True), "cloud's six and Mac's six (deciding)"); ok = ok and m > 0
else: print("\nthe cloud's pairs are not in: these six alone")
print("\nVERDICT:", "PASS" if ok else "TIE" if tie else "FAIL")
