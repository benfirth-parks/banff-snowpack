"""ADR-175: ERA5 hours brought to the plot stations' level (process-family test switches)."""

import numpy as np
import pytest

from snowagent.lab.agents import era5_bias
from snowagent.lab.agents.column import Forcing


def _wx():
    n = 4
    return Forcing(t=np.arange(n, dtype=float), ta=np.full(n, -10.0), rh=np.full(n, 0.8), vw=np.full(n, 6.0),
                   sw=np.zeros(n), lw=np.full(n, 200.0), psum=np.array([0.0, 1.3, 0.0, 1.0]),
                   measured=np.array([True, True, True, False]), hs=None, gauge=np.array([True, False, False, False]),
                   ta_era5=np.array([False, True, True, False]), psum_era5=np.array([False, True, True, False]),
                   month=np.array([12, 12, 1, 1]), vw_station=np.array([True, False, False, False]))


@pytest.fixture
def table(tmp_path, monkeypatch):
    f = tmp_path / "bias.yaml"
    f.write_text("plots:\n  p:\n    ta_month: {12: 5.0, 1: 4.0}\n    ta_wet: {12: 2.0, 1: 1.0}\n"
                 "    ta_dry: {12: 6.0, 1: 5.0}\n    psum_ratio: 1.95\n    wind_ratio: 0.25\n")
    monkeypatch.setenv(era5_bias.ENV, str(f))
    return f


def test_off_leaves_forcing_alone(table):
    assert not era5_bias.active({})
    wx = _wx()
    assert era5_bias.apply(wx, "p", {}, 1.3) is wx or np.array_equal(era5_bias.apply(wx, "p", {}, 1.3).ta, wx.ta)


def test_month_and_wetdry_warm_only_era5_hours(table):
    wx = _wx()
    m = era5_bias.apply(wx, "p", {"proc_sw_e5ta": "month"}, 1.3)
    assert m.ta.tolist() == [-10.0, -5.0, -6.0, -10.0]
    wd = era5_bias.apply(wx, "p", {"proc_sw_e5ta": "wetdry", "proc_e5ta_frac": 0.5}, 1.3)
    assert wd.ta.tolist() == [-10.0, -9.0, -7.5, -10.0]  # hour 1 wet (1.3 / 1.3 = 1 mm), hour 2 dry
    assert wx.ta.tolist() == [-10.0] * 4  # the cached forcing is never changed


def test_snowfall_and_wind_levels(table):
    wx = _wx()
    p = era5_bias.apply(wx, "p", {"proc_sw_e5ps": "on"}, 1.3)
    assert p.psum.tolist() == pytest.approx([0.0, 1.95, 0.0, 1.0])
    d = era5_bias.apply(wx, "p", {"proc_sw_wlevel": "down"}, 1.3)
    assert d.vw.tolist() == [1.5, 6.0, 6.0, 6.0]
    u = era5_bias.apply(wx, "p", {"proc_sw_wlevel": "up"}, 1.3)
    assert u.vw.tolist() == [6.0, 24.0, 24.0, 6.0]  # GFS hour (not measured) untouched
    assert era5_bias.override_hash() is not None


def test_night_mode_uses_the_night_offset(table):
    table.write_text(table.read_text().replace("    psum_ratio", "    ta_night: {12: 1.0, 1: 3.0}\n    psum_ratio"))
    era5_bias._load.cache_clear()
    n = era5_bias.apply(_wx(), "p", {"proc_sw_e5ta": "night"}, 1.3)
    assert n.ta.tolist() == [-10.0, -9.0, -7.0, -10.0]


def test_process_heat_family_and_freeable_genes_keep_one_id():
    from snowagent.lab.agents import make_agent
    from snowagent.lab.agents.process import ProcessAgent
    from snowagent.lab.genome import default_genome
    from snowagent.lab.schemas.genome import AgentFamily, AgentGenome, default_spec

    heat, settle = default_genome(AgentFamily.process_heat), default_genome(AgentFamily.process_settle)
    assert {"col_turb_base", "col_lw_offset_wm2"} <= set(heat.genes) - set(settle.genes)
    assert isinstance(make_agent(heat), ProcessAgent)
    spec = default_spec()
    run = spec.trimmed_spec({"process_heat": ["proc_cg_warm_h", "proc_e5ta_frac"]})
    assert not run.family_genes(AgentFamily.process_heat)["proc_cg_warm_h"][1].fixed
    d = heat.model_dump(mode="json")
    a = AgentGenome.model_validate(d, context={"spec": spec})
    b = AgentGenome.model_validate(d, context={"spec": run})
    assert a.genome_hash == b.genome_hash
