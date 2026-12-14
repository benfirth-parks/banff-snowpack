"""ADR-225: Parker Ridge's snowfall and sensor-scale settings for SNOWPACK, so it gets the main model's inputs."""

from __future__ import annotations

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents.physics import EnginePhysics, engine_physics  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def test_defaults_leave_every_snowpack_genome_and_run_as_before():
    g = default_genome(AgentFamily.snowpack)
    assert g.genes["sp_precip_mult_park"] == 1.0 and g.genes["sp_sensor_scale_park"] == 1.0
    assert g.agent_id == "snowpack-cf1129b053"  # the plain SNOWPACK id of the earlier runs
    for site in ("BOW", "GOAT", "SIMP", "PARK"):
        assert engine_physics(g.genes, site) == EnginePhysics()


def test_parker_genes_change_only_parker_runs():
    base = default_genome(AgentFamily.snowpack)
    g = make_genome(AgentFamily.snowpack, dict(base.genes) | {"sp_precip_mult_park": 1.3,
                                                             "sp_sensor_scale_park": 1.3})
    assert g.agent_id != base.agent_id
    park = engine_physics(g.genes, "PARK")
    assert park.precip_mult == 1.3 and park.sensor_scale == 1.3 and park.key != "default"
    assert park.as_dict()["sensor_scale"] == "1.3" and "sensor_scale" not in EnginePhysics().as_dict()
    for site in ("BOW", "GOAT", "SIMP"):
        assert engine_physics(g.genes, site).is_default
