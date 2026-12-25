"""The freeze pieces against the records (ADR-866). Every record and model run here is invented."""

import datetime as dt
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from snowagent.infoex import guard, pieces, samples, settings, train
from snowagent.infoex.cli import app

WINTERS = [f"{y}-{y + 1}" for y in range(2012, 2020)]
PLOTS = ("bow_summit", "goats_eye")


def _days(w: str, rng, n: int) -> list[dt.date]:
    return sorted(dt.date(int(w[:4]), 11, 15) + dt.timedelta(days=int(k)) for k in rng.choice(np.arange(0, 130, 9), n, replace=False))


def _file(tmp, truth: dict, good: set[str], last="2019-2020"):
    """Versions named in ``good`` draw the true layers; the others draw as many on other days."""
    rng = np.random.default_rng(5)
    alls = ["".join(x for x in "HEBC" if x in s) for s in ("", *"HEBC", "HE", "HB", "HC", "EB", "EC", "BC", "HEB", "HEC", "HBC", "EBC", "HEBC")]
    names = {f"{p}_{w}": [p, w] for p in PLOTS for w in [*WINTERS[:-1], last]}

    def run(n: str, ok: bool) -> dict:
        w = names[n][1]
        t = truth.get(w) or _days(w, rng, 5)
        lay = t if ok else [d + dt.timedelta(days=5) for d in t]
        return {"layers": [[str(d), "FC"] for d in lay], "from": f"{w[:4]}-11-01", "hs": [float(i) for i in range(150)]}

    runs = {"rebuild": {v: {n: run(n, v in good) for n in names} for v in alls}}
    runs["run-2-46"] = {v: {n: r for n, r in rs.items() if names[n][1] in WINTERS[:4]} for v, rs in runs["rebuild"].items()}
    for b in ("site", "pick-2", "today-2"):
        runs[b] = {v: {n: run(n, v in good) for n in names} for v in ("E", "HEBC")}
    f = tmp / "freeze-pieces.json"
    f.write_text(json.dumps({"format": 1, "seasons": names, "runs": runs}))
    return f


def _truth() -> dict:
    rng = np.random.default_rng(1)
    return {w: _days(w, rng, 5) for w in WINTERS}


def _obs(truth: dict) -> train.Observed:
    return train.Observed({("bow_summit", w): [(d, "FC") for d in t] for w, t in truth.items()},
                          {("bow_summit", w): {dt.date(int(w[:4]), 12, d): 2.0 * (30 + d) for d in range(1, 28)} for w in WINTERS})


def test_the_score_is_the_trainings_own(tmp_path):
    truth, rng = _truth(), np.random.default_rng(2)
    runs = pieces.load(_file(tmp_path, truth, {"HEBC"}))["rebuild"]
    obs = _obs(truth)
    for k in obs.depth.values():
        for d in k:
            k[d] += rng.normal(0, 15)
    obs.layers[("goats_eye", WINTERS[0])] = [(truth[WINTERS[0]][0], None), (truth[WINTERS[0]][1], "SH")]
    for v in ("", "HEBC"):
        t = pieces.Tally([runs[v]], obs, WINTERS)
        assert t.score(np.ones(len(WINTERS))) == pytest.approx(train.record_score(runs[v], obs, set(WINTERS)))
        some = np.array([1.0, 0, 1, 1, 0, 0, 1, 0])
        assert t.score(some) == pytest.approx(train.record_score(runs[v], obs, {w for w, x in zip(WINTERS, some, strict=True) if x}))


def test_a_winter_counts_the_same_however_many_models_have_it(tmp_path):
    truth = _truth()
    r = pieces.load(_file(tmp_path, truth, {"HEBC"}))["rebuild"]["HEBC"]
    some = {k: v for k, v in r.items() if k[1] in WINTERS[:3]}
    one, more = (pieces.Tally(m, _obs(truth), WINTERS) for m in ([r], [r, some, some]))
    w = np.arange(1.0, len(WINTERS) + 1)
    assert more.n == pytest.approx(one.n) and more.parts(w) == pytest.approx(one.parts(w))


@pytest.mark.parametrize("good, want", [({"HEBC"}, "for"), ({"E"}, "against"), ({"HEBC", "E"}, "can't tell")])
def test_answer_follows_the_records(tmp_path, good, want):
    truth = _truth()
    s = pieces.compare(pieces.load(_file(tmp_path, truth, good)), _obs(truth), draws=200)
    assert s["answer"] == want
    text = pieces.markdown(s)
    assert pieces.ANSWER[want] in text and "nan" not in text and len(s["dropped"]) == 5


