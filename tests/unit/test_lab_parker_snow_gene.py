"""Parker Ridge's own snowfall gene (ADR-172): before it, every plot outside Banff took Bow Summit's snowfall gene, so a
run training on Parker pits raised Bow's snowfall to add snow at Parker. The gene is an area gene: fixed unless a run
names it and trains on Parker, optional in genome files, and left out of the hash at its default."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def _carver():
    from snowagent.lab.schemas.genome import AgentGenome

    raw = json.loads((REPO / "config/site_main_model.json").read_text())["genome"]
    raw["genes"].pop("snow_mult_park", None)  # the gene at its default (the site's Carver has 1.3 since ADR-178)
    return AgentGenome.model_validate(raw)


def test_genomes_without_the_gene_keep_their_ids_and_take_the_default():
    from snowagent.lab.schemas.genome import AgentGenome

    raw = json.loads((REPO / "config/site_main_model.json").read_text())["genome"]
    raw["genes"].pop("snow_mult_park", None)  # the site's Carver Daniels, saved before the gene
    g = AgentGenome.model_validate(raw)
    with_gene = AgentGenome.model_validate(raw | {"genes": raw["genes"] | {"snow_mult_park": 1.0}})
    assert g.agent_id == with_gene.agent_id and g.genes["snow_mult_park"] == 1.0
    moved = g.model_copy(update={"genes": g.genes | {"snow_mult_park": 1.2}})
    assert AgentGenome.model_validate(moved.model_dump()).agent_id != g.agent_id


def test_parker_reads_its_own_gene_and_banff_plots_do_not():
    from snowagent.lab.agents import process
    from snowagent.lab.agents.column import plot_snow_mult

    g = process.genes_of(_carver())
    assert plot_snow_mult(g, "PARK") == 1.0  # its own (default), no longer Bow's 1.01
    assert plot_snow_mult(g, "BOW") == pytest.approx(g["snow_mult_bow"])
    g2 = process.genes_of(_carver().model_copy(update={"genes": _carver().genes | {"snow_mult_park": 1.25}}))
    assert plot_snow_mult(g2, "PARK") == 1.25 and plot_snow_mult(g2, "BOW") == plot_snow_mult(g, "BOW")
    assert plot_snow_mult({"col_precip_mult_bow": 1.1}, "PARK") == 1.1  # a family without the gene: Bow's, as before
    assert plot_snow_mult({"col_precip_mult_bow": 1.1}, "BALD") == 1.1


def test_the_gene_never_mutates_unless_a_run_names_it():
    import numpy as np

    from snowagent.lab.genome import mutate
    from snowagent.lab.schemas.genome import default_spec

    spec, g = default_spec(), _carver()
    rng = np.random.default_rng(0)
    assert all(mutate(g, 1.0, rng, spec).genes["snow_mult_park"] == 1.0 for _ in range(20))
    run = spec.trimmed_spec({g.family.value: ["snow_mult_park"]})
    kids = [mutate(g, 1.0, rng, run) for _ in range(5)]
    assert all(k.genes["snow_mult_park"] != 1.0 for k in kids)
    assert all(k.genes["snow_mult_bow"] == g.genes["snow_mult_bow"] for k in kids)


def test_naming_it_needs_training_on_parker():
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.training.loop import area_genes_off_area

    cfg = load_lab_config(REPO / "config/lab.yaml")
    lists = {"process": ["snow_mult_park", "col_dh_hours"]}
    assert area_genes_off_area(cfg, lists, None) == ["snow_mult_park"]
    assert area_genes_off_area(cfg, lists, "bald") == ["snow_mult_park"]
    assert area_genes_off_area(cfg, lists, "jasper") == []
    assert area_genes_off_area(cfg, None, None) == []


def test_timings_save_through_a_file_of_its_own(tmp_path, monkeypatch):
    """Two runs on one data root saved timings through the same temporary name; one run crashed (2026-11-30)."""
    from snowagent.lab.training import estimate

    f = tmp_path / "timings.json"
    seen = []
    real = Path.replace
    monkeypatch.setattr(Path, "replace", lambda self, dst: (seen.append(self.name), real(self, dst))[1])
    estimate.save_timings(estimate.Timings(), f)
    assert f.is_file() and seen and str(__import__("os").getpid()) in seen[0]
