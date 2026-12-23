"""Facet-to-depth-hoar rules for the process column (ADR-235): a grain-size rule (faceting progress as a stand-in
for grain size) and a depth rule (a lower depth hoar gradient threshold near the ground). Both are fixed genes, off
by default: at the defaults nothing changes."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as cm  # noqa: E402
from snowagent.lab.agents import process as pr  # noqa: E402
from snowagent.lab.agents.column import Column, Hour  # noqa: E402
from snowagent.lab.genome import default_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def _genes(**over):
    return pr.genes_of(default_genome(AgentFamily.process_settle)) | over


def _fc(n: int = 4, fac: float = 1.0, dhp: float = 0.0) -> Column:
    col = Column.empty()
    for _ in range(n):
        col.append(0.05, 0.05 * 250.0, -5.0, "FC", "FC", new=True, fac=fac, dhp=dhp)
    return col


def _changes(g, col):
    cm.grain_changes(g, col, np.ones(len(col), dtype=bool), np.ones(len(col)))
    return col


def test_defaults_are_off():
    g = _genes()
    assert g["col_dh_size_fac"] == 0.0 and g["col_dh_size_mode"] == "or"
    assert g["col_dh_low_m"] == 0.0 and g["col_dh_low_grad_frac"] == 1.0
    assert cm.dh_gradient(g, _fc()) == g["col_dh_gradient_k_m"]


def test_size_rule_or_and():
    big = _changes(_genes(col_dh_size_fac=3.0), _fc(fac=4.0))
    assert set(big.cls) == {"DH"}
    small = _changes(_genes(col_dh_size_fac=3.0), _fc(fac=2.0))
    assert set(small.cls) == {"FC"}
    hours_only = _changes(_genes(col_dh_size_fac=3.0, col_dh_size_mode="and"), _fc(fac=2.0, dhp=1.5))
    assert set(hours_only.cls) == {"FC"}
    both = _changes(_genes(col_dh_size_fac=3.0, col_dh_size_mode="and"), _fc(fac=4.0, dhp=1.5))
    assert set(both.cls) == {"DH"}
    off = _changes(_genes(), _fc(fac=50.0))
    assert set(off.cls) == {"FC"}


def test_size_rule_respects_the_base_rule():
    col = _fc(n=10, fac=4.0)  # 0.5 m of facets; base = min(0.5 m, 0.5 x 0.5 m) = 0.25 m
    _changes(_genes(col_dh_size_fac=3.0, col_dh_base="on"), col)
    assert col.cls[0] == "DH" and col.cls[-1] == "FC"


def test_depth_rule_lowers_the_gradient_only_near_the_ground():
    g = _genes(col_dh_low_m=0.1, col_dh_low_grad_frac=0.5)
    gd = cm.dh_gradient(g, _fc(n=4))  # bottoms at 0, 0.05, 0.10, 0.15 m
    full = g["col_dh_gradient_k_m"]
    assert np.allclose(gd, [0.5 * full, 0.5 * full, 0.5 * full, full])


def test_depth_rule_grows_depth_hoar_under_a_moderate_gradient():
    full = _genes()["col_dh_gradient_k_m"]
    col0 = _fc(n=4, fac=1.0)
    hs = col0.hs
    ts = -0.7 * full * hs  # a column gradient of 0.7 x the depth hoar threshold
    hr = Hour(ta=ts, vw=1.0, rh=0.8, sw=0.0, lw=250.0, ts=ts)

    def run(g):
        col = _fc(n=4, fac=1.0)
        z = np.cumsum(col.dz) - col.dz / 2
        col.T = ts * z / hs
        col.gbar[:] = -ts / hs  # already settled to the column gradient
        ext = pr.ProcessExt(g)
        for _ in range(24):
            col.T = ts * z / hs
            ext.metamorphism(g, col, ts, 0.0, hr)
        return col

    off = run(_genes())
    on = run(_genes(col_dh_low_m=0.1, col_dh_low_grad_frac=0.5))
    assert np.allclose(off.dhp, 0.0)
    assert on.dhp[0] > 0.0 and on.dhp[-1] == 0.0
