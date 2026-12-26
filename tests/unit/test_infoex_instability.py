"""InfoEx tools: the instability measure refitted on avalanche days (ADR-886). Invented data only."""

import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from snowagent.infoex import cli, guard, samples, settings
from snowagent.infoex import instability as I

SETS, STEPS = 30, 13


def _pack(tmp_path, last=2021, seed=1):
    """Ten invented winters. Set 0 (Swiss) says nothing; set 7 is the pattern avalanches can be made to follow."""
    rng = np.random.default_rng(seed)
    days = np.array([(w, d) for w in range(last - 9, last + 1) for d in range(47, 228)], "i2")
    n = len(days)
    number = rng.normal(0, 1, (SETS, n))
    credit = rng.integers(60, 190, (SETS, n, STEPS)).astype("u1")
    credit[:, rng.random((n, STEPS)) < 0.2] = 255
    f = tmp_path / I.FILE
    np.savez_compressed(f, format=1, days=days, wx=rng.normal(0, 1, (n, 12)).astype("f4"), number=number.astype("f4"),
                        held=(number + rng.normal(0, 0.3, number.shape)).astype("f4"), credit=credit, bins_cm=np.round(10 * 1.32 ** np.arange(STEPS)),
                        close=np.r_[1.0, rng.random(SETS - 1)], sets=rng.random((SETS, 16)).astype("f4"),
                        signs=np.array(["slab_rho", "step_above", "step_below", "hard", "ratio", "rc", "dh", "crust_below"]), ranges=np.zeros((8, 2)))
    return f


def _days(pack, follow=None, seed=3, strength=1.5):
    rng = np.random.default_rng(seed)
    eta = -2.4 + (strength * pack.number[follow] if follow is not None else 0)
    return I.Days((rng.random(len(pack.winter)) < 1 / (1 + np.exp(-eta))).astype(int), [])


def _settings(tmp_path, exclusions="[]"):
    f = tmp_path / "s.yaml"
    f.write_text(f"fatality_exclusions: {exclusions}\n")
    return settings.load(f)


def _av(day, character="Persistent Slab", size=2.5, cm=60.0, **more):
    return {"date_local": day, "date_occurred": None, "location": "Nowhere", "character": character, "size": size, "slab_cm": cm,
            "layer_grain": None, "layer_name": None, **more}


def test_a_real_pattern_is_found_and_noise_is_not(tmp_path):
    pack = I.load(_pack(tmp_path))
    res = I.judge(pack, _days(pack, 7), draws=200)
    assert res["answer"] == "better" and res["over_swiss"] > 0.1 > max(res["wrong"])
    assert I.judge(pack, _days(pack), draws=200, controls=False)["answer"] != "better"


def test_the_right_layer_counts(tmp_path):
    pack = I.load(_pack(tmp_path))
    rng = np.random.default_rng(0)
    d = rng.choice(len(pack.winter), 60, replace=False)
    step = np.nanargmax(np.nan_to_num(pack.credit[7, d]), 1)  # avalanches broke where set 7 says
    z = I._right_layer(pack, [(int(a), float(pack.bins_cm[s])) for a, s in zip(d, step, strict=True)])
    assert z.argmax() == 7 and z[7] > 5
    assert not I._right_layer(pack, [(1, 50.0)]).any()


def test_a_hidden_winter_never_reaches_its_own_fit(tmp_path):
    """Changing the records of one winter must not change what is said about that winter."""
    pack = I.load(_pack(tmp_path))
    obs = _days(pack, 7)
    obs.slabs = [(i, 50.0) for i in np.flatnonzero(obs.y == 1)]
    winters = I.usable(pack, obs)
    there = pack.winter == 2015
    other = I.Days(np.where(there, 1 - obs.y, obs.y), [(i, cm * (3 if there[i] else 1)) for i, cm in obs.slabs])
    a, b = (I.hidden(pack, o, winters, o) for o in (obs, other))
    for k in a:
        assert np.allclose(a[k][there], b[k][there])
        assert not np.allclose(a[k][~there], b[k][~there])


