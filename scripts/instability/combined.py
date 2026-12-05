"""Rockies model try 2: one layer model trained on pit breaks AND bulletin days together (each layer below ski depth
on a day takes the day's label, weighted so days and pits count equally), one winter held out; day score = max layer.
Compared with weather only (depth + new snow) on the same days, and on the pits. usage: python combined.py DATA_DIRS DAILY_CSV OUT_DIR DAILY_DIR"""
import json, sys
from collections import defaultdict
from pathlib import Path
import numpy as np
args = list(sys.argv)
sys.argv = args[:4]  # DATA_DIRS DAILY_CSV OUT_DIR, as train.py
exec(open(str(Path(__file__).with_name("train.py"))).read().split('if __name__')[0])
from sklearn.linear_model import LogisticRegression
rows = json.load(open(Path(args[3]) / "daily_rows.json"))
lab = {(r["plot"], r["date"]): r for r in rows}
daycols = []
for f in sorted(Path(args[4]).glob("*.json")):
    d = json.loads(f.read_text())
    for t, feat in d["days"].items():
        if t.endswith("T18") and (d["plot"], t[:10]) in lab and feat["top_m"]:
            daycols.append((d["season"], lab[(d["plot"], t[:10])], matrix(feat), np.array(feat["below_pk"]) > 0))
print(len(daycols), flush=True)
TARGET = "slab2"
seasons = sorted({c[0] for c in daycols})
preds_day, preds_pit = {}, {}
for w in sorted(set(winters) | set(seasons)):
    X, Y, W = [], [], []
    for c in pits:
        if meta[c]["season"] != w:
            y, keep = labels(c, prof[c], "all"); X.append(Xc[c][keep]); Y.append(y[keep]); W.append(np.full(keep.sum(), 1.0))
    npit = sum(len(y) for y in Y)
    dX, dY = [], []
    for s, r, Xd, below in daycols:
        if s != w and below.any():
            dX.append(Xd[below]); dY.append(np.full(below.sum(), r[TARGET], float))
    nday = sum(len(y) for y in dY)
    X += dX; Y += dY; W += [np.full(len(y), npit / max(nday, 1)) for y in dY]
    X, Y, W = np.vstack(X), np.concatenate(Y), np.concatenate(W)
    mu, sd = X.mean(0), X.std(0) + 1e-9
    m = LogisticRegression(C=0.3, max_iter=3000).fit((X - mu) / sd, Y, sample_weight=W)
    for i, (s, r, Xd, below) in enumerate(daycols):
        if s == w and below.any():
            preds_day[i] = float(m.predict_proba((Xd[below] - mu) / sd)[:, 1].max())
    for c in prof:
        if meta[c]["season"] == w:
            preds_pit[c] = m.predict_proba((Xc[c] - mu) / sd)[:, 1]
    print(w, flush=True)
prow, names = score({"combined": preds_pit})
print(json.dumps(summary(prow, names, "all"), indent=0)[:900])
idx = sorted(preds_day)
y = np.array([daycols[i][1][TARGET] for i in idx]); p = np.array([preds_day[i] for i in idx])
print("days", len(idx), "combined max AUC", auc(p[y == 1], p[y == 0]))
for tg in ("danger3", "persistent"):
    yy = np.array([daycols[i][1][tg] for i in idx]); print(tg, auc(p[yy == 1], p[yy == 0]))
json.dump({"day_auc_slab2": auc(p[y == 1], p[y == 0])}, open(Path(args[3]) / "combined.json", "w"))
