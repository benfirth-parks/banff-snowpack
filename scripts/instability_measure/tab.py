"""The numbers behind the site's instability tab (ADR-883), from the ten past winters only: config/instability_tab.json.
usage: python tab.py FEATURES_NPZ LABELS_CSV LOCKED_JSON OUT_JSON

The locked persistent and deep numbers (ADR-882) are read, not refitted. The storm part is the plain-weather regression. Each part gets
the past days' values (to rank a new day) and, per step of rank, how often the bulletin listed the problem or avalanches were seen, counted
with the day's own winter hidden. Research only: decision support, not an avalanche forecast."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import evolve as E  # noqa: E402
import measure as M  # noqa: E402
import spring  # noqa: E402
from features import LAYER  # noqa: E402
from swiss import structure  # noqa: E402

STEPS = [50, 75]  # lower half, next quarter, top quarter (a fourth step did not order the persistent days)
# Forecast wind has the ERA5 record's middle but a longer tail. Hourly wind (m/s) at the start-zone spots, same percentiles (10, 25, 50, 75, 90,
# 95, 99): forecasts 1 Nov to 26 Dec 2026, 88 spots; ERA5 November and December of the ten winters, 48 spots. No bulletin was read for it.
WIND = {"forecast": [0.56, 1.0, 1.76, 2.76, 3.99, 4.87, 6.74], "past": [0.64, 1.12, 1.77, 2.49, 3.14, 3.56, 4.48]}

E.load()
D, win, lab = E.D, E.D["winter"], E.D["lab"]
assert win.max() <= 2021, "past winters only"
locked = json.loads(Path(sys.argv[3]).read_text())
inp, every, W, nd = spring.inputs(D, locked["genes"]), np.ones(len(win), bool), np.unique(win), len(win)
wx = inp["wx"]
n = len(spring.WX)
out = {"made": "2026-12-26", "winters": W.tolist(), "days": nd, "steps": STEPS, "weather": spring.WX,
       "low": wx[:, :n].min(0).round(4).tolist(), "high": wx[:, :n].max(0).round(4).tolist(),
       "wind": WIND, "storm": [spring.fit(wx[k], y[k]) for y, k in D["keys"]["storm"]], "parts": {}}

L, day = D["L"], D["day"]
st = np.mean([structure(g, L[:, [LAYER.index(c[0]) for c in M.BURIED]]) for g in locked["genes"]], 0)


def depth_of(p):
    d = L[:, LAYER.index("depth")]
    k = (d >= M.BAND[p][0]) & (d <= M.BAND[p][1]) & (L[:, LAYER.index("wet")] < 1)
    row, v, at, best = L[k, 0].astype(int), st[k], np.zeros(len(D["S"])), np.full(len(D["S"]), -1.0)
    for r, s, z in zip(row, v, d[k], strict=True):
        if s > best[r]:
            best[r], at[r] = s, z
    return np.bincount(day, at, nd) / np.bincount(day, minlength=nd)


def ridge(F, y):
    from sklearn.linear_model import Ridge
    mu, sd = F.mean(0), F.std(0) + 1e-9
    m = Ridge(30).fit((F - mu) / sd, y)
    return {"mean": mu.tolist(), "sd": sd.tolist(), "coef": m.coef_.tolist(), "b": float(m.intercept_)}


for p in ("storm", "persistent", "deep"):
    keys = D["keys"][p]
    X = wx if p == "storm" else np.column_stack([wx, inp[p]])
    final = out["storm"] if p == "storm" else locked["models"][p]["combined"]
    v = sum(spring.read(m, X) for m in final)
    rank, held, plain = np.zeros(nd), np.zeros(nd), np.zeros(nd)
    for w in W:  # the day's own winter hidden
        ms = [spring.fit(X[k & (win != w)], y[k & (win != w)]) for y, k in keys]
        a = sum(spring.read(m, X) for m in ms)
        held[win == w] = a[win == w]
        rank[win == w] = 100 * np.searchsorted(np.sort(a[win != w]), a[win == w]) / (win != w).sum()
        ms = [spring.fit(wx[k & (win != w)], y[k & (win != w)]) for y, k in keys]
        plain[win == w] = sum(spring.read(m, wx) for m in ms)[win == w]
    step = np.searchsorted(STEPS, rank, side="right")
    early = win <= 2016
    ladder = []
    for i in range(len(STEPS) + 1):
        q = step == i
        half = [float(keys[0][0][q & h].mean()) for h in (early, ~early)]
        ladder.append({"days": int(q.sum()), "listed": round(float(keys[0][0][q].mean()), 3), "listed_halves": [round(min(half), 3), round(max(half), 3)],
                       "seen": round(float(keys[1][0][q & keys[1][1]].mean()), 3)})
    r = {"quantiles": np.quantile(v, np.linspace(0, 1, 201)).round(5).tolist(), "ladder": ladder, "listed_all": round(float(keys[0][0].mean()), 3),
         "score": round(M.score(held, keys, win, every), 3), "weather_score": round(M.score(plain, keys, win, every), 3)}
    subs = ("storm_slab", "wind_slab", "dry_loose") if p == "storm" else (p,)
    lik = lab[[s + "_lik" for s in subs]].to_numpy()
    size = lab[[s + "_size" for s in subs]].to_numpy()[np.arange(nd), lik.argmax(1)]
    if p == "deep":  # storm and persistent sizes are no better than always saying the average
        on = size > 0
        F = np.column_stack([inp[p], depth_of(p), wx[:, 2], wx[:, 5], wx[:, 0]])
        miss, avg = [], []
        for w in W:
            z = ridge(F[on & (win != w)], size[on & (win != w)])
            t = on & (win == w)
            miss += np.abs(z["b"] + ((F[t] - z["mean"]) / z["sd"]) @ np.array(z["coef"]) - size[t]).tolist()
            avg += np.abs(size[on & (win != w)].mean() - size[t]).tolist()
        r |= {"size": ridge(F[on], size[on]), "size_miss": round(float(np.mean(miss)), 2), "size_miss_average": round(float(np.mean(avg)), 2)}
    out["parts"][p] = r
    print(p, r["score"], r["weather_score"], ladder, r.get("size_miss"), r.get("size_miss_average"))
Path(sys.argv[4]).write_text(json.dumps(out, indent=1))
