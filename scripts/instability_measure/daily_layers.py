"""Do the daily weak layers add anything beyond weather? (test-card-5-daily-layers.md, ADR-930 follow-up; past winters only)
usage: python daily_layers.py FEATURES_NPZ LABELS_CSV FROZEN_JSON OUT_JSON

Hides each winter in turn, refits weather and weather plus our number, and moves the part of our number that weather and date do not
explain to other days of the same winter. Research only: decision support, not an avalanche forecast."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import evolve as E  # noqa: E402
import measure as M  # noqa: E402
import spring as S  # noqa: E402

E.load()
D, frozen = E.D, json.loads(Path(sys.argv[3]).read_text())
inp, win, d = S.inputs(D, frozen["genes"]), D["winter"], D["lab"]["d"].to_numpy()
assert win.max() <= 2025, "2026-27 stays unread"
W, wx, out = np.unique(win), inp["wx"], {}
KEYS = {p: D["keys"][p] for p in S.PARTS}
KEYS["together"] = [(a[0] | b[0], a[1]) for a, b in zip(KEYS["persistent"], KEYS["deep"], strict=True)]


def line(m, X):  # the regression's own scale, before the 0 to 1 squeeze
    return ((X - m["mean"]) / m["sd"]) @ np.array(m["coef"]) + m["b"]


def p1(v):
    return 1 / (1 + np.exp(-v))


for part, judged in (("persistent", "persistent"), ("deep", "deep"), ("persistent on both keys", "together")):
    ours, keys, rows = inp["deep" if part == "deep" else "persistent"], KEYS[judged], []
    for w in W:
        tr, te = win != w, np.flatnonzero(win == w)

        def score(v, te=te, keys=keys):
            return float(np.nanmean([M.auc(v[k[te]], y[te][k[te]]) for y, k in keys]))

        X = np.column_stack([wx, ours])
        a, b = [S.fit(wx[k & tr], y[k & tr]) for y, k in keys], [S.fit(X[k & tr], y[k & tr]) for y, k in keys]
        A = np.column_stack([np.ones(len(wx)), wx])
        fit = A[te] @ np.linalg.lstsq(A[tr], ours[tr], rcond=None)[0]
        rest, n = ours[te] - fit, len(te)

        def both(o, te=te, b=b):
            return score(sum(p1(line(m, np.column_stack([wx[te], o]))) for m in b))

        own, weather = both(ours[te]), score(sum(p1(line(m, wx[te])) for m in a))
        day, moved = d[te], []
        span = day[-1] - day[0] + 1
        for s in range(21, span - 20, 7):  # wrap in days, so gaps in the bulletins do not shorten the move
            at = day[0] + (day - day[0] + s) % span
            moved.append(both(fit + np.interp(at, day, rest)))
        flat = both(np.full(n, ours[te].mean()))
        only = score(sum(p1(line(ma, wx[te]) + mb["coef"][-1] * (ours[te] - mb["mean"][-1]) / mb["sd"][-1]) for ma, mb in zip(a, b, strict=True)))
        rows.append({"winter": int(w), "weather": weather, "with ours": own, "gain": own - weather, "timing gain": own - float(np.mean(moved)),
                     "moved beaten": float(np.mean(own > np.array(moved))),
                     "from daily number": ((own - flat) + (only - weather)) / 2, "from weights": ((flat - weather) + (own - only)) / 2,
                     "daily change": float(np.mean(np.abs(np.diff(ours[te])))), "spread of the rest": float(rest.std()),
                     "explained by weather": float(1 - rest.var() / ours[te].var()), "depth m": float(wx[te, 0].mean()),
                     "yes days": [int(y[te][k[te]].sum()) for y, k in keys]})
    g = np.array([r["timing gain"] for r in rows])
    rng = np.random.default_rng(5)
    draws = g[rng.integers(len(g), size=(2000, len(g)))].mean(1)
    new = np.array([r["winter"] >= 2023 for r in rows])
    avg = lambda k, u, rows=rows: round(float(np.mean([r[k] for r, t in zip(rows, u, strict=True) if t])), 3) if u.any() else None  # noqa: E731
    out[part] = {"timing gain": round(float(g.mean()), 3), "range": np.percentile(draws, [5, 95]).round(3).tolist(), "winters above zero": f"{(g > 0).sum()} of {len(g)}",
                 "averages": {k: {"older": avg(k, ~new), "new": avg(k, new)} for k in rows[0] if k not in ("winter", "yes days")},
                 "winters": [{k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()} for r in rows]}
Path(sys.argv[4]).write_text(json.dumps(out, indent=1))
for part, v in out.items():
    print(part, {k: v[k] for k in ("timing gain", "range", "winters above zero")})
    print("   ", v["averages"])
    print("   ", [(r["winter"], r["gain"], r["timing gain"]) for r in v["winters"]])
