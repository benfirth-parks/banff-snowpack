"""Slow depth hoar for the process column (ADR-212): facets under a moderate gradient still turn to depth hoar,
slower, and the rule can be kept to runs without a start pit. Fixed genes, off by default."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import process as pr  # noqa: E402
from snowagent.lab.agents.column import Column, Hour  # noqa: E402
from snowagent.lab.genome import default_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def _genes(**over):
    return pr.genes_of(default_genome(AgentFamily.process_settle)) | over


def _col(n: int = 3) -> Column:
    col = Column.empty()
    for _ in range(n):
        col.append(0.05, 0.05 * 250.0, -5.0, "FC", "FC", new=False, fac=1.0)
    return col


def _step(g, ts, nopit=True, hours=48):
    col = _col()
    z = np.cumsum(col.dz) - col.dz / 2
    col.T = ts * z / col.hs
    ext = pr.ProcessExt(g)
    ext.nopit = nopit
    hr = Hour(ta=ts, vw=1.0, rh=0.8, sw=0.0, lw=250.0, ts=ts)
    for _ in range(hours):
        ext.metamorphism(g, col, ts, 0.0, hr)
    return col


def test_defaults_are_off():
    g = _genes()
    assert g["col_slow_dh_frac"] == 1.0
    assert g["col_slow_dh_hours"] == 0.0
    assert g["col_slow_dh_scope"] == "all"


def test_slow_dh_acts_below_the_threshold_and_respects_scope():
    gdh = _genes()["col_dh_gradient_k_m"]
    ts = -0.7 * gdh * 0.15  # a gradient of about 0.7 x the depth hoar threshold, above the facet threshold
    off = _step(_genes(), ts)
    on = _step(_genes(col_slow_dh_frac=0.5), ts)
    assert np.allclose(off.dhp, 0.0)
    assert (on.dhp > 0.0).all()
    pit = _step(_genes(col_slow_dh_frac=0.5, col_slow_dh_scope="nopit"), ts, nopit=False)
    assert np.allclose(pit.dhp, 0.0)


def test_slow_dh_hours_replace_dh_hours_where_the_rule_acts():
    gdh = _genes()["col_dh_gradient_k_m"]
    ts = -1.5 * gdh * 0.15
    base = _step(_genes(), ts)
    slower = _step(_genes(col_slow_dh_hours=800.0), ts)
    pit = _step(_genes(col_slow_dh_hours=800.0, col_slow_dh_scope="nopit"), ts, nopit=False)
    assert (slower.dhp < base.dhp).all()
    assert np.allclose(pit.dhp, base.dhp)
