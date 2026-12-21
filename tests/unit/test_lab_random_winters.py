"""ADR-166: promotion checks hold out winters drawn at random, a new draw each check, recorded so it can be repeated;
the locked test winters (and anything later, such as the live blind-test winter) are never drawn."""

from __future__ import annotations

import json

import pytest

from snowagent.lab.services.reports import check_step
from snowagent.lab.services.workflow import check_args, resume_check_args
from snowagent.lab.training import loso
from snowagent.lab.training.loop import run_training
from tests.unit.test_lab_training import SEASONS, built, lab, opts, quiet  # noqa: F401

WINTERS = [f"{y}-{y + 1}" for y in range(1998, 2026)]  # 28 winters, the last three locked
LOCKED = ["2023-2024", "2024-2025", "2025-2026"]


def test_the_draw_never_holds_out_locked_or_later_winters():
    pool = loso.draw_pool([*WINTERS, "2026-2027"], locked=LOCKED, seen=["1998-1999"], excluded=["2000-2001"])
    assert len(pool) == 23
    assert not set(pool) & {*LOCKED, "2026-2027", "1998-1999", "2000-2001"}
    for seed in range(200):
        assert not set(loso.draw_winters(pool, 3, seed)) & set(LOCKED)


def test_a_draw_number_repeats_its_draw_and_new_numbers_give_new_winters():
    pool = loso.draw_pool(WINTERS, locked=LOCKED)
    a = loso.draw_winters(pool, 3, 4242)
    assert a == loso.draw_winters(list(reversed(pool)), 3, 4242) and len(set(a)) == 3 and a == sorted(a)
    draws = {tuple(loso.draw_winters(pool, 3, s)) for s in range(50)}
    assert len(draws) > 40  # not the same three winters every time
    seen = {w for d in draws for w in d}
    assert len(seen) == len(pool)  # every eligible winter gets its turn
    assert 1000 <= loso.new_draw_seed() < 10000
    with pytest.raises(ValueError):
        loso.draw_winters(pool, len(pool) + 1, 1)


def test_check_args_carry_the_draw_and_a_resume_repeats_it(tmp_path):
    args = check_args("run/3/1", seasons=["2001-2002"], random_winters=3, draw_seed=77)
    assert "--season" not in args and args[args.index("--random-winters") + 1] == "3"
    assert args[args.index("--draw-seed") + 1] == "77"
    assert "--random-winters" not in check_args("run/3/1", seasons=["2001-2002"])
    from snowagent.lab.storage.paths import LabPaths

    paths = LabPaths(tmp_path / "lab")
    d = loso.checks_root(paths) / "c1"
    d.mkdir(parents=True)
    plan = {"genome_ref": "run/3/1", "seasons": ["2001-2002", "2010-2011"], "differs_from_training_run": {},
            "draw": {"winters": 2, "seed": 77, "pool": WINTERS[:25], "drawn": ["2001-2002", "2010-2011"]}}
    (d / "check.json").write_text(json.dumps({"plan": plan}))
    r = resume_check_args(paths, "c1")
    assert "--season" not in r and r[r.index("--draw-seed") + 1] == "77" and r[r.index("--random-winters") + 1] == "2"
    # ADR-243: a check from before 19 Dec resumes as it was (locked winters in, no main model); a new one keeps its own
    assert "--include-locked" in r and r[r.index("--main-model") + 1] == "none"
    plan |= {"excluded_seasons": LOCKED, "main": {"genome_ref": "config/site_main_model.json"}}
    (d / "check.json").write_text(json.dumps({"plan": plan}))
    r = resume_check_args(paths, "c1")
    assert "--include-locked" not in r and r[r.index("--main-model") + 1] == "config/site_main_model.json"


def test_the_report_asks_for_a_random_draw():
    text = check_step({"survivors": 2}, WINTERS[:25], 19, 1)
    assert "Random draw" in text and "never the locked test winters" in text


