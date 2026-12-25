"""Records choosing between ways of drawing layers (ADR-897). Every record and model layer here is invented."""

import datetime as dt
import json
from types import SimpleNamespace

import numpy as np
import pytest

from snowagent.infoex import fair, guard, picks, queue, train

WINTERS = [f"{y}-{y + 1}" for y in range(2012, 2020)]
PLOT = "bow_summit"


def _dates(rng, w: str, n: int) -> list[dt.date]:
    return [dt.date(int(w[:4]), 11, 15) + dt.timedelta(days=int(k)) for k in sorted(rng.choice(np.arange(0, 130, 11), n, replace=False))]


def _files(tmp_path, truth: dict, last: str = WINTERS[-1]):
    """Version 0 draws the recorded layers, today's version 1 draws others; the pits like both equally."""
    rng = np.random.default_rng(3)
    winters = [*WINTERS[:-1], last]
    other = {w: _dates(rng, w, 5) for w in winters}

    def entry(t: dict) -> dict:
        return {f"{PLOT}_{w}": [[str(d), "FC", 1.0] for d in t.get(w, [])] for w in winters}

    seen = [w for w in winters if w != WINTERS[0]]
    menu = {"today": 1, "pits": {"A": {w: [4, [240.0, 240.0]] for w in seen}},
            "layers": {"A": [{k: v for k, v in entry(t).items() if k[-9:] in seen} for t in (truth, other)]}}
    (tmp_path / picks.FILE).write_text(json.dumps({"format": 1, "groups": {"A": [WINTERS[0]]}, "menus": {"67": menu}}))
    return tmp_path


@pytest.fixture
def truth():
    rng = np.random.default_rng(1)
    return {w: _dates(rng, w, 5) for w in WINTERS}


def _obs(truth: dict) -> train.Observed:
    return train.Observed({(PLOT, w): [(d, "FC") for d in t] for w, t in truth.items()}, {})


def test_full_trust_is_the_fair_score(truth):
    rng = np.random.default_rng(4)
    rows = [(w, [(d, f) for d, f in zip(truth[w], ("FC", None, "SH", "DH", "FC"), strict=True)],
             [(d, str(rng.choice(["FC", "DH"]))) for d in _dates(rng, w, 4)]) for w in WINTERS]
    rows.append((WINTERS[0], [(truth[WINTERS[0]][0], "FC")], []))
    want = fair.layer_skill([*rows])
    assert picks.skill([(w, o, [(d, k, 1.0) for d, k in m]) for w, o, m in rows]) == pytest.approx(want)


def test_trusting_the_recorded_layers_more_scores_higher(truth):
    def s(right: float, wrong: float) -> float:
        rows = [(w, [(d, "FC") for d in truth[w]],
                 [(d + dt.timedelta(days=4), "FC", right) for d in truth[w]]
                 + [(dt.date(int(w[:4]) + 1, 4, 14), "FC", wrong)]) for w in WINTERS]
        return picks.skill(rows)
    assert s(1.0, 0.5) > s(1.0, 1.0) > s(0.5, 1.0)


def test_records_choose_and_ties_keep_today(tmp_path, truth):
    menu = picks.load(_files(tmp_path, truth) / picks.FILE)["menus"]["67"]
    assert picks.choose(menu, "A", _obs(truth)) == 0
    assert picks.choose(menu, "A", None) == 1
    assert picks.choose(menu, "A", train.Observed({}, {})) == 1


def test_only_version_numbers_leave(tmp_path, truth, monkeypatch):
    files = _files(tmp_path, truth)
    seen = []
    monkeypatch.setattr(train, "observed", lambda *a, **k: _obs(truth))
    ctx = SimpleNamespace(files=files, data={}, settings=None, vault=guard.Vault(tmp_path / "v", "fake"), say=seen.append, settings_out={})
    assert queue.TESTS["picks"].leaves == "settings" and queue.TESTS["picks"].run(ctx) is None
    assert set(ctx.settings_out) == {"pick-67-A"}
    assert ctx.settings_out["pick-67-A"]["version"] == 0 and isinstance(ctx.settings_out["pick-67-A"]["control"], int)
    assert not any(ch.isdigit() for s in seen for ch in s.replace("start 1 of 1", ""))


def test_too_few_records_and_late_winters_stop_it(tmp_path, truth, monkeypatch):
    files = _files(tmp_path, truth)
    monkeypatch.setattr(train, "observed", lambda *a, **k: _obs({w: truth[w] for w in WINTERS[:2]}))
    ctx = SimpleNamespace(files=files, data={}, settings=None, vault=guard.Vault(tmp_path, "fake"), say=print, settings_out={})
    with pytest.raises(guard.VaultError):
        picks.run(ctx)
    assert not ctx.settings_out
    _files(tmp_path, truth, "2023-2024")
    with pytest.raises(guard.VaultError, match="must stay out"):
        picks.load(tmp_path / picks.FILE)
