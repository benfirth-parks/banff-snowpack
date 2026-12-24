"""ADR-441: thin-layer joining and the layer cap, acting only late in the winter and/or in deep snow. Fixed genes,
at their defaults left out of the genome hash and inactive."""

from __future__ import annotations

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents.column import late_merge_on, merge_to_cap  # noqa: E402
from snowagent.lab.agents.snowpack import EngineLayer  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

NEW = {"col_late_merge_doy": 91.0, "col_late_merge_hs_m": 1.5, "col_late_merge_join": "both",
       "col_late_merge_thin_m": 0.03, "col_late_merge_cap": 10.0, "col_late_merge_scope": "all"}


def L(top, bot, grain, hard):
    return EngineLayer(top_depth_m=top, bottom_depth_m=bot, grain=grain, hardness_index=hard, density_kg_m3=250.0)


PROFILE = [L(0.0, 0.10, "DF", 1.3), L(0.10, 0.11, "SH", 1.0), L(0.11, 0.40, "RG", 2.5), L(0.40, 0.48, "RG", 3.2),
           L(0.48, 0.60, "FC", 3.0), L(0.60, 0.80, "DH", 3.0)]


@pytest.mark.parametrize("family", [AgentFamily.process, AgentFamily.process_settle])
def test_defaults_are_off_and_keep_ids(family):
    g = default_genome(family)
    assert g.genes["col_late_merge_doy"] == 0.0 and g.genes["col_late_merge_hs_m"] == 0.0
    assert not late_merge_on(g.genes, 3.0, 100.0)
    legacy = make_genome(family, {k: v for k, v in g.genes.items() if k not in NEW})
    assert legacy.genome_hash == g.genome_hash  # genomes saved before ADR-441 keep their ids
    assert make_genome(family, dict(g.genes) | NEW).genome_hash != g.genome_hash


def test_gate_by_date_depth_either_and_both():
    late = {"col_late_merge_doy": 91.0}
    assert late_merge_on(late, 0.5, 91.0) and late_merge_on(late, 0.5, 150.0)
    assert not late_merge_on(late, 3.0, 90.0) and not late_merge_on(late, 3.0, 300.0)  # before April; next autumn
    assert not late_merge_on(late, 3.0, None)  # day unknown: the date test fails
    deep = {"col_late_merge_hs_m": 1.5}
    assert late_merge_on(deep, 1.5, 20.0) and late_merge_on(deep, 2.0, None) and not late_merge_on(deep, 1.49, 100.0)
    either = late | deep
    assert late_merge_on(either, 0.5, 100.0) and late_merge_on(either, 2.0, 20.0) and not late_merge_on(either, 1.0, 20.0)
    both = either | {"col_late_merge_join": "both"}
    assert late_merge_on(both, 2.0, 100.0) and not late_merge_on(both, 0.5, 100.0) and not late_merge_on(both, 2.0, 20.0)


def test_cap_joins_the_most_alike_pair_and_keeps_surface_hoar():
    out = merge_to_cap(PROFILE, 5)
    assert [ly.grain for ly in out] == ["DF", "SH", "RG", "FC", "DH"]  # the two rounded layers are most alike
    assert out[2].top_depth_m == 0.11 and out[2].bottom_depth_m == 0.48
    assert sum(ly.bottom_depth_m - ly.top_depth_m for ly in out) == pytest.approx(0.80)
    out = merge_to_cap(PROFILE, 2)
    assert [ly.grain for ly in out] == ["DF", "SH", "RG"]  # surface hoar is never joined, so the cap stops early
    assert merge_to_cap(PROFILE, 6) == PROFILE


def test_kept_to_banff():
    g = {"col_late_merge_hs_m": 1.5, "col_late_merge_where": "banff"}
    assert late_merge_on(g, 2.0, None, "BOW") and not late_merge_on(g, 2.0, None, "PARK")
    assert late_merge_on(g | {"col_late_merge_where": "all"}, 2.0, None, "PARK")
