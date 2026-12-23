"""ADR-431: the running grain shape and size laws (Brun et al. 1992; Marbouty 1980)."""

import numpy as np

from snowagent.lab.agents import grain_state as gst


def _run(sp, grad, days, t_c=-5.0, rho=200.0, **kw):
    sp = np.array([sp]); sm = sp.copy(); gs = np.array([gst.GS_NEW_MM]); dd = np.array([0.0])  # noqa: E702
    for _ in range(int(days * 24)):
        sp, sm, gs, dd = gst.step(sp, sm, gs, dd, np.array([t_c]), np.array([grad]), np.array([rho]),
                                  np.array([True]), np.array([0.0]), **kw)
    return float(sp[0]), float(sm[0]), float(gs[0])


def test_weak_gradient_rounds_and_strong_gradient_facets_then_grows():
    assert _run(0.0, 2.0, 30)[0] == 1.0  # rounds fully under a weak gradient
    sp, sm, gs = _run(1.0, 20.0, 30)
    assert sp == 0.0 and sm == 0.0 and gs > gst.GS_NEW_MM  # faceted, then grows as depth hoar
    assert _run(1.0, 20.0, 30, rho=450.0)[2] == gst.GS_NEW_MM  # no room to grow in dense snow


def test_rates_are_the_published_ones_and_the_multipliers_scale_them():
    a = np.exp(-6000.0 / 268.15)
    assert np.isclose(1.0 - _run(1.0, 10.0, 1)[0], 2e8 * a * 10.0**0.4, rtol=1e-6)
    assert np.isclose(_run(0.0, 2.0, 1)[0], 1e9 * a, rtol=1e-6)
    assert np.isclose(_run(0.0, 2.0, 1, round_mult=0.1)[0], 1e8 * a, rtol=1e-6)
    assert _run(1.0, 8.0, 5, g1=12.0)[0] == 1.0  # below a raised threshold nothing facets


def test_lowest_sphericity_is_kept_and_wet_snow_forgets_it():
    sp, sm, _ = _run(0.0, 2.0, 30)
    assert sp == 1.0 and sm == 0.0
    out = gst.step(np.array([0.2]), np.array([0.0]), np.array([1.0]), np.array([0.0]), np.array([0.0]),
                   np.array([0.0]), np.array([300.0]), np.array([False]), np.array([12.0]))
    assert out[0][0] > 0.2 and out[1][0] == out[0][0]


def test_state_round_trips_through_the_history_columns_and_several_settings_at_once():
    h = np.zeros((3, gst.N_STATE))
    sp, sm, gs, dd = gst.read(h)
    assert sp[0] == gst.SP_NEW and dd[0] == gst.DD_NEW and gs[0] == gst.GS_NEW_MM
    gst.start_from_classes(h, ["FC", "RG", "PP"], ["FCxr", "RG", "PP"])
    sp, sm, gs, dd = gst.read(h)
    assert list(sp) == [0.25, 1.0, 0.5] and list(dd) == [0.0, 0.0, 1.0]
    s = np.ones((2, 3))
    out = gst.step(s, s.copy(), s * 0.3, s * 0.0, np.full((2, 1), -5.0), np.full((2, 1), 10.0), np.full((2, 1), 200.0),
                   np.ones((2, 1), dtype=bool), np.zeros((2, 1)), g1=np.array([[5.0, 8.0, 12.0]]))
    assert out[0].shape == (2, 3) and out[0][0, 0] < 1.0 and out[0][0, 2] == 1.0
