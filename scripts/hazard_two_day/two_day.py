"""The public danger rating two days ahead, from the winter's weather, the last rating and a two-day forecast (ADR-990).

Locked 2026-12-27 for ONE scoring on the 2026-27 ratings in July 2027; rules in docs/lab/hazard_two_day_spring_2027.md.
Research only: not a danger rating and not an avalanche forecast.

    python two_day.py score LOCKED_NPZ LOCKED_JSON RATINGS_JSONL_GZ ERA5_DIR GFS_DIR WINTER OUT_JSON
    python two_day.py check LOCKED_NPZ LOCKED_JSON     # refit gives the locked chances (run this first)

Needs the package versions named in the locked json. ERA5_DIR holds era5_box_YYYYMM.npz; GFS_DIR holds gfs_YYYYMMDD00.csv
(00 UTC runs, leads 0-72 h, points simpson_lower, bow_summit, sunshine_village_ab_env).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
HEIGHT = {"alp": 2500.0, "tln": 2150.0, "btl": 1750.0}
BANDS = tuple(HEIGHT)
LEVEL = {"low": 1, "moderate": 2, "considerable": 3, "high": 4, "extreme": 4}
SNOW = ["s1", "s3", "s7"]
POINTS = ("simpson_lower", "bow_summit", "sunshine_village_ab_env")
UTC = "UTC"


# ---- weather ----------------------------------------------------------------------------------------------------------
def era5_hourly(folder: Path, winter: int) -> pd.DataFrame:
    """Hourly park means (50.75-51.75 N, 116.75-115.5 W), September to May; snow and rain split gradually around freezing."""
    out = []
    for ym in [f"{winter}{m:02d}" for m in (9, 10, 11, 12)] + [f"{winter + 1}{m:02d}" for m in (1, 2, 3, 4, 5)]:
        f = Path(folder) / f"era5_box_{ym}.npz"
        if not f.exists():
            continue
        z = np.load(f)
        la, lo = z["lat"], z["lon"]
        box = np.ix_(range(len(z["time_utc"])), np.flatnonzero((la >= 50.75) & (la <= 51.75)),
                     np.flatnonzero((lo >= -116.75) & (lo <= -115.5)))
        g = {k: z[k][box].astype(float) for k in ("2t", "2d", "10u", "10v", "sp", "mtpr", "msdwswrf", "tcc")}
        z0 = 44330 * (1 - (g["sp"].mean(0) / 101325) ** 0.19026)
        p = np.clip(g["mtpr"] * 3600, 0, None)
        d = {"t": pd.to_datetime(z["time_utc"], utc=True), "v": np.hypot(g["10u"], g["10v"]).mean((1, 2)),
             "sw": g["msdwswrf"].mean((1, 2)), "tcc": g["tcc"].mean((1, 2)), "dew": g["2d"].mean((1, 2)) - 273.15,
             "p": p.mean((1, 2))}
        for b, h in HEIGHT.items():
            t = g["2t"] - 273.15 - 0.0065 * (h - z0)
            fr = np.clip((2.0 - t) / 2.5, 0, 1)
            d |= {"T_" + b: t.mean((1, 2)), "s_" + b: (p * fr).mean((1, 2)), "r_" + b: (p * (1 - fr)).mean((1, 2))}
        out.append(pd.DataFrame(d))
    return pd.concat(out, ignore_index=True)


def daily(h: pd.DataFrame) -> pd.DataFrame:
    """Days ending 18 UTC (11 am MST), from 15 September."""
    h = h[h.t >= pd.Timestamp(h.t.dt.year.min(), 9, 15, tz=UTC)].copy()
    h["date"] = (h.t + pd.Timedelta(hours=5, minutes=59)).dt.floor("D")
    h["drift"] = np.clip(h.v - 3, 0, None) ** 2
    g = h.groupby("date")
    d = g.agg({"p": "sum", "v": "mean", "sw": "mean", "drift": "sum", "tcc": "mean", "dew": "mean"})
    d["vmax"] = g.v.max()
    d["rate"] = h.p.rolling(6, min_periods=1).sum().groupby(h.date).max()
    for b in BANDS:
        t = g["T_" + b]
        d["s_" + b], d["r_" + b] = g["s_" + b].sum(), g["r_" + b].sum()
        d["T_" + b], d["X_" + b], d["N_" + b] = t.mean(), t.max(), t.min()
        d["pd_" + b] = h["T_" + b].clip(lower=0).groupby(h.date).sum()
    return d[g.size() >= 20]


def features(d: pd.DataFrame, b: str) -> pd.DataFrame:
    """The whole winter as about 40 numbers a day for band b; each uses that day and earlier ones only."""
    s, r, t, x = d["s_" + b], d["r_" + b], d["T_" + b], d["X_" + b]
    f = {"s1": s, "s3": s.rolling(3, 1).sum(), "s7": s.rolling(7, 1).sum()}
    for m in (2, 4, 10, 25):
        f[f"se{m}"] = s.ewm(halflife=m * np.log(2), adjust=False).mean() * m
    f |= {"stot": s.cumsum(), "rate": d["rate"], "r1": r, "r3": r.rolling(3, 1).sum(), "r10": r.rolling(10, 1).sum()}
    f |= {"dr1": d.drift, "dr3": d.drift.rolling(3, 1).sum(), "dr7": d.drift.rolling(7, 1).sum(), "vmax": d.vmax}
    f |= {"blow": np.sqrt(f["dr1"] * f["s3"]), "blow3": np.sqrt(f["dr3"] * f["s7"])}
    f |= {"T": t, "X": x, "N": d["N_" + b], "dT1": t.diff().fillna(0), "dT3": (t - t.shift(3)).fillna(0)}
    f |= {"T7": t.rolling(7, 1).mean(), "T30": t.rolling(30, 1).mean()}
    p = d["pd_" + b]
    f |= {"pd1": p, "pd3": p.rolling(3, 1).sum(), "pd10": p.rolling(10, 1).sum()}
    f |= {"sw": d.sw, "sw3": d.sw.rolling(3, 1).mean(), "tcc": d.tcc}
    dry = run = load = tot = cold = 0
    storm = thaw = 60
    rows = []
    for sv, xv, tv, s3 in zip(s.values, x.values, t.values, f["s3"].values, strict=True):
        tot += sv
        if sv < 1.5:
            run += 1
        else:
            if run >= 5:
                dry, load = run, 0
            run = 0
        if run < 5:
            load += sv
        else:
            load, dry = 0, run
        storm = 0 if s3 >= 15 else storm + 1
        thaw = 0 if xv > 0 else thaw + 1
        cold = 0.97 * cold + max(-tv - 5, 0) / (20 + tot)
        rows.append((dry, run, load, min(storm, 60), min(thaw, 60), cold))
    f |= dict(zip(("dry", "run", "load", "storm", "thaw", "cold"), np.array(rows, float).T, strict=True))
    out = pd.DataFrame(f, index=d.index)
    out["doy"] = (d.index - d.index[0]).days
    return out


def gfs_days(f: Path) -> tuple[pd.Timestamp, pd.DataFrame]:
    """One 00 UTC run -> the two forecast days (hours 19-42 and 43-66) in the columns of ``daily``, unscaled."""
    d = pd.read_csv(f)
    run, parts = pd.Timestamp(d.run_utc.iloc[0]), []
    for _, x in d[d.point.isin(POINTS)].groupby("point"):
        x = x.sort_values("lead_h")
        cum = {0: 0.0}
        for ld, a, s in zip(x.lead_h, x.apcp_kgm2, x.apcp_kgm2_desc, strict=True):
            m = re.match(r"(\d+)-(\d+) (hour|day)", s) if ld and isinstance(s, str) else None
            if m and int(m[1]) * (24 if m[3] == "day" else 1) in cum:
                cum[ld] = cum[int(m[1]) * (24 if m[3] == "day" else 1)] + a
        hours = np.arange(1, 73)
        h = pd.DataFrame({"l": hours, "p": np.diff(np.r_[0, np.interp(hours, list(cum), list(cum.values()))]).clip(0)})
        h["v"] = np.interp(hours, x.lead_h, np.hypot(x.u10_ms, x.v10_ms))
        q = x.dropna(subset="dswrf_wm2")
        h["sw"] = np.interp(hours, q.lead_h, q.dswrf_wm2)
        t = np.interp(hours, x.lead_h, x.tmp2m_k - 273.15)
        for b, z in HEIGHT.items():
            h["T_" + b] = t - 0.0065 * (z - x.model_elev_m.iloc[0])
        parts.append(h)
    h, out = pd.concat(parts).groupby("l").mean().reset_index(), []
    for n, (a, e) in enumerate(((19, 42), (43, 66)), 1):
        g = h[(h.l >= a) & (h.l <= e)]
        r = {"n": n, "p": g.p.sum(), "v": g.v.mean(), "vmax": g.v.max(), "sw": g.sw.mean(),
             "rate": g.p.rolling(6, min_periods=1).sum().max(), "drift": (np.clip(g.v - 3, 0, None) ** 2).sum()}
        for b in BANDS:
            t = g["T_" + b]
            fr = np.clip((2 - t) / 2.5, 0, 1)
            r |= {"T_" + b: t.mean(), "X_" + b: t.max(), "N_" + b: t.min(), "pd_" + b: t.clip(lower=0).sum(),
                  "s_" + b: (g.p * fr).sum(), "r_" + b: (g.p * (1 - fr)).sum()}
        out.append(r)
    return run, pd.DataFrame(out).set_index("n")


# ---- ratings ----------------------------------------------------------------------------------------------------------
def ratings(f: Path) -> pd.DataFrame:
    """Rating for the day itself and the outlook for two days on; stale bulletins dropped. Reads rating fields only."""
    rows, seen = [], set()
    for line in gzip.open(f, "rt"):
        r = json.loads(line)
        rep = r["report"] or {}
        if not r["area"].startswith("Banff") or r["date"] in seen or not rep.get("dangerRatings"):
            continue
        seen.add(r["date"])
        age = (pd.Timestamp(r["date"], tz=UTC) - pd.Timestamp(rep["dateIssued"])).total_seconds() / 3600
        dr = rep["dangerRatings"]
        if dr[0]["date"]["value"][:10] != r["date"] or not -16 <= age <= 30:
            continue
        x = {"date": pd.Timestamp(r["date"], tz=UTC)}
        for k in (0, 2):
            for b in BANDS:
                v = ((dr[k]["ratings"].get(b) or {}).get("rating") or {}).get("value") if len(dr) > k else None
                x[f"{b}{k}"] = LEVEL.get(v, np.nan)
        rows.append(x)
    return pd.DataFrame(rows).set_index("date").sort_index()


# ---- model ------------------------------------------------------------------------------------------------------------
def _one(xa, ya, xb):
    import lightgbm as lgb
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import QuantileTransformer, StandardScaler

    if ya.mean() in (0, 1):
        return np.full(len(xb), ya.mean())
    lin = make_pipeline(QuantileTransformer(n_quantiles=100, output_distribution="normal"), StandardScaler(),
                        LogisticRegression(C=0.03, max_iter=500)).fit(xa, ya)
    tree = lgb.LGBMClassifier(n_estimators=150, learning_rate=0.04, num_leaves=7, min_child_samples=40, subsample=0.8,
                              subsample_freq=1, colsample_bytree=0.5, reg_lambda=5, n_jobs=1, verbose=-1,
                              random_state=0).fit(xa, ya)
    return (lin.predict_proba(xb)[:, 1] + tree.predict_proba(xb)[:, 1]) / 2


def fit(version: str, a: pd.DataFrame, b: pd.DataFrame) -> np.ndarray:
    """Chances of a rating of at least 2, 3 and 4 for rows b, learned on rows a. L, LS or WL."""
    if version == "L":
        p = np.empty((len(b), 3))
        for j, c in enumerate((2, 3, 4)):
            m = (a.y >= c).mean()
            q = {k: ((a.y[a["last"] == k] >= c).sum() + 2 * m) / ((a["last"] == k).sum() + 2) for k in (1, 2, 3, 4)}
            p[:, j] = b["last"].map(q)
        return p
    cols = SNOW if version == "LS" else [c for c in a if c not in ("y", "last", "draw", "winter", "date", "outlook")]
    last = lambda t: np.column_stack([t["last"]] + [t["last"] >= c for c in (2, 3, 4)]).astype(float)  # noqa: E731
    xa, xb = (np.hstack([t[cols].to_numpy(float), last(t)]) for t in (a, b))
    return np.minimum.accumulate(np.column_stack([_one(xa, (a.y >= c).to_numpy(int), xb) for c in (2, 3, 4)]), 1)


def tables(npz: Path, hide: int | None = None) -> dict:
    z = np.load(npz, allow_pickle=False)
    out = {}
    for b in BANDS:
        t = pd.DataFrame(z[b], columns=[str(c) for c in z["cols"]])
        out[b] = t[t.winter != hide].reset_index(drop=True)
    return out


def chances(version, train, rows):
    """Average over the three forecast draws the model was learned on."""
    return np.mean([fit(version, train[train.draw == j].reset_index(drop=True), rows) for j in (0, 1, 2)], 0)


def rows_for(d, fc, r, b):
    """Target rows for band b: measured weather to 11 am on day D, forecast for the next two days, rating of D known."""
    out = []
    for day in r.index:
        to = day + pd.Timedelta(days=2)
        if to not in r.index or day not in d.index or day not in fc or np.isnan(r.at[day, b + "0"] + r.at[to, b + "0"]):
            continue
        h = d.loc[:day].copy()
        for n in (1, 2):
            z = h.iloc[-1].copy()
            z.update(fc[day].loc[n])
            h.loc[day + pd.Timedelta(days=n)] = z
        x = features(h, b).iloc[-1].astype("f4").to_dict()
        out.append(x | {"y": r.at[to, b + "0"], "last": r.at[day, b + "0"], "date": day, "outlook": r.at[day, b + "2"]})
    return pd.DataFrame(out)


def scaled(x: pd.DataFrame, scale: dict) -> pd.DataFrame:
    x = x.copy()
    for n in (1, 2):
        for c, k in scale[str(n)].items():
            x.loc[n, c] = x.loc[n, c] + k if c[0] in "TXN" else x.loc[n, c] * k
    return x


# ---- score ------------------------------------------------------------------------------------------------------------
def score(npz, lock, bulletins, era5, gfs, winter, hide=None):
    d, r = daily(era5_hourly(era5, winter)), ratings(bulletins)
    fc = {}
    for f in sorted(Path(gfs).glob("gfs_*00.csv")):
        day = pd.Timestamp(f.stem[4:12], tz=UTC)
        if pd.Timestamp(winter, 10, 31, tz=UTC) <= day <= pd.Timestamp(winter + 1, 4, 30, tz=UTC):
            run, x = gfs_days(f)
            fc[run] = scaled(x, lock["forecast_scale"])
    tr, parts = tables(npz, hide), []
    for b in BANDS:
        t = rows_for(d, fc, r, b)
        for v in ("L", "LS", "WL"):
            p = chances(v, tr[b], t)
            t["e_" + v] = sum((p[:, j] - (t.y >= j + 2)) ** 2 for j in range(3))
            t["x_" + v] = 1 + (p >= 0.5).sum(1) == t.y
            if v != "L":
                up = np.column_stack([p, np.zeros(len(p))])[np.arange(len(p)), t["last"].astype(int) - 1]
                t["a_" + v] = up >= lock["alarm_line"][b][v]
        parts.append(t.assign(band=b))
    t = pd.concat(parts, ignore_index=True)
    return t, {"deciding: alpine and treeline": verdict(t[t.band != "btl"]), "shown: below treeline": verdict(t[t.band == "btl"])}


def verdict(t):
    t = t.assign(up=t.y > t["last"], week=(t.date - pd.Timestamp("2000-01-03", tz=UTC)).dt.days // 7)
    g = t.groupby(["week", "band"])
    w = g[["e_L", "e_LS", "e_WL"]].sum().join(g.size().rename("n")).unstack(fill_value=0)
    err = lambda i, v: (w["e_" + v].values[i].sum(0) / w["n"].values[i].sum(0)).mean()  # noqa: E731
    gain = lambda i, v: 100 * (1 - err(i, "WL") / err(i, v))  # noqa: E731
    rng, every = np.random.default_rng(0), np.arange(len(w))
    draws = [gain(rng.integers(len(w), size=len(w)), "LS") for _ in range(2000)]
    lo, hi = np.percentile(draws, [5, 95])
    n = max(int(t.up.sum()), 1)
    out_alarm = t.outlook > t["last"]
    rise = {k: {"caught %": round(100 * (a & t.up).sum() / n, 1), "alarms": int(a.sum()),
                "right %": round(100 * (a & t.up).sum() / max(a.sum(), 1), 1)}
            for k, a in (("LS", t.a_LS), ("WL", t.a_WL), ("forecasters' outlook", out_alarm))}
    more, m = 100 * ((t.a_WL & t.up).sum() - (t.a_LS & t.up).sum()) / n, gain(every, "LS")
    word = "holds" if m >= 5 and lo > 0 and more >= 3 else "fails" if m <= 0 or more < 0 else "unclear"
    return {"verdict": word if t.date.nunique() >= 90 else "no verdict, under 90 days", "days": int(t.date.nunique()),
            "band-days": len(t), "less error than LS %": round(m, 1),
            "90% range": [round(lo, 1), round(hi, 1)], "less error than L %": round(gain(every, "L"), 1),
            "rises more than LS, points": round(more, 1), "rises": rise | {"n": int(t.up.sum())},
            "error": {v: round(err(every, v), 4) for v in ("L", "LS", "WL")},
            "exact rating": {v: round(t["x_" + v].mean(), 3) for v in ("L", "LS", "WL")}
            | {"outlook": round((t.outlook == t.y)[t.outlook.notna()].mean(), 3), "repeat": round((t.y == t["last"]).mean(), 3)}}


def check(npz, lock):
    """The refit must give the chances written at lock time (first 20 rows of each band)."""
    tr, worst = tables(npz), 0.0
    for b in BANDS:
        for v in ("LS", "WL"):
            worst = max(worst, np.abs(chances(v, tr[b], tr[b].iloc[:20]) - np.array(lock["reference"][b][v])).max())
    return worst


def main():
    import lightgbm
    import sklearn

    npz, lock = Path(sys.argv[2]), json.loads(Path(sys.argv[3]).read_text())
    assert hashlib.sha256(npz.read_bytes()).hexdigest() == lock["training_table_sha256"], "not the locked training table"
    print("versions", sklearn.__version__, lightgbm.__version__, "locked with", lock["versions"])
    worst = check(npz, lock)
    print(f"largest difference from the locked chances: {worst:.6f}")
    if sys.argv[1] == "check":
        return
    assert worst < 1e-4, "refit differs: install the locked package versions"
    t, res = score(npz, lock, *sys.argv[4:7], int(sys.argv[7]))
    t.to_csv(Path(sys.argv[8]).with_suffix(".csv"), index=False)
    Path(sys.argv[8]).write_text(json.dumps(res, indent=1, default=float))
    print(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    main()
