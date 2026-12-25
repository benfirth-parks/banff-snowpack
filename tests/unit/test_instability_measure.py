"""Our own instability measure (scripts/instability_measure): the pieces that would silently bend a score if wrong."""
import importlib
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parents[2] / "scripts" / "instability_measure"


@pytest.fixture(scope="module")
def mods():
    sys.path.insert(0, str(HERE))
    names = ("features", "measure", "labels")
    saved = {n: sys.modules.pop(n, None) for n in names}
    try:
        yield {n: importlib.import_module(n) for n in names}
    finally:
        sys.path.remove(str(HERE))
        for n in names:
            sys.modules.pop(n, None)
            if saved[n] is not None:
                sys.modules[n] = saved[n]


def test_auc_perfect_reversed_and_tied(mods):
    auc = mods["measure"].auc
    y = np.array([False, False, True, True])
    assert auc(np.array([1.0, 2, 3, 4]), y) == 1.0
    assert auc(np.array([4.0, 3, 2, 1]), y) == 0.0
    assert auc(np.ones(4), y) == 0.5


def test_score_ignores_days_outside_use(mods):
    """The hidden winter must not move the score that evolution sees."""
    M = mods["measure"]
    rng = np.random.default_rng(0)
    winter = np.repeat([1, 2, 3], 50)
    y = rng.random(150) < 0.3
    x = rng.random(150)
    use = winter != 3
    keys = [(y, np.ones(150, bool))]
    before = M.score(x, keys, winter, use)
    x2, y2 = x.copy(), y.copy()
    x2[winter == 3] = 99
    y2[winter == 3] = ~y2[winter == 3]
    assert M.score(x2, [(y2, keys[0][1])], winter, use) == before


def test_signs_move_the_way_the_papers_say(mods):
    M = mods["measure"]
    n = 4
    S = np.zeros((n, len(M.SPOT)), "f4")
    S[:, M.S_["w24"]] = [0, 0, 40, 40]  # two loaded spots-days
    L = np.zeros((n, len(M.LAYER)), "f4")
    L[:, 0] = np.arange(n)
    L[:, M.L_["depth"]] = 0.9
    L[:, M.L_["slab_rho"]] = [150, 300, 150, 300]
    for part in ("persistent", "deep"):
        p = M.Part(part, S, L, np.arange(n), n, 1)
        d = p.days(p.published())
        assert d[1] > d[0] and d[2] > d[0] and d[3] == max(d)


def test_avalanche_words(mods):
    L = mods["labels"]
    assert L.WORDS["dry_loose"].search("several loose dry sluffs")
    assert not L.WET.search("ski cut at Sunshine")  # the ski area, not the sun
    assert L.WET.search("loose wet on solar aspects")
    assert L.WORDS["deep"].search("one stepped down to the ground")
    assert "facet" not in L.NOTHING.sub(" ", "No new avalanches observed today on the facet layer.")


def test_swiss_goals_reward_weak_failed_layers(mods):
    """A number that is high on the failed layer of unstable pits scores 1 on both goals; its opposite scores 0."""
    import swiss

    D = {"pit": np.array([0, 0, 1, 1, 2, 2]), "first": np.array([True, False] * 3), "cls": np.array([1, 2, 3]),
         "sim": np.ones(3, bool)}
    x = np.array([0.9, 0.1, 0.7, 0.2, 0.5, 0.3])
    every = np.ones(3, bool)
    assert swiss.goals(x, D, every) == (1.0, 1.0)
    assert swiss.goals(-x, D, every) == (0.0, 0.0)
    assert swiss.goals(np.zeros(6), D, every) == (0.5, 0.5)


def test_fixed_spring_numbers_read_only_past_winters(mods):
    """The version fixed for spring 2027 was fitted on 2012-13 to 2021-22 and still matches the signs the code reads."""
    import json

    import spring

    z = json.loads((HERE.parents[1] / "config" / "instability_measure_2026-12-25.json").read_text())
    assert z["winters"] == list(range(2012, 2022))
    assert z["signs"] == [c[0] for c in spring.M.BURIED]
    n = len(spring.WX) + 2
    for p in spring.PARTS:
        assert [len(m["coef"]) for m in z["models"][p]["weather"]] == [n, n]
        assert all(len(m["coef"]) == n + 1 and m["coef"][-1] > 0 for m in z["models"][p]["combined"])
    m = z["models"]["deep"]["weather"][0]
    assert 0 < spring.read(m, np.array([m["mean"]]))[0] < 1
