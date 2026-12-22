"""Weather particle filter on the snow depth sensor (ADR-345, lab only, off by default).

Literature idea 9 of the 22 Dec 2026 review (Magnusson et al. 2017; Smyth et al. 2020; Odry et al. 2022): run
the column on many slightly different versions of the visible weather and keep, day by day, the versions whose
snow depth matches the plot's sensor. The forecast is then the column of the best-matching version.

How it runs (``pf_mode`` on, and the plot has a usable sensor in the visible hours):

* ``pf_n`` versions. Version 0 is the weather as it is (today's main model); the others get slowly varying,
  random changes on the hours up to the last sensor reading: air temperature + a drift of standard deviation
  ``SD_T`` K (incoming longwave moved with it), precipitation x a factor (log standard deviation ``SD_P``),
  sunshine x a factor (``SD_SW``) and wind x a factor (``SD_VW``). Temperature, sun and wind drift over about
  three days, precipitation over about one. Forecast hours are not changed. Only ``pf_mode`` and ``pf_n`` are
  genes (the process genome's size guard); the spreads are the constants below, which a genome dict may
  override under ``pf_sd_t`` etc. in a script.
* ``pf_mode`` = ``precip``: the versions take their new snow from precipitation (the sensor is only the
  judge); ``sensor``: they keep taking new snow from the sensor as the main model does, so only settling, melt
  and rain can differ.
* Every ``PF_EVERY_H`` hours with a sensor reading each version is weighed by how close its depth is to the
  sensor (normal error, ``OBS_M``); when the weights get uneven (effective number under half) the versions
  are resampled: good ones are copied, poor ones dropped (systematic resampling).
* At the last sensor reading the best-weighted version is kept and run on to the valid time.

The random numbers come from the case key and ``pf_seed``, so a forecast is repeatable. No look-ahead: only
sensor readings the case shows (up to as-of) are used. Without a usable sensor the plain column runs
unchanged.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import replace

import numpy as np

from snowagent.lab.agents import column as cm
from snowagent.lab.agents.common import latest_season_pit
from snowagent.lab.schemas.benchmark import VisibleBenchmarkCase

PF_EVERY_H = 24  # hours between weighings
TAU_SLOW_H = 72.0  # correlation time of the temperature, sun and wind drifts
TAU_P_H = 24.0  # correlation time of the precipitation factor
MIN_SENSOR_H = 48  # fewer visible sensor hours than this: no filter
SD_T, SD_P, SD_SW, SD_VW = 1.5, 0.5, 0.2, 0.3  # K; log factors
OBS_M = 0.04  # assumed sensor error (m) when weighing


def is_on(g: dict) -> bool:
    return str(g.get("pf_mode", "off")) != "off" and int(round(float(g.get("pf_n", 0)))) > 1


def _ar1(rng: np.random.Generator, n: int, tau_h: float) -> np.ndarray:
    """A unit-variance AR(1) series of ``n`` hours with correlation time ``tau_h``."""
    a = math.exp(-1.0 / tau_h)
    e = rng.standard_normal(n) * math.sqrt(1.0 - a * a)
    x = np.empty(n)
    x[0] = rng.standard_normal() if n else 0.0
    for k in range(1, n):
        x[k] = a * x[k - 1] + e[k]
    return x


def perturbed(wx: cm.Forcing, g: dict, rng: np.random.Generator, last: int, keep_sensor: bool) -> cm.Forcing:
    """One weather version: drifts on hours ``0..last`` (the last sensor reading), none after."""
    n = len(wx.t)
    m = np.zeros(n)
    m[: last + 1] = 1.0
    dt = float(g.get("pf_sd_t", SD_T)) * _ar1(rng, n, TAU_SLOW_H) * m
    fp = np.exp(float(g.get("pf_sd_p", SD_P)) * _ar1(rng, n, TAU_P_H) * m)
    fsw = np.exp(float(g.get("pf_sd_sw", SD_SW)) * _ar1(rng, n, TAU_SLOW_H) * m)
    fvw = np.exp(float(g.get("pf_sd_vw", SD_VW)) * _ar1(rng, n, TAU_SLOW_H) * m)
    ta = wx.ta + dt
    lw = wx.lw + 4.0 * 0.98 * 5.670374e-8 * np.power(np.maximum(wx.ta + 273.15, 200.0), 3) * dt
    return replace(wx, ta=ta, lw=lw, psum=wx.psum * fp, sw=wx.sw * fsw, vw=wx.vw * fvw,
                   hs=wx.hs if keep_sensor else None)


def _systematic(w: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    n = len(w)
    c = np.cumsum(w)
    c[-1] = 1.0
    return np.searchsorted(c, (rng.random() + np.arange(n)) / n)


def simulate(case: VisibleBenchmarkCase, g: dict, make_ext) -> tuple[cm.Column, dict]:
    """``column.simulate`` with the weather filter; ``make_ext()`` gives a fresh extension per version."""
    pit = latest_season_pit(case)
    wx = cm.column_forcing(case, pit.t_rel_h if pit is not None else -math.inf)
    plot = str(getattr(case.site_code, "value", case.site_code))
    horizon = float(case.horizon_hours)
    hs = wx.hs if cm.plot_sensor_used(g, plot) else None
    t = wx.t
    i0 = 0 if pit is None else int(np.searchsorted(t, pit.t_rel_h - 1e-6))
    ok = np.zeros(len(t), dtype=bool)
    if hs is not None:
        ok = np.isfinite(hs) & (t <= horizon + 1e-6)
        ok[:i0] = False
    if not is_on(g) or ok.sum() < MIN_SENSOR_H:
        col, notes = cm.simulate(case, g, make_ext())
        notes["pf"] = "off" if not is_on(g) else "no sensor"
        return col, notes
    mode = str(g["pf_mode"])
    n = int(round(float(g["pf_n"])))
    sd_obs = float(g.get("pf_obs_m", OBS_M))
    last = int(np.flatnonzero(ok)[-1])
    key = f"{case.case_key}|{int(round(float(g.get('pf_seed', 0))))}".encode()
    rng = np.random.default_rng(int.from_bytes(hashlib.sha256(key).digest()[:8], "little"))
    keep_sensor = mode == "sensor"
    wxs = [wx if keep_sensor else replace(wx, hs=None)]
    wxs += [perturbed(wx, g, rng, last, keep_sensor) for _ in range(n - 1)]
    runs = [cm.ColumnRun(w, pit, g, make_ext(), plot, horizon) for w in wxs]
    scale = runs[0].hs_scale
    off = 0.0
    if pit is not None and np.isfinite(hs[i0]):
        off = (hs[i0] * scale - runs[0].col.hs) * g["col_sensor_offset_weight"]
    logw = np.zeros(n)
    sq = np.zeros(n)
    nobs = 0
    resamples = 0
    since = 0
    for i in range(i0, last + 1):
        for r in runs:
            r.step(i)
        since += 1
        if ok[i] and (since >= PF_EVERY_H or i == last):
            since = 0
            target = hs[i] * scale - off
            d = np.array([r.col.hs - target for r in runs])
            sq += d * d
            nobs += 1
            logw += -0.5 * (d / sd_obs) ** 2
            w = np.exp(logw - logw.max())
            w /= w.sum()
            if i < last and 1.0 / float((w * w).sum()) < n / 2:
                idx = _systematic(w, rng)
                runs = [runs[j].clone(wxs[k]) for k, j in enumerate(idx)]
                sq = sq[idx]
                logw = np.zeros(n)
                resamples += 1
    w = np.exp(logw - logw.max())
    w /= w.sum()
    best = int(np.argmax(w))
    run = runs[best]
    ess = 1.0 / float((w * w).sum())
    for i in range(last + 1, len(t)):
        if t[i] > horizon + 1e-6:
            break
        run.step(i)
    run.finish()
    notes = run.notes
    notes.update({"pf": mode, "pf_n": n, "pf_resamples": resamples, "pf_ess_end": round(ess, 2),
                  "pf_rms_m": round(math.sqrt(sq[best] / max(nobs, 1)), 3)})
    return run.col, notes


__all__ = ["is_on", "perturbed", "simulate"]
