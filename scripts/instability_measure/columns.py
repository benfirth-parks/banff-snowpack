"""Our own instability measure, step 1: daily snow columns at steep start-zone spots, every element with its numbers.
usage: python scripts/instability_measure/columns.py OUT_DIR [--workers 4] [--years 2012-2021] [--repeat 0]
elsewhere: --columns SPOTS_JSON --era5 WEATHER_DIR [--short-end MM-DD, for a winter whose weather stops before March]

Runs the site's main snowpack model at the regional map's steep columns (2,200 to 2,800 m, eight aspects, three
west-to-east bands; scripts/region_terrain/region_columns.json) with the regional snowfall rule (combined_v3), and keeps
the 18 UTC column of each day from November to April plus the spot's hourly weather. One .npz per spot and winter.
Decision support research only, not an avalanche forecast."""
import json
import sys
import time
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

warnings.filterwarnings("ignore")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "region_terrain"))
arg = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d  # noqa: E731
CLASSES = ["PP", "DF", "RG", "FC", "DH", "SH", "MF", "IF", "MFcr"]
FIELDS = ["day", "top", "dz", "rho", "hard", "load", "age", "T", "gbar", "cls", "tau", "sk38", "rc", "pu", "wet_h"]


def job(a):
    c, y, out, era5, short = a
    f = out / f"{c['id']}_{y}.npz"
    if f.is_file():
        return c["id"], y, "cached"
    warnings.filterwarnings("ignore")
    try:
        import carver_at_point as cap
        import numpy as np
        import pandas as pd
        import region_columns as rc

        from snowagent.contracts import TerrainUnit
        from snowagent.lab.agents import column as colmod
        from snowagent.lab.agents import fastcol
        from snowagent.lab.agents.common import hardness_from_density
        from snowagent.lab.services import instability as ins
        from snowagent.lab.services.column_stability import shear_strength, sk38

        how, genes = rc.VARIANTS["combined_v3"]
        boost = c["boost"] * (float(c.get("wetness", 1.0)) if "wetness" in how else 1.0) \
            + 0.14 * max(c["elev_m"] - c["station_elev_m"], 0.0) / 100.0
        genes = (rc.SLOW if c["tree_share"] < 0.5 else {}) | {"col_albedo_refresh_mm": 5.0}
        end = rc.winter_end(y, era5) or (short and f"{y + 1}-{short} 23:00")
        if not end:
            return c["id"], y, "no weather"
        t0 = pd.Timestamp(f"{y}-09-15", tz="UTC")
        rows, wxs = [], {}

        def read(col, g, day):
            n = len(col)
            i = np.arange(n - 1, -1, -1)
            dz, rho = col.dz[i].astype(float), col.rho[i].astype(float)
            cl = [col.cls[k] for k in i]
            age, T = col.age[i].astype(float), col.T[i].astype(float)
            hard = np.clip([1.0 if k == "SH" else hardness_from_density(r) + (g["col_hard_facet_offset"] if k in ("FC", "DH")
                            else 0.0) for k, r in zip(cl, rho, strict=False)], 1.0, 6.0)
            hard = np.where(np.array(cl) == "MFcr", np.maximum(hard, colmod.CRUST_MIN_HARD), hard)
            top = np.concatenate([[0.0], np.cumsum(dz)[:-1]])
            load = np.concatenate([[0.0], np.cumsum(rho * dz)[:-1]])
            sig = (np.cumsum(rho * dz) - 0.5 * rho * dz) * 9.81 / 1000 * np.cos(np.radians(38)) ** 2
            hs = float(dz.sum())
            tau = np.array([shear_strength(k, float(r), float(s), age_d=float(q) / 24, depth_m=float(d), hs_m=hs,
                                           thick_m=float(z), temp_c=float(t))[0]
                            for k, r, s, q, d, z, t in zip(cl, rho, sig, age, top, dz, T, strict=False)])
            sk = np.array(sk38(dz, rho, cl, age_h=age, temp_c=T), float)
            gs, _ = ins.estimate_grains([ins.CARVER_KEY.get(k) for k in cl], age, None)
            crk = ins.rc_flat(dz, rho, np.asarray(gs, float), tau)
            pu = np.full(n, np.nan)  # the Swiss number, removed (ADR-1001); the July 2027 tests run from their own locked commit
            return np.column_stack([np.full(n, day), top, dz, rho, hard, load, age, T, col.gbar[i], [CLASSES.index(k) for k in cl],
                                    tau, sk, crk, pu, col.wet_h[i]]).astype("f4")

        orig_run_at = fastcol.run_at

        def run_at(wx, pit, g, ext, plot, horizon, _read):
            idx = pd.DatetimeIndex(t0 + pd.to_timedelta(np.asarray(wx.t, float), unit="h"))
            want = [k for k in range(len(idx)) if idx[k].hour == 18 and idx[k].month in (11, 12, 1, 2, 3, 4)]
            hs, cols = orig_run_at(wx, pit, g, ext, plot, horizon, want)
            for col, k in cols:
                if len(col) and col.hs >= 0.2:
                    rows.append(read(col, g, (idx[k] - t0).days))
            wxs.update(t=np.asarray(wx.t, "f4"), ta=np.asarray(wx.ta, "f4"), vw=np.asarray(wx.vw, "f4"),
                       psum=np.asarray(wx.psum, "f4"), sw=np.asarray(wx.sw, "f4"), rh=np.asarray(wx.rh, "f4"),
                       hs=np.asarray(hs, "f4"))
            return hs, []

        fastcol.run_at = run_at
        try:
            cap.run_point(c["lat"], c["lon"], c["elev_m"], y, boost, genes=genes, unit=TerrainUnit(**c["unit"]), end_date=end, era5_dir=era5)
        finally:
            fastcol.run_at = orig_run_at
        tmp = f.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, el=np.concatenate(rows), **wxs)
        tmp.rename(f)
        return c["id"], y, f"{len(rows)} days"
    except Exception:  # noqa: BLE001
        import traceback
        return c["id"], y, "FAILED " + traceback.format_exc()[-1200:]


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    y0, y1 = (int(v) for v in arg("--years", "2012-2021").split("-"))
    rep = arg("--repeat", "0")
    cols = json.loads(Path(arg("--columns", HERE.parent / "region_terrain" / "region_columns.json")).read_text())
    era5, short = Path(arg("--era5", "data/interim/era5")), arg("--short-end", "")
    cols = [c for c in cols if c["steep"] == "steep" and c["elev_m"] >= 2200 and c["id"].endswith("-" + rep)]
    todo = [(c, y, out, era5, short) for c in cols for y in range(y0, y1 + 1)]
    todo = todo[:int(arg("--limit", len(todo)))]
    t = time.time()
    with ProcessPoolExecutor(max_workers=int(arg("--workers", 4)), max_tasks_per_child=8) as pool:
        for n, fu in enumerate(as_completed([pool.submit(job, x) for x in todo]), 1):
            r = fu.result()
            if "FAILED" in r[2] or n % 40 == 0 or n <= 2:
                print(n, *r, f"{time.time() - t:.0f} s", flush=True)
