"""ADR-605: spring rules on plot-station weather (brighter old snow, damped warm air, upper facets in a warm pack).
Fixed switches, off by default; lab only."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as cm  # noqa: E402
from snowagent.lab.agents import fastcol  # noqa: E402
from snowagent.lab.agents import process as pr  # noqa: E402
from snowagent.lab.genome import default_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

ON = {"proc_st_albedo_old": 0.84, "proc_st_turb_b": 5.0, "proc_st_warm_c": -3.0, "proc_st_facet_mult": 0.25,
      "proc_st_round_mult": 10.0}


def _genes(**over):
    return pr.genes_of(default_genome(AgentFamily.process)) | {"col_facet_persist": "on"} | over


def _wx(station, days: int = 40) -> cm.Forcing:
    """A snowy day every ten, sunny afternoons a little above freezing between."""
    n = 24 * days
    hod, day = np.arange(n) % 24, np.arange(n) // 24
    noon, snow = (hod >= 10) & (hod <= 16), day % 10 == 0
    ta = np.where(snow, -8.0, np.where(noon, 2.0, -7.0))
    return cm.Forcing(t=np.arange(n, dtype=float), ta=ta, rh=np.full(n, 0.6), vw=np.full(n, 1.5),
                      sw=np.where(noon & ~snow, 500.0, 0.0), lw=np.full(n, 235.0), psum=np.where(snow, 1.5, 0.0),
                      measured=np.ones(n, bool), hs=None, station=None if station is None else np.full(n, station))


def _run(g, wx):
    *_, (col, notes, _i) = cm.run_hours(wx, None, g, pr.ProcessExt(g), "BOW", float(wx.t[-1]))
    return col, dict(notes)


def test_off_by_default_and_only_on_station_hours():
    g = _genes()
    base = _run(g, _wx(True))
    assert not fastcol.same(base, _run(g, _wx(None)))
    on = g | ON
    assert not fastcol.same(base, _run(on, _wx(False))) and not fastcol.same(base, _run(on, _wx(None)))
    assert fastcol.same(base, _run(on, _wx(True)))


def test_bright_old_snow_and_damped_air_each_melt_less():
    g, wx = _genes(), _wx(True)
    base = _run(g, wx)[1]["melt_mm"]
    assert base > 0
    assert _run(g | {"proc_st_albedo_old": 0.84}, wx)[1]["melt_mm"] < base
    assert _run(g | {"proc_st_turb_b": 5.0}, wx)[1]["melt_mm"] < base


def _col(T: float, cls: str = "FC", n: int = 4) -> cm.Column:
    col = cm.Column.empty()
    for _ in range(n):
        col.append(0.05, 12.0, T, cls, cls, new=True)
    return col


def _hours(g, col, hours, station=True, top=None):
    ext = pr.ProcessExt(g)
    for _ in range(hours):
        ts = float(col.T[-1]) if top is None else top
        ext.metamorphism(g, col, ts, float(col.T[0]), cm.Hour(ta=-1.0, vw=1.0, rh=0.7, sw=0.0, lw=250.0, station=station))
    return col.cls


def test_warm_pack_rounds_upper_facets_only():
    g = _genes(proc_st_warm_c=-3.0, proc_st_round_mult=10.0)
    n = int(g["col_round_hours"])
    assert list(_hours(g, _col(-1.0), n)) == ["FC", "FC", "RG", "RG"]  # from the ground up
    assert set(_hours(g, _col(-6.0), n)) == {"FC"}  # cold pack
    assert set(_hours(g, _col(-1.0), n, station=False)) == {"FC"}  # reanalysis or forecast hour
    every = g | {"proc_st_warm_scope": "all"}
    assert list(_hours(every, _col(-1.0), n, station=False)) == ["FC", "FC", "RG", "RG"]


def test_warm_pack_slows_new_upper_facets():
    g = _genes(proc_st_warm_c=-3.0, proc_st_facet_mult=0.25)
    slow, usual = _col(-1.0, "RG"), _col(-1.0, "RG")
    _hours(g, slow, 60, top=-12.0)
    _hours(_genes(), usual, 60, top=-12.0)
    assert usual.fac[-1] > 0 and slow.fac[-1] == pytest.approx(0.25 * usual.fac[-1])
    assert slow.fac[0] == usual.fac[0]


def test_compiled_copy_agrees():
    if fastcol.library() is None:
        pytest.skip("no compiled copy on this computer")
    for over in ({}, ON, {**ON, "proc_st_round_mult": 0.0}, {**ON, "proc_st_warm_scope": "all"}):
        g = _genes(**over)
        for wx in (_wx(True), replace(_wx(True), station=np.arange(24 * 40) % 7 < 4)):
            e = pr.ProcessExt(g)
            fast = fastcol.run(cm.begin_run(wx, None, g, e, "BOW"), g, e, float(wx.t[-1]))
            assert fast is not None and not fastcol.same(_run(g, wx), fast)