def test_which_days_count(tmp_path):
    pack = I.load(_pack(tmp_path))
    day = lambda k: dt.date(2016, 1, 1) + dt.timedelta(days=k)  # noqa: E731
    looked = pd.DataFrame({"date_local": [day(k) for k in range(0, 60)]})
    av = pd.DataFrame([_av(day(10)), _av(day(20), size=1.5), _av(day(30), character="Storm Slab"), _av(day(40), character=None),
                       _av(day(51), date_occurred=day(50)), _av(day(55), cm=900.0, size=None)])
    obs = I.observed({"avalanche": av, "weather": looked}, pack, _settings(tmp_path))
    at = {d: v for d, v in zip(pack.dates, obs.y, strict=True)}
    assert [at[day(k)] for k in (8, 9, 10, 11)] == [0, 1, 1, 0]      # the day and the day before
    assert at[day(20)] == at[day(19)] == at[day(40)] == at[day(55)] == I.NOT_SCORED
    assert at[day(30)] == 0                                          # a storm slab day is quiet for buried layers
    assert at[day(50)] == 1 and at[day(51)] == 0                     # when it ran, not when it was reported
    assert at[day(59)] == at[day(80)] == I.NOT_SCORED                # nobody wrote anything down
    assert sorted(cm for _, cm in obs.slabs) == [60.0] * 3


def test_a_listed_day_is_unknown_everywhere(tmp_path):
    pack = I.load(_pack(tmp_path))
    d = dt.date(2016, 1, 11)
    looked = pd.DataFrame({"date_local": [d + dt.timedelta(days=k) for k in range(-5, 6)]})
    st = _settings(tmp_path, "[{date: 2016-01-11, place: Somewhere Else}]")
    at = dict(zip(pack.dates, I.observed({"weather": looked}, pack, st).y, strict=True))
    assert [at[d + dt.timedelta(days=k)] for k in (-2, -1, 0, 1)] == [0, I.NOT_SCORED, I.NOT_SCORED, 0]
    st.fatality_exclusions = None
    with pytest.raises(guard.VaultError):
        I.observed({"weather": looked}, pack, st)


def test_refuses_late_winters_and_too_few_records(tmp_path):
    with pytest.raises(guard.VaultError, match="stay out"):
        I.load(_pack(tmp_path, last=2023))
    pack = I.load(_pack(tmp_path))
    few = I.Days(np.where(pack.winter < 2015, _days(pack, 7).y, 0), [])
    with pytest.raises(guard.VaultError, match="Too few"):
        I.judge(pack, few)


def test_the_command_keeps_everything_in_the_vault(tmp_path):
    f = _pack(tmp_path)
    vault = samples.make(tmp_path / "vault", seasons=tuple(f"{y}-{y + 1}" for y in range(2013, 2021)))
    before = {p for p in tmp_path.rglob("*") if p.is_file()}
    r = CliRunner().invoke(cli.app, ["instability", str(vault), "--file", str(f)])
    assert r.exit_code == 0, r.output
    new = {p for p in tmp_path.rglob("*") if p.is_file()} - before
    assert {p.relative_to(vault).as_posix() for p in new} == {"instability/answer.md", "instability/result.json"}
    text = (vault / "instability" / "answer.md").read_text()
    said = json.loads((vault / "instability" / "result.json").read_text())
    assert "not an avalanche forecast" in text and I.ANSWER[said["answer"]] in text
    assert "avalanche days and" not in r.output and "Score" not in r.output and said["answer"] not in r.output.split()
    r = CliRunner().invoke(cli.app, ["instability", str(vault), "--file", str(f), "--show"])
    assert I.ANSWER[said["answer"]] in r.output


def test_a_real_vault_is_refused_when_an_ai_tool_runs_it(tmp_path, monkeypatch):
    vault = samples.make(tmp_path / "vault")
    (vault / guard.MARKER).write_text('{"kind": "real"}')
    monkeypatch.setenv("CLAUDECODE", "1")
    r = CliRunner().invoke(cli.app, ["instability", str(vault), "--file", str(_pack(tmp_path))])
    assert r.exit_code == 2 and "AI coding agent" in r.output and not (vault / "instability").exists()
