"""Stage 1: forecast temperature vs the plots' thermometers. python stage1.py RAW_T OUT.json [--side]"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import common as c

raw, out = sys.argv[1], Path(sys.argv[2])
seasons = (2026,) if "--side" in sys.argv else (2023, 2024, 2025)
rows, used = [], {}
for p in c.PLOTS:
    obs = {}
    for y in seasons:
        obs[y], used[f"{p} {y}"] = c.measured_ta(p, y)
    o = pd.concat(obs.values()).sort_index()
    o = o[~o.index.duplicated()]
    for lead in (1, 2):
        d = c.read(raw, p, "temperature_2m", lead)
        d = d[d.season.isin(seasons)]
        m = [x for x in d if x != "season"]
        x = pd.DataFrame({"plot": p, "day": lead + 1, "season": d.season, "C": d[c.CONTROL[lead]],
                          "T1": d[m].mean(axis=1).where(d[m].notna().sum(axis=1) >= 5),
                          "T2": d[m].median(axis=1).where(d[m].notna().sum(axis=1) >= 5),
                          "obs": o.reindex(d.index)}, index=d.index)
        for k in m:
            x["m_" + k] = d[k]
        rows.append(x.dropna(subset=["C", "T1", "obs"]))
d = pd.concat(rows).rename_axis("t").reset_index()
print(d.groupby(["plot", "day", "season"]).size().unstack())
if len(seasons) > 1:  # one offset per plot and day from the other winters
    for a, b in (("C", "C3"), ("T1", "T3")):
        d[b] = np.nan
        for (p, day, y), i in d.groupby(["plot", "day", "season"]).groups.items():
            here = (d["plot"] == p) & (d.day == day)
            tr = d[here & (d.season != y)]
            d.loc[here & (d.season == y), b] = d.loc[here & (d.season == y), a] - (tr[a] - tr.obs).mean()
res = {"stations": used}
names = [k for k in ("C", "T1", "T2", "C3", "T3") if k in d] + [k for k in d if k.startswith("m_")]
rng = np.random.default_rng(0)
for day, x in d.groupby("day"):
    t = {}
    for k in names:
        z = x.dropna(subset=[k])
        if not len(z):
            continue
        e = z[k] - z.obs
        t[k] = {"n": len(z), "miss": round(e.abs().mean(), 3), "bias": round(e.mean(), 3),
                "winter": {int(s): round(v, 3) for s, v in e.abs().groupby(z.season).mean().items()},
                "plot": {s: round(v, 3) for s, v in e.abs().groupby(z["plot"]).mean().items()},
                "bias_plot": {s: round(v, 2) for s, v in e.groupby(z["plot"]).mean().items()},
                "wrong_side_0": round(float(((z[k] > 0) != (z.obs > 0)).mean()), 4)}
    for k in t:
        if k.startswith("m_"):
            continue
        for ref in ("C", "C3"):
            if ref in t:
                t[k][f"vs_{ref}_pct"] = round(100 * (t[k]["miss"] / t[ref]["miss"] - 1), 1)
    wk = x["t"].dt.strftime("%G%V")  # luck: weeks resampled
    s = pd.DataFrame({k: (x[k] - x.obs).abs().to_numpy() for k in names if k in ("C", "T1", "T2", "C3", "T3")}).groupby(wk.to_numpy()).sum()
    pick = rng.integers(0, len(s), (2000, len(s)))
    for k in s:
        r = s[k].to_numpy()[pick].sum(1) / s["C"].to_numpy()[pick].sum(1) - 1
        t[k]["luck_vs_C_pct"] = [round(100 * float(q), 1) for q in np.quantile(r, [.025, .975])]
    res[f"day{day}"] = t
out.write_text(json.dumps(res, indent=1))
for day in [k for k in res if k.startswith("day")]:
    print("\n" + day)
    for k, v in res[day].items():
        print(f"{k:34s}", {a: b for a, b in v.items()})
