"""Deep slab flags against Avalanche Canada's public bulletins (ADR-246).
usage: python scripts/deep_slab/evaluate.py DAILY_DIR BULLETIN_CSV OUT_DIR

DAILY_DIR: scripts/deep_slab/daily.py output. BULLETIN_CSV: one row per area and day with the persistent / deep
persistent problem (type, lik_hi), from the saved archive (2012-13 to 2021-22; 2022-23 is unusable). Banff plots are
scored against Banff-Yoho-Kootenay, one regional value a day (the highest sum of the three plots); Parker Ridge
against Jasper. Every fitted number is made with one winter held out and scored on that winter."""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score

from snowagent.web import deep_slab as ds

daily, bull_csv, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
BANFF = ("bow_summit", "goats_eye", "simpson")
FLAGS = [k for k in ds.POINTS if k not in ds.OPEN]
rng = np.random.default_rng(0)

bull = {}
for r in csv.DictReader(open(bull_csv)):
    deep = r["type"] == "deeppersistentslab"
    lik = int(r["lik_hi"]) if r["lik_hi"] else 0
    bull[(r["area"], r["date"])] = {"deep": int(deep), "deep_likely": int(deep and lik >= 3),
                                    "pers": int(r["has_pers"]), "rated": r["danger_tln"] not in ("norating", "", None)}


def season_of(d):
    y = int(d[:4]) - (int(d[5:7]) < 8)
    return f"{y}-{y + 1}"


def load(plots, area):
    """One row per day: the plots' highest sum, each flag if any plot has it, and the plain-weather baseline."""
    by = defaultdict(list)
    for f in sorted(daily.glob("*.json")):
        d = json.loads(f.read_text())
        if d["plot"] in plots:
            for day, v in d["days"].items():
                if (area, day) in bull and v["hs"] >= 30:
                    by[day].append(v)
    rows = []
    for day in sorted(by):
        vs = by[day]
        b = bull[(area, day)]
        top = max(vs, key=lambda v: v["sum"])
        top["numbers"]
        rows.append({"date": day, "season": season_of(day), **b, "sum": top["sum"],
                     "snowpack": max(v["groups"]["snowpack"] for v in vs), "weather": max(v["groups"]["weather"] for v in vs),
                     **{k: int(any(v["answers"][k] for v in vs)) for k in FLAGS},
                     "hs": float(np.mean([v["hs"] for v in vs])),
                     "snow3d": float(np.mean([v["numbers"].get("snow_cm_3d") or 0.0 for v in vs])),
                     "snow7d": float(np.mean([v["numbers"].get("snow_cm_7d") or 0.0 for v in vs])),
                     "tmax": float(np.mean([v["numbers"].get("tmax_c") or 0.0 for v in vs])),
                     "doy": (np.datetime64(day) - np.datetime64(f"{season_of(day)[:4]}-10-01")).astype(int) / 100.0})
    return rows


def auc(y, s):
    return float(roc_auc_score(y, s)) if 0 < sum(y) < len(y) else float("nan")


def lowo(rows, cols, label):
    """Held-out probability per row from a logistic model on ``cols``, one winter out at a time."""
    X = np.array([[r[c] for c in cols] for r in rows], dtype=float)
    y = np.array([r[label] for r in rows])
    s = np.array([r["season"] for r in rows])
    p = np.full(len(rows), np.nan)
    for w in sorted(set(s)):
        tr, te = s != w, s == w
        if y[tr].min() == y[tr].max():
            p[te] = y[tr].mean()
            continue
        mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9
        m = LogisticRegression(C=1.0, max_iter=2000).fit((X[tr] - mu) / sd, y[tr])
        p[te] = m.predict_proba((X[te] - mu) / sd)[:, 1]
    return p


def boot_gain(rows, label, a, b, n=2000):
    """AUC(a) - AUC(b) with winters resampled: the middle 90%."""
    s = np.array([r["season"] for r in rows])
    y = np.array([r[label] for r in rows])
    ws = sorted(set(s))
    idx = {w: np.where(s == w)[0] for w in ws}
    gains = []
    for _ in range(n):
        pick = np.concatenate([idx[w] for w in rng.choice(ws, len(ws))])
        if 0 < y[pick].sum() < len(pick):
            gains.append(roc_auc_score(y[pick], a[pick]) - roc_auc_score(y[pick], b[pick]))
    return [round(float(np.percentile(gains, q)), 3) for q in (5, 50, 95)]


