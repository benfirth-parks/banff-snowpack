"""The public half of the InfoEx training (ADR-791): starting models, open-winter pit cases and plot-winter weather.

usage: python scripts/build_infoex_training_pack.py OUT_DIR STARTS_DIR PLAN.json [--workers 4]

Run in a checkout whose data/lab and data/lab_jasper are built (scripts/rebuild_scores.sh). STARTS_DIR holds <group>.json and
fix-<group>.json for each group; PLAN.json has groups, free, seeds, rounds, population, survivors, mutation_strength and
crossover_share. No InfoEx data is read or needed. Locked and current winters are left out.
"""

from __future__ import annotations

import json
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import yaml

from snowagent.infoex.train import LAST_OPEN, PACK_FILE

ROOT = Path(__file__).resolve().parents[1]
AREAS = {"banff": "data/lab", "parker": "data/lab_jasper"}
PLOTS = ("bow_summit", "goats_eye", "simpson")
YEARS = range(2012, 2023)


def season(a: tuple[str, int, str]) -> dict | str:
    """One plot-winter's weather as the site's season run reads it."""
    plot, y, out = a
    import warnings

    from snowagent.baseline.run import plot_unit
    from snowagent.baseline.snow_depth import observed_snow_depth, snow_depth_plan
    from snowagent.ops.main_model import PLOT_CODES, column_inputs
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
    from snowagent.web.build import _plot_cfg, season_forcing, station_loader

    warnings.filterwarnings("ignore")
    name = f"{plot}_{y}-{y + 1}"
    try:
        cfg = _plot_cfg(plot)
        p = cfg["plots"][plot]
        pf, start, end, mode = season_forcing(plot, y, None)
        unit = plot_unit(plot, p["lat"], p["lon"], p["elevation_m"])
        smet = build_unit_forcing(pf.data, p["lat"], p["lon"], p["elevation_m"], unit, ForcingConfig()).smet
        smet = smet[(smet.index >= start) & (smet.index <= end)]
        hs = None
        if mode in ("station", "live"):
            hs, _ = snow_depth_plan(observed_snow_depth(p.get("hs_check", []), station_loader(cfg)), smet.index, start, end)
        wx, ref = column_inputs(pf, smet, p, hs)
    except Exception as e:  # noqa: BLE001 - a plot-winter without weather is left out and named
        return f"{name}: {type(e).__name__}: {str(e)[:120]}"
    arr = {k: getattr(wx, k) for k in ("t", "ta", "rh", "vw", "sw", "lw", "psum", "measured", "hs", "dw") if getattr(wx, k) is not None}
    np.savez_compressed(Path(out) / f"{name}.npz", start=str(ref), **arr)
    return {"name": name, "plot": plot, "season": f"{y}-{y + 1}", "code": PLOT_CODES[plot], "mode": mode}


def main() -> None:
    out, starts, plan_f = (Path(x) for x in sys.argv[1:4])
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 4
    from snowagent.lab.benchmark.loader import read_manifest

    plan = json.loads(plan_f.read_text())
    for d in ("starts", "cases", "seasons"):
        (out / d).mkdir(parents=True, exist_ok=True)
    for g in plan["groups"]:
        for f in (f"{g}.json", f"fix-{g}.json"):
            shutil.copy(starts / f, out / "starts" / f)
    cfg = yaml.safe_load((ROOT / "config" / "lab.yaml").read_text())
    for genes in cfg["genome"]["blocks"].values():
        for g in genes:
            if g in plan["free"]:
                genes[g].pop("fixed", None)
    (out / "lab.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))
    shutil.copy(ROOT / "config" / "plot_forcing.yaml", out / "plot_forcing.yaml")  # read beside lab.yaml
    cases = []
    for area, root in AREAS.items():
        for d in sorted((ROOT / root / "benchmark" / "all" / "training").iterdir()):
            m = read_manifest(d) if d.is_dir() else None
            if m is None or getattr(m.case_type, "value", m.case_type) != "forecast_h72":
                continue
            s = str(m.season)
            if s <= LAST_OPEN:
                shutil.copytree(d, out / "cases" / d.name, dirs_exist_ok=True)
                cases.append({"id": d.name, "area": area, "season": s})
    with ProcessPoolExecutor(workers) as pool:
        res = list(pool.map(season, [(p, y, str(out / "seasons")) for p in PLOTS for y in YEARS]))
    print("left out:", [r for r in res if isinstance(r, str)])
    pack = {"format": 1, **plan, "cases": cases, "seasons": [r for r in res if isinstance(r, dict)]}
    (out / PACK_FILE).write_text(json.dumps(pack, indent=1))
    print(len(cases), "cases,", len(pack["seasons"]), "plot-winters")


if __name__ == "__main__":
    main()
