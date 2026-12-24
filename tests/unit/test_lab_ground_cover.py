"""ADR-645: heather, moss or grass under the first snow. Fixed switches, off by default; lab only."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as cm  # noqa: E402
from snowagent.lab.agents import fastcol  # noqa: E402
from snowagent.lab.agents import process as pr  # noqa: E402
from snowagent.lab.genome import default_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

COVER = {"proc_cover_m": 0.1, "proc_cover_facet": 5.0, "proc_cover_settle": 0.5, "proc_cover_r": 0.5,
         "proc_cover_dark": "on"}


def _genes(**over):
    return pr.genes_of(default_genome(AgentFamily.process)) | over


def _col(n: int, dz: float = 0.04, cls: str = "RG") -> cm.Column:
    col = cm.Column.empty(0)
    for _ in range(n):
        col.append(dz, dz * 200.0, -5.0, cls, cls, new=True)
    return col


def _wx(days: int = 40) -> cm.Forcing:
    n = 24 * days
    hod, day = np.arange(n) % 24, np.arange(n) // 24
    noon, snow = (hod >= 10) & (hod <= 16), day % 10 == 0
    return cm.Forcing(t=np.arange(n, dtype=float), ta=np.where(snow, -8.0, np.where(noon, 1.0, -12.0)),
                      rh=np.full(n, 0.6), vw=np.full(n, 1.5), sw=np.where(noon & ~snow, 300.0, 0.0),
                      lw=np.full(n, 225.0), psum=np.where(snow, 0.8, 0.0), measured=np.ones(n, bool), hs=None)


def _run(g: dict) -> tuple[cm.Column, dict]:
    wx = _wx()
    *_, (col, notes, _i) = cm.run_hours(wx, None, g, pr.ProcessExt(g), "BOW", float(wx.t[-1]))
    return col, notes


def test_off_by_default_the_other_settings_do_nothing():
    assert _genes()["proc_cover_m"] == 0.0 if "proc_cover_m" in _genes() else True
    assert fastcol.same(_run(_genes()), _run(_genes(**COVER | {"proc_cover_m": 0.0}))) == ""


def test_the_share_among_the_plants():
    assert cm.cover_share(_genes(**COVER), _col(4)) == pytest.approx([1.0, 1.0, 0.5, 0.0])


def test_only_snow_among_the_plants_settles_slower():
    a, b = _col(4), _col(4)
    cm._settle(_genes(), a)
    cm._settle(_genes(**COVER), b)
    lost_a, lost_b = 0.04 - a.dz, 0.04 - b.dz
    assert lost_b / lost_a == pytest.approx([0.5, 0.5, 0.75, 1.0], rel=1e-3)


def test_the_resistance_passes_the_same_heat_through_plants_and_snow():
    g, col = _genes(**COVER), _col(5)
    for _ in range(3000):
        base = cm._conduct(g, col, -10.0, 0.0)
    k = cm.element_conductivity(g, col)[0]
    assert (0.0 - base) / 0.5 == pytest.approx((base + 10.0) / (0.2 / k), rel=1e-4)
    assert cm._conduct(_genes(), _col(5), -10.0, -1.0) == -1.0


def test_plants_showing_through_thin_snow_darken_it():
    g = _genes(**COVER)
    assert cm.covered_albedo(g, _col(1, dz=0.05), 0.8) == pytest.approx(0.5)
    assert cm.covered_albedo(g, _col(3), 0.8) == 0.8


def test_snow_among_the_plants_facets_faster():
    a, _ = _run(_genes())
    b, _ = _run(_genes(proc_cover_m=0.1, proc_cover_facet=5.0))
    assert b.fac[0] + b.dhp[0] > a.fac[0] + a.dhp[0]


def test_the_compiled_copy_agrees():
    if fastcol.library() is None:
        pytest.skip("no C compiler")
    g, wx = _genes(**COVER), _wx()
    e = pr.ProcessExt(g)
    fast = fastcol.run(cm.begin_run(wx, None, g, e, "BOW"), g, e, float(wx.t[-1]))
    slow = _run(g)
    assert len(slow[0]) and fastcol.same(slow, fast) == ""
