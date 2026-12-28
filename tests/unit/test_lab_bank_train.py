"""The model bank's training as one lab command (ADR-950): the freed genes hold for that run only, no hidden, locked or
blind winter trains or is scored, a computer with other data is refused, and the same command resumes."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

REPO = Path(__file__).resolve().parents[2]
BANK = REPO / "config/model_bank"
SEASONS = ("2018-2019", "2019-2020", "2020-2021", "2021-2022", "2022-2023", "2023-2024", "2024-2025", "2025-2026")
HIDDEN = "2020-2021"


# --------------------------------------------------------------------------------------------- the committed recipe


def test_the_recipe_is_whole_and_its_start_fixes_never_saw_their_hidden_winters():
    from snowagent.lab.training.bank import bank_environment, load_recipe
    from snowagent.lab.training.loop import LOCKED_TEST_WINTERS, blind_from

    r = load_recipe()
    assert len(r["evolve"]) == 65 and len(r["freed"]) == 17 and set(r["freed"]) <= set(r["evolve"])
    assert set(r["hidden_winters"]) == set(r["start_scores"]) == {"1", "2", "3", "4"}
    from snowagent.lab.schemas.genome import AgentGenome

    with bank_environment(r["freed"], BANK / "start_fix_1.json"):
        start = AgentGenome.model_validate(r["start"]).genome_hash
    for b, hidden in r["hidden_winters"].items():
        assert not set(hidden) & set(LOCKED_TEST_WINTERS) and max(hidden) < blind_from()
        fix = json.loads((BANK / f"start_fix_{b}.json").read_text())
        assert fix["genome_hash"] and set(fix["excluded"]) == set(hidden)
        assert not set(fix["seasons"]) & (set(hidden) | set(LOCKED_TEST_WINTERS))
    assert start.startswith("37647a15e6")  # the bank's own id for it


def test_freed_genes_hold_only_inside_the_run():
    from snowagent.lab.schemas.genome import default_spec
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.training.bank import bank_environment, load_recipe

    freed = load_recipe()["freed"]

    def fixed(spec):
        genes = spec.family_genes("process_settle")
        return {g for g in freed if genes[g][1].fixed}

    before, spec_hash = fixed(default_spec()), default_spec().spec_hash()
    assert before
    with bank_environment(freed, BANK / "start_fix_1.json"):
        assert not fixed(default_spec()) and not fixed(load_lab_config(REPO / "config/lab.yaml").genome)
        assert os.environ["SNOWAGENT_HARDFIX"].endswith("start_fix_1.json")
    assert fixed(default_spec()) == before and default_spec().spec_hash() == spec_hash
    assert fixed(load_lab_config(REPO / "config/lab.yaml").genome) == before
    with pytest.raises(ValueError, match="cannot free unknown genes"):
        default_spec().with_free_genes(["no_such_gene"])


# --------------------------------------------------------------------------------------------- the leak check


def _plan(banff, parker):
    return {"case_ids": banff, "train_area": {"case_ids": parker}}


@pytest.mark.parametrize("banff, parker, reason", [
    (["a_20210110_x"], ["a_20190110_x"], "failed for banff"),  # hidden at Banff
    (["a_20190110_x"], ["a_20201220_x"], "failed for parker"),  # hidden at Parker Ridge
    (["a_20240110_x"], ["a_20190110_x"], "failed for banff"),  # locked
    (["a_20190110_x"], ["a_20261220_x"], "failed for parker"),  # blind
    ([], ["a_20190110_x"], "no cases"),
    (["a_20190110_x"], [], "no Parker Ridge pits"),
])
def test_a_plan_with_a_kept_out_winter_is_refused(banff, parker, reason):
    from snowagent.lab.training.bank import check_plan

    with pytest.raises(ValueError, match=reason):
        check_plan(_plan(banff, parker), [HIDDEN], lambda m: None)


def test_a_clean_plan_passes():
    from snowagent.lab.training.bank import check_plan

    assert check_plan(_plan(["a_20190110_x"], ["a_20191220_x", "b_20230110_x"]), [HIDDEN], lambda m: None) == {
        "banff": 1, "parker": 2}


# --------------------------------------------------------------------------------------------- a small training


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    from snowagent.lab.benchmark.builder import build_cases
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.storage.paths import LabPaths
    from tests.unit.lab_fixtures import write_multiseason_lab

    tmp = tmp_path_factory.mktemp("bank")
    cfg = load_lab_config(REPO / "config/lab.yaml")
    paths = LabPaths(tmp / "data" / "lab")
    for root, src in ((paths.root, tmp), (tmp / "data" / "lab_jasper", tmp / "area_src")):
        write_multiseason_lab(root, src, cfg, SEASONS)
        build_cases(LabPaths(root), cfg, src, exclude_flagged=True)
    bank = tmp / "bank"
    bank.mkdir()
    r = json.loads((BANK / "recipe.json").read_text())
    r |= {"rounds": 2, "population": 4, "survivors": 2, "case_types": ["next_pit"], "area_config": "config/lab.yaml",
          "hidden_winters": {"1": [HIDDEN]}, "start_scores": {}}
    (bank / "recipe.json").write_text(json.dumps(r))
    shutil.copy(BANK / "start_fix_1.json", bank / "start_fix_1.json")
    return tmp, paths, bank


def _train(lab, monkeypatch, run_id, seed=101, refits=None, **kw):
    from snowagent.lab.training.bank import train_bank

    tmp, paths, bank = lab
    monkeypatch.chdir(tmp)

    def refit(winner, out, hidden, freed, workers):
        if refits is not None:
            refits.append((winner.name, tuple(hidden)))
        out.write_text("{}")
        return {}

    return train_bank(paths, REPO / "config/lab.yaml", "1", seed, run_id, bank_dir=bank, refit=refit,
                      log=lambda m: None, **kw)


def test_a_training_keeps_the_hidden_winters_out_and_never_scores_them(lab, monkeypatch):
    import pandas as pd

    from snowagent.lab.training.loop import training_root

    _, paths, _ = lab
    env = dict(os.environ)
    refits: list = []
    done = _train(lab, monkeypatch, "bank-b1-s101", refits=refits)
    assert dict(os.environ) == env  # nothing leaks into the next job
    out, run = paths.outputs / "bank_train/bank-b1-s101", training_root(paths) / "bank-b1-s101"
    assert refits == [("winner.json", (HIDDEN,))]
    assert json.loads((out / "done.json").read_text()) == done
    assert json.loads((out / "winner.json").read_text())["family"] == "process_settle"
    for r in (1, 2):
        seasons = set(pd.read_parquet(run / f"rounds/r0{r}/scores.parquet")["season"])
        assert seasons and not seasons & {HIDDEN, "2023-2024", "2024-2025", "2025-2026"}
        assert not (run / f"rounds/r0{r}/locked_scores.parquet").exists()
    assert not (paths.outputs / "loso_checks").exists()

    assert _train(lab, monkeypatch, "bank-b1-s101", refits=refits) == done and len(refits) == 1  # done: not run again
    (out / "done.json").unlink()  # cut during the hardness fit: the rounds are kept, the fit is made again
    again = _train(lab, monkeypatch, "bank-b1-s101", refits=refits)
    assert again["winner"] == done["winner"] and len(refits) == 2
    with pytest.raises(ValueError, match="already block 1 seed 101"):
        _train(lab, monkeypatch, "bank-b1-s101", seed=102)


def test_a_computer_whose_data_differ_is_refused(lab, monkeypatch):
    _, paths, bank = lab
    f = bank / "recipe.json"
    text = f.read_text()
    f.write_text(json.dumps(json.loads(text) | {"start_scores": {"1": 0.123456}}))
    refits: list = []
    try:
        with pytest.raises(ValueError, match="does not belong in the bank"):
            _train(lab, monkeypatch, "bank-other-data", refits=refits)
    finally:
        f.write_text(text)
    assert not refits and not (paths.outputs / "bank_train/bank-other-data/done.json").exists()


def test_bad_names_are_refused_before_anything_is_written(tmp_path):
    from snowagent.lab.storage.paths import LabPaths
    from snowagent.lab.training.bank import train_bank

    paths = LabPaths(tmp_path / "lab")
    for block, run_id, reason in (("5", "x", "block"), ("1", "../x", "run id")):
        with pytest.raises(ValueError, match=reason):
            train_bank(paths, REPO / "config/lab.yaml", block, 101, run_id, log=lambda m: None)
    assert not paths.outputs.exists()
