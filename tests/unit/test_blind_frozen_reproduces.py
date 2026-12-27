"""ADR-261 (second audit): the blind test scores its frozen entries with today's code, not the code of the freeze. This
guard re-runs the frozen 2026-27 entries of the lab's own model (3 December: the main model; 25 December: the candidate with
Hedstrom density, the grain blend and the layer cuts, ADR-801; and the prepared fifth entry, the same with names and cuts
chosen together, ADR-910) on a fixed synthetic lab and checks their scores are exactly
those their own freeze commit gives. A failure means a code change altered a frozen blind-test model: put the change behind a gene
that is off for that genome, or record why in docs/decisions.md before updating the golden file."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "tests" / "fixtures"
AGENT = {"main": "process_settle-991196ba50", "candidate": "process_settle-eca70207d4",
         "joint": "process_settle-6322d6f866"}
GOLDEN = {"main": "blind_frozen_2026-27_golden.json", "candidate": "blind_frozen_2026-27_candidate_golden.json",
          "joint": "blind_frozen_2026-27_joint_golden.json"}


@pytest.mark.parametrize("entry", ["main", "candidate", "joint"])
def test_a_frozen_2026_27_entry_gives_its_freeze_scores(entry, tmp_path, monkeypatch):
    from snowagent.lab.benchmark.builder import build_cases
    from snowagent.lab.competition.runner import EngineSpec, select_cases
    from snowagent.lab.genome import make_genome
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.storage.paths import LabPaths
    from snowagent.lab.training.evaluate import EvalContext, case_refs, evaluate_population
    from snowagent.ops.blind_test import frozen_fix, frozen_odds
    from tests.unit.lab_fixtures import write_multiseason_lab

    rec = json.loads((FIX / f"blind_frozen_2026-27_{entry}.json").read_text())
    golden = json.loads((FIX / GOLDEN[entry]).read_text())["composite"]
    cfg = load_lab_config()
    g = make_genome(rec["genome"]["family"], rec["genome"]["genes"], cfg.genome)
    monkeypatch.setenv("SNOWAGENT_HARDFIX", str(frozen_fix(ROOT, rec["season"], AGENT[entry], g)))
    odds = frozen_odds(ROOT, rec["season"], AGENT[entry], g)
    if odds is not None:
        monkeypatch.setenv("SNOWAGENT_LAYER_ODDS", str(odds))
    write_multiseason_lab(tmp_path / "lab", tmp_path / "checkout", cfg, ("2021-2022", "2022-2023"))
    paths = LabPaths(tmp_path / "lab")
    build_cases(paths, cfg, tmp_path / "checkout")
    refs = case_refs(select_cases(paths, cfg.splits.case_set()))
    ctx = EvalContext(paths=paths, case_set=cfg.splits.case_set(), seed=0, weights=cfg.scoring_weights,
                      config_hash=cfg.config_hash(), engine=EngineSpec(kind="fake"),
                      scoring_version=rec["scoring_version"])
    rows = evaluate_population(refs, [g], ctx, 1).scores.to_dict("records")
    got = {r["case_id"]: float(r["composite"]) for r in rows}
    assert set(got) == set(golden)
    assert got == pytest.approx(golden, abs=1e-8)
