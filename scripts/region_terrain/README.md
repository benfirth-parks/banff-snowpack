# Region terrain layers for extending Carver (exploratory, 2026-12-05)

Groundwork for running Carver beyond the four study plots (owner 2026-12-05: "geographically extrapolating carver to
the wider region"). Nothing here feeds a model or the site yet. Sources are already approved: NRCan MRDEM-30
(README §6) and ESA WorldCover 2021 (ADR-032). Outputs go to `data/raw/region_terrain/` (git-ignored).

    python scripts/region_terrain/build_region_terrain.py   # ~1 min in the cloud: 30 m and 90 m layers + manifest
    python scripts/region_terrain/plots_check.py            # values at the four plots
    python scripts/region_terrain/region_stats.py           # share of the region like the plots
    python scripts/region_terrain/region_maps.py            # three-panel map

Box: 50.60-52.25 N, 115.30-117.20 W (Banff, Yoho, Kootenay and Parker Ridge), UTM 11N, about 25,000 km2.
Check: 21 December sun hours at the plots (5.0, 4.0, 6.3, 3.7 h for Bow, Goat's Eye, Simpson, Parker Ridge) agree
within 0.5 h with the 2026-11-18 point study (`scripts/site_terrain/`). Only 4% of the box is like the plots
(1950-2350 m, under 15 degrees, forest). Plan: Claude Doc "Plan: extending Carver to the wider region".
