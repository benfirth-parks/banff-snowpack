"""Where Canada's lidar elevation mosaic (HRDEM, 2 m; same NRCan source family as MRDEM-30) covers the region box,
on the 90 m grid of the region layers, read from coarse overviews (exploratory, 2026-12-05)."""
import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject

URL = "https://canelevation-dem.s3.ca-central-1.amazonaws.com/hrdem-mosaic-2m/{t}-mosaic-2m-dtm.tif"
TILES = ["3_3", "3_4", "2_4", "2_3"]

with rasterio.open("data/raw/region_terrain/elev_90m.tif") as s:
    tr, shape, crs = s.transform, s.shape, s.crs
cov = np.zeros(shape, dtype="float32")
for t in TILES:
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        with rasterio.open(URL.format(t=t)) as src:
            lvl = max(0, min(len(src.overviews(1)) - 1, next((i for i, o in enumerate(src.overviews(1)) if o * 2 >= 45), 0)))
        with rasterio.open(URL.format(t=t), overview_level=lvl) as src:
            dst = np.full(shape, np.nan, dtype="float32")
            reproject(rasterio.band(src, 1), dst, dst_transform=tr, dst_crs=crs, resampling=Resampling.nearest,
                      src_nodata=src.nodata, dst_nodata=np.nan)
    cov = np.maximum(cov, np.isfinite(dst).astype("float32"))
    print(t, "overview", lvl, "covered share so far", round(float(cov.mean()), 3), flush=True)
with rasterio.open("data/raw/region_terrain/lidar2m_coverage_90m.tif", "w", driver="GTiff", height=shape[0],
                   width=shape[1], count=1, dtype="uint8", crs=crs, transform=tr, compress="deflate") as d:
    d.write(cov.astype("uint8"), 1)
