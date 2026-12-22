"""Per-plot forecast-water factor, chosen leave-one-winter-out (ADR-311 fix test).
Depth under factor k is estimated linearly from the base run (k=1) and the pm run (k = plot snowfall gene):
hs_k = base + (k-1)/(m-1) * (pm - base). The chosen factors are then rerun for real (diag.py --factors).
    python scripts/forecast_snowfall/fit.py DIR
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from analyze import obs_of  # noqa: E402

from snowagent.ops import forecast_check as fc  # noqa: E402

KS = np.round(np.arange(0.7, 2.01, 0.05), 2)
MULT = {"bow_summit": 0.9556284445243658, "goats_eye": 1.0906693236995633, "simpson": 1.130707309043553,
        "parker_ridge": 1.3}


def frame(d) -> pd.DataFrame:
    rows = []
    for f in sorted(Path(d).glob("*.jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            obs = obs_of(r["plot"])
            t0 = pd.Timestamp(r["issue"] + ":00", tz="UTC")
            s = [fc.sensor_depth_cm(obs, t0 + pd.Timedelta(hours=h)) for h in (0, 24, 48, 72)]
            b, p = r["runs"]["base"], r["runs"]["pm"]
            if None in s or None in (b["hs0"], *(b[str(L)] for L in (24, 48, 72)), *(p[str(L)] for L in (24, 48, 72))):
                continue
            if max(s + [b["hs0"]]) < fc.BARE_CM:
                continue
            rows.append({"plot": r["plot"], "season": r["season"], "issue": r["issue"], "s": s, "h0": b["hs0"],
                         "b": [b[str(L)] for L in (24, 48, 72)], "p": [p[str(L)] for L in (24, 48, 72)]})
    return pd.DataFrame(rows)


def score(df: pd.DataFrame, kmap: dict) -> dict:
    err = {1: [], 2: [], 3: []}
    sn, sm, false = 0.0, 0.0, 0
    for r in df.itertuples():
        k, m = kmap[r.plot], MULT[r.plot]
        hs = [bb + (k - 1) / (m - 1) * (pp - bb) for bb, pp in zip(r.b, r.p, strict=True)]
        prev_m, prev_s = r.h0, r.s[0]
        for d in range(3):
            err[d + 1].append(abs((hs[d] - r.h0) - (r.s[d + 1] - r.s[0])))
            rise, new = r.s[d + 1] - prev_s, max(hs[d] - prev_m, 0.0)
            if d == 0:
                if rise >= fc.STORM_CM:
                    sn += rise
                    sm += new
                if rise < 1.0 and new >= fc.STORM_CM:
                    false += 1
            prev_m, prev_s = hs[d], r.s[d + 1]
    return {"mae": [round(float(np.mean(err[d])), 3) for d in (1, 2, 3)], "snow_sensor": round(sn), "snow_model": round(sm),
            "false_d1": false}


if __name__ == "__main__":
    df = frame(sys.argv[1])
    plots = sorted(df["plot"].unique())
    out = {"grid": {}, "lowo": {}}
    for p in plots:
        D = df[df["plot"] == p]
        out["grid"][p] = {str(k): {str(y): float(np.mean(score(D[D.season == y], {p: k})["mae"]))
                                    for y in sorted(D.season.unique())} for k in KS}
    seasons = [int(s) for s in sorted(df.season.unique())]
    held = []
    for y in seasons:
        pick = {}
        for p in plots:
            g = out["grid"][p]
            pick[p] = float(min(KS, key=lambda k: np.mean([v for yy, v in g[str(k)].items() if int(yy) != y])))
        T = df[df.season == y]
        out["lowo"][str(y)] = {"pick": pick, "fit": score(T, pick), "raw": score(T, {p: 1.0 for p in plots}),
                               "gene": score(T, MULT)}
        held.append(out["lowo"][str(y)])
    tot = lambda key: {"mae": [round(float(np.mean([h[key]["mae"][i] for h in held])), 3) for i in range(3)],  # noqa: E731
                       "snow_sensor": sum(h[key]["snow_sensor"] for h in held),
                       "snow_model": sum(h[key]["snow_model"] for h in held), "false_d1": sum(h[key]["false_d1"] for h in held),
                       "winters_better": int(sum(np.mean(h[key]["mae"]) < np.mean(h["raw"]["mae"]) for h in held))}
    out["total"] = {k: tot(k) for k in ("raw", "fit", "gene")}
    print(json.dumps(out["lowo"], indent=0))
    print(json.dumps(out["total"], indent=1))
    Path(sys.argv[1], "fit.json").write_text(json.dumps(out, indent=1))
