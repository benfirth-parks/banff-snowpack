"""Terrain layers for the wider-region Carver pilot (exploratory groundwork, 2026-12-05).

Reads public rasters over HTTPS (already approved sources: NRCan MRDEM-30, README §6 / ADR-122; ESA WorldCover
2021, ADR-032) for a box around Banff, Yoho and Kootenay national parks plus Parker Ridge, and writes, on a UTM 11N
grid, git-ignored GeoTIFFs under ``data/raw/region_terrain/`` with a manifest (URL, time, checksum):

* 30 m: elevation, slope, aspect, land cover class (WorldCover, mode-resampled).
* 90 m: elevation; position against the ground within 500 m and 2 km; wind shelter angle (Winstral Sx) from 8
  directions within 300 m and 2 km; horizon angle in 24 directions to 20 km; terrain sky-view; clear-sky direct sun
  hours and a clear-sky direct shortwave ratio to flat open ground on 21 Dec, 1 Feb, 21 Mar and 15 Apr; forest
  fraction from WorldCover.

Nothing here feeds a model yet. Run from the repository root::

    python scripts/region_terrain/build_region_terrain.py [--step dem|cover|derive|all]
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import time
import warnings
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject, transform
from scipy.ndimage import uniform_filter

warnings.filterwarnings("ignore")

OUT = Path("data/raw/region_terrain")
UTM = "EPSG:32611"
# lon/lat box: Banff, Yoho and Kootenay national parks (Parks Canada's "Banff, Yoho & Kootenay" forecast region)
# with Parker Ridge just inside the north-west corner.
BOX = (-117.20, 50.60, -115.30, 52.25)
# North end (2026-12-22, owner: the map goes north only as far as Parker Ridge): spots between Saskatchewan Crossing
# and Parker Ridge sit within 20 km of BOX's top edge, so their horizons are read from this taller box. The map
# itself keeps BOX; nothing north of 52.25 N is run.
NORTH_BOX = (-117.45, 51.75, -116.35, 52.45)
NORTH_OUT = Path("data/raw/region_terrain_north")
MRDEM = "https://canelevation-dem.s3.ca-central-1.amazonaws.com/mrdem-30/mrdem-30-dtm.tif"
WC = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{t}_Map.tif"
WC_TILES = ["N48W117", "N48W120", "N51W117", "N51W120"]
DIRS8 = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
DAYS = {"dec21": 355, "feb01": 32, "mar21": 80, "apr15": 105}


def grid(res: float) -> tuple[rasterio.Affine, int, int]:
    xs, ys = transform("EPSG:4326", UTM, [BOX[0], BOX[2], BOX[0], BOX[2]], [BOX[1], BOX[1], BOX[3], BOX[3]])
    x0, x1 = math.floor(min(xs) / 90) * 90, math.ceil(max(xs) / 90) * 90
    y0, y1 = math.floor(min(ys) / 90) * 90, math.ceil(max(ys) / 90) * 90
    return from_origin(x0, y1, res, res), int((y1 - y0) / res), int((x1 - x0) / res)


def write(name: str, arr: np.ndarray, tr, nodata=np.nan, dtype="float32", manifest=None, src=None) -> None:
    p = OUT / f"{name}.tif"
    with rasterio.open(p, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1, dtype=dtype,
                       crs=UTM, transform=tr, nodata=nodata, compress="deflate", tiled=True) as d:
        d.write(arr.astype(dtype), 1)
    if manifest is not None:
        manifest.append({"file": p.name, "source": src, "made_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
                         "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})


def read(name: str) -> tuple[np.ndarray, rasterio.Affine]:
    with rasterio.open(OUT / f"{name}.tif") as s:
        return s.read(1), s.transform


def step_dem(manifest: list) -> None:
    for res in (30, 90):
        tr, h, w = grid(res)
        dst = np.full((h, w), np.nan, dtype="float32")
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MULTIRANGE="YES"):
            with rasterio.open(MRDEM) as src:
                reproject(rasterio.band(src, 1), dst, dst_transform=tr, dst_crs=UTM,
                          resampling=Resampling.bilinear if res == 30 else Resampling.average,
                          src_nodata=src.nodata, dst_nodata=np.nan, num_threads=4)
        write(f"elev_{res}m", dst, tr, manifest=manifest, src=MRDEM)
        print(f"dem {res} m {dst.shape} nan={np.isnan(dst).mean():.4f}", flush=True)


def step_cover(manifest: list) -> None:
    tr, h, w = grid(30)
    out = np.zeros((h, w), dtype="uint8")
    for t in WC_TILES:
        url = WC.format(t=t)
        dst = np.zeros((h, w), dtype="uint8")
        with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
            with rasterio.open(url) as src:
                reproject(rasterio.band(src, 1), dst, dst_transform=tr, dst_crs=UTM, resampling=Resampling.mode,
                          src_nodata=0, dst_nodata=0, num_threads=4)
        out = np.where(out == 0, dst, out)
        print(f"cover {t} filled {np.mean(out > 0):.3f}", flush=True)
    write("cover_30m", out, tr, nodata=0, dtype="uint8", manifest=manifest, src=WC.format(t="{" + ",".join(WC_TILES) + "}"))


def shift(a: np.ndarray, dr: int, dc: int) -> np.ndarray:
    """b[r, c] = a[r + dr, c + dc], NaN outside."""
    b = np.full_like(a, np.nan)
    h, w = a.shape
    rs, re = max(0, -dr), min(h, h - dr)
    cs, ce = max(0, -dc), min(w, w - dc)
    if rs < re and cs < ce:
        b[rs:re, cs:ce] = a[rs + dr:re + dr, cs + dc:ce + dc]
    return b


def max_angle(z: np.ndarray, res: float, az_deg: float, dists: np.ndarray) -> np.ndarray:
    """Largest elevation angle (deg) from each cell to the ground at the given distances towards azimuth az."""
    a = math.radians(az_deg)
    best = np.full(z.shape, -90.0, dtype="float32")
    for d in dists:
        dc, dr = int(round(d * math.sin(a) / res)), int(round(-d * math.cos(a) / res))
        if dc == 0 and dr == 0:
            continue
        dist = math.hypot(dc, dr) * res
        zz = shift(z, dr, dc)
        ang = np.degrees(np.arctan((zz - z) / dist))
        best = np.fmax(best, ang)
    return best


def sun_pos(doy: int, hour_solar: float, lat: float) -> tuple[float, float]:
    dec = math.radians(23.44) * math.sin(2 * math.pi * (284 + doy) / 365)
    ha = math.radians(15 * (hour_solar - 12))
    la = math.radians(lat)
    el = math.asin(math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha))
    az = math.atan2(-math.sin(ha) * math.cos(dec), math.cos(la) * math.sin(dec) - math.sin(la) * math.cos(dec) * math.cos(ha))
    return math.degrees(el), math.degrees(az) % 360


def slope_aspect(z: np.ndarray, res: float) -> tuple[np.ndarray, np.ndarray]:
    dzdy, dzdx = np.gradient(z, res)  # rows run south, so dzdy is d/d(south)
    dzdn = -dzdy
    slope = np.degrees(np.arctan(np.hypot(dzdx, dzdn)))
    aspect = (np.degrees(np.arctan2(-dzdx, -dzdn)) + 360) % 360  # direction the slope faces
    return slope.astype("float32"), aspect.astype("float32")


def step_slope(manifest: list) -> None:
    z30, tr30 = read("elev_30m")
    s30, a30 = slope_aspect(z30, 30)
    write("slope_30m", s30, tr30, manifest=manifest, src="elev_30m")
    write("aspect_30m", a30, tr30, manifest=manifest, src="elev_30m")


def step_derive(manifest: list) -> None:
    step_slope(manifest)
    z, tr = read("elev_90m")
    res = 90.0
    t0 = time.time()
    zf = np.where(np.isnan(z), np.nanmean(z), z)
    for rad, tag in ((500, "500m"), (2000, "2km")):
        n = int(2 * rad / res) + 1
        write(f"tpi_{tag}_90m", z - uniform_filter(zf, n, mode="nearest"), tr, manifest=manifest, src="elev_90m")
    s, a = slope_aspect(z, res)
    write("slope_90m", s, tr, manifest=manifest, src="elev_90m")
    write("aspect_90m", a, tr, manifest=manifest, src="elev_90m")
    # Winstral Sx: positive = sheltered from wind from that direction
    for dmax, tag in ((300, "300m"), (2000, "2km")):
        dists = np.arange(res, dmax + 1, res)
        for name, az in zip(DIRS8, range(0, 360, 45)):
            write(f"sx_{tag}_{name}_90m", max_angle(z, res, az, dists), tr, manifest=manifest, src="elev_90m")
    print(f"tpi/sx {time.time() - t0:.0f} s", flush=True)
    # horizon in 24 directions out to 20 km
    dists = np.concatenate([np.arange(res, 1000, res), np.arange(1000, 5000, 250), np.arange(5000, 20001, 500)])
    azs = np.arange(0, 360, 15.0)
    hor = np.stack([np.maximum(max_angle(z, res, float(az), dists), 0.0) for az in azs])  # (24, h, w)
    print(f"horizon {time.time() - t0:.0f} s", flush=True)
    # sky view for an inclined surface (Dozier & Frew style, terrain only)
    sr, ar = np.radians(s), np.radians(a)
    svf = np.zeros_like(z)
    for k, az in enumerate(azs):
        H = np.radians(90 - hor[k])  # zenith angle of the horizon
        phi = math.radians(az)
        svf += np.cos(sr) * np.sin(H) ** 2 + np.sin(sr) * np.cos(phi - ar) * (H - np.sin(H) * np.cos(H))
    svf = np.clip(svf / len(azs), 0, 1)
    write("skyview_90m", svf, tr, manifest=manifest, src="elev_90m")
    # clear-sky direct sun: hours and incidence-weighted energy vs flat unshaded ground
    lat_c = (BOX[1] + BOX[3]) / 2
    for label, doy in DAYS.items():
        hours = np.zeros_like(z)
        e_slope = np.zeros_like(z)
        e_flat = 0.0
        for m in range(0, 24 * 60, 10):
            el, saz = sun_pos(doy, m / 60, lat_c)
            if el <= 0:
                continue
            k = int(round(saz / 15)) % 24
            k2 = (k + (1 if saz / 15 > k else -1)) % 24
            w2 = abs(saz / 15 - round(saz / 15))
            hz = (1 - w2) * hor[k] + w2 * hor[k2]
            lit = el > hz
            ze, sa = math.radians(90 - el), math.radians(saz)
            cosi = np.cos(sr) * math.cos(ze) + np.sin(sr) * math.sin(ze) * np.cos(sa - ar)
            # atmosphere: simple air-mass attenuation, the same for flat and slope
            trans = 0.75 ** (1 / max(math.sin(math.radians(el)), 0.05))
            hours += lit * (cosi > 0) / 6
            e_slope += lit * np.clip(cosi, 0, None) * trans
            e_flat += math.cos(ze) * trans
        write(f"sun_hours_{label}_90m", hours, tr, manifest=manifest, src="elev_90m")
        write(f"sun_ratio_{label}_90m", e_slope / e_flat, tr, manifest=manifest, src="elev_90m")
    print(f"sun {time.time() - t0:.0f} s", flush=True)
    # forest fraction at 90 m from WorldCover classes (10 tree cover)
    c, _ = read("cover_30m")
    h, w = (c.shape[0] // 3) * 3, (c.shape[1] // 3) * 3
    blocks = lambda v: (c[:h, :w] == v).reshape(h // 3, 3, w // 3, 3).mean(axis=(1, 3))  # noqa: E731
    for v, tag in ((10, "forest"), (70, "snowice"), (60, "bare")):
        f = np.full(z.shape, np.nan, dtype="float32")
        f[: h // 3, : w // 3] = blocks(v)
        write(f"frac_{tag}_90m", f, tr, manifest=manifest, src="cover_30m")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", default="all", choices=["dem", "cover", "slope", "derive", "all"])
    ap.add_argument("--north", action="store_true",
                    help="the north-end box (Saskatchewan Crossing to past Parker Ridge) into data/raw/region_terrain_north: "
                         "30 m layers only, so spots up to the map's north edge get their full mountain horizon")
    a = ap.parse_args()
    global OUT, BOX
    if a.north:
        OUT, BOX = NORTH_OUT, NORTH_BOX
    OUT.mkdir(parents=True, exist_ok=True)
    mpath = OUT / "manifest.json"
    manifest = json.loads(mpath.read_text()) if mpath.exists() else []
    for name, fn in (("dem", step_dem), ("cover", step_cover), ("slope", step_slope), ("derive", step_derive)):
        if a.step == name or (a.step == "all" and name != "slope"):
            t = time.time()
            fn(manifest)
            print(f"step {name} done in {time.time() - t:.0f} s", flush=True)
            mpath.write_text(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
