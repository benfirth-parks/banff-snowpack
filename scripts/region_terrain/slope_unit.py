"""A terrain unit at a real 30 m point of the region layers: slope, aspect, mountain horizon and sky view
(exploratory, 2026-12-05). The site's forcing builder then tilts the sun onto the slope and applies the shadows."""
from __future__ import annotations

import numpy as np
import rasterio
from pyproj import Transformer

from snowagent.contracts import LandCover
from snowagent.terrain import derive
from snowagent.terrain.dem import Raster
from snowagent.terrain.units import site_unit

ELEV = "data/raw/region_terrain/elev_30m.tif"
_DEM: Raster | None = None


def dem() -> Raster:
    global _DEM
    if _DEM is None:
        with rasterio.open(ELEV) as s:
            t = s.transform
            _DEM = Raster(s.read(1).astype("float64"), t.c, t.f, t.a, "EPSG:32611", {})
    return _DEM


def slope_unit(lat: float, lon: float, name: str = "pt"):
    d = dem()
    x, y = Transformer.from_crs("EPSG:4326", "EPSG:32611", always_xy=True).transform(lon, lat)
    r, c = d.rowcol(x, y)
    sub = Raster(d.data[r - 2:r + 3, c - 2:c + 3], 0, 0, 30, "EPSG:32611", {})
    dzdx, dzdy = derive.gradients(sub)
    slope, aspect = derive.mean_orientation(dzdx[1:-1, 1:-1], dzdy[1:-1, 1:-1])
    z = float(derive._sample(d, np.array([x]), np.array([y]))[0])
    az = np.arange(0, 360, 10.0)
    hor = derive.horizon(d, x, y, z + 2.0, az, 15000, 30)
    svf = derive.sky_view_factor(slope, aspect, az, hor)
    u = site_unit(name, "region", "region-slope-v1", lat, lon, z)
    return u.model_copy(update={"slope_deg": float(slope), "aspect_deg": float(aspect) % 360,
                                "horizon_azimuths_deg": az.tolist(), "horizon_elevation_deg": hor.tolist(),
                                "sky_view_factor": svf, "land_cover": LandCover.open}), z
