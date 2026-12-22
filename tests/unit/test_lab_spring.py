"""ADR-291 spring retrain tools: rehearsal blind winter, named locked winters in the stability and named-layer checks,
season close, and the blind test's official verdict (ADR-271 pass mark)."""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest

from snowagent.lab.services import spring
from snowagent.lab.training import loop

WINTERS = [f"{y}-{y + 1}" for y in range(1998, 2026)]


def _cases(seasons):
    return [(None, SimpleNamespace(season=s)) for s in seasons]


def test_rehearsal_can_only_move_the_blind_winter_earlier(monkeypatch):
    monkeypatch.delenv(loop.REHEARSAL_BLIND_ENV, raising=False)
    assert loop.blind_from() == loop.BLIND_FROM
    monkeypatch.setenv(loop.REHEARSAL_BLIND_ENV, "2025-2026")
    assert loop.blind_from() == "2025-2026"
    kept = loop.drop_blind(_cases([*WINTERS, "2026-2027"]))
    assert {m.season for _, m in kept} == set(WINTERS[:-1])
    assert not loop.area_season_ok("2025-2026", set())
    for bad in ("2027-2028", "2025-26", "2025-2027"):
        monkeypatch.setenv(loop.REHEARSAL_BLIND_ENV, bad)
        with pytest.raises(ValueError):
            loop.blind_from()


def test_a_rehearsal_names_older_locked_winters_without_tripping_the_guard(monkeypatch):
    monkeypatch.setenv(loop.REHEARSAL_BLIND_ENV, "2025-2026")
    assert loop.lab_locked_winters(_cases([*WINTERS, "2026-2027"])) == ["2022-2023", "2023-2024", "2024-2025"]


def _stability_lab(monkeypatch, seasons):
    from snowagent.lab.benchmark import loader
    from snowagent.lab.competition import runner
    from snowagent.lab.services import stability
    from snowagent.lab.storage import tables

    mans = {f"c{i}": SimpleNamespace(case_id=f"c{i}", site_code="bow", season=s, target_profile_id=f"p{i}",
                                     target_copies=[], case_type=SimpleNamespace(value="next_pit"))
            for i, s in enumerate(seasons)}
    monkeypatch.setattr(stability, "tests_by_profile", lambda paths: {})
    monkeypatch.setattr(stability, "pit_breaks", lambda payloads: [SimpleNamespace(record=lambda: {})])
    monkeypatch.setattr(tables, "read_table", lambda *a, **k: pd.DataFrame({"profile_id": [], "snow_depth_m": []}))
    monkeypatch.setattr(loader, "case_dirs", lambda paths, cs: list(mans))
    monkeypatch.setattr(loader, "read_manifest", lambda d: mans[d])
    monkeypatch.setattr(runner, "select_cases", lambda paths, cs="all", *a, **k: [(d, m) for d, m in mans.items()])
    return stability


def test_the_stability_check_uses_the_named_locked_winters_and_never_the_blind_one(monkeypatch):
    """ADR-291: the stability check picked "the newest three winters by date", so a built 2026-27 would have made
    it lock 2024-27 and count 2023-24 as an open winter."""
    monkeypatch.delenv(loop.REHEARSAL_BLIND_ENV, raising=False)
    stability = _stability_lab(monkeypatch, [*WINTERS, "2026-2027"])
    rows, locked = stability.eligible_cases(SimpleNamespace(profiles=None))
    assert locked == list(loop.LOCKED_TEST_WINTERS)
    assert {r["season"] for r in rows} == set(WINTERS) - set(loop.LOCKED_TEST_WINTERS)
    rows, locked = stability.eligible_cases(SimpleNamespace(profiles=None), include_locked=True)
    assert locked == [] and "2026-2027" not in {r["season"] for r in rows}


