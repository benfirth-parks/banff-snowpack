"""Shared reading of the archived forecasts and the plots' measured temperature."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

PLOTS = ("bow_summit", "goats_eye", "simpson")
MODELS = ["gfs_global", "ecmwf_ifs025", "gem_global", "gem_regional", "gem_hrdps_continental", "icon_global",
          "meteofrance_arpege_world", "ukmo_global_deterministic_10km", "jma_gsm"]
CONTROL = {1: "gem_hrdps_continental", 2: "gfs_global"}  # days back -> the model the site uses for those hours


def read(folder, plot, var, lead):
    """Valid hour x model, one lead; column ``season``."""
    out = []
    for f in sorted(Path(folder).glob(f"{plot}_*.json")):
        h = pd.DataFrame(json.loads(f.read_text())["hourly"])
        t = pd.to_datetime(h.pop("time"), utc=True)
        d = pd.DataFrame({m: pd.to_numeric(h[f"{var}_previous_day{lead}_{m}"], errors="coerce").to_numpy(float)
                          for m in MODELS if f"{var}_previous_day{lead}_{m}" in h}, index=t)
        d = d.loc[:, d.notna().mean() > 0.05]
        d["season"] = int(f.stem.rsplit("_", 1)[1])
        out.append(d)
    return pd.concat(out).sort_index()


def measured_ta(plot, y):
    """Plot temperature (deg C) at hours a station gave it; the hours reanalysis or a forecast filled are left out."""
    from snowagent.web.build import season_forcing
    now = min(pd.Timestamp(f"{y + 1}-05-15", tz="UTC"), pd.Timestamp.now(tz="UTC").floor("h"))
    pf, *_ = season_forcing(plot, y, now)
    src = pf.sources["ta"].astype(str)
    ok = ~src.str.contains("era5|gfs|casr|hrdps|nan|missing", case=False)
    return (pf.data["ta"].where(ok) - 273.15).dropna(), src.value_counts().to_dict()
