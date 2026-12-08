"""Just-buried faceting (ADR-211): an old snow surface buried under thin new snow facets faster for a while. Fixed
switch, off by default: at the default nothing changes."""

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


def _col(new_age: float = 24.0, new_n: int = 2) -> Column:
    """Old snow (RG, 10 days old) with ``new_n`` 5 cm elements of new snow (DF) on it."""
    col = Column.empty()
    for _ in range(4):
        col.append(0.05, 0.05 * 250.0, -5.0, "RG", "RG", age=240.0, new=True)
    for _ in range(new_n):
        col.append(0.05, 0.05 * 100.0, -5.0, "DF", "DF", age=new_age, new=True)
    return col


def _step(g, col, ts, tg=0.0, hours=48):
    z = np.cumsum(col.dz) - col.dz / 2
    col.T = tg + (ts - tg) * z / col.hs
    ext = pr.ProcessExt(g)
    hr = Hour(ta=ts, vw=1.0, rh=0.8, sw=0.0, lw=250.0, ts=ts)
    for _ in range(hours):
        ext.metamorphism(g, col, ts, tg, hr)
    return col


def test_default_is_off():
    assert _genes()["col_bury_facet_mult"] == 1.0


def test_just_buried_marks_the_old_surface_only():
    g = _genes(col_bury_facet_mult=3.0)
    b = pr.ProcessExt.just_buried(g, _col())
    assert b.tolist() == [False, False, True, True, False, False]  # the old surface and 5 cm under it
    only = pr.ProcessExt.just_buried(g | {"col_bury_facet_below_m": 0.0}, _col())
    assert only.tolist() == [False, False, False, True, False, False]
    deep = pr.ProcessExt.just_buried(g | {"col_bury_facet_depth_m": 0.05}, _col())
    assert not deep.any()  # 10 cm of new snow on it is more than 5 cm
    old = pr.ProcessExt.just_buried(g, _col(new_age=24.0 * 20))
    assert not old.any()  # buried 20 days ago, outside the 14-day window


def test_old_surface_facets_faster_when_on():
    g0 = _genes()["col_facet_gradient_k_m"]
    ts = -2.0 * g0 * 0.3  # about twice the faceting gradient through the 30 cm column
    off = _step(_genes(), _col(), ts)
    on = _step(_genes(col_bury_facet_mult=4.0), _col(), ts)
    assert on.fac[3] > 3.0 * off.fac[3] > 0.0 and on.fac[2] > 3.0 * off.fac[2]
    assert np.allclose(on.fac[[0, 1, 4, 5]], off.fac[[0, 1, 4, 5]])


def test_lower_threshold_reaches_moderate_gradients():
    g0 = _genes()["col_facet_gradient_k_m"]
    ts = -0.7 * g0 * 0.3
    off = _step(_genes(col_bury_facet_mult=4.0), _col(), ts)
    on = _step(_genes(col_bury_facet_mult=4.0, col_bury_facet_frac=0.5), _col(), ts)
    assert off.fac[3] == 0.0 and on.fac[3] > 0.0
