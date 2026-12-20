"""Refining the snowpack questions of the deep slab flags (ADR-247): versions of the "softer" and depth rules, picked
on the first five bulletin winters (2012-13 to 2016-17) and tested once on the next five (2017-18 to 2021-22).
usage: python scripts/deep_slab/refine.py DAILY_DIR BULLETIN_CSV OUT_JSON

Re-reads the saved profile rows of scripts/deep_slab/daily.py (no model runs); the weather answers are unchanged."""
import csv
import itertools
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

from snowagent.web import deep_slab as ds

daily, bull_csv, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
BANFF = ("bow_summit", "goats_eye", "simpson")
DEV = {f"{y}-{y + 1}" for y in range(2012, 2017)}
WX = ("loading", "rain", "warming", "cooling", "no_freeze", "sun")
rng = np.random.default_rng(0)

bull = {}
for r in csv.DictReader(open(bull_csv)):
    if r["area"] == "BYK":
        bull[r["date"]] = int(r["type"] == "deeppersistentslab" and r["lik_hi"] not in ("", None) and int(r["lik_hi"]) >= 3)


def season_of(d):
    y = int(d[:4]) - (int(d[5:7]) < 8)
    return f"{y}-{y + 1}"


DAYS = defaultdict(list)  # date -> [(rows, hs, weather points)]
for f in sorted(daily.glob("*.json")):
    d = json.loads(f.read_text())
    if d["plot"] in BANFF:
        for day, v in d["days"].items():
            if day in bull and v["hs"] >= 30:
                DAYS[day].append((v["L"], v["hs"], sum(ds.POINTS[k] for k in WX if v["answers"][k])))
DATES = sorted(DAYS)
Y = np.array([bull[d] for d in DATES])
S = np.array([season_of(d) for d in DATES])
IS_DEV = np.array([s in DEV for s in S])


def sums(depth_cm, depth_frac, softer, step):
    """Each day's highest plot sum under one version of the rules."""
    res = []
    for d in DATES:
        best = 0
        for rows, hs, wx in DAYS[d]:
            lim = min(depth_cm, depth_frac * hs) if depth_frac else depth_cm
            ans, _layer = ds.snowpack_answers(rows, lim, softer=softer, step=step)
            best = max(best, wx + sum(ds.POINTS[k] for k in ("weak_layer", "softer", "crust_bed") if ans[k]))
        res.append(best)
    return np.array(res, float)


def auc(m, s):
    return float(roc_auc_score(Y[m], s[m]))


def boot(m, a, b, n=2000):
    ws = sorted(set(S[m]))
    idx = {w: np.where(m & (S == w))[0] for w in ws}
    g = []
    for _ in range(n):
        pick = np.concatenate([idx[w] for w in rng.choice(ws, len(ws))])
        if 0 < Y[pick].sum() < len(pick):
            g.append(roc_auc_score(Y[pick], a[pick]) - roc_auc_score(Y[pick], b[pick]))
    return [round(float(np.percentile(g, q)), 3) for q in (5, 50, 95)]


if __name__ == "__main__":
    grid = list(itertools.product((80.0, 60.0), (0.0, 0.5, 0.6), ("below", "above", "either"), (1.0, 0.67, 0.34)))
    base = sums(80.0, 0.0, "below", 1.0)
    rows = []
    for depth_cm, frac, softer, step in grid:
        s = sums(depth_cm, frac, softer, step)
        rows.append({"depth_cm": depth_cm, "depth_frac": frac, "softer": softer, "step": step,
                     "dev_auc": round(auc(IS_DEV, s), 4), "softer_days_dev": None, "_s": s})
    rows.sort(key=lambda r: -r["dev_auc"])
    pick = rows[0]
    s = pick["_s"]
    test = ~IS_DEV
    res = {"dev_winters": sorted(DEV), "test_winters": sorted(set(S[test])), "days": {"dev": int(IS_DEV.sum()), "test": int(test.sum())},
           "yes": {"dev": int(Y[IS_DEV].sum()), "test": int(Y[test].sum())},
           "first_build": {"dev_auc": round(auc(IS_DEV, base), 4), "test_auc": round(auc(test, base), 4)},
           "picked": {k: v for k, v in pick.items() if not k.startswith("_")} | {
               "test_auc": round(auc(test, s), 4), "test_gain_vs_first_build": boot(test, s, base),
               "test_by_sum": {int(k): {"days": int((test & (s == k)).sum()), "share_yes": round(float(Y[test & (s == k)].mean()), 3)}
                               for k in sorted(set(s[test]))},
               "test_by_winter": {w: {"picked": round(auc(test & (S == w), s), 2), "first": round(auc(test & (S == w), base), 2)}
                                  for w in sorted(set(S[test])) if 0 < Y[test & (S == w)].sum()},
               "all_by_sum": {int(k): {"days": int((s == k).sum()), "share_yes": round(float(Y[s == k].mean()), 3)} for k in sorted(set(s))}},
           "dev_table": [{k: v for k, v in r.items() if not k.startswith("_") and v is not None} for r in rows]}
    out.write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v for k, v in res.items() if k != "dev_table"}, indent=1))
    for r in res["dev_table"][:8] + res["dev_table"][-3:]:
        print(r)
