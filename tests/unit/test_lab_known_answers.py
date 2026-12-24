"""The column model's physics against known answers (ADR-610; ninth list item 1): heat conduction, a cooling surface,
closed heat and water books, melt, settling and water entering cold snow. No pit, no score."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.special import erfc, erfcx

from snowagent.lab.agents import column as cm
from snowagent.lab.genome import default_genome

G = dict(default_genome("column").genes)
RHO = 250.0
K = float(cm.conductivity(np.array([RHO]), G["col_conductivity_mult"])[0])
ALPHA = K / (RHO * cm.C_ICE)


def _slab(n: int, dz: float, t: float, top: float | None = None) -> cm.Column:
    c = cm.Column.empty()
    for _ in range(n):
        c.append(dz, dz * RHO, t, "RG", "RG")
    if top:
        c.dz[-1], c.ice[-1] = top, top * RHO
    return c


def _heat(c: cm.Column) -> float:
    return float((c.ice * c.T).sum() * cm.C_ICE)


def test_sudden_cold_follows_the_textbook_curve():
    c = _slab(100, 0.03, -2.0)
    for _ in range(12):
        cm._conduct(G, c, -12.0, -2.0)
    depth = c.hs - (np.cumsum(c.dz) - c.dz / 2)
    exact = -2.0 - 10.0 * erfc(depth / (2 * math.sqrt(ALPHA * 12 * 3600)))
    assert np.abs(c.T - exact).max() < 0.25


@pytest.mark.parametrize("top", [None, 0.005, 0.002])
def test_joint_surface_cools_as_the_textbook_says_whatever_the_top_slice(top, monkeypatch):
    """Snow at -5 degC meets air at -15 degC through a fixed exchange of 10 W m-2 K-1, radiation off (Carslaw and
    Jaeger). The heat the surface gives must be the heat the snow loses."""
    monkeypatch.setattr(cm, "SIGMA", 0.0)
    g = G | {"col_turb_base": 10.0, "col_turb_wind": 0.0, "col_lw_offset_wm2": 0.0}
    c = _slab(40, 0.03, -5.0, top)
    h0, out = _heat(c), 0.0
    for hour in range(1, 13):
        ts, melt = cm._surface_joint(g, c, -15.0, 0.0, 0.0, 0.0, 0.8, -5.0)
        assert melt == 0.0
        cm._conduct(g, c, ts, -5.0)
        out += 10.0 * (ts + 15.0) * 3600.0
        if hour in (1, 3, 6, 12):
            exact = -5.0 - 10.0 * (1.0 - erfcx(10.0 * math.sqrt(ALPHA * hour * 3600) / K))
            assert ts == pytest.approx(exact, abs=1.0 if hour == 1 else 0.3)
    assert h0 - _heat(c) == pytest.approx(out, rel=0.005)


def test_todays_surface_lags_behind_a_thin_top_slice(monkeypatch):
    """The bug the joint solution removes, kept on record: after an hour the surface should have dropped 8 degC."""
    monkeypatch.setattr(cm, "SIGMA", 0.0)
    g = G | {"col_turb_base": 10.0, "col_turb_wind": 0.0, "col_lw_offset_wm2": 0.0}
    ts, _ = cm._surface_temperature(g, _slab(40, 0.03, -5.0, 0.002), -15.0, 0.0, 0.0, 0.0, 0.8)
    assert -5.0 - ts < 2.0


def test_a_vanishing_slice_hands_over_its_water():
    for keep in (False, True):
        c = _slab(5, 0.03, 0.0)
        c.water[:] = 0.5
        made = cm._melt_top(c, float(c.ice[-1]))
        before = c.ice.sum() + c.water.sum() + made
        cm._tidy(c, keep)
        lost = before - (c.ice.sum() + c.water.sum() + made)
        assert len(c) == 4
        assert lost == pytest.approx(0.0 if keep else 0.5)


def test_water_into_cold_snow_refreezes_its_cold_content():
    c = _slab(33, 0.03, -10.0)
    ice0 = float(c.ice.sum())
    cm._percolate(G, c, 5.0)
    wet = c.frz > 0
    assert c.ice.sum() + c.water.sum() == pytest.approx(ice0 + 5.0)
    full = wet & (c.T >= -1e-9)
    assert c.frz[full] == pytest.approx(0.03 * RHO * cm.C_ICE * 10.0 / cm.LF)


def test_settling_follows_the_published_law():
    from scipy.integrate import solve_ivp

    g = G | {"col_destructive_mult": 0.0}
    c = _slab(2, 0.03, -5.0)
    c.ice[1], c.dz[1] = 150.0, 0.5

    def law(_t, y):
        eta = g["col_viscosity_mult"] * 7.62237e6 * cm.OLD_SNOW_F2 * y[0] / 250.0 * math.exp(0.5 + 0.023 * y[0])
        return [y[0] * cm.G * (150.0 + 0.5 * 0.03 * RHO) / eta]

    for _ in range(240):
        cm._settle(g, c)
    exact = solve_ivp(law, (0, 864000), [RHO], rtol=1e-9).y[0, -1]
    assert c.rho[0] == pytest.approx(exact, rel=0.002)
