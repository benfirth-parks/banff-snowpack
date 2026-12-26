"""Step 5: held-out scores of the evolved parts beside what they must beat, then likelihood and size.
usage: python report.py FEATURES_NPZ LABELS_CSV EVOLVE_DIR [--deep-days DIR] > results.txt ; writes EVOLVE_DIR/days.csv"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import kendalltau, spearmanr

sys.path.insert(0, str(Path(__file__).parent))
import evolve as E  # noqa: E402
import measure as M  # noqa: E402

E.load()
D, out = E.D, Path(sys.argv[3])
winter, lab = D["winter"], D["lab"]
W = np.unique(winter)
allm = np.ones(len(lab), bool)
nspot = np.bincount(D["day"])
mean = lambda c: np.bincount(D["day"], D["S"][:, M.S_[c]].astype(float)) / nspot  # noqa: E731
rng = np.random.default_rng(7)
DRAWS = [rng.choice(W, len(W)) for _ in range(int(E.arg("--boot", 2000)))]
IDX = {w: np.flatnonzero(winter == w) for w in W}


def lead(a, b, keys):
    """90% range of score(a) - score(b), winters redrawn."""
    # per key and winter pieces are recomputed on the redrawn set; the same draws for every comparison
    d = []
    for dr in DRAWS:
        i = np.concatenate([IDX[w] for w in dr])
        ww = np.concatenate([np.full(len(IDX[w]), k) for k, w in enumerate(dr)])
        ks = [(y[i], k[i]) for y, k in keys]
        m = np.ones(len(i), bool)
        d.append(M.score(a[i], ks, ww, m) - M.score(b[i], ks, ww, m))
    return np.nanpercentile(d, [5, 95])


def held(part):
    x = np.zeros(len(lab))
    n = 0
    for f in out.glob(f"{part}_*_*.json"):
        r = json.loads(f.read_text())
        if r["held"]:
            i = IDX[r["held"]]
            x[i] += np.array(r["days"])[i]
            n += 1
    return x / (n / len(W))


res = {"winter": winter, "date": lab["date"]}
for part in E.arg("--parts", "storm,persistent,deep").split(","):
    keys = D["keys"][part]
    p = E.part(part)
    ours = held(part)
    rivals = {"plain weather": E.weather(part), "Swiss number": mean("pu_max"), "same rules, published numbers": p.days(p.published()),
              "3-day new snow": mean("h72"), "skier index": -mean("sk_min"), "yesterday's bulletin (not a rival)": None}
    y = lab[part + "_lik"].to_numpy()
    prev = np.where(np.r_[False, winter[1:] == winter[:-1]], np.r_[0, y[:-1]], 0)
    rivals["yesterday's bulletin (not a rival)"] = prev.astype(float)
    if part == "deep" and "--deep-days" in sys.argv:
        acc = {}
        for f in Path(E.arg("--deep-days", "")).glob("*.json"):
            r = json.loads(f.read_text())
            for d, v in r["days"].items():
                acc.setdefault(d, []).append(v["sum"] >= 6)
        rivals["deep slab page (share at 6+)"] = np.array([np.mean(acc[d]) if d in acc else 0.0 for d in lab["date"]])
    res[part] = ours
    res[part + "_weather"] = rivals["plain weather"]
    one = lambda x, k: (M.auc(x[k[1]], k[0][k[1]]), M.score(x, [k], winter, allm) * 2 - M.auc(x[k[1]], k[0][k[1]]))  # noqa: E731
    print(f"\n== {part} ==   score | key A all / within winter | key B all / within winter")
    s0 = M.score(ours, keys, winter, allm)
    print(f"{'OURS, evolved, held out':36s} {s0:.3f} | " + " | ".join("{:.2f} / {:.2f}".format(*one(ours, k)) for k in keys))
    for n, x in rivals.items():
        lo, hi = lead(ours, x, keys)
        wins = sum(np.nanmean([M.auc(ours[k & (winter == w)], y_[k & (winter == w)]) for y_, k in keys])
                   > np.nanmean([M.auc(x[k & (winter == w)], y_[k & (winter == w)]) for y_, k in keys]) for w in W)
        print(f"{n:36s} {M.score(x, keys, winter, allm):.3f} | " + " | ".join("{:.2f} / {:.2f}".format(*one(x, k)) for k in keys)
              + f" | our lead {s0 - M.score(x, keys, winter, allm):+.3f} ({lo:+.3f}..{hi:+.3f}), better in {wins}/{len(W)}")
    fitted = np.mean([M.score(np.array(json.loads(f.read_text())["days"]), keys, winter, allm) for f in out.glob(f"{part}_0_*.json")])
    print(f"evolved and scored on the same winters (shows the luck in fitting): {fitted:.3f}")
    # likelihood and size, both read leaving the winter out
    from sklearn.isotonic import IsotonicRegression
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    subs = ["storm_slab", "wind_slab", "dry_loose"] if part == "storm" else [part]
    liks = lab[[s + "_lik" for s in subs]].to_numpy()
    size = lab[[s + "_size" for s in subs]].to_numpy()[np.arange(len(lab)), liks.argmax(1)]
    L1, L2 = np.zeros(len(lab)), np.zeros(len(lab))
    S1, S2 = np.zeros(len(lab)), np.zeros(len(lab))
    if part == "storm":
        sx = np.column_stack([mean("h72"), mean("h24"), mean("rho72"), mean("w168"), mean("drift72_3"), mean("hs"), ours])
    else:
        g = np.mean([json.loads(f.read_text())["genes"] for f in out.glob(f"{part}_*_*.json")], axis=0)
        p.spots(g)
        st = p.last_struct ** 4
        num = np.bincount(p.row, st * p.depth, p.n_rows)
        den = np.bincount(p.row, st, p.n_rows)
        dep = np.bincount(D["day"], np.where(den > 0, num / np.maximum(den, 1e-9), 0)) / nspot
        res[part + "_depth"] = dep
        sx = np.column_stack([dep, mean("h72"), mean("w168"), mean("hs"), ours])
    lk = liks.max(1)
    for w in W:
        tr, te = winter != w, winter == w
        L1[te] = IsotonicRegression(out_of_bounds="clip").fit(ours[tr], lk[tr]).predict(ours[te])
        wx = rivals["plain weather"]
        L2[te] = IsotonicRegression(out_of_bounds="clip").fit(wx[tr], lk[tr]).predict(wx[te])
        t2 = tr & (size > 0)
        S1[te] = make_pipeline(StandardScaler(), Ridge(30)).fit(sx[t2], size[t2]).predict(sx[te])
        S2[te] = make_pipeline(StandardScaler(), Ridge(30)).fit(D["WX"][t2], size[t2]).predict(D["WX"][te])
    res[part + "_likelihood"], res[part + "_size"] = L1, S1
    on = size > 0
    print(f"likelihood rank match (Kendall): ours {kendalltau(L1, lk)[0]:.2f}, plain weather {kendalltau(L2, lk)[0]:.2f};"
          f" on listed days only: {kendalltau(ours[on], lk[on])[0]:.2f}, {kendalltau(wx[on], lk[on])[0]:.2f}")
    print(f"size rank match on {on.sum()} listed days: ours {kendalltau(S1[on], size[on])[0]:.2f}, plain weather "
          f"{kendalltau(S2[on], size[on])[0]:.2f}; within winter {np.nanmean([spearmanr(S1[on & (winter == w)], size[on & (winter == w)])[0] for w in W]):.2f}, "
          f"{np.nanmean([spearmanr(S2[on & (winter == w)], size[on & (winter == w)])[0] for w in W]):.2f}; "
          f"typical miss {np.abs(S1[on] - size[on]).mean():.2f} sizes, always the average {np.abs(size[on] - size[on].mean()).mean():.2f}")
    q = np.quantile(ours, [0, .5, .75, .9, .97, 1])
    print("ladder (our number, days, bulletin likely+, avalanches seen): " + "; ".join(
        f"{a}: {m.sum()}, {keys[0][0][m].mean():.0%}, {keys[1][0][m & keys[1][1]].mean():.0%}" for a, m in
        ((n, (ours >= q[i]) & (ours <= q[i + 1])) for i, n in enumerate(["lower half", "next quarter", "next 15%", "next 7%", "top 3%"]))))
    gs = np.array([json.loads(f.read_text())["genes"] for f in out.glob(f"{part}_*_*.json")])
    print("genes (weight middle, spread over evolutions; turning point, published):")
    for j, c in enumerate(p.signs):
        t = c[3] + (c[4] - c[3]) * gs[:, p.n + j]
        print(f"   {c[0]:12s} {np.median(gs[:, j]):.2f} ({gs[:, j].std():.2f})  {np.median(t):8.2f}  {c[2]:8.2f}  {c[6]}")
    print("   extra", np.median(gs[:, 2 * p.n:], axis=0).round(2).tolist())
pd.DataFrame(res).round(4).to_csv(out / "days.csv", index=False)
