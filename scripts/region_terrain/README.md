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

## Carver at any point (2026-12-05)

    python scripts/region_terrain/carver_at_point.py --lat 51.457 --lon -116.358 --elev 2210 --season 2016
    python scripts/region_terrain/station_depth_test.py   # needs data/interim/era5 (branch claude/lab-era5-box)

The site's main model from bare ground on ERA5 alone (lapse-moved, flat open unit, no sensor, no pits), one
regional snowfall boost. About 4 s a winter. First test (120 runs, 1.5 min, 4 processes): the boost that matches the
station depth is 1.1 at Bow Summit and Stanley Lower, 1.5 at Sunshine Village and Bosworth Lower, over 1.6 at
Simpson Lower, so snowfall without a station is the first problem to solve. Station depths: the user's 2018 export
(2015-16 to 2017-18) and FTS360 (2021-22, 2022-23); Vulture Peak and Simpson Upper had no usable depth.

Second test (CaSR v3.2 precipitation in place of ERA5's, `station_depth_test.py casr`; CaSR files in
data/raw/casr, ~100 MB per 4 years, tile rlon211-245_rlat421-455): boost needed Stanley 1.2, Bow 1.3, Bosworth 1.3,
Sunshine 1.85, Simpson 1.95 (ERA5: 1.15, 1.1, 1.55, 1.5, 1.9). CaSR fits the three western stations with one boost
(19 cm error vs 22 for ERA5) but is drier than ERA5 in the Sunshine-Simpson belt.

Third test (`snow_rule_loso.py`, 46 runs, 43 s): ERA5 boost = 1.42 + 0.14 per 100 m of point height above the ERA5
square, fitted leaving each station out. Held-out depth error 21 cm vs 30 cm for one shared boost (better at Bow,
Stanley, Simpson; worse at Bosworth and Sunshine). Owner 2026-12-05: Banff, Yoho and Kootenay first; results on the
research page first; no Parks terrain ratings for now; no treeline or alpine pits outside InfoEx.

Fourth test (`aspect_test.py`, `aspect_meltout.py`, `slope_unit.py`; 32 runs + Sentinel-2 reads, under 1 min each):
four real 30-40 degree slopes near Bow Summit (2320-2400 m), flat-ground sun vs tilted and shadowed sun (the site's
forcing builder). Dec-Feb sun N 28, E 49, S 116, W 74 W/m2 (flat 63); south slope 4.5 sun crusts by 1 March vs 1.5.
Melt-out moves 6-22 days towards Sentinel-2 in spring 2023 on E/S/W, still 1-3 weeks late on sunny slopes. The ERA5
box holds September to June only. About 110 cm of facets in every 155-205 cm pack on 1 March: to be checked.

Fifth test (`facet_check.py`, 193 runs, 2.5 min): Carver at each Parks field pit's spot (observations/transcriptions,
Dec-Apr, 2015-16 to 2022-23), weather only. Facet share of the pack: plots 66% vs 61% observed; away from the plots
66-71% vs 30-35% (78 pits, 69 sites). Depth: plots and away >= 2250 m within 4 cm; away < 2250 m 53 cm short.

Slower faceting (`facet_knob.py`, 312 runs, 3.7 min): col_facet_gradient_k_m x 2-3 at the away-from-plot pits, k
chosen leaving each winter out: facet-share error 0.39 -> 0.26, better in 6 of 7 winters. Not on the site.
Lidar (`lidar_coverage.py`): HRDEM 2 m mosaic covers ~11% of the box, almost all outside the parks (Golden/Columbia
valley, south Kootenay ranges, Canmore); none at the plots or the 78 field pits. Owner 2026-12-05: the goal is the
snowpack at specific spots from Carver + station actuals + forecasts, with elevation and aspect as key inputs.

## Station temperatures at the spot (spot_actuals_test.py, station_temps.py)
Runs away-from-plot and plot pits with ERA5 temps vs nearest-station temps (IDW of two stations within 30 km,
lapse -6.5 K/km; BYK 2018 export + archive/fts360), plus open-slope facet threshold x2.5. Away pits: facet error
0.34 -> 0.31 -> 0.24, depth still ~30 cm short; plot pits unchanged by temps, facet knob hurts (0.18 -> 0.41),
so it must be gated on open land cover. Exploratory, not adopted.

## Snowfall from nearby station sensors (spot_snow_test.py)
Spot ERA5 boost = height rule / nearest station's depth-matching boost / height rule + IDW station leftover.
Away pits depth error 40 -> 29 cm with the nearest station (plots 21 -> 13). Station boosts fitted on the same
winters (live sensor in real use); next: boost from this winter's depth so far. Exploratory, not adopted.

## Columns across the region (region_columns.py) — Mac job
`pick` (done, region_columns.json committed: 384 real 30 m points, 3 longitude bands x 4 height bands x 8 aspects x
2 steepness x 2 repeats, terrain unit and nearest-station snowfall boost stored). `run` needs only data/interim/era5;
24 training winters (never locked or blind), 9,216 runs, resumable (Mac: 34 min). --variant height_station | facet_open for the sensitivity runs. `pack` -> data/processed/region_columns.tgz.

## Combined spot rule (spot_combo_test.py, spot_combined_rule.py) — 2026-12-06
Snowfall = nearest station's boost + 0.14 per 100 m above that station (never less below it); slower faceting
(x2.5) only where the 210 m square is under half forest (WorldCover). Field pits away from plots: depth error
28.8 -> 24.8 cm, facet error 0.28 -> 0.26 vs nearest station + slow faceting everywhere would cost plots
(0.18 -> 0.34); plots unchanged (13.6 cm, 0.20). region_columns.py --variant combined [--weekly].

