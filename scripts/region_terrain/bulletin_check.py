"""High-terrain check: region-run weak layers against Avalanche Canada's archived bulletins for Banff, Yoho and
Kootenay (ADR-192 archive, 2014-15..2022-23, training winters only; exploratory 2026-12-06).

For each weekly profile date, each elevation band and aspect: did the bulletin list a persistent or deep persistent
slab problem there that day, and what share of the model's columns in that band and aspect hold a buried
persistent weak layer (facets or depth hoar >= 1 cm under >= 20 cm of snow) or a high P(unstable) layer
(>= 0.6, below 20 cm)? Band mapping: alpine = 2500-2800 m, treeline = 2200-2500 m, below treeline = 1600-2200 m.
Usage: bulletin_check.py <dir of column-winter JSONs> [label]
"""
import glob
import gzip
import json
import sys

import numpy as np
import pandas as pd

ARCH = "/mnt/project-files/lab/analysis/instability-2026-12-05/avcan-archive"
BANDS = {"Alpine": ["2500-2800"], "Treeline": ["2200-2500"], "Below Treeline": ["1600-1900", "1900-2200"]}
ASP = {"North": "N", "Northeast": "NE", "East": "E", "Southeast": "SE", "South": "S", "Southwest": "SW",
       "West": "W", "Northwest": "NW"}


def bulletins() -> pd.DataFrame:
    rows = []
    for f in sorted(glob.glob(f"{ARCH}/*.jsonl.gz")):
        for line in gzip.open(f, "rt"):
            r = json.loads(line)
            if "Banff" not in r["area"] or not r.get("report"):
                continue
            flags = {(b, a): 0 for b in BANDS for a in ASP.values()}
            for p in r["report"].get("problems") or []:
                if p["type"]["value"] not in ("persistentslab", "deeppersistentslab"):
                    continue
                el = asp = None
                for fct in p.get("factors") or []:
                    alt = (fct.get("graphic") or {}).get("alt", "")
                    if fct["type"]["value"] == "elevation":
                        names = {"Alpine": "Alpine", "Treeline": "Treeline", "belowTreeline": "Below Treeline",
                                 "Below Treeline": "Below Treeline"}
                        el = [names[w.strip()] for w in alt.split(",") if w.strip() in names]
                    elif fct["type"]["value"] == "aspect":
                        asp = [ASP[w.strip()] for w in alt.split(",") if w.strip() in ASP]
                for b in el or []:
                    for a in asp or []:
                        flags[(b, a)] = 1
            for (b, a), v in flags.items():
                rows.append({"date": r["date"], "band": b, "aspect": a, "bulletin": v})
    return pd.DataFrame(rows).drop_duplicates(["date", "band", "aspect"])


def model(d: str) -> pd.DataFrame:
    zb = {z: b for b, zs in BANDS.items() for z in zs}
    rows = []
    for f in glob.glob(f"{d}/*.json"):
        r = json.load(open(f))
        if int(r["winter"][:4]) < 2014:
            continue
        for day, lay in r.get("profiles", {}).items():
            if len(day) != 10 or int(day[5:7]) not in (12, 1, 2, 3, 4):
                continue
            th = np.array([x[0] for x in lay], float)
            above = th[::-1].cumsum()[::-1] - th  # snow above each layer, cm
            pers = any(x[1] in ("FC", "DH", "SH") and x[0] >= 1 and above[k] >= 20 for k, x in enumerate(lay))
            pu = [x[2] for k, x in enumerate(lay) if len(x) > 2 and x[2] is not None and above[k] >= 20]
            fc5 = sum(x[0] for k, x in enumerate(lay) if x[1] in ("FC", "DH", "SH") and 20 <= above[k] <= 120)
            rows.append({"date": day, "band": zb[r["z_band"]], "aspect": r["aspect"], "pers": int(pers),
                         "fc_20_120cm": fc5, "pu_max": max(pu) if pu else 0.0,
                         "pu_high": int(bool(pu) and max(pu) >= 0.6), "hs": float(th.sum())})
    return pd.DataFrame(rows)


def auc(y, s):
    pos, neg = s[y == 1], s[y == 0]
    if not len(pos) or not len(neg):
        return float("nan")
    return float(((pos.to_numpy()[:, None] > neg.to_numpy()[None, :]).mean()
                  + 0.5 * (pos.to_numpy()[:, None] == neg.to_numpy()[None, :]).mean()))


def main():
    b = bulletins()
    m = model(sys.argv[1]).groupby(["date", "band", "aspect"])[["pers", "fc_20_120cm", "pu_max", "pu_high", "hs"]].mean().reset_index()
    d = m.merge(b, on=["date", "band", "aspect"])
    d = d[d.date < "2022-09-01"]  # the 2022-23 archive lacks problems (ADR-193)
    pd.set_option("display.width", 200)
    print(sys.argv[2] if len(sys.argv) > 2 else "", "cases", len(d), "bulletin share", round(d.bulletin.mean(), 2))
    g = d.groupby(["band", "bulletin"])[["pers", "fc_20_120cm", "pu_max", "pu_high", "hs"]].mean().round(2)
    print(g.to_string())
    for band in BANDS:
        x = d[d.band == band]
        print(band, "AUC buried facets", round(auc(x.bulletin, x.pers), 2), "facets 20-120 cm deep",
              round(auc(x.bulletin, x.fc_20_120cm), 2), "max P(unstable)", round(auc(x.bulletin, x.pu_max), 2))
    print("all AUC facets 20-120 cm", round(auc(d.bulletin, d.fc_20_120cm), 2), "max P",
          round(auc(d.bulletin, d.pu_max), 2))
    d.to_csv("data/raw/region_terrain/bulletin_check.csv", index=False)


if __name__ == "__main__":
    main()
