"""Side look at 2026-27 (nothing chosen on it): line fit on the three past winters, scored on this winter.
python side.py RAW_DIR SIDE_DIR DAYS_CSV THIS_WINTER_DAYS_CSV"""

import sys

import numpy as np
import pandas as pd
import part_b
import score as S

past, now = part_b.load(sys.argv[1]), part_b.load(sys.argv[2])


def truth(f):
    d = pd.read_csv(f)
    d = d[d.day == 1][["plot", "season", "issue", "rise"]].rename(columns={"rise": "y"})
    d["date"] = pd.to_datetime(d.issue.str[:10])
    return d


tp, tn = truth(sys.argv[3]), truth(sys.argv[4])
for lead in (1, 2, 3):
    A = tp.merge(past[past.lead == lead], on=["plot", "date"])
    B = tn.merge(now[now.lead == lead], on=["plot", "date"])
    models = [m for m in part_b.MODELS.values() if A[m].notna().mean() > 0.5]
    for d in (A, B):
        d["mean_all"] = (
            d[models]
            .mean(axis=1)
            .where(d[models].notna().sum(axis=1) >= max(3, len(models) // 2 + 1))
        )
    ctl = "HRDPS" if lead == 1 else "GFS"
    pr = {}
    for c in (ctl, "mean_all"):
        p = pd.Series(np.nan, index=B.index)
        for plot in B["plot"].unique():
            t = A[A["plot"] == plot].dropna(subset=[c, "y"])
            if len(t) < 30:
                continue
            a, k = np.polyfit(t[c], t.y, 1)
            i = B["plot"] == plot
            p[i] = a * B.loc[i, c] + k
        pr[c] = p
    keep = pr[ctl].notna() & pr["mean_all"].notna() & B.y.notna()
    for c in pr:
        s = S.stats(B[keep], pr[c][keep])
        print(
            lead,
            f"{c:9s}",
            {k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items()},
        )
