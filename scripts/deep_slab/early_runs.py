"""Weather-only runs of the site's main model for the early-winter deep slab sign test (ADR-345).
usage: python scripts/deep_slab/early_runs.py OUT_DIR [--workers 4] [--plots a,b] [--years 2012-2021]

One JSON per plot and winter: for each day the precipitation (mm), mean air temperature (C), modelled snow depth
(cm) and the 18 UTC profile rows. No pit is read (the run never restarts from one)."""
import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

warnings.filterwarnings("ignore")
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d  # noqa: E731
workers = int(arg("--workers", 4))
PLOTS = arg("--plots", "bow_summit,goats_eye,simpson,parker_ridge").split(",")
y0, y1 = (int(v) for v in arg("--years", "2012-2021").split("-"))
EMPTY = out / "no_pits.jsonl"


def job(a):
    plot, y = a
    warnings.filterwarnings("ignore")
    f = out / f"{plot}_{y}.json"
    if f.is_file():
        return a, "cached"
    import pandas as pd

    from snowagent.ops import main_model as mm

    seen = {}
    orig = mm.step_season

    def patched(wx, times, starts, g, new_ext, site_code, want):
        seen.update(wx=wx, times=times)
        return orig(wx, times, starts, g, new_ext, site_code, want)
    mm.step_season = patched
    try:
        r = mm.run_main_season(plot, y, mm.load_main(Path("config/site_main_model.json")), observed=EMPTY)
        wx, times = seen["wx"], seen["times"]
        day = pd.DatetimeIndex(times).floor("D")
        psum = pd.Series(wx.psum, index=day).groupby(level=0).sum()
        ta = pd.Series(wx.ta, index=day).groupby(level=0).mean()
        days = {str(d.date()): {"psum": round(float(psum[d]), 2), "ta": round(float(ta[d]), 2)} for d in psum.index}
        for p in r["nowcast"]:
            if p["t"].endswith("T18") and p["t"][:10] in days:
                days[p["t"][:10]] |= {"hs": p["hs"], "L": p["L"]}
        f.write_text(json.dumps({"plot": plot, "season": f"{y}-{y + 1}", "mode": r["mode"], "genome": r["genome_hash"],
                                 "run_id": r["run_id"], "forcing_hash": r["forcing_hash"],
                                 "restarts": r["restarts"]["profile_ids"], "days": days},
                                separators=(",", ":"), default=float))
        return a, f"{len(days)} days ({r['mode']}, {len(r['restarts']['profile_ids'])} pit restarts)"
    except Exception:  # noqa: BLE001
        import traceback
        return a, "FAILED " + traceback.format_exc()[-800:]


if __name__ == "__main__":
    EMPTY.write_text("")
    todo = [(p, y) for y in range(y0, y1 + 1) for p in PLOTS]
    with ProcessPoolExecutor(max_workers=workers, max_tasks_per_child=8) as pool:
        for fu in as_completed([pool.submit(job, t) for t in todo]):
            print(*fu.result(), flush=True)
