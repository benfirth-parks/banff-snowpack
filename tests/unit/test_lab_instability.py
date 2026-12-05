"""Layer instability (ADR-186): the stored forest and the feature code reproduce the authors' package."""

import json
from pathlib import Path

import numpy as np

from snowagent.lab.services import instability as ins

FIX = Path(__file__).parents[1] / "fixtures" / "instability"


def test_forest_matches_scikit_learn():
    ref = json.loads((FIX / "sklearn_reference.json").read_text())
    p = ins.predict(np.array(ref["X"]))
    assert np.allclose(p, ref["p"], atol=1e-12)


def test_missing_input_gives_nan():
    p = ins.predict(np.array([[np.nan, 0.5, 0.5, 1.0, 0.2, 300.0], [-0.1, 0.3, 0.1, 2.0, 0.2, 300.0]]))
    assert np.isnan(p[0]) and 0.0 <= p[1] <= 1.0


def test_example_profile_matches_package():
    d = json.loads((FIX / "mayer_example_profile.json").read_text())
    h = np.array(d["height_cm"]) / 100.0  # element tops, ground up
    dz_up = np.diff(np.concatenate([[0.0], h]))
    rev = slice(None, None, -1)  # surface first
    args = [dz_up[rev]] + [np.array(d[k], dtype=float)[rev] for k in
                           ("density", "grain_size_mm", "sphericity", "viscous_deformation_rate", "shear_strength_kpa")]
    X = ins.features(*args)
    exp = d["expected"]
    for j, name in enumerate(ins.FEATURES):
        want = np.array([np.nan if v is None else v for v in exp[name]], dtype=float)[rev]
        assert np.allclose(X[:, j], want, rtol=1e-9, equal_nan=True), name
    p = ins.punstable(*args)
    want = np.array([np.nan if v is None else v for v in exp["p"]], dtype=float)[rev]
    assert np.allclose(p, want, atol=1e-12, equal_nan=True)
    assert np.isnan(p[0])  # the top element has no slab


def test_snowpack_profile_gets_punstable():
    import pandas as pd

    from snowagent.lab.services.stability import read_stability

    pro = Path(__file__).parents[1] / "fixtures" / "engine_sample_slope35.pro"
    prof = read_stability(pro, pd.Timestamp("2026-03-01", tz="UTC"))
    vals = [ly.get("punstable") for ly in prof["layers"]]
    assert vals[0] is None  # the top element has no slab
    got = [v for v in vals if v is not None]
    assert len(got) > 0.9 * len(vals) and all(0.0 <= v <= 1.0 for v in got)
    assert all(ly.get("age_h") is not None for ly in prof["layers"])
