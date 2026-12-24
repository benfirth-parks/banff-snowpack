"""ADR-760: raw files to scores in one command: the comparison is exact, and nothing locked or half-built slips in."""

import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from snowagent.lab.services import rebuild as R

ROOT = Path(__file__).resolve().parents[2]


def _scores(**change):
    df = pd.DataFrame([
        {"area": "banff", "mode": "pits", "case_id": "A", "status": "ok", "composite": 0.1 + 0.2, "brier": None,
         "label": "x", "runtime_s": 1.0},
        {"area": "banff", "mode": "hide", "case_id": "A", "status": "ok", "composite": 0.5, "brier": 0.25,
         "label": "x", "runtime_s": 2.0}])
    for k, v in change.items():
        df.loc[0, k] = v
    return R.table(df)


def test_scores_survive_the_file_to_the_last_digit(tmp_path):
    s = _scores()
    R.write_scores(tmp_path / "s.csv.gz", s)
    assert R.read_scores(tmp_path / "s.csv.gz") == s
    assert float(s[("banff", "pits", "A")]["composite"]) == 0.1 + 0.2


def test_run_time_and_label_are_not_scores():
    assert R.compare(_scores(runtime_s=9.0, label="y"), _scores())["verdict"] == "exact"


@pytest.mark.parametrize(("change", "verdict"), [
    ({"composite": 0.3}, "same to rounding"), ({"composite": 0.31}, "different"),
    ({"status": "error"}, "different"), ({"brier": 0.1}, "different")])
def test_any_difference_is_seen(change, verdict):
    c = R.compare(_scores(**change), _scores())
    assert c["verdict"] == verdict and c["values_different"] == 1 and c["examples"]


def test_missing_and_extra_forecasts_fail():
    full, part = _scores(), _scores()
    part.pop(("banff", "hide", "A"))
    assert R.compare(part, full)["verdict"] == "different" and R.compare(part, full)["missing_n"] == 1
    assert R.compare(full, part)["verdict"] == "different" and R.compare(full, part)["extra_n"] == 1
    assert R.compare({}, {})["verdict"] == "different"


def test_only_open_winters_are_scored(monkeypatch):
    seasons = ["2009-2010", "2022-2023", "2023-2024", "2024-2025", "2025-2026", "2026-2027"]
    monkeypatch.setattr("snowagent.lab.competition.runner.select_cases",
                        lambda paths: [(None, SimpleNamespace(case_id=s, season=s)) for s in seasons])
    assert R.open_cases(Path("x")) == seasons[:2]


def test_refuses_to_build_on_earlier_data(tmp_path):
    assert R.leftovers(tmp_path) == []
    (tmp_path / "data/interim/obs").mkdir(parents=True)
    assert R.leftovers(tmp_path) == ["data/interim"]


def _era5(tmp_path, monkeypatch, err):
    from snowagent.lab.services import prepare as P

    cfg = SimpleNamespace(weather=SimpleNamespace(era5_dir=str(tmp_path)))
    monkeypatch.setattr("snowagent.lab.settings.load_lab_config", lambda p: cfg)
    monkeypatch.setattr(P, "restore_era5_bundle", lambda folder, log: 0)
    monkeypatch.setattr(P, "last_pit_months", lambda c, o: {})
    monkeypatch.setattr(P, "era5_months", lambda c, last_pit: [(2010, 1), (2023, 5), (2023, 9), (2026, 10)])
    (tmp_path / "era5_box_201001.npz").write_bytes(b"")
    asked = []
    R.era5(1, False, lambda x: None, fetch=lambda t: asked.append(t[:2]) or (*t[:2], err))
    return asked


def test_weather_fetch_stops_before_the_check_winters(tmp_path, monkeypatch):
    assert _era5(tmp_path, monkeypatch, None) == [(2023, 5)]


def test_a_missing_weather_month_stops_the_rebuild(tmp_path, monkeypatch):
    with pytest.raises(R.RebuildError, match="2023-05"):
        _era5(tmp_path, monkeypatch, "timeout")


def test_refuses_another_model(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"model": {"genome_hash": "0" * 64}}))
    monkeypatch.setattr(R, "REFERENCE", ref)
    with pytest.raises(R.RebuildError, match="write-reference"):
        R.rebuild(tmp_path / "out")


def test_stored_reference_holds_open_winters_and_no_text():
    scores = R.read_scores(ROOT / R.REFERENCE_SCORES)
    ref = json.loads((ROOT / R.REFERENCE).read_text())
    assert R.headline(scores) == ref["headline"]
    assert {v for r in scores.values() for c, v in r.items() if c == "status"} == {"ok"}
    for (_, _, case), row in scores.items():
        year, month = int(case.split("_")[1][:4]), int(case.split("_")[1][4:6])
        assert (year, month) < (2023, 9)
        [float(v) for c, v in row.items() if c != "status" and v]


def test_input_fingerprint_leaves_out_this_winter_and_names(tmp_path):
    old, new = tmp_path / "profiles/2020-2021/a b.pdf", tmp_path / "profiles/2026-2027/c.pdf"
    for p in (old, new):
        p.parent.mkdir(parents=True)
        p.write_bytes(b"x")
    d = R.input_digests(tmp_path)
    assert d["pit files"]["files"] == 1 and "a b" not in json.dumps(d)


def test_report_says_plainly_when_scores_differ():
    new, old = _scores(composite=0.31), _scores()
    rep = {"comparison": R.compare(new, old), "reference": {"headline": R.headline(old)}, "headline": R.headline(new),
           "model": {"name": "M", "genome_hash": "a" * 64}, "commit": "c", "seconds": {"scoring": 60.0},
           "inputs": {"pit files": {"files": 1, "sha256": "s"}}, "software": {"numpy": "2"}}
    text = R.report_text(rep)
    assert "NOT all the same" in text and "banff/pits/A" in text and "not an avalanche forecast" in text
    rep |= {"comparison": R.compare(new, new), "new_reference": True}
    text = R.report_text(rep)
    assert "not checked against anything" in text and "exactly the same" not in text
