"""ADR-345: the column run can be stepped and copied; the weather particle filter's versions, resampling."""

from __future__ import annotations

import numpy as np

from snowagent.lab.agents import column as cm
from snowagent.lab.agents import weather_pf as wpf
from snowagent.lab.agents.process import ProcessExt, genes_of
from snowagent.lab.genome import default_genome
from snowagent.lab.schemas.genome import AgentFamily


def _g() -> dict:
    return genes_of(default_genome(AgentFamily.process_settle))


def _wx(hours: int = 120) -> cm.Forcing:
    t = np.arange(hours, dtype=float) - hours + 24
    n = len(t)
    ta = -6.0 + 4.0 * np.sin(2 * np.pi * t / 24.0)
    psum = np.where((t > -80) & (t < -60), 1.0, 0.0)
    sw = np.clip(400 * np.sin(2 * np.pi * t / 24), 0, None)
    return cm.Forcing(t=t, ta=ta, rh=np.full(n, 0.8), vw=np.full(n, 2.0), sw=sw, lw=np.full(n, 230.0), psum=psum,
                      measured=np.ones(n, dtype=bool), hs=None, dw=np.zeros(n))


def test_a_stepped_and_cloned_run_matches_the_plain_run():
    g = _g()
    wx = _wx()
    *_, (col, _n, _i) = cm.run_hours(wx, None, g, ProcessExt(g), "GOAT", 0.0)
    run = cm.ColumnRun(wx, None, g, ProcessExt(g), "GOAT", 0.0)
    for i in range(0, 50):
        run.step(i)
    twin = run.clone()
    for i in range(50, len(wx.t)):
        if wx.t[i] > 0.0:
            break
        twin.step(i)
    assert len(twin.col) == len(col) and np.allclose(twin.col.dz, col.dz) and twin.col.cls == col.cls
    assert run.notes["hours"] == 50  # the original is untouched by its copy's later hours


def test_versions_change_only_hours_up_to_the_last_sensor_reading():
    g = _g() | {"pf_sd_t": 2.0, "pf_sd_p": 0.5}
    wx = _wx()
    v = wpf.perturbed(wx, g, np.random.default_rng(1), 80, keep_sensor=False)
    assert not np.allclose(v.ta[:81], wx.ta[:81])
    assert np.allclose(v.ta[81:], wx.ta[81:]) and np.allclose(v.psum[81:], wx.psum[81:])
    assert v.hs is None


def test_filter_is_off_by_default():
    assert not wpf.is_on(_g())
    assert wpf.is_on(_g() | {"pf_mode": "precip", "pf_n": 8})


def test_systematic_resampling_keeps_heavy_versions():
    idx = wpf._systematic(np.array([0.0, 0.9, 0.1, 0.0]), np.random.default_rng(0))
    assert set(idx) <= {1, 2} and (idx == 1).sum() >= 3
