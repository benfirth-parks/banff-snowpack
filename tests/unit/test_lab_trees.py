"""Snow caught by trees and shed later (ADR-650): off by default; it moves snow in time, and loses none unless asked."""

from __future__ import annotations

import math

import numpy as np
import pytest

from snowagent.lab.agents import column as cm
from snowagent.lab.agents import fastcol
from snowagent.lab.agents import process as pr
from snowagent.lab.genome import default_genome


def _wx(ta: float = -8.0, hs: np.ndarray | None = None, hours: int = 600) -> cm.Forcing:
    """40 mm of snow in the first 20 hours, then dry."""
    t = np.arange(1, hours + 1) - float(hours)
    psum = np.where(np.arange(hours) < 20, 2.0, 0.0)
    temp = np.where(np.arange(hours) < 20, -8.0, ta)
    return cm.Forcing(t=t, ta=temp, rh=np.full(hours, 0.6), vw=np.full(hours, 2.0), sw=np.zeros(hours),
                      lw=np.full(hours, 230.0), psum=psum, measured=np.ones(hours, dtype=bool), hs=hs,
                      gauge=np.zeros(hours, dtype=bool))


def _run(wx: cm.Forcing, plot: str = "PARK", **genes) -> tuple[list[float], dict]:
    """The snow's water after every hour, and the run's notes."""
    g = pr.genes_of(default_genome("process")) | genes
    mass: list[float] = []
    for col, _notes, i in cm.run_hours(wx, None, g, pr.ProcessExt(g), plot, 0.0):
        if i >= 0:
            mass.append(float((col.ice + col.water).sum()))
    return mass, dict(_notes)


def test_off_by_default_and_only_at_parker_unless_asked():
    base = _run(_wx())
    assert _run(_wx(), proc_tree_cap_mm=40.0, proc_tree_drop_kg_m3=300.0) == base
    bow = _run(_wx(), "BOW")
    assert _run(_wx(), "BOW", proc_tree_share=1.0) == bow
    assert _run(_wx(), "BOW", proc_tree_share=1.0, proc_tree_where="all") != bow


def test_caught_snow_lands_later_and_none_is_lost():
    base, trees = np.array(_run(_wx())[0]), np.array(_run(_wx(), proc_tree_share=1.0)[0])
    held = base - trees
    assert 8.0 < held[19] <= 13.0  # nearly full after a 40 mm storm, never over the capacity
    assert (held > -0.1).all()
    assert abs(held[-1]) <= cm.TREE_LUMP_MM + 0.1  # all but the last lump has come down
    assert np.array(_run(_wx(), proc_tree_share=1.0, proc_tree_loss=0.3)[0])[-1] < trees[-1] - 2.0


def test_trees_shed_faster_and_mostly_drip_in_a_thaw():
    def left(ta: float) -> tuple[float, float]:
        trees, rain = cm.TreeSnow({"proc_tree_share": 1.0}), 0.0
        trees.step(30.0, 1.0, 100.0, -8.0, 0.0)
        for _ in range(12):
            p, sf, _rho = trees.step(0.0, 1.0, 100.0, ta, 1.0)
            rain += p * (1.0 - sf)
        return trees.held, rain

    assert left(3.0)[0] < left(-8.0)[0]
    assert left(3.0)[1] > 0.0 and left(-8.0)[1] == 0.0


def test_clumps_are_denser_and_the_water_adds_up():
    trees, fell, landed = cm.TreeSnow({"proc_tree_share": 0.5}), 0.0, 0.0
    for h in range(300):
        p = 2.0 if h < 10 else 0.0
        out, sf, rho = trees.step(p, 1.0, 80.0, -5.0, 2.0)
        fell, landed = fell + p, landed + out
        assert 80.0 - 1e-9 <= rho <= 200.0 + 1e-9 and 0.0 <= sf <= 1.0
    assert landed + 0.5 * trees.held == pytest.approx(fell)


def test_hours_with_a_depth_sensor_are_left_alone():
    wx = _wx(hs=np.minimum(np.arange(600) * 0.02, 0.4))
    assert _run(wx, proc_tree_share=1.0) == _run(wx)


@pytest.mark.skipif(fastcol.library() is None, reason="no C compiler here")
def test_the_compiled_loop_gives_the_same_run():
    assert fastcol.reference_sha() == fastcol.REFERENCE_SHA
    g = pr.genes_of(default_genome("process")) | {"proc_tree_share": 0.5}
    wx = _wx(1.0)
    *_, (col, notes, _i) = cm.run_hours(wx, None, g, pr.ProcessExt(g), "PARK", 0.0)
    ext = pr.ProcessExt(g)
    fast = fastcol.run(cm.begin_run(wx, None, g, ext, "PARK"), g, ext, 0.0)
    assert fast is not None and not fastcol.same((col, notes), fast)
    assert math.isfinite(col.hs)
