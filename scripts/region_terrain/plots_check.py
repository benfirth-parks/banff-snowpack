import rasterio, numpy as np, json, glob
from rasterio.warp import transform
P={"bow":(-116.47950,51.70946),"goat":(-115.75462,51.08953),"simpson":(-115.98430,50.98516),"parker":(-117.10408,52.19587)}
names=["elev_30m","slope_30m","aspect_30m","tpi_500m_90m","tpi_2km_90m","skyview_90m","sun_hours_dec21_90m","sun_hours_feb01_90m","sun_hours_mar21_90m","sun_ratio_dec21_90m","sun_ratio_mar21_90m","frac_forest_90m","sx_300m_SW_90m","sx_300m_NW_90m","sx_2km_SW_90m","cover_30m"]
out={}
for k,(lo,la) in P.items():
    x,y=transform("EPSG:4326","EPSG:32611",[lo],[la]); r={}
    for n in names:
        with rasterio.open(f"data/raw/region_terrain/{n}.tif") as s:
            r[n]=round(float(next(s.sample([(x[0],y[0])]))[0]),2)
    out[k]=r
for n in names: print(f"{n:22s}", "  ".join(f"{out[k][n]:8.2f}" for k in P))
