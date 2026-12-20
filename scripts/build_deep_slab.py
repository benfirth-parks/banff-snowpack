"""Deep slab flag files for the research page (ADR-246), from scripts/deep_slab/daily.py output.

usage: python scripts/build_deep_slab.py DAILY_DIR [--out web/research-data/deep_slab] [--preview preview.html]

Writes one compact file per plot and season plus ``index.json`` (the paper's questions and points, the measured
chance table and the page's label). ``--preview`` also writes a stand-alone copy of web/deep-slab.html with the data
inlined.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from snowagent.web import deep_slab as ds

ROOT = Path(__file__).resolve().parents[1]
NAMES = {"bow_summit": "Bow Summit", "goats_eye": "Goat's Eye", "simpson": "Simpson", "parker_ridge": "Parker Ridge"}
CHANCE = Path(ds.__file__).with_name("deep_slab_chance.json")


def build(daily: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    keys = list(ds.POINTS)
    files: dict[str, dict[str, str]] = {}
    for f in sorted(daily.glob("*_*.json")):
        d = json.loads(f.read_text())
        if not d.get("days"):
            continue
        days = [{"t": t, "hs": v["hs"], "a": [None if v["answers"][k] is None else int(bool(v["answers"][k])) for k in keys],
                 "layer": v["layer"], "n": v["numbers"]} for t, v in sorted(d["days"].items())]
        name = f"{d['plot']}_{d['season']}.json"
        (out / name).write_text(json.dumps({"plot": d["plot"], "season": d["season"], "run_id": d["run_id"],
                                            "genome_hash": d["genome"], "forcing_hash": d["forcing_hash"],
                                            "profile_ids": d["restarts"], "tool": d["tool"], "keys": keys,
                                            "days": days}, separators=(",", ":")))
        files.setdefault(d["plot"], {})[d["season"]] = name
    index = {"label": ds.LABEL, "version": ds.VERSION, "reference": ds.REFERENCE,
             "sites": {p: NAMES.get(p, p) for p in files}, "files": files,
             "questions": [{"key": k, "group": g, "points": p, "text": q, "open": k in ds.OPEN} for k, g, p, q in ds.QUESTIONS],
             "bands": {"possible": ds.POSSIBLE, "likely": ds.LIKELY, "trigger_note": ds.TRIGGER_NOTE},
             "chance": json.loads(CHANCE.read_text())}
    (out / "index.json").write_text(json.dumps(index, indent=1))
    return index


def preview(out: Path, index: dict, dest: Path) -> None:
    web = ROOT / "web"
    data = {"research-data/deep_slab/index.json": index}
    for fs in index["files"].values():
        for name in fs.values():
            data[f"research-data/deep_slab/{name}"] = json.loads((out / name).read_text())
    html = (web / "deep-slab.html").read_text()
    html = html.replace('<link rel="stylesheet" href="styles.css">', f"<style>{(web / 'styles.css').read_text()}</style>")
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    html = html.replace('<script src="deep-slab.js"></script>',
                        f"<script>window.DEEP_SLAB_DATA={blob};</script>\n<script>{(web / 'deep-slab.js').read_text()}</script>")
    dest.write_text(html)
    print(f"preview {dest} ({dest.stat().st_size // 1024} KB)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("daily", type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "web" / "research-data" / "deep_slab")
    ap.add_argument("--preview", type=Path, default=None)
    a = ap.parse_args()
    index = build(a.daily, a.out)
    print({p: sorted(s) for p, s in index["files"].items()})
    if a.preview:
        preview(a.out, index, a.preview)


if __name__ == "__main__":
    main()
