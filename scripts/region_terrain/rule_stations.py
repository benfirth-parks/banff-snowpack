"""Leave-one-station-out check of the snowfall rules at the 5 Parks stations, training winters (exploratory,
2026-12-07): each station is run as if it had no sensor, its boost transferred from the nearest OTHER station by
combined (nearest + 0.14/100 m above it) or casr_wet (same, x CaSR/ERA5 wetness ratio when wetter, cap 1.5).
Daily depth error Dec-Mar against the station's own sensor."""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from region_columns import winter_end  # noqa: E402
from region_rules import casr_transfer  # noqa: E402
from snow_rule_loso import NEED  # noqa: E402
from station_depth_test import SEASONS, ST, observed  # noqa: E402


def one(job):
    from carver_at_point import run_point

    from snowagent.contracts import TerrainUnit
    from snowagent.terrain.units import site_unit
    k, y, v = job
    lat, lon, z = ST[k][:3]
    fn = casr_transfer(1.0 if v == "casr_wet" else 0.0, exclude=k, wet_only=True, cap=1.5)
    b = fn(lat, lon, z, None)
    u = site_unit(f"st-{k}", "region", "flat-open-v1", lat, lon, z)
    hs = run_point(lat, lon, z, y, b, unit=TerrainUnit(**json.loads(u.model_dump_json())), end_date=winter_end(y))
    hs.index = hs.index.tz_localize(None)
    return k, y, v, b, hs


def main():
    obs = observed()
    jobs = [(k, y, v) for k in NEED for y in SEASONS for v in ("combined", "casr_wet")
            if len(obs[k][f"{y}-12-01":f"{y + 1}-03-31"]) >= 60]
    rows = []
    with ProcessPoolExecutor(4) as ex:
        for k, y, v, b, s in ex.map(one, jobs):
            o = obs[k][f"{y}-12-01":f"{y + 1}-03-31"]
            e = (s.reindex(o.index) - o).dropna() * 100
            rows.append({"station": k, "season": y, "rule": v, "boost": round(b, 2), "bias_cm": e.mean(),
                         "mae_cm": e.abs().mean()})
    d = pd.DataFrame(rows)
    d.to_csv("data/raw/region_terrain/rule_stations.csv", index=False)
    print(d.groupby(["station", "rule"])[["boost", "bias_cm", "mae_cm"]].mean().round(1).unstack().to_string())
    print(d.groupby("rule").mae_cm.mean().round(1).to_dict())


if __name__ == "__main__":
    main()
