"""InfoEx tools: the pattern finder (ADR-900). Invented records only."""

import datetime as dt
import json

import numpy as np
from typer.testing import CliRunner

from snowagent.infoex import FAKE_MARKER, cli, guard
from snowagent.infoex import patterns as P
from snowagent.infoex import reports as R

SECRET = "ZZ-private-note-ZZ"
MODEL = R.load_model()
WINTERS = sorted({s for _, s in MODEL})
PLOTS = {p for p, _ in MODEL}


def _row(season, found, **kw):
    return {"season": season, "family": "FC", "found": found, "luck": 0.2, "early": False, "late": False, "mild": None, "cold": None,
            "lost": None, "lost_luck": None, "start": None, "sink": None, **kw}


def _on(data):
    return [k for k, f in P.judge(data).items() if f.stands_out]


def test_early_layers_that_are_always_missed_stand_out():
    good = [_row(s, 1.0) for s in WINTERS for _ in range(4)]
    assert _on(good + [_row(s, 0.0, early=True) for s in WINTERS for _ in range(2)]) == ["A"]
    assert _on(good + [_row(s, 1.0, early=True) for s in WINTERS for _ in range(2)]) == []


def test_one_bad_winter_is_not_a_pattern():
    data = [_row(s, 1.0, early=i < 2) for s in WINTERS for i in range(6)]
    for r in data:
        if r["season"] == WINTERS[0]:
            r["found"] = 0.0
    assert _on(data) == []


def test_depth_from_the_start_and_over_time():
    data = [_row(s, 1.0, start=0.3, sink=-0.3) for s in WINTERS for _ in range(3)]
    assert _on(data) == ["G", "J"]
    assert _on([{**r, "start": 0.05, "sink": 0.05} for r in data]) == []


def test_few_records_give_no_answer():
    f = P.judge([_row(s, 0.0, early=True) for s in WINTERS[:3]])
    assert all(x.p is None and not x.stands_out for x in f.values())
    assert "too few records" in P.text(f) and "none stands out" in P.text(f)
    assert P.judge([]).keys() == P.PATTERNS.keys()


def test_rows_from_the_models_own_layers():
    plot, season, t = next((p, s, t) for (p, s), w in MODEL.items() for t in w.tracks
                           if t["weak"] and not t["basal"] and t["buried"].month in (12, 1) and len(t["days"]) > 50)
    w = MODEL[(plot, season)]
    b = t["buried"]
    depths = {d: (z, z) for a in range(7, 60, 7) if (z := w.depth(b, d := b + dt.timedelta(days=a))) is not None and z > 5}
    r = P.rows(R.Records([R.Layer(season, b, "FC", {plot}, depths, max(t["days"]))], 0, [], {}), MODEL)[0]
    assert r["found"] == 1.0 and 0 <= r["luck"] < 1 and r["lost"] == 0.0
    assert abs(r["start"]) < 1e-9 and abs(r["sink"]) < 1e-9


def test_leap_day_and_winter_order():
    assert P._same_date(dt.date(2016, 2, 29), "2015-2016", "2016-2017") == dt.date(2017, 2, 28)
    assert P._same_date(dt.date(2015, 12, 5), "2015-2016", "2012-2013") == dt.date(2012, 12, 5)
    assert P._before(dt.date(2015, 12, 14), P.EARLY) and not P._before(dt.date(2016, 1, 3), P.EARLY)
    assert not P._before(dt.date(2016, 2, 15), P.LATE) and P._before(dt.date(2015, 11, 3), P.LATE)


def _vault(tmp, exclusions="[]"):
    v = tmp / "vault"
    (v / "incoming").mkdir(parents=True)
    (v / guard.MARKER).write_text(json.dumps({"kind": "fake-samples"}))
    (v / "settings.yaml").write_text(f"fatality_exclusions: {exclusions}\nlocations: {{Plot A: bow_summit}}\n")
    head = "uuid,pwlUUID,locations,obDate,comment,crystalType,crystalType2,depthMax,depthMin,pwl,status"
    rng, rows = np.random.default_rng(1), []
    for s in [*WINTERS, "2024-2025"]:
        y = int(s[:4])
        held = sorted({t["buried"] for p in PLOTS for t in MODEL.get((p, s), R.Winter("", {}, [], {}, [], {})).tracks
                       if t["weak"] and not t["basal"] and dt.date(y, 12, 20) <= t["buried"] <= dt.date(y + 1, 3, 1)})
        early = [dt.date(y, 11, 1) + dt.timedelta(days=int(i)) for i in rng.choice(40, 4, replace=False)]
        away = [d for d in early if all(abs((d - t["buried"]).days) > 4 for p in PLOTS if (p, s) in MODEL for t in MODEL[(p, s)].tracks)]
        for i, b in enumerate(held + away):
            rows += [f"q{len(rows)},L{s}{i},Region,{b + dt.timedelta(days=k)},{SECRET},FC,,60,50,{b:%b} {b.day} {b.year},Active" for k in (7, 14)]
    text = f"{FAKE_MARKER}\n\n****pwlAssessment****\n{head}\n" + "\n".join(rows) + "\n"
    (v / "incoming" / "operationData.csv").write_text(text)
    return v


def test_from_the_vault_the_answer_stays_inside(tmp_path, monkeypatch):
    v = _vault(tmp_path)
    monkeypatch.chdir(tmp_path)
    before = set(tmp_path.rglob("*"))
    r = CliRunner().invoke(cli.app, ["patterns", str(v), "--no-read"])
    assert r.exit_code == 0, r.output
    new = [p for p in tmp_path.rglob("*") if p not in before]
    assert new and all((v / "patterns") in [p, *p.parents] for p in new)
    text = next(p for p in new if p.is_file()).read_text()
    line = next(x for x in text.splitlines() if x.startswith("A  "))
    assert "STANDS OUT" in line and SECRET not in text and "2024" not in text.replace("2023-24", "")
    assert "STANDS OUT" not in r.output and "ANSWER" not in r.output  # the screen says nothing unless it is opened
    r = CliRunner().invoke(cli.app, ["patterns", str(v), "--last"])
    assert r.exit_code == 0 and "WHAT YOU CAN PASS ON" in r.output


def test_fatality_list_is_needed(tmp_path):
    v = _vault(tmp_path)
    (v / "settings.yaml").write_text("fatality_exclusions:\n")
    r = CliRunner().invoke(cli.app, ["patterns", str(v)])
    assert r.exit_code == 2 and "fatality_exclusions" in r.output
    assert not (v / "patterns").exists()


def test_an_error_does_not_quote_a_record(tmp_path, monkeypatch):
    monkeypatch.setattr(P, "judge", lambda *a: (_ for _ in ()).throw(ValueError(SECRET)))
    r = CliRunner().invoke(cli.app, ["patterns", str(_vault(tmp_path))])
    assert r.exit_code == 2 and "ValueError at" in r.output and SECRET not in r.output