def brier_skill(y, p, s):
    """Brier skill against each held-out winter's training-winters base rate."""
    y, p = np.asarray(y, float), np.asarray(p, float)
    ref = np.array([y[s != w].mean() for w in s])
    return float(1 - np.mean((p - y) ** 2) / np.mean((ref - y) ** 2))


def study(rows, name):
    res = {"days": len(rows), "winters": sorted({r["season"] for r in rows})}
    s = np.array([r["season"] for r in rows])
    summ = np.array([r["sum"] for r in rows], float)
    for label in ("deep", "deep_likely"):
        y = np.array([r[label] for r in rows])
        base = ["hs", "snow3d", "snow7d", "tmax", "doy"]
        p_base = lowo(rows, base, label)
        p_flag = lowo(rows, FLAGS, label)
        p_both = lowo(rows, base + FLAGS, label)
        p_sum = lowo(rows, ["sum"], label)
        p_groups = lowo(rows, ["snowpack", "weather"], label)
        r = {"days_yes": int(y.sum()), "share_yes": round(float(y.mean()), 3),
             "auc": {"paper_sum": round(auc(y, summ), 3), "snowpack_points": round(auc(y, [q["snowpack"] for q in rows]), 3),
                     "weather_points": round(auc(y, [q["weather"] for q in rows]), 3),
                     "plain_weather_fit": round(auc(y, p_base), 3), "flags_refit": round(auc(y, p_flag), 3),
                     "plain_weather_plus_flags": round(auc(y, p_both), 3)},
             "gain_sum_vs_plain_weather": boot_gain(rows, label, summ, p_base),
             "gain_flags_added_to_plain_weather": boot_gain(rows, label, p_both, p_base),
             "winters_sum_beats_plain": f"{sum(auc(y[s == w], summ[s == w]) > auc(y[s == w], p_base[s == w]) for w in set(s) if 0 < y[s == w].sum() < (s == w).sum())}"
                                         f" of {sum(1 for w in set(s) if 0 < y[s == w].sum() < (s == w).sum())}",
             "brier_skill": {"sum_table": round(brier_skill(y, p_sum, s), 3), "two_groups": round(brier_skill(y, p_groups, s), 3),
                             "plain_weather": round(brier_skill(y, p_base, s), 3),
                             "plain_weather_plus_flags": round(brier_skill(y, p_both, s), 3)},
             "by_sum": {int(k): {"days": int((summ == k).sum()), "share_yes": round(float(y[summ == k].mean()), 3)}
                        for k in sorted(set(summ))},
             "by_band": {b: {"days": int(m.sum()), "share_yes": round(float(y[m].mean()), 3) if m.any() else None}
                         for b, m in (("unlikely 0-5", summ < 6), ("possible 6-7", (summ >= 6) & (summ < 8)), ("likely 8+", summ >= 8))},
             "by_flag": {k: {"days_on": int(sum(q[k] for q in rows)),
                             "share_yes_on": round(float(np.mean([q[label] for q in rows if q[k]])), 3) if any(q[k] for q in rows) else None,
                             "share_yes_off": round(float(np.mean([q[label] for q in rows if not q[k]])), 3)} for k in FLAGS},
             "by_winter": {w: {"days": int((s == w).sum()), "yes": int(y[s == w].sum()),
                               "auc_sum": round(auc(y[s == w], summ[s == w]), 2), "auc_plain": round(auc(y[s == w], p_base[s == w]), 2)}
                           for w in sorted(set(s))}}
        res[label] = r
        for q, a_, b_ in zip(rows, p_sum, p_both, strict=False):
            q[f"p_sum_{label}"], q[f"p_both_{label}"] = round(float(a_), 3), round(float(b_), 3)
    (out / f"{name}.json").write_text(json.dumps(res, indent=1))
    with open(out / f"{name}_days.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return res


if __name__ == "__main__":
    for name, plots, area in (("banff", BANFF, "BYK"), ("parker", ("parker_ridge",), "JASPER")):
        rows = load(plots, area)
        if rows:
            r = study(rows, name)
            print(name, json.dumps(r, indent=1))
