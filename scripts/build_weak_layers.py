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

from snowagent.web.weak_layers import season_tracker

ROOT = Path(__file__).resolve().parents[1]


def build(data: Path, out: Path, seasons: list[str] | None) -> dict:
    sites = json.loads((data / "sites.json").read_text())
    out.mkdir(parents=True, exist_ok=True)
    index: dict = {"label": None, "sites": {}, "files": {}, "live": None}
    for site in sites["sites"]:
        for s in site["seasons"]:
            f = s.get("main")
            if not f or (seasons and s["season"] not in seasons):
                continue
            src = data / Path(f).relative_to("data") if f.startswith("data/") else data / f
            if not src.is_file():
                print(f"missing {src}")
                continue
            tr = season_tracker(json.loads(src.read_text()))
            name = f"{site['id']}_{s['season']}.json"
            (out / name).write_text(json.dumps(tr, separators=(",", ":")))
            index["sites"][site["id"]] = site["name"]
            index["files"].setdefault(site["id"], {})[s["season"]] = name
            index["label"] = tr["label"]
            if s.get("mode") == "live":
                index["live"] = s["season"]
            print(f"{name}: {len(tr['days'])} days, {len(tr['tracks'])} layers")
    (out / "index.json").write_text(json.dumps(index, indent=1))
    return index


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
    html = html.replace('<script src="weak-layers.js"></script>',
                        f"<script>window.WEAK_LAYERS_DATA={blob};</script>\n<script>{js}</script>")
    html = html.replace('<a href="research.html#instability">← Research notes</a>',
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
    index = build(a.data, a.out, a.seasons.split(",") if a.seasons else None)
    if a.preview:
        preview(a.out, index, a.preview)


if __name__ == "__main__":
    main()
