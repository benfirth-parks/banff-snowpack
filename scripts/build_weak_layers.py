"""Weak layer tracker files for the research page (ADR-194), from the main model's site files.

usage: python scripts/build_weak_layers.py [--data web/data] [--out web/research-data/weak_layers]
                                            [--seasons 2025-2026,2026-2027] [--preview preview.html]

Reads ``<data>/sites.json`` and each listed ``*_main.json``; writes one tracker file per plot and season plus
``index.json``. ``--preview`` also writes a stand-alone copy of web/weak-layers.html with the data inlined.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from snowagent.web.weak_layers import build_files

ROOT = Path(__file__).resolve().parents[1]


def preview(out: Path, index: dict, dest: Path) -> None:
    """One HTML file with the page, its style sheet, script and data inlined."""
    web = ROOT / "web"
    data = {"research-data/weak_layers/index.json": index}
    for files in index["files"].values():
        for name in files.values():
            data[f"research-data/weak_layers/{name}"] = json.loads((out / name).read_text())
    html = (web / "weak-layers.html").read_text()
    css = (web / "styles.css").read_text()
    js = (web / "weak-layers.js").read_text()
    html = html.replace('<link rel="stylesheet" href="styles.css">', f"<style>{css}</style>")
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    beside = (web / "weak-beside.js").read_text()
    html = html.replace('<script src="weak-beside.js"></script>', f"<script>{beside}</script>")
    html = html.replace('<script src="weak-layers.js"></script>',
                        f"<script>window.WEAK_LAYERS_DATA={blob};</script>\n<script>{js}</script>")
    html = html.replace('<a href="test-record.html#instability">← Research notes</a>',
                        "Stand-alone preview of the research page's weak layer tracker")
    dest.write_text(html)
    print(f"preview {dest} ({dest.stat().st_size // 1024} KB)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, default=ROOT / "web" / "data")
    ap.add_argument("--out", type=Path, default=ROOT / "web" / "research-data" / "weak_layers")
    ap.add_argument("--seasons", default=None)
    ap.add_argument("--preview", type=Path, default=None)
    a = ap.parse_args()
    index = build_files(a.data, a.out, a.seasons.split(",") if a.seasons else None)
    for line in index.pop("built"):
        print(line)
    if a.preview:
        preview(a.out, index, a.preview)


if __name__ == "__main__":
    main()
