"""Parker Ridge's canopy wind-shelter gene (ADR-238): the plot lies in the trees while its wind is from an open site,
so ``turb_wind_park`` scales the wind that drives the air-snow heat exchange at Parker only. Fixed area gene, left
out of the hash at 1."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]


def _main():
    from snowagent.lab.schemas.genome import AgentGenome

    return AgentGenome.model_validate(json.loads((REPO / "config/site_main_model.json").read_text())["genome"])


def test_default_keeps_the_id_and_moving_it_changes_the_id():
    from snowagent.lab.schemas.genome import AgentGenome

    g = _main()
    assert g.genes.get("turb_wind_park", 1.0) == 1.0
    same = AgentGenome.model_validate(g.model_dump() | {"genes": g.genes | {"turb_wind_park": 1.0}})
    assert same.agent_id == g.agent_id
    moved = AgentGenome.model_validate(g.model_dump() | {"genes": g.genes | {"turb_wind_park": 0.5}})
    assert moved.agent_id != g.agent_id


def test_only_parker_is_sheltered():
    from snowagent.lab.agents.column import plot_turb_wind

    g = {"turb_wind_park": 0.5}
    assert plot_turb_wind(g, "PARK") == 0.5
    assert all(plot_turb_wind(g, p) == 1.0 for p in ("BOW", "GOAT", "SIMP", "BALD"))
    assert plot_turb_wind({}, "PARK") == 1.0


def test_shelter_reduces_melt_in_a_warm_windy_spell():
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import process

    g = process.genes_of(_main())
    n = 24 * 6
    t = np.arange(n, dtype=float)
    hour = t % 24
    wx = cm.Forcing(t=t, ta=np.full(n, 4.0) + 5 * np.sin((hour - 9) / 24 * 2 * np.pi), rh=np.full(n, 0.5),
                    vw=np.full(n, 4.0), sw=np.clip(500 * np.sin((hour - 6) / 12 * np.pi), 0, None),
                    lw=np.full(n, 270.0), psum=np.zeros(n), measured=np.ones(n, bool), hs=None)

    class Ly:
        def __init__(self, top, bot, grain, hard):
            self.top_depth_m, self.bottom_depth_m, self.grain_primary, self.hardness = top, bot, grain, hard
            self.hardness_index, self.density_kg_m3 = None, None

    class Pit:
        t_rel_h = 0.0
        snow_depth_m = 1.0
        layers = [Ly(0.0, 0.3, "RG", "1F"), Ly(0.3, 1.0, "FC", "4F")]
        temperatures = []

    def melt(f, plot="PARK"):
        *_, (col, notes, _) = cm.run_hours(wx, Pit(), g | {"turb_wind_park": f}, None, plot, float(n))
        return notes["melt_mm"]

    assert melt(0.3) < melt(1.0)
    assert melt(0.3, "BOW") == melt(1.0, "BOW")
