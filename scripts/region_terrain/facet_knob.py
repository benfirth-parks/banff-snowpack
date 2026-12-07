"""Slower faceting on open slopes: Carver's faceting threshold (col_facet_gradient_k_m) times k at the Parks field
pits away from the plots; k chosen leaving each winter out (exploratory, 2026-12-05)."""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from facet_check import pits  # noqa: E402

KS = [1.0, 1.5, 2.0, 3.0]
BASE = 11.979326428550275  # the main model's col_facet_gradient_k_m


def one(job):
    from carver_at_point import run_point_detail
    p, k = job
    r = run_point_detail(p["lat"], p["lon"], p["season0"],
                         snap=pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18),
                         genes={"col_facet_gradient_k_m": BASE * k})
    return p | {"k": k, "hs_model": r.get("mar1_hs_cm"), "facet_model": r.get("mar1_facet_cm")}


def main():
    ps = [p for p in pits() if p["group"] != "plot"]
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(one, [(p, k) for p in ps for k in KS])))
    d = d.dropna(subset=["hs_model"])
    d = d[d.hs_obs > 0]
    d["err"] = (d.facet_model / d.hs_model.clip(lower=1) - d.facet_obs / d.hs_obs).abs()
    d.to_csv("data/raw/region_terrain/facet_knob.csv", index=False)
    print(d.groupby("k").err.mean().round(3).to_dict())
    held = []
    for s in sorted(d.season0.unique()):
        train = d[d.season0 != s].groupby("k").err.mean()
        k = train.idxmin()
        test = d[(d.season0 == s)]
        held.append({"winter": s, "k": k, "n": test.id.nunique(), "err_k": test[test.k == k].err.mean(),
                     "err_1": test[test.k == 1.0].err.mean()})
    h = pd.DataFrame(held)
    print(h.round(3).to_string())
    w = h.n / h.n.sum()
    print("held-out mean abs error in facet share: chosen k", round((h.err_k * w).sum(), 3), "vs main model", round((h.err_1 * w).sum(), 3))


if __name__ == "__main__":
    main()
