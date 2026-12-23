"""Refrozen melt forms (tested 2026-12-23, off, not adopted): a melt form that has been dry and frozen for ``col_mf_refrozen_h`` hours in a row is rounded snow again."""

from __future__ import annotations

import numpy as np

from snowagent.lab.agents import column as colmod


def _col(n=3, cls="MF", new=True):
    c = colmod.Column.empty()
    for _ in range(n):
        c.append(0.05, 0.05 * 220.0, -5.0, cls, cls, new=new)
    return c


G = {"col_crust_water_frac": 0.1, "col_round_hours": 1000.0, "col_df_hours": 120.0, "col_pp_hours": 15.0}


def _hours(c, genes, n, T=-5.0, water=0.0):
    for _ in range(n):
        c.T = np.full(len(c), T)
        c.water = np.full(len(c), water)
        dry = c.water <= 1e-6
        c.wet_h = np.where(dry, 0.0, c.wet_h + 1.0)
        colmod.grain_changes(G | genes, c, dry, np.ones(len(c)))


def test_off_by_default():
    c = _col()
    _hours(c, {}, 500)
    assert c.cls == ["MF"] * 3


def test_refrozen_snow_is_rounded_after_the_wait():
    c = _col()
    _hours(c, {"col_mf_refrozen_h": 72.0}, 72)
    assert c.cls == ["MF"] * 3
    _hours(c, {"col_mf_refrozen_h": 72.0}, 1)
    assert c.cls == ["RG"] * 3


def test_an_overnight_freeze_or_wet_snow_stays_wet_grains():
    c = _col()
    g = {"col_mf_refrozen_h": 24.0}
    for _ in range(10):  # frozen nights, wet days
        _hours(c, g, 12)
        _hours(c, g, 12, T=0.0, water=0.5)
    assert c.cls == ["MF"] * 3
    _hours(c, g, 200, T=0.0, water=0.5)
    assert c.cls == ["MF"] * 3


def test_crusts_and_the_start_pits_snow_are_left_alone():
    c = _col(cls="MFcr")
    _hours(c, {"col_mf_refrozen_h": 0.0}, 100)
    assert c.cls == ["MFcr"] * 3
    p = _col(new=False)
    _hours(p, {"col_mf_refrozen_h": 0.0}, 100)
    assert p.cls == ["MF"] * 3
