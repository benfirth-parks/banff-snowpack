"""Warm-pack release (ADR-255): in a warm snowpack, facets under a weak gradient may round back despite
col_facet_persist. A fixed switch, off by default: at the defaults nothing changes."""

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
    return pr.genes_of(default_genome(AgentFamily.process_settle)) | {"col_facet_persist": "on"} | over


def _col(T: float, n: int = 4, gbar: float = 0.0) -> Column:
    col = Column.empty()
    for _ in range(n):
        col.append(0.05, 0.05 * 250.0, T, "FC", "FC", new=True, fac=1.0)
    col.rnd[:] = 1.5  # past full rounding: only persist holds them
    col.gbar[:] = gbar
    return col


def _run(g, col):
    cm.grain_changes(g, col, np.ones(len(col), dtype=bool), np.ones(len(col)))
    return col.cls


def test_default_is_off_and_persist_holds():
    g = _genes()
    assert g["col_warm_release_c"] == 1.0 and g["col_warm_release_where"] == "all"
    assert set(_run(g, _col(-1.0))) == {"FC"}


def test_warm_pack_weak_gradient_releases():
    assert set(_run(_genes(col_warm_release_c=-3.0), _col(-1.0))) == {"RG"}


def test_cold_pack_or_strong_gradient_keeps_facets():
    assert set(_run(_genes(col_warm_release_c=-3.0), _col(-6.0))) == {"FC"}
    g0 = _genes()["col_facet_gradient_k_m"]
    assert set(_run(_genes(col_warm_release_c=-3.0), _col(-1.0, gbar=2 * g0))) == {"FC"}


def test_upper_only():
    cls = _run(_genes(col_warm_release_c=-3.0, col_warm_release_where="upper"), _col(-1.0))
    assert list(cls) == ["FC", "FC", "RG", "RG"]  # elements listed from the ground up


def test_mult_speeds_rounding():
    g = _genes(col_warm_release_c=-3.0, col_warm_release_mult=5.0)
    col = _col(-1.0)
    col.rnd[:] = 0.0
    before = col.rnd.copy()
    cm.warm_release(g, col, np.ones(len(col), dtype=bool), np.ones(len(col)))
    assert (col.rnd > before).all()


def test_hoar_store_constants():
    """ADR-256: hoar is stored until thick enough to outlive _tidy (MIN_DZ) as its own element."""
    assert cm.SH_STORE_MIN_M > cm.MIN_DZ
    assert _genes()["col_sh_store"] == "off"


def test_days_wait_for_a_lasting_warm_pack():
    g = _genes(col_warm_release_c=-3.0, col_warm_release_days=1.0)
    col = _col(-1.0)
    dry, tf = np.ones(len(col), dtype=bool), np.ones(len(col))
    for _ in range(23):
        assert not cm.warm_release(g, col, dry, tf).any()
    assert cm.warm_release(g, col, dry, tf).all()