def test_check_loso_holds_out_and_records_a_random_draw(lab):  # noqa: F811
    cfg, paths, source = lab
    run_training(paths, cfg, opts(cfg, rounds=1, population=4), run_id="d", log=quiet)
    with pytest.raises(ValueError):
        loso.check_loso(paths, cfg, "d/1/1", None, source=source, log=quiet, estimate_only=True,
                        seasons=[SEASONS[0]], random_winters=1)
    msgs: list[str] = []
    est = loso.check_loso(paths, cfg, "d/1/1", None, source=source, log=msgs.append, estimate_only=True,
                          random_winters=2, draw_seed=5)
    want = loso.draw_winters(list(SEASONS), 2, 5)
    assert sorted(est.result["estimate"]["folds"]) == want
    assert any("drawn at random (draw 5" in m for m in msgs)
    res = loso.check_loso(paths, cfg, "d/1/1", None, source=source, log=quiet, check_id="rd", random_winters=1,
                          draw_seed=5)
    one = loso.draw_winters(list(SEASONS), 1, 5)
    assert [f["season"] for f in res.folds] == one and res.result["held_out"] == one
    plan = json.loads((res.check_dir / "check.json").read_text())["plan"]
    assert plan["draw"] == {"winters": 1, "seed": 5, "pool": list(SEASONS), "drawn": one, "never_drawn": []}
    assert res.result["draw"]["seed"] == 5
    # the same draw resumes the finished check; another draw number is another plan
    again = loso.check_loso(paths, cfg, "d/1/1", None, source=source, log=quiet, check_id="rd", random_winters=1,
                            draw_seed=5)
    assert again.result["held_out"] == one


def test_check_loso_takes_a_genome_file_with_a_random_draw(lab, tmp_path):  # noqa: F811
    """A genome file has no training plan, so no standard model: the bar is plain SNOWPACK (before, a crash)."""
    from snowagent.lab.genome import default_genome
    from snowagent.lab.schemas.genome import AgentFamily

    cfg, paths, source = lab
    f = tmp_path / "g.json"
    f.write_text(default_genome(AgentFamily.process).model_dump_json())
    est = loso.check_loso(paths, cfg, str(f), opts(cfg, rounds=1, population=4), source=source, log=quiet,
                          estimate_only=True, random_winters=1, draw_seed=5)
    assert sorted(est.result["estimate"]["folds"]) == loso.draw_winters(list(SEASONS), 1, 5)


def test_check_loso_scores_the_main_model_as_a_second_bar(lab, tmp_path):  # noqa: F811
    """ADR-227: --main-model scores today's main model on every fold, so the check says how the fold winners compare
    with it, not only with plain SNOWPACK; PASS still follows the SNOWPACK rule."""
    from snowagent.lab.genome import default_genome
    from snowagent.lab.schemas.genome import AgentFamily

    cfg, paths, source = lab
    run_training(paths, cfg, opts(cfg, rounds=1, population=4), run_id="m", log=quiet)
    f = tmp_path / "main.json"
    main = default_genome(AgentFamily.process)
    f.write_text(main.model_dump_json())
    res = loso.check_loso(paths, cfg, "m/1/1", None, source=source, log=quiet, check_id="mm", random_winters=1,
                          draw_seed=5, main_ref=str(f))
    fold = res.folds[0]
    assert fold["main"]["genome_hash"] == main.genome_hash and fold["main_composite"] is not None
    assert fold["vs_main"] == pytest.approx(fold["winner_composite"] - fold["main_composite"], abs=2e-4)
    r = res.result
    assert r["main_in_sample"] is True and r["pooled_main_composite"] is not None
    assert r["beats_main"] == (r["pooled_evolved_composite"] > r["pooled_main_composite"])
    assert "main" in r["pooled_components"] and r["per_season"][0]["vs_main"] == fold["vs_main"]
    plan = json.loads((res.check_dir / "check.json").read_text())["plan"]
    assert plan["main"]["genome_hash"] == main.genome_hash
    # ADR-237: the published similarity is reported beside the score (or why it was not run), never in the rule
    from snowagent.lab.training import published

    assert "published" in r and "not used for picking" in r["published"]["note"]
    if published.unavailable_reason() is None and "roles" in r["published"]:
        assert {"incumbent", "main"} <= set(r["published"]["roles"])  # fixture forecasts without grains drop out
        assert all(0 <= v["mean"] <= 100 for v in r["published"]["roles"].values())
    # ADR-243: the same rule against the main model, and the check states why it is weaker than a clean test
    assert r["passed_vs_main"] == bool(r["beats_main"] and r["vs_main_losses"] <= 0)
    assert any("locked test winters were in" in c for c in r["caveats"])  # the API default keeps them in
    # a check without it keeps its old plan (no "main" key) and result
    plain = loso.check_loso(paths, cfg, "m/1/1", None, source=source, log=quiet, check_id="mp", random_winters=1,
                            draw_seed=5)
    assert "beats_main" not in plain.result and "main" not in json.loads(
        (plain.check_dir / "check.json").read_text())["plan"]
    assert any("main model was not scored" in c for c in plain.result["caveats"])


