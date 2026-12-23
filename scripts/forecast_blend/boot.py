"""Is the blend's gain over the control beyond luck? Paired bootstrap over whole days (all plots of a day together).
python boot.py RAW_DIR DAYS_CSV"""

import sys

import numpy as np
import pandas as pd
import part_b
import score as S

fc = part_b.load(sys.argv[1])
days = pd.read_csv(sys.argv[2])
days = days[days.day == 1][["plot", "season", "issue", "rise"]].rename(
    columns={"rise": "y"}
)
days["date"] = pd.to_datetime(days.issue.str[:10])
rng = np.random.default_rng(15)
for lead in (1, 2, 3):
    d = days.merge(fc[fc.lead == lead], on=["plot", "date"]).reset_index(drop=True)
    models = [m for m in part_b.MODELS.values() if d[m].notna().mean() > 0.5]
    d["mean_all"] = (
        d[models]
        .mean(axis=1)
        .where(d[models].notna().sum(axis=1) >= max(3, len(models) // 2 + 1))
    )
    ctl = "HRDPS" if lead == 1 else "GFS"
    e = pd.DataFrame(
        {
            "date": d.date,
            "c": (S.lowo_predict(d, ctl) - d.y).abs(),
            "b": (S.lowo_predict(d, "mean_all") - d.y).abs(),
        }
    ).dropna()
    g = e.groupby("date")[["c", "b"]].sum()
    n = e.groupby("date").size()
    idx = rng.integers(0, len(g), (4000, len(g)))
    diff = (
        (g.b.values[idx].sum(1) - g.c.values[idx].sum(1)) / g.c.values[idx].sum(1) * 100
    )
    print(
        f"lead {lead}: blend vs {ctl} {100*(e.b.mean()/e.c.mean()-1):+.1f}%  95% range {np.percentile(diff,2.5):+.1f} to {np.percentile(diff,97.5):+.1f}%  chance blend is not better {np.mean(diff>=0):.3f}"
    )
