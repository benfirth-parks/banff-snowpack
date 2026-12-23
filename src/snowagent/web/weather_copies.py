"""Where slightly different weather changes the main model's layers (ADR-580).

The main model draws one profile from one set of weather. Its weather is uncertain, so the daily run also steps the
same model ``N_COPIES`` more times, each on weather that drifts slowly and randomly by about the size of the known
input errors, and records for every layer of the shown profile the share of copies that draw another kind of grain
at the same relative height. On past winters (open winters, leave one winter out, then once on six hidden winters)
the snow the copies disagree on matched the next pit far less often than the snow they agree on, beyond what the
layer confidence table (ADR-288) already says. The copies only rate the shown profile: they never change a layer,
and no copy is shown.

Three parts, kept together so the daily run, the fit and the page use the same definitions:

* ``perturbed``: one copy's weather. Air temperature gets a drift of standard deviation ``SD_T`` K (incoming
  longwave moved with it), precipitation, sunshine and wind a factor of log standard deviation ``SD_P``, ``SD_SW``
  and ``SD_VW``. Temperature, sun and wind drift over about three days, precipitation over about one. Sensor snow
  depth is left as it is. The drift depends only on the copy number, the key (plot and season) and the hour, so a
  day's run repeats the earlier days' drifts.
* ``layer_disagreement``: the share of copies, per layer of the shown profile, that differ in grain group.
* ``fit`` / ``adjust``: how often past pits showed the model's grain group, given the table's share and the
  disagreement (a logistic fit per run type). ``web/weather-copies.js`` applies ``adjust`` on the page.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import replace

import numpy as np
import pandas as pd

from snowagent.web import layer_confidence as lc

VERSION = "weather-copies-1"
DECISION = "ADR-580"
N_COPIES = 10
SD_T, SD_P, SD_SW, SD_VW = (
    1.5,
    0.5,
    0.2,
    0.3,
)  # K; log factors (as tested, and as ADR-345)
TAU_SLOW_H, TAU_P_H = 72.0, 24.0  # correlation time of the drifts, hours
SIGMA_SB = 5.670374e-8
P_MIN, P_MAX = 0.01, 0.99
LAB_GROUPS = {
    "new": "new",
    "round": "rounds",
    "rounds": "rounds",
    "facet": "facets",
    "facets": "facets",
    "melt": "melt",
    "hoar": "hoar",
}  # the test extract's group names -> the table's


def _ar1(seed: str, n: int, tau_h: float) -> np.ndarray:
    """A unit-variance AR(1) series of ``n`` hours; a longer series starts with the shorter one."""
    rng = np.random.default_rng(
        int.from_bytes(hashlib.sha256(seed.encode()).digest()[:8], "little")
    )
    a = math.exp(-1.0 / tau_h)
    e = rng.standard_normal(n + 1)
    x = np.empty(n)
    if n:
        x[0] = e[0]
        s = math.sqrt(1.0 - a * a)
        for k in range(1, n):
            x[k] = a * x[k - 1] + s * e[k]
    return x


def perturbed(wx, member: int, key: str):
    """Copy ``member`` (1..) of the forcing ``wx`` (the lab column's ``Forcing``); member 0 is ``wx`` itself."""
    if member == 0:
        return wx
    n = len(wx.t)
    dt = SD_T * _ar1(f"{member}|{key}|ta", n, TAU_SLOW_H)
    fp = np.exp(SD_P * _ar1(f"{member}|{key}|psum", n, TAU_P_H))
    fsw = np.exp(SD_SW * _ar1(f"{member}|{key}|sw", n, TAU_SLOW_H))
    fvw = np.exp(SD_VW * _ar1(f"{member}|{key}|vw", n, TAU_SLOW_H))
    lw = (
        wx.lw
        + 4.0 * 0.98 * SIGMA_SB * np.power(np.maximum(wx.ta + 273.15, 200.0), 3) * dt
    )
    return replace(
        wx, ta=wx.ta + dt, lw=lw, psum=wx.psum * fp, sw=wx.sw * fsw, vw=wx.vw * fvw
    )


def _cells(rows: list[list], n: int) -> list[str | None]:
    """The grain group of each of ``n`` equal steps from the surface down, for display rows [top_cm, bottom_cm,
    grain, ...] (heights above ground, top first)."""
    out: list[str | None] = [None] * n
    if not rows:
        return out
    hs = float(rows[0][0])
    if hs <= 0:
        return out
    for r in rows:
        a, b = (hs - float(r[0])) / hs, (hs - float(r[1])) / hs
        g = lc.grain_group(r[2])
        for i in range(max(0, math.ceil(a * n - 0.5)), min(n, math.ceil(b * n - 0.5))):
            out[i] = g
    return out


def layer_disagreement(
    rows: list[list], copies: list[list[list]]
) -> list[float | None]:
    """Per display row of the shown profile: the mean, over the row's height, of the share of ``copies`` (their
    rows at the same time) that draw another grain group at the same relative height. None for a row with no known
    grain group or too thin to hold a step; an empty copy (no snow) differs everywhere.
    """
    if not rows or not copies:
        return [None] * len(rows)
    hs = float(rows[0][0])
    n = max(int(round(hs)), 1)
    own = _cells(rows, n)
    others = [_cells(c, n) for c in copies]
    diff = [sum(o[i] != own[i] for o in others) / len(others) for i in range(n)]
    out: list[float | None] = []
    for r in rows:
        a, b = (hs - float(r[0])) / hs, (hs - float(r[1])) / hs
        idx = range(max(0, math.ceil(a * n - 0.5)), min(n, math.ceil(b * n - 0.5)))
        if lc.grain_group(r[2]) is None or not len(idx):
            out.append(None)
        else:
            out.append(round(sum(diff[i] for i in idx) / len(idx), 2))
    return out


# --------------------------------------------------------------------------------------------- fit


def _logit(p):
    p = np.clip(p, P_MIN, P_MAX)
    return np.log(p / (1.0 - p))


def adjust(own: float, dis: float, coef: list[float]) -> float:
    """The share of past pits that showed the model's grain group, given the table's share ``own`` and the copies'
    disagreement ``dis`` (0..1); the page's ``WeatherCopies.adjust`` does the same."""
    z = coef[0] + coef[1] * float(_logit(own)) + coef[2] * dis
    return 1.0 / (1.0 + math.exp(-z))


def _irls(x: np.ndarray, s: np.ndarray, n: np.ndarray, steps: int = 40) -> np.ndarray:
    b = np.zeros(x.shape[1])
    for _ in range(steps):
        p = 1.0 / (1.0 + np.exp(-x @ b))
        w = n * p * (1.0 - p) + 1e-9
        b = b + np.linalg.solve(
            (x * w[:, None]).T @ x + 1e-6 * np.eye(x.shape[1]), x.T @ (s - n * p)
        )
    return b


def table_share(layers: pd.DataFrame, table: dict) -> np.ndarray:
    """The confidence table's share for each layer's own group (``layers``: group, mode, rel, month)."""
    order = table["order"]
    out = np.empty(len(layers))
    for j, (g, mode, rel, month) in enumerate(
        zip(
            layers["group"], layers["mode"], layers["rel"], layers["month"], strict=True
        )
    ):
        g = LAB_GROUPS[g]
        cell = table["grain"][f"{g}|{mode}|{lc.band(rel)}|{lc.season_part(int(month))}"]
        out[j] = cell["p"][order.index(g)]
    return out


def fit(layers: pd.DataFrame, table: dict) -> dict:
    """Coefficients per run type (``pits``, ``hide``) and a leave-one-winter-out check per area and run type.
    ``layers``: one row per layer of the main model's profile on a past test (area, mode, season, month, group, rel,
    dis, n, s: of ``n`` cm with a pit grain, ``s`` showed the layer's group). Open winters only (the caller drops
    the rest)."""
    d = layers[layers["n"] > 0].reset_index(drop=True)
    d = d.assign(pt=table_share(d, table))
    n, s = d["n"].to_numpy(float), d["s"].to_numpy(float)
    x = np.column_stack(
        [np.ones(len(d)), _logit(d["pt"].to_numpy()), d["dis"].to_numpy(float)]
    )
    coef, held = {}, {}
    for mode in lc.MODES:
        m = (d["mode"] == mode).to_numpy()
        if not m.any():
            continue
        coef[mode] = [round(float(v), 4) for v in _irls(x[m], s[m], n[m])]
        pc = np.full(len(d), np.nan)
        for season in sorted(set(d.loc[m, "season"])):
            te = m & (d["season"] == season).to_numpy()
            tr = m & ~te
            pc[te] = 1.0 / (1.0 + np.exp(-x[te] @ _irls(x[tr], s[tr], n[tr])))
        pt = np.clip(d["pt"].to_numpy(), P_MIN, P_MAX)
        for area in sorted(set(d.loc[m, "area"])):
            k = m & (d["area"] == area).to_numpy()
            bt = float(
                (s[k] * (1 - pt[k]) ** 2 + (n[k] - s[k]) * pt[k] ** 2).sum()
                / n[k].sum()
            )
            bc = float(
                (s[k] * (1 - pc[k]) ** 2 + (n[k] - s[k]) * pc[k] ** 2).sum()
                / n[k].sum()
            )
            lo, hi = k & (d["dis"] <= 0.1).to_numpy(), k & (d["dis"] >= 0.3).to_numpy()
            held[f"{area}-{mode}"] = {
                "tests": int(d.loc[k, "case_id"].nunique()),
                "winters": int(d.loc[k, "season"].nunique()),
                "brier_table": round(bt, 4),
                "brier_with_copies": round(bc, 4),
                "right_when_agree": round(float(s[lo].sum() / max(n[lo].sum(), 1)), 3),
                "right_when_disagree": round(
                    float(s[hi].sum() / max(n[hi].sum(), 1)), 3
                ),
                "snow_share_disagree": round(float(n[hi].sum() / n[k].sum()), 3),
            }
    return {"coef": coef, "held_out": held}