## Snowfall from this winter's station depth so far (live_boost.py) — 2026-12-06
Station boost refit each pit day on that winter's sensor depth (Nov 1 to day before). Away pits with live data
(48): depth error 29.8 cm vs 25.9 for the all-winters boost and 25.9 for the fair other-winters boost; plots 12.6
vs 13.5 / 15.4. Not adopted: keep the station's boost from other winters (fair) or all winters.

## Melt fix: snow needed to refresh surface brightness (melt_compare.py, alb_pits.py, s2_columns.py) — 2026-12-06
Any snowfall reset albedo to fresh (0.88), and ERA5 drizzles often, so sunny slopes barely melted. New gene
col_albedo_refresh_mm (default 0 = old behaviour, main model unchanged). Sentinel-2 melt-out at 192 spots below
2200 m x springs 2017-23: model 18-21 days late (base) -> +4..7 (3 mm) / -2..-5 (10 mm); mean abs error 21 -> 14 days;
sunny/shady gap 4 days -> 12-14 (satellite 9). Field pits: 5 mm best at plots (13.0 vs 13.8 cm), away 25.8 vs 25.1;
crusts still ~4x too many vs pits. Region variant combined_v2 = combined + 5 mm.

## Over-faceting above treeline (2026-12-06): facet_fix_pits.py, facet_presence.py
Variants in region_columns.py (open slopes only, on top of combined_v2): `v2_heal` (model facets may round back),
`v2_wind` (new snow 3x heavier per m/s wind), `v2_slow4` (faceting threshold x4), `v2_heal_wind`; `--open-only`.
40 open Parks pits at 2200 m and up: buried persistent layer in 78% of pits; model 100% (combined_v2), 92% heal,
98% wind, 78% slow4; facet share pits 0.35, model 0.24 / heal 0.16 / slow4 0.05 (all fixes worse on amount).
Heal on 171 open TL/alpine columns, 2014-15..2021-22 (1,368 runs, 23 min cloud), bulletin persistent-slab days:
profiles with buried facets 99% -> 80%, facet thickness 16% -> 5% of the snow; AUC "any buried facets" alpine
0.53 -> 0.58, treeline 0.57 -> 0.60; facets 20-120 cm 0.63 -> 0.61 / 0.64 same; P(unstable) unchanged (0.50/0.55).
Not adopted: presence closer to pits but amount further away and no real gain against bulletins.

## Persistent-slab signal above treeline (2026-12-06): inst_features.py, inst_dryspell.py, inst_nested.py, inst_pits.py
combined_v2 runs (384 cols, Mac fc7c05d) vs bulletin persistent/deep-persistent slab by band x aspect, TL+alpine,
2014-15..2021-22 (3,248 cases). punstable maximum AUC 0.52 (within winters 0.52). Candidate: buried weak-layer
thickness 15-150 cm + slab above it + longest dry spell (>= 10 d) of the last 75 d buried by >= 40 cm, summed as
z-scores. Nested leave-one-winter-out (features and dry-spell setting chosen without the test winter): 0.64
(alpine 0.65, treeline 0.63; 7 of 8 winters > 0.5). Field pits >= 2200 m with stability tests (83, 2014-15..2022-23):
easy result on facets/DH/SH vs model: punstable 0.41, index 0.52, weak-layer thickness 0.54 (away pits 0.63).
Bulletin gain not confirmed by pits (small sample). Not adopted; no locked winter used.

## Locked-winter check, once (2026-12-07): locked_check.py
`pits`, `stations`, `columns`, `s2`, `signal`; results in ADR-208 and the project folder (locked_*.csv). The locked
winters 2023-24..2025-26 are now spent for the regional work.

## Snowfall at wetter spots (2026-12-07, ADR-209)
- `ghcn_check.py run|report|sites`: GHCN-Daily snow depth sites in the box (data/raw/ghcn_region/<id>.csv from
  ncei.noaa.gov/data/global-historical-climatology-network-daily/access/), Dec-Mar, training winters.
- `precip_clim.py`: ERA5 and CaSR Oct-Mar mean precipitation 2012-23; `casr_ratio(lat, lon)`.
- `region_rules.py`: the snowfall rules (`setup(variant, lat, lon)`), `wetness(lat, lon, station)`.
- `rule_pits.py run --variants ...`: rules at the training-winter Parks pits; `rule_stations.py`: each Parks station
  as if unknown; `parker_pits.py`: Parker Ridge study-plot pits 2001-23 (needs `snowagent obs pits-restore` and
  `snowagent obs profiles`).
- `region_columns.py --variant combined_v3` reads `wetness` from the columns file; `REGION_WET_ONLY=1` runs only the
  columns where it is above 1 (the rest equal combined_v2).

## North end and valley floors (north_valley_test.py) — 2026-12-22
Big Bend as a sixth station (fitted to its sensor, or to 1.3 x the sensor) and the valley cut beyond 40 km (always, or
unless CaSR says wetter), checked on training winters: Big Bend FTS360 sensor, 12 GHCN-Daily depth records (Golden and
two Kootenay NP sites new), Parker plot pits, Parks pits. Sensor-fit Big Bend fails at the pits (12 -> 38 cm); the
pit-scaled one passes but changes little; the valley cut everywhere fixes Golden (57 -> 22 cm) and breaks Bobbie Burns
(17 -> 74). ADR-210 holds at the new Kootenay sites (59 -> 7, 71 -> 9 cm vs no cut). Nothing adopted. Report:
lab/analysis/region-north-valley-2026-12-22 (project files). Needs build_region_terrain --step dem/cover and CaSR PR0.
