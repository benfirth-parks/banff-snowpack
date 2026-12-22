"""ADR-304 observer-style layers: a reported layer thinner than a share of its depth joins a neighbour, so layers get
thicker with depth as observers draw them. Fixed genes, off at their defaults (left out of the genome hash)."""

from __future__ import annotations

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents.column import merge_observer_layers  # noqa: E402
from snowagent.lab.agents.snowpack import EngineLayer  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def L(top, bot, grain, hard):
    return EngineLayer(top_depth_m=top, bottom_depth_m=bot, grain=grain, hardness_index=hard, density_kg_m3=250.0)


PROFILE = [L(0.0, 0.03, "PP", 1.0), L(0.03, 0.10, "DF", 1.3), L(0.10, 0.11, "MFcr", 4.0), L(0.11, 0.80, "RG", 3.0),
           L(0.80, 0.85, "FC", 2.0), L(0.85, 1.20, "RG", 3.3)]


def test_default_is_off_and_keeps_ids():
    g = default_genome(AgentFamily.process_settle)
    assert g.genes["col_obs_merge_frac"] == 0.0
    new = make_genome(AgentFamily.process_settle, dict(g.genes) | {"col_obs_merge_frac": 0.08})
    assert new.genome_hash != g.genome_hash
    legacy = make_genome(AgentFamily.process_settle, {k: v for k, v in g.genes.items() if not k.startswith("col_obs")})
    assert legacy.genome_hash == g.genome_hash


def test_deep_thin_layers_join_shallow_ones_stay():
    out = merge_observer_layers(PROFILE, 0.08, 0.02, "crust")
    # the 5 cm facet layer at ~0.83 m is thinner than 8 % of its depth (6.6 cm) and joins the rounds; the crust stays
    assert [ly.grain for ly in out] == ["PP", "DF", "MFcr", "RG", "RG"]
    assert out[-1].bottom_depth_m == 1.20 and sum(ly.bottom_depth_m - ly.top_depth_m for ly in out) == pytest.approx(1.2)


def test_keep_weak_keeps_facets_and_none_drops_the_crust():
    assert "FC" in [ly.grain for ly in merge_observer_layers(PROFILE, 0.08, 0.02, "weak")]
    assert "MFcr" not in [ly.grain for ly in merge_observer_layers(PROFILE, 0.08, 0.02, "none")]
