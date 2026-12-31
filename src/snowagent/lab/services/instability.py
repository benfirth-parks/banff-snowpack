"""What a column model without grains needs for crack numbers: grain size and shape by grain class and age, from a
table fitted on open-winter standard SNOWPACK layers (ADR-192), and the critical crack length in the flat (Richter
et al. 2019). Used by the instability tab (``ops.instability``) and SK38-CCL (``sk38_ccl``).

The Swiss forest model that used to live here was taken out on 31 December 2026 (ADR-1001); the frozen July 2027 test
runs from its own commit. Outside the prediction-code hash. Decision support only, not an avalanche forecast.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

RHO_ICE = 917.0
GS_0_M = 0.00125


def _slab_means(dz: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Thickness-weighted mean of ``x`` over the elements above each element (surface first); NaN for the top."""
    w = np.cumsum(dz * x) - dz * x
    t = np.cumsum(dz) - dz
    with np.errstate(divide="ignore", invalid="ignore"):
        out = w / t
    out[t <= 0] = np.nan
    return out


def rc_flat(dz: np.ndarray, rho: np.ndarray, gs_mm: np.ndarray, shear_kpa: np.ndarray) -> np.ndarray:
    """Critical crack length in the flat (m), Richter and others 2019 (surface first)."""
    rho_sl = _slab_means(dz, rho)
    with np.errstate(divide="ignore", invalid="ignore"):
        eprime = 5.07e9 * (rho_sl / RHO_ICE) ** 5.13 / (1 - 0.2**2)
        dsl_over_sigman = 1.0 / (9.81 * rho_sl)
        rc = (np.sqrt(4.6e-9 * (rho / RHO_ICE * (gs_mm * 0.001) / GS_0_M) ** -2.0)
              * np.sqrt(2 * shear_kpa * 1000.0 * eprime * dsl_over_sigman))
    return rc


# --------------------------------------------------------------------------------------------- models without grains

GRAIN_TABLE_PATH = Path(__file__).parent / "models" / "grain_table.json"
AGE_BINS_H = (0.0, 24.0, 72.0, 168.0, 336.0, 720.0, 1440.0, float("inf"))
SNOWPACK_KEY = {1: "PP", 2: "DF", 3: "RG", 4: "FC", 5: "DH", 6: "SH", 7: "MF", 8: "IF", 9: "FC"}


def snowpack_key(grain_code: int | None) -> str | None:
    """Estimator class of a SNOWPACK element (Swiss code F1F2F3; 772 is a melt-freeze crust)."""
    if grain_code is None:
        return None
    if int(grain_code) == 772:
        return "MFcr"
    return SNOWPACK_KEY.get(int(grain_code) // 100)


def _age_bin(age_h: float) -> int:
    for k in range(len(AGE_BINS_H) - 1):
        if age_h < AGE_BINS_H[k + 1]:
            return k
    return len(AGE_BINS_H) - 2


def fit_grain_table(rows: list[tuple[str, float, float, float]], min_n: int = 30) -> dict:
    """Median grain size and sphericity by grain class and age (``AGE_BINS_H``), from SNOWPACK elements
    ``(class, age_h, grain_size_mm, sphericity)``; a bin with fewer than ``min_n`` elements takes its class's median."""
    by: dict[str, dict[int, list[tuple[float, float]]]] = {}
    for key, age, gs, sph in rows:
        if key is None or not all(np.isfinite(x) for x in (age, gs, sph)):
            continue
        by.setdefault(key, {}).setdefault(_age_bin(age), []).append((gs, sph))
    table: dict = {"age_bins_h": [b if np.isfinite(b) else None for b in AGE_BINS_H], "classes": {}}
    for key, bins in by.items():
        allv = np.array([v for b in bins.values() for v in b])
        whole = {"gs": float(np.median(allv[:, 0])), "sph": float(np.median(allv[:, 1])), "n": int(len(allv))}
        cells = []
        for k in range(len(AGE_BINS_H) - 1):
            v = np.array(bins.get(k, []))
            cells.append({"gs": float(np.median(v[:, 0])), "sph": float(np.median(v[:, 1])), "n": int(len(v))}
                         if len(v) >= min_n else dict(whole, n=int(len(v)), pooled=True))
        table["classes"][key] = {"all": whole, "by_age": cells}
    return table


@lru_cache(maxsize=1)
def load_grain_table(path: Path = GRAIN_TABLE_PATH) -> dict:
    import json

    return json.loads(path.read_text())


def estimate_grains(keys: list[str | None], age_h: np.ndarray, table: dict | None = None
                    ) -> tuple[np.ndarray, np.ndarray]:
    """Estimated grain size (mm) and sphericity for elements of a model that does not grow grains."""
    t = table or load_grain_table()
    gs, sph = np.full(len(keys), np.nan), np.full(len(keys), np.nan)
    for i, (key, age) in enumerate(zip(keys, age_h, strict=True)):
        c = t["classes"].get(key) if key else None
        if c is None:
            continue
        cell = c["by_age"][_age_bin(float(age))] if np.isfinite(age) else c["all"]
        gs[i], sph[i] = cell["gs"], cell["sph"]
    return gs, sph


CARVER_KEY = {"PP": "PP", "DF": "DF", "RG": "RG", "FC": "FC", "DH": "DH", "SH": "SH", "MF": "MF", "MFcr": "MFcr",
              "IF": "IF"}


__all__ = ["CARVER_KEY", "GRAIN_TABLE_PATH", "estimate_grains", "fit_grain_table", "load_grain_table", "rc_flat",
           "snowpack_key"]
