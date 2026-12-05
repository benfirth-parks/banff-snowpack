"""Rockies instability model (ADR-192 option B), step 2: train on Carver's elements against the pits' test breaks,
one winter held out at a time; score with the lab's stability-check scorer; check on Avalanche Canada days.
usage: python train.py DATA_DIR DAILY_CSV OUT_DIR"""
import json, sys, csv
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

from snowagent.lab.services import stability as st

datas, daily_csv, out = [Path(x) for x in sys.argv[1].split(",")], Path(sys.argv[2]), Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
meta, where = {}, {}
for data in datas:
    for cid, m in json.loads((data / "meta.json").read_text())["cases"].items():
        meta[cid] = m; where[cid] = data
FEAT = ["top_m", "dz", "rho", "hard", "dhard_above", "dhard_below", "load", "slab_rho", "age_h", "T", "gbar", "fac",
        "dhp", "rnd", "wet_h", "frz", "new", "vdr", "tau", "sig", "stress_ratio", "gs", "sph", "rcflat", "sk38",
        "below_pk", "top_minus_pk", "hs", "rel_depth", "pers_above", "pers_below",
        "is_PP", "is_DF", "is_RG", "is_FC", "is_DH", "is_SH", "is_MF", "is_IF", "is_MFcr"]
LABEL_M = 0.05  # training label: element within 5 cm of a break (after stretching to the pit's depth)

prof = {}
for cid, m in meta.items():
    r = json.loads((where[cid] / "cases" / f"{cid}.json").read_text())
    if r["ok"] and r["f"]:
        prof[cid] = r["f"]
print(len(prof), "profiles")


def matrix(f):
    X = np.array([[np.nan if f[k][i] is None else f[k][i] for k in FEAT] for i in range(len(f["top_m"]))], float)
    return np.nan_to_num(X, nan=0.0)


def labels(cid, f, which):
    m = meta[cid]
    hs = f["hs"][0]
    s = m["pit_hs_m"] / hs if m["pit_hs_m"] and hs > 0.05 else 1.0
    br = [b for b in m["breaks"] if which == "all" or b["easy_sudden"]]
    top = np.array(f["top_m"]) * s; bot = np.array(f["bottom_m"]) * s
    floor = max(st.COLUMN_M, max((b["depth_m"] for b in m["breaks"]), default=0) + st.TOL_M)
    keep = top < floor
    y = np.array([any(t - LABEL_M <= b["depth_m"] <= bb + LABEL_M for b in br) for t, bb in zip(top, bot)], float)
    return y, keep


pits = [c for c in prof if meta[c]["breaks"]]
winters = sorted({meta[c]["season"] for c in pits})
Xc = {c: matrix(prof[c]) for c in prof}


def make(kind):
    if kind == "logistic":
        return make_pipeline(StandardScaler(), LogisticRegression(C=0.3, max_iter=2000, class_weight="balanced"))
    return RandomForestClassifier(n_estimators=300, min_samples_leaf=20, max_features=0.33, class_weight="balanced",
                                  n_jobs=4, random_state=0)


def lowo(kind, which):
    """Held-out winter's P per element, from a model trained on the other open winters."""
    pred = {}
    for w in winters:
        tr = [c for c in pits if meta[c]["season"] != w]
        X, Y = [], []
        for c in tr:
            y, keep = labels(c, prof[c], which)
            X.append(Xc[c][keep]); Y.append(y[keep])
        mdl = make(kind).fit(np.vstack(X), np.concatenate(Y))
        for c in prof:
            if meta[c]["season"] == w:
                pred[c] = mdl.predict_proba(Xc[c])[:, 1]
    return pred


def elements(c, extra):
    f = prof[c]
    out_ = []
    for i in range(len(f["top_m"])):
        d = {"top_m": f["top_m"][i], "bottom_m": f["bottom_m"][i], "density": f["rho"][i], "sk38": f["sk38"][i],
             "depth_only": f["depth_only"][i], "punstable": f["punstable"][i], "grain": None, "grain_class": None,
             "hardness": None, "grain_size_mm": None, "crack": None, "rta": None}
        for k, v in extra.items():
            d[k] = float(v[c][i])
        out_.append(d)
    return out_


def score(preds):
    names = ("sk38", "depth_only", "punstable", *preds)
    for k in preds:
        st.INDICATORS[k] = (k, "high", 0.5)
    st.ELEMENT_INDICATORS = names
    rows = []
    for c in pits:
        m = meta[c]
        model = {"snow_depth_m": prof[c]["hs"][0], "layers": [], "elements": elements(c, preds)}
        hs = model["snow_depth_m"]
        s = m["pit_hs_m"] / hs if m["pit_hs_m"] and hs > 0.05 else 1.0
        layers = st._slices([dict(x, top_m=x["top_m"] * s, bottom_m=x["bottom_m"] * s) for x in model["elements"]])
        r = {"case": c, "season": m["season"]}
        for sub, tg in (("all", st._breaks(m["breaks"])), ("easy_sudden", [b for b in st._breaks(m["breaks"]) if b.easy_sudden])):
            if tg:
                res = st._score_subset(layers, tg, names)
                if res:
                    r[sub] = {"chance": res["chance"], **{n: res[n]["hit"] for n in names if n in res},
                              **{n + "_depth": res[n]["weakest_depth_m"] for n in names if n in res}}
        rows.append(r)
    return rows, names


