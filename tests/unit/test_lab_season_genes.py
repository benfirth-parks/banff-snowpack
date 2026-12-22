"""ADR-281 season-dependent genes: sea_e_<gene> (early winter) and sea_s_<gene> (spring) give a gene its own value
in that season. Fixed at their defaults they are left out of the genome hash and change nothing."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents.process import ProcessExt, genes_of  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


@pytest.mark.parametrize("family", [AgentFamily.process, AgentFamily.process_melt, AgentFamily.process_settle])
def test_defaults_are_off_and_keep_ids(family):
    g = default_genome(family)
    sea = {k: v for k, v in g.genes.items() if k.startswith(("sea_e_", "sea_s_"))}
    assert len(sea) == 14 and all(v in (1.0, "same") for v in sea.values())
    legacy = make_genome(family, {k: v for k, v in g.genes.items() if k not in sea})
    assert legacy.genome_hash == g.genome_hash  # genomes saved before ADR-281 keep their ids
    assert colmod.season_genes(genes_of(g)) is None
    moved = make_genome(family, dict(g.genes) | {"sea_e_col_dh_hours": 2.0})
    assert moved.genome_hash != g.genome_hash


def test_season_of_month():
    assert [colmod.season_of_month(m) for m in (9, 10, 11, 12, 1, 2, 3, 4, 5)] == [0, 0, 0, 0, 1, 1, 2, 2, 2]


def test_season_values():
    g = genes_of(make_genome(AgentFamily.process, dict(default_genome(AgentFamily.process).genes)
                             | {"sea_e_col_dh_hours": 2.0, "sea_s_proc_sw_surface": "off"}))
    early, mid, spring = colmod.season_genes(g)
    assert early["col_dh_hours"] == pytest.approx(2.0 * mid["col_dh_hours"])
    assert spring["col_dh_hours"] == mid["col_dh_hours"]
    assert spring["proc_sw_surface"] == "off" and mid["proc_sw_surface"] == early["proc_sw_surface"] == "on"
    ext = ProcessExt(mid)
    ext.season(spring)
    assert ext.on["surface"] is False
    ext.season(mid)
    assert ext.on["surface"] is True


def _forcing(months):
    n = len(months)
    return colmod.Forcing(t=np.arange(1, n + 1, dtype=float), ta=np.full(n, -10.0), rh=np.full(n, 80.0),
                          vw=np.full(n, 1.0), sw=np.zeros(n), lw=np.full(n, 200.0), psum=np.full(n, 0.5),
                          measured=np.ones(n, dtype=bool), hs=None, month=np.asarray(months))


def _run(genes, months):
    g = genes_of(make_genome(AgentFamily.process, dict(default_genome(AgentFamily.process).genes) | genes))
    wx = _forcing(months)
    *_, (col, _notes, _i) = colmod.run_hours(wx, None, g, ProcessExt(g), "BOW", float(wx.t[-1]))
    return col


def test_a_season_gene_acts_only_in_its_season():
    jan = [1] * 200
    base = _run({}, jan)
    same = _run({"sea_e_col_destructive_mult": 3.0, "sea_s_col_destructive_mult": 0.3}, jan)
    assert np.allclose(base.dz, same.dz)  # midwinter hours: the season genes do nothing
    nov = [11] * 200
    early = _run({"sea_e_col_destructive_mult": 3.0}, nov)
    assert early.hs < _run({}, nov).hs  # faster early settling in early winter
