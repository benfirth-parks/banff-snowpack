"""Layer instability (ADR-186): the probability that a layer is a weak layer a skier could release, from the random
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


__all__ = ["FEATURES", "LIKELY_UNSTABLE", "MODEL_NAME", "features", "load_model", "penetration_depth", "predict",
           "punstable", "rc_flat"]
