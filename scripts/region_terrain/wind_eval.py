"""Wind-exposure test: Sentinel-2 melt-out error per setting, and the setting picked on held-out springs and areas
(exploratory, 2026-12-07; training springs 2017-2023 only). Usage: wind_eval.py name=dir [name=dir ...]
The first name is the baseline (combined_v4). Each dir holds region_columns run JSONs (any extra column-winters
outside the Sentinel-2 cases are ignored, so a full v4 archive works as the baseline)."""
import glob
import json
import sys

import pandas as pd

S2 = "data/raw/region_terrain/s2_columns.csv"


def s2_cases():
    s2 = pd.read_csv(S2).dropna(subset=["last_snow", "first_bare"])
    s2 = s2[s2.clear_views >= 6]
    a, b = pd.to_datetime(s2.last_snow), pd.to_datetime(s2.first_bare)
    s2 = s2[(b - a).dt.days <= 20]
    s2["obs"] = a + (b - a) / 2
    return s2[s2.obs.dt.month <= 6][["id", "spring", "obs"]]


def load(name, d, keep):
    rows = []
    for f in glob.glob(f"{d}/*.json"):
        r = json.load(open(f))
        y = int(r["winter"][:4]) + 1
        if (r["id"], y) not in keep:
            continue
        hs = r["hs_cm_daily"]
        rows.append({"id": r["id"], "spring": y, "run": name, "model": r.get("melt_out"), "boost": r["boost"],
                     "peak": max(hs.values()) if hs else 0.0, "band": r["band"], "z_band": r["z_band"]})
    return pd.DataFrame(rows)


def main():
    s2 = s2_cases()
    keep = set(zip(s2.id, s2.spring, strict=True))
    runs = [a.split("=", 1) for a in sys.argv[1:]]
    d = pd.concat([load(n, p, keep) for n, p in runs]).merge(s2, on=["id", "spring"])
    cols = {c["id"]: c for c in json.load(open("scripts/region_terrain/region_columns.json"))}
    d["open"] = d.id.map(lambda i: cols[i]["tree_share"] < 0.5)
    d["mt"] = pd.to_datetime(d.model).fillna(pd.to_datetime(d.spring.astype(str) + "-07-01"))
    d["late"] = (d.mt - d.obs).dt.days
    d["ae"] = d.late.abs()
    # only cases every setting has, so the settings are compared on the same column-springs
    n = d.groupby(["id", "spring"]).run.transform("nunique")
    d = d[n == len(runs)]
    pd.set_option("display.width", 220)
    names = [n for n, _ in runs]
    print("cases per setting:", len(d) // len(runs))
    t = d.groupby("run").agg(mae=("ae", "mean"), bias=("late", "mean"), boost=("boost", "mean"), peak=("peak", "mean"))
    print(t.loc[names].round(2).to_string())
    print(d.groupby(["run", "open"]).ae.mean().unstack().loc[names].round(1).to_string())
    print(d.groupby(["run", "z_band"]).ae.mean().unstack().loc[names].round(1).to_string())
    # persistent per-column error left after each setting
    for nm in names:
        g = d[d.run == nm]
        cm = g.groupby("id").late.transform("mean")
        print(f"{nm}: spread of column means {g.groupby('id').late.mean().abs().mean():.1f} d, rest {(g.late - cm).abs().mean():.1f} d")
    # held-out picking: choose the setting on the other springs (or areas), score it on the left-out one
    for key in ("spring", "band"):
        tot, base, picks = 0.0, 0.0, []
        for v in sorted(d[key].unique()):
            tr, te = d[d[key] != v], d[d[key] == v]
            best = tr.groupby("run").ae.mean().idxmin()
            picks.append(f"{v}:{best}")
            tot += te[te.run == best].ae.sum()
            base += te[te.run == names[0]].ae.sum()
        m = len(d) / len(runs)
        print(f"leave-one-{key}-out: picked-setting MAE {tot / m:.2f} d vs baseline {base / m:.2f} d; picks", ", ".join(picks))
    d.to_csv("data/raw/region_terrain/wind_eval.csv", index=False)


if __name__ == "__main__":
    main()
