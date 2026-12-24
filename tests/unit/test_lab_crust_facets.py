"""Crusts break down into facets under a strong gradient (ADR-195): a fixed switch, off by default."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import process as pr  # noqa: E402
from snowagent.lab.agents.column import Column, Hour  # noqa: E402
from snowagent.lab.genome import default_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def _genes(**over):
    return pr.genes_of(default_genome(AgentFamily.process_settle)) | {"proc_sw_kinetics": "off"} | over  # as the main model


def _col(n: int = 4) -> Column:
    col = Column.empty()
    for _ in range(n):
        col.append(0.05, 0.05 * 400.0, -5.0, "MFcr", "MFcr", new=True)
    return col


def _step(g, col, ts, tg=0.0, hours=400):
    z = np.cumsum(col.dz) - col.dz / 2
    col.T = tg + (ts - tg) * z / col.hs
    ext = pr.ProcessExt(g)
    hr = Hour(ta=ts, vw=1.0, rh=0.8, sw=0.0, lw=250.0, ts=ts)
    for _ in range(hours):
        ext.metamorphism(g, col, ts, tg, hr)
    return col


def test_default_is_off():
    g = _genes()
    assert g["proc_crust_facet_mult"] == 0.0 and g["proc_crust_facet_where"] == "all"
    g0 = g["col_facet_gradient_k_m"]
    col = _step(g, _col(), ts=-4.0 * g0 * 0.2)
    assert set(col.cls) == {"MFcr"}


def test_strong_gradient_facets_crusts_weak_one_does_not():
    g = _genes(proc_crust_facet_mult=2.0)
    g0 = g["col_facet_gradient_k_m"]
    strong = _step(g, _col(), ts=-4.0 * g0 * 0.2)
    weak = _step(g, _col(), ts=-0.5 * g0 * 0.2)
    assert "FC" in strong.cls
    assert set(weak.cls) == {"MFcr"}


def test_lower_keeps_upper_crusts():
    g = _genes(proc_crust_facet_mult=2.0, proc_crust_facet_where="lower")
    g0 = g["col_facet_gradient_k_m"]
    col = _step(g, _col(), ts=-4.0 * g0 * 0.2)
    assert col.cls[-1] == "MFcr" and col.cls[0] == "FC"


def test_base_rule_breaks_only_the_lowest_crusts_sooner():
    g = _genes(proc_crust_facet_mult=50.0, proc_crust_base_mult=1.0, proc_crust_base_frac=0.3)
    assert _genes()["proc_crust_base_mult"] == 0.0  # off by default (ADR-449)
    g0 = g["col_facet_gradient_k_m"]
    col = _step(g, _col(), ts=-4.0 * g0 * 0.2)
    assert col.cls[0] == "FC" and set(col.cls[1:]) == {"MFcr"}
