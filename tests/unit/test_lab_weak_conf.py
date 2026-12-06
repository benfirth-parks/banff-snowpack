"""ADR-204: weak-layer confidence for runs without a start pit (facets on rounded snow, barely faceted layers) and
facets that persist only past a faceting progress. Fixed genes, at their defaults inactive and out of the hash."""

from __future__ import annotations

import math

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents.column import Column, weak_conf_low  # noqa: E402
from snowagent.lab.agents.snowpack import EngineLayer  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

NEW = {"col_weak_conf_below": "on", "col_weak_conf_fac": 1.25, "col_weak_conf_p": 0.4, "col_facet_persist_fac": 2.0}


def L(top, bot, grain):
    return EngineLayer(top_depth_m=top, bottom_depth_m=bot, grain=grain, hardness_index=2.0, density_kg_m3=250.0)


def column():
    """Elements bottom first: FC (fac 5), RG, FC (fac 1.1), FC (fac 3), DF; 0.1 m each (HS 0.5 m)."""
    col = Column.empty()
    for cls_, fac in (("FC", 5.0), ("RG", 0.0), ("FC", 1.1), ("FC", 3.0), ("DF", 0.0)):
        col.append(0.1, 25.0, -5.0, cls_, cls_, fac=fac)
    return col


# reported layers, surface first: DF 0-0.1, FC 0.1-0.2 (fac 3), FC 0.2-0.3 (fac 1.1), RG 0.3-0.4, FC 0.4-0.5 (fac 5)
LAYERS = [L(0.0, 0.1, "DF"), L(0.1, 0.2, "FC"), L(0.2, 0.3, "FC"), L(0.3, 0.4, "RG"), L(0.4, 0.5, "FC")]


@pytest.mark.parametrize("family", [AgentFamily.process, AgentFamily.process_settle])
def test_defaults_are_off_and_keep_ids(family):
    g = default_genome(family)
    assert g.genes["col_weak_conf_below"] == "off" and g.genes["col_weak_conf_fac"] == 0.0
    assert g.genes["col_facet_persist_fac"] == 0.0
    legacy = make_genome(family, {k: v for k, v in g.genes.items() if k not in NEW})
    assert legacy.genome_hash == g.genome_hash  # genomes saved before ADR-204 keep their ids
    assert make_genome(family, dict(g.genes) | NEW).genome_hash != g.genome_hash
    assert weak_conf_low(LAYERS, column(), g.genes) == set()


def test_facets_on_rounded_snow():
    assert weak_conf_low(LAYERS, column(), {"col_weak_conf_below": "on"}) == {2}


def test_barely_faceted_layers():
    assert weak_conf_low(LAYERS, column(), {"col_weak_conf_fac": 1.25}) == {2}
    assert weak_conf_low(LAYERS, column(), {"col_weak_conf_fac": 4.0}) == {1, 2}


def test_persist_only_past_progress():
    from snowagent.lab.agents.column import grain_changes
    from snowagent.lab.agents.process import genes_of

    g = dict(genes_of(default_genome(AgentFamily.process_settle))) | {"col_facet_persist": "on", "col_facet_persist_fac": 2.0}
    col = column()
    col.rnd[:] = 1.0
    dry = np.ones(len(col), dtype=bool)
    grain_changes(g, col, dry, np.ones(len(col)))
    assert col.cls[0] == "FC" and col.cls[3] == "FC"  # fac 5 and 3 stay facets
    assert col.cls[2] == "RG" and math.isclose(col.fac[2], 0.0)  # fac 1.1 rounds back
