"""Learned hardness fix on the column model's layers (ADR-177, owner 2026-12-02: "Yes" to putting it on the site).

A small boosted-tree model, fitted on the training winters' pits (never the locked 2023-26 winters or later), says
how hard a pit would call each layer the column model outputs, from the layer itself (its hardness, grain form,
place in the snowpack, neighbours) and the weather of the last 1 to 60 days. It changes hardness only: layers are
never added, removed or relabelled, and the model never invents a layer (CLAUDE.md principle 1).

Two fits: ``pits`` for a column started from a pit, ``hidden`` for one built from the weather alone (no pit: the
season start, or the lab's pits-hidden mode, ADR-173), because the column's hardness habits differ between them.

The trees are stored as plain numbers in ``config/hardness_fix.json`` (``scripts/fit_hardness_fix.py`` writes it)
and evaluated here with numpy, so the site and the lab need no fitted-model file of a particular library version.
The genome switch ``proc_sw_hardfix`` (process families, fixed, default off) turns it on. ``SNOWAGENT_HARDFIX`` names
another fit file (a promotion check's refit without its held-out winters); its hash joins the prediction cache key.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from functools import lru_cache
from pathlib import Path

import numpy as np

DEFAULT_FILE = Path(__file__).resolve().parents[4] / "config" / "hardness_fix.json"
MAJORS = ("PP", "DF", "RG", "FC", "DH", "SH", "MF", "IF")
PLOTS = ("BOW", "GOAT", "SIMP", "PARK")
CLASSES = ("surface_hoar", "facets", "depth_hoar", "crust", "other")
WINDOW_DAYS = (1, 3, 7, 14, 30, 60)


def fix_file() -> Path:
    env = os.environ.get("SNOWAGENT_HARDFIX")
    return Path(env) if env else DEFAULT_FILE


def fix_hash() -> str:
    """sha256 (16 hex) of the fit file in use, '' when there is none."""
    f = fix_file()
    return hashlib.sha256(f.read_bytes()).hexdigest()[:16] if f.is_file() else ""


def _major(grain: str | None) -> str:
    g = (grain or "")[:2].upper()
    return g if g in MAJORS else "OT"


def _class(lyr) -> str:
    c = getattr(lyr.critical, "value", str(lyr.critical))
    return c if c in CLASSES else "other"


# --------------------------------------------------------------------------------------------- features


class Windows:
    """Weather summaries in windows ending at an hour of a ``Forcing`` (``wx.t`` hourly, increasing)."""

    def __init__(self, wx) -> None:
        self.t = np.asarray(wx.t, dtype=float)
        self.ta = np.asarray(wx.ta, dtype=float)
        self.pr = np.nan_to_num(np.asarray(wx.psum, dtype=float), nan=0.0).clip(min=0.0)
        self.vw = np.asarray(wx.vw, dtype=float)
        self.rh = np.asarray(wx.rh, dtype=float)
        self.sw = np.asarray(wx.sw, dtype=float)
        self.lw = np.asarray(wx.lw, dtype=float)
        self.cpr = np.concatenate([[0.0], np.cumsum(self.pr)])

    def _sl(self, tv: float, days: float) -> slice:
        lo = int(np.searchsorted(self.t, tv - 24.0 * days, side="right"))
        hi = int(np.searchsorted(self.t, tv, side="right"))
        return slice(lo, hi)

    @staticmethod
    def _f(fn, a: np.ndarray) -> float:
        a = a[np.isfinite(a)]
        return float(fn(a)) if a.size else math.nan

    def at(self, tv: float) -> dict[str, float]:
        f: dict[str, float] = {}
        for d in WINDOW_DAYS:
            s = self._sl(tv, d)
            f[f"ta_mean_{d}d"] = self._f(np.mean, self.ta[s])
            f[f"pr_sum_{d}d"] = float(self.cpr[s.stop] - self.cpr[s.start]) if s.stop > s.start else math.nan
        for d in (3, 7):
            s = self._sl(tv, d)
            ta = self.ta[s]
            f[f"ta_max_{d}d"] = self._f(np.max, ta)
            f[f"ta_min_{d}d"] = self._f(np.min, ta)
            f[f"warm_h_{d}d"] = float(np.sum(ta > -0.5)) if ta.size else math.nan
            f[f"ws_mean_{d}d"] = self._f(np.mean, self.vw[s])
            f[f"ws_max_{d}d"] = self._f(np.max, self.vw[s])
            f[f"rh_mean_{d}d"] = self._f(np.mean, self.rh[s])
            f[f"sw_mean_{d}d"] = self._f(np.mean, self.sw[s])
            f[f"lw_mean_{d}d"] = self._f(np.mean, self.lw[s])
        days = 60.0
        for k in range(60):  # days since the last day (24 h back from the valid hour) with at least 5 mm
            s = self._sl(tv - 24.0 * k, 1)
            if s.stop > s.start and self.cpr[s.stop] - self.cpr[s.start] >= 5.0:
                days = float(k)
                break
        f["days_since_storm"] = days
        return f


CASE_NUM = ([f"ta_mean_{d}d" for d in WINDOW_DAYS] + [f"pr_sum_{d}d" for d in WINDOW_DAYS]
            + [f"{v}_{d}d" for d in (3, 7) for v in ("ta_max", "ta_min", "warm_h", "ws_mean", "ws_max", "rh_mean",
                                                       "sw_mean", "lw_mean")]
            + ["days_since_storm", "hs", "pit_age_h", "pit_hs", "doy_s", "doy_c", "n_layers", "grad_proxy"])
LAYER_NUM = ["hard", "prob", "top", "mid", "bot", "thick_m", "depth_m", "height_m", "hard_above", "hard_below", "k"]
ONE_HOT = {"plot": PLOTS, "major": MAJORS + ("OT",), "maj_above": MAJORS + ("OT", "none"),
           "maj_below": MAJORS + ("OT", "ground"), "cls": CLASSES}
FEATURES = CASE_NUM + LAYER_NUM + [f"{k}={v}" for k, vs in ONE_HOT.items() for v in vs]


def layer_rows(layers, hs: float, win: dict[str, float], pit_age_h: float, pit_hs: float, plot: str,
               doy: float) -> list[dict]:
    """One feature dict per layer (surface first), the raw values before one-hot coding."""
    n = len(layers)
    case = dict(win)
    hsv = float(hs) if hs and hs > 0 else math.nan
    case |= {"hs": hsv, "pit_age_h": pit_age_h, "pit_hs": pit_hs, "doy_s": math.sin(2 * math.pi * doy / 365.25),
             "doy_c": math.cos(2 * math.pi * doy / 365.25), "n_layers": float(n),
             "grad_proxy": (0.0 - win.get("ta_mean_7d", math.nan)) / max(hsv, 0.2) if math.isfinite(hsv) else math.nan,
             "plot": plot}
    rows = []
    for k, ly in enumerate(layers):
        top, bot = ly.top / hsv, min(ly.bottom / hsv, 1.0)
        above = layers[k - 1] if k > 0 else None
        below = layers[k + 1] if k + 1 < n else None
        h = ly.hardness_index
        rows.append(case | {
            "hard": float(h) if h is not None else math.nan, "prob": float(ly.prob), "top": top, "mid": (top + bot) / 2,
            "bot": bot, "thick_m": float(ly.bottom - ly.top), "depth_m": float((ly.top + ly.bottom) / 2),
            "height_m": float(hsv - (ly.top + ly.bottom) / 2),
            "hard_above": float(above.hardness_index) if above is not None and above.hardness_index is not None
            else math.nan,
            "hard_below": float(below.hardness_index) if below is not None and below.hardness_index is not None
            else math.nan,
            "k": float(k), "major": _major(ly.grain), "maj_above": _major(above.grain) if above else "none",
            "maj_below": _major(below.grain) if below else "ground", "cls": _class(ly)})
    return rows


def matrix(rows: list[dict]) -> np.ndarray:
    """Rows of ``layer_rows`` as the model's input (columns ``FEATURES``; NaN where a value is missing)."""
    X = np.full((len(rows), len(FEATURES)), np.nan)
    num = CASE_NUM + LAYER_NUM
    for i, r in enumerate(rows):
        for j, name in enumerate(num):
            v = r.get(name, math.nan)
            X[i, j] = v if v is not None else math.nan
        j = len(num)
        for key, vals in ONE_HOT.items():
            for v in vals:
                X[i, j] = 1.0 if r.get(key) == v else 0.0
                j += 1
    return X


