"""Ice layers and melt forms that resist faceting (ADR-236): fixed switches, off by default."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as cm  # noqa: E402
from snowagent.lab.agents import process as pr  # noqa: E402
from snowagent.lab.agents.column import Column, Hour  # noqa: E402
from snowagent.lab.agents.snowpack import EngineLayer  # noqa: E402
from snowagent.lab.genome import default_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def _genes(**over):
    return pr.genes_of(default_genome(AgentFamily.process_settle)) | {"proc_sw_kinetics": "off"} | over


def _col(rhos, cls_="MFcr") -> Column:
    col = Column.empty()
    for r in rhos:
        col.append(0.05, 0.05 * r, -5.0, cls_, cls_, new=True)
    return col


def _step(g, col, ts, tg=0.0, hours=400):
    z = np.cumsum(col.dz) - col.dz / 2
    col.T = tg + (ts - tg) * z / col.hs
    ext = pr.ProcessExt(g)
    hr = Hour(ta=ts, vw=1.0, rh=0.8, sw=0.0, lw=250.0, ts=ts)
    for _ in range(hours):
        ext.metamorphism(g, col, ts, tg, hr)
    return col


def test_defaults_are_off():
    g = _genes()
    assert g["col_ice_rho"] == 0.0 and g["col_ice_persist"] == "off" and g["col_ice_keep_own"] == "off"
    assert g["col_mf_facet_mult"] == 1.0
    col = _col([400.0, 300.0])
    cm.grain_changes(g, col, np.ones(2, bool), np.ones(2))
    assert col.code == ["MFcr", "MFcr"]


def test_dense_crust_is_reported_as_ice():
    g = _genes(col_ice_rho=350.0)
    col = _col([400.0, 300.0])
    cm.grain_changes(g, col, np.ones(2, bool), np.ones(2))
    assert col.code == ["IF", "MFcr"] and col.cls == ["MFcr", "MFcr"]
    layers = cm.layers_from_column(col, g, None)
    ice = [ly for ly in layers if ly.grain == "IF"]
    assert len(ice) == 1 and ice[0].hardness_index >= cm.ICE_MIN_HARD


def test_ice_persists_under_strong_gradient_only_when_on():
    base = dict(proc_crust_facet_mult=2.0, col_ice_rho=350.0)
    g0 = _genes(**base)["col_facet_gradient_k_m"]
    off = _step(_genes(**base), _col([400.0] * 4), ts=-4.0 * g0 * 0.2)
    on = _step(_genes(**base, col_ice_persist="on"), _col([400.0] * 4), ts=-4.0 * g0 * 0.2)
    assert "FC" in off.cls
    assert set(on.cls) == {"MFcr"} and set(on.code) == {"IF"}


def test_melt_merge_keeps_ice_on_its_own():
    def ly(t, b, grain):
        return EngineLayer(top_depth_m=t, bottom_depth_m=b, grain=grain, hardness_index=5.0, density_kg_m3=400.0)

    layers = [ly(0.0, 0.01, "IF"), ly(0.01, 0.10, "MFcr")]
    assert [x.grain for x in cm.merge_thin_melt(layers, 0.04)] == ["MFcr"]
    assert [x.grain for x in cm.merge_thin_melt(layers, 0.04, keep_ice=True)] == ["IF", "MFcr"]


def test_melt_forms_resist_faceting():
    g = _genes()
    col = _col([300.0], "MF")
    col.fac[:] = 1.5
    cm.grain_changes(g, col, np.ones(1, bool), np.ones(1))
    assert col.cls == ["FC"]
    col = _col([300.0], "MF")
    col.fac[:] = 1.5
    cm.grain_changes(_genes(col_mf_facet_mult=2.0), col, np.ones(1, bool), np.ones(1))
    assert col.cls == ["MF"]


def test_rain_spell_crust_is_ice():
    g = _genes(col_ice_rain_mm=5.0, proc_sw_crustgate="on")  # as the main model
    col = _col([300.0, 300.0], "RG")
    ext = pr.ProcessExt(g)
    was = np.zeros(2, bool)
    col.cls[1], col.code[1] = "MFcr", "MFcr"  # a crust formed this hour
    ext.spell.rain = 3.0
    ext.rain_ice(g, col, was)
    assert col.code[1] == "MFcr"
    ext.spell.rain = 6.0
    ext.rain_ice(g, col, was)
    assert col.code == ["RG", "IF"]
    assert _genes()["col_ice_rain_mm"] == 0.0


def test_melt_form_rule_only_in_a_warm_pack():
    g = _genes(col_mf_facet_mult=4.0, col_mf_resist_tmin_c=-4.0)
    warm = _col([300.0], "MF")
    warm.T[:], warm.fac[:] = -2.0, 1.5
    cm.grain_changes(g, warm, np.ones(1, bool), np.ones(1))
    cold = _col([300.0], "MF")
    cold.T[:], cold.fac[:] = -8.0, 1.5
    cm.grain_changes(g, cold, np.ones(1, bool), np.ones(1))
    assert warm.cls == ["MF"] and cold.cls == ["FC"]
