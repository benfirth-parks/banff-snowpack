"""ADR-175/234: ERA5 temperature hours brought to the plot stations' level (process-family test switches)."""

import numpy as np
import pytest

from snowagent.lab.agents import era5_bias
from snowagent.lab.agents.column import Forcing


def _wx(ta=(-10.0, -10.0, -10.0, -10.0)):
    n = 4
    return Forcing(t=np.arange(n, dtype=float), ta=np.array(ta, dtype=float), rh=np.full(n, 0.8),
                   vw=np.full(n, 6.0), sw=np.zeros(n), lw=np.full(n, 200.0), psum=np.zeros(n),
                   measured=np.array([True, True, True, False]), hs=None, gauge=np.array([True, False, False, False]),
                   ta_era5=np.array([False, True, True, False]), month=np.array([12, 12, 1, 1]))


@pytest.fixture
def table(tmp_path, monkeypatch):
    f = tmp_path / "bias.yaml"
    f.write_text("plots:\n  p:\n    ta_month: {12: 5.0, 1: 4.0}\n"
                 "    ta_qmap:\n      12: {era5: [-30.0, -10.0, 0.0], station: [-24.0, -6.0, 0.5]}\n"
                 "      1: {era5: [-30.0, -10.0, 0.0], station: [-26.0, -8.0, 0.0]}\n")
    monkeypatch.setenv(era5_bias.ENV, str(f))
    era5_bias._load.cache_clear()
    return f


def test_off_leaves_forcing_alone(table):
    assert not era5_bias.active({})
    wx = _wx()
    assert np.array_equal(era5_bias.apply(wx, "p", {}).ta, wx.ta)


def test_month_warms_only_era5_hours(table):
    wx = _wx()
    m = era5_bias.apply(wx, "p", {"proc_sw_e5ta": "month"})
    assert m.ta.tolist() == [-10.0, -5.0, -6.0, -10.0]
    assert wx.ta.tolist() == [-10.0] * 4  # the cached forcing is never changed
    assert era5_bias.override_hash() is not None


def test_qmap_takes_the_gap_of_the_same_rank(table):
    wx = _wx((-10.0, -20.0, -5.0, -10.0))
    q = era5_bias.apply(wx, "p", {"proc_sw_e5ta": "qmap"})
    # Dec -20: halfway between -30 (+6) and -10 (+4) -> +5; Jan -5: halfway between -10 (+2) and 0 (0) -> +1
    assert q.ta.tolist() == pytest.approx([-10.0, -15.0, -4.0, -10.0])
    warm = era5_bias.apply(_wx((-10.0, 5.0, -40.0, -10.0)), "p", {"proc_sw_e5ta": "qmap"})
    assert warm.ta.tolist() == pytest.approx([-10.0, 5.5, -36.0, -10.0])  # ends: the end quantile's gap


def test_top_fades_the_correction_out_above_it(table):
    wx = _wx((-10.0, -20.0, -5.0, -10.0))
    q = era5_bias.apply(wx, "p", {"proc_sw_e5ta": "qmap", "proc_e5ta_top_c": -18.5, "proc_e5ta_frac": 0.5})
    # Dec -20 below the top: half of +5; Jan -5 above top + 3 K: untouched
    assert q.ta.tolist() == pytest.approx([-10.0, -17.5, -5.0, -10.0])