def pit_terms(pit, t_valid: float) -> tuple[float, float]:
    """(hours from the start pit to the valid hour, the pit's snow depth), NaN without a pit."""
    if pit is None:
        return math.nan, math.nan
    from snowagent.lab.agents.common import pit_snow_depth

    hs = pit_snow_depth(pit)
    return float(t_valid - pit.t_rel_h), float(hs) if hs else math.nan


# --------------------------------------------------------------------------------------------- the trees


class Trees:
    """Boosted regression trees stored as arrays: per tree, nodes with feature, threshold, missing-goes-left,
    left, right, leaf flag and value (sklearn's HistGradientBoostingRegressor predictors, learning rate included)."""

    def __init__(self, d: dict) -> None:
        self.baseline = float(d["baseline"])
        self.trees = [{k: np.asarray(v) for k, v in t.items()} for t in d["trees"]]
        self.features = list(d["features"])

    def predict(self, X: np.ndarray) -> np.ndarray:
        out = np.full(X.shape[0], self.baseline)
        rows = np.arange(X.shape[0])
        for t in self.trees:
            node = np.zeros(X.shape[0], dtype=int)
            for _ in range(64):
                leaf = t["leaf"][node].astype(bool)
                if leaf.all():
                    break
                f = t["feature"][node]
                x = X[rows, f]
                go_left = np.where(np.isnan(x), t["missing_left"][node].astype(bool), x <= t["threshold"][node])
                nxt = np.where(go_left, t["left"][node], t["right"][node])
                node = np.where(leaf, node, nxt)
            out += t["value"][node]
        return out


