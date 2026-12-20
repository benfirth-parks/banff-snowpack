"""The deep slab flags (ADR-246) at the regional map's steep high columns, past winters (ADR-249).
usage: python scripts/deep_slab/region_daily.py OUT_DIR [--workers 4] [--years 2012-2021] [--variant combined_v3]
       [--min-z 2200] [--limit N]

Runs each column as scripts/region_terrain/region_columns.py does (same snowfall rule and open-slope settings) and
reads the tool on every 18 UTC column, with the column's own hourly weather. One JSON per column and winter."""
import json
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "region_terrain"))
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d  # noqa: E731
workers = int(arg("--workers", 4))
y0, y1 = (int(v) for v in arg("--years", "2012-2021").split("-"))
VARIANT = arg("--variant", "combined_v3")
MIN_Z = float(arg("--min-z", 2200))
LIMIT = int(arg("--limit", 0))


def job(a):
    c, y = a
    warnings.filterwarnings("ignore")
    f = out / f"{c['id']}_{y}.json"
    if f.is_file():
        return c["id"], y, "cached"
    try:
        import carver_at_point as cap
        import numpy as np
        import pandas as pd
        import region_columns as rc

        from snowagent.contracts import TerrainUnit
        from snowagent.lab.agents import column as colmod
        from snowagent.ops import main_model as mm
        from snowagent.web import deep_slab as ds

        how, genes = rc.VARIANTS[VARIANT]
        boost = c["boost"] * (float(c.get("wetness", 1.0)) if "wetness" in how else 1.0) \
            + 0.14 * max(c["elev_m"] - c["station_elev_m"], 0.0) / 100.0
        alb = {"col_albedo_refresh_mm": 5.0} if "albedo 5" in genes else {}
        genes = (rc.SLOW if c["tree_share"] < 0.5 else {}) | alb
        end = rc.winter_end(y)
        if not end:
            return c["id"], y, "no weather"
        seen = {"rows": []}
        orig = colmod.run_hours

        def patched(wx, pit, g, ext, plot, horizon):
            seen.update(wx=wx, g=g)
            for col, notes, i in orig(wx, pit, g, ext, plot, horizon):
                if i >= 0 and len(col) and round(float(wx.t[i])) % 24 == seen.get("h18", -1):
                    seen["rows"].append((i, round(col.hs * 100, 1), mm.site_rows(col, g, None)))
                yield col, notes, i
        colmod.run_hours = patched
        # the run's clock starts at its first forcing hour (15 Sep 00 UTC), so 18 UTC is hour 18 of each day
        seen["h18"] = 18
        cap.run_point(c["lat"], c["lon"], c["elev_m"], y, boost, genes=genes or None, unit=TerrainUnit(**c["unit"]),
                      end_date=end)
        wx, g = seen["wx"], seen["g"]
        t0 = pd.Timestamp(f"{y}-09-15", tz="UTC")
        days = {}
        for i, hs, rows in seen["rows"]:
            if hs < 30:
                continue
            a_ = ds.assess(rows, wx.ta, wx.psum, wx.sw, i, rain_snow_mid_c=float(g["col_rain_snow_mid_c"]),
                           rain_snow_width_k=float(g["col_rain_snow_width_k"]))
            day = (t0 + pd.Timedelta(hours=float(wx.t[i]))).strftime("%Y-%m-%d")
            days[day] = {"hs": hs, "answers": a_["answers"], "sum": a_["sum"], "groups": a_["groups"],
                         "layer": a_["layer"], "numbers": a_["numbers"], "L": rows}
        rec = {k: c[k] for k in ("id", "band", "z_band", "steep", "aspect", "elev_m", "tree_share")}
        f.write_text(json.dumps(rec | {"season": f"{y}-{y + 1}", "variant": VARIANT, "boost": round(boost, 3),
                                       "tool": ds.VERSION, "days": days}, separators=(",", ":"),
                                default=lambda o: bool(o) if isinstance(o, np.bool_) else float(o)))
        return c["id"], y, f"{len(days)} days"
    except Exception:  # noqa: BLE001
        import traceback
        return c["id"], y, "FAILED " + traceback.format_exc()[-900:]


if __name__ == "__main__":
    cols = json.loads((HERE.parent / "region_terrain" / "region_columns.json").read_text())
    cols = [c for c in cols if c["steep"] == "steep" and c["elev_m"] >= MIN_Z]
    todo = [(c, y) for y in range(y0, y1 + 1) for c in cols]
    todo = todo[:LIMIT] if LIMIT else todo
    print(len(cols), "columns,", len(todo), "runs", flush=True)
    n = 0
    with ProcessPoolExecutor(max_workers=workers, max_tasks_per_child=8) as pool:  # the forcing caches grow
        for fu in as_completed([pool.submit(job, t) for t in todo]):
            r = fu.result()
            n += 1
            if "FAILED" in r[2] or n % 50 == 0 or n <= 2:
                print(n, *r, flush=True)
