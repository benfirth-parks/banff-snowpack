"""ADR-456: the usual pit and an earlier real pit beside every score (reporting only)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest
from typer.testing import CliRunner

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.benchmark import builder  # noqa: E402
from snowagent.lab.competition import scoring as S  # noqa: E402
from snowagent.lab.competition.runner import select_cases  # noqa: E402
from snowagent.lab.schemas.benchmark import TargetScope  # noqa: E402
from snowagent.lab.settings import load_lab_config  # noqa: E402
from snowagent.lab.storage.paths import LabPaths  # noqa: E402
from snowagent.lab.training import bars  # noqa: E402
from tests.unit.lab_fixtures import _profile, write_multiseason_lab  # noqa: E402
from tests.unit.test_lab_benchmark import CONFIG  # noqa: E402

SEASONS = ("2019-2020", "2020-2021", "2021-2022", "2022-2023", "2023-2024")


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    root = tmp_path_factory.mktemp("bars")
    cfg = load_lab_config(CONFIG)
    paths = LabPaths(root / "lab")
    write_multiseason_lab(paths.root, root / "checkout", cfg, SEASONS)
    builder.build_cases(paths, cfg, root / "checkout", exclude_flagged=True)
    return cfg, paths


def pit(season: str, t: datetime, n: int = 4, plot: str = "bow_summit") -> bars.Pit:
    p = _profile(f"p-{plot}-{t:%Y%m%d}", t.isoformat(), n, {})
    hs = S.truth_depth(p)
    return bars.Pit(
        season,
        plot,
        t,
        p,
        hs,
        [(ly.top_depth_m / hs, ly.bottom_depth_m / hs, ly.grain_primary, 3.0) for ly in p.layers],
    )


def test_usual_pit_is_the_most_common_grain_by_height_and_month():
    jan = datetime(2020, 1, 10, tzinfo=UTC)
    same = [pit("2019-2020", jan), pit("2020-2021", jan.replace(year=2021))]
    odd = pit("2021-2022", jan.replace(year=2022), n=1)  # one PP layer to the ground: outvoted two to one
    odd = bars.Pit(odd.season, odd.plot, odd.t, odd.profile, odd.hs, odd.layers)
    lys = bars.UsualPit([*same, odd]).layers(1, 2.0)
    assert [x.grain for x in lys] == ["PP", "RG", "FC", "MFcr"]
    assert lys[0].top == 0 and lys[-1].bottom == pytest.approx(2.0)
    assert all(a.bottom == pytest.approx(b.top) for a, b in zip(lys, lys[1:], strict=False))
    assert all(x.hardness_index == 3.0 and x.prob == bars.PROB for x in lys)
    # a month without pits of its own uses the table of all months
    assert [x.grain for x in bars.UsualPit(same).layers(3, 1.0)] == ["PP", "RG", "FC", "MFcr"]


def test_earlier_pit_is_the_newest_of_the_plot_within_two_weeks():
    t = datetime(2020, 1, 20, tzinfo=UTC)
    target = pit("2019-2020", t)
    pool = {
        k: pit("2019-2020", t - timedelta(days=d), plot=plot)
        for k, d, plot in (
            ("old", 20, "bow_summit"),
            ("ten", 10, "bow_summit"),
            ("four", 4, "bow_summit"),
            ("other", 2, "goats_eye"),
            ("same", 0, "bow_summit"),
            ("later", -3, "bow_summit"),
        )
    }
    found, age = bars.earlier_pit(target, pool)
    assert found is pool["four"] and age == 4
    assert bars.earlier_pit(target, {"old": pool["old"], "later": pool["later"]}) is None


def test_a_pit_scored_against_itself_is_all_but_perfect():
    p = pit("2019-2020", datetime(2020, 1, 20, tzinfo=UTC))
    s = S.score_case(bars._as_forecast(p), p.profile, TargetScope.full_profile)
    assert s["snow_depth"] == s["layer_structure"] == s["critical_layers"] == 1.0


def test_bars_never_learn_from_the_scored_locked_or_blind_winter(lab, monkeypatch):
    cfg, paths = lab
    every = select_cases(paths, "all")
    learned: list[set[str]] = []
    real = bars.UsualPit

    def spy(pits):
        learned.append({p.season for p in pits})
        return real(pits)

    monkeypatch.setattr(bars, "UsualPit", spy)
    df, why = bars.score_bars(every, every, cfg.scoring_weights, with_published=False)
    assert why == "not asked for" and set(df["bar"]) <= {"usual", "earlier"}
    assert "2023-2024" in set(df["season"])  # a locked winter can be scored, but nothing learns from it
    assert len(learned) == df["season"].nunique()
    assert all("2023-2024" not in s and len(s) >= 3 for s in learned)
    assert df[df["bar"] == "usual"]["composite"].between(0, 1).all()
    # unscored locked pits are not even opened, and the blind winter gets no bars at all
    opened = []
    truth = bars.scoring_truth
    monkeypatch.setattr(bars, "scoring_truth", lambda d, m: opened.append(m.season) or truth(d, m))
    bars.score_bars([c for c in every if c[1].season == "2020-2021"], every, cfg.scoring_weights, False)
    assert opened and "2023-2024" not in opened
    monkeypatch.setattr(bars, "blind_from", lambda: "2022-2023")
    opened.clear()
    df, _ = bars.score_bars(every, every, cfg.scoring_weights, False)
    assert max(df["season"]) == "2021-2022" and max(opened) == "2021-2022"


def test_beside_pairs_case_by_case_and_says_when_it_could_be_chance():
    ids = [f"c{i}" for i in range(40)]
    b = pd.DataFrame(
        [
            {"case_id": c, "season": f"w{i % 5}", "bar": "usual", "composite": 0.5, "published_sim": 0.6}
            for i, c in enumerate(ids)
        ]
        + [
            {"case_id": c, "season": f"w{i % 5}", "bar": "earlier", "composite": 0.6, "published_sim": None}
            for i, c in enumerate(ids[:10])
        ]
    )
    s = pd.DataFrame(
        [
            {"case_id": c, "agent_id": "a", "composite": 0.65, "published_sim": 0.6 + (-1) ** i * 0.05}
            for i, c in enumerate(ids)
        ]
        + [{"case_id": "no-bar", "agent_id": "a", "composite": 0.0, "published_sim": 0.0}]
    )
    res = bars.beside(s, b)["a"]
    assert (
        res["usual"]["ours"]
        | {
            "cases": 40,
            "score": 65.0,
            "bar": 50.0,
            "difference": 15.0,
            "range90": [15.0, 15.0],
            "resampled": "winters",
        }
        == res["usual"]["ours"]
    )
    assert res["earlier"]["ours"]["cases"] == 10 and "published" not in res["earlier"]
    verdicts = {(r["bar"], r["measure"]): r["verdict"] for r in bars.table({"a": res})}
    assert verdicts[("the usual pit", "our score")] == "ahead"
    assert verdicts[("the usual pit", "published measure")] == "could be chance"
    assert any(
        x.startswith("Main against the usual pit, our score: 65.0 vs 50.0, +15.0")
        for x in bars.lines({"a": res}, {"a": "Main"})
    )
    assert bars.beside(s, b.iloc[:0]) == {} and bars.lines(None) == []


def test_a_check_is_never_stopped_by_the_bars(lab, monkeypatch):
    cfg, paths = lab
    cases = select_cases(paths, "all")
    held = pd.DataFrame([{"case_id": m.case_id, "role": "evolved", "composite": 0.6} for _, m in cases])
    r = bars.for_holdout(paths, held, cfg.scoring_weights)
    assert r["roles"]["evolved"]["usual"]["ours"]["cases"] > 0 and "not used for picking" in r["note"]
    monkeypatch.setattr(bars, "score_bars", lambda *a, **k: 1 / 0)
    assert "ZeroDivisionError" in bars.for_holdout(paths, held, cfg.scoring_weights)["unavailable"]


def test_compete_and_leaderboard_print_the_bars(lab):
    from snowagent.cli import app

    _, paths = lab
    where = ["--data-root", str(paths.root), "--config", str(CONFIG)]
    r = CliRunner().invoke(
        app, ["lab", "compete", "--engine", "fake", "--agents", "persistence", "--run-id", "b1", *where]
    )
    assert r.exit_code == 0 and "against the usual pit, our score" in r.output, r.output
    r = CliRunner().invoke(app, ["lab", "leaderboard", "--run-id", "b1", *where])
    assert r.exit_code == 0 and "against the usual pit, our score" in r.output
    r = CliRunner().invoke(app, ["lab", "bars", "--run-id", "b1", "--no-published", *where])
    assert r.exit_code == 0 and "against the usual pit, our score" in r.output
    assert CliRunner().invoke(app, ["lab", "bars", "--run-id", "nope", *where]).exit_code == 2
