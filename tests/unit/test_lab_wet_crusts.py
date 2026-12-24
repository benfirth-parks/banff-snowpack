"""ADR-625 wet crusts: how long a melt-freeze crust may stay wet before it is plain melt forms, and thin crusts kept
inside a melt zone. Both are fixed genes; at their defaults they are left out of the genome hash and do nothing."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents.column import merge_thin_melt  # noqa: E402
from snowagent.lab.agents.process import genes_of  # noqa: E402
from snowagent.lab.agents.snowpack import EngineLayer  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

NEW = {"col_crust_wet_h": 240.0, "col_melt_merge_keep": "crust"}


def test_defaults_are_off_and_keep_ids():
    g = default_genome(AgentFamily.process)
    assert g.genes["col_crust_wet_h"] == colmod.WET_MF_H and g.genes["col_melt_merge_keep"] == "none"
    legacy = make_genome(AgentFamily.process, {k: v for k, v in g.genes.items() if k not in NEW})
    assert legacy.genome_hash == g.genome_hash
    assert make_genome(AgentFamily.process, dict(g.genes) | NEW).genome_hash != g.genome_hash


def _wet(hours_wet: float, **genes) -> list[str]:
    g = genes_of(make_genome(AgentFamily.process, dict(default_genome(AgentFamily.process).genes) | genes))
    col = colmod.Column.empty()
    for cls in ("MFcr", "FC"):
        col.append(0.03, 9.0, 0.0, cls, cls, new=False)
    col.water[:] = 0.5
    col.wet_h[:] = hours_wet
    colmod.grain_changes(g, col, np.zeros(2, dtype=bool), np.ones(2))
    return col.cls


def test_a_wet_crust_stays_a_crust_for_longer_and_other_snow_does_not():
    assert _wet(12.0) == ["MF", "MF"]
    assert _wet(12.0, col_crust_wet_h=240.0) == ["MFcr", "MF"]
    assert _wet(240.0, col_crust_wet_h=240.0) == ["MF", "MF"]


def _ly(top, bot, grain):
    return EngineLayer(top_depth_m=top, bottom_depth_m=bot, grain=grain, hardness_index=3.0, density_kg_m3=300.0)


def test_a_thin_crust_joins_only_another_crust():
    layers = [_ly(0.0, 0.10, "MF"), _ly(0.10, 0.12, "MFcr"), _ly(0.12, 0.14, "MF"), _ly(0.14, 0.40, "MF")]
    assert {ly.grain for ly in merge_thin_melt(layers, 0.04)} == {"MF"}
    out = merge_thin_melt(layers, 0.04, keep_crust=True)
    assert "MFcr" in [ly.grain for ly in out]
    two = [_ly(0.0, 0.02, "MFcr"), _ly(0.02, 0.05, "IF"), _ly(0.05, 0.3, "RG")]
    assert len(merge_thin_melt(two, 0.04, keep_crust=True)) == 2
