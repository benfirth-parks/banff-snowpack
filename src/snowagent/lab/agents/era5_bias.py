"""ERA5 temperature (and snowfall) brought in line with the plot stations (ADR-175, a test switch of the process family).

The lab's cases take their weather from the plot stations where they reported and from the ERA5 nearest cell
otherwise (the 1997-2014 winters, and station gaps). ERA5 is moved to the plot's height by the lapse rate only, so
at every Banff plot and at Parker Ridge it runs 2 to 5 K colder than the station in winter (worst Nov-Jan). The
site's own ERA5-only SNOWPACK runs correct this (``config/era5_transfer.yaml``, ADR-025); the lab never did.

``config/era5_bias.yaml`` (``scripts/fit_era5_bias.py``, fitted on station-overlap winters that are neither locked
nor blind) holds per plot the mean station-minus-ERA5 temperature by month, separately for wet hours (ERA5
precipitation >= 0.2 mm) and dry hours, and the gauge/ERA5 precipitation ratio of the overlap (the gauge with the
plot's adopted factor). The process genes ``proc_sw_e5ta`` (off / month / wetdry) and ``proc_e5ta_frac`` (share of
the offset applied) warm the ERA5 hours; ``proc_sw_e5ps`` (off / on) puts ERA5 snowfall on the gauge's level. ``proc_sw_wlevel`` (off / down / up) puts the
station wind hours (ridge-top stations at Goat's Eye and Simpson) on ERA5's level, or ERA5's hours on the
station's, by the ratio of their mean winds.
Station and GFS hours are untouched. ``SNOWAGENT_ERA5_BIAS`` names another table (a held-out fold's own fit); its
hash then joins the prediction cache key.
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
import yaml

REPO = Path(__file__).resolve().parents[4]
TABLE = REPO / "config" / "era5_bias.yaml"
ENV = "SNOWAGENT_ERA5_BIAS"
WET_MM_H = 0.2
STATION_AT_PLOT = {"bow_summit"}  # wind measured at the plot (the others: ridge or valley stations away from it)


def table_path() -> Path:
    return Path(os.environ.get(ENV) or TABLE)


@lru_cache(maxsize=4)
def _load(path: str) -> dict:
    p = Path(path)
    return yaml.safe_load(p.read_text())["plots"] if p.is_file() else {}


def override_hash() -> str | None:
    """The overriding table's content hash (None without an override): cached predictions of another fit differ."""
    if not os.environ.get(ENV):
        return None
    return hashlib.sha256(table_path().read_bytes()).hexdigest()[:16]


def active(g: dict) -> bool:
    return (str(g.get("proc_sw_e5ta", "off")) != "off" or str(g.get("proc_sw_e5ps", "off")) == "on"
            or str(g.get("proc_sw_wlevel", "off")) != "off")


def apply(wx, plot_id: str, g: dict, era5_factor: float):
    """A copy of the forcing ``wx`` with its ERA5 hours corrected as the genes say (``wx`` itself is cached and
    shared, so it is never changed)."""
    rec = _load(str(table_path())).get(plot_id)
    if not rec or wx.ta_era5 is None or wx.month is None:
        return wx
    ta, psum = wx.ta, wx.psum
    mode = str(g.get("proc_sw_e5ta", "off"))
    if mode != "off":
        frac = float(g.get("proc_e5ta_frac", 1.0))
        m = wx.month.astype(int)
        if mode == "wetdry":
            wet = wx.psum / max(era5_factor, 1e-6) >= WET_MM_H  # the ERA5 hour's own precipitation
            off_w = np.array([rec["ta_wet"].get(k, 0.0) for k in range(13)], dtype=float)
            off_d = np.array([rec["ta_dry"].get(k, 0.0) for k in range(13)], dtype=float)
            off = np.where(wet, off_w[m], off_d[m])
        elif mode == "night":  # ADR-176: the night offset (the stations read warm in sun) applied at every hour
            off = np.array([rec.get("ta_night", rec["ta_month"]).get(k, 0.0) for k in range(13)], dtype=float)[m]
        else:
            off = np.array([rec["ta_month"].get(k, 0.0) for k in range(13)], dtype=float)[m]
        ta = np.where(wx.ta_era5, wx.ta + frac * off, wx.ta)
    if str(g.get("proc_sw_e5ps", "off")) == "on" and wx.psum_era5 is not None and rec.get("psum_ratio"):
        psum = np.where(wx.psum_era5, wx.psum * float(rec["psum_ratio"]) / max(era5_factor, 1e-6), wx.psum)
    vw = wx.vw
    wmode = str(g.get("proc_sw_wlevel", "off"))
    if wmode != "off" and wx.vw_station is not None and rec.get("wind_ratio"):
        r = float(rec["wind_ratio"])  # ERA5 mean wind / station mean wind, Nov-Apr of the station winters
        if wmode == "plot":  # the level of the plot itself: Bow Summit's station stands at its plot
            wmode = "up" if plot_id in STATION_AT_PLOT else "down"
        if wmode == "down":  # station hours to ERA5's level (the plots are sheltered clearings)
            vw = np.where(wx.vw_station, wx.vw * r, wx.vw)
        else:  # "up": ERA5 hours to the station's level
            vw = np.where(wx.vw_station | ~wx.measured, wx.vw, wx.vw / max(r, 1e-6))
    return dataclasses.replace(wx, ta=ta, psum=psum, vw=vw)
