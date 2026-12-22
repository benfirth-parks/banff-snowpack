"""Deep slab flag files for the research page (ADR-251), from scripts/deep_slab/daily.py output.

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
NAMES = {"bow_summit": "Bow Summit", "goats_eye": "Goat's Eye", "simpson": "Simpson", "parker_ridge": "Parker Ridge",
         "tak_falls": "Tak Falls"}


def build(daily: Path, out: Path) -> dict:
    for f in sorted(daily.glob("*_*.json")):
        d = json.loads(f.read_text())
        if not d.get("days"):
            continue
        days = [{"t": t, "hs": v["hs"], "a": [None if v["answers"][k] is None else int(bool(v["answers"][k])) for k in ds.KEYS],
                 "layer": v["layer"], "n": v["numbers"]} for t, v in sorted(d["days"].items())]
        ds.write_season(out, d["plot"], d["season"], {"run_id": d["run_id"], "genome_hash": d["genome"],
                                                      "forcing_hash": d["forcing_hash"],
                                                      "restarts": {"profile_ids": d["restarts"]}}, days)
    return ds.write_index(out, NAMES)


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
