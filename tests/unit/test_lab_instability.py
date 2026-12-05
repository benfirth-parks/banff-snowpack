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


def _toy_column():
    from snowagent.lab.agents.column import Column

    col = Column.empty()
    for dz, rho, T, c, age, new in [(0.30, 260.0, -3.0, "RG", 900.0, False), (0.10, 220.0, -6.0, "FC", 400.0, False),
                                    (0.20, 160.0, -8.0, "DF", 60.0, True), (0.08, 90.0, -10.0, "PP", 5.0, True)]:
        col.append(dz, dz * rho, T, c, c, age=age, new=new)
    return col


def _process_genes():
    from snowagent.lab.agents.process import genes_of
    from snowagent.lab.genome import default_genome

    return genes_of(default_genome("process_settle"))


def test_column_strain_rate_matches_settle():
    import copy

    from snowagent.lab.agents.column import DT, _settle

    col, g = _toy_column(), _process_genes()
    rate = ins.column_strain_rate(col, g)
    after = copy.deepcopy(col)
    _settle(g, after)
    implied = -np.log(after.dz / col.dz) / DT
    assert np.allclose(rate, implied, rtol=1e-9, atol=1e-15)
    v = ins.column_viscdefrate(col, g)
    assert (v <= 0).all() and v[-1] < v[0]  # new snow on top settles fastest


def test_column_punstable_runs_with_a_grain_table():
    rows = [(k, a, gs, sph) for k, gs, sph in [("PP", 0.4, 0.5), ("DF", 0.5, 0.5), ("RG", 0.6, 0.9), ("FC", 1.5, 0.2)]
            for a in np.linspace(1, 2000, 40)]
    table = ins.fit_grain_table(rows, min_n=5)
    p = ins.column_punstable(_toy_column(), _process_genes(), table)
    assert np.isnan(p[0]) and np.isfinite(p[1:]).all() and ((0 <= p[1:]) & (p[1:] <= 1)).all()


def test_site_file_bands_and_weakest_from_snowpack():
    from snowagent.ops import instability_site as site

    pro = Path(__file__).parents[1] / "fixtures" / "engine_sample_slope35.pro"
    profs = site.parse_pro(pro)
    key = sorted(profs)[-1]
    prof = site.snowpack_profile(profs[key])
    B = prof["B"]
    assert B[0][0] == prof["hs"] and all(b[0] > b[1] for b in B)
    assert all(B[i][1] == B[i + 1][0] for i in range(len(B) - 1))  # bands touch, surface first
    w = prof["W"]
    assert w["punstable"]["depth_cm"] >= w["pk_cm"] and w["sk38"]["depth_cm"] >= w["pk_cm"]
    assert w["punstable"]["grain"] and w["punstable"]["buried"]


def test_site_file_from_a_column():
    from snowagent.ops import instability_site as site

    prof = site.column_profile(_toy_column(), _process_genes())
    assert prof["hs"] == 68.0 and prof["B"][0][0] == 68.0 and prof["B"][-1][1] == 0.0
    assert "sk38" in prof["W"]
