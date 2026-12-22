"""One check of a chosen blend on this winter's pits (2026-27, blind: check only, never to choose).

Same pits, spot matching and map profiles as ``snowagent obs region-check``; the map's profile is scored as drawn, as
the plain guess, and blended with the tables fitted on all training winters (blend_pits.py report).

Usage: blend_live_check.py --kind B2 --live <live dir> --root <checkout holding archive/ and observations/>
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import region_blend as rb  # noqa: E402

from snowagent.obs import region_check as rc  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--kind", required=True)
ap.add_argument("--live", required=True)
ap.add_argument("--root", required=True)
ap.add_argument("--season", default="2026-2027")
a = ap.parse_args()
root = Path(a.root)
tabs = json.loads(Path("data/raw/region_terrain/blend_tables.json").read_text())
table = {tuple(json.loads(k)): v for k, v in tabs[a.kind].items()}
g2 = {tuple(json.loads(k)): v for k, v in tabs["G2"].items()}
_, spots = rc.load_live(Path(a.live))
snaps = rc.load_snapshots(root / "archive/region_live", a.season)
files = sorted((root / "observations/transcriptions" / a.season).glob("*.json"))
files += sorted((root / "observations/min_profiles" / a.season).glob("*.json"))
rows = []
for f in files:
    tr = json.loads(f.read_text())
    if not tr.get("readable", True) or not tr.get("is_snow_profile", True):
        continue
    h, t = tr.get("header") or {}, rc.pit_time(tr)
    if h.get("lat") is None or h.get("lon") is None or t is None:
        continue
    flat = (h.get("slope_deg") == 0) if h.get("slope_deg") is not None else None
    m = rc.match_spot(float(h["lat"]), float(h["lon"]), h.get("elevation_m"), h.get("aspect"), flat, spots)
    prof = rc.nearest_profile(m["spot"], t, snaps) if m["km"] <= rc.MAX_KM else None
    if prof is None:
        continue
    lay = prof["layers"]
    for name, x in (("map", lay), ("plain guess", rb.plain_guess(lay)), ("learned guess", rb.apply("G2", g2, lay, t.month)),
                    ("blend", rb.apply(a.kind, table, lay, t.month, g2 if a.kind == "B4" else None))):
        c = rc.compare_pit(tr, x)
        w = c.get("weak_layers") or {}
        rows.append({"pit": f.stem[:38], "v": name, "match": c.get("layer_type_match"), "weak_pit": w.get("pit"),
                     "found": w.get("found"), "extra": w.get("map_extra"), "crust_pit": c["crusts"]["pit"] if "crusts" in c else None,
                     "crust_map": c["crusts"]["map"] if "crusts" in c else None})
d = pd.DataFrame(rows).dropna(subset=["match"])
pd.set_option("display.width", 200)
print(d.pivot_table(index="pit", columns="v", values="match").round(2).to_string())
print(d.groupby("v").match.mean().round(3).to_string())
print(d.groupby("v")[["weak_pit", "found", "extra", "crust_pit", "crust_map"]].sum().to_string())