@lru_cache(maxsize=4)
def _load(path: str, digest: str) -> dict[str, Trees]:
    d = json.loads(Path(path).read_text())
    models = {k: Trees(v) for k, v in d["models"].items()}
    for m in models.values():
        if m.features != FEATURES:
            raise ValueError(f"{path}: the fit's features differ from this code's (refit with scripts/fit_hardness_fix.py)")
    return models


def models() -> dict[str, Trees]:
    f = fix_file()
    if not f.is_file():
        raise ValueError(f"hardness fix switched on but {f} is missing")
    return _load(str(f), fix_hash())


WEAK_GRAINS = ("FC", "DH", "SH")
WEAK_MAX_HARD = 2.0  # 4F


def guarded(grain: str, before: float, fixed: float, guard: str) -> float:
    """ADR-228 (outside audit): keep the contrast the fix can flatten. ``crust``: a crust or ice layer is never made
    softer than the model drew it. ``contrast``: that, and facets, depth hoar and surface hoar are never made harder
    than the model drew them or 4F, whichever is harder."""
    if guard == "off" or not math.isfinite(before):
        return fixed
    g = str(grain or "")
    if g.startswith("IF") or (g.startswith("MF") and "cr" in g):
        return max(fixed, before)
    if guard == "contrast" and g[:2] in WEAK_GRAINS:
        return min(fixed, max(before, WEAK_MAX_HARD))
    return fixed


