"""Snowfall rules checked at GHCN-Daily snow-depth sites in the region (exploratory, 2026-12-07).

GHCN-Daily (already used in config/plot_forcing.yaml hs_check_ghcnd, ADR-207) has daily snow depth at a dozen
mountain sites in the box, mostly 1997-2007 (training winters, never locked or blind), none of them used to fit
the regional boosts. Parker Ridge and Mistaya Lodge sit north/west of Bow Summit, where the locked check showed the
height rule overshooting; Yoho Park and Lake Louise are low sites, where away pits came out shallow.

Usage: ghcn_check.py run [--variants a,b] ; ghcn_check.py report
Output: data/raw/region_terrain/ghcn_check.csv (daily model and observed depth, Dec-Mar, per site/winter/variant)
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from region_columns import winter_end  # noqa: E402

OUT = Path("data/raw/region_terrain")
SRC = Path("data/raw/ghcn_region")
MIN_DAYS = 60  # Dec-Mar days with a reading
SKIP_WINTERS = {2002}  # ERA5 box has no Jan-Mar 2003


def sites() -> dict:
    out = {}
    for f in sorted(SRC.glob("*.csv")):
        d = pd.read_csv(f, usecols=lambda c: c in {"STATION", "DATE", "LATITUDE", "LONGITUDE", "ELEVATION", "NAME",
                                                   "SNWD", "SNWD_ATTRIBUTES"}, low_memory=False)
        if "SNWD" not in d:
            continue
        d = d.dropna(subset=["SNWD"])
        if "SNWD_ATTRIBUTES" in d:  # drop values with a GHCN quality flag (2nd field)
            q = d.SNWD_ATTRIBUTES.fillna(",,,").str.split(",").str[1].fillna("")
            d = d[q.str.strip() == ""]
        d["DATE"] = pd.to_datetime(d.DATE)
        d = d[d.DATE.dt.month.isin([12, 1, 2, 3])]
        d["w"] = d.DATE.dt.year - (d.DATE.dt.month < 9)
        ok = [w for w, g in d.groupby("w") if len(g) >= MIN_DAYS and 1997 <= w <= 2022 and w not in SKIP_WINTERS]
        if not ok or d.SNWD.mean() < 50:  # < 5 cm on average: valley-floor or broken record
            continue
        r = d.iloc[0]
        s = pd.Series(d.SNWD.values / 10.0, index=d.DATE.values)  # cm
        out[r.STATION] = {"name": r.NAME.split(",")[0].title(), "lat": float(r.LATITUDE), "lon": float(r.LONGITUDE),
                          "elev": float(r.ELEVATION), "winters": ok, "obs": s}
    return out


def boost_setup(variant: str, lat: float, lon: float):
    """(boost function, genes): the locked-check variants plus candidate rules from region_rules.py."""
    import region_rules
    return region_rules.setup(variant, lat, lon)


def one(job):
    from carver_at_point import run_point

    from snowagent.baseline.assemble import era5_cell_series
    from snowagent.contracts import TerrainUnit
    from snowagent.terrain.units import site_unit
    key, lat, lon, z, y, v = job
    fn, genes = boost_setup(v, lat, lon)
    _, ez = era5_cell_series(lat, lon, pd.date_range("2016-01-01", periods=2, freq="h", tz="UTC"),
                             Path("data/interim/era5"))
    u = site_unit(f"gh-{key}", "region", "flat-open-v1", lat, lon, z)
    b = fn(lat, lon, z, ez)
    try:
        hs = run_point(lat, lon, z, y, b, unit=TerrainUnit(**json.loads(u.model_dump_json())),
                       genes=genes, end_date=winter_end(y))
    except Exception as e:  # noqa: BLE001
        return key, y, v, b, ez, None, str(e)[:80]
    d = (hs * 100).resample("D").mean()
    d.index = d.index.tz_localize(None)
    return key, y, v, b, ez, d, None


def run(variants):
    S = sites()
    jobs = [(k, s["lat"], s["lon"], s["elev"], y, v) for k, s in S.items() for y in s["winters"] for v in variants]
    print(len(S), "sites,", len(jobs), "runs", flush=True)
    rows = []
    with ProcessPoolExecutor(4) as ex:
        for k, y, v, b, ez, d, err in ex.map(one, jobs):
            if d is None:
                print("fail", k, y, v, err, flush=True)
                continue
            o = S[k]["obs"]
            o = o[(o.index >= f"{y}-12-01") & (o.index < f"{y + 1}-04-01")]
            m = d.reindex(o.index.normalize())
            for t, ob, mo in zip(o.index, o.values, m.values, strict=True):
                if np.isfinite(mo):
                    rows.append({"site": k, "name": S[k]["name"], "lat": S[k]["lat"], "lon": S[k]["lon"],
                                 "elev": S[k]["elev"], "era5_elev": round(ez), "winter": y, "variant": v,
                                 "boost": round(b, 3), "date": t.date(), "obs": ob, "model": round(mo, 1)})
    new = pd.DataFrame(rows)
    f = OUT / "ghcn_check.csv"
    if f.exists():
        old = pd.read_csv(f)
        new = pd.concat([old[~old.variant.isin(variants)], new], ignore_index=True)
    new.to_csv(f, index=False)
    report()


def report():
    d = pd.read_csv(OUT / "ghcn_check.csv")
    d["err"] = d.model - d.obs
    pd.set_option("display.width", 220)
    g = d.groupby(["name", "variant"]).agg(elev=("elev", "first"), boost=("boost", "mean"), obs=("obs", "mean"),
                                            bias=("err", "mean"), mae=("err", lambda e: e.abs().mean()))
    print(g.round(1).to_string())
    w = d.groupby(["name", "winter", "variant"]).err.apply(lambda e: e.abs().mean()).unstack("variant")
    print("\nmean over site-winters (MAE cm):")
    print(w.mean().round(1).to_string())
    print("bias:", d.groupby("variant").err.mean().round(1).to_dict())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report", "sites"])
    ap.add_argument("--variants", default="shared,nearest,combined_v2,height")
    a = ap.parse_args()
    if a.cmd == "run":
        run(a.variants.split(","))
    elif a.cmd == "sites":
        for k, s in sites().items():
            print(k, s["name"], s["lat"], s["lon"], s["elev"], s["winters"])
    else:
        report()