def test_verdict():
    assert pieces.verdict(5.0, [1.0, 9.0], 10, 10) == "for" and pieces.verdict(-5.0, [-9.0, -1.0], 0, 10) == "against"
    assert pieces.verdict(5.0, [-1.0, 9.0], 10, 10) == "can't tell" and pieces.verdict(0.5, [0.1, 0.9], 10, 10) == "can't tell"
    assert pieces.verdict(5.0, [1.0, 9.0], 9, 10) == "can't tell"  # one wrong winter's records gave as much


def test_drawing_more_layers_is_not_a_gain_by_itself(tmp_path):
    """The full set draws a layer every 6 days: it meets any records, so the wrong winters' take the gain off."""
    truth = _truth()
    f = _file(tmp_path, truth, set())
    d = json.loads(f.read_text())
    for n, (_, w) in d["seasons"].items():
        for b in ("rebuild", "run-2-46"):
            if n in d["runs"][b]["HEBC"]:
                d["runs"][b]["HEBC"][n]["layers"] = [[str(dt.date(int(w[:4]), 11, 15) + dt.timedelta(days=k)), "FC"] for k in range(0, 130, 6)]
    f.write_text(json.dumps(d))
    row = pieces.compare(pieces.load(f), _obs(truth), draws=200)["rows"][0]
    assert row["gain"] > 5 and row["wrong_winter"] > 5 and abs(row["net"]) < 0.6 * row["gain"]


def test_dropped_layers_are_checked_against_the_records():
    w = WINTERS[:2]
    old = {("bow_summit", x): {"layers": [(dt.date(int(x[:4]), 12, d), "FC") for d in (1, 10, 20)], "hs": {}} for x in w}
    new = {k: {"layers": [r["layers"][0], (dt.date(int(k[1][:4]), 12, 30), "SH")], "hs": {}} for k, r in old.items()}
    obs = train.Observed({k: [(r["layers"][0][0], "FC"), (r["layers"][1][0], "FC")] for k, r in old.items()}, {})
    d = pieces.dropped([(new, old)], obs, pieces.wrong_winters(obs, w), w, np.ones((3, 2)))
    assert (d["kept"], d["dropped"], d["added"]) == (100.0, 50.0, 0.0) and d["kept_less_dropped"] == 50.0
    assert d["reading"] == "drops weaker ones" and d["chance"]["kept"] == 100.0  # the invented winters are alike


def test_wrong_winters_move_every_record_to_this_winters_dates():
    obs = train.Observed({("bow_summit", "2015-2016"): [(dt.date(2016, 2, 29), "FC")], ("bow_summit", "2016-2017"): [(dt.date(2016, 12, 5), "SH")]}, {})
    (o,) = pieces.wrong_winters(obs, ["2015-2016", "2016-2017"])
    assert o.layers == {("bow_summit", "2016-2017"): [(dt.date(2017, 2, 28), "FC")], ("bow_summit", "2015-2016"): [(dt.date(2015, 12, 5), "SH")]}


def test_too_few_winters_give_no_answer(tmp_path):
    truth = _truth()
    s = pieces.compare(pieces.load(_file(tmp_path, truth, {"HEBC"})), _obs({w: truth[w] for w in WINTERS[:3]}), draws=20)
    assert s["answer"] == "no answer" and not s["rows"] and "No answer" in pieces.markdown(s)


def test_a_file_with_a_locked_winter_is_refused(tmp_path):
    with pytest.raises(guard.VaultError, match="2023-2024"):
        pieces.load(_file(tmp_path, {}, set(), last="2023-2024"))


def test_command_says_nothing_about_the_answer_unless_asked(tmp_path):
    v = samples.make(tmp_path / "vault", seasons=tuple(WINTERS))
    f = _file(tmp_path, _truth(), {"HEBC"})
    r = CliRunner().invoke(app, ["pieces", str(v), "--versions", str(f)])
    assert r.exit_code == 0, r.output
    text = (v / "pieces" / "summary.md").read_text()
    answer = json.loads((v / "pieces" / "summary.json").read_text())["answer"]
    assert pieces.ANSWER[answer] in text and "records favour" not in r.output and "records speak" not in r.output and "can't tell" not in r.output
    r = CliRunner().invoke(app, ["pieces", str(v), "--versions", str(f), "--show"])
    assert text in r.output


def test_run_in_a_vault_queue_writes_only_to_its_own_folder(tmp_path):
    _file(tmp_path, _truth(), {"HEBC"})
    said = []
    pwl = pd.DataFrame([{"date_local": d, "burial_date": d, "layer_name": None, "grain": "FC", "location": None} for t in _truth().values() for d in t])
    ctx = SimpleNamespace(data={"pwl": pwl}, settings=settings.Settings(), pack=tmp_path, out=tmp_path / "out", say=said.append)
    out = pieces.run(ctx)
    assert out == tmp_path / "out" / "summary.md" and out.is_file()
    assert json.loads((tmp_path / "out" / "summary.json").read_text())["answer"] == "for" and not any("favour" in x for x in said)
