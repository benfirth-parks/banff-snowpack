"""Regional snowpack map files for the research page (ADR-197), from the region work's column runs.

usage: python scripts/build_region_map.py [--columns scripts/region_terrain/region_columns.json ...]
           [--archive base=data/processed/region_columns.tgz ...] [--terrain data/raw/region_terrain]
           [--out web/research-data/region] [--source TEXT]

Run it again whenever the region model gives new column runs (``region_columns.py run`` + ``pack``); the page
(web/region.html) needs no change. Inputs are read only.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from snowagent.web.region_map import build

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARCHIVES = {"combined_v2": "region_columns_combined_v2_pu.tgz", "combined": "region_columns_combined.tgz", "base": "region_columns.tgz", "height_station": "region_columns_height_station.tgz",
                    "facet_open": "region_columns_facet_open.tgz"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--columns", type=Path, action="append", default=None,
                    help="columns file(s); default region_columns.json plus region_columns_north.json (the north end "
                         "up to Parker Ridge, ADR-289) when present")
    ap.add_argument("--archive", action="append", default=None, metavar="VARIANT=PATH",
                    help="one per model variant; default: the three region_columns*.tgz in data/processed")
    ap.add_argument("--terrain", type=Path, default=ROOT / "data" / "raw" / "region_terrain",
                    help="folder with the 90 m terrain layers (elev_90m.tif etc.); skipped if missing")
    ap.add_argument("--named", type=Path, default=ROOT / "config" / "region_named_columns.json",
                    help="named spots (scripts/region_named_spots.py); their runs go in extra --archive entries")
    ap.add_argument("--roads", type=Path, default=ROOT / "web" / "research-data" / "region" / "roads.geojson")
    ap.add_argument("--model-config", type=Path, default=ROOT / "config" / "site_main_model.json")
    ap.add_argument("--out", type=Path, default=ROOT / "web" / "research-data" / "region")
    ap.add_argument("--source", default=None, help="where the runs came from, e.g. branch and commit")
    a = ap.parse_args()
    if a.archive:
        archives: dict = {}
        for k, v in (s.split("=", 1) for s in a.archive):  # a setting may come in several archives
            archives.setdefault(k, []).append(Path(v))
    else:
        archives = {k: ROOT / "data" / "processed" / f for k, f in DEFAULT_ARCHIVES.items()
                    if (ROOT / "data" / "processed" / f).is_file()}
    cdir = ROOT / "scripts" / "region_terrain"
    columns = a.columns or [p for p in (cdir / "region_columns.json", cdir / "region_columns_north.json") if p.is_file()]
    for c in columns or [cdir / "region_columns.json"]:
        if not c.is_file():
            raise SystemExit(f"{c} missing: it comes with the region work (scripts/region_terrain)")
    if not archives:
        raise SystemExit("no column-run archives found; pass --archive base=PATH")
    model = None
    if a.model_config and Path(a.model_config).is_file():  # traceability (ADR-232)
        from snowagent.ops.main_model import code_version, load_main

        m = load_main(Path(a.model_config))
        model = {"name": m.name, "genome_hash": m.checked_genome().genome_hash, "code_version": code_version()}
    index = build(columns, archives, a.out, a.terrain, a.model_config, a.source, a.named, a.roads, model=model)
    print(f"{len(index['spots'])} spots, {len(index['winters'])} winters, variants: {', '.join(index['variants'])}")


if __name__ == "__main__":
    main()
