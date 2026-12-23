"""Running grain shape and size for the column model (ADR-431; third list item 17, 2026-12-23).

The column model switches a layer's grain form when a one-way progress counter fills. SNOWPACK and Crocus instead
carry a continuous state per layer and read the grain form from it. This module holds that state and its published
dry-snow laws, so they can run beside the column (a passive "shadow") or drive its grain forms (switch ``col_gs``,
off by default):

- sphericity ``sp`` (0 = fully faceted, 1 = fully rounded), dendricity ``dd`` (1 = fresh crystals, 0 = none left)
  and grain size ``gs`` (mm). New snow starts at sp 0.5, dd 1, 0.3 mm.
- Brun et al. (1992, J. Glaciol. 38, eqs 3-4; Vionnet et al. 2012, Table 1), rates per day, T in kelvin, G the
  temperature gradient in K/m: below ``g1`` (published 5 K/m) the grains round, d sp = +1e9 exp(-6000/T), and lose
  their branches, d dd = -2e8 exp(-6000/T); at or above it they facet, d sp = d dd = -2e8 exp(-6000/T) G^0.4.
- Fully faceted grains (sp = 0) under at least 15 K/m grow as depth hoar: d gs = f(T) h(density) g(G) x 1.0417e-9
  m/s (Marbouty 1980, as tabulated by Vionnet et al. 2012).

``facet_mult`` and ``round_mult`` scale the faceting and rounding rates (1 = published).
"""

from __future__ import annotations

import numpy as np

SP_NEW, DD_NEW, GS_NEW_MM = 0.5, 1.0, 0.3
G1_PUBLISHED, G_DH = 5.0, 15.0
PHI_M_S = 1.0417e-9
N_STATE = 4  # columns kept per element: sp, lowest sp so far, gs, dd (each as the offset from new snow's value)
_NEW = np.array([SP_NEW, SP_NEW, GS_NEW_MM, DD_NEW])


def marbouty_f(t_c: np.ndarray) -> np.ndarray:
    t = np.asarray(t_c, dtype=float)
    return np.where(t < -40.0, 0.0, np.where(t < -22.0, 0.011 * (t + 40.0),
                    np.where(t < -6.0, 0.2 + 0.05 * (t + 22.0), 0.7 - 0.05 * np.minimum(t, 0.0))))


def marbouty_h(rho: np.ndarray) -> np.ndarray:
    return np.clip(1.0 - 0.004 * (np.asarray(rho, dtype=float) - 150.0), 0.0, 1.0)


def marbouty_g(grad: np.ndarray) -> np.ndarray:
    g = np.asarray(grad, dtype=float)
    return np.where(g < 15.0, 0.0, np.where(g < 25.0, 0.01 * (g - 15.0), np.where(g < 40.0, 0.1 + 0.037 * (g - 25.0),
                    np.where(g < 50.0, 0.65 + 0.02 * (g - 40.0), np.where(g < 70.0, 0.85 + 0.0075 * (g - 50.0), 1.0)))))


def step(sp, smin, gs, dd, t_c, grad, rho, dry, wet_h, *, g1=G1_PUBLISHED, facet_mult=1.0, round_mult=1.0,
         hours: float = 1.0, wet_round_h: float = 12.0):
    """One step of ``hours`` for arrays of elements (the state may carry extra trailing axes for several settings at
    once: then ``t_c``, ``grad``, ``rho``, ``dry`` and ``wet_h`` need a trailing axis of length 1 and ``g1``,
    ``facet_mult``, ``round_mult`` broadcast over the settings). Returns the new (sp, smin, gs, dd).

    Wet elements round fully within ``wet_round_h`` hours and lose their branches; one wet that long forgets it was
    ever faceted (its lowest sphericity starts again)."""
    a = np.exp(-6000.0 / (np.minimum(t_c, 0.0) + 273.15)) * hours / 24.0
    strong = grad >= g1
    fac = facet_mult * 2e8 * a * np.maximum(grad, 1e-6) ** 0.4
    d_sp = np.where(strong, -fac, round_mult * 1e9 * a)
    d_dd = np.where(strong, -fac, -2e8 * a)
    grow = (sp <= 0.0) & (grad >= G_DH) & dry
    d_gs = np.where(grow, marbouty_f(t_c) * marbouty_h(rho) * marbouty_g(grad) * PHI_M_S * 3600.0 * hours * 1000.0, 0.0)
    wet = ~dry
    sp2 = np.clip(np.where(wet, sp + hours / wet_round_h, sp + d_sp), 0.0, 1.0)
    dd2 = np.clip(np.where(wet, dd - hours / wet_round_h, dd + d_dd), 0.0, 1.0)
    smin2 = np.where(wet & (wet_h >= wet_round_h), sp2, np.minimum(smin, sp2))
    return sp2, smin2, gs + d_gs, dd2


def read(hist: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(sp, smin, gs, dd) from the element history columns (stored as offsets so a new element's zeros are new snow)."""
    return tuple(hist[:, k] + _NEW[k] for k in range(N_STATE))  # type: ignore[return-value]


def write(hist: np.ndarray, sp, smin, gs, dd) -> None:
    for k, v in enumerate((sp, smin, gs, dd)):
        hist[:, k] = v - _NEW[k]


def start_from_classes(hist: np.ndarray, cls: list[str], code: list[str], size_mm: list[float | None] | None = None
                       ) -> None:
    """State of a start pit's elements from the observer's grain form (and recorded size where there is one)."""
    for i, c in enumerate(cls):
        cd = code[i] or ""
        if c in ("FC", "DH"):
            sp = 0.25 if cd.startswith("FCxr") else 0.0
        elif c == "PP":
            sp = SP_NEW
        elif c == "DF":
            sp = 0.6
        elif c == "SH":
            sp = 0.0
        else:
            sp = 0.75 if cd.startswith("RGxf") else 1.0
        dd = 1.0 if c == "PP" else 0.5 if c == "DF" else 0.0
        default = {"PP": 0.3, "DF": 0.3, "RG": 0.4, "FC": 1.0, "DH": 2.5, "SH": 3.0}.get(c, 1.0)
        s = size_mm[i] if size_mm is not None and size_mm[i] is not None and size_mm[i] > 0 else default
        hist[i, :N_STATE] = np.array([sp, sp, s, dd]) - _NEW


__all__ = ["N_STATE", "marbouty_f", "marbouty_g", "marbouty_h", "read", "start_from_classes", "step", "write"]
