"""Parker Ridge's canopy shade gene (ADR-229): the plot lies in the trees while its incoming shortwave is open-sky, so
``sw_scale_park`` scales the shortwave the column sees at Parker only. Fixed area gene, left out of the hash at 1."""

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
    assert g.genes.get("sw_scale_park", 1.0) == 1.0
    with_gene = AgentGenome.model_validate(g.model_dump() | {"genes": g.genes | {"sw_scale_park": 1.0}})
    assert with_gene.agent_id == g.agent_id
    moved = AgentGenome.model_validate(g.model_dump() | {"genes": g.genes | {"sw_scale_park": 0.6}})
    assert moved.agent_id != g.agent_id


def test_only_parker_is_shaded():
    from snowagent.lab.agents.column import plot_sw_scale

    g = {"sw_scale_park": 0.6}
    assert plot_sw_scale(g, "PARK") == 0.6
    assert all(plot_sw_scale(g, p) == 1.0 for p in ("BOW", "GOAT", "SIMP", "BALD"))
    assert plot_sw_scale({}, "PARK") == 1.0


def test_shade_reduces_melt_in_a_sunny_warm_spell():
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import process

    g = process.genes_of(_main())
    n = 24 * 6
    t = np.arange(n, dtype=float)
    hour = t % 24
    sw = np.clip(700 * np.sin((hour - 6) / 12 * np.pi), 0, None)
    wx = cm.Forcing(t=t, ta=np.full(n, 2.0) + 6 * np.sin((hour - 9) / 24 * 2 * np.pi), rh=np.full(n, 0.4),
                    vw=np.full(n, 1.0), sw=sw, lw=np.full(n, 260.0), psum=np.zeros(n), measured=np.ones(n, bool),
                    hs=None)

    class Ly:
        def __init__(self, top, bot, grain, hard):
            self.top_depth_m, self.bottom_depth_m, self.grain_primary, self.hardness = top, bot, grain, hard
            self.hardness_index, self.density_kg_m3 = None, None

    class Pit:
        t_rel_h = 0.0
        snow_depth_m = 1.0
        layers = [Ly(0.0, 0.3, "RG", "1F"), Ly(0.3, 1.0, "FC", "4F")]
        temperatures = []

    def melt(f):
        *_, (col, notes, _) = cm.run_hours(wx, Pit(), g | {"sw_scale_park": f}, None, "PARK", float(n))
        return notes["melt_mm"]

    assert melt(0.5) < melt(1.0)


def test_crust_barrier_keeps_water_above_a_frozen_crust():
    from snowagent.lab.agents import column as cm

    col = cm.Column.empty()
    for cls_ in ("FC", "FC", "MFcr", "RG"):  # bottom first; the crust is the third element
        col.append(0.05, 0.05 * 300.0, -5.0, cls_, cls_)
    col.T[-1] = 0.0
    g = {"col_water_hold_frac": 0.05}
    off = col.__class__(**{k: (v.copy() if hasattr(v, "copy") else v) for k, v in vars(col).items()})
    cm._percolate(g | {"col_crust_barrier": "on"}, col, 5.0)
    assert col.water[0] == 0.0 and col.water[1] == 0.0 and col.water[-1] > 0.0
    cm._percolate(g, off, 5.0)
    assert off.frz[:2].sum() > 0.0 or off.water[:2].sum() > 0.0  # without the barrier water reaches the facets


def test_crust_barrier_pass_cap_and_drain_soften_the_stop():
    from snowagent.lab.agents import column as cm

    def make():
        col = cm.Column.empty()
        for cls_ in ("FC", "FC", "MFcr", "RG"):
            col.append(0.05, 0.05 * 300.0, -5.0, cls_, cls_)
        col.T[-1] = 0.0
        return col

    g = {"col_water_hold_frac": 0.05, "col_crust_barrier": "on"}
    full = make()
    cm._percolate(g, full, 5.0)
    for extra in ({"col_crust_pass_frac": 0.5}, {"col_crust_pond_mult": 2.0}):
        col = make()
        cm._percolate(g | extra, col, 5.0)
        assert col.water[-1] < full.water[-1]
        assert col.frz[:3].sum() > full.frz[:3].sum()  # water got past the top layer into the crust or below
    col = make()
    cm._percolate(g | {"col_crust_drain_frac": 0.5}, col, 5.0)
    assert col.water[-1] < full.water[-1] and col.frz[:3].sum() == full.frz[:3].sum()  # runs off, nothing below
    col = make()
    cm._percolate(g | {"col_crust_cold_c": -6.0}, col, 5.0)  # crust not cold enough: no stop
    assert col.water[-1] < full.water[-1]
