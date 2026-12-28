"""InfoEx tools: the locked instability measure against the test winter's avalanche days (ADR-960). Invented data only."""

import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from snowagent.infoex import cli, guard, samples, settings, spring
from snowagent.infoex import second_judge as J

DAYS = [dt.date(2026, 11, 1) + dt.timedelta(days=k) for k in range(181)]


def _file(tmp_path, ours=None, days=DAYS, season=spring.WINTER, seed=1):
    rng = np.random.default_rng(seed)
    part = {"weather": rng.random(len(days)).tolist(), "ours": (rng.random(len(days)) if ours is None else ours).tolist(),
            "wrong": rng.random((10, len(days))).tolist()}
    f = tmp_path / "infoex-second-judge.json"
    f.write_text(json.dumps({"format": 1, "season": season, "days": [str(d) for d in days], "parts": {"persistent": part, "deep": part}}))
    return f


def _settings(tmp_path, exclusions="[]"):
    f = tmp_path / "s.yaml"
    f.write_text(f"fatality_exclusions: {exclusions}\n")
    return settings.load(f)


def _av(day, character="Persistent Slab", size=2.5, **more):
    return {"date_local": day, "date_occurred": None, "character": character, "size": size, "layer_grain": None, "layer_name": None, **more}


def _records(rows, days=DAYS):
    return {"avalanche": pd.DataFrame(rows), "weather": pd.DataFrame({"date_local": [*days, days[-1] + dt.timedelta(days=1)]})}


def test_which_days_count(tmp_path):
    d = lambda k: DAYS[k]  # noqa: E731
    rows = [_av(d(10)), _av(d(20), size=1.5), _av(d(30), "Storm Slab"), _av(d(40), None), _av(d(51), date_occurred=d(50)),
            _av(d(60), "Deep Persistent Slab"), _av(d(70), None, layer_grain="FC"), _av(d(80), size=None)]
    y = J.avalanche_days(_records(rows), DAYS, _settings(tmp_path))
    p, deep, either = (y[k] for k in J.LINES)
    assert p[8:12].tolist() == [0, 1, 1, 0]                                # the day and the day before
    assert deep[8:12].tolist() == [0, -1, -1, 0] and either[9] == 1        # the other kind makes a day unknown, not quiet
    assert p[59:61].tolist() == [-1, -1] and deep[59:61].tolist() == [1, 1]
    assert [p[69], deep[69], either[69]] == [-1, -1, 1]                    # a persistent layer, kind not written down
    for k in (19, 20, 39, 40, 79, 80):
        assert p[k] == either[k] == -1                                     # too small, or nobody said what or how big
    assert p[30] == 0                                                      # a storm slab day is quiet for buried layers
    assert p[50] == 1 and p[51] == 0                                       # when it ran, not when it was reported
    alone = J.avalanche_days({"weather": pd.DataFrame({"date_local": [d(3)]})}, DAYS, _settings(tmp_path))
    assert (alone["persistent"] == -1).all()                               # a day nobody wrote about is not quiet


def test_a_listed_day_is_unknown_everywhere(tmp_path):
    st = _settings(tmp_path, f"[{{date: {DAYS[30]}, place: Somewhere Else}}]")
    y = J.avalanche_days(_records([_av(DAYS[31])]), DAYS, st)
    assert [y["persistent"][k] for k in (28, 29, 30, 31)] == [0, -1, -1, 1]
    st.fatality_exclusions = None
    with pytest.raises(guard.VaultError):
        J.avalanche_days(_records([]), DAYS, st)


def _y(seed=0, n=24):
    y = np.zeros(len(DAYS), int)
    y[np.random.default_rng(seed).choice(len(DAYS), n, replace=False)] = 1
    return y


def test_a_perfect_number_gets_yes_and_plain_noise_does_not():
    y, rng = _y(), np.random.default_rng(3)
    noise, wrong = rng.random(len(DAYS)), rng.random((10, len(DAYS)))
    good = J.judge(y, DAYS, (noise, noise + y, wrong))
    assert good["answer"] == "yes" and good["ours"] > 0.95 and good["wrong_winters_as_good"] == 0
    same = J.judge(y, DAYS, (noise, noise, wrong))
    assert same["answer"] == "no" and same["gain"] == 0
    assert J.judge(_y(n=4), DAYS, (noise, noise + y, wrong))["answer"] == "too few records"


def test_the_score_is_the_chance_of_the_right_order():
    y = np.array([1, 0, 0, 1, -1, 0])
    j = J.Judge(y, np.arange(6))
    assert j.score(np.array([5, 1, 5, 0, 99, 2.0])) == pytest.approx((1 + 0.5 + 1 + 0) / 6)


def test_the_marks():
    assert J.verdict(0.05, 0.001, 0.1) == "yes"
    assert J.verdict(0.019, 0.001, 0.1) == J.verdict(0.05, 0.0, 0.1) == J.verdict(-0.03, -0.1, 0.02) == "can't tell"
    assert J.verdict(-0.03, -0.1, 0.019) == "no"


def test_a_file_for_another_winter_or_a_broken_one_is_refused(tmp_path):
    with pytest.raises(guard.VaultError, match="not for the 2026-2027"):
        J.load(_file(tmp_path, season="2025-2026"))
    old = [d.replace(year=d.year - 1) for d in DAYS]
    with pytest.raises(guard.VaultError, match="damaged"):
        J.load(_file(tmp_path, days=old))
    f = tmp_path / "x.json"
    f.write_text("[1]")
    with pytest.raises(guard.VaultError, match="could not be read"):
        J.load(f)


def _run(vault, f, *more):
    return CliRunner().invoke(cli.app, ["second-judge", str(vault), "--file", str(f), *more])


def test_the_command_reads_once_and_keeps_everything_in_the_vault(tmp_path):
    f = _file(tmp_path)
    vault = samples.make(tmp_path / "vault", seasons=("2025-2026", spring.WINTER))
    before = {p for p in tmp_path.rglob("*") if p.is_file()}
    r = _run(vault, f)
    assert r.exit_code == 0, r.output
    new = {p for p in tmp_path.rglob("*") if p.is_file()} - before
    assert {p.relative_to(vault).as_posix() for p in new} == {"second-judge/answer.md", "second-judge/result.json"}
    text = (vault / "second-judge" / "answer.md").read_text()
    said = json.loads((vault / "second-judge" / "result.json").read_text())["lines"]
    assert J.ANSWER[said["persistent"]["answer"]] in text and "not an avalanche forecast" in text
    assert "Score" not in r.output and "quiet" not in r.output.lower()
    again = _run(vault, _file(tmp_path, seed=2), "--show")             # another file does not buy a second look
    assert "read once" in again.output and text in again.output
    s = vault / "settings.yaml"
    s.write_text(s.read_text().replace("fatality_exclusions:\n", "fatality_exclusions:\n  - date: 2027-02-02\n"))
    assert "read once" not in _run(vault, f).output                    # a changed fatality list makes it again


def test_a_real_vault_waits_for_july_and_refuses_an_ai_tool(tmp_path, monkeypatch):
    with pytest.raises(guard.VaultError, match="opens on 2027-07-01"):
        spring.may_open(False, dt.date(2027, 6, 30))
    vault = samples.make(tmp_path / "vault")
    (vault / guard.MARKER).write_text('{"kind": "real"}')
    monkeypatch.setenv("CLAUDECODE", "1")
    r = _run(vault, _file(tmp_path))
    assert r.exit_code == 2 and "AI coding agent" in r.output and not (vault / "second-judge").exists()
