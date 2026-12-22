"""Model files for past winters, for the InfoEx checks (ADR-280): the main model run on public weather alone.

usage: python scripts/build_infoex_model_files.py OUT_DIR [--years 2012-2024] [--plots a,b] [--workers 4] [--with-pits]

For each plot and winter (season starting in each year of --years) the site's main model runs as the daily update
runs it, but with no restarts from pits unless --with-pits (weather alone is the fair comparison with InfoEx, and
pits may be among the InfoEx records). Writes, in the layout ``snowagent-infoex score --model-dir`` reads:

- ``OUT_DIR/weak_layers/<plot>_<season>.json``: weak layer tracker (ADR-194), from the run's daily profiles;
- ``OUT_DIR/deep_slab/<plot>_<season>.json``: deep slab flags (ADR-251), from the same run;
- ``OUT_DIR/manifest.json``: run id, forcing hash, genome, mode and pit restarts of every file, plus failures.

Uses public weather only (stations, ERA5). No InfoEx data is read or needed. Existing files are kept (rerun-safe).
"""

from __future__ import annotations

import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]


def arg(k: str, d: str) -> str:
    return sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d


def job(a: tuple[str, int, str, bool]) -> tuple[tuple, dict]:
    plot, y, out_s, with_pits = a
    warnings.filterwarnings("ignore")
    out = Path(out_s)
    season = f"{y}-{y + 1}"
    wl, dsf = out / "weak_layers" / f"{plot}_{season}.json", out / "deep_slab" / f"{plot}_{season}.json"
    if wl.is_file() and dsf.is_file():
        return (plot, season), {"status": "cached"}
    import numpy as np

    from snowagent.ops import main_model as mm
    from snowagent.web import deep_slab as ds
    from snowagent.web.weak_layers import season_tracker

    try:
        kw = {} if with_pits else {"observed": out / "no_pits.jsonl"}
        run = mm.run_main_season(plot, y, mm.load_main(ROOT / "config" / "site_main_model.json"), **kw)
        deep = run.pop("_deep_slab", None)
        tr = season_tracker({"site": plot, "season": season, "generated_utc": None, "main": run})
        tr["restarts_used"] = "pits" if with_pits else "none (weather only)"
        wl.write_text(json.dumps(tr, separators=(",", ":"),
                                 default=lambda o: bool(o) if isinstance(o, np.bool_) else float(o)))
        if deep is not None:
            ds.write_season(out / "deep_slab", plot, season, run, deep)
        return (plot, season), {"status": "ok", "mode": run["mode"], "run_id": run["run_id"],
                                "forcing_hash": run["forcing_hash"], "genome_hash": run["genome_hash"],
                                "pit_restarts": run["restarts"]["profile_ids"], "days": len(tr["days"]),
                                "tracks": len(tr["tracks"]), "deep_slab": deep is not None}
    except Exception:  # noqa: BLE001 - one plot-winter never stops the others
        import traceback

        return (plot, season), {"status": "failed", "error": traceback.format_exc()[-800:]}


def main() -> None:
    out = Path(sys.argv[1])
    y0, y1 = (int(v) for v in arg("--years", "2012-2024").split("-"))
    plots = arg("--plots", "bow_summit,goats_eye,simpson,parker_ridge").split(",")
    workers = int(arg("--workers", "4"))
    with_pits = "--with-pits" in sys.argv
    for d in ("weak_layers", "deep_slab"):
        (out / d).mkdir(parents=True, exist_ok=True)
    (out / "no_pits.jsonl").write_text("")
    man_f = out / "manifest.json"
    manifest = json.loads(man_f.read_text()) if man_f.is_file() else {}
    manifest.setdefault("label", "Main model on public weather only, for the InfoEx checks (ADR-280). Research and "
                                 "decision support only, not an avalanche forecast.")
    manifest.setdefault("runs", {})
    todo = [(p, y, str(out), with_pits) for y in range(y0, y1 + 1) for p in plots]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for fu in as_completed([pool.submit(job, t) for t in todo]):
            (plot, season), res = fu.result()
            print(plot, season, res.get("status"), res.get("mode", ""), res.get("error", "")[-300:], flush=True)
            if res["status"] != "cached":
                manifest["runs"][f"{plot}_{season}"] = res
                man_f.write_text(json.dumps(manifest, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
