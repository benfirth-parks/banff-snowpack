"""ADR-199 output rules for runs without a start pit: thin layers drawn into a neighbour, and the faceted base drawn as
one layer. Both are fixed genes, at their defaults left out of the genome hash and inactive."""

from __future__ import annotations

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents.column import merge_basal_facets, merge_thin_layers  # noqa: E402
from snowagent.lab.agents.snowpack import EngineLayer  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

NEW = {"col_thin_merge_m": 0.03, "col_thin_merge_frac": 0.5, "col_thin_merge_keep": "crust", "col_thin_merge_scope": "all",
       "col_base_merge_frac": 0.2}


def L(top, bot, grain, hard):
    return EngineLayer(top_depth_m=top, bottom_depth_m=bot, grain=grain, hardness_index=hard, density_kg_m3=250.0)


PROFILE = [L(0.0, 0.10, "DF", 1.3), L(0.10, 0.11, "MFcr", 4.0), L(0.11, 0.40, "FC", 2.5), L(0.40, 0.42, "DH", 3.0),
           L(0.42, 0.50, "FC", 3.0)]


@pytest.mark.parametrize("family", [AgentFamily.process, AgentFamily.process_settle])
def test_defaults_are_off_and_keep_ids(family):
    g = default_genome(family)
    assert g.genes["col_thin_merge_m"] == 0.0 and g.genes["col_base_merge_frac"] == 0.0
    legacy = make_genome(family, {k: v for k, v in g.genes.items() if k not in NEW})
    assert legacy.genome_hash == g.genome_hash  # genomes saved before ADR-199 keep their ids
    assert make_genome(family, dict(g.genes) | NEW).genome_hash != g.genome_hash


def test_thin_layers_join_a_neighbour():
    out = merge_thin_layers(PROFILE, 0.03)
    assert [ly.grain for ly in out] == ["DF", "FC", "FC"]
    assert out[1].top_depth_m == 0.10 and out[1].bottom_depth_m == 0.40 and out[1].hardness_index == 2.5
    assert out[-1].bottom_depth_m == 0.50  # thickness is kept: nothing is lost from the column
    assert sum(ly.bottom_depth_m - ly.top_depth_m for ly in out) == pytest.approx(0.50)


def test_thin_crusts_can_stay():
    out = merge_thin_layers(PROFILE, 0.03, keep_crust=True)
    assert [ly.grain for ly in out] == ["DF", "MFcr", "FC", "FC"]


def test_off_and_thick_layers_unchanged():
    assert merge_thin_layers(PROFILE, 0.005) == PROFILE


def test_basal_facets_join():
    out = merge_basal_facets(PROFILE, 0.50, 0.2)  # lowest 10 cm: DH 2 cm and FC 8 cm
    assert [ly.grain for ly in out] == ["DF", "MFcr", "FC", "FC"]
    assert out[-1].top_depth_m == 0.40 and out[-1].bottom_depth_m == 0.50
    assert merge_basal_facets(PROFILE, 0.50, 0.0) == PROFILE


def test_basal_facets_gentler_options():
    # ADR-219: depth hoar is never drawn into facets with same_class, and only thin layers join with max_m
    assert merge_basal_facets(PROFILE, 0.50, 0.2, same_class=True) == PROFILE
    assert [ly.grain for ly in merge_basal_facets(PROFILE, 0.50, 0.2, max_m=0.03)] == ["DF", "MFcr", "FC", "FC"]
    assert merge_basal_facets(PROFILE, 0.50, 0.2, max_m=0.015) == PROFILE


def test_thin_layers_only_low_down():
    out = merge_thin_layers(PROFILE, 0.03, below_m=0.25)  # the crust at 10 cm stays, the depth hoar at 41 cm goes
    assert [ly.grain for ly in out] == ["DF", "MFcr", "FC", "FC"]
