"""Facet-to-depth-hoar by grain size for the process column (ADR-235; faceting progress as a stand-in for grain size) and
melt forms that resist faceting in a warm pack (ADR-236). Fixed genes, off by default: at the defaults nothing changes."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as cm  # noqa: E402
from snowagent.lab.agents import process as pr  # noqa: E402
from snowagent.lab.agents.column import Column  # noqa: E402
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
    assert g["col_dh_size_fac"] == 0.0 and g["col_mf_facet_mult"] == 1.0


def test_size_rule():
    assert set(_changes(_genes(col_dh_size_fac=3.0), _fc(fac=4.0)).cls) == {"DH"}
    assert set(_changes(_genes(col_dh_size_fac=3.0), _fc(fac=2.0)).cls) == {"FC"}
    assert set(_changes(_genes(col_dh_size_fac=3.0), _fc(fac=2.0, dhp=1.5)).cls) == {"DH"}
    assert set(_changes(_genes(), _fc(fac=50.0)).cls) == {"FC"}


def test_size_rule_respects_the_base_rule():
    col = _fc(n=10, fac=4.0)  # 0.5 m of facets; base = min(0.5 m, 0.5 x 0.5 m) = 0.25 m
    _changes(_genes(col_dh_size_fac=3.0, col_dh_base="on"), col)
    assert col.cls[0] == "DH" and col.cls[-1] == "FC"


def test_melt_forms_resist_faceting_only_in_a_warm_pack():
    def melt(t):
        col = _fc(fac=2.0)
        for i in range(len(col)):
            cm._set(col, i, "MF")
        col.T[:] = t
        return col

    rule = _genes(col_mf_facet_mult=4.0, col_mf_resist_tmin_c=-4.0)
    assert set(_changes(rule, melt(-2.0)).cls) == {"MF"}
    assert set(_changes(rule, melt(-8.0)).cls) == {"FC"}
    assert set(_changes(_genes(), melt(-2.0)).cls) == {"FC"}
