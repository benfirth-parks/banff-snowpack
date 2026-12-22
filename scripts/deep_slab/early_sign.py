"""Early-winter sign for deep slab winters against the public bulletins (ADR-358; Marienthal et al. 2015).
usage: python scripts/deep_slab/early_sign.py RUNS_DIR BANFF_DAYS_CSV PARKER_DAYS_CSV OUT_JSON

RUNS_DIR: scripts/deep_slab/early_runs.py output (weather-only main model). *_DAYS_CSV: the bulletin rows saved by
scripts/deep_slab/evaluate.py (date, season, deep, deep_likely, pers). One value per winter: the label is the share
of bulletin days from 1 February to 30 April listing a deep persistent slab problem; every sign and baseline uses
days up to the cut-off only (31 December, 31 January). Winters are ranked (Spearman, exact-style permutation p in
the expected direction) and the label is predicted with one winter left out (straight line, mean absolute error)."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

runs, banff_csv, parker_csv, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4])
BANFF = ("bow_summit", "goats_eye", "simpson")
CUTS = {"dec31": "12-31", "jan31": "01-31"}
#        sign: expected direction of its link with the label
SIGNS = {"precip": -1, "depth": -1, "basal_facets": +1, "dh_index": +1, "bull_deep": +1, "bull_pers": +1}
rng = np.random.default_rng(0)


def cut_day(season: str, cut: str) -> str:
    y = int(season[:4])
    return f"{y if CUTS[cut] > '08' else y + 1}-{CUTS[cut]}"


def basal_share(rows: list[list]) -> float:
    """Facets and depth hoar in the lower half of the pack, as a share of the snow depth."""
    hs = float(rows[0][0])
    if hs <= 0:
        return 0.0
    thick = sum(min(float(r[0]), hs / 2) - float(r[1]) for r in rows
                if str(r[2])[:2] in ("FC", "DH") and not (len(r) > 7 and int(r[7] or 0) & 4) and float(r[1]) < hs / 2)
    return thick / hs


def plot_signs(f: Path, cut: str) -> dict | None:
    d = json.loads(f.read_text())
    y = int(d["season"][:4])
    end = cut_day(d["season"], cut)
    days = {k: v for k, v in d["days"].items() if f"{y}-11-01" <= k <= end}
    if end not in d["days"] or not days:
        return None
    hs = [v["hs"] for v in days.values() if "hs" in v]
    idx = [(0.0 - v["ta"]) / v["hs"] for v in days.values() if v.get("hs", 0) >= 10]
    last = d["days"][end]
    return {"precip": sum(v["psum"] for v in days.values()), "depth": float(np.mean(hs)) if hs else 0.0,
            "basal_facets": basal_share(last["L"]) if last.get("L") else 0.0,
            "dh_index": float(np.mean(idx)) if idx else 0.0}


def winters(plots: tuple[str, ...], csv: str) -> pd.DataFrame:
    b = pd.read_csv(csv)
    md = b.date.str[5:]
    rows = []
    for season, g in b.groupby("season"):
        late = g[(md[g.index] >= "02-01") & (md[g.index] <= "04-30")]
        if len(late) < 20:
            continue
        r = {"season": season, "label": late.deep.mean(), "label_likely": late.deep_likely.mean(), "late_days": len(late)}
        for cut in CUTS:
            early = g[g.date <= cut_day(season, cut)]
            r[f"bull_deep_{cut}"] = early.deep.mean() if len(early) else 0.0
            r[f"bull_pers_{cut}"] = early.pers.mean() if len(early) else 0.0
            per = [s for p in plots if (f := runs / f"{p}_{season[:4]}.json").is_file() and (s := plot_signs(f, cut))]
            for k in ("precip", "depth", "basal_facets", "dh_index"):
                r[f"{k}_{cut}"] = float(np.mean([s[k] for s in per])) if per else np.nan
        rows.append(r)
    return pd.DataFrame(rows)


def perm_p(x: np.ndarray, y: np.ndarray, sign: int, n: int = 200_000) -> float:
    """One-sided permutation p-value of the rank correlation in the expected direction."""
    obs = sign * spearmanr(x, y)[0]
    rx, ry = pd.Series(x).rank().to_numpy(), pd.Series(y).rank().to_numpy()
    rx, ry = (rx - rx.mean()) / rx.std(), (ry - ry.mean()) / ry.std()
    sims = np.array([sign * np.mean(rx * rng.permutation(ry)) for _ in range(n)])
    return float((np.sum(sims >= obs - 1e-12) + 1) / (n + 1))


def lowo_mae(x: np.ndarray | None, y: np.ndarray) -> float:
    """Mean absolute error with one winter left out: a straight line on ``x``, or the others' mean (``x`` None)."""
    err = []
    for i in range(len(y)):
        tr = np.arange(len(y)) != i
        if x is None or np.ptp(x[tr]) == 0:
            pred = y[tr].mean()
        else:
            b, a = np.polyfit(x[tr], y[tr], 1)
            pred = float(np.clip(a + b * x[i], 0, 1))
        err.append(abs(pred - y[i]))
    return float(np.mean(err))


def score(df: pd.DataFrame, label: str, n_perm: int) -> dict:
    y = df[label].to_numpy()
    res = {"n": len(df), "no_information_mae": round(lowo_mae(None, y), 3)}
    for cut in CUTS:
        for k, sign in SIGNS.items():
            x = df[f"{k}_{cut}"].to_numpy()
            if np.isnan(x).any() or np.ptp(x) == 0:
                res[f"{k}_{cut}"] = None
                continue
            res[f"{k}_{cut}"] = {"rho": round(float(spearmanr(x, y)[0]), 3), "expected": sign,
                                 "p_one_sided": round(perm_p(x, y, sign, n_perm), 4), "lowo_mae": round(lowo_mae(x, y), 3)}
    return res


banff, parker = winters(BANFF, banff_csv), winters(("parker_ridge",), parker_csv)
res = {"banff": {"winters": banff.round(3).to_dict("records"), "label": score(banff, "label", 200_000),
                 "label_likely": score(banff, "label_likely", 20_000)},
       "parker": {"winters": parker.round(3).to_dict("records"), "label": score(parker, "label", 20_000)}}
out.write_text(json.dumps(res, indent=1))
pd.set_option("display.width", 250)
print(banff.round(2).to_string(index=False))
print(parker.round(2).to_string(index=False))
for area in ("banff", "parker"):
    for lab, r in res[area].items():
        if lab != "winters":
            print(area, lab, "n", r["n"], "no-information MAE", r["no_information_mae"])
            for k, v in r.items():
                if isinstance(v, dict):
                    print(f"  {k:20s} rho {v['rho']:+.2f} (expected {v['expected']:+d}) p {v['p_one_sided']:.3f} MAE {v['lowo_mae']:.3f}")
