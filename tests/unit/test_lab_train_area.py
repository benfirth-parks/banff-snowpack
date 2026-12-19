"""Training on another area's pits with a plot left out (ADR-138; owner 2026-11-22: "can we try training at Parkers and
some others and then test at simpson?"): the area's pits are training cases beside the run's own, its locked winters
join the locked test, and a plot left out with --plots never trains, selects or moves its own genes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

REPO = Path(__file__).resolve().parents[2]
SEASONS = ("2020-2021", "2021-2022", "2022-2023", "2023-2024")
AREA_SEASONS = ("2021-2022", "2022-2023", "2023-2024")


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    from snowagent.lab.benchmark.builder import build_cases
    from snowagent.lab.competition.runner import EngineSpec
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.storage.paths import LabPaths
    from snowagent.lab.training.loop import TrainOptions, run_training
    from tests.unit.lab_fixtures import write_multiseason_lab

    tmp = tmp_path_factory.mktemp("trainarea")
    cfg = load_lab_config(REPO / "config/lab.yaml")
    paths, area = LabPaths(tmp / "data" / "lab"), LabPaths(tmp / "data" / "lab_jasper")
    write_multiseason_lab(paths.root, tmp / "checkout", cfg, SEASONS)
    build_cases(paths, cfg, tmp / "checkout", exclude_flagged=True)
    write_multiseason_lab(area.root, tmp / "area_checkout", cfg, AREA_SEASONS)
    build_cases(area, cfg, tmp / "area_checkout", exclude_flagged=True)
    opts = TrainOptions.from_config(cfg, rounds=3, population=4, engine=EngineSpec(kind="fake"), locked_seasons=1,
                                    plots=["BOW", "GOAT"], train_area="jasper",
                                    area_config=str(REPO / "config/lab.yaml"), area_data_root=str(area.root))
    run_training(paths, cfg, opts, run_id="tarea", log=lambda m: None)
    return paths, area, cfg


def test_area_pits_train_and_its_locked_winter_is_tested(run):
    import pandas as pd

    from snowagent.lab.training.loop import load_round, training_root

    paths, _, _ = run
    d = training_root(paths) / "tarea"
    plan = json.loads((d / "run.json").read_text())["plan"]
    ta = plan["train_area"]
    assert ta["lab"] == "jasper" and ta["case_ids"] and ta["locked_case_ids"]
    assert plan["locked_seasons"] == ["2023-2024"] and "area_check" not in plan
    for r in (1, 2, 3):
        scores = pd.read_parquet(d / f"rounds/r0{r}/scores.parquet")
        assert set(ta["case_ids"]) <= set(scores["case_id"])  # the area trains
        assert not set(ta["locked_case_ids"]) & set(scores["case_id"])  # its locked winter never does
        locked = pd.read_parquet(d / f"rounds/r0{r}/locked_scores.parquet")
        assert set(ta["locked_case_ids"]) <= set(locked["case_id"])
        assert set(locked["season"]) == {"2023-2024"}
        assert load_round(d, r)["round"]["train_area"]["cases"] == len(ta["case_ids"])


def test_the_left_out_plot_never_trains_and_keeps_its_genes(run):
    import pandas as pd

    from snowagent.lab.schemas.genome import AgentGenome
    from snowagent.lab.training.loop import load_round, training_root

    paths, _, cfg = run
    d = training_root(paths) / "tarea"
    plan = json.loads((d / "run.json").read_text())["plan"]
    held = plan["held_out_genes"]
    assert "sp_precip_mult_simp" in held and "sp_ta_offset_simp_k" in held and "sp_precip_mult_bow" not in held
    banff = [c for c in plan["case_ids"] if c not in set(plan["train_area"]["case_ids"])]
    assert banff and not any("SIMP" in c.upper() for c in banff)
    for fam, genes in plan["trimmed_genes"].items():
        assert not set(genes) & set(held), fam
    for r in (1, 2, 3):
        df = pd.read_parquet(d / f"rounds/r0{r}/scores.parquet")
        own = df[df["case_id"].isin(banff)]
        assert set(own["site_code"].astype(str)) <= {"BOW", "GOAT"}
        for p in load_round(d, r)["population"]:
            g = AgentGenome.model_validate(p["genome"])
            for n, (_b, gs) in cfg.genome.family_genes(g.family).items():
                if n in held:
                    assert g.genes.get(n, gs.default) == gs.default, (r, g.agent_id, n)


def test_resume_and_bad_options(run):
    from snowagent.lab.training.loop import TrainOptions, prepare

    paths, _, cfg = run
    _, plan, _, _ = prepare(paths, cfg, TrainOptions.from_config(cfg), "tarea", resume=True)
    assert plan["train_area"]["lab"] == "jasper"
    with pytest.raises(ValueError, match="--train-area"):
        TrainOptions.from_config(cfg, train_area="mars").validate()
    with pytest.raises(ValueError, match="both"):
        TrainOptions.from_config(cfg, train_area="jasper", area_check="jasper").validate()


def test_no_plots_option_holds_no_genes():
    from snowagent.lab.genome import default_genome, default_genomes
    from snowagent.lab.schemas.genome import AgentFamily
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.training.loop import held_out_plot_genes

    cfg = load_lab_config(REPO / "config/lab.yaml")
    init = default_genomes(cfg.genome)
    assert held_out_plot_genes(cfg, None, init) == []
    assert held_out_plot_genes(cfg, ["BOW", "GOAT", "SIMP"], init) == []
    assert "sp_precip_mult_goat" in held_out_plot_genes(cfg, ["BOW", "SIMP"], init)
    process = [default_genome(AgentFamily("process"), cfg.genome)]
    assert held_out_plot_genes(cfg, ["BOW", "GOAT"], process) == ["snow_mult_simp"]


def test_area_never_trains_on_excluded_held_out_or_blind_winters(run):
    """ADR-244: the area's pits obey the run's excluded winters (a check-loso fold's held-out and locked winters) and
    the blind winter, like the run's own cases."""
    from snowagent.lab.training.loop import TrainOptions, area_season_ok, prepare

    paths, area, cfg = run
    opts = TrainOptions.from_config(cfg, rounds=2, population=4, locked_seasons=0, plots=["BOW", "GOAT"],
                                    train_area="jasper", exclude_seasons=["2021-2022"],
                                    area_config=str(REPO / "config/lab.yaml"), area_data_root=str(area.root))
    _, plan, _, _ = prepare(paths, cfg, opts, "tarea-excl")
    ta = plan["train_area"]
    assert ta["excluded_seasons"] == ["2021-2022"]
    assert ta["seasons"] == ["2022-2023", "2023-2024"]
    assert ta["case_ids"] and not ta["locked_case_ids"]
    season_of = {r.case_id: r.manifest.season for r in area_refs(area)}
    assert {season_of[c] for c in ta["case_ids"]} == {"2022-2023", "2023-2024"}
    assert area_season_ok("2025-2026", set()) and not area_season_ok("2026-2027", set())
    assert not area_season_ok("2027-2028", set()) and not area_season_ok("2020-2021", {"2020-2021"})


def test_area_barred_seasons_include_the_case_sets_held_out_winters(run):
    from snowagent.lab.competition.runner import select_cases
    from snowagent.lab.training.loop import TrainOptions, area_barred_seasons

    paths, _, cfg = run
    seasons = {m.season for _, m in select_cases(paths, "all")}
    assert area_barred_seasons(paths, TrainOptions.from_config(cfg, exclude_seasons=["2020-2021"])) == {"2020-2021"}
    opts = TrainOptions.from_config(cfg, splits=["training"])  # winters with a non-training case are held out
    training = {m.case_id for _, m in select_cases(paths, "all", ["training"])}
    held = {m.season for _, m in select_cases(paths, "all") if m.case_id not in training}
    assert area_barred_seasons(paths, opts) == held and held <= seasons


def area_refs(area):
    from snowagent.lab.training import area_check

    return area_check.load_area("jasper", REPO / "config/lab.yaml", area.root).refs
