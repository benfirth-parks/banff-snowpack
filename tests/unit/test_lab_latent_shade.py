"""ADR-538: evaporation in the surface balance, and tree shade at the Banff plots (both off by default; lab only)."""
from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pydantic")

from snowagent.lab.agents import column as cm  # noqa: E402
from snowagent.lab.agents.process import ProcessExt, genes_of  # noqa: E402
from snowagent.lab.genome import default_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

G = genes_of(default_genome(AgentFamily.process))


def _wx(rh: float = 0.4, days: int = 6) -> cm.Forcing:
    """One day of snowfall, then sunny afternoons a little above freezing."""
    n = 24 * days
    hod = np.arange(n) % 24
    noon = (hod >= 10) & (hod <= 16)
    sun, ta = np.where(noon, 500.0, 0.0), np.where(noon, 1.0, -8.0)
    ta[:24], sun[:24] = -8.0, 0.0
    return cm.Forcing(t=np.arange(n, dtype=float), ta=ta, rh=np.full(n, rh), vw=np.full(n, 2.0), sw=sun,
                      lw=np.full(n, 230.0), psum=np.where(np.arange(n) < 24, 2.0, 0.0),
                      measured=np.ones(n, bool), hs=None)


def _melt(g: dict, wx: cm.Forcing, plot: str = "BOW") -> float:
    *_, (_col, notes, _i) = cm.run_hours(wx, None, g, ProcessExt(g), plot, float(wx.t[-1]))
    return float(notes["melt_mm"])


def test_off_by_default():
    assert (G["col_latent_heat"], G["col_sw_shade"], G["col_shade_lw"]) == ("off", 1.0, "off")


def test_evaporation_cuts_melt_more_in_dry_air():
    on = G | {"col_latent_heat": "on"}
    base = _melt(G, _wx())
    assert base > 0.0
    assert _melt(on, _wx(0.2)) < _melt(on, _wx(0.6)) < base


def test_no_vapour_difference_gives_the_plain_balance():
    """Saturated air at the snow's own temperature: the extra term is zero there, so both balances agree."""
    q_in, h, cond = 0.97 * cm.SIGMA * 268.15**4, 5.0, 2.0
    e_ratio = 6.112 * np.exp(22.46 * -5 / (272.62 - 5)) / (6.112 * np.exp(17.62 * -5 / (243.12 - 5)))
    ts, melt = cm._surface_temperature_latent(q_in * cm.EPS_SNOW / 0.97, h, cond, -5.0, -5.0, float(e_ratio), -5.0)
    assert ts == pytest.approx(-5.0, abs=1e-6) and melt == 0.0


def test_shade_cuts_melt_at_the_banff_plots_only():
    shade = G | {"col_sw_shade": 0.5}
    assert _melt(shade, _wx()) < _melt(G, _wx())
    assert _melt(shade | {"col_shade_lw": "on"}, _wx()) > _melt(shade, _wx())
    assert _melt(shade, _wx(), "PARK") == _melt(G, _wx(), "PARK")
