"""Carver from ERA5 alone at Parks snow-depth stations vs their sensors (exploratory, 2026-12-05).

Winters 2015-16..2017-18 (user's archive export) and 2021-22..2022-23 (FTS360); locked winters and the 2026-27
blind winter are not touched. Writes data/raw/region_terrain/station_depth_test.csv and prints a summary.
"""
import glob, gzip, io, sys, zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from carver_at_point import run_point  # noqa: E402

ST = {  # key: (lat, lon, elev m, name in the 2018 export, used for training Carver?)
    "bow_summit": (51.70946, -116.47950, 2040, "Avi - BYK Bow Summit", True),
    "simpson_lower": (50.98516, -115.98430, 2115, "Avi - BYK Simpson Lower", True),
    "sunshine_village_ab_env": (51.078358, -115.782455, 2200, "Avi - BYK Sunshine Village", False),
    "bosworth_lower": (51.457, -116.358, 2210, "Avi - BYK Bosworth Lower", False),
    "stanley_lower": (51.185, -116.089, 1930, "Avi - BYK Stanley Lower", False),
    "simpson_upper": (50.990124, -115.991165, 2320, None, False),
    "vulture": (51.624, -116.472, 2930, None, False),
}
SEASONS = [2015, 2016, 2017, 2021, 2022]
FACTORS = [0.8, 1.0, 1.15, 1.3, 1.45, 1.6]


def qc_daily(t: pd.Series, hs: pd.Series) -> pd.Series:
    s = pd.Series(pd.to_numeric(hs, errors="coerce").to_numpy(), index=pd.DatetimeIndex(t)).sort_index()
    s = s[~s.index.duplicated()]
    s = s[(s >= 0) & (s <= 6)]
    med = s.rolling("24h", center=True, min_periods=6).median()
    s = s[(s - med).abs() <= 0.3]
    d = s.resample("D")
    return d.median()[d.count() >= 12]


def observed() -> dict[str, pd.Series]:
    z = zipfile.ZipFile("archive/byk_export/2018-11-06_-_All_Stations_for_Liam_Kenny.zip")
    old = pd.read_csv(z.open(z.namelist()[0]), usecols=["StationName", "DateTime", "HS"], low_memory=False)
    old["HS"] = pd.to_numeric(old["HS"], errors="coerce")
    old.loc[old.HS >= 6999, "HS"] = np.nan
    out = {}
    for k, (_, _, _, name, _) in ST.items():
        parts = []
        if name:
            o = old[old.StationName == name]
            parts.append(qc_daily(pd.to_datetime(o.DateTime) + pd.Timedelta(hours=7), o.HS / 100))
        frames = []
        for f in sorted(glob.glob(f"archive/fts360/{k}/*.csv.gz")) + sorted(glob.glob(f"data/raw/fts360_region/{k}/*.csv")):
            raw = gzip.open(f).read() if f.endswith(".gz") else open(f, "rb").read()
            try:
                d = pd.read_csv(io.BytesIO(raw), low_memory=False)
            except Exception:
                continue
            col = next((c for c in ("HS", "SDcm", "SD") if c in d.columns), None)
            if col is None or d.empty:
                continue
            frames.append(pd.DataFrame({"t": pd.to_datetime(d["Date"], utc=True).dt.tz_localize(None),
                                        "hs": pd.to_numeric(d[col], errors="coerce") / 100}))
        if frames:
            f = pd.concat(frames)
            parts.append(qc_daily(f.t, f.hs))
        s = pd.concat(parts).sort_index() if parts else pd.Series(dtype=float)
        out[k] = s[~s.index.duplicated()]
    return out


PRECIP = sys.argv[1] if len(sys.argv) > 1 else "era5"


def one(args):
    k, season, fac = args
    lat, lon, elev, *_ = ST[k]
    s = run_point(lat, lon, elev, season, fac, precip=PRECIP)
    s.index = s.index.tz_localize(None)
    return k, season, fac, s


def main():
    obs = observed()
    jobs = [(k, y, f) for k in ST for y in SEASONS for f in FACTORS
            if len(obs[k][f"{y}-12-01":f"{y + 1}-04-30"]) >= 100]
    print(f"{len(jobs)} runs", flush=True)
    rows = []
    with ProcessPoolExecutor(4) as ex:
        for k, y, f, s in ex.map(one, jobs):
            o = obs[k][f"{y}-12-01":f"{y + 1}-04-30"]
            m = s.reindex(o.index)
            err = (m - o).dropna()
            rows.append({"station": k, "season": f"{y}-{y + 1}", "factor": f, "days": len(err),
                         "bias_cm": err.mean() * 100, "mae_cm": err.abs().mean() * 100,
                         "peak_obs_cm": o.max() * 100, "peak_model_cm": m.max() * 100,
                         "trained_here": ST[k][4], "elev_m": ST[k][2], "precip": PRECIP})
    df = pd.DataFrame(rows)
    df.to_csv(f"data/raw/region_terrain/station_depth_test_{PRECIP}.csv", index=False)
    pd.set_option("display.width", 200)
    print(df.groupby(["station", "factor"])[["bias_cm", "mae_cm", "peak_obs_cm", "peak_model_cm"]].mean().round(1))


if __name__ == "__main__":
    main()
