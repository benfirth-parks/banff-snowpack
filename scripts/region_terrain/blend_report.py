"""Leave-one-winter-out report for blend_pits.py (training winters only)."""
import json
from pathlib import Path

import pandas as pd
import region_blend as rb

from snowagent.obs.region_check import compare_pit

TABLES = Path("data/raw/region_terrain/blend_tables.json")
CSV = Path("data/raw/region_terrain/blend_pits.csv")


def score(tr, layers):
    c = compare_pit(tr, layers)
    w = c.get("weak_layers") or {}
    return {"match": c.get("layer_type_match"), "weak_pit": w.get("pit"), "found": w.get("found"),
            "extra": w.get("map_extra"), "crust_pit": (c.get("crusts") or {}).get("pit"),
            "crust_map": (c.get("crusts") or {}).get("map")}


def report(pits):
    rows = []
    for w in sorted({p["season0"] for p in pits}):
        train = [p for p in pits if p["season0"] != w]
        tabs = {k: rb.fit(k, train) for k in rb.KINDS}
        for p in (q for q in pits if q["season0"] == w):
            ver = {"G0": p["layers"], "G1": rb.plain_guess(p["layers"])}
            ver |= {k: rb.apply(k, tabs[k], p["layers"], p["month"], tabs["G2"] if k == "B4" else None) for k in rb.KINDS}
            for k, lay in ver.items():
                rows.append({"id": p["id"], "winter": w, "month": p["month"],
                             "where": "plot" if p["group"] == "plot" else "away", "v": k} | score(p["tr"], lay))
    d = pd.DataFrame(rows).dropna(subset=["match"])
    d.to_csv(CSV, index=False)
    pd.set_option("display.width", 200)
    print("pits:", d.id.nunique(), d[d.v == "G0"]["where"].value_counts().to_dict())
    print("\nlayer-type match, mean over pits")
    t = d.pivot_table(index="v", columns="where", values="match").round(3)
    t["all"] = d.groupby("v").match.mean().round(3)
    print(t.to_string())
    print("\nby month (all pits)")
    print(d.pivot_table(index="v", columns="month", values="match").round(3).to_string())
    print("\nby winter (all pits)")
    bw = d.pivot_table(index="v", columns="winter", values="match").round(3)
    print(bw.to_string())
    print("winters better than the map:", {k: int((bw.loc[k] > bw.loc["G0"]).sum()) for k in bw.index if k != "G0"})
    b = d[d.v == "G0"].set_index("id").match
    for k in sorted(set(d.v) - {"G0"}):
        x = d[d.v == k].set_index("id").match - b
        print(f"{k}: pits better {int((x > 0.005).sum())}, worse {int((x < -0.005).sum())}, same {int((x.abs() <= 0.005).sum())}")
    print("\nweak layers and crusts, totals")
    print(d.groupby("v")[["weak_pit", "found", "extra", "crust_pit", "crust_map"]].sum().to_string())
    print(d.groupby(["where", "v"])[["weak_pit", "found", "extra"]].sum().to_string())
    final = {k: {json.dumps(key): v for key, v in rb.fit(k, pits).items()} for k in rb.KINDS}
    TABLES.write_text(json.dumps(final))
