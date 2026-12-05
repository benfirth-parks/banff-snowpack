"""Layer instability (ADR-190): the probability that a layer is a weak layer a skier could release, from the random
forest of Mayer, Van Herwijnen, Techel and Schweizer (2022, The Cryosphere 16, 4593), "punstable".

The forest (400 trees, trained on 146 Davos rutschblock profiles simulated with SNOWPACK) votes for every layer but the
top one on six numbers, in this order:

1. ``viscdefrate``: the layer's viscous deformation rate, SNOWPACK units (1e-6 s-1, negative = compressing);
2. ``rcflat``: the critical crack length in the flat (m), Richter and others 2019, from the slab's density and the
   layer's density, grain size and shear strength;
3. ``sphericity`` of the layer's grains (0 to 1);
4. ``grainsize`` of the layer (mm);
5. ``penetrationdepth``: how deep a skier sinks (m), one value per profile;
6. ``slab_rhogs``: the slab's mean of density over grain size (kg m-3 mm-1).

The trees are the authors' own (``RF_instability_model_published_2022.sav`` in the CRAN package
``sarp.snowprofile.pyface`` 0.4.3, CC BY-SA 4.0, F. Herla and S. Mayer; the package's 2024 resave for scikit-learn 1.5.2
holds identical trees). They are stored here as plain arrays (``lab/services/models/punstable_mayer2022.npz``: children, split
feature, threshold and leaf class shares of every node) and walked with numpy, so no pickle is ever loaded and no
scikit-learn is needed; a test checks the walk against scikit-learn's own answers. The feature code follows the
package's ``pyunstable.comp_features`` line by line (penetration depth as that code computes it: the mean density of
the elements whose top lies within 30 cm of the surface; its crust limit compares centimetres with metres and never
applies, so it is left out).

Nothing here is fitted or tuned on this project's pits. The module sits in ``lab/services`` (outside the
prediction-code hash). Decision support only, not an avalanche forecast.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL_PATH = Path(__file__).parent / "models" / "punstable_mayer2022.npz"
MODEL_NAME = "Mayer et al. 2022 random forest (published trees)"
FEATURES = ("viscdefrate", "rcflat", "sphericity", "grainsize", "penetrationdepth", "slab_rhogs")
LIKELY_UNSTABLE = 0.77  # Mayer et al. 2022: the threshold that best separated unstable profiles by their maximum
RHO_ICE = 917.0
GS_0_M = 0.00125
PK_TOP_M = 0.30


@lru_cache(maxsize=1)
def load_model(path: Path = MODEL_PATH) -> dict[str, np.ndarray]:
    with np.load(path, allow_pickle=False) as z:
        return {k: z[k] for k in z.files}


def predict(X: np.ndarray, model: dict[str, np.ndarray] | None = None) -> np.ndarray:
    """P(unstable) for each row of ``X`` (columns in ``FEATURES`` order); NaN for a row with any missing value.
    The share of trees' leaf votes for class 0 (unstable), as scikit-learn's ``predict_proba(X)[:, 0]``."""
    m = model or load_model()
    X = np.atleast_2d(np.asarray(X, dtype=float))
    out = np.full(len(X), np.nan)
    ok = np.isfinite(X).all(axis=1)
    if not ok.any():
        return out
    Xo = X[ok]
    # scikit-learn compares float32 features with float64 thresholds
    Xo = Xo.astype(np.float32).astype(np.float64)
    n = len(Xo)
    rows = np.arange(n)
    left, right, feat, thr, val, off = (m["left"], m["right"], m["feature"], m["threshold"], m["value"],
                                        m["offsets"])
    acc = np.zeros(n)
    for k in range(len(off) - 1):
        node = np.full(n, off[k], dtype=np.int64)
        while True:
            lc = left[node]
            leaf = lc == -1
            if leaf.all():
                break
            f = np.where(leaf, 0, feat[node])
            go_left = Xo[rows, f] <= thr[node]
            nxt = np.where(go_left, lc, right[node]) + off[k]
            node = np.where(leaf, node, nxt)
        acc += val[node, 0]
    out[ok] = acc / (len(off) - 1)
    return out


def _slab_means(dz: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Thickness-weighted mean of ``x`` over the elements above each element (surface first); NaN for the top."""
    w = np.cumsum(dz * x) - dz * x
    t = np.cumsum(dz) - dz
    with np.errstate(divide="ignore", invalid="ignore"):
        out = w / t
    out[t <= 0] = np.nan
    return out


