"""The blind judging page (ADR-590): only open winters, nothing on the site says which model is which."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from snowagent.ops.deploy import STATIC_FILES

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "web/research-data/blind_judge/cases.json"
KEY = ROOT / "config/blind_judge_key.json"


def test_page_is_published() -> None:
    assert {"judge.html", "judge.js", "research-data/blind_judge/cases.json"} <= set(STATIC_FILES)


def test_only_open_winters_and_nothing_names_the_models() -> None:
    text = CASES.read_text()
    data, key = json.loads(text), json.loads(KEY.read_text())
    assert data["cases"] and data["set"] == key["set"]
    for c in data["cases"]:
        assert c["season"] < "2023-2024"  # no locked winter, no 2026-27 pit
        assert set(c) == {"id", "plot", "season", "date", "pit", "options"}
        assert all(set(o) == {"id", "hs", "layers"} for o in c["options"])
        ids = key["cases"][c["id"]]["options"]
        assert sorted(ids.values()) == ["last_pit", "main", "snowpack"]
        assert {o["id"] for o in c["options"]} == set(ids)
    for word in ("snowpack-era5", "persistence", "last_pit", "Carver", "observer"):
        assert word not in text


def test_tally_keeps_each_persons_last_answer() -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from tally_blind_judge import tally
    finally:
        sys.path.pop(0)
    key = {"set": "s", "cases": {"c1": {"options": {"a": "main", "b": "snowpack", "c": "last_pit"}}}}
    rows = [{"set": "s", "case": "c1", "pick": "a", "rater": "AB", "answered_utc": "1", "close": "close"},
            {"set": "s", "case": "c1", "pick": "b", "rater": "ab ", "answered_utc": "2", "close": "far"},
            {"set": "s", "case": "c1", "pick": "none", "rater": "", "session": "x", "answered_utc": "3"},
            {"set": "old", "case": "c1", "pick": "a", "rater": "CD", "answered_utc": "4"}]
    out = tally(rows, key)
    assert out["answers"] == 2 and out["ignored"] == 1
    assert out["picks"] == {"snowpack": 1, "none": 1}
    assert out["close"] == {"snowpack": {"far": 1}}
