"""Fit storm-snow boost rules leave-one-winter-out from engine.py output (base, d1-d3, t2 runs) and score them on
the held-out winter with the daily forecast check's own scoring (ops/forecast_check.score_issue / summarize).
    python scripts/storm_boost/fit.py DIR [--real]   (--real: score the rules' own runs, not the linear estimate)
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.baseline.snow_depth import observed_snow_depth
from snowagent.ops import forecast_check as fc
from snowagent.web.build import _plot_cfg, station_loader

LEADS = ("24", "48", "72")


def load(d):
    recs = []
    for f in sorted(Path(d).glob("*.jsonl")):
        recs += [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    return recs


def day_factors(rule, P, lag, plot):
    f = np.ones(3)
    k = rule.get("k", {}).get(plot, rule.get("k_all", 1.0)) if isinstance(rule.get("k"), dict) else rule.get("k_all", 1.0)
    for d in range(3):
        big = P[d] >= rule.get("thr", 0.0)
        if rule.get("agree") and big:
            big = lag[d] is not None and lag[d] >= rule.get("agree_thr", rule.get("thr", 0.0))
        if big:
            f[d] = k
        elif rule.get("small_k") is not None:
            f[d] = rule["small_k"]
    return f


def estimate(rec, rule):
    """Linear estimate of the rule's depth (cm) at issue+24/48/72 from the base and the one-day-doubled runs."""
    R = rec["runs"]
    if any(R.get(v, {}).get(L) is None for v in ("base", "d1", "d2", "d3") for L in LEADS):
        return None
    f = day_factors(rule, rec["P"], rec["lag"], rec["plot"])
    out = {}
    for L in LEADS:
        v = R["base"][L] + sum((f[d] - 1.0) * (R[f"d{d + 1}"][L] - R["base"][L]) for d in range(3))
        if rule.get("dt"):
            v += rule["dt"] / 2.0 * (R["t2"][L] - R["base"][L])
        out[L] = v
    return out


_OBS = {}


def obs_of(plot):
    if plot not in _OBS:
        cfg = _plot_cfg(plot)
        _OBS[plot] = observed_snow_depth(cfg["plots"][plot].get("hs_check", []), station_loader(cfg))
    return _OBS[plot]


def rows_for(recs, rule=None, run=None):
    """Forecast-check rows for each issue: rule's linear estimate, or a named real run."""
    now = pd.Timestamp("2030-01-01", tz="UTC")
    rows = []
    for rec in recs:
        R = rec["runs"]
        if run is not None:
            hs = R.get(run)
            if hs is None:
                continue
            hsd = {L: hs[L] for L in LEADS}
        else:
            hsd = estimate(rec, rule)
            if hsd is None:
                continue
        issue = pd.Timestamp(rec["issue"] + ":00", tz="UTC")
        r = {"issue": rec["issue"], "hs0_cm": R["base"]["hs0"],
             "hs_cm": {fc._key(issue + pd.Timedelta(hours=int(L))): (None if hsd[L] is None else max(hsd[L], 0.0))
                       for L in LEADS}}
        for row in fc.score_issue(rec["plot"], r, obs_of(rec["plot"]), pd.Series(dtype=float), now):
            row["season"] = rec["season"]
            rows.append(row)
    return pd.DataFrame(rows)


def loss(df):
    c = df.dropna(subset=["model_change_cm", "sensor_change_cm"])
    return float((c.model_change_cm - c.sensor_change_cm).abs().mean())


def candidates():
    yield "raw", {}
    for k in (0.8, 1.2, 1.4):
        yield f"all x{k}", {"k_all": k}
    for thr, k in itertools.product((2, 5, 10), (1.25, 1.5, 1.75, 2.0, 2.5)):
        yield f"days>={thr}mm x{k}", {"thr": thr, "k_all": k}
        yield f"days>={thr}mm x{k} if last run agreed", {"thr": thr, "k_all": k, "agree": True}
        for s in (0.5, 0.75):
            yield f"days>={thr}mm x{k}, lighter x{s}", {"thr": thr, "k_all": k, "small_k": s}
    for dt in (1.0, 2.0):
        yield f"temp +{dt:.0f} C", {"dt": dt}


def held_out(table, cands, seasons, per_plot=False):
    """Leave-one-winter-out: for each winter pick the candidate (pooled, or per plot) with the lowest depth-change
    error on the other winters; return the held-out rows of the picks and the picks."""
    rows, picks = [], []
    for s in seasons:
        plots = sorted(table["raw"]["plot"].unique()) if per_plot else [None]
        for pl in plots:
            def tr(n):
                d = table[n][table[n].season != s]
                return loss(d if pl is None else d[d["plot"] == pl])
            best = min(cands, key=lambda c: tr(c[0]))
            d = table[best[0]][table[best[0]].season == s]
            rows.append(d if pl is None else d[d["plot"] == pl])
            picks.append({"held_out": s, "plot": pl or "all", "picked": best[0]})
    return pd.concat(rows), picks


if __name__ == "__main__":
    recs = load(sys.argv[1])
    seasons = sorted({r["season"] for r in recs})
    cands = list(candidates())
    cache = Path(sys.argv[1], "table.pkl")
    if cache.exists():
        table = pd.read_pickle(cache)
    else:
        table = {name: rows_for(recs, rule) for name, rule in cands}
        pd.to_pickle(table, cache)
    print("candidates", len(cands), "issues", len(recs), flush=True)
    out = {"raw": fc.summarize(table["raw"]),
           "raw_by_season": {int(s): fc.summarize(d) for s, d in table["raw"].groupby("season")}}
    for pp in (False, True):
        rows, picks = held_out(table, cands, seasons, pp)
        key = "per_plot" if pp else "pooled"
        out[key] = {"picks": picks, "summary": fc.summarize(rows),
                    "by_season": {int(s): {"pick": loss(d), "raw": loss(table["raw"][table["raw"].season == s])}
                                  for s, d in rows.groupby("season")}}
        print(key, json.dumps(out[key], indent=0)[:3000], flush=True)
    allr = pd.DataFrame([{"cand": n, **{f"s{s}": loss(table[n][table[n].season == s]) for s in seasons},
                          "all": loss(table[n]),
                          "wins": sum(loss(table[n][table[n].season == s]) < loss(table["raw"][table["raw"].season == s])
                                      for s in seasons)} for n, _ in cands]).sort_values("all")
    allr.to_csv(Path(sys.argv[1], "fit_all.csv"), index=False)
    out["candidates"] = {n: {"rule": r, "summary": fc.summarize(table[n])} for n, r in cands}
    Path(sys.argv[1], "fit_result.json").write_text(json.dumps(out, indent=1, default=str))
    print(allr.head(20).round(3).to_string())
