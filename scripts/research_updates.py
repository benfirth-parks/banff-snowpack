"""The research page's "Latest updates" (ADR-340): write a day's entry, list what it should cover, or check the file.

  python scripts/research_updates.py sources [--lab DIR]       changelog headings since the last entry, and the lab
                                                                report folders dated since then (names only)
  python scripts/research_updates.py add --date 2026-12-22 --items items.json
  python scripts/research_updates.py check

``items.json`` is a list, or {"items": [...], "references": [...]}, of {"kind", "text", "verdict", "important",
"source"} in an academic register with published sources cited author-year and listed in full under "references";
kinds model, settings, site, score, check, data, test; verdicts kept, no gain, worse, info, running. The main model's
name, ids and changed settings are added from config/site_main_model.json. Run from the repository root.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from snowagent.web import research_updates as ru  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sources")
    s.add_argument("--lab", type=Path, help="lab report folder (e.g. the project's lab/analysis)")
    a = sub.add_parser("add")
    a.add_argument("--date", type=date.fromisoformat, required=True)
    a.add_argument("--items", type=Path, required=True)
    sub.add_parser("check")
    for p in (s, a, sub.choices["check"]):
        p.add_argument("--file", type=Path, default=ROOT / ru.UPDATES)
    args = ap.parse_args(argv)

    if args.cmd == "sources":
        data = ru.load(args.file)
        since = data.days[0].date if data.days else None
        print(f"last entry: {since or 'none'}")
        for line in ru.changelog_since(since, ROOT / "docs" / "changelog.md"):
            print(f"changelog: {line}")
        if args.lab and args.lab.is_dir():
            for p in sorted(args.lab.iterdir()):
                m = re.search(r"(\d{4}-\d{2}-\d{2})", p.name)
                if m and (since is None or date.fromisoformat(m.group(1)) >= since):
                    print(f"lab report: {p.name}")
        return 0
    if args.cmd == "add":
        raw = json.loads(args.items.read_text())
        items = raw["items"] if isinstance(raw, dict) else raw
        refs = raw.get("references", []) if isinstance(raw, dict) else []
        data = ru.add_day(args.date, items, args.file, main=ROOT / ru.MAIN, prior=ROOT / ru.PREVIOUS,
                          labels=ROOT / ru.LABELS, references=refs)
        d = data.days[[x.date for x in data.days].index(args.date)]
        mm = d.main_model
        print(f"wrote {args.date}: {len(d.items)} items; main model {mm.name} {mm.genome_id}"
              + (f" (changed from {mm.previous_id}, {len(mm.settings_changed)} settings)" if mm.changed else ""))
        return 0
    changes = ru.load_changes(ROOT / ru.CHANGES).changes
    main_id = ru.main_model_note(date.today(), None, ROOT / ru.MAIN, ROOT / ru.PREVIOUS, ROOT / ru.LABELS).genome_id
    if changes[0].genome_id != main_id:
        print(f"{ru.CHANGES}: no before-and-after scores for the main model {main_id}", file=sys.stderr)
        return 1
    data = ru.load(args.file)
    print(f"ok: {len(data.days)} days, latest {data.days[0].date if data.days else 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