def test_the_named_layer_check_uses_the_named_locked_winters(monkeypatch, tmp_path):
    from snowagent.lab.competition import runner
    from snowagent.lab.services import named_layers

    monkeypatch.delenv(loop.REHEARSAL_BLIND_ENV, raising=False)
    cases = _cases([*WINTERS, "2026-2027"])
    df = pd.DataFrame({"season": ["2022-2023", "2026-2027"], "profile_id": ["a", "b"], "tag": ["t", "t"],
                       "formed": ["x", "x"], "case_id": ["c1", "c2"]})
    seen = {}
    monkeypatch.setattr(runner, "select_cases", lambda paths, cs="all", *a, **k: cases)
    monkeypatch.setattr(named_layers, "check_rows", lambda paths, run_id: (df, {}))
    monkeypatch.setattr(named_layers, "summarise", lambda d, labels, locked: seen.update(d=d, locked=locked) or {})
    monkeypatch.setattr(named_layers, "report_lines", lambda res: [])
    res = named_layers.run_named_layer_check(SimpleNamespace(outputs=tmp_path), "r")
    assert res["locked_seasons"] == list(loop.LOCKED_TEST_WINTERS)
    assert list(seen["d"]["season"]) == ["2022-2023"]


def _observed(tmp_path, recs):
    f = tmp_path / "obs.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in recs) + "\n")
    return f


def test_close_fingerprints_the_winter_once_and_verify_finds_changes(tmp_path):
    recs = [{"profile_id": "a", "site_key": "bow", "obs_time_utc": "2025-12-09T20:00:00Z", "layers": [1]},
            {"profile_id": "b", "site_key": "goat", "obs_time_utc": "2026-02-01T20:00:00Z", "layers": [2]},
            {"profile_id": "old", "site_key": "bow", "obs_time_utc": "2025-03-01T20:00:00Z"},
            {"profile_id": "nodate", "site_key": "bow"}]
    obs = _observed(tmp_path, recs)
    out = tmp_path / "close"
    f = spring.close_season("2025-2026", obs, out)
    m = json.loads(f.read_text())
    assert m["pits"] == 2 and m["by_plot"] == {"bow": 1, "goat": 1}
    with pytest.raises(FileExistsError):
        spring.close_season("2025-2026", obs, out)
    assert spring.verify_season("2025-2026", obs, out)["unchanged"]
    recs[1]["layers"] = [3]
    recs.append({"profile_id": "c", "site_key": "bow", "obs_time_utc": "2026-03-01T20:00:00Z"})
    v = spring.verify_season("2025-2026", _observed(tmp_path, [recs[i] for i in (1, 2, 3, 4)]), out)
    assert v == v | {"added": ["c"], "removed": ["a"], "changed": ["b"], "unchanged": False}


@pytest.mark.parametrize("n,diff,won,lost,pub,want", [
    (14, 9.0, 14, 0, 5.0, "inconclusive"),
    (20, 2.5, 11, 9, -0.5, "pass"),
    (20, 2.5, 10, 10, 0.0, "tie"),          # half the cases is not more than half
    (20, 2.5, 11, 9, -1.5, "tie"),          # published too far behind for a pass
    (20, 2.5, 11, 9, None, "pending"),
    (20, -2.0, 5, 15, 0.0, "fail"),
    (20, -1.0, 8, 11, -3.0, "fail"),         # published -3 with more than half lost
    (20, -1.0, 10, 10, -3.0, "tie"),
    (20, 1.9, 15, 5, 3.0, "tie"),
])
def test_the_adr_271_pass_mark(n, diff, won, lost, pub, want):
    assert spring.verdict(n, diff, won, lost, pub)[0] == want


def _store(n=16, gain=0.03, fail_one=True):
    rows = []
    for i in range(n):
        rows.append({"case_id": f"k{i}", "agent_id": "standard", "composite": 0.55, "status": "ok",
                     "site_code": "bow", "scoring_version": "v", "pit_utc": "2026-01-10T00:00:00Z"})
        st = "error" if fail_one and i == 0 else "ok"
        rows.append({"case_id": f"k{i}", "agent_id": "frozen", "composite": 0.55 + gain, "status": st,
                     "site_code": "bow", "scoring_version": "v", "pit_utc": "2026-01-10T00:00:00Z"})
    return rows


