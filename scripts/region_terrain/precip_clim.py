"""Winter precipitation climatologies for transferring a station's snowfall boost (exploratory, 2026-12-07).

ERA5 (0.25 deg box) and CaSR v3.2 (~10 km, CaPA analysis, README §6) Oct-Mar mean precipitation, winters 2012-13 to
2022-23 (training winters only). casr_ratio(lat, lon) = CaSR / ERA5 at the spot's nearest cells: how much wetter the
10 km analysis says the spot is than ERA5 says. Cached in data/raw/region_terrain/precip_clim.npz.
"""
from pathlib import Path

import numpy as np
import pandas as pd

CACHE = Path("data/raw/region_terrain/precip_clim.npz")
WINTERS = range(2012, 2023)
MONTHS = (10, 11, 12, 1, 2, 3)
_C = None


def build():
    import h5py
    tot, n = None, 0
    for y in WINTERS:
        for m in MONTHS:
            yy = y if m >= 10 else y + 1
            d = np.load(f"data/interim/era5/era5_box_{yy}{m:02d}.npz")
            s = d["mtpr"].sum(0) * 3600.0
            tot = s if tot is None else tot + s
            n += d["mtpr"].shape[0]
            elat, elon = d["lat"], d["lon"]
    era5 = tot / n * 24  # mm/day
    ctot, cn, clat, clon = None, 0, None, None
    for f in sorted(Path("data/raw/casr").glob("CaSR_v3.2_A_PR0_SFC_*.nc")):
        with h5py.File(f, "r") as h:
            t0 = pd.Timestamp(h["time"].attrs["units"].decode().split("since ")[1])
            t = t0 + pd.to_timedelta(h["time"][:], unit="h")
            w = t.year - (t.month < 9)
            keep = np.where(t.month.isin(MONTHS) & np.isin(w, list(WINTERS)))[0]
            if len(keep) == 0:
                continue
            v = h["CaSR_v3.2_A_PR0_SFC"]
            s = np.zeros(v.shape[1:])
            for a in range(0, len(keep), 2000):
                s += v[keep[a:a + 2000], :, :].sum(0)
            ctot = s if ctot is None else ctot + s
            cn += len(keep)
            clat, clon = h["lat"][:], ((h["lon"][:] + 180) % 360) - 180
    casr = ctot / cn * 24 * 1000.0  # m/h -> mm/day
    np.savez(CACHE, elat=elat, elon=elon, era5=era5, clat=clat, clon=clon, casr=casr)


def _load():
    global _C
    if _C is None:
        if not CACHE.exists():
            build()
        _C = dict(np.load(CACHE))
    return _C


def era5_at(lat, lon):
    c = _load()
    return float(c["era5"][np.argmin(abs(c["elat"] - lat)), np.argmin(abs(c["elon"] - lon))])


def casr_at(lat, lon):
    c = _load()
    k = np.argmin((c["clat"] - lat) ** 2 + ((c["clon"] - lon) * np.cos(np.radians(lat))) ** 2)
    return float(c["casr"].flat[k])


def casr_ratio(lat, lon):
    return casr_at(lat, lon) / era5_at(lat, lon)


if __name__ == "__main__":
    build()
    c = _load()
    print("ERA5 mm/day\n", np.round(c["era5"], 1))
    print("CaSR range", c["casr"].min().round(1), c["casr"].max().round(1))
