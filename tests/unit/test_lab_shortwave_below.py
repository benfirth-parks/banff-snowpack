"""ADR-374: part of the absorbed sunlight can be taken up below the surface (fixed genes, off at 0)."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip(
    "pyarrow", reason="lab extra not installed (pip install -e '.[lab]')"
)

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents.common import block_defaults  # noqa: E402


def _column(n: int = 10) -> colmod.Column:
    col = colmod.Column.empty()
    for _ in range(n):
        col.append(0.05, 10.0, -10.0, "RG", "RG")  # 5 cm elements of 200 kg m-3
    return col


def _genes(**extra: float) -> dict:
    return block_defaults("col_energy", "col_switches") | extra


def test_off_by_default():
    g = _genes()
    assert g["col_sw_pen_frac"] == 0.0
    assert colmod.shortwave_below(g, _column(), 100.0) is None
    assert colmod.shortwave_below(_genes(col_sw_pen_frac=0.4), _column(), 0.0) is None
    a, b = _column(), _column()
    colmod._conduct(g, a, -15.0, 0.0)
    colmod._conduct(g, b, -15.0, 0.0, None)
    assert np.array_equal(a.T, b.T)


def test_energy_is_shared_out_not_made():
    g = _genes(col_sw_pen_frac=0.4, col_sw_pen_ext_m=20.0)
    q = colmod.shortwave_below(g, _column(), 100.0)
    assert q is not None and q.sum() == pytest.approx(40.0)
    assert (q[1:-1] > 0).all() and (
        np.diff(q[1:]) > 0
    ).all()  # most near the top, less with depth
    assert q[-1] == pytest.approx(40.0 * (1 - np.exp(-1.0)))  # top 5 cm at 20 per metre
    thin = colmod.shortwave_below(g, _column(1), 100.0)
    assert thin is not None and thin.sum() == pytest.approx(
        40.0
    )  # the rest reaches the ground and stays


def test_sunlight_below_warms_the_snow_under_the_surface():
    g0, g1 = _genes(), _genes(col_sw_pen_frac=0.4, col_sw_pen_ext_m=20.0)
    a, b = _column(), _column()
    for _ in range(6):
        colmod._conduct(g0, a, -12.0, 0.0)
        colmod._conduct(g1, b, -12.0, 0.0, colmod.shortwave_below(g1, b, 150.0))
    assert (b.T >= a.T).all() and b.T[-2] > a.T[-2] + 0.2
    assert b.T[0] - a.T[0] < 0.05  # the base hardly notices


def test_surface_gets_only_its_share():
    g = _genes()
    col = _column()
    full, _ = colmod._surface_temperature(g, col, -8.0, 2.0, 400.0, 220.0, 0.8)
    part, _ = colmod._surface_temperature(g, col, -8.0, 2.0, 400.0 * 0.6, 220.0, 0.8)
    assert part < full