def summary(rows, names, sub, base="sk38"):
    sel = [r for r in rows if sub in r]
    res = {"n": len(sel), "chance": float(np.mean([r[sub]["chance"] for r in sel]))}
    byw = defaultdict(list)
    for r in sel:
        byw[r["season"]].append(r)
    rng = np.random.default_rng(0)
    ws = sorted(byw)
    for n in names:
        res[n] = float(np.mean([r[sub][n] for r in sel]))
        if n != base:
            d = {w: np.mean([r[sub][n] - r[sub][base] for r in byw[w]]) for w in ws}
            boots = []
            for _ in range(2000):
                pick = rng.choice(ws, len(ws))
                rs = [r for w in pick for r in byw[w]]
                boots.append(np.mean([r[sub][n] - r[sub][base] for r in rs]))
            res[n + "_vs_" + base] = {"diff": res[n] - res[base], "lo": float(np.percentile(boots, 5)),
                                      "hi": float(np.percentile(boots, 95)), "winters_better": int(sum(v > 0 for v in d.values())),
                                      "winters": len(ws)}
    return res


def auc(pos, neg):
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    allv = np.concatenate([pos, neg]); ranks = allv.argsort().argsort() + 1.0
    for v in np.unique(allv):
        m = allv == v; ranks[m] = ranks[m].mean()
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def avalanche(preds):
    daily = {(r["date"], r["area"]): r for r in csv.DictReader(open(daily_csv))}
    rows = []
    for c, m in meta.items():
        if c not in prof or "valid" not in m:
            continue
        d0 = date.fromisoformat(m["valid"][:10])
        days = [daily.get(((d0 + timedelta(days=k)).isoformat(), "BYK")) for k in (0, 1)]
        days = [x for x in days if x]
        if not days or m["season"] not in {f"{y}-{y+1}" for y in range(2012, 2023)}:
            continue
        f = prof[c]; below = np.array(f["below_pk"]) > 0
        if not below.any():
            continue
        r = {"case": c, "season": m["season"], "slab2": int(any(x["slab_size2"] == "1" for x in days)),
             "sk38": -min(np.array(f["sk38"])[below]), "punstable": max(np.array(f["punstable"])[below]),
             "depth_only": -min(np.array(f["depth_only"])[below])}
        for k, v in preds.items():
            r[k] = float(np.max(v[c][below]))
        rows.append(r)
    res = {"n": len(rows), "slab2_days": sum(r["slab2"] for r in rows)}
    rng = np.random.default_rng(0)
    for k in ["sk38", "depth_only", "punstable", *preds]:
        pos = [r[k] for r in rows if r["slab2"]]; neg = [r[k] for r in rows if not r["slab2"]]
        byw = defaultdict(list)
        for r in rows:
            byw[r["season"]].append(r)
        ws = sorted(byw); boots = []
        for _ in range(1000):
            rs = [r for w in rng.choice(ws, len(ws)) for r in byw[w]]
            p = [r[k] for r in rs if r["slab2"]]; n = [r[k] for r in rs if not r["slab2"]]
            if p and n:
                boots.append(auc(p, n))
        res[k] = {"auc": auc(pos, neg), "lo": float(np.percentile(boots, 5)), "hi": float(np.percentile(boots, 95))}
    return res, rows


if __name__ == "__main__":
    preds = {}
    for kind in ("logistic", "forest"):
        for which in ("all", "easy_sudden"):
            preds[f"{kind}_{which}"] = lowo(kind, which)
            print("trained", kind, which, flush=True)
    rows, names = score(preds)
    res = {"pits": {sub: summary(rows, names, sub) for sub in ("all", "easy_sudden")}}
    for area, pre in (("banff", ("BOW", "GOAT", "SIMP")), ("parker", ("PARK",))):
        sel = [r for r in rows if r["case"].startswith(pre)]
        if sel:
            res["pits_" + area] = {"all": summary(sel, names, "all")}
    res["avalanche"], arows = avalanche(preds)
    (out / "lowo_results.json").write_text(json.dumps(res, indent=1))
    (out / "lowo_rows.json").write_text(json.dumps(rows))
    np.savez_compressed(out / "lowo_preds.npz", **{f"{k}|{c}": v for k, d in preds.items() for c, v in d.items()})
    print(json.dumps(res, indent=1))