def test_the_blind_winter_never_enters_training_and_the_locked_winters_never_move():
    """ADR-243 (audit 2026-12-19): with the newest three winters locked by date, adding 2026-27 to the case sets would
    have made 2023-24 a training winter and the blind winter a locked one. Now the blind winter and later are dropped
    from every training run and check, and the locked winters are named."""
    from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS, drop_blind, split_locked

    cases = [(None, type("M", (), {"season": s})()) for s in [*WINTERS, "2026-2027", "2027-2028"]]
    kept = drop_blind(cases)
    assert {m.season for _, m in kept} == set(WINTERS) and BLIND_FROM == "2026-2027"
    _train, _locked, seasons = split_locked(kept, 3)
    assert seasons == list(LOCKED_TEST_WINTERS) == LOCKED


def test_checks_drop_the_blind_winter_before_naming_the_locked_ones(monkeypatch):
    """ADR-271 (Antigravity audit 2026-12-21): the check tools (draw pool, timing, check-loso --exclude-locked, the
    sensitivity screen) named the locked winters as the newest three of case set "all" without dropping the blind
    winter first, so a built 2026-27 would have pushed 2023-24 into fold training and random draws."""
    from snowagent.lab.training import sensitivity
    from snowagent.lab.training.loop import LOCKED_TEST_WINTERS, lab_locked_winters

    cases = [(None, type("M", (), {"season": s})()) for s in [*WINTERS, "2026-2027"]]
    assert lab_locked_winters(cases) == list(LOCKED_TEST_WINTERS)
    monkeypatch.setattr(loso, "select_cases", lambda paths, *a, **k: cases)
    pool, locked = loso.check_draw_pool(None, None, list(WINTERS))
    assert locked == sorted(LOCKED_TEST_WINTERS) and "2023-2024" not in pool and "2026-2027" not in pool
    monkeypatch.setattr(sensitivity, "select_cases", lambda paths, case_set: cases)
    monkeypatch.setattr(sensitivity, "case_refs", lambda cs: [type("R", (), {"manifest": m, "case_id": m.season})()
                                                              for _, m in cs])
    refs, seasons = sensitivity.training_refs(None, 3, None)
    assert seasons == list(LOCKED_TEST_WINTERS)
    assert {r.manifest.season for r in refs}.isdisjoint({*LOCKED_TEST_WINTERS, "2026-2027"})


def test_caveats_name_an_in_sample_hardness_fix_and_an_unrecorded_start(monkeypatch, tmp_path):
    """ADR-243: a check whose genomes use the hardness fix fitted on the held-out winters, or that starts from a given
    genome (the main model trained on every open winter), says so in its result."""
    from snowagent.lab.genome import default_genome
    from snowagent.lab.schemas.genome import AgentFamily
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.training.loop import TrainOptions

    cfg = load_lab_config("config/lab.yaml")
    fit = tmp_path / "fix.json"
    fit.write_text(json.dumps({"seasons": ["2001-2002", "2002-2003"], "excluded": []}))
    monkeypatch.setenv("SNOWAGENT_HARDFIX", str(fit))
    g = default_genome(AgentFamily.process_settle)
    g = g.model_copy(update={"genes": {**g.genes, "proc_sw_hardfix": "on"}})
    o = TrainOptions.from_config(cfg, initial=[g])
    cav = loso.check_caveats(["2002-2003", "2010-2011"], None, g, g, o, cfg, locked_kept_out=True)
    assert any("2002-2003" in c and "hardness fix" in c and "2001-2002" not in c for c in cav)
    assert any("not recorded" in c for c in cav)
    assert not any("locked" in c for c in cav)
    assert any("locked" in c for c in loso.check_caveats([], None, None, g, TrainOptions.from_config(cfg), cfg,
                                                         locked_kept_out=False))


def test_the_default_main_model_file_loads_as_a_genome():
    """ADR-243: check-loso's default --main-model is config/site_main_model.json, which holds the genome under
    "genome" beside its name and source; it must load (it did not, so every default check stopped at the start)."""
    from snowagent.lab.genome import load_genome
    from snowagent.lab.settings import load_lab_config

    d = json.loads(open("config/site_main_model.json").read())
    g = load_genome("config/site_main_model.json", load_lab_config("config/lab.yaml").genome)
    assert g.family.value == d["genome"]["family"] and g.genes["proc_sw_hardfix"] == d["genome"]["genes"]["proc_sw_hardfix"]
