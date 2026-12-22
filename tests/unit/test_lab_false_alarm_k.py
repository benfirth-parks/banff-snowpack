"""ADR-293: survivor selection that charges each false persistent weak layer."""
from __future__ import annotations

import pandas as pd
import pytest

from snowagent.lab.genome import default_genome
from snowagent.lab.schemas.genome import AgentFamily
from snowagent.lab.training.loop import TrainOptions, _opts_from_plan, false_alarms_per_case, rank_agents

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")


def _row(agent: str, case: str, v: float, fac_false: float | None, dh_false: float | None = 0) -> dict:
    return {"case_id": case, "agent_id": agent, "family": "process", "label": agent, "season": "2020-2021",
            "site_code": "BOW", "case_type": "forecast_h72", "status": "ok", "composite": v, "runtime_s": 0.0,
            "robustness": 1.0, "snow_depth": v, "layer_structure": v, "critical_layers": v, "uncertainty": v,
            "wl_facets_false": fac_false, "wl_depth_hoar_false": dh_false, "wl_surface_hoar_false": 0}


def test_false_alarms_per_case_counts_cases_with_a_profile_only():
    df = pd.DataFrame([_row("a", "c1", 0.5, 2, 1), _row("a", "c2", 0.5, 0, 0),
                       _row("a", "c3", 0.5, None, None) | {"wl_surface_hoar_false": None}])
    assert false_alarms_per_case(df) == 1.5
    assert false_alarms_per_case(df.drop(columns=["wl_facets_false", "wl_depth_hoar_false",
                                                  "wl_surface_hoar_false"])) == 0.0


def test_false_alarm_k_prefers_the_cleaner_agent_and_is_kept_on_resume():
    from snowagent.lab.settings import load_lab_config

    cfg = load_lab_config()
    w = cfg.scoring_weights
    g = [default_genome(AgentFamily.process), default_genome(AgentFamily.column)]
    noisy, clean = g[0].agent_id, g[1].agent_id
    rows = []
    for i in range(4):
        rows += [_row(noisy, f"BOW_20210110T1800Z_H72{i}", 0.62, 4), _row(clean, f"BOW_20210110T1800Z_H72{i}", 0.60, 1)]
    df = pd.DataFrame(rows)
    assert rank_agents(df, w, g)[0]["agent_id"] == noisy
    top = rank_agents(df, w, g, false_alarm_k=0.02)[0]
    assert top["agent_id"] == clean and top["false_alarms"] == 1.0
    assert top["selection_score"] == pytest.approx(top["composite_exact"] - 0.02)
    assert TrainOptions.from_config(cfg).false_alarm_k == 0.0
    with pytest.raises(ValueError, match="false-alarm-k"):
        TrainOptions.from_config(cfg, false_alarm_k=0.5).validate()
    plan = {"rounds": 1, "population": 4, "survivors": 2, "mutation_strength": 0.2, "crossover_share": 0.25,
            "seed": 0, "plots": None, "case_types": None, "case_set": "all", "splits": None, "initial": [],
            "monitor_season": None, "gap_flag_rounds": 3, "gap_tolerance": 0.0, "max_redraws": 100,
            "engine": {"kind": "fake"}}
    assert _opts_from_plan(plan).false_alarm_k == 0.0
    assert _opts_from_plan(plan | {"false_alarm_k": 0.02}).false_alarm_k == 0.02
