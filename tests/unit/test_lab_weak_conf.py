"""Weak-layer confidence for facets on rounded snow in runs without a start pit (ADR-204), and the ground's late-winter
temperature shift (ADR-297). Fixed genes, at their defaults inactive and out of the hash."""

from __future__ import annotations

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import process as pr  # noqa: E402
from snowagent.lab.agents.column import weak_conf_low  # noqa: E402
from snowagent.lab.agents.snowpack import EngineLayer  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def _layer(top, bot, grain):
    return EngineLayer(top_depth_m=top, bottom_depth_m=bot, grain=grain, hardness_index=2.0, density_kg_m3=250.0)


LAYERS = [_layer(0.0, 0.1, "DF"), _layer(0.1, 0.2, "FC"), _layer(0.2, 0.3, "FC"), _layer(0.3, 0.4, "RG"),
          _layer(0.4, 0.5, "FC")]


def test_facets_on_rounded_snow():
    assert weak_conf_low(LAYERS, {"col_weak_conf_below": "on"}) == {2}
    assert weak_conf_low(LAYERS, {}) == set()


def test_defaults_keep_the_genome_id():
    g = default_genome(AgentFamily.process_settle)
    assert g.genes["col_weak_conf_below"] == "off" and g.genes["proc_ground_late_k"] == 0.0
    old = make_genome(AgentFamily.process_settle, {k: v for k, v in g.genes.items() if not k.startswith("col_weak_conf")})
    assert old.genome_hash == g.genome_hash


def test_late_ground_shift_acts_from_february():
    ext = pr.ProcessExt(pr.genes_of(default_genome(AgentFamily.process_settle)))
    g = {"proc_ground_late_k": -0.5}
    assert ext.ground_shift(g, 0.0) == 0.0  # the date is not known
    ext.doy = 40.0  # 9 February
    assert ext.ground_shift(g, 0.0) == -0.5 and ext.ground_shift(g, -24.0 * 20) == 0.0
    assert ext.ground_shift({}, 0.0) == 0.0