def penetration_depth(dz: np.ndarray, rho: np.ndarray) -> float:
    """Skier penetration (m) as ``pyunstable.comp_pendepth``: 0.8 x 43.3 / the mean density of the elements whose
    top lies less than 30 cm below the surface (elements surface first)."""
    if len(dz) == 0:
        return float("nan")
    top = (np.cumsum(dz) - dz) < PK_TOP_M
    mass = float(np.sum(rho[top] * dz[top]))
    thick = float(np.sum(dz[top])) + 1e-14
    return 0.8 * 43.3 / max(mass / thick, 1.0)


def rc_flat(dz: np.ndarray, rho: np.ndarray, gs_mm: np.ndarray, shear_kpa: np.ndarray) -> np.ndarray:
    """Critical crack length in the flat (m), Richter and others 2019, as ``pyunstable.rc_flat`` (surface first)."""
    rho_sl = _slab_means(dz, rho)
    with np.errstate(divide="ignore", invalid="ignore"):
        eprime = 5.07e9 * (rho_sl / RHO_ICE) ** 5.13 / (1 - 0.2**2)
        dsl_over_sigman = 1.0 / (9.81 * rho_sl)
        rc = (np.sqrt(4.6e-9 * (rho / RHO_ICE * (gs_mm * 0.001) / GS_0_M) ** -2.0)
              * np.sqrt(2 * shear_kpa * 1000.0 * eprime * dsl_over_sigman))
    return rc


def features(dz: np.ndarray, rho: np.ndarray, gs_mm: np.ndarray, sphericity: np.ndarray, viscdefrate: np.ndarray,
             shear_kpa: np.ndarray) -> np.ndarray:
    """The forest's six inputs for each element (rows surface first, columns in ``FEATURES`` order). ``dz`` in m,
    ``rho`` in kg m-3, ``gs_mm`` in mm, ``viscdefrate`` in SNOWPACK's 1e-6 s-1, ``shear_kpa`` in kPa."""
    dz, rho, gs, sph, vdr, tau = (np.asarray(a, dtype=float) for a in (dz, rho, gs_mm, sphericity, viscdefrate,
                                                                         shear_kpa))
    n = len(dz)
    X = np.full((n, 6), np.nan)
    if n == 0:
        return X
    X[:, 0] = vdr
    X[:, 1] = rc_flat(dz, rho, gs, tau)
    X[:, 2] = sph
    X[:, 3] = gs
    X[:, 4] = penetration_depth(dz, rho)
    with np.errstate(divide="ignore", invalid="ignore"):
        X[:, 5] = _slab_means(dz, rho / gs)
    return X


def punstable(dz, rho, gs_mm, sphericity, viscdefrate, shear_kpa) -> np.ndarray:
    """P(unstable) of each element (surface first); NaN for the top element and where an input is missing."""
    return predict(features(dz, rho, gs_mm, sphericity, viscdefrate, shear_kpa))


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


def column_viscdefrate(col, g: dict) -> np.ndarray:
    """A column's viscous deformation rate per element (ground up) in SNOWPACK's units (1e-6 s-1, negative =
    compressing) and output precision (0.1), from ``column_strain_rate``."""
    return np.round(-column_strain_rate(col, g) * 1e6, 1) + 0.0


