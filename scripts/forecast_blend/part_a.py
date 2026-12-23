"""Part A: GFS run vs GEFS blends, 5 winters. python part_a.py DAYS_CSV GEFS_MEMBERS OUT_DIR"""

import json
import sys

import pandas as pd
from score import score

days = pd.read_csv(sys.argv[1])
gm = pd.read_parquet(sys.argv[2])
g = gm.groupby(["plot", "issue"])
res = {}
for day in (1, 2, 3):
    col = f"g{day}"
    e = pd.DataFrame(
        {
            "gefs_mean": g[col].mean(),
            "gefs_median": g[col].median(),
            "gefs_p75": g[col].quantile(0.75),
            "nmem": g[col].size(),
        }
    ).reset_index()
    d = days[days.day == day][
        ["plot", "season", "issue", "P", "rise", "base_new", "base_chg", "schg"]
    ].merge(e, on=["plot", "issue"])
    d = d[d.nmem >= 25].rename(columns={"P": "gfs", "rise": "y"}).reset_index(drop=True)
    d["half"] = 0.5 * d.gfs + 0.5 * d.gefs_mean
    t = score(d, ["gfs", "gefs_mean", "half", "gefs_median", "gefs_p75"], "gfs")
    print(f"\nday {day}")
    print(t.drop(columns=["per_winter"]).round(3).to_string())
    res[day] = json.loads(t.to_json(orient="index"))
json.dump(res, open(sys.argv[3] + "/part_a.json", "w"), indent=1)
