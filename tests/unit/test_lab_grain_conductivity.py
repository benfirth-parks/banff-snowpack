"""ADR-277: facets and depth hoar can pass heat less well than other snow of their density (fixed genes, off at 1)."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip(
    "pyarrow", reason="lab extra not installed (pip install -e '.[lab]')"
)

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents.common import block_defaults  # noqa: E402


def _column() -> colmod.Column:
    col = colmod.Column.empty()
    for cls_, code in (
        ("DH", "DH"),
        ("DH", "DH"),
        ("FC", "FC"),
        ("RG", "RG"),
        ("RG", "RG"),
        ("RG", "RG"),
    ):
        col.append(0.1, 25.0, -5.0, cls_, code)  # 10 cm elements of 250 kg m-3
    return col


def _steady(genes: dict) -> np.ndarray:
    g = block_defaults("col_energy", "col_switches") | genes
    col = _column()
    for _ in range(24 * 60):
        colmod._conduct(g, col, -15.0, 0.0)
    return np.asarray(col.T)


def test_defaults_leave_conductivity_unchanged():
    g = block_defaults("col_energy", "col_switches")
    col = _column()
    plain = colmod.conductivity(col.rho, g["col_conductivity_mult"])
    assert np.allclose(colmod.element_conductivity(g, col), plain)
    assert np.allclose(
        colmod.element_conductivity(
            g | {"col_cond_fc_mult": 1.0, "col_cond_dh_mult": 1.0}, col
        ),
        plain,
    )
    assert np.allclose(
        _steady({}), _steady({"col_cond_fc_mult": 1.0, "col_cond_dh_mult": 1.0})
    )


def test_weak_grains_conduct_less_and_take_more_of_the_gradient():
    g = block_defaults("col_energy", "col_switches") | {
        "col_cond_fc_mult": 0.75,
        "col_cond_dh_mult": 0.5,
    }
    col = _column()
    plain = colmod.conductivity(col.rho, g["col_conductivity_mult"])
    k = colmod.element_conductivity(g, col)
    assert (
        np.allclose(k[:2], 0.5 * plain[:2])
        and np.isclose(k[2], 0.75 * plain[2])
        and np.allclose(k[3:], plain[3:])
    )
    assert np.isclose(
        colmod.element_conductivity(g, col, slice(-1, None))[0], plain[-1]
    )
    base, low = _steady({}), _steady({"col_cond_dh_mult": 0.5})
    # steady state between 0 degC ground and a -15 degC surface: the poorly conducting base holds more of the
    # temperature difference, so the rounded snow above it sees a weaker gradient
    assert (base[0] - base[1]) < (low[0] - low[1])
    assert (low[3] - low[5]) < (base[3] - base[5])
