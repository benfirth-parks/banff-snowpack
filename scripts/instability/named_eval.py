"""Rockies model step 5 (ADR-193): does each number flag the weak layer the bulletin names? For each plot-day with a
named layer (burial date), the layer's depth in Carver's column is the snow laid down since that date. A hit: the
number's weakest layer below ski depth is within 10 cm of a named layer. Then a Rockies version trained on pits AND
named layers, one winter held out.
usage: python named_eval.py DATA_DIRS DAILY_CSV OUT_DIR DAILY_DIR NAMED_JSONL"""
import json, sys
from collections import defaultdict
from datetime import datetime, timedelta, date
from pathlib import Path
import numpy as np
args = list(sys.argv)
sys.argv = args[:4]
exec(open(str(Path(__file__).with_name("train.py"))).read().split('if __name__')[0])
from sklearn.linear_model import LogisticRegression
ddir, named_f = Path(args[4]), Path(args[5])
BAD = {"2022-2023"}  # the archive repeats one November bulletin all that winter
TOL = 0.10
named = {}
for l in open(named_f):
    r = json.loads(l)
    if r["layers"]:
        named[r["date"]] = r["layers"]

cols = []
for f in sorted(ddir.glob("*.json")):
    d = json.loads(f.read_text())
    if d["season"] in BAD:
        continue
    for t, feat in d["days"].items():
        if not t.endswith("T18") or t[:10] not in named or not feat["top_m"]:
            continue
        t0 = datetime.fromisoformat(t + ":00")
        age = np.array([np.nan if v is None else v for v in feat["age_h"]], float)
        birth = np.array([t0 - timedelta(hours=float(a)) if np.isfinite(a) else t0 for a in age])
        top = np.array(feat["top_m"]); bot = np.array(feat["bottom_m"]); hs = float(bot[-1])
        depths = []
        for ly in named[t[:10]]:
            bur = datetime.fromisoformat(ly["buried"]) + timedelta(hours=12)
            newer = np.array([b > bur for b in birth])
            dep = float(np.sum((bot - top)[newer]))
            if 0.05 < dep < hs - 0.02:
                depths.append(dep)
        if depths:
            cols.append({"plot": d["plot"], "season": d["season"], "date": t[:10], "f": feat, "X": matrix(feat),
                         "named": depths, "top": top, "bot": bot,
                         "below": np.array(feat["below_pk"]) > 0})
print(len(cols), "plot-days with a named layer inside the column", flush=True)


def near(c):
    return np.array([any(t - TOL <= d <= b + TOL for d in c["named"]) for t, b in zip(c["top"], c["bot"])])


def hits(c, vals, way):
    m = c["below"] & np.isfinite(vals)
    if not m.any():
        return None
    v = vals.copy(); v[~m] = np.nan
    best = np.nanmin(v) if way == "low" else np.nanmax(v)
    tied = np.where(v == best)[0]
    nr = near(c)
    th = (c["bot"] - c["top"])
    return float(np.average(nr[tied], weights=th[tied])), float(np.sum(th[m & nr]) / np.sum(th[m]))


seasons = sorted({c["season"] for c in cols})
res = defaultdict(list)
for w in seasons:
    te = [c for c in cols if c["season"] == w]
    # pits-only models (fixed in advance), and pits + named layers
    X, Y = [], []
    for c in pits:
        if meta[c]["season"] != w:
            y, keep = labels(c, prof[c], "all"); X.append(Xc[c][keep]); Y.append(y[keep])
    npit = sum(len(y) for y in Y)
    Xp, Yp = np.vstack(X), np.concatenate(Y)
    mdl = {"rockies_pits": make("logistic", ).fit(Xp, Yp)}
    nX, nY = [], []
    for c in cols:
        if c["season"] != w and c["below"].any():
            nX.append(c["X"][c["below"]]); nY.append(near(c)[c["below"]].astype(float))
    nX, nY = np.vstack(nX), np.concatenate(nY)
    Xa = np.vstack([Xp, nX]); Ya = np.concatenate([Yp, nY])
    Wa = np.concatenate([np.ones(len(Yp)), np.full(len(nY), npit / len(nY))])
    mu, sd = Xa.mean(0), Xa.std(0) + 1e-9
    lr = LogisticRegression(C=0.3, max_iter=3000, class_weight="balanced").fit((Xa - mu) / sd, Ya, sample_weight=Wa)
    for c in te:
        P = {k: m.predict_proba(c["X"])[:, 1] for k, m in mdl.items()}
        P["rockies_pits_named"] = lr.predict_proba((c["X"] - mu) / sd)[:, 1]
        f = c["f"]
        series = {"sk38": (np.array([np.nan if v is None else v for v in f["sk38"]]), "low"),
                  "depth_only": (np.array([np.nan if v is None else v for v in f["depth_only"]]), "low"),
                  "swiss": (np.array([np.nan if v is None else v for v in f["punstable"]]), "high"),
                  **{k: (v, "high") for k, v in P.items()}}
        row = {"season": w, "plot": c["plot"], "date": c["date"]}
        for k, (v, way) in series.items():
            h = hits(c, v, way)
            if h:
                row[k], row["chance"] = h
        res[w].append(row)
    print(w, len(te), flush=True)

rows = [r for w in res for r in res[w] if "chance" in r]
names = ["chance", "depth_only", "sk38", "swiss", "rockies_pits", "rockies_pits_named"]
out = {"plot_days": len(rows), "winters": len(seasons)}
rng = np.random.default_rng(0)
byw = defaultdict(list)
for r in rows:
    byw[r["season"]].append(r)
ws = sorted(byw)
for n in names:
    out[n] = float(np.mean([r[n] for r in rows if n in r]))
for n in names:
    if n not in ("chance", "sk38"):
        d = [np.mean([r[n] - r["sk38"] for r in byw[w] if n in r]) for w in ws]
        boots = [np.mean([r[n] - r["sk38"] for w in rng.choice(ws, len(ws)) for r in byw[w] if n in r]) for _ in range(1000)]
        out[n + "_vs_sk38"] = {"diff": out[n] - out["sk38"], "lo": float(np.percentile(boots, 5)),
                               "hi": float(np.percentile(boots, 95)), "winters_better": int(sum(x > 0 for x in d)),
                               "winters": len(ws)}
Path(args[3]).mkdir(parents=True, exist_ok=True)
(Path(args[3]) / "named_results.json").write_text(json.dumps(out, indent=1))
(Path(args[3]) / "named_rows.json").write_text(json.dumps(rows))
print(json.dumps(out, indent=1))
