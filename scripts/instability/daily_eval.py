"""Rockies model step 4: the pit-trained layer models (one winter held out) on Carver's daily 18 UTC columns, scored
against Avalanche Canada bulletins (Banff Yoho Kootenay); a day model trained on bulletins, winter held out.
usage: python daily_eval.py DATA_DIR DAILY_DIR DAILY_CSV OUT_DIR"""
import csv, json, sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
import numpy as np

args = list(sys.argv)
sys.argv = [args[0], args[1], args[3], args[4]]
exec(open(str(Path(__file__).with_name("train.py"))).read().split('if __name__')[0])
ddir, daily_csv, out = Path(args[2]), Path(args[3]), Path(args[4])
out.mkdir(parents=True, exist_ok=True)
from sklearn.linear_model import LogisticRegression

bull = {r["date"]: r for r in csv.DictReader(open(daily_csv)) if r["area"] == "BYK"}
PARK_LOCKED = {"2022-2023"}  # the Parker lab's own locked list starts here: kept out
MODELS = [("logistic", "easy_sudden"), ("forest", "all")]

cols = []  # (plot, season, day, f)
for f in sorted(ddir.glob("*.json")):
    d = json.loads(f.read_text())
    for t, feat in d["days"].items():
        if t.endswith("T18"):
            if not (d["plot"] == "parker_ridge" and d["season"] in PARK_LOCKED):
                cols.append((d["plot"], d["season"], t[:10], feat))
print(len(cols), "daily columns", flush=True)
seasons = sorted({c[1] for c in cols})


def dayfeat(feat, P):
    f = {k: np.array([np.nan if v is None else v for v in feat[k]], float) for k in ("top_m", "sk38", "punstable",
         "below_pk", "age_h", "rho", "dz", "is_FC", "is_DH", "is_SH", "hs")}
    below = f["below_pk"] > 0
    young = f["age_h"] < 72
    r = {"hs": f["hs"][0] if len(f["hs"]) else 0.0, "new72_kg": float(np.sum((f["rho"] * f["dz"])[young])),
         "pers_below": float(np.sum(((f["is_FC"] + f["is_DH"] + f["is_SH"]) * f["dz"])[below]))}
    if not below.any():
        return None
    r["sk38"] = -float(np.nanmin(f["sk38"][below])); r["punstable"] = float(np.nanmax(f["punstable"][below]))
    for k, p in P.items():
        pb = p[below]
        r[k] = float(pb.max()); r[k + "_sum"] = float(np.sum(pb * f["dz"][below]))
        r[k + "_depth"] = float(f["top_m"][below][pb.argmax()])
    return r


rows = []
for w in seasons:
    if not any(c[1] == w for c in cols):
        continue
    mdl = {}
    for kind, which in MODELS:
        X, Y = [], []
        for c in pits:
            if meta[c]["season"] == w:
                continue
            y, keep = labels(c, prof[c], which)
            X.append(Xc[c][keep]); Y.append(y[keep])
        mdl[f"{kind}_{which}"] = make(kind).fit(np.vstack(X), np.concatenate(Y))
    for plot, s, day, feat in cols:
        if s != w or not feat["top_m"]:
            continue
        b0 = bull.get(day); b1 = bull.get((date.fromisoformat(day) + timedelta(days=1)).isoformat())
        if not b0:
            continue
        Xd = matrix(feat)
        P = {k: m.predict_proba(Xd)[:, 1] for k, m in mdl.items()}
        r = dayfeat(feat, P)
        if r is None:
            continue
        r |= {"plot": plot, "season": s, "date": day,
              "slab2": int(b0["slab_size2"] == "1" or bool(b1 and b1["slab_size2"] == "1")),
              "persistent": int(b0["persistent_problem"] == "1" or b0["deep_persistent_problem"] == "1"),
              "danger3": int((b0["danger_tln"] or b0["danger_alp"] or "0") >= "3")}
        rows.append(r)
    print(w, len(rows), flush=True)

# day model on bulletins, one winter held out (features fixed in advance)
DAYF = ["forest_all", "forest_all_sum", "logistic_easy_sudden", "logistic_easy_sudden_sum", "sk38", "punstable",
        "hs", "new72_kg", "pers_below"]
for target in ("slab2", "persistent", "danger3"):
    for w in seasons:
        tr = [r for r in rows if r["season"] != w]; te = [r for r in rows if r["season"] == w]
        if not te:
            continue
        X = np.array([[r[k] for k in DAYF] for r in tr]); mu, sd = X.mean(0), X.std(0) + 1e-9
        m = LogisticRegression(C=0.3, max_iter=2000).fit((X - mu) / sd, [r[target] for r in tr])
        for r in te:
            r["day_" + target] = float(m.predict_proba(((np.array([r[k] for k in DAYF]) - mu) / sd)[None])[0, 1])

res = {"days": len(rows), "by_target": {}, "days_by_plot": {p: sum(r["plot"] == p for r in rows) for p in {r["plot"] for r in rows}}}
rng = np.random.default_rng(0)
for target in ("slab2", "persistent", "danger3"):
    tres = {"positives": sum(r[target] for r in rows)}
    byw = defaultdict(list)
    for r in rows:
        byw[r["season"]].append(r)
    ws = sorted(byw)
    for k in ["sk38", "punstable", "forest_all", "forest_all_sum", "logistic_easy_sudden", "logistic_easy_sudden_sum",
              "new72_kg", "hs", "day_" + target]:
        boots = []
        for _ in range(500):
            rs = [r for w in rng.choice(ws, len(ws)) for r in byw[w]]
            p = [r[k] for r in rs if r[target]]; n = [r[k] for r in rs if not r[target]]
            if p and n:
                boots.append(auc(p, n))
        tres[k] = {"auc": auc([r[k] for r in rows if r[target]], [r[k] for r in rows if not r[target]]),
                   "lo": float(np.percentile(boots, 5)), "hi": float(np.percentile(boots, 95))}
    res["by_target"][target] = tres
(out / "daily_results.json").write_text(json.dumps(res, indent=1))
(out / "daily_rows.json").write_text(json.dumps(rows))
print(json.dumps(res, indent=1))
