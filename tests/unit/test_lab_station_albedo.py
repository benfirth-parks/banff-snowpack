"""ADR-495: old-snow albedo on station-weather hours (off by default; lab only)."""
from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pydantic")

from snowagent.lab.agents import column as cm  # noqa: E402
from snowagent.lab.agents.process import ProcessExt, genes_of  # noqa: E402
from snowagent.lab.genome import default_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def _wx(station: bool | None, days: int = 6) -> cm.Forcing:
    """One day of snowfall, then sunny afternoons a little above freezing."""
    n = 24 * days
    hod = np.arange(n) % 24
    sun = np.where((hod >= 10) & (hod <= 16), 500.0, 0.0)
    ta = np.where((hod >= 10) & (hod <= 16), 1.0, -8.0)
    psum = np.where(np.arange(n) < 24, 2.0, 0.0)
    ta[:24], sun[:24] = -8.0, 0.0
    return cm.Forcing(t=np.arange(n, dtype=float), ta=ta, rh=np.full(n, 0.6), vw=np.full(n, 2.0), sw=sun,
                      lw=np.full(n, 230.0), psum=psum, measured=np.ones(n, bool), hs=None,
                      station=None if station is None else np.full(n, station))


def _melt(g: dict, wx: cm.Forcing) -> float:
    *_, (_col, notes, _i) = cm.run_hours(wx, None, g, ProcessExt(g), "BOW", float(wx.t[-1]))
    return float(notes["melt_mm"])


def test_off_by_default_and_ids_unchanged():
    g = genes_of(default_genome(AgentFamily.process))
    assert g["col_station_albedo_old"] == 0.0 and g["col_station_albedo_mode"] == "always"
    assert _melt(g, _wx(True)) == _melt(g, _wx(False)) == _melt(g, _wx(None))


def test_brighter_old_snow_melts_less_on_station_hours_only():
    g = genes_of(default_genome(AgentFamily.process))
    on = g | {"col_station_albedo_old": 0.84}
    base = _melt(g, _wx(True))
    assert base > 0.0
    assert _melt(on, _wx(True)) < base
    assert _melt(on, _wx(False)) == base  # reanalysis hours untouched
    assert _melt(on, _wx(None)) == base  # a forcing without the flag (site, regional map) untouched


def test_dry_mode_gives_way_once_the_surface_melts():
    g = genes_of(default_genome(AgentFamily.process))
    always = _melt(g | {"col_station_albedo_old": 0.84}, _wx(True))
    dry = _melt(g | {"col_station_albedo_old": 0.84, "col_station_albedo_mode": "dry"}, _wx(True))
    assert always <= dry <= _melt(g, _wx(True))
