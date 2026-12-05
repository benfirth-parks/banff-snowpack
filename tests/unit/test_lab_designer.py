"""ADR-174: the designer loop's guards (no forbidden winter, exact edits, paired comparison, accept rule)."""

from __future__ import annotations

import pandas as pd
import pytest

from snowagent.lab.designer import core, proposer
from snowagent.lab.designer.score import allowed_season


def test_locked_and_blind_winters_are_never_scored():
    for s in ("2023-2024", "2024-2025", "2025-2026", "2026-2027", "2027-2028"):
        assert not allowed_season(s)
    assert allowed_season("2010-2011") and allowed_season("2022-2023")


def test_apply_edits_needs_one_exact_match():
    files = {
        "snowagent/lab/agents/process.py": "a = 1\nb = 2\n",
        "snowagent/lab/agents/column.py": "c = 3\n",
    }
    out = proposer.apply_edits(
        files, [{"file": "process.py", "old": "b = 2", "new": "b = 5"}]
    )
    assert out == {"snowagent/lab/agents/process.py": "a = 1\nb = 5\n"}
    with pytest.raises(ValueError, match="found 0 times"):
        proposer.apply_edits(files, [{"file": "column.py", "old": "zzz", "new": "y"}])
    with pytest.raises(ValueError, match="unknown file"):
        proposer.apply_edits(files, [{"file": "scoring.py", "old": "a", "new": "b"}])


def _scores(shift: float, check_shift: float = 0.0) -> pd.DataFrame:
    seasons = [f"20{y:02d}-20{y + 1:02d}" for y in range(10, 18)]
    chk = core.check_winters(seasons)
    rows = []
    for s in seasons:
        for k in range(5):
            base = 0.6 + 0.01 * k
            rows.append(
                {
                    "case_id": f"{s}-{k}",
                    "season": s,
                    "site": "BOW",
                    "composite": base + (check_shift if s in chk else shift),
                    "snow_depth": base,
                    "layer_structure": base + (check_shift if s in chk else shift),
                    "critical_layers": base,
                    "uncertainty": base,
                }
            )
    return pd.DataFrame(rows)


def test_check_winters_are_every_fourth():
    seasons = [f"20{y:02d}-20{y + 1:02d}" for y in range(10, 18)]
    assert core.check_winters(seasons) == {"2013-2014", "2017-2018"}


def test_compare_and_accept_rule(tmp_path):
    c = core.compare(_scores(0.0), _scores(0.01))
    assert (
        c["fit_gain"] == pytest.approx(1.0)
        and c["fit_winter_share"] == 1.0
        and c["check_gain"] == 0.0
    )
    c = core.compare(_scores(0.0), _scores(0.01, check_shift=-0.01))
    assert c["check_gain"] == pytest.approx(-1.0)
    ws = core.Workspace(tmp_path, tmp_path / "g.json", parker=False)
    for vid, comp in (
        ("good", {**core.compare(_scores(0.0), _scores(0.01)), "parker_gain": 0.1}),
        ("overfit", {**core.compare(_scores(0.0), _scores(0.01, check_shift=-0.01)), "parker_gain": 0.1}),
        ("no_parker", core.compare(_scores(0.0), _scores(0.01))),
    ):
        ws.record(
            core.Version(
                vid=vid, parent="v000", idea="x", status="scored", vs_parent=comp
            )
        )
        ws.decide(vid)
    v = ws.versions()
    assert v["good"].status == "kept" and v["overfit"].status == "rejected"
    assert v["no_parker"].status == "rejected" and "Parker" in v["no_parker"].reason


def test_parker_must_gain_when_scored(tmp_path):
    ws = core.Workspace(tmp_path, tmp_path / "g.json", parker=False)
    ws.parker = True  # as when data/lab_jasper exists
    good = core.compare(_scores(0.0), _scores(0.01))
    for vid, pg in (("park_up", 0.2), ("park_down", -0.1), ("park_missing", None)):
        c = dict(good) if pg is None else {**good, "parker_gain": pg}
        ws.record(core.Version(vid=vid, parent="v000", idea="x", status="scored", vs_parent=c))
        ws.decide(vid)
    v = ws.versions()
    assert v["park_up"].status == "kept"
    assert v["park_down"].status == "rejected" and v["park_missing"].status == "rejected"
