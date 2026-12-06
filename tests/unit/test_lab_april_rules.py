"""ADR-190 April rules: the warm-pack switch-off of the crust and wet-layer faceting boosts, and thin melt layers
reported as one melt zone. Both are fixed genes, at their defaults left out of the genome hash and inactive."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents.column import Hour, merge_thin_melt  # noqa: E402
from snowagent.lab.agents.process import ProcessExt, genes_of  # noqa: E402
from snowagent.lab.agents.snowpack import EngineLayer  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

NEW = {"proc_boost_pack_tmax_c": -5.0, "col_melt_merge_m": 0.04}


@pytest.mark.parametrize("family", [AgentFamily.process, AgentFamily.process_melt, AgentFamily.process_settle])
def test_defaults_are_off_and_keep_ids(family):
    g = default_genome(family)
    assert g.genes["proc_boost_pack_tmax_c"] == 1.0 and g.genes["col_melt_merge_m"] == 0.0
    legacy = make_genome(family, {k: v for k, v in g.genes.items() if k not in NEW})
    assert legacy.genome_hash == g.genome_hash  # genomes saved before ADR-190 keep their ids
    assert make_genome(family, dict(g.genes) | NEW).genome_hash != g.genome_hash


def _crust_column(T):
    """Snow over a melt-freeze crust over snow, all at temperature ``T``."""
    c = colmod.Column.empty()
    for k in range(9):
        cls = "MFcr" if k == 4 else "RG"
        c.append(0.03, 0.03 * 300.0, T, cls, cls, new=False)
    c.gbar = np.full(len(c), 8.0)  # below the facet threshold on its own; the crust boost lifts it above
    return c


def _facet_progress(genes, T, hours=48):
    g = genes_of(make_genome(AgentFamily.process, dict(default_genome(AgentFamily.process).genes) | genes))
    g["proc_sw_crust"] = "on"
    ext = ProcessExt(g)
    c = _crust_column(T)
    hr = Hour(ta=T, vw=1.0, rh=80.0, sw=0.0, lw=250.0, ts=T, since_snow=100.0)
    for _ in range(hours):
        c.T = np.full(len(c), T)
        ext.metamorphism(g, c, T, T, hr)
    return float(c.fac[3])  # the element just below the crust


def test_warm_pack_switches_the_crust_boost_off():
    base_warm = _facet_progress({}, -2.0)
    assert base_warm > 0.0  # as before: the crust boost facets the snow under it
    assert _facet_progress({"proc_boost_pack_tmax_c": -5.0}, -2.0) == 0.0  # warm pack: boost off
    assert _facet_progress({"proc_boost_pack_tmax_c": -5.0}, -8.0) == pytest.approx(_facet_progress({}, -8.0))


def _ly(top, bot, grain, hard=3.0):
    return EngineLayer(top_depth_m=top, bottom_depth_m=bot, grain=grain, hardness_index=hard, density_kg_m3=300.0)


def test_thin_melt_layers_join_the_melt_layer_they_touch():
    layers = [_ly(0.0, 0.02, "MFcr", 4.0), _ly(0.02, 0.10, "MF", 2.0), _ly(0.10, 0.13, "MFcr", 4.0),
              _ly(0.13, 0.40, "FC", 1.5), _ly(0.40, 0.42, "MFcr", 4.0), _ly(0.42, 0.80, "RG", 3.0)]
    out = merge_thin_melt(layers, 0.04)
    assert [(ly.top_depth_m, ly.bottom_depth_m, ly.grain) for ly in out] == [
        (0.0, 0.13, "MF"), (0.13, 0.40, "FC"), (0.40, 0.42, "MFcr"), (0.42, 0.80, "RG")]
    assert 2.0 < out[0].hardness_index < 4.0  # thickness-weighted
    assert merge_thin_melt(layers, 0.0) == layers or merge_thin_melt(layers, 0.01) == layers
