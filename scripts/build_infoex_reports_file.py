"""Public file for ``snowagent-infoex reports`` (ADR-898): the site model's past winters on weather alone.

usage: python scripts/build_infoex_reports_file.py TRAINING_PACK_DIR OUT.json.gz [--workers 4]

For each plot and open winter in the training pack (2012-13 to 2022-23) the site's main model runs with no pit restarts. Kept: every
followed layer with its depth each day, how deep each earlier day's snow surface sits, the snow depth, and the daily weather.
Public weather only: no InfoEx record is read or needed. Research and decision support only, not an avalanche forecast.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def job(a: tuple[str, dict]) -> dict:
    import warnings

    from snowagent.infoex.train import load_season, season_run
    from snowagent.ops.main_model import load_main

    warnings.filterwarnings("ignore")
    pack, s = a
    f = Path(pack) / "seasons" / f"{s['name']}.npz"
    season = load_season(f)
    model = load_main(ROOT / "config" / "site_main_model.json")
    run = season_run(season, s["code"], model.checked_genome())
    days, cm = run["marks"]["days"], run["marks"]["cm"]
    wx, times = season["wx"], season["times"]
    w = pd.DataFrame({"ta": wx.ta, "mm": wx.psum, "vw": wx.vw}, index=times)
    d = w.resample("D").agg({"ta": ["mean", "max"], "mm": "sum", "vw": "mean"})
    d.columns = ["t_mean", "t_max", "mm", "wind"]
    return {"plot": s["plot"], "season": s["season"], "weather": s["mode"], "weather_hash": hashlib.sha256(f.read_bytes()).hexdigest()[:16],
            "sensor": bool(wx.hs is not None and np.isfinite(wx.hs).any()),
            "days": [x.isoformat() for x in days],
            "marks": [[round(float(v), 1) for v in cm[i, : i + 1]] for i in range(len(days))],
            "hs": {k.isoformat(): round(v, 1) for k, v in run["hs"].items()},
            "tracks": [{"kind": t["kind"], "basal": bool(t["basal"]), "weak": bool(t["weak"]), "buried": t["buried"].isoformat(),
                        "days": {k.isoformat(): [round(float(v[0]), 1), round(float(v[1]), 1)] for k, v in t["days"].items()}}
                       for t in run["tracks"]],
            "daily": {k.date().isoformat(): [round(float(x), 1) for x in r] for k, r in zip(d.index, d.to_numpy(), strict=True)}}


def main() -> None:
    from snowagent.ops.main_model import code_version, load_main

    pack, out = Path(sys.argv[1]), Path(sys.argv[2])
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 4
    seasons = json.loads((pack / "pack.json").read_text())["seasons"]
    model = load_main(ROOT / "config" / "site_main_model.json")
    with ProcessPoolExecutor(workers) as pool:
        runs = list(pool.map(job, [(str(pack), s) for s in seasons]))
    data = {"format": 1, "label": "Site model on public weather only. Decision support research, not an avalanche forecast.",
            "model": model.name, "genome_hash": model.checked_genome().genome_hash, "code_version": code_version(), "profile_ids": [], "runs": runs}
    with gzip.open(out, "wt") as fh:
        json.dump(data, fh, separators=(",", ":"))
    print(len(runs), "plot-winters", f"{out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
