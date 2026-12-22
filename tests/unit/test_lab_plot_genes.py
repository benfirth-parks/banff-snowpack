"""Per-plot versions of the key process genes (ADR-277): ``<gene>__<plot>`` multiplies (numbers) or replaces
(choices) the shared gene at one plot only; at their defaults every plot shares, so older genomes keep their ids."""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _main():
    from snowagent.lab.schemas.genome import AgentGenome

    return AgentGenome.model_validate(json.loads((REPO / "config/site_main_model.json").read_text())["genome"])


def test_main_model_keeps_its_id_and_every_plot_shares():
    from snowagent.lab.agents import process

    g0 = _main()
    raw = g0.model_dump(mode="json")
    raw["genes"] = {k: v for k, v in raw["genes"].items() if "__" not in k}
    from snowagent.lab.schemas.genome import AgentGenome

    assert AgentGenome.model_validate(raw).genome_hash == g0.genome_hash
    g = process.genes_of(g0)
    for plot in ("BOW", "GOAT", "SIMP", "PARK", "BALD"):
        at = process.plot_genes(g, plot)
        assert {k: at[k] for k in g if "__" not in k} == {k: g[k] for k in g if "__" not in k}


def test_plot_gene_changes_only_its_plot_and_stays_in_bounds():
    from snowagent.lab.agents import process
    from snowagent.lab.genome import make_genome
    from snowagent.lab.schemas.genome import default_spec

    g0 = _main()
    genes = dict(g0.genes) | {"proc_sw_surface__goat": "on", "col_dh_hours__park": 2.0,
                              "col_destructive_mult__bow": 0.5}
    g1 = make_genome(g0.family, genes, default_spec())
    assert g1.genome_hash != g0.genome_hash
    g = process.genes_of(g1)
    hi = default_spec().family_genes(g0.family)["col_dh_hours"][1].max
    assert process.plot_genes(g, "GOAT")["proc_sw_surface"] == "on"
    assert process.plot_genes(g, "BOW")["proc_sw_surface"] == g["proc_sw_surface"]
    assert process.plot_genes(g, "PARK")["col_dh_hours"] == min(g["col_dh_hours"] * 2.0, hi)
    assert process.plot_genes(g, "SIMP")["col_dh_hours"] == g["col_dh_hours"]
    assert process.plot_genes(g, "BOW")["col_destructive_mult"] == g["col_destructive_mult"] * 0.5


def test_banff_plot_genes_are_free_when_named_parker_ones_need_jasper():
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.training.loop import area_genes_off_area

    cfg = load_lab_config(REPO / "config/lab.yaml")
    lists = {"process_settle": ["col_dh_hours__goat", "col_dh_hours__park"]}
    assert area_genes_off_area(cfg, lists, None) == ["col_dh_hours__park"]
    assert area_genes_off_area(cfg, lists, "jasper") == []