STEP_MODES = ("off", "soften", "split", "raw", "bed")
BED_GRAINS = ("MF", "IF", "RG", "DF", "PP")  # a bed that is not itself faceted snow


def keep_steps(layers, before: list[float | None], mode: str, step: float = 1.0) -> list:
    """ADR-250: keep the bed step under facets and depth hoar that the fix flattens. Pits show a facet or depth hoar
    layer on a melt form, ice or rounded bed as a hand-hardness step (or more) softer than that bed about four times in
    five; the fix, fitted layer by layer, draws both nearer the middle. Only a facet/DH layer (surface first:
    ``layers[k]``) whose layer below is a non-faceted bed is touched; no layer is added, removed or relabelled.
    ``soften``/``split``/``raw`` act where the model drew the step before the fix (``before``) and the fix took it
    away: ``soften`` lowers the weak layer to ``step`` under the bed, ``split`` moves both half the shortfall,
    ``raw`` puts back both layers' hardness from before the fix. ``bed`` softens the weak layer under any melt form or
    ice bed, whatever the model drew before the fix."""
    if mode == "off" or len(layers) < 2:
        return layers
    for k in range(len(layers) - 1):
        a, b = layers[k], layers[k + 1]
        if str(a.grain or "")[:2] not in ("FC", "DH") or str(b.grain or "")[:2] not in BED_GRAINS:
            continue
        if a.hardness_index is None or b.hardness_index is None:
            continue
        ha, hb = float(a.hardness_index), float(b.hardness_index)
        if mode == "bed":
            if str(b.grain or "")[:2] in ("MF", "IF") and hb - ha < step:
                a.hardness_index = float(np.clip(hb - step, 1.0, 6.0))
            continue
        ra, rb = before[k], before[k + 1]
        if ra is None or rb is None or rb - ra < step - 1e-9 or hb - ha >= step:
            continue
        if mode == "soften":
            a.hardness_index = float(np.clip(hb - step, 1.0, 6.0))
        elif mode == "split":
            gap = step - (hb - ha)
            a.hardness_index = float(np.clip(ha - gap / 2, 1.0, 6.0))
            b.hardness_index = float(np.clip(hb + gap / 2, 1.0, 6.0))
        elif mode == "raw":
            a.hardness_index, b.hardness_index = float(ra), float(rb)
    return layers


def apply(layers, hs: float, wx, t_valid: float, pit, plot: str, doy: float, guard: str = "off",
          step_mode: str = "off", step: float = 1.0) -> list:
    """The layers with their hardness replaced by the fit's (clipped to F..I); the same objects, changed in place.
    ``guard`` (gene ``proc_hardfix_guard``, ADR-228) limits the change on crusts and weak grains (``guarded``);
    ``step_mode`` (gene ``proc_hardfix_step``, ADR-250) keeps the bed step under facets (``keep_steps``)."""
    if not layers or not hs or hs <= 0:
        return layers
    before = [ly.hardness_index for ly in layers]
    win = Windows(wx).at(t_valid)
    age, pit_hs = pit_terms(pit, t_valid)
    rows = layer_rows(layers, hs, win, age, pit_hs, plot, doy)
    m = models()["pits" if pit is not None else "hidden"]
    pred = m.predict(matrix(rows))
    for ly, v in zip(layers, pred, strict=True):
        if ly.hardness_index is not None and math.isfinite(v):
            v = guarded(ly.grain, float(ly.hardness_index), float(np.clip(v, 1.0, 6.0)), guard)
            ly.hardness_index = float(np.clip(v, 1.0, 6.0))
    return keep_steps(layers, before, step_mode, step)


def is_on(g: dict) -> bool:
    return g.get("proc_sw_hardfix", "off") == "on"


__all__ = ["FEATURES", "STEP_MODES", "Trees", "Windows", "apply", "guarded", "keep_steps", "fix_file", "fix_hash", "is_on", "layer_rows", "matrix",
           "models", "pit_terms"]
