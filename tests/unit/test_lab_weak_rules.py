"""Weak-layer rules for the process column (ADR-188): facets the model made can persist, and dry snow can facet
slowly under a moderate gradient. Both are fixed switches, off by default: at the defaults nothing changes."""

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


def _col(cls_: str, n: int = 3, T: float = -5.0) -> Column:
    col = Column.empty()
    for _ in range(n):
        col.append(0.05, 0.05 * 250.0, T, cls_, cls_, new=True, fac=1.0 if cls_ == "FC" else 0.0)
    return col


def test_defaults_are_off():
    g = _genes()
    assert g["col_facet_persist"] == "off"
    assert g["col_slow_facet_frac"] == 1.0
    assert g["col_slow_facet_where"] == "all"


@pytest.mark.parametrize("persist, expect", [("off", "RG"), ("on", "FC")])
def test_model_facets_round_back_only_without_persist(persist, expect):
    g = _genes(col_facet_persist=persist)
    col = _col("FC")
    col.rnd[:] = 1.5  # past full rounding
    cm.grain_changes(g, col, np.ones(len(col), dtype=bool), np.ones(len(col)))
    assert set(col.cls) == {expect}


def _step(g, col, ts, tg=0.0, hours=48):
    z = np.cumsum(col.dz) - col.dz / 2
    col.T = tg + (ts - tg) * z / col.hs  # a straight temperature line from the ground to the surface
    ext = pr.ProcessExt(g)
    hr = Hour(ta=ts, vw=1.0, rh=0.8, sw=0.0, lw=250.0, ts=ts)
    for _ in range(hours):
        ext.metamorphism(g, col, ts, tg, hr)
    return col


def test_slow_faceting_acts_only_between_the_two_thresholds():
    g0 = _genes()["col_facet_gradient_k_m"]
    hs = 0.15
    ts = -0.75 * g0 * hs  # a column-wide gradient of about 0.75 x the faceting threshold
    off = _step(_genes(), _col("RG"), ts)
    on = _step(_genes(col_slow_facet_frac=0.5, col_slow_facet_mult=10.0), _col("RG"), ts)
    assert np.allclose(off.fac, 0.0)
    assert (on.fac > 0.0).all()
    lower = _step(_genes(col_slow_facet_frac=0.5, col_slow_facet_where="lower"), _col("RG"), ts)
    assert lower.fac[0] > 0.0 and lower.fac[-1] == 0.0
    dfs = _step(_genes(col_slow_facet_frac=0.5, col_slow_facet_where="rounded"), _col("DF"), ts)
    assert np.allclose(dfs.fac, 0.0)