def test_failed_cases_count_zero_and_the_verdict_needs_the_published_measure(tmp_path):
    store = pd.DataFrame(_store())
    res = spring.blind_verdict(store, "frozen")
    assert res["cases"] == 16 and res["won"] == 15 and res["lost"] == 1
    assert res["difference"] == pytest.approx(100 * (15 * 0.03 - 0.55) / 16, abs=1e-3)
    pub = pd.DataFrame([{"case_id": f"k{i}", "agent_id": a, "similarity": 0.5}
                        for i in range(16) for a in ("frozen", "standard")])
    good = pd.DataFrame(_store(fail_one=False))
    assert spring.blind_verdict(good, "frozen")["verdict"] == "pending"
    assert spring.blind_verdict(good, "frozen", published=pub)["verdict"] == "pass"
    pub.loc[(pub.case_id == "k0"), "similarity"] = None  # a pit with no typed layer: left out of the published mean
    pub.loc[(pub.case_id == "k1") & (pub.agent_id == "frozen"), "similarity"] = None  # an unreadable forecast: 0
    res = spring.blind_verdict(good, "frozen", published=pub)["published"]
    assert res["cases"] == 15 and res["difference"] == pytest.approx(-100 * 0.5 / 15, abs=1e-3)


def test_the_final_result_waits_for_july_and_is_written_once(tmp_path):
    f = tmp_path / "scores.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in _store(fail_one=False)) + "\n")
    with pytest.raises(ValueError, match="after 2027-07-01"):
        spring.final_result("2026-2027", "frozen", f, tmp_path, today=date(2027, 6, 30))
    res, out = spring.final_result("2026-2027", "frozen", f, tmp_path, today=date(2027, 7, 1))
    assert out.name == "final.json" and res["verdict"] == "pending"
    with pytest.raises(FileExistsError):
        spring.final_result("2026-2027", "frozen", f, tmp_path, today=date(2027, 7, 2))
    with pytest.raises(ValueError, match="past winter"):
        spring.final_result("2026-2027", "frozen", f, tmp_path / "r", rehearsal=True)
    res, _ = spring.final_result("2025-2026", "frozen", f, tmp_path / "r", rehearsal=True, today=date(2026, 1, 1))
    assert res["rehearsal"]


def test_the_hardness_fit_never_reads_locked_or_blind_winters(monkeypatch):
    """ADR-291: the fit script skipped a fixed "2023-2024 and later"; it now follows the training loop's settings."""
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("fhf_spring", Path(__file__).parents[2] / "scripts/fit_hardness_fix.py")
    fhf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fhf)
    monkeypatch.delenv(loop.REHEARSAL_BLIND_ENV, raising=False)
    assert [s for s in [*WINTERS, "2026-2027"] if fhf.skipped(s)] == [*loop.LOCKED_TEST_WINTERS, "2026-2027"]
    monkeypatch.setattr(loop, "LOCKED_TEST_WINTERS", ())
    assert [s for s in [*WINTERS, "2026-2027"] if fhf.skipped(s)] == ["2026-2027"]


def test_the_spring_edit_opens_the_retired_locked_winters_to_checks_but_never_the_blind_one(monkeypatch):
    """ADR-291 rehearsal finding: with `--include-locked` a check still never DRAWS the locked winters, because the
    draw pool reads the lab's named set. The spring step that retires them is the one-line edit LOCKED_SEASONS = 0
    and LOCKED_TEST_WINTERS = (); after it, draws may hold out 2023-26 but still never the blind winter."""
    from snowagent.lab.training import loso

    monkeypatch.delenv(loop.REHEARSAL_BLIND_ENV, raising=False)
    cases = _cases([*WINTERS, "2026-2027"])
    monkeypatch.setattr(loso, "select_cases", lambda paths, *a, **k: cases)
    pool, locked = loso.check_draw_pool(None, None, [*WINTERS, "2026-2027"])
    assert set(locked) == set(loop.LOCKED_TEST_WINTERS) and not set(locked) & set(pool)
    monkeypatch.setattr(loop, "LOCKED_SEASONS", 0)
    monkeypatch.setattr(loop, "LOCKED_TEST_WINTERS", ())
    pool, locked = loso.check_draw_pool(None, None, [s for s in WINTERS])
    assert locked == [] and {"2023-2024", "2024-2025", "2025-2026"} <= set(pool) and "2026-2027" not in pool
