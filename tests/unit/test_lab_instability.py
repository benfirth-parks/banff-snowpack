"""SK38-CCL (ADR-1001) and the grain table (ADR-192)."""

import math

import numpy as np

from snowagent.lab.services import instability as ins
from snowagent.lab.services import sk38_ccl as ccl
from snowagent.lab.services.column_stability import column_elements


def _toy_column():
    from snowagent.lab.agents.column import Column

    col = Column.empty()
    for dz, rho, T, c, age, new in [(0.30, 260.0, -3.0, "RG", 900.0, False), (0.10, 220.0, -6.0, "FC", 400.0, False),
                                    (0.20, 160.0, -8.0, "DF", 60.0, True), (0.08, 90.0, -10.0, "PP", 5.0, True)]:
        col.append(dz, dz * rho, T, c, c, age=age, new=new)
    return col


def _slab(strength=1.0, rho_top=200.0, crust=False):
    """20 cm of slab over a 2 cm facet layer over old snow, surface first."""
    dz = np.array([0.10, 0.10, 0.02, 0.50])
    rho = np.array([500.0 if crust else rho_top, 200.0, 180.0, 300.0])
    return ccl.sk38_ccl(dz, rho, [2.0, 2.0, strength, 4.0], [0.5, 0.5, 1.5, 0.8], ["MFcr" if crust else "DF", "RG", "FC", "RG"])


def test_skier_crack_matches_the_stress_it_is_defined_by():
    """The tabulated crack is the stretch where the skier's shear stress exceeds the spare strength (integrated by hand)."""
    top, u, c = ccl._crack_table()
    h, spare = 0.25, 700.0
    x = np.linspace(-6, 6, 1_200_001)  # along the slope from the point under the skier
    a = np.arctan2(h, x)
    tau = 2 * ccl.SKIER_LINE_N_M / (math.pi * h) * np.cos(a) * np.sin(a) ** 2 * np.sin(a + ccl.SLOPE)
    by_hand = float((tau > spare).sum() * (x[1] - x[0]))
    q = spare * math.pi * h / (2 * ccl.SKIER_LINE_N_M * top)
    assert 0 < q < 1
    assert abs(h * np.interp(math.sqrt(1 - q), u, c) / math.sqrt(q) - by_hand) < 1e-3


def test_weaker_is_lower_and_the_ends_hold():
    weak, strong = _slab(0.35)[2], _slab(1.2)[2]
    assert 0 < weak < strong <= ccl.CAP
    assert _slab(0.0)[2] == 0.0  # the slab's own weight is already too much
    assert _slab(50.0)[2] == ccl.CAP  # no crack starts
    assert np.isnan(_slab()[0])  # nothing above the top element


def test_layers_the_ski_sinks_through_have_no_value_unless_a_crust_holds_it():
    assert np.isnan(_slab(rho_top=60.0)[1]) and np.isfinite(_slab(rho_top=60.0)[2])
    assert ccl.ski_sink(np.array([0.05, 0.05, 0.5]), np.array([60.0, 550.0, 100.0]), np.array([False, True, False])) == 0.05


def test_missing_input_gives_nan_there_only():
    v = ccl.sk38_ccl([0.1, 0.1, 0.1], [200.0, 200.0, 250.0], [1.0, math.nan, 1.0], [0.5, 0.5, 1.0], ["RG", "RG", "FC"])
    assert np.isnan(v[1]) and np.isfinite(v[2])
    assert np.isnan(ccl.sk38_ccl([0.1], [200.0], [1.0], [1.0], ["RG"])).all()


def test_classes_and_the_weakest_layer():
    assert [ccl.class_of(v) for v in (0.0, 0.3, 0.31, 1.0, 1.06, None, math.nan)] \
        == ["very poor", "very poor", "poor", "fair", "rather stable", None, None]
    v, depth = ccl.weakest(np.array([np.nan, 2.0, 0.4, 0.9]), np.array([0.1, 0.2, 0.3, 0.1]))
    assert v == 0.4 and abs(depth - 0.3) < 1e-12
    assert ccl.weakest(np.array([np.nan]), np.array([0.1])) is None


def test_column_model_gets_a_value_per_layer():
    col = _toy_column()
    v = ccl.column_sk38_ccl(col)
    assert len(v) == len(col) and np.isnan(v[0]) and np.isfinite(v[-1])
    got = np.array([math.nan if e["sk38_ccl"] is None else e["sk38_ccl"] for e in column_elements(col)])
    assert np.allclose(np.sort(got[np.isfinite(got)]), np.sort(v[np.isfinite(v)]), atol=5e-3)


def test_grown_grains_lower_the_value_and_a_column_without_a_tally_uses_the_table():  # ADR-1023
    col = _toy_column()
    base = ccl.column_sk38_ccl(col)
    assert np.allclose(ccl.grown_grain_mm(col), ccl.GRAIN_BASE_MM)
    col.gsz = col.gsz + 12.0  # twelve days at the full rate: about 3.5 mm
    grown = ccl.column_sk38_ccl(col)
    ok = np.isfinite(base) & np.isfinite(grown)
    assert ok.any() and (grown[ok] <= base[ok] + 1e-12).all()
    col.gsz = None
    table = ccl.column_sk38_ccl(col)
    assert ccl.grown_grain_mm(col) is None and np.array_equal(np.isfinite(table), np.isfinite(base))


def test_grain_table_gives_the_class_median():
    rows = [(k, a, gs, sph) for k, gs, sph in [("PP", 0.4, 0.5), ("RG", 0.6, 0.9), ("FC", 1.5, 0.2)] for a in np.linspace(1, 2000, 40)]
    gs, sph = ins.estimate_grains(["FC", "RG"], np.array([100.0, 100.0]), ins.fit_grain_table(rows, min_n=5))
    assert list(gs) == [1.5, 0.6] and list(sph) == [0.2, 0.9]
