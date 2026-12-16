"""ADR-233 experiment genes (all fixed and off by default): stable-layer damping of turbulent heat, SNOWPACK-style
water holding, slower melt forms for wet facets, Douville albedo. At their defaults the column model is unchanged."""

from __future__ import annotations

import math

import numpy as np
import pytest

from snowagent.lab.agents import column as cm
from snowagent.lab.agents.process import genes_of
from snowagent.lab.genome import default_genome
from snowagent.lab.schemas.genome import AgentFamily

NEW = ("col_turb_stable_b", "col_albedo_scheme", "col_albedo_dry_decay_day", "col_albedo_wet_min", "col_hold_scheme",
       "col_hold_mult", "col_wet_mf_h", "col_wet_mf_fc_mult")


def _genes():
    return genes_of(default_genome(AgentFamily.process_settle))  # with the fixed column blocks


def test_new_genes_are_fixed_and_off_in_the_default_genome():
    g = _genes()
    assert all(k in g for k in NEW)
    assert g["col_turb_stable_b"] == 0.0 and g["col_albedo_scheme"] == "age" and g["col_hold_scheme"] == "fixed"
    assert g["col_hold_mult"] == 1.0 and g["col_wet_mf_h"] == cm.WET_MF_H and g["col_wet_mf_fc_mult"] == 1.0


def test_stable_factor_damps_only_warm_air_over_snow():
    assert cm.stable_factor(-5.0, -2.0, 1.0, 15.0) == 1.0  # air colder than the surface: unstable, no damping
    f_calm = cm.stable_factor(6.0, 0.0, 0.6, 15.0)
    f_windy = cm.stable_factor(6.0, 0.0, 6.0, 15.0)
    assert 0.0 < f_calm < f_windy < 1.0
    g = _genes() | {"col_turb_base": 2.0, "col_turb_wind": 2.5, "col_lw_offset_wm2": 0.0, "col_conductivity_mult": 1.0}
    col = cm.Column.empty()
    col.append(0.05, 15.0, 0.0, "RG", "RG")
    _ts0, q0 = cm._surface_temperature(g, col, 8.0, 0.6, 400.0, 280.0, 0.8)
    _ts1, q1 = cm._surface_temperature(g | {"col_turb_stable_b": 15.0}, col, 8.0, 0.6, 400.0, 280.0, 0.8)
    assert q0 > q1 > 0.0  # less melt energy from warm calm air


def test_residual_water_follows_coleou_lesaffre():
    dz = 0.1
    light, dense = cm.residual_water(30.0, dz), cm.residual_water(45.0, dz)  # 300 and 450 kg m-3
    ti = 30.0 / dz / cm.RHO_ICE
    assert light == pytest.approx((0.0264 + 0.0099 * (1 - ti) / ti) * dz * 1000.0)
    assert light / 30.0 > dense / 45.0  # light snow holds a larger share of its mass
    assert light / 30.0 > 0.08  # more than the fixed default share at 300 kg m-3


def test_hold_scheme_and_multiplier_keep_water_higher_up():
    def wet_depth(extra):
        g = _genes() | extra
        col = cm.Column.empty()
        for _ in range(20):
            col.append(0.05, 15.0, 0.0, "FC", "FC")
        cm._percolate(g, col, 10.0)
        return int(np.sum(col.water > 1e-6))
    base = wet_depth({})
    assert wet_depth({"col_hold_mult": 3.0}) < base
    assert wet_depth({"col_hold_scheme": "coleou"}) < base


def test_wet_facets_can_take_longer_to_become_melt_forms():
    g = _genes()
    assert cm.wet_mf_hours(g, "FC") == cm.wet_mf_hours(g, "RG") == cm.WET_MF_H
    g2 = g | {"col_wet_mf_fc_mult": 4.0, "col_wet_mf_h": 24.0}
    assert cm.wet_mf_hours(g2, "DH") == 96.0 and cm.wet_mf_hours(g2, "RG") == 24.0
    assert math.isfinite(cm.DOUVILLE_WET_PER_DAY)
