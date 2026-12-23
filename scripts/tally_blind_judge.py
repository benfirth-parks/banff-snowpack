#!/usr/bin/env python
"""Count the answers of the blind judging page (ADR-590): which model was picked as closest, how often.

Download the "blind-judge" form's submissions as CSV from Netlify (Forms tab), then:

    python scripts/tally_blind_judge.py blind-judge.csv

A person's later answer on the same pit replaces the earlier one. Read only.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

KEY = Path("config/blind_judge_key.json")


def tally(rows: list[dict], key: dict) -> dict:
    """{"answers", "ignored", "picks": {model or "none": n}, "by_rater": {...}, "close": {model: {...}}}."""
    last: dict[tuple[str, str], dict] = {}
    ignored = 0
    for r in sorted(rows, key=lambda r: r.get("answered_utc") or ""):
        case = key["cases"].get(r.get("case", ""))
        pick = r.get("pick", "")
        if r.get("set") != key["set"] or case is None or (pick != "none" and pick not in case["options"]):
            ignored += 1
            continue
        who = (r.get("rater") or "").strip().lower() or r.get("session", "")
        last[who, r["case"]] = r | {"model": case["options"].get(pick, "none"), "who": who}
    answers = list(last.values())
    by_rater: dict[str, Counter] = {}
    close: dict[str, Counter] = {}
    for a in answers:
        by_rater.setdefault(a["who"], Counter())[a["model"]] += 1
        if a.get("close"):
            close.setdefault(a["model"], Counter())[a["close"]] += 1
    return {"answers": len(answers), "ignored": ignored, "picks": dict(Counter(a["model"] for a in answers)),
            "by_rater": {k: dict(v) for k, v in by_rater.items()}, "close": {k: dict(v) for k, v in close.items()}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv_file", type=Path)
    ap.add_argument("--key", type=Path, default=KEY)
    a = ap.parse_args()
    with a.csv_file.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    print(json.dumps(tally(rows, json.loads(a.key.read_text())), indent=2))


if __name__ == "__main__":
    main()
