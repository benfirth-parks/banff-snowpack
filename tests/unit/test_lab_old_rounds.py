"""ADR-541: older rounded grains facet less readily (fixed genes, off by default). Under a strong gradient a pit's
rounds turn to facets later with the multiplier below 1, never at 0; young model-made rounds are untouched in the pit
scope, and old ones slowed in the age scope."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents.column import Hour  # noqa: E402
from snowagent.lab.agents.process import ProcessExt, genes_of  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def _fac_after(extra: dict, hours: int = 40, new: bool = False, age: float = 240.0, hard: float = 4.0) -> float:
    base = default_genome(AgentFamily.process)
    genome = make_genome(AgentFamily.process, dict(base.genes) | extra)
    g = genes_of(genome)
    ext = ProcessExt(g)
    c = colmod.Column.empty()
    for _ in range(10):
        c.append(0.03, 0.03 * 250.0, -5.0, "RG", "RG", hard0=hard, rho0=250.0, age=age, rnd=1.0, new=new)
    hr = Hour(ta=-20.0, vw=1.0, rh=80.0, sw=0.0, lw=200.0, p=0.0, rain=0.0, dz_new=0.0, ts=-20.0, since_snow=100.0)
    for _ in range(hours):
        c.T = np.linspace(-1.0, -19.0, len(c))  # about 60 K/m, well above the faceting threshold
        ext.metamorphism(g, c, -20.0, 0.0, hr)
    return float(np.mean(c.fac))


def test_off_by_default_and_id_unchanged():
    g = default_genome(AgentFamily.process)
    assert g.genes["col_old_round_mult"] == 1.0
    legacy = make_genome(AgentFamily.process, {k: v for k, v in g.genes.items() if not k.startswith("col_old_round")})
    assert legacy.genome_hash == g.genome_hash


def test_pit_rounds_facet_slower_and_never_at_zero():
    full = _fac_after({})
    assert full > 0.0
    assert _fac_after({"col_old_round_mult": 0.5}) == pytest.approx(0.5 * full, rel=1e-6)
    assert _fac_after({"col_old_round_mult": 0.0}) == 0.0


def test_pit_scope_leaves_model_snow_and_soft_rounds_alone():
    full = _fac_after({}, new=True)
    assert _fac_after({"col_old_round_mult": 0.25}, new=True) == pytest.approx(full)
    soft = _fac_after({}, hard=2.0)
    assert _fac_after({"col_old_round_mult": 0.25, "col_old_round_hard": 3.5}, hard=2.0) == pytest.approx(soft)
    assert _fac_after({"col_old_round_mult": 0.25, "col_old_round_hard": 3.5}, hard=4.0) < 0.5 * soft


def test_age_scope_slows_only_old_rounds():
    genes = {"col_old_round_mult": 0.25, "col_old_round_scope": "age", "col_old_round_days": 30.0}
    young = _fac_after({}, new=True, age=24.0)
    assert _fac_after(genes, new=True, age=24.0) == pytest.approx(young)
    old = _fac_after({}, new=True, age=24.0 * 40)
    assert _fac_after(genes, new=True, age=24.0 * 40) == pytest.approx(0.25 * old, rel=1e-6)
