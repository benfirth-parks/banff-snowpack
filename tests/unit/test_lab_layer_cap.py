"""ADR-256 layer-count cap: the most alike touching pair is drawn as one until the profile has at most N layers.
Fixed genes, off by default, left out of the genome hash at their defaults."""

from __future__ import annotations

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents.column import merge_to_cap  # noqa: E402
from snowagent.lab.agents.snowpack import EngineLayer  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

NEW = {"col_layer_cap": 8.0, "col_layer_cap_pen": 99.0, "col_layer_cap_scope": "all"}


def L(top, bot, grain, hard):
    return EngineLayer(top_depth_m=top, bottom_depth_m=bot, grain=grain, hardness_index=hard, density_kg_m3=250.0)


PROFILE = [L(0.0, 0.01, "SH", 1.0), L(0.01, 0.10, "DF", 1.3), L(0.10, 0.30, "FC", 2.0), L(0.30, 0.50, "FC", 2.2),
           L(0.50, 0.52, "RG", 3.0), L(0.52, 0.80, "RG", 3.5), L(0.80, 1.00, "DH", 2.0)]


@pytest.mark.parametrize("family", [AgentFamily.process, AgentFamily.process_settle])
def test_defaults_are_off_and_keep_ids(family):
    g = default_genome(family)
    assert g.genes["col_layer_cap"] == 0.0
    legacy = make_genome(family, {k: v for k, v in g.genes.items() if k not in NEW})
    assert legacy.genome_hash == g.genome_hash
    assert make_genome(family, dict(g.genes) | NEW).genome_hash != g.genome_hash


def test_under_cap_unchanged():
    assert merge_to_cap(PROFILE, 7) == PROFILE


def test_thin_sliver_then_most_alike_pair():
    out = merge_to_cap(PROFILE, 6)
    assert [ly.grain for ly in out] == ["SH", "DF", "FC", "FC", "RG", "DH"]  # the 2 cm rounds sliver goes first
    assert out[4].top_depth_m == 0.50 and out[4].bottom_depth_m == 0.80
    out = merge_to_cap(PROFILE, 5)
    assert [ly.grain for ly in out] == ["SH", "DF", "FC", "RG", "DH"]  # then the two near-equal facet layers
    assert out[2].top_depth_m == 0.10 and out[2].bottom_depth_m == 0.50
    assert out[2].hardness_index == pytest.approx(2.1)


def test_thickness_kept_and_surface_hoar_never_joined():
    out = merge_to_cap(PROFILE, 2)
    assert out[0].grain == "SH" and out[-1].bottom_depth_m == 1.00
    assert sum(ly.bottom_depth_m - ly.top_depth_m for ly in out) == pytest.approx(1.00)


def test_class_penalty_keeps_classes_apart():
    out = merge_to_cap(PROFILE, 4, pen=99.0)
    assert [ly.grain for ly in out] == ["SH", "DF", "FC", "RG", "DH"]  # stops short of the cap
