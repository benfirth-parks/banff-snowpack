"""InfoEx tools: evolving the SK38-CCL settings against recorded avalanche days (ADR-1025). Invented data only."""

import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from snowagent.infoex import cli, guard, samples, settings
from snowagent.infoex import sk38_evolve as E

SEASONS = ["2020-2021", "2021-2022", "2022-2023", "2023-2024", "2024-2025", "2025-2026"]
N_DAYS, N_ZONES = 60, 4


def _columns(tmp_path, seed=3, seasons=SEASONS):
    """A small invented columns file: four zones, sixty days a winter, columns of ten layers with facets and depth hoar low down."""
    rng = np.random.default_rng(seed)
    a = {k: [] for k in E.LAYER}
    start, kabs, day, zone, n = [], [], [], [], 0
    for r in range(len(seasons) * N_DAYS):
        for z in range(N_ZONES):
            dz = rng.uniform(0.05, 0.3, 10)
            rho = np.sort(rng.uniform(120, 380, 10))
            ci = np.array([2, 2, 2, 2, 2, 0, 2, 0, 1, 1])
            load = (np.cumsum(rho * dz) - rho * dz) * 9.81 * E.COS
            a["dz"].append(dz)
            a["lage"].append(np.log((np.linspace(1, 60, 10) + 1) / 30))
            a["tn"].append(rng.uniform(-1, 0.5, 10))
            a["s0"].append(load * E.SIN * rng.uniform(1.2, 4.0, 10) + 300)
            a["g"].append(np.where(ci == 2, 0.8, 2.0))
            a["tau"].append(load * E.SIN)
            a["sig"].append(load * E.COS)
            a["lrho"].append(np.log(rho / 250))
            a["rr"].append(rho / 917)
            a["ci"].append(ci)
            a["pp"].append(np.arange(10) == 0)
            a["sh"].append(np.zeros(10, bool))
            a["none"].append(np.zeros(10, bool))
            a["sunk"].append(np.arange(10) < 2)
            a["cand"].append(ci != 2)
            start.append(n)
            kabs.append(n + 1)
            day.append(r)
            zone.append(z)
            n += 10
    kind = {"ci": "i1", "pp": bool, "sh": bool, "none": bool, "sunk": bool, "cand": bool}
    u = np.linspace(0, 1, 50)
    f = tmp_path / "columns.npz"
    np.savez(f, format=1, start=start, kabs=kabs, day=day, zone=zone, n_zones=N_ZONES, empty_day=np.zeros(0, int), empty_zone=np.zeros(0, int),
             seasons=np.array(seasons), season_of_day=np.repeat(np.arange(len(seasons)), N_DAYS), doy=np.tile(60 + 2 * np.arange(N_DAYS), len(seasons)),
             weather=rng.normal(size=(len(seasons) * N_DAYS, 3)), peak=0.5, table_u=u, table_c=1 + u,
             **{k: np.concatenate(v).astype(kind.get(k, "f4")) for k, v in a.items()})
    return f


def _settings(tmp_path, exclusions="[]"):
    f = tmp_path / "s.yaml"
    f.write_text(f"fatality_exclusions: {exclusions}\n")
    return settings.load(f)


def _labels(c, x, rng, noise=0.1):
    r = -E.readings(c, x)
    y = np.zeros(len(r), int)
    for w in np.unique(c.season_of_day):
        m = np.flatnonzero(c.season_of_day == w)
        v = r[m] + rng.normal(0, noise * r[m].std(), len(m))
        y[m[np.argsort(v)[-12:]]] = 1
    return y


def test_today_is_the_starting_point_and_settings_move_the_reading(tmp_path):
    c, name = E.load(_columns(tmp_path))
    assert len(name) == 12 and c.today.shape == (len(SEASONS) * N_DAYS,) and np.isfinite(c.today).all()
    assert np.allclose(E.readings(c, E.X0), c.today)
    weaker = E.X0.copy()
    weaker[1] = -1.0                                        # weaker depth hoar
    assert (E.readings(c, weaker) <= c.today + 1e-9).all() and (E.readings(c, weaker) < c.today).any()
    assert c.dates[0] == dt.date(2020, 11, 14) and c.dates[N_DAYS] == dt.date(2021, 11, 14)


def test_a_damaged_or_foreign_file_is_refused(tmp_path):
    with pytest.raises(guard.VaultError):
        E.load(tmp_path / "missing.npz")
    f = tmp_path / "bad.npz"
    f.write_text("not a file")
    with pytest.raises(guard.VaultError):
        E.load(f)


