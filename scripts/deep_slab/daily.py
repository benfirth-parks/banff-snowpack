"""The deep slab flags (ADR-251, snowagent.web.deep_slab) on every 18 UTC profile of the site's main model, past
winters. usage: python scripts/deep_slab/daily.py OUT_DIR [--workers 4] [--plots a,b] [--years 2012-2021] [--no-pits]

One JSON per plot and winter: for each day the tool's answers, numbers and sum, and the profile rows it read.
--no-pits runs the model on weather alone (no restarts from pits)."""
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
NO_PITS = "--no-pits" in sys.argv
EMPTY = out / "no_pits.jsonl"


def job(a):
    plot, y = a
    warnings.filterwarnings("ignore")
    f = out / f"{plot}_{y}.json"
    if f.is_file():
        return a, "cached"
    import numpy as np

    from snowagent.ops import main_model as mm
    from snowagent.web import deep_slab as ds

    seen = {}
    orig = mm.step_season

    def patched(wx, times, starts, g, new_ext, site_code, want):
        seen.update(wx=wx, times=times, g=g)
        return orig(wx, times, starts, g, new_ext, site_code, want)
    mm.step_season = patched
    try:
        kw = {"observed": EMPTY} if NO_PITS else {}
        r = mm.run_main_season(plot, y, mm.load_main(Path("config/site_main_model.json")), **kw)
        wx, times, g = seen["wx"], seen["times"], seen["g"]
        pos = {t.strftime("%Y-%m-%dT%H"): i for i, t in enumerate(times)}
        days = {}
        for p in r["nowcast"]:
            if not p["t"].endswith("T18") or not p["L"]:
                continue
            a_ = ds.assess(p["L"], wx.ta, wx.psum, wx.sw, pos[p["t"]], rain_snow_mid_c=float(g["col_rain_snow_mid_c"]),
                           rain_snow_width_k=float(g["col_rain_snow_width_k"]))
            days[p["t"][:10]] = a_ | {"hs": p["hs"], "L": p["L"]}
        f.write_text(json.dumps({"plot": plot, "season": f"{y}-{y + 1}", "mode": r["mode"], "genome": r["genome_hash"],
                                 "run_id": r["run_id"], "forcing_hash": r["forcing_hash"],
                                 "restarts": r["restarts"]["profile_ids"], "tool": ds.VERSION, "days": days},
                                separators=(",", ":"), default=lambda o: bool(o) if isinstance(o, np.bool_) else float(o)))
        return a, f"{len(days)} days ({r['mode']}, {len(r['restarts']['profile_ids'])} pit restarts)"
    except Exception:  # noqa: BLE001
        import traceback
        return a, "FAILED " + traceback.format_exc()[-800:]


if __name__ == "__main__":
    EMPTY.write_text("")
    todo = [(p, y) for y in range(y0, y1 + 1) for p in PLOTS]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for fu in as_completed([pool.submit(job, t) for t in todo]):
            print(*fu.result(), flush=True)
