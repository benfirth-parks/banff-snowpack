"""Blind-test scoring (ADR-090): frozen agents scored on the live season's pits observed after their freeze, beside
standard SNOWPACK, under their recorded scoring version; append-only store; nothing done when nothing is new."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

LIVE = "2026-2027"


def _entry(name: str, frozen: str, version: str = "lab-scoring-3", **genes) -> bytes:
    from snowagent.lab.genome import default_genome

    g = json.loads(default_genome("snowpack").model_dump_json())
    g["genes"].update(genes)
    return json.dumps({"name": name, "genome": g, "source": {"run_id": "r"}, "season": LIVE, "frozen_utc": frozen,
                       "git_commit": "abc", "code_hash": "h", "scoring_version": version}).encode()


@pytest.fixture(autouse=True)
def _no_saved_snowpackbc(tmp_path, monkeypatch):
    """Keep the repository's own SnowpackBC snapshots (archive/snowpackbc, saved by the daily update since ADR-112)
    out of these tests: run_blind_test reads that folder by default."""
    monkeypatch.setattr("snowagent.ops.snowpackbc.ARCHIVE", tmp_path / "no_snowpackbc")


@pytest.fixture(scope="module")
def live_lab(tmp_path_factory):
    """Two past seasons and the live one (2026-27, in no configured split), three Bow Summit pits each."""
    from snowagent.lab.settings import load_lab_config
    from tests.unit.lab_fixtures import write_multiseason_lab

    tmp = tmp_path_factory.mktemp("blind")
    cfg = load_lab_config()
    assert LIVE not in cfg.splits.all_seasons
    ids = write_multiseason_lab(tmp / "lab", tmp / "checkout", cfg, ("2024-2025", "2025-2026", LIVE))
    live = [i for i in ids if i.startswith(("2026-12", "2027-01"))]
    observed = tmp / "observed.jsonl"
    observed.write_text("".join(json.dumps({"profile_id": i, "site_key": "bow_summit",
                                            "obs_time_utc": f"{i[:10]}T19:00:00+00:00"}) + "\n"
                                for i in ids))
    return tmp, live, observed


def test_season_pits_reads_the_live_season_only(live_lab):
    from snowagent.ops.blind_test import season_pits

    _tmp, live, observed = live_lab
    pits = season_pits(LIVE, observed)
    assert [p["id"] for p in pits] == live and all(p["plot"] == "bow_summit" for p in pits)


def test_frozen_agents_are_scored_only_on_pits_after_their_freeze(live_lab, tmp_path):
    from snowagent.lab.competition.runner import EngineSpec
    from snowagent.ops import blind_test as bt

    lab, live, observed = live_lab
    files = {"early.json": _entry("Omar Balmoral", "2026-11-01T00:00:00+00:00", sp_wind_mult=0.8),
             "late.json": _entry("Paulie Windsor", "2026-12-10T00:00:00+00:00", sp_wind_mult=0.9),
             "old.json": _entry("Bunk Greene", "2026-11-02T00:00:00+00:00", "lab-scoring-2", sp_wind_mult=0.85),
             "junk.json": b"{not json"}
    kw = dict(observed=observed, archive=tmp_path / "archive", lab_root=lab / "lab", repo=lab / "checkout",
              engine=EngineSpec(kind="fake"), publish=False, do_import=False, hrdps=False)
    res = bt.run_blind_test(2026, tmp_path / "web", files=files, **kw)
    assert res["entries"] == 3 and res["pits"] == 3 and res["scored"] > 0
    assert any("junk.json" in w["message"] for w in res["warnings"])

    store = bt.load_store(tmp_path / "archive" / LIVE / "scores.jsonl")
    late = store[store["name"] == "Paulie Windsor"]
    assert len(late) and (late["pit_utc"].map(bt._utc) > bt._utc("2026-12-10T00:00:00+00:00")).all()
    assert set(store[store["name"] == "Bunk Greene"]["scoring_version"]) == {"lab-scoring-2"}
    std = store[store["agent_id"] == "standard"]
    assert set(std["scoring_version"]) == {"lab-scoring-2", "lab-scoring-3"}  # the yardstick under each version

    summary = json.loads((tmp_path / "web" / "blind_test.json").read_text())
    by = {e["name"]: e for e in summary["entries"]}
    assert by["Omar Balmoral"]["cases"] > by["Paulie Windsor"]["cases"] > 0
    e = by["Omar Balmoral"]
    assert e["standard_composite"] is not None and e["difference"] == pytest.approx(
        e["composite"] - e["standard_composite"], abs=1e-4)
    assert e["won"] + e["lost"] <= e["cases"] and "BOW" in e["by_plot"]
    assert "not an avalanche forecast" in summary["label"]

    # nothing new: no import, no scoring, the store unchanged (a score once written is never rewritten)
    before = (tmp_path / "archive" / LIVE / "scores.jsonl").read_text()
    again = bt.run_blind_test(2026, tmp_path / "web", files=files, **kw)
    assert again["scored"] == 0 and (tmp_path / "archive" / LIVE / "scores.jsonl").read_text() == before


def test_a_frozen_standard_model_is_scored(live_lab, tmp_path):
    from snowagent.lab.competition.runner import EngineSpec
    from snowagent.lab.genome import named_genome
    from snowagent.ops import blind_test as bt

    lab, _live, observed = live_lab
    g = json.loads(named_genome("snowpack-new-snow-check").model_dump_json())
    entry = json.dumps({"name": "SNOWPACK with sensors and new-snow check", "genome": g, "source": {}, "season": LIVE,
                        "frozen_utc": "2026-11-01T00:00:00+00:00", "git_commit": "abc", "code_hash": "h",
                        "scoring_version": "lab-scoring-5"}).encode()
    res = bt.run_blind_test(2026, tmp_path / "web", files={"std.json": entry}, observed=observed,
                            archive=tmp_path / "archive", lab_root=lab / "lab", repo=lab / "checkout",
                            engine=EngineSpec(kind="fake"), publish=False, do_import=False)
    assert res["entries"] == 1 and res["scored"] > 0
    [e] = json.loads((tmp_path / "web" / "blind_test.json").read_text())["entries"]
    assert e["cases"] > 0 and e["composite"] is not None and e["standard_composite"] is not None
    assert e["source"]["run_id"] is None and e["id"] == named_genome("snowpack-new-snow-check").agent_id


def test_no_entries_or_no_pits_after_the_freeze_does_nothing(live_lab, tmp_path):
    from snowagent.ops import blind_test as bt

    lab, _live, observed = live_lab
    kw = dict(observed=observed, archive=tmp_path / "archive", lab_root=tmp_path / "unused", repo=lab / "checkout",
              publish=False, do_import=False)
    res = bt.run_blind_test(2026, tmp_path / "web", files={}, **kw)
    assert res["entries"] == 0 and json.loads((tmp_path / "web" / "blind_test.json").read_text())["entries"] == []
    res = bt.run_blind_test(2026, tmp_path / "web",
                            files={"a.json": _entry("Omar Balmoral", "2027-03-01T00:00:00+00:00")}, **kw)
    assert res["entries"] == 1 and res["pits"] == 0 and not Path(tmp_path / "unused").exists()
    s = json.loads((tmp_path / "web" / "blind_test.json").read_text())
    assert s["entries"][0]["cases"] == 0 and s["entries"][0]["composite"] is None


def test_the_store_is_append_only(tmp_path):
    from snowagent.ops.blind_test import append_store, load_store

    f = tmp_path / "s.jsonl"
    row = {"case_id": "c", "agent_id": "a", "scoring_version": "v", "composite": 0.5}
    assert append_store(f, [row]) == 1
    assert append_store(f, [row | {"composite": 0.9}]) == 0  # the same key is never rewritten
    assert load_store(f)["composite"].tolist() == [0.5]


def test_results_reach_the_lab_app_through_the_branch(tmp_path):
    import subprocess

    from snowagent.lab.services import blind_test as app
    from snowagent.ops import blind_test as bt

    def git(cwd, *a):
        return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    origin, work = tmp_path / "origin.git", tmp_path / "work"
    git(tmp_path, "init", "--quiet", "--bare", str(origin))
    git(tmp_path, "init", "--quiet", "-b", "main", str(work))
    git(work, "config", "user.email", "ben@example.org")
    git(work, "config", "user.name", "Ben")
    (work / "README.md").write_text("hi\n")
    git(work, "add", "README.md")
    git(work, "commit", "--quiet", "-m", "init")
    git(work, "remote", "add", "origin", str(origin))
    git(work, "push", "--quiet", "-u", "origin", "main")
    assert bt.RESULTS_FOLDER == app.RESULTS_FOLDER
    assert app.results(work, LIVE) is None
    summary = {"label": bt.LABEL, "season": LIVE, "generated_utc": "2026-12-02T13:00:00+00:00",
               "entries": [{"id": "x", "name": "Omar Balmoral", "cases": 2, "composite": 0.55,
                            "standard_composite": 0.52, "won": 2, "lost": 0}]}
    bt._publish(work, LIVE, summary)
    got = app.results(work, LIVE)
    assert got == summary and git(work, "status", "--porcelain") == ""
    assert app.result_line(got["entries"][0]) == ("2 pit cases so far: 0.550 against 0.520 for standard SNOWPACK "
                                                  "(+0.030), better on 2, worse on 0")
    assert app.result_line({}) == "no pit dug since its freeze has been scored yet"


def test_standard_snowpack_on_hrdps_is_scored_beside_the_frozen_agents(live_lab, tmp_path):
    """ADR-116: the frozen agents keep GFS; standard SNOWPACK on HRDPS weather is scored on the same 72 h cases
    (same case ids) where an HRDPS run exists, and summarised against standard SNOWPACK on GFS."""
    import shutil

    import pandas as pd

    from snowagent.lab.competition.runner import EngineSpec
    from snowagent.ops import blind_test as bt
    from tests.unit.lab_fixtures import write_gfs

    lab0, live, observed = live_lab
    lab = tmp_path / "copy"
    shutil.copytree(lab0, lab)
    issue = pd.Timestamp(f"{live[1][:10]}T00:00Z") - pd.Timedelta(days=2)  # reaches the second live pit
    write_gfs(lab / "checkout", issue.isoformat(), ["bow_summit_plot", "bow_summit"])
    d = lab / "checkout/archive/forecasts/hrdps"
    d.mkdir(parents=True)
    pd.DataFrame([{"run_utc": issue.isoformat(), "lead_h": h, "point": "bow_summit_plot", "tmp2m_k": 268.0,
                   "rh2m_pct": 85.0, "wind10m_ms": 2.0, "wdir10m_deg": 180.0, "pres_pa": 80000.0,
                   "apcp_kgm2": 0.4 * h, "dswrf_jm2": 0.0, "dlwrf_jm2": 3600.0 * 240 * h, "snow_kgm2": 0.4 * h,
                   "model_elev_m": 2100.0 if h == 0 else None} for h in range(49)]).to_csv(
        d / f"hrdps_{issue:%Y%m%d%H}.csv", index=False)
    kw = dict(observed=observed, archive=tmp_path / "archive", lab_root=lab / "lab", repo=lab / "checkout",
              engine=EngineSpec(kind="fake"), publish=False, do_import=False)
    res = bt.run_blind_test(2026, tmp_path / "web", files={"a.json": _entry("Omar Balmoral",
                                                                           "2026-11-01T00:00:00+00:00")}, **kw)
    assert res["scored"] > 0
    store = bt.load_store(tmp_path / "archive" / LIVE / "scores.jsonl")
    hr = store[store["agent_id"] == bt.HRDPS_ID]
    assert len(hr) == 1 and hr["case_type"].iloc[0] == "forecast_h72"
    case = hr["case_id"].iloc[0]
    assert case in set(store[store["agent_id"] == "standard"]["case_id"])  # the same case, scored on GFS too
    summary = json.loads((tmp_path / "web" / "blind_test.json").read_text())
    assert summary["hrdps"]["cases"] == 1 and summary["hrdps"]["standard_composite"] is not None
    assert [e["name"] for e in summary["entries"]] == ["Omar Balmoral"]  # the frozen agent is unchanged
    again = bt.run_blind_test(2026, tmp_path / "web", files={"a.json": _entry("Omar Balmoral",
                                                                             "2026-11-01T00:00:00+00:00")}, **kw)
    assert again["scored"] == 0


def test_an_entry_frozen_with_the_hardness_fix_keeps_its_own_fit_file(tmp_path):
    """ADR-218: the fix is refit as the main model changes; a frozen entry is scored with the file saved at its freeze."""
    from types import SimpleNamespace

    import pytest

    from snowagent.ops.blind_test import FROZEN_FIX, frozen_fix

    on, off = SimpleNamespace(genes={"proc_sw_hardfix": "on"}), SimpleNamespace(genes={"proc_sw_hardfix": "off"})
    assert frozen_fix(tmp_path, "2026-2027", "a", off) is None
    with pytest.raises(FileNotFoundError):
        frozen_fix(tmp_path, "2026-2027", "a", on)
    f = tmp_path / FROZEN_FIX / "2026-2027" / "a.json"
    f.parent.mkdir(parents=True)
    f.write_text("{}")
    assert frozen_fix(tmp_path, "2026-2027", "a", on) == f


def test_an_entry_frozen_with_the_layer_cuts_keeps_its_own_odds_file(tmp_path, monkeypatch):
    """ADR-801: as the hardness fix, for the layer thickness odds; the variables are put back after the scoring."""
    import os
    from types import SimpleNamespace

    import pytest

    from snowagent.ops.blind_test import FROZEN_ODDS, _frozen_files, frozen_odds

    on, off = SimpleNamespace(genes={"col_layer_cuts": "on"}), SimpleNamespace(genes={})
    assert frozen_odds(tmp_path, "2026-2027", "a", off) is None
    with pytest.raises(FileNotFoundError):
        frozen_odds(tmp_path, "2026-2027", "a", on)
    f = tmp_path / FROZEN_ODDS / "2026-2027" / "a.json"
    f.parent.mkdir(parents=True)
    f.write_text("{}")
    assert frozen_odds(tmp_path, "2026-2027", "a", on) == f
    monkeypatch.setenv("SNOWAGENT_HARDFIX", "before")
    monkeypatch.delenv("SNOWAGENT_LAYER_ODDS", raising=False)
    with _frozen_files(f, f):
        assert os.environ["SNOWAGENT_HARDFIX"] == os.environ["SNOWAGENT_LAYER_ODDS"] == str(f.resolve())
    assert os.environ["SNOWAGENT_HARDFIX"] == "before" and "SNOWAGENT_LAYER_ODDS" not in os.environ


def test_the_2026_27_candidate_entry_has_its_frozen_files():
    from pathlib import Path

    for d in ("blind_test_hardfix", "blind_test_layer_odds"):
        assert (Path(__file__).resolve().parents[2] / "config" / d / "2026-2027/process_settle-eca70207d4.json").is_file()


def test_the_2026_27_main_model_entry_has_its_frozen_fit():
    from pathlib import Path

    assert (Path(__file__).resolve().parents[2] / "config/blind_test_hardfix/2026-2027/process_settle-991196ba50.json"
            ).is_file()


def test_a_frozen_fit_file_keys_its_own_predictions(live_lab, tmp_path, monkeypatch):
    """ADR-271 (Antigravity audit 2026-12-21): the prediction cache key holds the hardness-fix file's hash, so an entry
    scored with its frozen file must get a context built after SNOWAGENT_HARDFIX names that file, not the context
    of the current file."""
    from snowagent.lab.competition.runner import EngineSpec
    from snowagent.lab.training import evaluate
    from snowagent.ops import blind_test as bt

    lab, _live, observed = live_lab
    fit = tmp_path / "frozen-fit.json"
    fit.write_text('{"frozen": true}')
    monkeypatch.setattr(bt, "frozen_fix",
                        lambda repo, season, aid, g: fit if g.genes.get("sp_wind_mult") == 0.9 else None)
    seen, real = [], evaluate.evaluate_population

    def spy(todo, genomes, ctx, workers):
        seen.append(json.dumps(ctx.contexts, sort_keys=True, default=str))
        return real(todo, genomes, ctx, workers)

    monkeypatch.setattr(evaluate, "evaluate_population", spy)
    files = {"early.json": _entry("Omar Balmoral", "2026-11-01T00:00:00+00:00", sp_wind_mult=0.8),
             "late.json": _entry("Paulie Windsor", "2026-11-02T00:00:00+00:00", sp_wind_mult=0.9)}
    bt.run_blind_test(2026, tmp_path / "web", files=files, observed=observed, archive=tmp_path / "archive",
                      lab_root=lab / "lab", repo=lab / "checkout", engine=EngineSpec(kind="fake"), publish=False,
                      do_import=False, hrdps=False)
    assert len(seen) == 2 and seen[0] != seen[1]  # two fit files, two prediction contexts
