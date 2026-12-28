"""The locked measure scored once on a neighbouring region's bulletins (test-card-8-jasper.md). The frozen numbers are only read.
usage: python neighbour.py FEATURES_NPZ LABELS_CSV BANFF_NPZ BANFF_CSV FROZEN_JSON OUT_JSON

Beside the frozen numbers, the same recipe refitted on Banff without the winter being judged, since the frozen ones saw Banff's bulletins
of the same winters. Research only: decision support, not an avalanche forecast."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import evolve as E  # noqa: E402
import measure as M  # noqa: E402
import spring as S  # noqa: E402


def place(npz, csv, genes):
    E.D.clear()
    sys.argv[1:3] = [npz, csv]
    E.load()
    D = dict(E.D)
    k = D["keys"]
    return D["winter"], D["lab"]["d"].to_numpy(), S.inputs(D, genes), {p: k[p] for p in S.PARTS} | {
        "together": [(a[0] | b[0], a[1]) for a, b in zip(k["persistent"], k["deep"], strict=True)]}


def number(mods, inp, p, kind, ours=None):
    if p == "together":
        return number(mods, inp, "persistent", kind) + number(mods, inp, "deep", kind)
    X = inp["wx"] if kind == "weather" else np.column_stack([inp["wx"], inp[p] if ours is None else ours])
    return sum(S.read(m, X) for m in mods[p][kind])


if __name__ == "__main__":
    a = sys.argv[1:]
    frozen = json.loads(Path(a[4]).read_text())
    win, d, inp, keys = place(a[0], a[1], frozen["genes"])
    bwin, _, binp, bkeys = place(a[2], a[3], frozen["genes"])
    assert max(win.max(), bwin.max()) <= 2021, "only the winters on the card"
    W = [w for w in np.unique(win) if (win == w).sum() >= 90]
    fits = {"locked": {w: frozen["models"] for w in W}, "winter hidden": {w: S.models(binp, bkeys, bwin != w) for w in W}}

    def score(v, i, p):
        s = [M.auc(v[i][k[i]], y[i][k[i]]) for y, k in keys[p]]
        return np.nan if np.isnan(s).all() else float(np.nanmean(s))

    rng, blocks = np.random.default_rng(5), []
    for w in W:
        i = np.flatnonzero(win == w)
        blocks.append([i[d[i] // 7 == t] for t in np.unique(d[i] // 7)])
    draws = [[np.concatenate([b[t] for t in rng.integers(len(b), size=len(b))]) for b in blocks] for _ in range(2000)]
    out = {"days": {int(w): int((win == w).sum()) for w in np.unique(win)}}
    for p in ("persistent", "deep", "together"):
        for name, mods in fits.items():
            v = {w: {k: number(mods[w], inp, p, k) for k in ("weather", "combined")} for w in W}
            rows = {int(w): {k: score(v[w][k], np.flatnonzero(win == w), p) for k in v[w]} for w in W}
            g = np.array([r["combined"] - r["weather"] for r in rows.values()])
            dist = [np.nanmean([score(v[w]["combined"], i, p) - score(v[w]["weather"], i, p) for w, i in zip(W, dr, strict=True)]) for dr in draws]
            out[f"{p}, {name}"] = {"weather": np.nanmean([r["weather"] for r in rows.values()]), "combined": np.nanmean([r["combined"] for r in rows.values()]),
                                   "gain": np.nanmean(g), "range": np.nanpercentile(dist, [5, 95]).tolist(), "ahead": int((g > 0).sum()), "gains": dict(zip(rows, g, strict=True))}
        out[f"{p}, yes days"] = {int(w): [int(y[(win == w) & k].sum()) for y, k in keys[p]] for w in W}
    A, B, old = np.column_stack([np.ones(len(win)), inp["wx"]]), np.column_stack([np.ones(len(bwin)), binp["wx"]]), bwin <= 2021
    for p in S.PARTS:
        line, loss = np.linalg.lstsq(B[old], binp[p][old], rcond=None)[0], {}
        for w in W:
            te = np.flatnonzero(win == w)
            sub, day = {k: x[te] for k, x in inp.items()}, d[te]
            fit = (A @ line)[te]
            rest, span = sub[p] - fit, day[-1] - day[0] + 1

            def at(o, te=te, sub=sub, p=p):
                v = np.zeros(len(win))
                v[te] = number(frozen["models"], sub, p, "combined", o)
                return score(v, te, p)

            loss[int(w)] = at(sub[p]) - np.mean([at(fit + np.interp(day[0] + (day - day[0] + s) % span, day, rest)) for s in range(21, span - 20, 7)])
        out[f"{p}, lost when moved to other days"] = {"mean": np.nanmean(list(loss.values())), "above zero": sum(x > 0 for x in loss.values()), "by winter": loss}
    tidy = lambda x: {k: tidy(v) for k, v in x.items()} if isinstance(x, dict) else [tidy(v) for v in x] if isinstance(x, list) else round(float(x), 3)  # noqa: E731
    Path(a[5]).write_text(json.dumps(tidy(out), indent=1))
    for k, v in tidy(out).items():
        print(k, v)
