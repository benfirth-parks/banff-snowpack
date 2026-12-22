"""Hour-by-hour faceting gradient (ADR-394): with ``proc_grad_hourly_frac`` above 0 the gradient that drives
faceting is partly the mean size of the hourly gradient, so a gradient that flips sign between day and night still
facets. The genes are fixed and off, so every saved process genome loads and predicts as before."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents.column import Hour  # noqa: E402
from snowagent.lab.agents.process import ProcessExt, genes_of  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

FH = {"proc_sw_kinetics": "off", "proc_sw_duration": "on", "proc_facet_excess_cap": 0.2, "col_facet_hours": 24.0,
      "proc_sw_surface": "off", "proc_sw_crust": "off", "proc_sw_wet": "off"}
NEW = ("proc_grad_hourly_frac", "proc_grad_hourly_avg_h")


def _genes(**kw):
    g = default_genome(AgentFamily.process)
    return genes_of(make_genome(AgentFamily.process, dict(g.genes) | FH | kw))


def _run(g, flip: bool, hours: int = 240):
    """Six 5 cm elements of rounded snow under 40 K/m; with ``flip`` the gradient changes sign every 12 hours."""
    c = colmod.Column.empty()
    for _ in range(6):
        c.append(0.05, 0.05 * 220.0, -6.0, "RG", "RG", hard0=2.0, rho0=220.0, new=False)
    ext = ProcessExt(g)
    ext.start(g, c, None)
    hr = Hour(ta=-15.0, vw=1.0, rh=80.0, sw=0.0, lw=200.0, p=0.0, rain=0.0, dz_new=0.0, ts=-15.0, since_snow=100.0)
    up = np.array([-2.0 * k for k in range(6)]) - 2.0  # colder on top, 40 K/m
    for h in range(hours):
        day = flip and (h // 12) % 2 == 1
        c.T[:] = up[::-1] if day else up
        ext.metamorphism(g, c, float(c.T[-1]) - 1.0, float(c.T[0]) + 1.0, hr)
    return c


def test_off_by_default_and_ids_unchanged():
    g = default_genome(AgentFamily.process)
    assert g.genes["proc_grad_hourly_frac"] == 0.0 and g.genes["proc_grad_hourly_avg_h"] == 24.0
    legacy = make_genome(AgentFamily.process, {k: v for k, v in g.genes.items() if k not in NEW})
    assert legacy.genome_hash == g.genome_hash
    assert not set(NEW) & set(default_genome(AgentFamily.column).genes)


def test_a_flipping_gradient_facets_only_with_the_hourly_share():
    off, on = _run(_genes(), flip=True), _run(_genes(proc_grad_hourly_frac=1.0), flip=True)
    assert off.fac[1:-1].max() < 0.2  # the day and night gradients cancel in the 24 h mean
    assert on.fac[1:-1].min() > 1.0  # their sizes do not
    now = _run(_genes(proc_grad_hourly_frac=1.0, proc_grad_hourly_avg_h=1.0), flip=True)
    assert now.fac[1:-1].min() > 1.0


def test_a_steady_gradient_is_unchanged():
    off, on = _run(_genes(), flip=False), _run(_genes(proc_grad_hourly_frac=1.0), flip=False)
    assert on.fac[1:-1] == pytest.approx(off.fac[1:-1], rel=0.1) and off.fac[1:-1].min() > 1.0