def _av(day, character="Persistent Slab", size=2.0, trigger="Sa", **more):
    return {"date_local": day, "date_occurred": None, "character": character, "size": size, "trigger": trigger, "layer_grain": None, "layer_name": None, **more}


def test_which_days_count(tmp_path):
    days = [dt.date(2025, 12, 1) + dt.timedelta(days=k) for k in range(40)]
    rows = [_av(days[5]), _av(days[10], trigger="Na"), _av(days[15], trigger="Xe", size=3.0), _av(days[20], "Storm Slab"), _av(days[25], size=1.0),
            _av(days[30], trigger="Sr", size=1.5), _av(days[35], trigger=None)]
    data = {"avalanche": pd.DataFrame(rows), "weather": pd.DataFrame({"date_local": [*days, days[-1] + dt.timedelta(days=1)]})}
    y = E.avalanche_days(data, days, _settings(tmp_path))
    h, a = y["human"], y["any"]
    assert h[3:7].tolist() == [0, 1, 1, 0] and a[4] == a[5] == 1           # the day and the day before
    assert [h[10], a[10]] == [-1, 1] and [h[15], a[15]] == [-1, 1]         # natural and explosive: not a person, and not quiet either
    assert h[20] == a[20] == 0                                             # a storm slab day is quiet for buried layers
    assert h[25] == a[25] == -1                                            # too small to count, too real to call quiet
    assert [h[30], a[30]] == [1, -1]                                       # a small one set off by a rider counts for the first line only
    assert [h[35], a[35]] == [-1, 1]                                       # nobody wrote what set it off
    assert E.human("Sa") and E.human("Skier accidental") and E.human("Ma") and not E.human("Na") and not E.human("Xe") and not E.human(None)
    st = _settings(tmp_path, f"[{{date: {days[5]}, place: Somewhere}}]")
    assert E.avalanche_days(data, days, st)["human"][4:6].tolist() == [-1, -1]
    st.fatality_exclusions = None
    with pytest.raises(guard.VaultError):
        E.avalanche_days(data, days, st)


def test_evolution_moves_toward_a_planted_setting_and_never_ends_below_today(tmp_path):
    c, _ = E.load(_columns(tmp_path))
    planted = E.X0.copy()
    planted[1], planted[0] = -1.2, 1.0
    y = _labels(c, planted, np.random.default_rng(1))
    winters = E.usable(y, c.season_of_day)
    assert len(winters) == len(SEASONS)
    start = E.score(-c.today, y, c.season_of_day, winters)
    best, fit = E.evolve(c, y, winters, seed=5, gens=8)
    assert fit >= start + 0.03 and len(best) == E.KEEP
    assert all((x >= E.LOW).all() and (x <= E.HIGH).all() for x in best)
    days = E.together(c, best, [0])
    assert np.isfinite(days[c.season_of_day == 0]).all() and np.isnan(days[c.season_of_day == 1]).all()
    assert E.score(days, y, c.season_of_day, [0]) > E.score(-c.today, y, c.season_of_day, [0])
    nothing = (np.random.default_rng(2).random(len(y)) < 0.2).astype(int)
    _, fit0 = E.evolve(c, nothing, winters, seed=5, gens=2)
    assert fit0 >= E.score(-c.today, nothing, c.season_of_day, winters)      # today's settings are always in the running
    only = E.only(c, [2, 3])
    m = np.isin(c.season_of_day, [2, 3])
    assert np.allclose(E.readings(only, planted)[m], E.readings(c, planted)[m]) and np.isnan(E.readings(only, planted)[~m]).all()


def test_judge_scores_hidden_winters_only_and_says_when_records_are_few(tmp_path):
    c, _ = E.load(_columns(tmp_path))
    planted = E.X0.copy()
    planted[1], planted[0] = -1.2, 1.0
    y = _labels(c, planted, np.random.default_rng(1))
    r = E.judge(c, y, seed=4, gens=6)
    assert r["answer"] in ("yes", "no", "can't tell") and set(r["scores"]) == {"today", "evolved", "chance", "weather", "weather + evolved", "weather + today",
                                                                           "weather + chance"}
    assert r["scores"]["evolved"] > r["scores"]["today"] and r["scores"]["evolved"] > r["scores"]["chance"]
    assert len(r["by_winter"]["evolved"]) == len(SEASONS) and len(r["spread"]) == 12
    few = y.copy()
    few[c.season_of_day > 1] = E.UNKNOWN
    assert E.judge(c, few, seed=4, gens=2)["answer"] == "too few records"
    swapped = E.chance_labels(c, y, list(range(len(SEASONS))))
    assert (swapped[c.season_of_day == 0] == y[c.season_of_day == 1]).all() and (swapped[c.season_of_day == 5] == y[c.season_of_day == 0]).all()