def column_strain_rate(col, g: dict) -> np.ndarray:
    """The settling strain rate (s-1, ground up) of ``agents.column._settle`` (load over viscosity, plus the breakdown
    of new snow) for the column as it stands, with the agent's own genes. A copy of that formula, so the prediction
    code stays untouched; a test checks it against ``_settle``."""
    from snowagent.lab.agents.column import OLD_SNOW_F2, G

    rho = col.rho
    mass = col.ice + col.water
    above = np.cumsum(mass[::-1])[::-1] - mass
    sigma = G * (above + 0.5 * mass)
    cold = -np.minimum(col.T, 0.0)
    theta = col.water / (1000.0 * np.maximum(col.dz, 1e-6))
    r_ = np.clip(rho, 50.0, 700.0)
    f2 = np.where(np.isin(col.cls, ["PP", "DF"]), 1.0, OLD_SNOW_F2)
    eta = (g["col_viscosity_mult"] * 7.62237e6 * f2 / (1.0 + 60.0 * theta) * (r_ / 250.0)
           * np.exp(0.1 * cold + 0.023 * r_))
    facet = np.isin(col.cls, ["FC", "DH"])
    if g.get("col_facet_visc_scope", "all") == "pit":
        facet = facet & ~col.new.astype(bool)
    if facet.any():
        fm = g.get("col_facet_visc_mult", 1.0) * np.exp(g.get("col_facet_visc_cold", 0.0) * cold)
        eta = eta * np.where(facet, fm, 1.0)
    pit = ~col.new.astype(bool)
    pv, pd_ = g.get("col_pit_visc_mult", 1.0), g.get("col_pit_destructive_mult", 1.0)
    if pv != 1.0:
        eta = eta * np.where(pit, pv, 1.0)
    cr = sigma / eta
    c3 = np.where(rho > 150.0, np.exp(-0.046 * (rho - 150.0)), 1.0)
    c4 = np.where(col.water > 1e-6, 2.0, 1.0)
    dm = 2.778e-6 * c3 * c4 * np.exp(-0.04 * cold) * g["col_destructive_mult"]
    dm = np.where(np.isin(col.cls, ["PP", "DF"]), dm, 0.0)
    if pd_ != 1.0:
        dm = dm * np.where(pit, pd_, 1.0)
    # an element already at the maximum density does not settle
    full = mass / np.maximum(col.dz, 1e-9) >= g["col_max_density_kg_m3"] - 1e-6
    return np.where(full, 0.0, cr + dm)


def column_punstable(col, g: dict, table: dict | None = None) -> np.ndarray:
    """P(unstable) per element of a column (surface first), with estimated grain size and sphericity, shear strength
    by SNOWPACK's formula (``column_stability.shear_strength``) and the column's own settling rate."""
    from snowagent.lab.services.column_stability import shear_strength

    n = len(col)
    if n == 0:
        return np.zeros(0)
    idx = np.arange(n - 1, -1, -1)
    dz = np.asarray(col.dz, dtype=float)[idx]
    rho = np.asarray(col.rho, dtype=float)[idx]
    cls_ = [col.cls[i] for i in idx]
    age = np.asarray(col.age, dtype=float)[idx]
    temp = np.asarray(col.T, dtype=float)[idx]
    vdr = column_viscdefrate(col, g)[idx]
    # normal stress (kPa) at the element's middle reduced to 38 degrees, as ``column_stability.sk38`` passes it
    load = (np.cumsum(rho * dz) - 0.5 * rho * dz) * 9.81 / 1000.0 * np.cos(np.radians(38.0)) ** 2
    hs = float(dz.sum())
    depth = np.cumsum(dz) - dz
    tau = np.array([shear_strength(c, float(r), float(s), age_d=float(a) / 24.0, depth_m=float(d), hs_m=hs,
                                   thick_m=float(t), temp_c=float(tc))[0]
                    for c, r, s, a, d, t, tc in zip(cls_, rho, load, age, depth, dz, temp, strict=True)])
    gs, sph = estimate_grains([CARVER_KEY.get(c) for c in cls_], age, table)
    return punstable(dz, rho, gs, sph, vdr, tau)


__all__ = ["FEATURES", "LIKELY_UNSTABLE", "MODEL_NAME", "column_punstable", "column_viscdefrate", "estimate_grains",
           "features", "fit_grain_table", "load_grain_table", "load_model", "penetration_depth", "predict", "punstable",
           "rc_flat", "snowpack_key"]
