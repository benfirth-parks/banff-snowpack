"""Past winters (2021-22..2025-26): GFS 00 UTC daily runs vs the plot's measured forcing and snow depth sensor,
per plot, run and forecast day (1-3). Adds the earlier runs' forecasts of the same day (lagged runs) so a
correction can ask whether consecutive runs agree on a storm. Forcing-level table only, no snow model.
    python scripts/storm_boost/table.py OUT.csv
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.baseline.run import plot_unit
from snowagent.baseline.snow_depth import observed_snow_depth
from snowagent.forecast.gfs_point import gfs_hourly
from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
from snowagent.web.build import _plot_cfg, season_forcing, station_loader
from snowagent.weather.sources import gfs_run_path


def season(args):
    plot, y = args
    cfg = _plot_cfg(plot)
    p = cfg["plots"][plot]
    pf, start, end, mode = season_forcing(plot, y)
    obs = pf.data
    gauge = ~pf.sources["psum"].astype(str).str.contains("era5|gfs|casr", case=False)
    hs = observed_snow_depth(p.get("hs_check", []), station_loader(cfg))
    unit = plot_unit(plot, p["lat"], p["lon"], p["elevation_m"])
    runs = {}
    for run in pd.date_range(f"{y}-10-29", f"{y+1}-04-30", freq="D", tz="UTC"):
        f = gfs_run_path(run)
        if not f.exists():
            continue
        try:
            g, ge = gfs_hourly(pd.read_csv(f), p["gfs_point"])
        except (KeyError, IndexError, ValueError):
            continue
        g = g[g.index <= run + pd.Timedelta(hours=72)].dropna()
        if len(g) < 72:
            continue
        runs[run] = build_unit_forcing(g, p["lat"], p["lon"], ge, unit, ForcingConfig()).smet
    rows = []
    for run, uf in runs.items():
        if run < pd.Timestamp(f"{y}-11-01", tz="UTC"):
            continue
        for k in range(3):
            a, b = run + pd.Timedelta(hours=24 * k), run + pd.Timedelta(hours=24 * (k + 1))
            idx = uf.index[(uf.index > a) & (uf.index <= b)]
            o = obs.reindex(idx)
            r = {"plot": plot, "season": y, "run": run.isoformat(), "day": k + 1,
                 "p_gfs": float(uf.loc[idx, "PSUM"].sum()),
                 "p_gfs_max3h": float(uf.loc[idx, "PSUM"].rolling(3).sum().max()),
                 "t_gfs": float(uf.loc[idx, "TA"].mean() - 273.15),
                 "p_obs": float(o["psum"].sum()) if o["psum"].notna().all() else np.nan,
                 "gauge_ok": bool(gauge.reindex(idx).fillna(False).all()),
                 "t_obs": float(o["ta"].mean() - 273.15) if o["ta"].notna().all() else np.nan,
                 "hs_a": float(hs.get(a, np.nan)) if hs is not None and len(hs) else np.nan,
                 "hs_b": float(hs.get(b, np.nan)) if hs is not None and len(hs) else np.nan}
            for lag in (1, 2):  # the same 24 h window in the runs issued lag days earlier
                pr = runs.get(run - pd.Timedelta(days=lag))
                if pr is not None and k + lag < 3:
                    w = (pr.index > a) & (pr.index <= b)
                    r[f"p_lag{lag}"] = float(pr.loc[w, "PSUM"].sum())
            rows.append(r)
    return rows


if __name__ == "__main__":
    jobs = [(p, y) for p in ("goats_eye", "simpson", "bow_summit") for y in range(2021, 2026)]
    with ProcessPoolExecutor(4) as ex:
        rows = [r for rs in ex.map(season, jobs) for r in rs]
    pd.DataFrame(rows).to_csv(sys.argv[1], index=False)
    print(len(rows))
