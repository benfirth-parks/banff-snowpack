"""Tak Falls' own snowfall and sensor-scale genes (ADR-382): a run training on Tak pits moves these, never Bow Summit's."""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _main():
    from snowagent.lab.schemas.genome import AgentGenome

    return AgentGenome.model_validate(json.loads((REPO / "config/site_main_model.json").read_text())["genome"])


def test_genes_at_default_keep_genome_ids():
    from snowagent.lab.schemas.genome import AgentGenome

    g = _main()
    d = g.model_dump()
    d["genes"] = {k: v for k, v in d["genes"].items() if not k.endswith("_tak")}
    assert AgentGenome.model_validate(d).genome_hash == g.genome_hash


def test_tak_reads_its_own_genes_and_other_plots_do_not():
    from snowagent.lab.agents import process
    from snowagent.lab.agents.column import plot_sensor_scale, plot_snow_mult

    g0 = process.genes_of(_main())
    g = process.genes_of(_main().model_copy(update={"genes": _main().genes | {"snow_mult_tak": 1.4,
                                                                            "sensor_scale_tak": 1.2}}))
    assert plot_snow_mult(g, "TAK") == 1.4 and plot_sensor_scale(g, "TAK") == 1.2
    for p in ("BOW", "GOAT", "SIMP", "PARK"):
        assert plot_snow_mult(g, p) == plot_snow_mult(g0, p) and plot_sensor_scale(g, p) == plot_sensor_scale(g0, p)
