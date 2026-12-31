"""Carver at representative columns across Banff, Yoho and Kootenay over many winters (exploratory, 2026-12-05).

Two steps:
  pick  (cloud, needs data/raw/region_terrain/elev_30m.tif + cover_30m.tif): chooses real 30 m points for every
        class (3 longitude bands x 4 height bands x 8 aspects x 2 steepness x 2 repeats) and stores each point's
        full terrain unit (slope, aspect, horizon, sky view) and snowfall boost in region_columns.json, so the run
        step needs no terrain files.
  run   (Mac or cloud, needs only data/interim/era5): runs the site's main model at every column for every
        training winter 1998-99..2022-23 (locked 2023-24..2025-26 and the blind 2026-27 winter are never run).
        One JSON per column-winter in --out; finished ones are skipped, so a stopped run resumes where it was.
  pack  zips --out into <out>.tgz (about 12 MB for the full run) to bring the results back.
Full run: 384 columns x 24 winters = 9,216 runs, about 2 s each per worker (1998-99..2013-14 end in March or
April because the ERA5 box holds only those months then; 2002-03 is skipped, months missing).
Snowfall: the nearest Parks station's depth-matching ERA5 boost (spot_snow_test.py, best of three rules).
Temperatures: ERA5 (station temperatures barely helped, spot_actuals_test.py). Not adopted anywhere.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
COLS = HERE / "region_columns.json"
WINTERS = list(range(1998, 2023))  # first year (1997-98 lacks longwave in the box); 2022 = 2022-23, the last training winter
LON_BANDS = {"east": (-115.95, -115.30), "middle": (-116.55, -115.95), "west": (-117.20, -116.55)}
Z_BANDS = [(1600, 1900), (1900, 2200), (2200, 2500), (2500, 2800)]
STEEP = {"gentle": (5, 20), "steep": (30, 40)}
ASPECTS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def pick(repeats: int = 2, seed: int = 20261205) -> None:
    import rasterio
    from pyproj import Transformer
    from slope_unit import slope_unit
    from snow_rule_loso import NEED
    from spot_snow_test import near

    from snowagent.baseline.assemble import era5_cell_series

    rng = np.random.default_rng(seed)
    with rasterio.open("data/raw/region_terrain/elev_30m.tif") as s:
        z = s.read(1).astype(float)
        t = s.transform
    with rasterio.open("data/raw/region_terrain/slope_30m.tif") as s:
        sl = s.read(1).astype(float)
    with rasterio.open("data/raw/region_terrain/aspect_30m.tif") as s:
        asp = s.read(1).astype(float)
    with rasterio.open("data/raw/region_terrain/cover_30m.tif") as s:
        cov = s.read(1)
    rows, cols = np.indices(z.shape)
    x = t.c + (cols + 0.5) * t.a
    y = t.f + (rows + 0.5) * t.e
    lon, lat = Transformer.from_crs("EPSG:32611", "EPSG:4326", always_xy=True).transform(x, y)
    sector = ((asp + 22.5) % 360 // 45).astype(int)
    ok = (cov != 80) & (cov != 0) & (rows > 600) & (cols > 600) & (rows < z.shape[0] - 600) & (cols < z.shape[1] - 600)
    out = []
    t0 = pd.date_range("2016-01-01", periods=2, freq="h", tz="UTC")
    for band, (w, e) in LON_BANDS.items():
        for z0, z1 in Z_BANDS:
            for steep, (s0, s1) in STEEP.items():
                for k, a in enumerate(ASPECTS):
                    m = ok & (lon >= w) & (lon < e) & (z >= z0) & (z < z1) & (sl >= s0) & (sl < s1) & (sector == k)
                    idx = np.flatnonzero(m)
                    if len(idx) == 0:
                        continue
                    for r in range(repeats):
                        i = int(rng.choice(idx))
                        la, lo = float(lat.flat[i]), float(lon.flat[i])
                        unit, zz = slope_unit(la, lo, f"{band}-{z0}-{steep}-{a}-{r}")
                        _, ez = era5_cell_series(la, lo, t0, Path("data/interim/era5"))
                        d, st = near(la, lo)[0]
                        out.append({"id": unit.unit_id, "band": band, "z_band": f"{z0}-{z1}", "steep": steep,
                                    "aspect": a, "lat": la, "lon": lo, "elev_m": zz, "era5_elev_m": float(ez),
                                    "station": st, "station_km": round(d, 1), "boost": NEED[st],
                                    "unit": json.loads(unit.model_dump_json())})
    COLS.write_text(json.dumps(out, indent=0))
    print(len(out), "columns ->", COLS)


NORTH_COLS = HERE / "region_columns_north.json"
NORTH_LAT = (51.95, 52.24)  # Saskatchewan Crossing to Parker Ridge; the map stops at Parker (owner, 2026-12-22)
NORTH_LON = (-117.19, -116.55)


def pick_north(repeats: int = 2, seed: int = 20261222) -> None:
    """Columns for the map's north end, zone "north" (2026-12-22). The main pick keeps 600 cells (18 km) from the
    box edge for the mountain horizon, so its columns stop near 52.10 N, 10 km short of Parker Ridge. Here the
    points and their horizons come from the taller north box (build_region_terrain.py --north) and the same
    classes are drawn between 51.95 and 52.24 N. Snowfall, forest share and wetness as for the other columns."""
    import rasterio
    import slope_unit as su
    from pyproj import Transformer
    from region_rules import wetness
    from snow_rule_loso import NEED
    from spot_combined_rule import tree_share
    from spot_snow_test import near
    from station_depth_test import ST

    from snowagent.baseline.assemble import era5_cell_series

    src = Path("data/raw/region_terrain_north")
    su.ELEV = str(src / "elev_30m.tif")
    rng = np.random.default_rng(seed)
    arr = {}
    for k in ("elev", "slope", "aspect", "cover"):
        with rasterio.open(src / f"{k}_30m.tif") as s:
            arr[k] = s.read(1)
            t = s.transform
    z, sl, asp, cov = (arr[k].astype(float) if k != "cover" else arr[k] for k in ("elev", "slope", "aspect", "cover"))
    rows, cols = np.indices(z.shape)
    lon, lat = Transformer.from_crs("EPSG:32611", "EPSG:4326", always_xy=True).transform(
        t.c + (cols + 0.5) * t.a, t.f + (rows + 0.5) * t.e)
    sector = ((asp + 22.5) % 360 // 45).astype(int)
    ok = ((cov != 80) & (cov != 0) & (lat >= NORTH_LAT[0]) & (lat < NORTH_LAT[1])
          & (lon >= NORTH_LON[0]) & (lon < NORTH_LON[1]))
    out = []
    t0 = pd.date_range("2016-01-01", periods=2, freq="h", tz="UTC")
    for z0, z1 in Z_BANDS:
        for steep, (s0, s1) in STEEP.items():
            for k, a in enumerate(ASPECTS):
                idx = np.flatnonzero(ok & (z >= z0) & (z < z1) & (sl >= s0) & (sl < s1) & (sector == k))
                if len(idx) == 0:
                    continue
                for r in range(repeats):
                    i = int(rng.choice(idx))
                    la, lo = float(lat.flat[i]), float(lon.flat[i])
                    unit, zz = su.slope_unit(la, lo, f"north-{z0}-{steep}-{a}-{r}")
                    _, ez = era5_cell_series(la, lo, t0, Path("data/interim/era5"))
                    d, st = near(la, lo)[0]
                    out.append({"id": unit.unit_id, "band": "north", "z_band": f"{z0}-{z1}", "steep": steep,
                                "aspect": a, "lat": la, "lon": lo, "elev_m": zz, "era5_elev_m": float(ez),
                                "station": st, "station_km": round(d, 1), "boost": NEED[st],
                                "station_elev_m": float(ST[st][2]), "tree_share": round(tree_share(la, lo), 3),
                                "wetness": round(wetness(la, lo, st), 4),
                                "unit": json.loads(unit.model_dump_json())})
    NORTH_COLS.write_text(json.dumps(out, indent=0))
    print(len(out), "columns ->", NORTH_COLS)


def winter_end(y: int, era5: Path = Path("data/interim/era5")) -> str | None:
    """Last day of unbroken ERA5 months from September; None if the box stops before April (pre-2015 winters
    hold Sep-Mar or Sep-Apr only, a few are missing whole months)."""
    last = None
    for m in pd.period_range(f"{y}-09", f"{y + 1}-06", freq="M"):
        if not (era5 / f"era5_box_{m.year}{m.month:02d}.npz").exists():
            break
        last = m
    if last is None or last < pd.Period(f"{y + 1}-03", "M"):
        return None
    return f"{last.end_time.date()} 23:00"


VARIANTS = {  # name: (snowfall rule, gene overrides)
    "base": ("nearest station", {}),
    "height_station": ("height rule + station correction", {}),
    "facet_open": ("nearest station", {"col_facet_gradient_k_m": 11.979326428550275 * 2.5}),
    # preferred (spot_combined_rule.py, 2026-12-06): nearest station + 0.14 per 100 m above it; slower faceting
    # only where the 210 m square around the spot is under half forest (tree_share in region_columns.json)
    "combined": ("station + height above it", "open only"),
    # + melt fix (2026-12-06, melt_compare.py / alb_pits.py): new snow must reach 5 mm water to make the surface
    # fresh-bright again; satellite melt-out error 21 -> 14 days at 192 spots, field pits unchanged
    "combined_v2": ("station + height above it", "open only + albedo 5"),
    # over-faceting above treeline (facet_fix_test, 2026-12-06): combined_v2 plus, on open slopes only,
    # heal = model-made facets may round back in dry snow (ADR-188 persistence off there);
    # wind = new snow 3x heavier per m/s of wind (wind-packed); slow4 = faceting threshold x4 instead of x2.5
    "v2_heal": ("station + height above it", "open only + albedo 5 + heal"),
    "v2_wind": ("station + height above it", "open only + albedo 5 + wind"),
    "v2_slow4": ("station + height above it", "open only + albedo 5 + slow4"),
    "v2_heal_wind": ("station + height above it", "open only + albedo 5 + heal + wind"),
    # snowfall carried from the station to wetter places (region_rules.py casr_wet, 2026-12-07): the station's boost
    # x CaSR/ERA5 winter-precipitation ratio at the spot over that at the station, only when wetter, at most 1.5x;
    # training pits away from plots: depth error 25.6 -> 20.4 cm, short bias 13 -> 5 cm; plots, Parker unchanged
    "combined_v3": ("station x CaSR wetness + height above it", "open only + albedo 5"),
    # + valley floors (region_rules.valley_cut, 2026-12-07): 0.20 off the boost per 100 m below 1800 m, within 40 km
    # of the station; GHCN valley-floor depth (Banff, Castle, Lake Louise, Field) held out one site at a time 35 -> 13 cm
    "combined_v4": ("station x CaSR wetness + height above it - valley", "open only + albedo 5"),
    # open slopes facet like forest spots (ADR-402, 2026-12-22): combined_v4 without the 2.5x slow-down. Differs from
    # combined_v4 only on open columns, so run it with --open-only and lay it over the combined_v4 archives.
    "combined_v5": ("station x CaSR wetness + height above it - valley", {"col_albedo_refresh_mm": 5.0}),
}
OPEN_EXTRA = {"heal": {"col_facet_persist": "off", "col_old_facets": "off"},
              "wind": {"new_snow_density_wind_coeff": 12.0},
              "slow4": {"col_facet_gradient_k_m": 11.979326428550275 * 4.0}}
SLOW = {"col_facet_gradient_k_m": 11.979326428550275 * 2.5}


def one(job: tuple[dict, int, str, str, bool, bool]) -> str:
    from carver_at_point import run_point
    from spot_snow_test import rule

    from snowagent.contracts import TerrainUnit

    c, y, outdir, variant, weekly, ccl = job
    how, genes = VARIANTS[variant]
    if how == "nearest station":
        boost = c["boost"]
    elif how == "station + height above it":
        boost = c["boost"] + 0.14 * max(c["elev_m"] - c["station_elev_m"], 0.0) / 100.0
    elif how == "station x CaSR wetness + height above it - valley":
        from region_rules import MIN_BOOST, valley_cut
        boost = max(c["boost"] * float(c.get("wetness", 1.0))
                    + 0.14 * max(c["elev_m"] - c["station_elev_m"], 0.0) / 100.0
                    - valley_cut(c["elev_m"], c["station_km"]), MIN_BOOST)
    elif how == "station x CaSR wetness + height above it":
        boost = c["boost"] * float(c.get("wetness", 1.0)) \
            + 0.14 * max(c["elev_m"] - c["station_elev_m"], 0.0) / 100.0
    else:
        boost = rule(how)(c["lat"], c["lon"], c["elev_m"], c["era5_elev_m"])
    if isinstance(genes, str) and genes.startswith("open only"):
        alb = {"col_albedo_refresh_mm": 5.0} if "albedo 5" in genes else {}
        extra = {}
        for k, v in OPEN_EXTRA.items():
            if f"+ {k}" in genes:
                extra |= v
        genes = ((SLOW | extra) if c["tree_share"] < 0.5 else {}) | alb
    if os.environ.get("REGION_ALBEDO_REFRESH_MM"):  # melt test: snowfall needed to refresh the surface brightness
        genes = dict(genes) | {"col_albedo_refresh_mm": float(os.environ["REGION_ALBEDO_REFRESH_MM"])}
    f = Path(outdir) / f"{c['id']}_{y}-{y + 1 - 2000 if y >= 1999 else y + 1}.json"
    if f.exists():
        return "skip"
    end = winter_end(y)
    snaps = [pd.Timestamp(f"{yy}-{md} 18:00", tz="UTC")
             for yy, md in [(y, "12-15"), (y + 1, "01-15"), (y + 1, "02-15"), (y + 1, "03-15"), (y + 1, "04-15")]]
    if weekly:  # a profile every 7 days from 1 November to the run's end (for the region map page)
        snaps += list(pd.date_range(f"{y}-11-01 18:00", f"{end[:10]} 18:00", freq="7D", tz="UTC"))
    det: dict = {}
    hs = run_point(c["lat"], c["lon"], c["elev_m"], y, boost, genes=genes or None,
                   unit=TerrainUnit(**c["unit"]), detail=det,
                   snaps=snaps, end_date=end, ccl=ccl)
    hs = hs[f"{y}-10-01":]
    rec = {k: c[k] for k in ("id", "band", "z_band", "steep", "aspect", "lat", "lon", "elev_m", "station")}
    rec |= {k: c[k] for k in ("name", "kind", "park", "role", "note") if k in c}
    rec |= {"boost": round(boost, 3), "variant": variant, "slow_facets": "col_facet_gradient_k_m" in (genes or {})}
    rec |= {"winter": f"{y}-{str(y + 1)[2:]}", "ends": end[:10], "hs_cm_daily": {str(d.date()): round(float(v) * 100, 1)
                                                               for d, v in hs.dropna().items()}}
    rec |= {k: v for k, v in det.items()}
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec))
    tmp.rename(f)
    return "done"


def run(outdir: str, workers: int, limit: int | None, variant: str = "base", weekly: bool = False,
        columns: Path = COLS, ccl: bool = False, open_only: bool = False) -> None:
    cols = json.loads(Path(columns).read_text())
    if open_only:  # the columns the open-slope settings touch (tree_share < 0.5)
        cols = [c for c in cols if c["tree_share"] < 0.5]
    if os.environ.get("REGION_VALLEY_ONLY"):  # combined_v4 differs from combined_v3 only on valley floors
        from region_rules import valley_cut
        cols = [c for c in cols if valley_cut(c["elev_m"], c["station_km"]) > 0]
    if os.environ.get("REGION_WET_ONLY"):  # combined_v3 differs from combined_v2 only where wetness > 1
        cols = [c for c in cols if float(c.get("wetness", 1.0)) > 1.0]
    Path(outdir).mkdir(parents=True, exist_ok=True)
    ok = [y for y in WINTERS if winter_end(y)]
    if os.environ.get("REGION_WINTERS"):  # e.g. "2016-2022" (first years)
        a, b = map(int, os.environ["REGION_WINTERS"].split("-"))
        ok = [y for y in ok if a <= y <= b]
    print("winters:", ", ".join(f"{y}-{str(y + 1)[2:]} to {winter_end(y)[5:10]}" for y in ok), flush=True)
    jobs = [(c, y, outdir, variant, weekly, ccl) for y in ok for c in cols][:limit]
    t0 = time.time()
    n = 0
    with ProcessPoolExecutor(workers) as ex:
        for fut in as_completed([ex.submit(one, j) for j in jobs]):
            fut.result()
            n += 1
            if n % 200 == 0 or n == len(jobs):
                el = time.time() - t0
                print(f"{n}/{len(jobs)} done, {el / 60:.0f} min, about {el / n * (len(jobs) - n) / 60:.0f} min left",
                      flush=True)


def pack(outdir: str) -> None:
    """All column-winter JSONs into one archive for the trip back (about 1.3 KB per run compressed)."""
    import tarfile

    files = sorted(Path(outdir).glob("*.json"))
    dest = Path(outdir).with_suffix(".tgz")
    with tarfile.open(dest, "w:gz") as tf:
        for f in files:
            tf.add(f, arcname=f"region_columns/{f.name}")
    print(len(files), "runs ->", dest, f"{dest.stat().st_size / 1e6:.1f} MB")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["pick", "pick-north", "run", "pack"])
    ap.add_argument("--out", default="data/processed/region_columns")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--variant", choices=list(VARIANTS), default="base",
                    help="base = nearest-station snowfall; height_station = height rule + station correction; "
                         "facet_open = slower faceting (open-slope setting x2.5); combined = preferred; use a separate --out for each")
    ap.add_argument("--columns", default=str(COLS), help="columns file (default region_columns.json); "
                    "region_named_columns.json = named highway start zones and touring spots")
    ap.add_argument("--ccl", action="store_true", help="add SK38-CCL per layer and the lowest at each profile")
    ap.add_argument("--weekly", action="store_true", help="also store a profile every 7 days")
    ap.add_argument("--open-only", action="store_true", help="only columns under half forest (open slopes)")
    ap.add_argument("--limit", type=int, default=None, help="only the first N column-winters (timing check)")
    a = ap.parse_args()
    if a.step == "pick":
        pick()
    elif a.step == "pick-north":
        pick_north()
    elif a.step == "run":
        run(a.out, a.workers, a.limit, a.variant, a.weekly, Path(a.columns), a.ccl, a.open_only)
    else:
        pack(a.out)


if __name__ == "__main__":
    main()
