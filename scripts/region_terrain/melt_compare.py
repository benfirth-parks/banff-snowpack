"""Model melt-out at region columns against Sentinel-2 (s2_columns.csv), springs 2017-2023 (exploratory 2026-12-06).
Usage: melt_compare.py name=dir [name=dir ...]; each dir holds region_columns run JSONs."""
import glob
import json
import sys

import pandas as pd

ASP = {"N": "shady", "NE": "shady", "NW": "shady", "E": "E/W", "W": "E/W", "S": "sunny", "SE": "sunny", "SW": "sunny"}


def load(name, d):
    rows = []
    for f in glob.glob(f"{d}/*.json"):
        r = json.load(open(f))
        y = int(r["winter"][:4]) + 1
        if not 2017 <= y <= 2023:
            continue
        rows.append({"id": r["id"], "spring": y, "run": name, "model": r.get("melt_out"), "aspect": r["aspect"],
                     "z_band": r["z_band"], "steep": r["steep"]})
    return pd.DataFrame(rows)


def main():
    s2 = pd.read_csv("data/raw/region_terrain/s2_columns.csv")
    s2 = s2.dropna(subset=["last_snow", "first_bare"])
    s2 = s2[s2.clear_views >= 6]
    s2["obs"] = pd.to_datetime(s2.last_snow) + (pd.to_datetime(s2.first_bare) - pd.to_datetime(s2.last_snow)) / 2
    s2 = s2[(pd.to_datetime(s2.first_bare) - pd.to_datetime(s2.last_snow)).dt.days <= 20]  # melt-out pinned to 3 weeks
    d = pd.concat([load(*a.split("=")) for a in sys.argv[1:]])
    d = d.merge(s2[["id", "spring", "obs"]], on=["id", "spring"])
    d = d[d.obs.dt.month <= 6]  # model runs end on 30 June
    d["model_t"] = pd.to_datetime(d.model).fillna(pd.to_datetime(d.spring.astype(str) + "-07-01"))
    d["late_days"] = (d.model_t - d.obs).dt.days
    d["side"] = d.aspect.map(ASP)
    pd.set_option("display.width", 200)
    print("cases per run:", d.groupby("run").size().to_dict())
    print(d.groupby(["run", "side"]).late_days.agg(["mean", "median"]).round(1).unstack().to_string())
    print(d.groupby(["run", "z_band"]).late_days.agg(["mean", lambda s: s.abs().mean()]).round(1).to_string())
    gap = d.groupby(["run", "side"]).apply(lambda g: pd.Series({"obs_doy": g.obs.dt.dayofyear.mean(),
                                                                  "model_doy": g.model_t.dt.dayofyear.mean()})).round(0)
    print(gap.unstack().to_string())
    print("mean abs error:", d.groupby("run").late_days.apply(lambda s: s.abs().mean()).round(1).to_dict())
    d.to_csv("data/raw/region_terrain/melt_compare.csv", index=False)


if __name__ == "__main__":
    main()
