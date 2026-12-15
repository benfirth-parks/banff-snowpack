"""ERA5 air temperature brought in line with the plot stations (ADR-175 month offsets; ADR-234 quantile map).

The lab's cases take their weather from the plot stations where they reported and from the ERA5 nearest cell
otherwise (the 1997-2014 winters, and station gaps). ERA5 is moved to the plot's height by the lapse rate only, so
at every Banff plot and at Parker Ridge it runs 2 to 5 K colder than the station in winter (worst Nov-Jan).

ADR-175 raised every ERA5 hour by the month's mean gap. That pushed mild hours over 0 degC and made false crusts,
and two retrains (ADR-175/176) only got back to a tie. ADR-234 moves each ERA5 hour to the station temperature of
the same rank in that month (``ta_qmap`` in ``config/era5_bias.yaml``, fitted by ``scripts/fit_era5_bias.py`` on
station winters that are neither locked nor blind), so cold clear nights take the large cold-tail gap and mild
hours the small mild-tail gap. ``proc_e5ta_top_c`` fades the correction out between that ERA5 temperature and
3 K above it, so a run can keep near-freezing hours exactly as ERA5 has them.

Genes (proc_weather, fixed and off by default): ``proc_sw_e5ta`` (off / month / qmap), ``proc_e5ta_frac`` (share
of the correction applied), ``proc_e5ta_top_c``. Station and forecast hours are untouched. ``SNOWAGENT_ERA5_BIAS``
names another table (a held-out fold's own fit); its hash then joins the prediction cache key.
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
FADE_K = 3.0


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
    return str(g.get("proc_sw_e5ta", "off")) != "off"


def offsets(ta_c: np.ndarray, month: np.ndarray, rec: dict, mode: str) -> np.ndarray:
    """Station-minus-ERA5 correction (K) for ERA5 temperatures ``ta_c`` (degC) in calendar ``month``."""
    off = np.zeros_like(ta_c, dtype=float)
    if mode == "month":
        tab = np.array([rec.get("ta_month", {}).get(k, 0.0) for k in range(13)], dtype=float)
        return tab[month]
    qm = rec.get("ta_qmap", {})
    for m in np.unique(month):
        q = qm.get(int(m))
        if not q:
            continue
        e5, st = np.asarray(q["era5"], dtype=float), np.asarray(q["station"], dtype=float)
        gap = st - e5
        sel = month == m
        # inside the fitted range: the gap of the same rank; outside: the end quantile's gap (no extrapolation)
        off[sel] = np.interp(ta_c[sel], e5, gap)
    return off


def apply(wx, plot_id: str, g: dict):
    """A copy of the forcing ``wx`` with its ERA5 temperature hours corrected as the genes say (``wx`` itself is
    cached and shared, so it is never changed)."""
    rec = _load(str(table_path())).get(plot_id)
    if not rec or wx.ta_era5 is None or wx.month is None:
        return wx
    mode = str(g.get("proc_sw_e5ta", "off"))
    if mode == "off":
        return wx
    frac = float(g.get("proc_e5ta_frac", 1.0))
    off = offsets(wx.ta, wx.month.astype(int), rec, mode)
    top = float(g.get("proc_e5ta_top_c", 40.0))
    fade = np.clip((top + FADE_K - wx.ta) / FADE_K, 0.0, 1.0)  # 1 below top, 0 from top + 3 K
    ta = np.where(wx.ta_era5, wx.ta + frac * off * fade, wx.ta)
    return dataclasses.replace(wx, ta=ta)
