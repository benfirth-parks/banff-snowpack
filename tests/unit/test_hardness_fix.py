"""The learned hardness fix (ADR-177): stored trees match the fit, the switch is off by default and leaves genome ids
alone, it changes hardness only, the site and the lab run it the same way, and the shipped fit never read the locked
winters."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from snowagent.lab.agents import column as cm
from snowagent.lab.agents import hardness_fix as hf
from snowagent.lab.agents.common import Lyr
from snowagent.lab.schemas.benchmark import VisibleLayer, VisiblePit

REPO = Path(__file__).resolve().parents[2]


def _wx(hours: int = 24 * 70, ta: float = -8.0, psum: float = 0.2) -> cm.Forcing:
    t = np.arange(hours, dtype=float) - hours + 1  # the valid hour is t = 0
    n = len(t)
    return cm.Forcing(t=t, ta=np.full(n, ta), rh=np.full(n, 0.8), vw=np.full(n, 2.0), sw=np.zeros(n),
                      lw=np.full(n, 230.0), psum=np.full(n, psum), measured=np.ones(n, dtype=bool), hs=None)


def _layers():
    return [Lyr(top=0.0, bottom=0.2, grain="PP", hardness_index=1.0, prob=0.55),
            Lyr(top=0.2, bottom=0.6, grain="RG", hardness_index=2.5, prob=0.55),
            Lyr(top=0.6, bottom=0.65, grain="MFcr", hardness_index=5.0, prob=0.55),
            Lyr(top=0.65, bottom=1.0, grain="FC", hardness_index=2.0, prob=0.55)]


def _pit(t_rel_h: float = -48.0) -> VisiblePit:
    return VisiblePit(pit_key="pit_01", t_rel_h=t_rel_h, day_of_year=60, season_offset=0, available_rel_h=t_rel_h,
                      availability_assumption="observed_at", snow_depth_m=0.9,
                      layers=[VisibleLayer(top_depth_m=0.0, bottom_depth_m=0.9, grain_primary="RG", hardness_index=2.0)])


def test_weather_windows_end_at_the_valid_hour():
    win = hf.Windows(_wx(psum=0.5)).at(0.0)
    assert win["pr_sum_1d"] == pytest.approx(12.0) and win["pr_sum_7d"] == pytest.approx(84.0)
    assert win["ta_mean_3d"] == pytest.approx(-8.0) and win["warm_h_3d"] == 0.0
    assert win["days_since_storm"] == 0.0  # 12 mm in the last day
    assert hf.Windows(_wx(psum=0.0)).at(0.0)["days_since_storm"] == 60.0


def test_features_are_fixed_and_one_hot_coded():
    rows = hf.layer_rows(_layers(), 1.0, hf.Windows(_wx()).at(0.0), *hf.pit_terms(_pit(), 0.0), "GOAT", 60.0)
    X = hf.matrix(rows)
    assert X.shape == (4, len(hf.FEATURES))
    col = {n: i for i, n in enumerate(hf.FEATURES)}
    assert X[2, col["major=MF"]] == 1.0 and X[3, col["cls=facets"]] == 1.0 and X[0, col["maj_above=none"]] == 1.0
    assert X[3, col["maj_below=ground"]] == 1.0 and X[0, col["plot=GOAT"]] == 1.0
    assert X[0, col["pit_age_h"]] == 48.0 and X[0, col["pit_hs"]] == pytest.approx(0.9)
    no_pit = hf.matrix(hf.layer_rows(_layers(), 1.0, {}, *hf.pit_terms(None, 0.0), "GOAT", 60.0))
    assert math.isnan(no_pit[0, col["pit_age_h"]])


def test_stored_trees_predict_what_the_fit_predicts(tmp_path):
    pytest.importorskip("sklearn")
    import importlib.util

    from sklearn.ensemble import HistGradientBoostingRegressor

    spec = importlib.util.spec_from_file_location("fit_hardness_fix", REPO / "scripts/fit_hardness_fix.py")
    fit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fit)
    rng = np.random.default_rng(0)
    X = rng.normal(size=(400, len(hf.FEATURES)))
    X[rng.random(X.shape) < 0.1] = np.nan  # missing values take the trees' learned side
    y = np.nan_to_num(X[:, 0]) * 0.5 + np.nan_to_num(X[:, 5] > 0) + 2.0
    m = HistGradientBoostingRegressor(max_depth=3, max_iter=30, random_state=0).fit(X, y)
    d = fit.export(m) | {"features": hf.FEATURES}
    assert np.allclose(hf.Trees(d).predict(X), m.predict(X), atol=1e-9)


def _fit_file(tmp_path, value: float) -> Path:
    leaf = {"feature": [0], "threshold": [0.0], "missing_left": [0], "left": [0], "right": [0], "leaf": [1],
            "value": [0.0]}
    m = {"baseline": value, "trees": [leaf], "features": hf.FEATURES}
    f = tmp_path / "fix.json"
    f.write_text(json.dumps({"models": {"pits": m, "hidden": m | {"baseline": value + 1}}}))
    return f


def test_the_fix_changes_hardness_only_and_picks_the_model_by_pit(tmp_path, monkeypatch):
    monkeypatch.setenv("SNOWAGENT_HARDFIX", str(_fit_file(tmp_path, 3.0)))
    layers = _layers()
    before = [(ly.top, ly.bottom, ly.grain, ly.prob) for ly in layers]
    hf.apply(layers, 1.0, _wx(), 0.0, _pit(), "GOAT", 60.0)
    assert [(ly.top, ly.bottom, ly.grain, ly.prob) for ly in layers] == before
    assert all(ly.hardness_index == 3.0 for ly in layers)
    hf.apply(layers, 1.0, _wx(), 0.0, None, "GOAT", 60.0)  # no pit: the weather-only fit
    assert all(ly.hardness_index == 4.0 for ly in layers)
    monkeypatch.setenv("SNOWAGENT_HARDFIX", str(_fit_file(tmp_path, 9.0)))
    hf.apply(layers, 1.0, _wx(), 0.0, _pit(), "GOAT", 60.0)
    assert all(ly.hardness_index == 6.0 for ly in layers)  # clipped to I


def test_the_switch_is_off_by_default_and_keeps_genome_ids():
    from snowagent.lab.agents.process import genes_of
    from snowagent.lab.schemas.genome import AgentGenome

    raw = json.loads((REPO / "config/site_main_model_previous.json").read_text())["genome"]
    eight = {"col_dh_size_fac", "col_slow_dh_frac", "col_slow_dh_mult", "col_slow_dh_hours",
             "col_slow_dh_scope", "col_late_merge_doy", "col_late_merge_hs_m", "col_late_merge_cap",
             "col_late_merge_scope", "col_late_merge_where", "col_mf_facet_mult", "col_mf_resist_tmin_c",
             "col_deep_visc_mult", "col_deep_visc_scope", "col_weak_conf_below", "col_weak_conf_p",
             "proc_crust_base_mult", "proc_ground_late_k",  # the ADR-680 rules
             "col_layer_cuts", "proc_grain_blend"}  # and ADR-960's drawing
    raw["genes"] = {k: v for k, v in raw["genes"].items() if k not in eight} | {"col_dh_base_m": 0.5}
    off = AgentGenome.model_validate(raw | {"genes": {k: v for k, v in raw["genes"].items()
                                                                if k not in ("proc_sw_hardfix", "snow_mult_park", "col_facet_visc_scope",
                                                                             "col_facet_visc_mult", "col_pit_visc_mult",
                                                                             "col_pit_destructive_mult", "sensor_scale_park",
                                                                             "sensor_scale_scope", "col_facet_persist",
                                                                             "col_slow_facet_frac", "col_slow_facet_mult",
                                                                             "col_slow_facet_where", "proc_boost_pack_tmax_c",
                                                                             "col_melt_merge_m", "proc_crust_facet_mult",
                                                                             "proc_crust_facet_where", "proc_crust_base_mult", "proc_crust_base_frac", "col_base_merge_frac",
                                                                             "col_df_facet_frac", "col_young_facet_prob", "col_facet_max_m", "proc_pit_second",
                                                                             "proc_pit_second_frac", "proc_pit_second_prob",
                                                                             "proc_pit_second_keep", "proc_hardfix_step")}
                                                     | {"proc_sw_wind": "on", "proc_sw_hoar": "on", "proc_sw_wet": "on"}})  # off since ADR-450
    assert off.genome_hash.startswith("8cd5c6f3b1")  # the pits-hidden Carver of ADR-174, unchanged
    assert genes_of(off)["proc_sw_hardfix"] == "off" and not hf.is_on(genes_of(off))
    on = AgentGenome.model_validate(raw | {"genes": raw["genes"] | {"proc_sw_hardfix": "on"}})
    assert on.agent_id != off.agent_id


def test_the_site_layers_take_the_fix_when_the_main_model_has_it_on(tmp_path, monkeypatch):
    from snowagent.ops import main_model as mm

    monkeypatch.setenv("SNOWAGENT_HARDFIX", str(_fit_file(tmp_path, 2.0)))
    m = mm.load_main(REPO / "config/site_main_model.json")
    g, new_ext, _v = mm.model_parts(m.checked_genome())
    wx = _wx(hours=72)
    pit = _pit(-48.0)
    *_, (col, _n, i) = cm.run_hours(wx, pit, g, new_ext(), "GOAT", 0.0)
    with_fix = mm.site_rows(col, g | {"proc_hardfix_step": "off"}, pit, (wx, 0.0, "GOAT", 60.0))
    plain = mm.site_rows(col, g | {"proc_sw_hardfix": "off"}, pit, (wx, 0.0, "GOAT", 60.0))
    assert [r[:3] for r in with_fix] == [r[:3] for r in plain]
    assert all(r[3] == 2.0 for r in with_fix) and any(r[3] != 2.0 for r in plain)


def test_the_shipped_fit_never_read_the_locked_winters():
    d = json.loads((REPO / "config/hardness_fix.json").read_text())
    assert set(d["models"]) == {"pits", "hidden"}
    assert all(m["features"] == hf.FEATURES for m in d["models"].values())
    assert d["seasons"] and max(d["seasons"]) < "2023-2024"


def test_the_guard_keeps_crust_and_weak_layer_contrast():
    """ADR-228 (outside audit): the fix pulled a pencil crust to 1F and basal depth hoar to 4F+, so the crust over the
    weak layer nearly vanished; the guard keeps crusts at least as hard and weak grains no harder than 4F."""
    from snowagent.lab.agents.hardness_fix import guarded

    assert guarded("MFcr", 4.0, 2.73, "off") == 2.73
    assert guarded("MFcr", 4.0, 2.73, "crust") == 4.0 and guarded("IF", 6.0, 4.5, "crust") == 6.0
    assert guarded("MFcr", 4.0, 4.6, "crust") == 4.6  # harder is kept
    assert guarded("DH", 1.5, 2.58, "crust") == 2.58  # crust mode leaves weak grains alone
    assert guarded("DH", 1.5, 2.58, "contrast") == 2.0 and guarded("FCxr", 2.7, 3.2, "contrast") == 2.7
    assert guarded("DH", 1.5, 1.2, "contrast") == 1.2  # softer is kept
    assert guarded("RG", 3.0, 3.6, "contrast") == 3.6  # other grains as fitted


def test_the_step_under_facets_is_kept_and_nothing_else_moves():
    """ADR-506: the fix flattened a facet layer on a hard crust; half the shortfall goes to each layer."""
    from types import SimpleNamespace as N

    def col():
        return [N(grain="RG", hardness_index=2.0), N(grain="FC", hardness_index=3.2), N(grain="MFcr", hardness_index=3.4),
                N(grain="DH", hardness_index=3.0)]

    def hard(before, mode):
        return [round(ly.hardness_index, 6) for ly in hf.keep_steps(col(), before, mode)]

    drawn = [2.0, 3.0, 4.5, 3.0]
    assert hard(drawn, "off") == [2.0, 3.2, 3.4, 3.0]
    assert hard(drawn, "split") == [2.0, 2.8, 3.8, 3.0]
    assert hard([2.0, 3.0, 3.5, 3.0], "split") == [2.0, 3.2, 3.4, 3.0]  # no full step before the fix: left alone
    assert hard([2.0, None, 4.5, 3.0], "split") == [2.0, 3.2, 3.4, 3.0]  # hardness not known: left alone


def test_the_fix_keeps_the_step_when_switched_on(tmp_path, monkeypatch):
    from types import SimpleNamespace as N

    monkeypatch.setenv("SNOWAGENT_HARDFIX", str(_fit_file(tmp_path, 2.0)))  # the weather-only fit draws every layer 1F
    layers = [N(grain="FC", hardness_index=2.0), N(grain="MFcr", hardness_index=5.0)]
    monkeypatch.setattr(hf, "layer_rows", lambda ls, *a: [dict.fromkeys(hf.FEATURES, 0.0) for _ in ls])
    hf.apply(layers, 1.0, _wx(hours=72), 0.0, None, "GOAT", 60.0, step="split")
    assert [ly.hardness_index for ly in layers] == [2.5, 3.5]
