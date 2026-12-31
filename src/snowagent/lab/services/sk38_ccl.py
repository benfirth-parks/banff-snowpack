"""SK38-CCL (ADR-1001): can a skier start a crack that spreads? The critical crack length of a layer divided by the
crack length a skier starts in it, on a virtual 38 degree slope. Under 1 the skier's crack is long enough to spread;
0 means the slab's own weight already exceeds the layer's strength. The AWSOME dashboards show the same number.

Written from the published equations (nothing copied from the AWSOME code, which is only used to compare answers):

- **Slab**: stresses from the weight above on a 38 degree slope; the slab's stiffness from its layers' density (Richter
  et al. 2019), turned into an equivalent thickness of the layer's own stiffness (Monti et al. 2016).
- **Strength**: SNOWPACK's shear strength by grain type and density (``column_stability.shear_strength``, or the
  engine's own), raised by the load pressing on the layer (Jamieson and Johnston 1998), none for surface hoar.
- **Skier**: 85 kg on 1.7 m skis with a dynamic factor of 2.5 as a line load; the ski sinks 34.6 / (mean density of the
  top 30 cm), stopped by a crust 3 cm or thicker and 500 kg m-3 or denser. The skier's crack is the stretch
  of the layer where the line load's shear stress (Foehn 1987) exceeds the spare strength (Gaume and Reuter 2017).
- **Critical crack length** on the slope: Gaume et al. 2017 with the weak-layer term of Richter et al. 2019, from
  density and grain size.

A line load's shear stress at angle a is ``2R / (pi h) * s(a)`` with ``s(a) = cos a sin^2 a sin(a + 38 deg)``, so the
crack length over the equivalent thickness depends on one number only, the spare strength in units of ``2R / (pi h)``.
It is tabulated once (``_crack_table``).

Arrays run from the surface down. Not fitted or tuned on this project's pits, and not checked on this snow until a
test says so. Outside the prediction-code hash. Decision support only, not an avalanche forecast.
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

SLOPE = math.radians(38.0)
G = 9.81
RHO_ICE = 917.0
SKIER_LINE_N_M = 1226.0  # 85 kg on 1.7 m skis, dynamic factor 2.5
SINK_KG_M2 = 34.6
SINK_DEPTH_M = 0.30
CRUST_RHO = 500.0
CRUST_M = 0.03
CAP = 5.0  # as the AWSOME dashboards: no crack, or a very stable layer
UNSTABLE = 1.0
GRAIN_BASE_MM = 0.5  # grain size before any growth under a gradient (ADR-1023)
GRAIN_MM_PER_DAY = 0.252  # set so the middle grown size at persistent-layer test breaks equals the pits' 2.0 mm
# the AWSOME dashboards' classes: (label, highest value)
CLASSES = (("very poor", 0.30), ("poor", 0.75), ("fair", 1.05), ("rather stable", math.inf))


def class_of(v: float | None) -> str | None:
    if v is None or not math.isfinite(v):
        return None
    return next(name for name, hi in CLASSES if v <= hi)


def _shape(a):
    return np.cos(a) * np.sin(a) ** 2 * np.sin(a + SLOPE)


@lru_cache(maxsize=1)
def _crack_table() -> tuple[float, np.ndarray, np.ndarray]:
    """``(top, u, c)``: the peak of ``s``, and ``c = sqrt(q) (cot a1 - cot a2)`` against ``u = sqrt(1 - q)`` for spare
    strength ``q`` as a share of the peak, where ``a1`` and ``a2`` are the two angles with ``s = q top``."""
    lo, hi = 0.3, 1.5
    for _ in range(200):  # the peak, by thirds
        m1, m2 = lo + (hi - lo) / 3, hi - (hi - lo) / 3
        lo, hi = (m1, hi) if _shape(m1) < _shape(m2) else (lo, m2)
    peak = 0.5 * (lo + hi)
    top = float(_shape(peak))
    u = np.linspace(0.0, 1.0, 4001)
    q = 1.0 - u[1:-1] ** 2

    def root(low_end: float) -> np.ndarray:
        inside, outside = np.full(q.shape, peak), np.full(q.shape, low_end)  # s >= q inside, s < q outside
        for _ in range(70):
            mid = 0.5 * (inside + outside)
            above = _shape(mid) >= q * top
            inside, outside = np.where(above, mid, inside), np.where(above, outside, mid)
        return 0.5 * (inside + outside)

    c = np.sqrt(q) * (1.0 / np.tan(root(0.0)) - 1.0 / np.tan(root(math.pi / 2)))
    # q -> 0: s ~ a^2 sin(38), so sqrt(q) cot(a1) -> sqrt(sin(38) / top)
    return top, u, np.concatenate([[0.0], c, [math.sqrt(math.sin(SLOPE) / top)]])


def ski_sink(dz: np.ndarray, rho: np.ndarray, crust: np.ndarray) -> float:
    """How deep the ski sinks (m)."""
    top = np.cumsum(dz) - dz
    w = np.clip(np.minimum(dz, SINK_DEPTH_M - top), 0.0, None) * np.isfinite(rho)
    if w.sum() <= 0:
        return float("nan")
    sink = SINK_KG_M2 / (float(np.nansum(w * rho)) / float(w.sum()))
    # a supporting crust: the highest element at which a run of crust, counted from its base up, reaches 3 cm
    hard = crust & (rho >= CRUST_RHO)
    thick = 0.0
    for i in range(len(dz) - 1, -1, -1):
        thick = thick + dz[i] if hard[i] else 0.0
        if thick >= CRUST_M and top[i] < sink:
            sink = float(top[i])
    return sink


def sk38_ccl(dz, rho, strength_kpa, grain_mm, cls_: list[str | None]) -> np.ndarray:
    """SK38-CCL of each element at its top, surface first: ``dz`` (m, vertical), density (kg m-3), shear strength (kPa,
    before the load's share), grain size (mm) and grain class (PP, DF, RG, FC, DH, SH, MF, MFcr, IF). Between 0 and
    ``CAP``; NaN for the top element, elements the ski sinks into, and where an input is missing."""
    dz, rho, gs = (np.asarray(a, dtype=float) for a in (dz, rho, grain_mm))
    S = np.asarray(strength_kpa, dtype=float) * 1000.0
    n = len(dz)
    out = np.full(n, np.nan)
    if n < 2:
        return out
    cls_arr = np.array([c or "" for c in cls_])
    cos, sin = math.cos(SLOPE), math.sin(SLOPE)
    top = np.cumsum(dz) - dz
    load = (np.cumsum(rho * dz) - rho * dz) * G * cos  # Pa along the slope normal's thickness
    tau, sig = load * sin, load * cos
    help_ = 8.0e-5 * S + np.where(cls_arr == "PP", 0.056 + 2.2e-5 * sig, 0.224)
    strength = S + sig * np.where(cls_arr == "SH", 0.0, help_)
    strength[cls_arr == ""] = np.nan
    spare = strength - tau
    E = 5.07e9 * (rho / RHO_ICE) ** 5.13
    e3 = np.cbrt(E)
    stiff = np.cumsum(e3 * dz * cos)  # to each element's bottom
    sunk = top < ski_sink(dz, rho, cls_arr == "MFcr")
    k = int(np.flatnonzero(sunk).max()) if sunk.any() else 0  # the slab under the ski starts at this element's top
    above = stiff - e3 * dz * cos
    with np.errstate(divide="ignore", invalid="ignore"):
        h_all = above / e3
        h_ski = (above - above[k]) / e3
        wf = 4.6e-9 * (rho / RHO_ICE * gs * 1e-3 / 0.00125) ** -2.0
        rc = np.sqrt(wf * h_all * E / (1 - 0.2**2)) * (np.sqrt(tau**2 + 2 * sig * spare) - tau) / sig
        peak, u, c = _crack_table()
        q = spare * math.pi * h_ski / (2.0 * SKIER_LINE_N_M * peak)
        lsk = h_ski * np.interp(np.sqrt(np.clip(1.0 - q, 0.0, 1.0)), u, c) / np.sqrt(np.clip(q, 1e-12, None))
        val = np.where(q < 1.0, np.minimum(rc / lsk, CAP), CAP)
    val = np.where(sunk | ~np.isfinite(spare), np.nan, val)
    val = np.where(spare < 0, 0.0, val)
    out[1:] = val[1:]
    return out


def column_sk38_ccl(col, table: dict | None = None) -> np.ndarray:
    """SK38-CCL per element of a column model (surface first): shear strength by SNOWPACK's formula and the grain size
    the column grew (ADR-1023); the grain table's value by class and age for a column without a growth tally."""
    from snowagent.lab.services.column_stability import shear_strength
    from snowagent.lab.services.instability import CARVER_KEY, estimate_grains

    n = len(col)
    if n == 0:
        return np.zeros(0)
    dz, rho, age, temp = (np.asarray(a, dtype=float)[::-1] for a in (col.dz, col.rho, col.age, col.T))
    cls_ = [str(c) for c in col.cls][::-1]
    sig = (np.cumsum(rho * dz) - 0.5 * rho * dz) * G / 1000.0 * math.cos(SLOPE) ** 2
    depth, hs = np.cumsum(dz) - dz, float(dz.sum())
    s = [shear_strength(c, float(r), float(p), age_d=float(a) / 24.0, depth_m=float(d), hs_m=hs, thick_m=float(t),
                        temp_c=float(tc))[0]
         for c, r, p, a, d, t, tc in zip(cls_, rho, sig, age, depth, dz, temp, strict=True)]
    gs, _ = estimate_grains([CARVER_KEY.get(c) for c in cls_], age, table)
    grown = grown_grain_mm(col)
    if grown is not None:  # ADR-1023: the size the column grew; a start pit's layers keep the table's if larger
        made = np.asarray(col.new, dtype=bool)[::-1]
        gs = np.where(made | ~np.isfinite(gs), grown[::-1], np.maximum(gs, grown[::-1]))
    return sk38_ccl(dz, rho, s, gs, cls_)


def grown_grain_mm(col) -> np.ndarray | None:
    """Grain size (mm, ground up) from the column's grain-growth tally (ADR-1022): ``GRAIN_BASE_MM`` plus
    ``GRAIN_MM_PER_DAY`` a day of growth at the full rate. None for a column that keeps no tally."""
    tally = getattr(col, "gsz", None)
    if tally is None or len(tally) != len(col):
        return None
    return GRAIN_BASE_MM + GRAIN_MM_PER_DAY * np.asarray(tally, dtype=float)


def weakest(values: np.ndarray, dz: np.ndarray) -> tuple[float, float] | None:
    """``(lowest SK38-CCL, depth in m of that element's top)``, surface first; None without a value."""
    v = np.asarray(values, dtype=float)
    if not np.isfinite(v).any():
        return None
    i = int(np.nanargmin(v))
    return float(v[i]), float(np.sum(np.asarray(dz, dtype=float)[:i]))


__all__ = ["CAP", "CLASSES", "UNSTABLE", "class_of", "column_sk38_ccl", "grown_grain_mm", "ski_sink", "sk38_ccl", "weakest"]
