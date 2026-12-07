"""Snowfall rules for regional spots (exploratory, 2026-12-07): one place for the variants the depth checks share.

setup(variant, lat, lon) -> (boost_fn(lat, lon, z, era5_z), genes or None)
  shared       one ERA5 boost 1.3
  nearest      nearest Parks station's depth-matching boost
  combined     nearest + 0.14 per 100 m above that station, slower faceting on open slopes
  combined_v2  combined + 5 mm albedo refresh (the map's setting)
  height       1.42 + 0.14 per 100 m of (spot height - ERA5 square height) (snow_rule_loso.py)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from spot_combined_rule import SLOW, snow_rule, tree_share  # noqa: E402

ALB = {"col_albedo_refresh_mm": 5.0}
RULES: dict = {}  # extra candidate boost functions registered by experiments: name -> fn(lat, lon, z, ez)


WET_CAP = 1.5


def wetness(lat: float, lon: float, station: str) -> float:
    """casr_wet multiplier: CaSR/ERA5 winter-precipitation ratio at the spot over that at the station, >= 1, <= cap."""
    from precip_clim import casr_ratio
    from station_depth_test import ST
    q = casr_ratio(lat, lon) / casr_ratio(ST[station][0], ST[station][1])
    return min(max(q, 1.0), WET_CAP)


def casr_transfer(alpha: float, exclude: str | None = None, fade_km: float = 0.0, wet_only: bool = False,
                  cap: float | None = None):
    """Nearest station's boost x (CaSR/ERA5 ratio at the spot / at the station) ** alpha, + 0.14/100 m above it.

    exclude: leave one station out (to check the rule at that station). fade_km > 0: the exponent grows from 0 at the
    station to alpha far away, as 1 - exp(-distance / fade_km), so spots beside a station keep its own boost.
    wet_only: only raise the boost where CaSR says the spot is wetter than the station (never lower it: CaSR's
    drier north end and valleys did not hold up at Parker Ridge pits/GHCN depth, 2026-12-07). cap: largest ratio
    used (pits tested ratios up to 1.5)."""
    import math

    from precip_clim import casr_ratio
    from snow_rule_loso import NEED
    from spot_snow_test import near
    from station_depth_test import ST

    def f(lat, lon, z, ez):
        dk, k = next((d, k) for d, k in near(lat, lon) if k != exclude)
        st = ST[k]
        a = alpha * (1 - math.exp(-dk / fade_km)) if fade_km > 0 else alpha
        q = casr_ratio(lat, lon) / casr_ratio(st[0], st[1])
        q = max(q, 1.0) if wet_only else q
        r = min(q, cap) ** a if cap else q ** a
        return NEED[k] * r + 0.14 * max(z - st[2], 0.0) / 100.0
    return f


for _a in (0.5, 1.0):
    RULES[f"casr{_a:g}"] = casr_transfer(_a)
RULES["casr_wet"] = casr_transfer(1.0, wet_only=True, cap=1.5)  # picked 1.0 in every leave-one-winter-out fold (training pits)
VALLEY_Z0, VALLEY_PER_100M, VALLEY_MAX_KM, MIN_BOOST = 1800.0, 0.20, 40.0, 0.3


def valley_cut(z: float, station_km: float) -> float:
    """Boost taken off below 1800 m (0.20 per 100 m), only within 40 km of the station (2026-12-07; picked leave-one-
    site-out on 4 GHCN valley-floor depth records in the parks; Bobbie Burns, 64 km from a station, wants none)."""
    if station_km > VALLEY_MAX_KM:
        return 0.0
    return VALLEY_PER_100M * max(VALLEY_Z0 - z, 0.0) / 100.0


def _v4(lat, lon, z, ez):
    from spot_snow_test import near
    dk, _ = near(lat, lon)[0]
    return max(RULES["casr_wet"](lat, lon, z, ez) - valley_cut(z, dk), MIN_BOOST)


RULES["casr_valley"] = _v4
RULES["casr_fade"] = casr_transfer(0.75, fade_km=5.0)  # picked offline, leave-one-winter-out on training pits


WIND_SCALE = {"tpi": 100.0, "sx": 20.0, "sx2k": 20.0}  # metres of height above the ground within 250 m; degrees
WIND_CLIP, WIND_MIN = 1.5, 0.3


def wind_exposure(c: dict, index: str) -> float:
    """Wind exposure of a spot, about -1.5 (sheltered hollow) .. +1.5 (exposed ridge), from the 90 m terrain layers.
    tpi: height above the mean ground within 500 m (tpi_500m) / 100 m. sx: minus the Winstral shelter angle
    averaged over all 8 directions within 300 m (sx_300m) / 20 deg. sx2k: same from the W, SW and NW (prevailing
    winds) within 2 km (sx_2km_wsw)."""
    x = {"tpi": c["tpi_500m"], "sx": -c["sx_300m"], "sx2k": -c["sx_2km_wsw"]}[index] / WIND_SCALE[index]
    return min(max(x, -WIND_CLIP), WIND_CLIP)


# the same terrain numbers at the five Parks snow stations whose depth sets each spot's boost (90 m layers)
STATION_WIND = {"bow_summit": {"tpi_500m": -13.48, "sx_300m": 1.01, "sx_2km_wsw": 10.39},
                "bosworth_lower": {"tpi_500m": -82.33, "sx_300m": 5.65, "sx_2km_wsw": 26.97},
                "stanley_lower": {"tpi_500m": 2.1, "sx_300m": 4.98, "sx_2km_wsw": -1.53},
                "simpson_lower": {"tpi_500m": 50.33, "sx_300m": -0.28, "sx_2km_wsw": -0.27},
                "sunshine_village_ab_env": {"tpi_500m": -42.39, "sx_300m": 5.41, "sx_2km_wsw": 11.86}}


def wind_factor(c: dict, k: float, index: str = "tpi", open_only: bool = False, relative: bool = False) -> float:
    """Snowfall multiplier for wind: 1 - k x exposure (exposed spots lose snow, sheltered ones gain it), never
    below 0.3. open_only: forest spots (tree_share >= 0.5) keep 1. relative: divided by the same at the spot's
    station (c["station"]), since that station's depth-matching boost already carries its own site's exposure.
    Exploratory, 2026-12-07."""
    if k == 0 or (open_only and c.get("tree_share", 0.0) >= 0.5):
        return 1.0
    f = max(1.0 - k * wind_exposure(c, index), WIND_MIN)
    if relative:
        f /= max(1.0 - k * wind_exposure(STATION_WIND[c["station"]], index), WIND_MIN)
    return f


def wind_terrain(lat: float, lon: float) -> dict:
    """tpi_500m, sx_300m (mean of 8 directions) and sx_2km_wsw at a point, from data/raw/region_terrain/*_90m.tif."""
    import rasterio
    from rasterio.warp import transform

    def at(name):
        with rasterio.open(f"data/raw/region_terrain/{name}_90m.tif") as s:
            x, y = transform("EPSG:4326", s.crs, [lon], [lat])
            return float(next(s.sample(zip(x, y)))[0])
    return {"tpi_500m": at("tpi_500m"),
            "sx_300m": sum(at(f"sx_300m_{a}") for a in ("N", "NE", "E", "SE", "S", "SW", "W", "NW")) / 8,
            "sx_2km_wsw": sum(at(f"sx_2km_{a}") for a in ("SW", "W", "NW")) / 3}


def wind_rule(k: float, index: str = "tpi", open_only: bool = False, relative: bool = False):
    """combined_v4 snowfall (casr_valley) x wind_factor at the point."""
    from spot_snow_test import near

    def f(lat, lon, z, ez):
        c = wind_terrain(lat, lon) | {"tree_share": tree_share(lat, lon), "station": near(lat, lon)[0][1]}
        return max(_v4(lat, lon, z, ez) * wind_factor(c, k, index, open_only, relative), MIN_BOOST)
    return f


def wind_name(index: str, k: float, open_only: bool = False, relative: bool = False) -> str:
    return f"wind_{index}_{k:g}" + ("_open" if open_only else "") + ("_rel" if relative else "")


for _i in ("tpi", "sx", "sx2k"):
    for _k in (0.15, 0.3, 0.45):
        for _o in (False, True):
            for _r in (False, True):
                RULES[wind_name(_i, _k, _o, _r)] = wind_rule(_k, _i, _o, _r)


def genes_v2(lat, lon):
    g = dict(SLOW) if tree_share(lat, lon) < 0.5 else {}
    return g | ALB


def setup(variant: str, lat: float, lon: float):
    if variant == "shared":
        return (lambda la, lo, z, ez: 1.3), None
    if variant == "nearest":
        return snow_rule("nearest station"), None
    if variant == "height":
        return (lambda la, lo, z, ez: 1.42 + 0.14 * (z - ez) / 100.0), genes_v2(lat, lon)
    if variant in ("combined", "combined_v2"):
        g = dict(SLOW) if tree_share(lat, lon) < 0.5 else {}
        if variant == "combined_v2":
            g |= ALB
        return snow_rule("station + height above it"), (g or None)
    if variant in RULES:
        return RULES[variant], genes_v2(lat, lon)
    raise KeyError(variant)