def test_the_command_runs_once_and_keeps_everything_in_the_vault(tmp_path, monkeypatch):
    root = samples.make(tmp_path / "vault", seasons=("2024-2025", "2025-2026"))
    f = _columns(tmp_path, seasons=["2024-2025", "2025-2026"])
    monkeypatch.setattr(E, "GENS", 2)
    monkeypatch.setattr(E, "MIN_WINTERS", 2)
    run = CliRunner().invoke(cli.app, ["sk38-evolve", str(root), "--file", str(f), "--workers", "1", "--show"])
    assert run.exit_code == 0, run.output
    assert "Can SK38-CCL be evolved" in run.output and "not an avalanche forecast" in run.output
    out = root / E.FOLDER
    assert (out / "answer.md").is_file() and json.loads((out / "result.json").read_text())["lead"] in E.LINES
    again = CliRunner().invoke(cli.app, ["sk38-evolve", str(root), "--file", str(f), "--workers", "1"])
    assert again.exit_code == 0 and "run once" in again.output
    if (out / "settings.json").is_file():
        s = json.loads((out / "settings.json").read_text())
        assert len(s["evolved"]) == 12 and all(float(f"{v:.3g}") == v for v in s["evolved"])


def test_settings_leave_once_and_only_after_a_yes(tmp_path):
    root = samples.make(tmp_path / "vault")
    out = tmp_path / "settings.json"
    run = CliRunner().invoke(cli.app, ["sk38-export", str(root), "--out", str(out)])
    assert run.exit_code == 2 and "run sk38-evolve first" in run.output and not out.exists()
    folder = root / E.FOLDER
    folder.mkdir()
    evolved = [0.12345, -0.2, 0.0, 0.31, 0.0, 0.1, 0.05, -2.123456, 5.0, 0.0, 0.2, 0.0]
    (folder / "settings.json").write_text(json.dumps({"line": "human", "names": E.NAMES, "start": E.X0.tolist(), "evolved": evolved, "columns": "abc"}))
    (folder / "result.json").write_text(json.dumps({"lead": "human", "lines": {"human": {"answer": "can't tell", "avalanche_days": 41}}}))
    run = CliRunner().invoke(cli.app, ["sk38-export", str(root), "--out", str(out)])
    assert run.exit_code == 2 and "not yes" in run.output and not out.exists()
    (folder / "result.json").write_text(json.dumps({"lead": "human", "lines": {"human": {"answer": "yes", "avalanche_days": 41}}}))
    inside = CliRunner().invoke(cli.app, ["sk38-export", str(root), "--out", str(root / "x.json")])
    assert inside.exit_code == 2 and not (root / "x.json").exists()
    run = CliRunner().invoke(cli.app, ["sk38-export", str(root), "--out", str(out)])
    assert run.exit_code == 0, run.output
    got = json.loads(out.read_text())
    assert set(got) == {"format", "what", "names", "start", "evolved", "columns"} and got["evolved"][0] == 0.123 and got["evolved"][7] == -2.12
    assert "41" not in out.read_text() and "human" not in out.read_text()
    again = CliRunner().invoke(cli.app, ["sk38-export", str(root), "--out", str(tmp_path / "b.json")])
    assert again.exit_code == 2 and "once" in again.output and not (tmp_path / "b.json").exists()


def test_opening_the_vault_hides_only_the_harmless_notice(tmp_path, capfdbinary):
    import subprocess
    import sys

    script = tmp_path / "fake.py"
    script.write_text("import sys\nsys.stderr.write(\"hdiutil: WARNING: 'hdiutil attach ...' is deprecated. Please use 'diskutil image attach ...' instead.\\n\")\n"
                      "sys.stderr.write('a real problem\\n'); sys.stderr.write('Password: '); sys.stderr.flush(); print('mounted'); sys.exit(int(sys.argv[1]))\n")
    cli._run_quietly([sys.executable, str(script), "0"])
    out, err = capfdbinary.readouterr()
    assert b"deprecated" not in err and b"a real problem" in err and b"Password: " in err and b"mounted" in out
    with pytest.raises(subprocess.CalledProcessError):
        cli._run_quietly([sys.executable, str(script), "3"])
