# Implementation decisions (ADRs)

Short records of choices not fixed by the README/spec. Newest last.

## ADR-001 Stack
Python 3.11, pydantic v2 contracts, numpy/pandas, pyproj, matplotlib, typer CLI, pytest.
File-backed storage (JSON/CSV/GeoJSON + engine files). No LLM, no network services, no DuckDB yet
(Parquet/DuckDB store deferred until real data volume justifies it). `learn/` and `agent/` are empty
placeholders, kept separate from deterministic execution.

## ADR-002 Engine: native pinned SNOWPACK build
- Source: `github.com/snowpack-model/snowpack` @ `b324cbdd1b7f` (mirror merging WSL GitLab MeteoIO `337bfbc3`
  and SNOWPACK `364eb947`, 2026-06-01). The WSL GitLab host is blocked by this environment's egress policy;
  the GitHub mirror was reachable via git.
- Built natively (`scripts/build_snowpack.sh`) into `/opt/snowpack`. Reported version `20260930.b324cbd`.
- Upstream `tests/albedo/albedoTest.cc` does not compile at this commit (`slope.snow_erosion` is now a
  string); upstream tests are therefore built OFF. This does not affect the engine binary.
- `docker/snowpack.Dockerfile` wraps the same script but was **not built** here (native build was
  sufficient and faster); treat it as untested.
- Upstream example proof: MST96 (Weissfluhjoch 1995-96) runs; HS correlation with the bundled 2017
  (v3.41) reference = 0.999, peak SWE 444.9 vs 447.2 kg m-2. Token-level diff is not meaningful because
  output columns changed since 3.41. `snowagent engine-example` / `tests/integration::test_upstream_mst96...`.

## ADR-003 Verified engine keys (vs starter `config/snowpack/base.ini`)
Keys were grepped in the installed source before use. Differences from the starter file:
- `BACKUP_DAYS_BETWEEN` does not exist -> `SNOW_DAYS_BETWEEN`.
- `STATION1` for SMET input is deprecated -> `METEOFILE1 = <id>.smet`.
- `NUMBER_SLOPES = 5` + `SNOW_REDISTRIBUTION = TRUE` (virtual slopes) replaced by `NUMBER_SLOPES = 1`,
  `SNOW_REDISTRIBUTION = FALSE`, `SNOW_EROSION = FALSE`: generic virtual slopes are not the production
  geometry and their redistribution is incompatible with terrain units (spec).
- Added `PERP_TO_SLOPE = TRUE` (ADR-004), `PROF_AGE_OR_DATE = DATE` (lineage), `OUT_STAB/OUT_MASS/OUT_HAZ`.
- `PSUM::resample1 = accumulate` with period = calculation step (as in upstream example); otherwise hourly
  sums would be interpolated.
The starter `base.ini` is preserved unchanged for reference; the engine uses `terrain_column.ini`.

## ADR-004 Single owner for every terrain correction
Verified in `DataClasses.cc::dataForCurrentTimeStep`: with `PERP_TO_SLOPE=false` SNOWPACK splits ISWR,
projects the direct beam onto the slope **without horizon shading** and multiplies PSUM by cos(slope).
We set `PERP_TO_SLOPE=TRUE`, so the engine does neither, and the terrain adapter owns: lapse-rate TA,
dewpoint-conserving RH, precip elevation factor, phase, horizontal->slope-area PSUM (x cos),
Erbs direct/diffuse split, incidence + horizon shading, sky-view diffuse, terrain-reflected SW,
simplified sky-view longwave. The engine owns albedo/reflected SW from snow and slope-normal layer
geometry (`cos_sl` in settling and output).
Geometry (verified in `AsciiIO::writeProfilePro`): `.pro` heights are vertical (internal slope-normal / cos).
`.met` SWE, runoff, sublimation, evaporation, erosion are per horizontal area (divided by cos); rain and
solid precip are per slope area. Contracts expose both `*_vertical`/`*_slope_normal` and
`per_slope_area`/`per_horizontal_area` explicitly.

## ADR-005 Initialization policy
Forecasts load `latest_valid`: newest checkpoint with analysis time AND assimilation cutoff <= issue time,
matching terrain version, hash-verified. No checkpoint -> `initialization_required`. `snowagent init`
replays history only from an **explicit** `snow_free` start whose month is in
`initialization.snow_free_months` (default Jul-Oct; adjust per domain, e.g. glaciers). Midwinter bare-ground
starts are refused. Observed-profile or ensemble initial states are designed for (checkpoint lineage
fields) but not implemented.

## ADR-006 Restart equivalence and tolerances
Restarts use SNOWPACK's `-r` (skip first step). Each checkpoint stores the last 6 h of unit forcing so the
PSUM accumulator has data before the restart time without touching post-issue data. Measured continuous vs
restarted (30 days): HS within 4 mm, SWE within 0.01 kg m-2, gridded density mean |d| ~1 kg m-3,
temperature ~0.05 K. Element boundaries of snow deposited *after* the restart can differ slightly, so
element-level identity is not guaranteed across restarts. Test tolerances: HS 1 cm, SWE 1 kg m-2,
density 5 kg m-3, temperature 0.2 K (mean on a 1 cm grid).

## ADR-007 Layer lineage
Engine element IDs are runtime counters not stored in `.sno`, so lineage = deposition time (`.pro 0505`,
persisted in `.sno`) + ordinal. Representative profile = member 0 (actual control member); layer indices
are never averaged across members. Profiles without deposition dates carry `identity_uncertainty`.

## ADR-008 Mass budget
Per column, slope-area kg m-2: dSWE = snowfall + rain - rain_on_bare_ground + sublimation + evaporation
- snowpack runoff - wind erosion (disabled, asserted 0) + lateral transport (unresolved, 0).
Rain while no snow is present is a lower-boundary transfer. Tolerance 1 kg m-2 + 0.5 % of throughput;
observed residuals <= 0.035 kg m-2.

## ADR-009 Numerical fallback
SNOWPACK can abort ("Temperature out of bound", exit 1) at a 15-min step in knife-edge cases (reproduced:
flat 2300 m column, heavy mixed-phase precip under clear-sky ILWR). The adapter re-runs that column once at
5 min and records `calculation_step_min`/`numerical_retry` in diagnostics; a second failure is an explicit
error. SNOWPACK also logs `[E]` lines and exits 0 on missing data, so any `[E]` line fails the run.

## ADR-010 Terrain units
Square blocks (default 1 km) of the DEM inside the boundary (>= 50 % coverage). Slope/aspect from the mean
unit normal; horizons = per-azimuth median over 3x3 interior points (36 bins, 15 km); sky view via Dozier &
Frew. Forest/unknown land cover and slopes > 55 deg are unsupported (explicit reasons). ESRI ASCII + JSON
sidecar (CRS, units required); projected metric CRS only. Unit resolution is reported with each query.

## ADR-011 Uncertainty
Scenario ensemble: member 0 control; members 1..N domain-coherent log-normal PSUM factor and AR(1) TA,
ISWR (relative), ILWR perturbations, seeded by (seed, member). Labelled scenario spread, not probability.
No initial-state perturbation yet (single analysis).

## ADR-012 Field-profile intake (2025-26 upload)
The uploaded profiles are Propagation Labs "Manual Snow Profile" exports (PDF/PNG/JPG). The PDF text layer
holds only the header (time, observer, location, weather, HS, pen., notes); layers, grain forms,
hardness, temperatures and tests are a rendered image. 5 PDFs (FPDF producer) and all PNG/JPG files have no
text. Therefore:
- `snowagent obs inventory` parses headers only, never edits `profiles/`, and writes to gitignored
  `data/interim/obs/` (observer names redacted by default). Every profile has `layers_status=image_only`.
- Layers are NOT machine-extracted. Options in order of preference: (1) structured export from the app
  (CAAML/JSON) if available; (2) human transcription into `templates/profile.example.json`; (3) assisted
  transcription from images with mandatory human review, labelled as transcribed. No option is used
  without the user's decision (CLAUDE.md: data contracts).
- Header times have no zone; converted assuming America/Edmonton (MST/MDT) with
  `time_zone_confirmed=false` until the user confirms.
- QC flags (kept, not fixed): ft->m conversion, missing HS, filename date outside season, duplicate formats,
  location > 1 km from the site median, and identical coordinates shared by different sites (device/home GPS
  captured at data entry, observed for 3 profiles at 51.1908,-115.560).
- Study-plot locations are derived as the median of non-suspect header fixes (>= 3 required for
  "consensus"); written to `config/stations.yaml` marked `location_source: profile_headers_median`.

## ADR-013 Layer transcription from images (user decision 2026-09-30)
User instruction: "read the layers off of the images, use the CAA OGRS to translate the symbols; time
zone is MST; Tak Falls is a study plot without a weather station."
- Readers (vision model agents, or people) follow `docs/transcription/GUIDE.md` and write one
  `transcription-1` JSON per profile file to `observations/transcriptions/<season>/`. Symbols map to the
  IACS 2009 classification used by OGRS (the OGRS PDF itself is not reachable from this environment; the
  symbol key uses snowpyt's MIT-licensed IACS icons).
- Every record carries `transcriber.method`, `reviewed=false`; illegible values are null with
  `uncertain_fields`. `validate_transcription` enforces vocabulary/ordering/physical bounds and flags gaps,
  HS mismatch and partial pits without editing content.
- A random subsample is independently re-read to estimate transcription error before any use.
- Transcribed profiles are evaluation/training data only; they are never mixed with engine output and
  stay distinguishable from structured exports.
- Time zone: fixed UTC-7 (Etc/GMT+7) per the user's "MST"; profiles after DST starts are converted
  with UTC-7 as instructed.

## ADR-014 SnowPro structured profiles (exact data, 1997-2014)
The archive contains ~660 Gasman SnowPro files in three formats (2.1 block format, 3.x INI, SnowPro
Plus XML .prx). They are parsed directly (`snowagent.obs.snowpro`) and labelled `structured:*`,
confidence `exact`; they take precedence over image transcriptions of the same pit.
- Layer convention verified against the matching printout of BS 05 12 27: layers bottom-up, each with
  its top height; first real layer starts at the pit bottom; SnowPro 3 entry 1 (height -1) and SnowPro
  Plus zero-thickness entry at HS are the surface grains, not layers.
- 1990 numeric grain codes are mapped to IACS 2009 (class + standard subclass correspondences). A bare
  class "9" (crust/surface deposit, no subclass) is kept unmapped with `crust_class_unspecified`.
- SnowPro Plus files state `timeZone="Mountain Standard Time"`, consistent with the user's MST ruling.
- Files without an internal date take the file-name date (flagged); disagreements are flagged.
- Numeric Windows short dates are locale-dependent (both D/M and M/D orders occur, some with 2-digit years).
  All valid readings are listed; a single reading is used, several are resolved only by the file-name
  date (exact match, else the unique reading within 7 days, flagged); otherwise `date_ambiguous`.
  (Previously D/M/Y was assumed silently, which swapped day and month in some files, e.g. GE 04 11 09.)
- `*.~PR`/`*.~rx` autosave backups are ignored; byte-identical copies are counted once.

## ADR-015 Vermilion study plot (user, 2026-09-30)
Vermilion is an old study plot, distinct from Simpson; no station. Its location is unknown to the user and
no SnowPro file stores coordinates; recorded elevations vary (2000-2273 m, some "Vermillion Lower"), so the
plot may have moved. No coordinates are guessed. Its 89 profiles (1999-2013) are usable only where a
forcing source can be justified for an explicitly stated location. Older files without a site folder are
assigned by exact in-file site name only (e.g. "Bow Summit" yes, "Bow Summit Ski Hill" no).

## ADR-016 CAAML v5 profiles (niViz exports, 2018-19)
Three `.caaml` files (CAAML v5.0 SnowProfileIACS, `dir="top down"`) are parsed directly
(`snowagent.obs.caaml`, `structured:caaml_v5`, confidence `exact`) instead of being transcribed.
- Heights above ground = HS - depth (layers, temperatures, test failure layers); HS from `hS/snowHeight`.
- The offset in `timePosition` is used; one that differs from MST (UTC-7) is flagged, not corrected.
- CAAML intermediate classes (`P-K`, `D-M`) are kept literally; the hardness index is the midpoint of the two
  classes; an intermediate moisture leaves `moisture` null with the value in `comment`.
- A layer comment starting with a month and day ("Jan 17") also fills `date_tag`.
- `gml:pos` in CRS84 is read as "lon lat".

## ADR-017 Transcription QA (before transcribed layers are used)
Transcribed layers carry reader error, so it is measured, not assumed (`snowagent obs agreement`):
- image vs exact file of the same pit, paired by site + local date only (pairing by layer similarity would
  select the pairs that already agree);
- blind re-reads of a stratified random sample by different readers who do not see the first reading.
Metrics on 1 cm slices over the common height range: HS difference, grain-class agreement, hand-hardness
index MAE, interior-boundary F1 (+-2 cm), persistent weak-layer (SH/DH/FC) recall (+-5 cm), temperature MAE.
Results are reported per source format; a format whose agreement is poor is used only with that error
attached (or not at all) for calibration/evaluation.

## ADR-018 One vertical conversion per record; Avanet pit-bottom axes
Every vertical position in a transcription (layer boundaries, temperatures, test heights) goes through the
same conversion to height above ground (`observed.vertical_conversion`). Before this, depth charts converted
layers but left temperature and test positions as depths.
- Depth charts: height = HS - depth; without HS the record stays in depths (`depth_from_surface`).
- Avanet charts draw the height axis from the pit bottom (top labelled "<snowpit depth> SURFACE", verified on
  2017-02-16 Bow Summit: pit 130, snowpack 165). If the pit is shallower than HS and the top layer is at the
  pit depth, heights are shifted by HS - pit depth (flagged). If HS is "--", the ground is unknown and the
  record becomes depths below the surface (flagged). A pit dug to the ground is unchanged.
Results (2026-09-30, 480 transcriptions, `data/interim/obs/transcription_agreement.json`):
- Image vs exact file, 25 pairs (SnowPro screenshots vs their .PRO/.prx): boundary F1 0.996, grain-class
  agreement 0.996, hardness-index MAE 0.003, HS difference 0, temperature MAE 0.04 C, weak-layer recall 101/102.
- Blind re-reads, 36 pairs (stratified: Avanet 10, SnowPilot 8, Propagation Labs 6, niViz 6, other 6):
  boundary F1 0.99, grain-class agreement 0.996, hardness MAE 0.007, temperature MAE 0.02 C, weak-layer recall
  126/126. Disagreement concentrates in low-resolution phone screenshots (one pair: boundaries up to 12 cm
  apart, F1 0.67) and one pair not comparable (one reader took HS from a ground marker, the other kept depths).
- Caveat: reader-reader agreement cannot reveal a bias both readers share (e.g. the Avanet temperature-axis
  geometry both took from the guide); only the SnowPro screenshots have an exact reference.
Use: printed-value digital charts are used as observations with their flags; phone screenshots and
low-confidence records carry +-1 cm (or worse) boundary uncertainty and are down-weighted in calibration.

## ADR-019 External weather, terrain and forecast sources (user approval 2026-09-30)
User: "you can get hourly weather data history from NOAA ... see if you can get terrain and archived
forecasts on the internet". This session's network reaches AWS Open Data buckets but not NCEI, ECCC/MSC,
Open-Meteo, Avalanche Canada or ACIS (proxy 403), so the README §6 sources stay unimplemented here.
- NOAA ISD Global Hourly (s3://noaa-global-hourly-pds, mirror ends 2025-08-24): the study-plot stations
  are NOT in ISD. Nearest: Banff CS 1397 m, Banff MARS, Yoho Park 1602 m, Nakiska Ridgetop 2543 m, Bow Valley
  1298 m, Golden 785 m (1996-2025). Hourly TA/TD/wind/pressure, 1-6 h precipitation as reported; no radiation,
  no snow depth. Supporting actuals only; ISD QC codes kept, no filling.
- Copernicus GLO-30 DSM (s3://copernicus-dem-30m): 6 tiles, mosaicked and reprojected to EPSG:32611 at 30 m
  (bilinear). A surface model (canopy included), EGM2008 heights. Check: DEM vs station elevations
  2105/2115, 2036/2040, 2168/2200 m; Goat's Eye plot 2282/2282 m.
- Archived forecasts: GFS 0.25 deg (s3://noaa-gfs-bdp-pds, 2021-01 on) point-extracted by byte range from
  the .idx; values bilinear with the model surface height; provenance = URL + byte range + sha256 per
  message (the public archive is the raw record; global fields are not stored). Also reachable, not yet
  ingested: ECMWF IFS open data (2023-01 on) and GEFSv12 reforecast (2000-2019, 5 members, daily 00Z).
- Global models at 25-30 km do not resolve these valleys; they are forcing candidates only after
  downscaling (lapse rates to the DEM) and verification against station actuals.

## ADR-020 FTS360 station records (README §6 primary actuals)
Station hex ids and the request (`/data/v1/agencies/450/records/csv`, Bearer token) come from the user's
Rockies Weather Explorer source. The token lives only in the environment credential for fts360api.com
(the proxy adds the header) or FTS360_TOKEN; never in code/config. Raw monthly CSVs are stored unchanged
with a manifest; the current month is re-fetched until complete. Header names differ by station, so SI
parsing is written after inspecting real headers. Blocked in the session that wrote it (proxy 403);
`snowagent ingest fts360` runs once the credential is active.

## ADR-021 ERA5 reanalysis for 1996-2026 forcing (user approval 2026-10-01)
User: "I give the OK" to ERA5 as the complete hourly source where station records are missing (before
2021-05; radiation always). Read from the NSF NCAR AWS mirror by HTTP range: hourly analysis fields (2t, 2d,
10u, 10v, sp, tcc) are cheap (spatial chunks); forecast mean fluxes (mtpr, msdwswrf, msdwlwrf) are stored
as one global chunk per forecast, ~0.7 GB transferred per variable-month, so the backfill covers Sep-Jun
only. Box 50.5-52 N, 117-115.25 W (7 x 8 cells, 0.25 deg) with cell surface heights; no downscaling or bias
correction at ingest. ERA5 is a 25-30 km model: it is bias-corrected against the FTS360 stations
(2021-2026 overlap) before driving SNOWPACK, and every forcing file records which source each variable
came from.

## ADR-022 Atmospheric stability scheme MO_SCHLOEGL_MULTI_OFFSET (was MO_MICHLMAYR)
In the 2024-01-12 Alberta cold snap (air -40 C, ERA5 wind 1-2 m/s, clear-sky ILWR ~100 W m-2) every plot run
with MO_MICHLMAYR cooled the snow surface to the engine's hard limit (210 K) and aborted, also at 5-min steps
and with MO_HOLTSLAG. MO_SCHLOEGL_MULTI_OFFSET (Schloegl et al. 2017, evaluated for snow surfaces in
stable mountain conditions) completes; NEUTRAL also completes. One scheme is used for all seasons and plots
so the baseline stays consistent: MO_SCHLOEGL_MULTI_OFFSET. The 23-25 K surface inversion it still produces
in that event is a known weakness (wind not downscaled, ERA5 calm), recorded for verification.
ERA5 ILWR is rescaled by (Ta_plot / Ta_cell)^4 so incoming longwave matches the plot air temperature used.

## ADR-023 Forcing/evaluation QC for weighing gauges and snow-depth sensors
- Gauge precipitation: a day is implausible if gauge > 4 x (usual gauge/ERA5 daily ratio) x ERA5 and
  > ratio x ERA5 + 15 mm. Such days are replaced by ERA5 x ratio and labelled `era5_x_<gauge>_ratio`.
  Verified on 10 gauge-seasons: flags only the 2024-03-28..04-10 Sunshine fault (47-97 mm/day while ERA5,
  the Bow gauge and the Sunshine snow-depth sensor show 3-8 mm/day), which had produced a 3.0 m model peak.
- Snow depth: values > 0.30 m from the centred 24 h median are `suspect` and excluded from scoring.
- Usual catch ratios to ERA5 (Oct-May, 2021-26): Sunshine ~1.6, Bow Summit ~0.9.

## ADR-024 Bow Summit precipitation factor 1.15 (first adopted correction)
Leave-one-season-out over 2021-22..2025-26 (factors 1.0-1.8, chosen on the other four seasons by mean daily HS
MAE vs the Bow Summit sensor): factor 1.15 chosen in 4/5 folds (1.30 once); held-out MAE improved in 4/5
seasons, mean 0.163 -> 0.116 m; bias -0.09..-0.24 m -> -0.03..-0.11 m (artifacts/baseline/precip_loso_bow_summit.json).
Interpretation: modest undercatch of the exposed Bow gauge (catch ~0.9x ERA5 vs Sunshine ~1.6x). Applied
only via `snowagent baseline --corrected`; the uncorrected run remains the reference. Profiles were not used
to choose the factor, so profile scores of the corrected run are an independent check.
Same test for the other plots (artifacts/baseline/precip_loso_*.json):
- Simpson (Sunshine gauge transferred ~15 km): factor 1.15 chosen in 5/5 folds; held-out MAE 0.180 -> 0.119 m,
  4/5 seasons better -> adopted (psum_factor 1.15).
- Goat's Eye (its own Sunshine gauge): factor 1.0 chosen in 5/5 folds -> no correction. Factors < 1 not tested.


## ADR-025 ERA5-only forcing for seasons without station records (1996-2021)
Before 2021-05 there are no hourly station records at the plots (FTS360 starts then), so seasons 1996-97 to
2020-21 are forced by ERA5 alone. Two constants per plot are taken from the 2021-26 seasons, where station and
ERA5 overlap, and applied unchanged to the earlier seasons (`snowagent era5-transfer` -> config/era5_transfer.yaml):
temperature offset (station minus ERA5 at the plot elevation, ~+2.0-2.3 K, season range 1.7-2.7 K) and
precipitation catch ratio (gauge total / ERA5 total over gauge-supplied hours: Goat's Eye 1.43, Bow Summit 0.88,
Simpson 1.48 (Sunshine gauge); season range about +/-10%). Humidity keeps the ERA5 dewpoint; wind and radiation
are ERA5 as in every season. The adopted psum_factor (ADR-024) applies on top with --corrected.
Simplest option consistent with the principles: constants, not monthly or weather-dependent corrections, so
1996-2021 is a clean out-of-sample test (calibration 2021-26 only). Verification: observed pits at the plots
and GHCN-Daily snow depth (Sunshine CS 1997-2007 for Goat's Eye; Bow Summit PC/AE 1998-2007). Simpson has
no independent snow-depth record before 2021; its pits (2015-21) are the only check.
User station data for 2015-2021 (Power BI export, pending) would replace ERA5 for those seasons when supplied.
Result (2026-10-01, first run, constant transfer, --corrected): ERA5-only HS is too low at every plot, in the
calibration seasons as well as 1996-2021 (pit HS bias: Bow -15 cm (2021-26) / -13 cm (1996-2021), Simpson -27 / -24,
Goat's Eye -4 / -8; HS sensor bias negative in 14/15 2021-26 plot-seasons). Diagnosis on 2021-26 data only:
(1) the station-ERA5 temperature difference varies by month (0.6 K in Mar/Apr/Jun to 4-5 K in Nov-Jan) and is
smaller during precipitation (~1.5 K) than on average (~2.2 K), so a constant offset warms snowfall hours;
(2) the gauge/ERA5 ratio is higher for sub-zero hours (Goat's Eye 1.57, Bow 0.95) than overall (1.43, 0.88),
because warm-month rain lowers the season total. The constant method is therefore not adopted. A revised
transfer (monthly offsets for wet/dry hours; cold/warm precipitation ratios), still estimated from 2021-26 only,
is to be compared with it by leave-one-season-out within 2021-26 before any 1996-2021 result is used.
Note: the 1996-2021 scores of the constant method have been seen; they are reported, not used for choosing.

## ADR-026 User-confirmed study-plot locations (2026-10-01)
User supplied CalTopo markers ("<plot> Wx Station and Study Plot"), adopted as authoritative over the earlier
profile-header medians:
- Bow Summit 51.70946, -116.47950 (19 m from the derived point; DEM 2037 m, config 2040 m kept).
- Simpson 50.98516, -115.98430 (station and plot co-located; 12 m move; DEM 2105 m, config 2115 m kept, within
  DEM uncertainty).
- Goat's Eye 51.08588, -115.75672: 467 m from the derived point. DEM elevation there is 2190 m, while pit headers
  record 2271-2311 m. Elevation set to the DEM value (README §11: validate against the DEM) and the conflict is
  flagged to the user; the 92 m difference is ~0.6 K through the lapse rate. The marker names a weather station
  at the plot that is not among the FTS360 BYK stations; the Sunshine Village station used so far is 2.0 km W
  (31 m lower by DEM). Asked the user whether that station is the plot station.
User imagery shows Simpson and Goat's Eye as clearings within forest. The plot columns still assume open, flat,
unshaded ground (sky view 1, ERA5 wind); a 30 m DSM cannot resolve a small clearing, so no shelter correction is
invented. This is a recorded representativeness limit for radiation-, wind- and humidity-driven layers (surface
hoar, near-surface facets), to be examined only with evidence (e.g. a stated sensitivity test, not tuning).
No observation protocol exists (user): comparison settings (layer grouping, +-5 cm weak-layer window) are fixed a
priori and reported with a sensitivity range, never chosen by score. Stability tests come from the pit records.
Study-plot daily observations are not available (user). GFS point extracts for Goat's Eye remain at the old point
(467 m on a ~25 km grid; bilinear weights change negligibly).
Goat's Eye station check (user: "the Goat's Eye location may come up with Sunshine AB weather station"): pit HS
vs the Sunshine AB snow-depth sensor (+-3 h): 2023-24 agree within 3 cm (6 pits), 2021-22 pits 5-19 cm lower
(7 pits), 2026-01-12 and 2026-03-25 ~40 cm lower; overall median -5 cm, MAD 7 cm (Bow Summit station vs its pits:
+1 cm, MAD 3; Simpson Lower: +6 cm, MAD 2). Neither confirms nor rules out co-location; the station's FTS360
coordinates (2.0 km W) are kept as recorded and the question stays open. Forcing impact is small either way
(station 2200 m, plot 2190 m by DEM).
Leave-one-season-out comparison (2026-10-01, `snowagent era5-transfer-loso`, artifacts/era5_only/loso): each 2021-26
season run ERA5-only with parameters fitted on the other four seasons, --corrected, user-confirmed plot locations
(ADR-026). Mean held-out HS-sensor MAE: constant 0.217 m, phase 0.167 m; phase better in 12/15 plot-seasons
(Goat's Eye 5/5, Bow Summit 3/5, Simpson 4/5). Pit scores (phase vs constant): |HS| 13.7 vs 14.3 (Goat's Eye),
16.2 vs 17.1 (Bow), 24.4 vs 27.8 cm (Simpson); boundary F1 0.27/0.26/0.27 vs 0.21/0.25/0.15; grain, hardness and
weak-layer scores within +-0.06. Decision: the phase method replaces the constant method for ERA5-only seasons.
Both remain too shallow (pit HS bias -7, -14, -24 cm), so ERA5 still under-delivers plot snowfall; CaSR (ADR-028)
gets the same test.

## ADR-027 Observation-side variability is measured before model-vs-pit differences are interpreted
User ground rule (2026-10-01): do not assume the observer or the model is wrong. Differences between the model
and a pit can come from the model, observer judgement, pit position within the plot, transcription, or the
comparison method. Transcription is measured (ADR-017: negligible). The rest is bounded with observations only:
consecutive pits at the same plot scored with the same metric as model-vs-pit (`baseline/obs_noise.py`). Real
change over the gap is included, so these are upper bounds on pure observation noise. Stability-test failure
heights from the pit records locate weak layers independently of grain-type judgement and are used to check
model weak layers that observers did not classify as persistent. Comparison settings (+-5 cm weak-layer window,
+-2 cm boundaries, same-class/hardness-within-0.5 grouping of model elements) are fixed a priori; results are
reported, not tuned. Signed hardness difference (`hardness_bias_index`) is reported to separate offset from scatter.
First result (1996-2026, 515 pits at three plots): pit vs next pit at the same plot 7-14 days later (164 pairs):
grain agreement 0.63, hardness MAE 0.69 (bias +0.14), boundary F1 0.41, weak-layer recall 0.82, precision 0.81;
0-3 days (6 pairs) and 3-7 days (13 pairs) are similar but too few to separate observer from change.

## ADR-028 CaSR v3.2 reanalysis for seasons without station data (README §6 source)
Network access to hpfx.collab.science.gc.ca enabled by the user (2026-10-01). CaSR (ECCC, ~10 km, hourly,
1968-2024; precipitation from the CaPA analysis, which assimilates gauges) is the README's planned back-cast
source. The tile covering all three plots (rlon211-245_rlat421-455) is downloaded whole per variable/period (files
are chunked one full tile per hour, so range reads save nothing) to data/raw/casr with a manifest; nearest-cell
hourly series are extracted per plot in SI (`snowagent ingest casr`). It must beat ERA5 (phase transfer) by the
same leave-one-season-out test on 2021-24 (CaSR ends 2024) before it is used.
Chance-level check (station-driven 2021-26 runs, old Goat's Eye location; 73 pits): after grouping, model profiles
have 24-31 layers (15-21 persistent-class) vs 8-10 observed layers (4.5-4.7 persistent). With a +-5 cm window,
model persistent layers cover 69-81% of the column and observed ones 58-74%. Test failures fall at a model
persistent layer in 92% / 92% / 53% of cases (Goat's Eye / Bow / Simpson) and at an observed persistent layer in
78% / 90% / 47%, i.e. only modestly above (or below) the coverage expected by chance. Consequence: the weak-layer
recall/precision reported so far (+-5 cm, any number of layers) discriminate poorly and must be reported with
their chance level; they say little about model or observer skill. Required next: a chance-corrected weak-layer
score (hit rate minus coverage, or permutation of layer positions) and alignment-based comparison (DTW,
sarp.snowprofile.alignment, being installed). The difference in layer count (model ~3x observed) is itself a
measured structural difference; which resolution is "right" is not established and is not assumed.
Result (2026-10-01, `snowagent era5-transfer-loso --reanalysis casr|era5 --seasons 2021,2022,2023 --methods phase`):
CaSR nearest cells are 3-7 km from the plots (cell heights 2038/2357/2004 m), no time shift (temperature r 0.96-0.97
at lag 0), but daily precipitation correlates less with the gauges than ERA5 at Goat's Eye and Bow (0.72-0.73 vs
0.80; Simpson equal) and the Goat's Eye cell has < half the Sunshine gauge total. Held-out HS-sensor MAE: CaSR
worse than ERA5 in 7/7 completed plot-seasons (mean 0.287 vs 0.184 m); pit |HS| 20.9 vs 16.6 cm. Two CaSR runs
(2023-24 Goat's Eye and Bow) aborted in the engine (not investigated further). Decision: CaSR not adopted; ERA5 with
the phase transfer remains the source for seasons without station data. Raw CaSR files stay in data/raw/casr.

## ADR-029 DTW alignment similarity as the primary profile score (paper §7.5)
sarp.snowprofile.alignment was removed from CRAN (2026-02-02); the last archived release 2.0.2 (with
sarp.snowprofile 1.4.1) is installed from the CRAN archive and called through r/dtw_similarity.R (JSON in/out).
Package defaults are used unchanged (simType HerlaEtAl2021, 0.5 cm resampling, open end); native-depth similarity
is primary and HS-rescaled similarity is reported alongside (spec: rescaling must not hide HS error). Grain forms
are reduced to IACS main classes plus MFcr/IF. Raw engine layers are compared (no grouping); grouping changes the
result by < 0.005, so the earlier grouping choice does not drive conclusions. The observation ceiling at each plot
is measured the same way (pit vs next pit <= 14 days).
Update (user, 2026-10-01, later): Goat's Eye plot at 51.089530 N, 115.754620 W, elevation 2280 m (pit headers).
The DEM gives 2281 m at this point (5x5 range 2275-2287 m), so location and elevation now agree; the earlier
marker (51.08588, -115.75672, DEM 2190 m) is superseded. The Sunshine AB station is nearby, not at the plot (user);
it remains the Goat's Eye temperature/precipitation source. Goat's Eye ERA5 transfer and runs are regenerated.

## ADR-030 User logger-database exports (2014-2020) as station actuals
The user supplied exports of the same FTS360/BYK logger network (README §6 "User's FTS360 archive", so not a new
source): an all-stations CSV (Dec 2014 - Nov 2018), the full Simpson Lower table (Jan 2015 - Mar 2020, with
humidity) and the Bow Summit gauge as MS Access XML (Mar 2016 - Jun 2019). They are archived unchanged in
archive/byk_export with sha256 and converted (`snowagent ingest byk`) to per-station CSVs with FTS360 column
names, then QC'd by the same code as the API records (`fts360.parse_frame`; `load_station` joins both archives,
FTS360 wins on overlap - there is none, the API starts 2021-05). Choices and checks:
- Time zone: MST (UTC-7) fixed. Evidence: warmest hour 13-16 local, no DST gaps/duplicates; the user's Power BI
  dashboard (same loggers) matches the API exactly after +7 h.
- Station identity: logger names map to the config keys ("Avi - BYK Sunshine Village" -> sunshine_village_ab_env,
  etc.). Not testable by overlap; supported by matching sensor sets and by Oct-May gauge totals (Sunshine 828/816
  mm in 2016-17/2017-18 vs 587-992 mm 2021-26; Bow 604/537 vs 377-677 mm).
- Sentinels 6999 (all fields) and -999 (wind direction) -> missing. Gauge: cumulative PC where present (Bow),
  otherwise the logger's hourly increment H2O_Eq_1hr_mm (Sunshine), with the same bad-increment flags.
- Files overlapping for a station (Simpson Lower, Bow gauge) agree exactly (0 differing values).
Gaps that remain: no humidity except Simpson Lower; Sunshine gauge starts 2015-12-17, Bow gauge 2016-03-22; nothing
for Sunshine/Lookout/Bow station after 2018-11-06 or the Bow gauge after 2019-06-13 until the API (2021-05).

## ADR-031 Hand-hardness relation BELLAIRE (was the engine default MONTI)
Key verified in the installed engine (b324cbd): `[SnowpackAdvanced] HARDNESS_PARAMETERIZATION`, values MONTI (default),
BELLAIRE, ASARC (Stability.cc mapHandHardness). Hardness is computed from the element state for output and stability
indices only; a rerun with ASARC gave an identical snowpack state. Evidence (docs/verification/baseline_2021_2026.md):
model density at pit layers is unbiased (+11 kg/m3) but MONTI hardness is ~1 step soft at matched density and class;
BELLAIRE (continuous A + B*rho per grain class) is chosen in 28/28 leave-one-season-out folds and beats MONTI on
27/28 held-out seasons (hardness MAE 1.27 -> 0.99 on 435 ERA5-era pits, 1.00 -> 0.93 on 73 station-era pits), with
DTW similarity unchanged (+0.008 / -0.003). Earlier run artifacts keep MONTI; saved runs can be rescored with
`hardness_diag.rehardness` (port of the three relations, validated against engine output to 0.05 steps).

## ADR-032 Real terrain domains: Copernicus DEM window, ESA WorldCover land cover, 600 m units, site units
Land cover: ESA WorldCover 2021 v200 (10 m, CC BY 4.0, AWS Open Data), fetched under the user's terrain approval
(2026-09-30, "see if you can get terrain ... on the internet"; the spec defines terrain as DEM + land cover); raw
tile in data/raw/esa_worldcover with manifest. Classes map to contracts.LandCover in ingest/worldcover.py (tree
cover/mangrove -> forest; shrub, grass, crop, wetland, moss/lichen -> open; bare/sparse -> rock; snow/ice ->
glacier; water -> water; built-up -> unknown), resampled by mode to the DEM grid; unit class = majority.
Domain (`snowagent prepare-domain`): a square in UTM 11N centred on a point, snapped to the 30 m DEM grid, DEM
window extended 15 km for horizons; unit blocks align with the boundary. Unit size must be a multiple of 30 m
(1000 m is not); 600 m chosen after inspecting the Goat's Eye 6 km domain (51 supported units spanning all aspect
sectors, 2123-2635 m, slopes 2-39 deg; 1200 m leaves 12). The DSM includes canopy (forest units are unsupported
anyway). Site units (`--sites`): named study plots added as the flat, open, unshaded 30 m column of ADR-026,
listed first so point queries inside them return the site column; they change the terrain version. Needed
because the Goat's Eye plot is a clearing inside a forest-majority 600 m block.

## ADR-033 Forecast-case inputs carry their real availability (no reanalysis after its publication time)
For an archived forecast issued at I (= GFS initial time + 5 h, the assumed dissemination delay):
history = station-first plot forcing with ERA5 fill, declared 5-day latency (ERA5T), so the replay checkpoint is
at the last 00 UTC with ERA5 available (I - 5 d, floored); recent = the same station forcing with the fill taken
from each day's 00 UTC GFS leads 1-24 h (`assemble(..., reanalysis="gfs_day1")`), declared 5 h latency, used to
advance the state to the forecast initial time; forecast = the raw GFS run at the plot's GFS point. Both actuals
series are written past I so `available_by` is exercised; the pipeline refuses later data. GFS is not
bias-corrected: over the 40 days before the first case the station was 3.4 K warmer than GFS day-1 at plot
elevation; a lead-dependent correction is a learned component and needs its own LOSO test.

## ADR-034 Visitor Safety dashboard history (2015-2026) as a third station archive
The user's Power BI dashboard history ("FTS Data Visitor Safety Historical Data") holds hourly records Oct 2015 -
Jul 2026 for six combined areas (two loggers each), including Nov 2018 - May 2021, which neither the FTS360 API
nor the logger exports cover. Its record table is extracted without the station table (credentials) to
archive/fts_dashboard (sha256 of the .pbix recorded; the .pbix stays out of git). Each dashboard column was mapped
to a station only after checking it against the overlapping FTS360/logger records (+7 h, MST->UTC): identical for
every temperature, humidity, wind, Bow/Simpson/Bosworth/Stanley snow depth column; Sunshine temperature 94%, snow
depth 91%, pillow 94% identical; gauge totals r = 1.00 (79-94% of hours identical). Bow Summit humidity is not in
the dashboard (ERA5 fill remains). Precedence in `load_station`: FTS360 API, logger exports, dashboard.
Result: measured temperature and precipitation for all three plots in every season 2016-17 .. 2025-26
(Sunshine gauge Nov-Apr 427-835 mm, Bow gauge 255-559 mm); 2015-16 partial (Sunshine gauge from mid-December).

## ADR-035 Site tool data: season runs with daily restart states and a daily GFS forecast archive
For banff-snowpack.netlify.app (`snowagent.web.build`), each plot-season is run once from a snow-free 15 Sep with
6-hourly profiles and a restart state at 00 UTC every day (`[Output] SNOW_DAYS_BETWEEN = 1`, `FIRST_BACKUP = 0`,
verified in the engine source: backups `<id>.sno<YYYYMMDDHHMM>`; defaults unchanged for all other runs). For
Nov-Apr 2021-26 every day's 00 UTC GFS run is then simulated 72 h from that day's state (6 h of the measured
forcing as precipitation lead-in), giving forecasts at any 6-hourly time with lead <= 72 h. GFS is used raw: the
plot precipitation factor (ADR-024) corrects the station gauge and is not applied to GFS (it was not tested there).
The forecasts' initial states use the measured forcing with ERA5 wind/radiation up to the issue time, which was not
yet published then; the strictly availability-honest chain is the Phase 2 pipeline (ADR-033), whose results this
does not replace.
Measured-weather seasons: Goat's Eye and Simpson 2015-16 .. 2025-26, Bow Summit 2016-17 .. 2025-26 (ADR-030/034/036;
the Bow gauge starts 22 Mar 2016); earlier seasons ERA5 with the phase transfer (ADR-025), daily profiles at 18 UTC.
A simulated profile that fails the layer contract (seen once, in a Bow Summit 2017-18 run with ERA5 humidity: a
1 cm residue at 0.91 degC on 30 May 2018) is left out and listed in the season file with the reason, not altered.
Display layers merge adjacent elements with the same grain form, flags and hand hardness within 0.5
(thickness-weighted density/temperature/water); scores use the same agreement code as the baselines.
Every season file carries a run_id, the engine version, the hash of the configuration actually run (after any
numerical retry) and the sha256 of the SMET forcing the engine read; each forecast carries its own forcing hash and
the run_id of the season run that supplied its initial state; pits are listed by profile_id.
The web data (~100 MB) is not stored in git. (Corrected 2026-10-03, ADR-045: `web-build` regenerates it
only where the ERA5 cache, also not in git, is present, and the daily `update build` only the live season, so
in practice the deployed site holds the only full copy; `snowagent update restore-web` restores it from there.)

## ADR-036 Per-station logger tables (2014/2015 - 2026) from the Visitor Safety station reports
The user's four per-station Power BI reports (Bow Summit 2014-now, Simpson Lower/Upper 2015-now, Sunshine Village
2015-now) contain the full logger record tables of the same FTS network (README §6 "User's FTS360 archive"). Each
record table is extracted once (`snowagent ingest byk --station-report <pbix>`), without the station table
(credentials) and with measurement columns only (no administrative columns such as editor names), to
archive/byk_export/station_tables/<station>.csv.gz with the source sha256, row count and time span in a manifest;
the .pbix files stay out of git (data/raw/byk_station_tables). Re-extraction reproduces the archived tables
exactly. `snowagent ingest byk` merges them with the earlier logger exports (ADR-030): per station, the file with
the most variables wins and the others fill gaps. Checks:
- Times MST (UTC-7) like the other exports; after +7 h Bow/Simpson temperature, humidity, snow depth and wind equal
  the FTS360 API exactly (2021-26) and the earlier exports exactly where they overlap (0 differing values).
- The Sunshine table carries each variable twice under logger aliases (Temp/TA, HS/SD; identical where both are
  set): one canonical name per variable, the alias fills gaps. Its hourly increment (H2O_Eq_1hr_mm) is dropped
  in favour of the 15-min cumulative gauge PC; the "_Raw_" columns (pre-cleaning logger values) are not used.
Effect on plot forcing (15 Sep - 30 Jun): Bow Summit humidity measured instead of ERA5 for 2015-16 .. 2020-21
(5,900-6,900 h per season); Goat's Eye and Simpson 2015-16 get the Sunshine gauge from the start of the season
(+96 mm over ERA5 fill) and become measured-weather seasons; 51 h of Sunshine gauge in Dec 2025 - Jan 2026 that the
API lacks (+12 mm). Remaining gaps: Lookout humidity (Goat's Eye) 2015-18 and most of 2024-25; Bow gauge before
22 Mar 2016; no station record before Dec 2014 (Bow) / Jan 2015 (Simpson) / Aug 2015 (Sunshine).

## ADR-037 Daily update: live season, public reports, dropped-in profiles (user request 2026-10-01)
The user asked for the site to keep evolving: collect weather periodically, search public report and profile
sources for new data, and accept new profiles. This brings forward part of README §9 Phase 8 (operations); its
acceptance (14 unattended days) is not yet claimed. Choices, simplest first:
- Sources. Avalanche Canada MIN (open API) is added to README §6 at the user's request: reports within 15 km of
  a plot, raw JSON archived unchanged per version in `archive/min`, parsed to `obs.public.PublicObservation`
  (no usernames/account ids; distance to each plot). They are context beside the simulations, never engine input.
  Snow Scope (no API key available), Avalanche Lab (shared database only inside its app) and SnowPilot (its
  Cloudflare front returns 403 to automated requests from cloud addresses) are used through their exports: PDF,
  CAAML or photos dropped in by the user.
- Drop-in. A Netlify Forms upload on the site (team login protects it; no new secret), retrieved by the daily
  run; files filed unchanged into the existing `profiles/<season>/...` folders (`obs.inbox`, receipts in
  `observations/inbox/received.jsonl`, no observer names collected). CAAML v5 and SnowPro are read exactly; PDFs
  and photos go through the existing vision transcription (GUIDE.md), marked transcribed. CAAML of other versions
  is kept but not yet read (follow-up: a CAAML 6 parser).
- Live season. ERA5 reaches the mirror ~3 months late, so the current season fills unmeasured variables (wind,
  radiation, gaps) from the GFS day-1 composite (ADR-033) until ERA5 is published; a missing day's run falls back
  to the previous run's 25-48 h leads (counted in the forcing notes). Every day's 00 UTC GFS forecast is stored
  once in `archive/live_forecasts/` and never recomputed; one produced more than a day after its issue time is
  flagged `computed_after_issue`.
- Scheduler. A daily Claude Code routine in this environment running `docs/operations.md`: it already holds the
  FTS360 credential (proxy), the Netlify connector and repository access, and it does the PDF transcription that
  needs a vision model; deterministic steps are `snowagent update fetch|build`. A cron/CI runner can run the same
  commands except transcription and deploy credentials.


## ADR-038 Observation steering: pits update the simulated depth in season (user request 2026-10-01)
The user asked that observed pits both improve the model generally and inform the running season, with explicit
weights per data type. Tested on 156 pit pairs, 11 seasons, weight chosen leave-one-season-out and scored on the
next pit (docs/verification/observation_steering.md).
- In-season update (adopted). At the first 00 UTC after a study-plot pit, the restart state's layer thicknesses
  are scaled toward the pit's snow depth with weight 1 (chosen in 11/11 held-out seasons; next-pit depth error
  15.3 -> 7.4 cm, better in 11/11 seasons; grain agreement 0.473 -> 0.494). No update when the model has < 20 cm.
  The site's measured-weather profile is the steered run; the free run is kept and shown beside it. A profile at
  a pit's own time never uses that pit; forecasts start from the steered restart state (copied, principle 4).
- Structure re-initialisation from the pit: best model grain agreement (0.564) but depth error 12.8 cm; not
  adopted. Persistence (previous pit) still has the best hardness and boundaries, so the observed pit stays on
  screen beside the simulation.
- Weights per data type (current):

  | data | role | weight / how chosen |
  |---|---|---|
  | measured plot weather | drives the engine | 1 where QC ok; gaps filled ERA5/GFS day-1 (flagged) |
  | precipitation | engine input x plot factor | factor chosen LOSO on sensor depth (ADR-024); pit-weighted target tested (below) |
  | plot snow-depth sensor | calibration target | (1 - pit_weight) of the precipitation target |
  | study-plot pit depth | in-season state update | w = 1 (LOSO); OI estimate 0.81 with 7.2 cm pit noise |
  | study-plot pit layers | scoring; re-init tested | 0 in the state (not yet better than depth-only) |
  | MIN reports, test pits | context on screen | 0 (not engine input) |

- General learning. Pits enter the precipitation-factor choice through `calibrate.loso(pit_weight=...)`; the
  factor is adopted only if it improves held-out seasons (principle 3). Results recorded in the verification doc.
  11-season result: Bow Summit and Simpson keep 1.15; Goat's Eye 0.9 is adopted (chosen in 11/11 folds at pit
  weight 0 and 0.5; sensor MAE 16.3 -> 13.0 cm, pit depth error 18.0 -> 10.1 cm). Pit weight 1 alone chose 0.8,
  worse on the sensor; the recorded pit weight for the precipitation target is 0.5.

## ADR-039 Pit updates restart the layering from the pit (supersedes the depth-only update of ADR-038 on the site)
The product goal is layered structure, so the in-season update now takes the pit's layering: thickness, grain form
(-> SNOWPACK microstructure by class medians), hand hardness -> density from the pits' own measured pairs, model
temperatures, densities scaled to the mass the depth update would carry. Against the depth update on 156 next-pit
tests: grain agreement 0.494 -> 0.584 (10/11 seasons), hardness MAE 0.910 -> 0.788 (9/11), boundary F1 0.223 ->
0.282 (11/11); depth error 6.8 -> 8.8 cm (worse in 11/11, still below the free run's 12.1). Trade accepted:
structure over 2 cm of depth. A pit without usable layers falls back to the depth update. Persistence still has
the best layer boundaries (0.348), so the observed pit stays on screen. GFS forecasts already stored in
`archive/live_forecasts/2025-2026` (computed after issue) keep the depth-updated initial states they were made from
(their `initial_state_run_id` says which); they are not rewritten.
Weights table (ADR-038) row change: study-plot pit layers -> state, full weight (replace the column).
Not yet tested: a weight below 1 for the layering (blending the model's and the pit's layers).
Melt-out check (last day with HS > 5 cm vs the plot sensor, 21 seasons with sensor records at melt-out):
pit-restarted run median -1 day (mean -2.4), free run median 0 (mean -1.2); no systematic later melt-out (Bow
Summit 2024-25: +3 days restarted, -3 free).

## ADR-040 GFS forecast correction (constant per plot): tested, not adopted
GFS 00 UTC runs Nov-Apr 2021-26 against the measured plot forcing (gauge hours only, 7566 forecast days; raw rows
artifacts/gfs/gfs_vs_obs_by_lead.csv, scripts/gfs_correction/). At the plots GFS (lapse-rate adjusted) is colder
than measured by 2.1 K (Bow Summit), 3.4 K (Goat's Eye) and 3.9 K (Simpson), the same at every lead; measured
precipitation is 1.02x (Bow Summit), 1.3x (Goat's Eye) and 1.5x (Simpson) GFS, and on days with > 15 mm GFS gives
half. Leave-one-season-out constants (temperature offset; precipitation factor = measured/GFS total) cut the
held-out temperature error from 2.3-3.9 to 1.2-1.6 K in 15/15 plot-seasons, but the precipitation factor did not
reduce run-by-run precipitation error (it inflates false storms).
Engine test, 15 plot-seasons, forecasts from the same (pit-steered) states, scored against the measured-weather
run at the same time (forecasts with a pit update inside their window excluded):

| 72 h snow depth error | raw | temperature | temperature + precipitation |
|---|---|---|---|
| all forecasts (cm) | 5.12 | 5.25 | 4.86 |
| storms, > 10 cm gain (cm; bias) | 12.5 (-11.7) | 14.7 (-14.4) | 12.2 (-11.8) |
| held-out plot-seasons better than raw | - | 7/15 | 7/15 |

Not adopted (principle 3: most held-out seasons). Temperature alone makes depth worse (more settlement). The storm
deficit is a timing/amount problem a constant cannot fix. Next: storm-conditional correction (quantile mapping of
24 h totals) or an ensemble/second model; HRDPS where available. The hook stays (`gfs_correction` per plot,
none configured).

## ADR-041 Sunshine Village webcams as checks (user request 2026-10-02)
The user asked whether Sunshine webcams could help and approved collecting them. Banff Sunshine's own site is not
reachable from this environment (connection refused by the network policy); its cameras are also published through
Windy Webcams with public image URLs: the snow stake (new-snow board with a 0-50 cm stake, 2195 m) and Trappers &
Standish (sky/terrain). Each daily update captures each camera's current and last-daylight image (the update runs
before winter sunrise, so the daylight image is the useful one). Stored only when new and younger than 48 h, so the
off-season placeholder (feeds unchanged since May/June 2026) is listed, not kept; resized to <= 1280 px (~100 kB) to
keep the repository small, with the original's hash and time recorded. Readings (new snow on the board, sky state)
are transcribed by the daily routine into `observations/webcams/readings.jsonl` with nulls rather than guesses.
Use: checks only (gauge/new-snow totals at Sunshine, GFS storm totals, clear-night counts against the radiation
fill), never engine input, until a season of readings is shown to help on held-out data.

## ADR-042 Storm-only GFS precipitation correction (quantile mapping): tested, not adopted
Follow-up to ADR-040 at the user's request. Quantile mapping of GFS 24 h totals to the measured plot precipitation,
fitted per plot and forecast day on the other seasons, applied to all days or only above 5 / 10 mm
(scripts/gfs_correction/storm_qm.py; rows artifacts/gfs/storm_qm_days.csv). Held-out, 7566 forecast days:
storm days (> 15 mm measured) rise from 51 % to 68-72 % of the measured total, but GFS's false storms are inflated
as well: mean 72 h total error 4.44 mm raw vs 4.53-4.65 mm mapped; better in 3-7 of 15 plot-seasons (24 h: 2-5).
Not adopted; no engine test, since the forcing it would feed is worse in most held-out seasons. A single
deterministic GFS run cannot tell a real storm from a false one (day-1 correlation with the gauges 0.79, day 3
0.64), so post-processing it is not enough. Next options: the GEFS ensemble (NOAA open data, same archive family as
GFS; storm probability and spread), or a higher-resolution model (HRDPS; ECCC hosts are blocked here, so it needs
another route). Webcam stake readings (ADR-041) will add an independent new-snow check once the cameras resume.

## ADR-043 Daily update flags stale and failed inputs in code (review 2026-10-03)
A review of the unattended daily update (ADR-037) found inputs that could go stale, be lost or be cut without
anything in the outputs saying so; staleness was judged only by the routine reading status.json. Choices:
- FTS360 replies. A 200 reply with fewer data rows than the month's existing raw file (empty and header-only
  replies included) never replaces it, and the archive sync never replaces an archived month with a raw file with
  fewer rows. The reply is still logged in the manifest (sha256, `data_rows`); the event is a warning in the fetch
  output. Equal or more rows replace the file as before (the current month grows; revised values are kept).
- ERA5 fetch. Only a month the mirror does not have (HTTP 404, or no meanflux file in the bucket listing) is
  `not_yet_available`; any other failure (a failed listing, connection errors that fsspec wraps in
  FileNotFoundError, a broken file) is listed under `errors` with its exception text and is a warning. A month still
  unpublished 122 days after it ended (the mirror's ~3 months + 30 days) is a warning, and an extracted month with
  hours lacking flux values is reported (detected only; not re-extracted automatically).
- ERA5 latency constant. `weather.sources.ERA5_LATENCY_S` stays 5 days: it is ERA5T at ECMWF, the availability
  the Phase 2 cases are declared with (ADR-033: what a real-time chain could know), and their verification numbers
  depend on it. Setting it to the mirror's ~3 months would move each case's analysis time three months back, out of
  the Nov-Apr GFS archive the recent series needs. The mirror's latency is recorded beside it
  (`ERA5_MIRROR_LATENCY_S`, 92 days); a case built for a current issue time with this mirror has an incomplete
  history series, which `write_plot_series` refuses (not filled), and the live site uses the GFS day-1 fill
  (ADR-037).
- GFS runs. The daily fetch now (re-)extracts every run of its 21-day retry window that is missing from the archive
  or incomplete there (fewer points or leads, or unreadable: `gfs_archive.run_complete`, the check `ingest gfs`
  already used); the archive sync still replaces a copy only by a larger extract. Runs of the live season past the
  window are listed as permanently missing/incomplete in the fetch output and as warnings in status.json; they are
  not re-extracted automatically (`snowagent ingest gfs` can redo them).
- Forcing cut. Where the season forcing has an hour with neither a station value nor a fill (live: a GFS gap longer
  than the 2-day previous-run fallback), the season still stops at the hour before (no filling), but the cut is now
  a warning in the build output and status.json and a forcing note: the variables, the gap, the cut time and the
  complete hours after the gap that are not used.
- Staleness in code. `update build` computes each plot station's last record and the latest archived GFS run and
  writes a `warnings` list to status.json (level, source, message, last_record_utc, age_h, most severe first),
  shown as a plain-text banner on the site; the runbook's thresholds are constants: a station more than 24 h behind,
  a GFS run more than 48 h old. Stations checked are those the plots use (config/plot_forcing.yaml: forcing
  variables and snow-depth check), now including Simpson Upper (Simpson temperature/humidity backup). Each station
  message names its role and what is used instead now (e.g. "Lookout supplies Goat's Eye humidity: GFS day-1 fill
  used instead"). Levels: info (expected, no action), warning (degraded or lost input); no warning fails the run.
- Seasonal stations. The user (2026-10-03) says Lookout is seasonal, off for the summer, not retired.
  `seasonal_stations` in config/plot_forcing.yaml lists it with `off_months` June-October (its 2021-26 record:
  summer outages from June, back between mid-September and October); stale in those months it is an info note
  ("seasonal station, off for the summer (expected)"). Outside them it is a warning, because a winter outage (as in
  2024-25) leaves Goat's Eye humidity to the GFS fill. A station listed without `off_months` is always info.
- Not done: fetch-time events (FTS360 replies kept out, ERA5 errors) are in the fetch output only, not carried into
  status.json; the routine reports both lists (docs/operations.md step 6).

## ADR-044 Daily update contains failures, exits non-zero, logs its runs and takes a lock (review 2026-10-03)
The same review (ADR-043) found that one exception stopped the whole unattended run and that nothing outside the
routine's own transcript recorded what ran. Choices:
- Error boundaries. Each source of `update fetch` (FTS360, GFS, ERA5, MIN, inbox, webcams) and each part of
  `update build` (observed set, each plot's season, public reports, index, the status checks) runs in its own
  boundary (`ops.update.Steps`): an exception is recorded as `{"step", "error": "<type>: <message>"}` in
  `failed_steps` and as an `error` warning (source `update:<step>`, with what the failure leaves undone), and the
  run goes on. Inside FTS360 each station is its own step and the archive sync runs either way; a 401/403
  (`CredentialRefused`) concerns the credential, not the station, so it is one failure and the remaining stations are
  listed as skipped. A failed GFS archive sync keeps the fetch output (`archive_synced: false`, the script's stderr
  tail in the error); the runs are redone at the next fetch since the archive still lacks them. The build always
  writes sites.json and status.json; a failed plot keeps its previous build on the site and is an error warning
  there. Results are `ok: false` when any step failed. Nothing is retried or filled in place of a failed step.
- Exit code. `update fetch` and `update build` print the whole JSON result, then exit 2 when any step failed (the
  code the CLI already uses for errors, `_emit_error`) and 0 otherwise; an uncontained crash keeps Python's 1 with
  its traceback. The routine can tell a partial run from a clean one without parsing the output. The rule is a pure
  function (`ops.update.exit_code`); the CLI is tested with typer's CliRunner.
- Run log. Each `update fetch`/`update build` appends one JSON line to `archive/ops/runs.jsonl` (start time UTC,
  command, ok, exit code, duration, failed steps with errors cut to 200 characters, a few counts, warnings per
  level), so there is a history beside the overwritten status.json and it is committed with the raw files (a few
  hundred bytes a run, ~0.3 MB a year). It is written by the CLI wrapper (`ops.update.run_command`), not by
  `fetch()`/`build()`, so library calls and tests do not touch it. A crash outside the step boundaries is logged
  (exit code 1) before it is raised again; a log that cannot be written is a failed step (`run_log`), not a crash.
- Lock. `update fetch` and `update build` share one lock, `data/update.lock` (not committed), created only if absent
  (O_EXCL) and holding pid, host, command and start time; overlapping runs could otherwise interleave writes to the
  manifests, the MIN state and the archive syncs. A second run while it is held does nothing, prints the holder and
  exits 3 (logged). A lock is stale, and taken over with a warning in the result, when it is older than 3 h (assumed
  above any normal daily fetch or build; the run log's `duration_s` will show the real times) or its pid is no
  longer running on the same host (a pid from another host cannot be checked, so only age counts there). The holder
  deletes it on exit, only if it is still its own. Taking over a stale lock is serialised by an `flock` guard
  (ADR-047). Library calls (`fetch()`, `build()`) do not lock; the
  CLI does (`ops.update.run_command`). `update bootstrap` is not locked (it only restores missing files).
- Missed run on the site. status.json gains `stale_after_h.update` (36 h: a daily run missed, with half a day of
  margin) and the site shows a banner, above the data warnings, when its `generated_utc` is older than that (36 h
  if the field is absent), so a missed or crashed daily update is visible to visitors without a separate service.
- Step errors go to the committed run log and the public status.json, so `failure()` masks the value of the
  FTS360 credential (`FTS360_TOKEN`, if set) in the error text; the other sources need no credential.
- Not done: a watchdog independent of the routine (it would need a scheduled job outside it) is the owner's
  decision; nothing was scheduled here.

## ADR-045 Publish only what git and the local site data hold (review 2026-10-03)
The review of the daily routine (ADR-043/044) found that the runbook deployed `web/` before committing and pushing
the raw files, and that nothing stopped a deploy of incomplete site data. Choices:
- Order. Step 5 commits and pushes the raw files and the run log (`archive/`, `profiles/`, `observations/`)
  first and deploys only after the push succeeded; a failed push means no deploy that day. The live season's
  forecasts are stored once in `archive/live_forecasts/` and never recomputed (ADR-037), so with the old order a
  container reclaimed between deploy and push left the site showing forecasts that git does not have. The new order
  can at worst leave the site a day behind git, which the next run repairs.
- Deploy check. `snowagent update check-deploy --web <copy of web/> [--reference <deployed sites.json>]`
  (`ops.deploy.check_deploy`) runs before every deploy and exits 2 with a list of problems; the runbook deploys
  only on exit 0. `web/data` is not in git, `update build` regenerates only the live season and writes
  `sites.json` from the season files present (`web.build.write_index`), so a deploy from a container with
  incomplete `web/data` would silently drop seasons from the site. Checked: the static files; every file listed in
  `data/sites.json` (season, forecasts and public files) is a relative `data/*.json` path, exists and parses; every
  plot of the site is listed and has seasons; `data/status.json` has a `generated_utc` at most 6 h old
  (`DEPLOY_STATUS_MAX_AGE_H`: the deploy follows the day's build, so an older one means no build ran since;
  `--max-age-h` for a deliberate redeploy) and not in the future; no update run holds a valid `data/update.lock`
  (ADR-044). With the deployed site's `sites.json` as reference (downloaded by the routine beforehand; the check
  itself makes no network call): no site or season of the deployed site is missing (which also means no fewer
  seasons per site), no season loses its forecasts or public file, and the local index is not older than the
  deployed one (a container that missed builds would roll the live season back). Without a reference it refuses
  unless `--no-reference` (ADR-047). It reads only; nothing is repaired or deleted. Parsing all ~140 files of the
  current site takes ~3 s.
- Restore. `snowagent update restore-web [--base-url https://banff-snowpack.netlify.app] [--out web/data]
  [--force]` (`ops.deploy.restore_web`) replaces the manual fresh-container step (download every `data/` path of
  the deployed `sites.json`, and `status.json`). It runs only when `web/data/sites.json` is missing (or with
  `--force`), fetches the deployed `data/sites.json`, then every file it lists and `data/status.json` with
  `requests` (no new dependency or service: it is the site's own public data). Each body must parse as JSON before
  it is written, through a temporary file and a rename, so no partial file is left; listed paths must be relative
  `data/*.json` paths (anything else is a failed step, never fetched); a local file is never replaced without
  `--force` (kept files are not re-checked here; `check-deploy` checks them). `sites.json` is written last and
  only when nothing failed, so a rerun resumes an interrupted restore and fetches only the files still missing;
  exit 2 lists the failed downloads. With `--force` (the local `sites.json` removed first, ADR-047) the deployed
  files replace local ones, including a live season just built, so `update build` is run again afterwards. It
  holds the update lock (`data/update.lock`; exit 3 while a fetch or build runs) and is logged in
  `archive/ops/runs.jsonl` (counts: restored, kept). Tests use a fake HTTP getter; nothing in the tests reaches the
  network.

## ADR-046 No durable off-site copy of web/data, the ERA5 cache or engine states (open: owner's decision)
Recorded 2026-10-03 (review of the daily routine, ADR-045). These are derived and not in git, so between deploys
they exist only in the container that last ran:
- `web/data` (~93 MB, ~140 JSON files; ADR-035). `update build` regenerates only the live season; past seasons
  need `web-build` (~90 min) and the ERA5 cache. In practice the deployed site is the only full copy (Netlify's
  deploy history holds earlier deploys, but nothing here manages or tests restoring from it).
- The ERA5 cache (`data/interim/era5`, monthly box extracts). Every past season's forcing uses it (ERA5 fill and
  wind/radiation). It can be re-extracted from the public NSF NCAR mirror (`snowagent ingest era5`), slowly; the
  current daily container holds only the box heights, so `web-build` cannot regenerate past seasons there today.
- Engine states and checkpoints: the daily restart states of the season runs (ADR-035) are made in the engine
  scratch space (`artifacts/web_work`) and deleted after each run; Phase 2 checkpoint stores (`store/` of a
  workspace) are local. Each is rebuilt by rerunning from the snow-free start, which needs the ERA5 cache above.
  The issued live forecasts, which are never recomputed, are in git (`archive/live_forecasts`, ADR-037).
Options, none chosen (where they go, and any paid service, is the owner's decision under CLAUDE.md):
- A GitHub release asset: a tarball of `web/data` (and of the ERA5 cache) uploaded to a release of this repository,
  e.g. once a season for the closed seasons plus a periodic copy of the live one; no growth of the git history;
  needs release-upload rights in the routine.
- A data branch (orphan) in this repository: simple to restore with git, but each full copy adds ~93 MB to the
  repository and the live season's files change daily, so clones grow; Git LFS moves that to a storage quota.
- External storage (an object-storage bucket or a shared drive through a connector): durable and independent of
  the site, but a new service and a credential, possibly paid.
Interim: `snowagent update restore-web` restores `web/data` from the deployed site (ADR-045), and
`update check-deploy` refuses a deploy that would drop seasons, so the deployed copy is never shrunk by an
incomplete container; the ERA5 cache falls back to re-extraction from the mirror.

## ADR-047 Follow-ups to the daily update review (review 2026-10-03)
A second review of ADR-043 to ADR-046 found gaps in what they promised. Choices:
- FTS360 window. The daily fetch requests from the start of the previous calendar month on every day of the month
  (`ops.update.prev_month`), and the archive sync refreshes the current and the previous month at every run. Both
  used `MonthBegin(1)`, which from the 2nd rolls back only to the 1st of the current month (and on the 1st two
  months back), so a run missed or failed on the 1st, or an archive sync that failed then, lost the previous
  month's last hours from `archive/fts360` with no warning. `fetch_station` still stops requesting a month whose
  file exists 2 days after the month's end, so the cost is one more request per station on the 2nd and one gzip
  comparison per station and run.
- FTS360 request errors. `fetch_station` records a non-2xx reply (also after its retries of 429/5xx) or a
  connection dropped on every attempt in the station's `errors` without raising, so these never reached `warnings`
  or `failed_steps` and `update fetch` exited 0 when every station failed. Now each failed request is a warning
  (station, month, HTTP status and reply text), and a station none of whose requests was answered (closed months
  whose file exists are not requested) is a failed step `fts360:<station>`, so the run exits 2 as for a station
  that raised. A month that fails while others answer stays a warning: the station still delivers. A seasonal
  station in its off months (`seasonal_stations`, Lookout in summer; the owner, 2026-10-03: not retired) never
  fails the run: its failed requests are one `info` entry, as its staleness is (ADR-043). A record with an empty
  error text (a 5xx with an empty body) counts as failed.
- A refused credential is `ingest.fts360.CredentialRefused` (a `PermissionError` subclass), and only that skips
  the remaining stations; a `PermissionError` from the file system (a station folder the runner cannot write) is
  that station's failure, and the others are still fetched.
- Deploy check without a reference. `update check-deploy` without `--reference` ran only the local checks, which
  need just one season per plot, so a container that could not reach the deployed site (restore-web failed, and
  the reference download in runbook step 5.2 failed for the same reason) passed a `web/data` holding only the live
  season, and the runbook then said to deploy, dropping every past season from the only full copy (ADR-046). A
  missing reference is now a problem; `--no-reference` (`check_deploy(no_reference=True)`) runs the local checks
  alone, for a person's first deploy of a new site only. The runbook does not deploy on a day the deployed index
  cannot be downloaded. A local completeness rule (every season from a plot's first one to the live one) was not
  chosen: it would need each plot's first season in config and would still pass a folder whose files were
  replaced by truncated ones.
- Forced restore. `restore-web --force` after a build (the runbook's repair when past seasons are missing) kept
  the build's `sites.json` until the end, so after a partial forced restore the documented rerun found it, restored
  nothing and exited 0, and a forced rerun downloaded all ~140 files again. `--force` now removes the local
  `sites.json` first (it is derived: `update build` rewrites it from the season files present), so the index stays
  missing until a restore completes and a rerun without `--force` fetches only what is still missing. Files the
  forced run did not replace stay the local versions; `check-deploy` with the reference checks them.
- Lock takeover. Taking over a stale lock was read, unlink, create: two runs that read the same stale lock could
  both take it over, the second deleting the first one's fresh lock. Creating, taking over and releasing the lock
  now happen under an exclusive `flock` on `data/update.lock.guard` (`ops.update._lock_guard`), held only for
  those file operations and released by the kernel when a process dies, so the second run sees the first one's
  lock and exits 3. The lock file itself (holder, age, staleness) is unchanged, and `check-deploy` reads it
  without the guard. `flock` is POSIX; the routine runs on Linux.
- Run log merges. `archive/ops/runs.jsonl` is appended by every run, so two lines of history that both appended
  (the routine and a development session) conflicted at the end of the file on merge or rebase, and a push that
  needs `git pull --rebase` would stop on it and skip the day's deploy. `.gitattributes` gives it git's built-in
  `merge=union`: its lines are independent JSON records, so both sides' lines are kept.

## ADR-048 CAAML recognised by content; other XML listed as not read (review 2026-10-03)
The inbox (ADR-037) classified an uploaded `.xml` by content and gave a CAAML v5 file the receipt status
`filed_exact`, keeping its `.xml` name, but the observed-set reader (`obs.observed.add_structured`) opened only
`.caaml` (and SnowPro) files, so a CAAML v5 profile saved as `.xml`, a common export name, was filed and never
read, without a flag. Choices:
- One detector. `obs.caaml.xml_kind` (moved from `obs.inbox._xml_kind`, same rule: the CAAML v5 namespace in the
  first 4000 bytes -> `caaml_v5`; another `caaml` mention -> `caaml_other`; else `xml_unknown`) is used by both the
  inbox and the reader, so a `filed_exact` receipt always means the file is read.
- `.xml` and `.caaml` files under `profiles/` are routed by content, not by extension: `caaml_v5` goes to
  `parse_caaml_v5` whatever the name. A `.caaml` that is not CAAML v5 is now listed as not read instead of failing
  in the v5 parser as a `parse_error` record; the three `.caaml` files in `profiles/` (2018-19, niViz) are v5 and
  are read as before.
- Other XML (`caaml_other`, e.g. CAAML v6 from SnowScope, and `xml_unknown`) is kept unchanged and not parsed, but
  never skipped silently: `obs profiles` (and `build_observed`) report `structured_not_read` and a `not_read` list
  (file, sha256, format, reason), and the daily `update build` lists each one in status.json as an `info` entry
  (source `observed:not_read`), also for a file committed straight into `profiles/`. They are not written as
  observed records: with no layers or time they would only add to the observation counts kept in the run log. A
  CAAML v6 parser waits for the owner's word on whether it changes the data contract.
- Alternatives not chosen: try the v5 parser on every `.xml` and treat failures as parse errors (the reason, "CAAML
  v6, no parser", would be lost in an exception name); rename filed `.xml` files to `.caaml` (raw files are
  immutable and the receipt's `filed_as` would no longer match).
On 2026-10-03 `profiles/` holds no `.xml` file (3 `.caaml`, all CAAML v5) and no inbox receipts exist, so the
observed set is unchanged (`observed_profiles.jsonl` byte-identical before and after); no model output or
verification number changes.

## ADR-049 Printed date and site name of a transcribed pit checked against its filing (review 2026-10-03)
The structured-file path flags a file date that differs from the filename date (`file_date_<d>_differs_from_
filename_<d>`), but the transcription path used the printed date (`header.date_local`) without comparing it with
the filename/inventory date, and never compared the printed site/location name with the folder's study plot, so a
pit printed a year later than its filename, or a "Wawa Test Profile" filed under Simpson, passed without a flag.
Choices:
- Date: `printed_date_<printed>_differs_from_filename_<filename>` when both exist and differ. The printed date stays
  the observation date (as before): which of the two is right is the owner's call, per pit.
- Site: `obs.site_names.printed_site_flag`, conservative. A printed name is flagged only when no run of its words is
  a name of the folder's plot (key, `study_plots` name, `site_aliases`, and the new `printed_site_names` list in
  `config/observations.yaml`; spelling slips accepted at a 0.85 similarity for names of 5+ letters) AND it names a
  place, i.e. has a word that is not generic (study, plot, profile, a province, an elevation band, a month; digits
  are dropped). Flags: `printed_site_name_not_folder_plot:<plot>:<name as printed>`, or
  `printed_site_name_is_other_plot:<plot>-><other plot>:<name>` when it is a name of another study plot. A name
  that matches both the folder's and another plot is not flagged.
- `printed_site_names` holds names the printed fields use for a plot that are not folder aliases: Goat's Eye
  "goats", "ge", "ssv", "sunshine", "shot plot" (they occur with the plot's name, e.g. "SSV Goat's Eye Study Plot",
  "Goat's Eye Shot Plot", "Sunshine Goat's Eye Study Plot") and "brewster rock" (Avanet's place label, "Brewster
  Rock, Alberta", on a 2015 pit 0.45 km from the plot's median location, as close as pits printed "Goat's Eye Study
  Plot"); Bow Summit "bow pass" (the app's place name, "Bow Pass, Alberta", 9 pits); Tak Falls "tak". It is kept
  apart from `site_aliases` because those also classify folders and assign structured files to sites; this list is
  used only for the flag. The owner can move a name out of it.
- The pit keeps its folder's site, its observation time and its place in de-duplication: the new flags do not use the
  `site_folder_differs` prefix that `mark_observation_duplicates` ranks on, so the copy kept is unchanged. Transcribed
  records gain `site_name_as_written` (the printed name; the key structured records already have).
On 2026-10-03 data: 33 transcribed pits carry a date flag (22 filed under a study plot, 20 of them not duplicates)
and 4 a site flag, all under a study plot: Wawa Test Profile (Simpson), National Geographics, Observation Glades
TL and Below Bow Peak "West Nile" at treeline (Bow Summit). The observed set is otherwise unchanged (same 1133
records, ids, times, sites and duplicates; `obs profiles` statistics identical), so no model output or verification
number changes. The opt-in exclusion is ADR-050, the review list ADR-051.

## ADR-050 Exclusion of flagged pits from steering and scoring (owner ruled 2026-10-03: on)
`location_qc` was written to the observed records (inventory GPS flags, distance from the site's median location)
but read nowhere: the pits that steer the site runs (`learn/steer.py`, ADR-038/039) and the pits that are scored
(`baseline/evaluate.py`) are chosen without it, and the printed date/site flags of ADR-049 are new. Whether such a
pit should still steer or count is the owner's call, pit by pit, so nothing changes by default. Choices:
- One switch, `exclude_flagged_pits_from_steering_and_scoring` in `config/observations.yaml` (with the other
  observation QC settings), default `false`; any value other than true/false is an error. "Flagged" =
  `obs.observed.review_reasons`: any `location_qc` entry, or a flag starting `printed_date_` or `printed_site_name_`.
  The structured path's `file_date_..._differs_from_filename_...` is not included (the date there is the app's own
  record; the filename is typed by hand).
- Where: `baseline.evaluate.pits_at_plot` (behind `observed_at_plot`, the one selection used by the site build for
  steering and scoring, the `baseline` command, hindcast, calibration and the diagnostics) and
  `learn.steer.update_pits` (the update-pit selection `steered_run` made inline, now a function; same rule: the
  last pit before each 00 UTC update time wins). Both read the switch when not told explicitly.
- Flag, don't delete: with the switch on, excluded pits are returned with their reasons; the site build writes them
  to the season file as `pits_excluded` (and counts them in its summary), and `snowagent baseline` and calibration
  (each grid row) list them per plot-season, all through `baseline.evaluate.plot_pits`. Hindcast and the steer
  experiment keep the profile_id of every pit they use, and the hardness and observation-noise diagnostics re-select
  the pits of the baseline results they read, so they do not list exclusions themselves. With the switch off these
  lists are empty and the outputs are unchanged.
- With `false` the selection is the same as before (tested against the previous inline rule), so no model output or
  verification number changes.

Decision (2026-10-03, Ben in the project thread, on the 39-pit review list of ADR-051: "disregard these pits"): the
switch is `true`. Every study-plot pit with a `location_qc` entry or a printed date/site flag is kept in the observed
set and on the site as an observation, but neither steers a site run nor counts in scoring; the season files list
them as `pits_excluded`. 22 pits came out of 19 season files (21 that had steered a run, 2015-16 to 2025-26, plus one
scored-only location-flagged pit); those 11 seasons were rebuilt and deployed 2026-10-04. ADR-038/039 and the
precipitation-factor LOSO re-run on the remaining 136 pairs hold (re-initialisation grain 0.483 -> 0.568, hardness
0.913 -> 0.771, boundary F1 0.222 -> 0.277, depth 7.0 -> 9.0 cm; factors 0.9/1.15/1.15 unchanged), see
docs/verification/observation_steering.md. Pit-by-pit rulings (a corrected date, a pit confirmed at the plot) can
still be given later: a pit loses its flag at its source (the transcription record or the inventory QC), not by an
exception list.

## ADR-051 Review list of flagged study-plot pits (`obs flagged-pits`)
The owner rules on flagged pits one by one, so he needs them in one table with what each flag says and whether
the pit changes a site run today. `snowagent obs flagged-pits` reads the observed set and writes
`flagged_pits.csv` and a short `flagged_pits.md` (default `artifacts/pit_review/`, gitignored: derived, rebuilt
in seconds). Choices:
- Rows: every pit filed under a study plot (`category` study_plot) with `review_reasons` (ADR-050). Duplicates are
  listed and marked (`duplicate_of`), and a kept pit names its other copies (`other_copies`), e.g. the Simpson copy
  of the Wawa pit and its Test Profiles copy.
- Columns: profile_id, site, flag types (date/site/location), printed date (the observation date used) and filename
  date (from the date flag when there is one, else `parse_filename_date`), printed site name, location_qc, the flag
  texts, whether it steers a site run (run, update time), the update recorded in built season files, duplicate
  links, unusable, transcription confidence/reviewed/method, folder and source file.
- "Steers a site run" uses the site build's own selection (`pits_at_plot` and `update_pits` for the measured-weather
  seasons of the three site plots, season dates from `config/plot_forcing.yaml`) with the configured switch. Two
  conditions need the run itself (a season cut by incomplete forcing; no update when the model holds < 20 cm), so
  `--site-data` (default `web/data`, read only) adds what the built season files record for each pit.
- Nothing is changed or excluded by the command.
On 2026-10-03 (observed set of ADR-049, switch false): 39 flagged study-plot pits (37 not duplicates), 21 of which
steer a site run: printed date 22 pits (11 steer), printed site 4 (1 steers: the Wawa pit, Simpson 2021-22),
location_qc 16 (11 steer, among them the 17.6 km Wawa pit and the 6671 km Goat's Eye pit 2019-03-24). The rule
agreed with the live site's built season files on all 21 (each recorded as a layer update) and none of the other 18
appears there. An earlier review counted 18 date conflicts, 14 at study plots and 7 steering; this check counts
every transcribed pit whose printed date differs from its filename date (33; 22 under study plots, 20 of them not
duplicates), and the table lists each one.

## ADR-052 The inbox's upload-date prefix is not an observation date (review 2026-10-03)
The upload form's date is optional. With no form date and no date in the original name, the inbox (ADR-037) files
the upload as `<upload date>_<name>` and flags the receipt `observation_date_unknown_upload_date_used_for_filing`.
That receipt lives only in `observations/inbox/received.jsonl`, which the observed-set build did not read, so the
upload date was taken for a filename date: a pit uploaded a day or more after it was dug got a false
`printed_date_..._differs_from_filename_...` (a review reason, ADR-050) and a CAAML v5 upload a false
`file_date_..._differs_from_filename_...`. Choices:
- `build_observed` reads the receipts (`obs.inbox.upload_dated_files`, default `obs.inbox.RECEIPTS`). A file whose
  sha256 and filed name match such a receipt gets the flag `filename_date_is_upload_date`, and its name's date is
  not compared with the printed or file date. When the profile has no date of its own the upload date is still
  used (as before, `date_from_filename`), now with that flag, so the record says which date it is. Neither flag is a
  review reason.
- Filing is unchanged: renaming or not prefixing uploads would change the inbox's naming rule and the receipts'
  `filed_as` for files already filed, and the season folder still needs a date.
On 2026-10-03 there are no inbox receipts, so the observed set is unchanged.

## ADR-053 Phase 0 gate: one line branch, CI on GitHub Actions, setup script (2026-10-04)
README §9 accepts Phase 0 when `snowagent doctor` passes, the SNOWPACK example runs and the tests are green.
`docs/progress.md` recorded it done on 2026-10-01, but the suite was green only in the development container:
a fresh `pip install -e .[dev]` lacked scipy, which pandas needs for `Series.corr(method="spearman")` in the
Phase 2 acceptance checks (`forecast/acceptance.py`), so `test_phase2_acceptance_checks_pass_on_a_clean_run`
failed; nothing ran the tests outside that container; `scripts/build_snowpack.sh` ended with status 1 after every
successful build because the engine's `-v` exits 1; and a fresh container was set up from prose. Choices:
- One line branch: `main`, the owner's choice (it now exists on GitHub). The repository had been worked on
  `claude/...` branches; `main` is the branch the site and the daily update are to follow, named in the workflow
  (`on.push.branches`, one line in `.github/workflows/ci.yml`) and in `docs/project-brief.md`.
- CI on GitHub Actions: the repository is public, so runner minutes are free, and `ubuntu-latest` (4 vCPU, cmake
  and g++ preinstalled) builds the pinned engine in about 5 minutes. Two jobs. `unit`: Python 3.11 with a pip
  cache, `pip install -e .[dev]`, `ruff check src tests`, `pytest -q tests/unit`. `integration` (after `unit`):
  the installed engine prefix and the upstream test fixtures (`Source/snowpack/tests`, the MST96 example) are
  restored from the Actions cache, keyed on the pinned commit read from `scripts/build_snowpack.sh` and the
  script's hash; on a miss the script builds under `$HOME` (`/opt` needs sudo on the runner) and the build is
  saved to the cache straight away, so a failing test does not discard it; ~120 MB cached, the source tree and
  build directories not. `SNOWPACK_BIN` (the variable `engine.snowpack.find_engine` reads) points
  at the cached binary, whose RUNPATH `$ORIGIN/../lib` makes it relocatable; `/opt/snowpack-src` is a symlink to
  the cached copy because `tests/integration/test_engine_physics.py` reads the upstream example from that path.
  `snowagent doctor` runs before `pytest -q tests/integration`, so a missing engine fails the job instead of
  skipping every engine test. Pushes to the line branch, pull requests and manual runs trigger it; a newer run on
  the same ref cancels the running one.
- black: CLAUDE.md lists `ruff + black`, but 83 of 107 Python files are not black-formatted, so CI runs ruff only.
  A repository-wide reformat is one separate commit for the owner to approve; until then black is not enforced.
- scipy declared in `pyproject.toml` (`scipy>=1.11,<2`); it was an undeclared transitive need.
- `scripts/build_snowpack.sh` ends by checking that the installed binary runs and reports its version (`-v`
  exits 1 by design, so its output is checked, not its status) and exits 0.
- `scripts/setup_env.sh`: idempotent fresh-container setup (`.venv` if absent, `pip install -e .[dev]`, engine
  build only when `find_engine` fails, `snowagent doctor`; `--data` adds `snowagent update bootstrap` and, when
  `web/data/sites.json` is missing, `snowagent update restore-web`). It replaces the prose of runbook section 0
  and is meant as the cloud environment's setup command (set by the owner in the environment settings).
Not covered: the Docker engine image stays untested (ADR-002); R (`sarp.snowprofile.alignment`) is not installed
on the runner, so `test_agreement` skips there as it does locally; the workflow has not run on GitHub yet
(no push from the session that wrote it), so its first run is the check of this ADR.

## ADR-054 Season lifecycle: rollover at the configured start, finished seasons rebuilt once ERA5 is complete, as-issued forecasts preserved (review 2026-10-04)
Three gaps in how a season begins and ends on the site:
- `web.build.current_season_year` took the new season from 1 September, while a season starts on 15 September
  (`season_start` in `config/plot_forcing.yaml`, read by `season_forcing`; the hard-coded `09-15` of the update's
  GFS window and gap check agreed). From 1 to 14 September `update build` built a season whose forcing had not
  begun and failed, and the GFS fetch window began in the future (nothing fetched).
- A season keeps `mode` "live" when the ERA5 months of its last weeks were not published at its last build (the GFS
  day-1 composite fills the tail, ADR-037). On 2026-10-04 the three 2025-26 files are live with the nowcast ending
  2026-05-31 (ERA5 2026-06 not on the mirror yet). `fetch_era5` requested only the current season's months and
  nothing rebuilt a finished season, so it would have stayed on its live build for good.
- The forecasts stored as issued (`archive/live_forecasts`, ADR-037, ADR-039) were loaded only while `mode` was
  "live", so a rebuild on the full forcing would have recomputed every Nov-Apr forecast (no longer as issued) and
  dropped the stored forecasts of the other months.
Choices:
- Rollover at the configured start: `current_season_year(now)` switches at `season_start(now.year)` (new helper,
  default `09-15` when the config is not at hand, e.g. an import outside the repository), and `season_start(y)`
  replaces the hard-coded date in `update fetch` and `update build`. From 1 July to 14 September the season in
  progress is the one that just ended: the daily build completes it (its forcing stops at 30 June), the GFS fetch
  keeps archiving the daily runs through the summer as it already did in July and August, and the first build on or
  after 15 September starts the new season. Rejected: a separate off-season with no build, since the daily build is
  what completes the finished season and keeps status.json current.
- The build time is an argument: `build_season`, `build_all`, `write_index` and `_issued_store` take `now` (the
  wall clock by default) and pass it to `season_forcing`, the live block, `current_season_year` and a stored
  forecast's `produced_utc` / `computed_after_issue`; `update build` passes its own and stamps `status.json` with
  it. With `now` given, these paths read the clock nowhere and are tested on fixtures. `STATION_SEASONS` and
  `FORECAST_SEASONS` still end at the season in progress when `web.build` is imported (lists of seasons), so a
  build tests only their first year. `write_public` files a MIN report by the same rule: one observed 1-14
  September is in the previous season's `_public.json` (before, the new season's).
- Finished seasons: `update fetch` also requests the previous season's ERA5 months while any of them is missing from
  the cache (`fetch_era5` is bounded at the season's June; result `era5_previous`, its months counted with the
  current season's in the run log). `update build` then, after the live season, checks each plot's previous season
  file: while its `mode` is "live" and every ERA5 month September-June is cached, the season is rebuilt once with
  `build_season` in its own step boundary (`season_final:<plot>`) and leaves live mode; otherwise the missing months
  are reported. If the rebuilt forcing is still incomplete (e.g. an ERA5 month with flux gaps, which `update
  fetch` reports and never re-extracts), the file stays live with its cut as a `warning` and is rebuilt again at
  each build until the forcing is complete or a person rebuilds it. The result lists them under
  `finished_seasons` (site, season, `rebuilt`, reason, the build's counts and warnings) and `status.json` carries
  one `info` note per season naming the plots. Only the previous season is checked: older seasons were built from
  the full forcing by `web-build`. Rejected: rebuilding the finished season at every daily build until ERA5
  arrives (engine time for an unchanged result; the live build is right until then) and rebuilding from `update
  fetch` (the build owns `web/data`).
- As-issued forecasts survive the rebuild: `web.build.forecast_issues` loads the stored forecasts first whenever the
  plot-season's store exists, whatever the mode, with one issue per day for such a season; only issues without a
  stored forecast are computed, and those are stored once like a live season's (`computed_after_issue` true, so
  they are not taken for as-issued). Stored forecasts are never rewritten (ADR-037, ADR-039). The completed
  season's file keeps `mode` "station", has no `live` block (the GFS gap check and the live block are the current
  season's only) and its forcing notes say `completed on <date> from the full forcing ... after the live season;
  the N forecasts are those stored when issued`.
Expected on current data: the 2025-26 files at the three plots complete at the first `update build` after ERA5
2026-06 reaches the mirror (about three months after the month's end); until then the build reports them as still
live with the missing month. The run log's counts are unchanged (the rebuild is in the build output and
status.json). `web-build` of a season that was once live now also shows its stored forecasts. Runbook: sections 2,
4 and 6 of `docs/operations.md`.

## ADR-055 Snowpack Agent Lab: a module of this repository, SNOWPACK the incumbent
The owner asked (2026-10-05, "run it as a new module") for the build guide's "Rockies Snowpack Agent Evolution Lab": a
local benchmark in which snowpack-prediction agents predict the observed pit at Bow Summit (BOW), Goat's Eye (GOAT)
and Simpson (SIMP) from the data available at a cut-off, are scored against withheld pits, and are evolved through a
typed genome. Plan: `/mnt/project-files/plans/agent-lab-plan-2026-10-05.md` (owner's project files). Choices:
- A module, not the guide's separate `snowlab` repository: `src/snowagent/lab/` (schemas, ingest, storage,
  services, agents), CLI `snowagent lab ...` in the existing Typer app, Streamlit UI in `lab_app/`. It reuses the
  observed-profile set (`obs.observed`), the QC'd station records (`ingest.fts360.load_station`), the plot
  coordinates and season start (`config/plot_forcing.yaml`, not copied), and later the next-pit test and steering
  scores (ADR-038/039) and the GFS hindcasts.
- SNOWPACK, as the site runs it, enters as the incumbent agent from the start; the guide's "disabled placeholder"
  adapter is not used. Promotion into the daily site still needs the incumbent beaten on held-out seasons
  (CLAUDE.md principle 3).
- Layers made by the lab's rule, analogue or hybrid agents are benchmark entries only, never site output: the site
  keeps publishing SNOWPACK structure (CLAUDE.md principle 1). Nothing in the daily run or `web.build` imports the
  lab.
- Optional `lab` extra (streamlit, plotly, pyarrow, scikit-learn; free PyPI packages). The core package imports none
  of them; lab code imports them when a table is read or written or the UI runs (tested by importing the CLI with
  them blocked).
- Generated data live in `data/lab/` (gitignored) and can be deleted and rebuilt; inputs are only read. The UI runs
  locally (the owner's Mac); no cloud service, telemetry or key.
- Milestones: 1 foundation (this ADR's change), 2 benchmark harness, 3 first competition, 4 evolution, 5 extensions
  (SNOWPACK settings as genes, ML only after the harness works). Each is a PR with tests, changelog and ADR.

## ADR-056 Lab data contracts (new, additive)
The lab's pydantic contracts (`snowagent.lab.schemas`) are new; no existing contract or file changes, and nothing
outside `snowagent.lab` reads them. The owner approved building the module; adaptations of the guide's schemas:
- Units SI with the unit in the field name (CLAUDE.md), converted only in the UI: depths and snow depth in metres
  (`top_depth_m`, `snow_depth_m`), air temperature K, humidity fraction, wind m s-1, precipitation and SWE mm
  (kg m-2); snow temperature deg C, grain size mm and density kg m-3 as in `contracts.Layer`. Times UTC, naive times
  rejected. The genome's "temperature_bias_c" is `temperature_bias_k` (same size).
- Profiles: depth from the surface, 0 at the surface, increasing downward, layers ordered surface to ground. Hard
  errors only for what cannot be meant as written: bottom not below top (zero or negative thickness), negative depth,
  layers out of order, unknown codes in normalized fields. Incomplete history (no HS, gaps, overlaps, unknown grain)
  is a `validation_warnings` entry. The observed record is kept unchanged in `raw` (profile and each layer), and its
  flags, duplicate link and review reasons (ADR-050) are carried, not acted on: the benchmark decides what to use.
- Weather: one record per site, hour and source set. Each variable names the station that supplied it and its QC
  flag; values are as measured at that station (no elevation transfer, no fill). A value that failed QC is null and
  flagged `bad` (the raw file keeps it); `missing` is null with nothing reported. The record's `quality_flag` is
  the worst variable flag. Recipes: the plot's forcing lists (`ta`, `rh`, `psum`, `hs_check`, `swe_check`) in
  order, wind from `config/lab.yaml` (Bow Summit station; Lookout for Goat's Eye; Simpson Upper). Radiation and
  pressure are not measured at the plots and stay null. Reanalysis and forecast weather come in milestone 2 as
  other source sets (`kind`, `issued_at`).
- Availability: no input records when a pit or value became available, so `source_recorded_at` is null and
  `availability_assumption` is `observed_at` (the guide's prototyping rule, shown as a warning). The pit
  availability delay is a milestone-2 assumption.
- Prediction contract: quantiles p10 <= p50 <= p90, non-negative depths, bottom below top at every quantile,
  probabilities and confidence in [0, 1], layers ordered by p50 top depth, explicit `insufficient_data` with a
  reason. Every prediction carries the decision-support label.
- Visible/hidden separation by type: `VisibleBenchmarkCase` has no field for a target profile or hidden truth
  (unknown fields rejected) and refuses any record not available at as-of (weather by availability, forecasts by
  issue time, profiles and observations by observation and availability time); `HiddenTruth` is evaluator-only.
- Genome: typed and bounded genes (`gene_bounds` is the allow-list), per-site genes for all three sites, ensemble
  weights summing to 1, non-zero exactly for the enabled modules.
- Run manifest: run_id, kind, status, config hash (lab config with plot coordinates), data hash (over input file
  hashes), software version, git commit, SNOWPACK version when used, seed, frozen scoring weights (required for
  scored runs), profile_ids used, inputs with sha256. Stored write-once in a SQLite registry (`run_manifest` table,
  stdlib `sqlite3`) and as JSON beside the data.
- Season key `YYYY-YYYY` from the project's 15 Sep season start (`config/plot_forcing.yaml`), not the guide's
  1 Oct, at 00 UTC like the site's season windows. Split seasons are left empty for the owner to choose; a season in
  two splits is a configuration error.

## ADR-057 Lab: layers of concern from grain class (one reviewable table) and observer tags
The guide scores critical layers (surface hoar, facets, depth hoar, melt-freeze or rain crusts, human-marked layers)
and asks for one controlled mapping of grain codes to broad classes. The pits carry no "layer of concern" mark
(1,577 layers have free-text comments, not read). Choices (`lab.ingest.mapping`):
- One table, IACS 2009 code -> class: SH* surface hoar; FC, FCso, FCsf, FCxr facets (FCxr kept with facets, as the
  project's `PERSISTENT` set does); DH* depth hoar; MFcr, IFrc, IFsc, IF, IFil crust. Everything else is "other"
  (IFic ice columns and IFbi basal ice included), no grain form is "unknown". The primary form decides; the
  secondary only when no primary form was recorded (a transcriber's uncertain primary), marked `:secondary`.
- A layer is of concern when its class is one of the four, or when the observer gave it a name or date tag
  ("Nov crust", "Jan 24"): observers tag the layers they track. Each layer stores its class and the basis
  (`grain_class:<class>:<form>`, `observer_tag:<tag>`), so a later owner mark is another basis, not a rewrite.
- On the observed set of 2026-10-04 this marks 3,053 of the 4,703 placed layers at the three plots (facets 2,122,
  depth hoar 412, crust 336, surface hoar 147; Rockies snowpacks are faceted). Whether rounding facets (FCxr) and a
  secondary facet form on rounds should count is a question for the owner; the table is the one place to change.
- Mapping lab layers to the classes says nothing about instability; it is a structure label for scoring.

## ADR-058 The evolving forecast agent is the primary purpose (owner, 2026-10-05)
Ben, in the project thread: "this will be the primary purpose of this tool going forward is evolving this agent to
best ... accurately predict snowpack structure" and "redirect all work moving forward to this objective". Choices:
- The Snowpack Agent Lab (ADR-055..057) is the product's centre. SNOWPACK plot runs stay in daily use as the incumbent
  agent and the site's simulation; the daily update keeps running because it supplies the cases (pits, station
  weather, archived GFS runs) and the prospective 2026-27 season.
- An evolved agent reaches site output only through the existing gate: it beats the incumbent on held-out seasons
  (principle 3) and passes physical checks (principle 1). Until then the site shows SNOWPACK and labels the lab as
  research.
- Work is ranked by how much it helps evolve and verify the agent: lab milestones (benchmark cases and leakage checks;
  agents and scoring; evolution; SNOWPACK settings as genes) first, plus what keeps the case data flowing (CI, the
  season lifecycle, pit availability times). Terrain-domain work (rolling domain checkpoints, domain uncertainty,
  daily terrain forecasts, terrain realism) is parked unless it feeds the agent.
- CLAUDE.md's product goal and the site's opening section say so.


## ADR-059 Lab benchmark cases: one anonymous case per pit, split modes, assumed availability (2026-10-05)
Milestone 2 of the lab (ADR-055) builds the cases an agent is evaluated on (`snowagent.lab.benchmark`,
`snowagent lab build-cases`, protocol in `docs/lab/benchmark_protocol.md`). The guide's case design is adapted
twice by the owner. Ben, 2026-10-05 03:19 UTC: "why dont you evolve the agents on all season, and pits? ... One
training round should be taking the historical weather forecasts and weather actuals before every observed pit for
all seasons." Ben, 03:22 UTC: "we need to ensure agents just dont memorize these snowpacks." Choices:
- **Case types.** `forecast_h72` (the training case): as_of = pit time - 72 h; visible are the season's measured
  weather up to as_of, earlier pits available by then and the latest archived GFS run available at as_of (issued at
  most 24 h before). `next_pit`: as_of = availability of the previous usable pit with layers at the plot in the same
  season (the anchor); the weather from as_of to the pit is the measured record given as a forecast issued at as_of
  (`perfect_forecast` hours), so the case isolates the snowpack step from forecast error. One case per usable pit and
  type, at all three plots.
- **No archived forecast** (GFS archive: 2021-22 onward, and none without the plot's point): measured weather stands
  in, labelled `forecast_source: measured_standin` in the visible header and the manifest, with snow depth and SWE
  withheld from the stand-in hours (they would give the answer away). A stand-in needs measured temperature and
  precipitation for at least half of its hours, else the pit is excluded (`standin_weather_coverage_below_min`).
  Builds report archived vs stand-in counts per plot and season. `next_pit` cases are always stand-ins.
- **Availability** (the guide's rule, record visible only if available ≤ as_of). Nothing records when a pit or a
  value was published, so the builder stamps assumed delays and marks them `assumed_delay`: pits and their tests
  observed + 24 h (**provisional**, the owner to confirm), station hours + 1 h, ERA5-filled values + 120 h (the 5-day
  latency of ADR-043; younger ERA5 values are withheld, not shown), GFS runs issue + 5 h. The rules are in
  `config/lab.yaml` (`benchmark.availability`) and written into every manifest.
- **GFS tail gap.** The archived runs are 00 UTC with leads to 72 h, so with as_of = pit - 72 h the latest available
  run usually ends before the pit (real data: all 72 archived cases, 7-22 h, median 19 h). Kept as specified, the gap
  is a case warning; the owner may prefer "the latest run whose leads reach the pit" (open question).
- **Split modes** (`splits.mode`). `all` (default, the owner's 03:19 message): seasons 2015-16 to 2025-26 are all
  training, nothing is sealed, no provisional-split warning. `split`: the guide's development / validation /
  sealed-test seasons (still provisional; overlap is a configuration error). `loso`: one named season
  (`--holdout` or `loso_holdout`) is the holdout split; training cases never see its pits. Packages live under
  `benchmark/<case set>/<split>/<case_id>`, case set `all`, `split` or `loso_<season>`. Pits before 2015-16 are
  not in `all_seasons`, so never targets, but they are visible history to later cases.
- **Exclusions**, each reported with its reason: duplicates (`duplicate_of`), the owner's review list when the
  ADR-050 switch is on (read from `config/observations.yaml`, true), pits with neither layers nor snow depth, seasons
  the mode does not use, `next_pit` without an earlier pit in the season, stand-ins without weather. A pit with snow
  depth but no layers is a depth-only target. The same duplicates and flagged pits are never shown as history either.
- **Anonymous visible package** (03:22 message). The visible files carry no profile, layer, observation or observer
  id, no dated case id (a random 16-hex `case_key` instead), no pit file name, free text, observer layer tags
  ("Nov crust") or season label. Times are hours relative to as_of plus the UTC day of year, never a year; pits are
  `pit_01`.. with a season offset (0 = the case's season). The real ids (`case_id` = site, pit time, type;
  `pit_keys`; `target_profile_id`; per-case `season`) stay in the manifest and `hidden/`. A leakage check scans the
  visible files for forbidden fields, datetime columns, date-like strings and known ids.
- **Leakage checks** run on every case before it is moved into place (a failed check fails the build) and again
  with `snowagent lab check-leakage`: manifest valid, file hashes, header matches manifest, every visible record
  available at as_of, target and its copies not visible, no pit observed after as_of, forecasts issued before as_of,
  anonymity, held-out season not visible, visible case validates. Tests plant a future weather row and the target
  pit and expect the build to fail.
- **Sealed truth.** The agent loader (`load_visible_case`) reads `visible/` only and returns a
  `VisibleBenchmarkCase`. The hidden truth of a sealed-test case is read only with `--unseal` and the typed phrase
  `UNSEAL <case_id>`; the Benchmark Cases page shows truth for training and development cases only.
- **Measured weather** = the plot stations, with ERA5 (the plot's cell, as the baseline runs use) filling hours and
  variables the stations lack, flagged `filled` with source `era5_cell_<elev>m` (`weather.era5_backfill`, on; no
  silent filling, principle 5). Radiation and pressure come only from ERA5.
- **Contract changes** (additive, within the lab, ADR-056): `CaseManifest` gains the case key and set, split mode,
  holdout season, target scope and copies, anchor, forecast source and runs, stand-in description, availability
  rules, pit keys, visible profile ids, visible and excluded counts, build run id and hashes;
  `VisibleBenchmarkCase` becomes relative-time and anonymous (`VisibleWeatherHour`, `VisiblePit`, `VisibleLayer`,
  `VisibleObservation`, `VisibleForecastRun`); `Split` gains `training` and `holdout`; `AvailabilityAssumption`
  gains `assumed_delay` and `perfect_forecast_convention`. Nothing outside the lab reads them.

## ADR-060 Forecast cases start when the archived run reaching the pit is available (fixes the GFS tail gap)
Milestone 2 (ADR-059) set a `forecast_h72` case's as_of to pit - 72 h and gave it the latest archived GFS run
available then. The archive holds 00 UTC runs with leads to 72 h, so that run ended 7-22 h before the pit on every
archived case, and the agents had no forecast for the last hours. The owner asked (milestone 3 brief, 2026-10-05) for
"as_of = availability time of the latest archived run whose forecast leads reach the pit time". Choices:
- New default `forecast_h72.as_of_rule: run_reaches_valid`: among the runs available before the pit (issue + 5 h <
  pit), issued at most `search_window_h` (240 h) before it, carrying the plot's point, whose leads reach the pit
  (issue + max lead >= pit), the case uses one run and as_of = its availability time (issue + `gfs_latency_h`).
  Visible weather, pits and ERA5 latency follow the new as_of as before; the forecast now covers the whole horizon.
- Which run: `run_choice: longest_lead` (default) takes the earliest such run, i.e. the longest lead to the pit that
  still reaches it, which keeps the case closest to a 72 h forecast. With 72 h leads that is a lead of 48-72 h and a
  horizon (as_of to pit) of 43-67 h, not the 72-96 h the brief expected: no archived run issued more than 72 h
  before a pit reaches it. `run_choice: latest` (the literal "latest run", lead under 24 h) is available; the owner
  is asked which was meant.
- Pits with no reaching run (seasons before the archive, a missing run or point) keep as_of = pit - 72 h and the
  labelled measured stand-in. `as_of_rule: fixed_horizon` restores milestone 2 exactly (tested).
- Builder version 3 (manifests record it); the case type keeps its name `forecast_h72`. Tests: the fixture adds a
  run that reaches the target pit beside one that ends early; the reaching run is chosen, `latest` and
  `fixed_horizon` give the other runs, and the stand-in keeps 72 h.

## ADR-061 Agent genome: a family and its allow-listed genes, with block crossover
The owner (2026-10-05): "each agent needs a 'genome'" and "we need to ensure agents just dont memorize these
snowpacks"; milestone 4 will rank every agent on every case, keep the top two and mutate and cross them. Milestone 1's
genome (one monolithic set of modules and ensemble weights, ADR-056) is replaced, inside the lab only (nothing else
read it). Choices (`lab.schemas.genome`, `lab.genome`):
- A genome is `family` (persistence, weather_rule, analogue, snowpack, hybrid) plus `genes`, a flat map of scalar
  values, with an optional display `label`, `origin` (default, file, mutation, crossover) and up to two `parents`
  (genome hashes, lineage). Nothing else: no profile, layer, date, pit or case field exists.
- The allow-list lives in `config/lab.yaml` `genome` (part of the config hash): gene blocks (forcing, new_snow,
  settlement, crust, facets, surface_hoar, rule_pit, pit, analogue, engine_output, blend, uncertainty), each gene
  with kind (float, int, choice), range or choices, default, unit and meaning, and per family the blocks it carries
  (persistence 20 genes, weather_rule 31, analogue 13, snowpack 5, hybrid 20). Validation rejects unknown, missing,
  out-of-range or mistyped genes; a hybrid needs one blend weight above 0. Size guard: at most `max_genes` (64)
  genes and `max_bytes` (4096) of JSON, genes scalar only, label 1-64 characters of [A-Za-z0-9_.:+-].
- The SNOWPACK family carries only output-representation and uncertainty genes; SNOWPACK settings as genes are
  milestone 5. It runs the project's adopted settings (precipitation factors ADR-024/038, pit restart ADR-039).
- Genome hash = sha256 of schema version, family and genes (canonical JSON, floats to 12 significant digits);
  label and lineage are not identity. Agent id = `<family>-<first 10 hex>`.
- `mutate(genome, strength, rng)`: each gene changes with probability `strength` (at least one does); numbers take
  a normal step of sd strength x half the range, reflected at the bounds and clipped (integers rounded); choices
  switch to another choice. `crossover(a, b, rng)`: within a family each block comes whole from a or b (p = 1/2).
  Across families the simplest rule: the child keeps a's family (the better-ranked parent by convention) and takes
  from b only blocks both families carry (e.g. hybrid x weather_rule: forcing, new_snow, uncertainty), each with
  p = 1/2; with none shared it equals a. Both accept a `numpy.random.Generator` or an integer seed, are
  deterministic for it, and validate the child (tested over many seeds and strengths).

## ADR-062 Lab agents: five families, visible case only, one prediction envelope
Milestone 3 brief (2026-10-05): baseline agents of the five genome families (ADR-061), each predicting from a
`VisibleBenchmarkCase` and its genome only, into the existing `SnowpackPrediction`. Choices (`lab.agents`):
- **Envelope.** Agents never see a date or case id, so a prediction carries the case key and times on a fixed
  anonymous epoch (2000-01-01 UTC + horizon); the harness (`stamp_prediction`) checks the key and sets the case id
  and real as-of/valid times before anything is stored or scored. Depth quantiles from the uncertainty genes (p50 x
  (1 -/+ `depth_spread_frac`) -/+ floor), layer boundaries +/- `boundary_spread_m`, presence probability per layer;
  `insufficient_data` with a reason where an agent cannot answer. `model_metadata` holds family, genome hash, label
  and agent diagnostics (never a profile id).
- **Persistence**: the latest visible pit of the season carried to the valid time: measured depth change since the
  pit (sensor, `depth_change_weight`), `pit_trust` between the carried and the measured depth, a measured rise as a
  new DF layer, a fall as compression; then forecast (or stand-in) snowfall as storm layers, settlement and
  degree-day melt; layer presence halves every `pit_age_half_life_days`. No pit: depth only.
- **Weather rule**: a column built from the visible weather in 6 h steps from the start of the visible record
  (snowfall by the rain-snow genes and new-snow density, rain, degree-day melt and refreeze crusts, settlement under
  load, PP -> DF -> RG ageing, near-surface facets under a temperature-gradient proxy, depth hoar, surface hoar on
  clear calm humid nights, buried when snow falls), nudged toward the latest pit's depth (`pit_depth_nudge`).
- **Analogue**: the k nearest past cases by standardised weighted weather and depth features (no date, day of year
  or id features); depth from the neighbours' depth change (or depth), structure from the nearest neighbour's pit
  scaled to that depth. Its `AnalogueLibrary` is built by the harness, anonymous (no season, date or id), and for
  each case holds only cases of OTHER seasons (ADR-065) and only library splits (training; development in mode
  split), never holdout, validation or sealed pits. Tested: the library of the one-season fixture is empty for its
  own cases, so the agent says "no analogue case from another season".
- **SNOWPACK** (incumbent, ADR-063) and **Hybrid**: SNOWPACK depth and structure blended (`snowpack_weight`,
  `persistence_weight`, `rule_weight`) with the carried pit and the rule column; pit layers of concern absent from
  the engine structure within `boundary_match_m` are inserted (p = `pit_trust` x confidence) and near-surface rule
  layers of concern too (p = rule share x confidence). Without the engine the hybrid predicts from the other members
  and says so in its limits.
- An agent that cannot run at all (no SNOWPACK binary) raises `AgentUnavailable`: skipped and reported, not scored
  as a miss. `make_agent(genome, library, backend)` builds an agent from any valid genome (mutated ones included,
  tested). The rule defaults are hand-set, not fitted: tuning them is milestone 4's job, on the training seasons.

## ADR-063 SNOWPACK incumbent: the engine from the visible package; site runs reused only if they qualify
The brief asked to reuse the existing per-plot season outputs where only information available at as-of was used,
else run the engine from the visible package. Checked (`lab.competition.incumbent.site_run_check`): the site's
season runs (`web/data/<plot>/<season>.json`, `<season>_forecasts.json`) are station-mode runs, but every one takes
wind, direction and radiation (and fills) from ERA5 up to the profile time (`forcing_sources`), and the lab treats
ERA5 hours as available 120 h after their hour (ADR-059); their pit updates are applied at the first 00 UTC after a
pit, before the lab's 24 h pit availability. So no site profile qualifies today and the agent runs SNOWPACK itself;
the check stays (and is tested on a synthetic run without reanalysis forcing) so a qualifying run is reused
automatically, recorded per case with its refusal reasons. The engine run (`VisiblePackageEngine`):
- Forcing = the case's visible weather only: measured hours from the season start (15 Sep, snow-free) to as-of,
  then the forecast (archived GFS run, raw as the site's forecasts use it, at the GFS surface height lapsed to the
  plot) or the measured stand-in to the valid time, on an anonymous reference calendar (2001-09-15 onward with the
  case's day of year; the engine never sees the real year). Adopted settings: the site's engine template, the plot's
  precipitation factor on measured hours (ADR-024/038; Bow 1.15, Goat's Eye 0.9, Simpson 1.15), temperature lapsed
  from ERA5-cell and GFS heights to the plot. Gaps the engine cannot take are filled and counted in the prediction's
  metadata (interpolation up to 6 h then carry, clear-sky shortwave x the case's mean clearness, Brutsaert-type
  longwave, no precipitation).
- Pit restart (ADR-039 `reinit_mass`): at the first 00 UTC after each pit of the season visible at as-of, the
  layering is re-initialised from that pit holding the depth-updated mass (`learn.steer`); the run then continues
  to the valid time, where `PROF_START` makes the engine write the profile (lag recorded, |lag| < 15 min).
- Engine elements of one grain within `hardness_merge_tol` merge into one layer (as the site draws them).
- The binary is found as everywhere else (`SNOWPACK_BIN`, PATH, `/opt/snowpack`); without it the agent is
  skipped. A per-case cache lets the hybrid reuse the SNOWPACK agent's profile. Fake-engine backends test both.

## ADR-064 Scoring: five components, frozen weights, truth only for the scoring splits
Choices (`lab.competition.scoring`, `lab.competition.truth`; details in `docs/lab/agents_and_scoring.md`):
- Per case, each in [0, 1]: `snow_depth` = 0.75 exp(-|error| / 0.15 m) + 0.25 [observed in p10..p90];
  `layer_structure` = 0.5 ordered-match F1 (longest order-preserving pairing of same major grain class within 0.15
  relative depth) + 0.3 grain agreement + 0.2 hardness agreement at 20 relative depths; `critical_layers` = soft CSI
  over layers of concern (presence probabilities as hits and false alarms; no observed concern -> 1 / (1 + false
  alarm weight)); `uncertainty` = 0.5 (1 - Brier of the four class-present events) + 0.5 exp(-interval score /
  0.5 m) (alpha 0.2). Structure is compared on relative depth so a depth error is counted once, in `snow_depth`.
- Case composite = weighted mean of the components a target can verify (depth-only pits: depth and the interval
  part of uncertainty), weights from `config/lab.yaml` renormalised. Leaderboard composite = (1 - w_rob) x mean case
  composite + w_rob x robustness, robustness = (1 - failure rate) x min(1, P10 / mean of the case composites).
  `insufficient_data` and agent errors score 0 on every component and count as failures; skipped cases are not
  scored (counted).
- Truth gate: a competition reads the withheld pit only for the scoring splits of the case set's split mode (all:
  training; loso: training and holdout; split: development and validation), never a sealed-test case (refused
  before any file is opened; tested with a spy). The case selector never selects unscored cases.

## ADR-065 Competition runner and the held-out gap
`snowagent lab compete` (`lab.competition.runner`): every agent predicts every selected scorable case (filters case
set, split, plot, case type, forecast source, case ids, limit); per case one process (parallel `--workers`), agents
in genome order sharing one engine profile; seed per case and agent = sha256(run seed, case key, genome hash).
Outputs under `outputs/competitions/<run_id>/`: `run.json` (plan: case ids, case-set hash, genome hashes, seed,
weights, scoring and runner versions, engine mode, config hash; a resume with another plan is refused), `genomes/`,
`library.json` (harness side, with seasons), `cases/<case_id>.json` (stamped predictions, statuses, runtimes, scores,
engine provenance; written atomically, so an interrupted run resumes case by case), `scores.parquet`,
`leaderboard.json` (overall and by forecast source, plot, case type). The run manifest (kind `competition`, status
partial when an agent errored) gains two lab-schema fields, `genome_hashes` and `case_set_hash`, and lists the
profile ids used (visible pits and scored targets). Anti-memorisation hook: `heldout_gap(scores, season)` gives per
agent the composite on the other seasons, on the named season and their difference (`--heldout-season`); the
evolution loop will compare it with a leave-one-season-out case set, where the held-out season's truth is scored
but never in the analogue library.

## ADR-066 Local training loop: rounds, survivors, unique children, cache, lineage
Owner (2026-10-05): "I want to be able to run the 'training' locally, and have options to pick the number of times
we run a competition and mutate agents. One training round should be taking the historical weather forecasts and
weather actuals before every observed pit for all seasons. The two top agents then get mutated to create a new set
of agents we can have compete against each other." Milestone 4 brief: deterministic, resumable, each round committed
atomically, an unchanged genome never re-run. Choices (`lab.training`, `snowagent lab train`, docs/lab/training.md):
- **Rounds.** Round 1 scores the initial population as given (default the five family defaults; `--initial` takes
  genome files or family names) on every training case of the case set (split mode `all` by default: every season;
  `--plots`, `--case-types` filter). The plan's milestone-4 text (quick screen, full development, validation gate,
  niche elite archive) is superseded by the owner's design and not built.
- **Selection.** Rank by the leaderboard composite (frozen weights, ADR-064; the loop never changes them and refuses
  a resume under other weights), unrounded; ties by the mean case composite, then fewer failures, then the genome
  hash. An agent with nothing scored (skipped: no engine) ranks last and never survives.
- **Next population** (rounds 2..N): the top `--survivors` (default 2) unchanged, then `population - survivors`
  children: `round(children x --crossover-share)` (default 0.25) crossovers of survivor pairs, alternating the parent
  order (a x b, b x a: the child keeps the first parent's family, ADR-061), the rest mutations dealt to the
  survivors in rank order (`--mutation-strength`, default 0.2). Every child must be new to the run (its genome hash
  not evaluated in any earlier round or drawn this round): a duplicate is re-drawn up to `max_redraws` (100) times,
  and a crossover that keeps returning a parent (families sharing no differing block) is mutated after 10 draws and
  recorded as `crossover+mutation`. The random stream of round r is `SeedSequence([seed, r])`, so a population depends
  only on the seed, the round and the previous ranking.
- **Storage and commit.** `outputs/training/<run_id>/`: `run.json` (plan: options, case ids and case-set hash,
  initial genomes, monitor season, engine, config hash, weights), `rounds/rNN/` (population with lineage,
  leaderboard, scores, round summary, manifest) written to a temporary directory and renamed into place, then
  recorded in the run registry as kind `evolution`, run id `<run_id>-rNN` (a resume records a committed round the
  registry lacks), and a final `<run_id>` manifest with `summary.json`. A resume (`--resume`) uses the stored plan
  unchanged and refuses rebuilt cases; reusing a run id with another plan is refused.
- **Cache** (`outputs/cache/`). Predictions and scores per (genome hash, case hash, context hash): case hash = sha256
  of the case manifest (which holds the visible and hidden file hashes); context = code hash (every `snowagent`
  module except the loop, UI, CLI and services), lab config hash, scoring and runner versions, weights, run seed, and
  per family the engine identity (SNOWPACK version, engine settings files) or the analogue library hash. Engine
  profiles per engine-input hash (everything the engine run reads from a visible case: site, day of year, horizon,
  measured and forecast hours, forecast runs, the season's pits without their anonymous keys; plus binary version,
  settings files and code hash): the profile depends on no genome, so after round 1 SNOWPACK and hybrid agents cost
  milliseconds, and the same pit in a leave-one-season-out case set hits too. Deterministic engine failures are
  cached; a missing binary is not. Workers write each finished pair at once, so a killed round resumes pair by pair.
  The seed is part of the context although no agent uses it today (the agent contract allows it).
- **Site-run reuse is off in training** (ADR-063: no site run qualifies today), so the cache never depends on files
  outside the case and the engine identity.
- **Estimate** before the start: per-case timings (agent time per family without the engine, one engine run per case,
  the case load), from the latest competition run until training has measured its own (`outputs/cache/timings.json`,
  running means); round 1 exactly from the cache state, later rounds as a range over the cheapest and dearest
  family. A warning is printed when SNOWPACK-family work (engine runs plus SNOWPACK and hybrid agents) is more than
  half of the estimated cost.
- **Lineage.** Each genome's birth record (operator, parents, genes changed against the first parent, genes taken
  from the second, genes changed against the family default, mutation strength, round, run) is stored in the
  round's population; `snowagent lab lineage <hash | prefix | agent id | label>` prints the ancestry back to the
  initial genomes. The genome contract (ADR-061) is unchanged: `origin` and `parents` were already there.
- **Config.** A `training` section in `config/lab.yaml` holds the option defaults. It is excluded from the config
  hash (it chooses how a run searches, not what a case, agent or score is; the run's plan records the options), so
  the milestone-3 runs keep their hash.

## ADR-067 Anti-memorisation monitor in the training loop: a warning signal, not proof
Owner (2026-10-05): "we need to ensure agents just dont memorize these snowpacks". Every round the loop computes the
train-vs-held-out composite gap of the top two agents (`runner.heldout_gap`, ADR-065) on a monitor season and logs
it; the round's gap is their mean; it "widens" when it exceeds the previous round's gap by more than
`gap_tolerance` (0), and is flagged after `gap_flag_rounds` (K = 3) widening rounds in a row (log line `FLAG`,
round summary, run manifest warning, UI marker). Monitor season: `--monitor-season`, else `training.monitor_season`,
else the most recent completed season (its 15 Sep end has passed) whose cases cover every plot that has cases in the
selection, falling back to the most recent completed season (2025-2026 on the data of 2026-10-05: BOW 11, GOAT 9,
SIMP 3 pits). In split mode `all` the monitor season is ALSO training data: selection has already seen it, so a
small or stable gap proves nothing and only a widening gap is informative. The CLI, the log, the round records and
the Training page say so; the proof is the promotion check (ADR-068). In a check-loso fold the monitor is chosen
among that fold's training seasons, never the held-out one.

## ADR-068 Promotion check: leave-one-season-out re-training and its pass rule
CLAUDE.md principle 3 ("promoted only if it beats the incumbent on held-out seasons (leave-one-season-out)"). A genome
from a mode-`all` run has seen every season, so the check (`snowagent lab check-loso --genome <file | run/round/rank>`,
`lab.training.loso`) tests the procedure that produced it:
- For every season S of the run's training cases: build `loso_S` if missing or built by another builder version
  (in parallel, `--workers`); re-run the whole training with the same options and seed (a run/round/rank reference
  re-uses that run's stored options) on the training split of `loso_S` only; then score the fold's best agent and
  the SNOWPACK incumbent (the default `snowpack` genome) on S's holdout cases, the same cases for both. S's truth is
  read only after the fold's training finished (cases selected by split; the analogue library holds training cases
  only; tested with a spy on the truth loader). The checked genome itself is scored there too, labelled in-sample.
- **Rule: PASS** when the evolved agents' pooled held-out composite (leaderboard composite over all held-out cases,
  each predicted by its own fold's winner) is higher than the incumbent's on the same cases, AND the evolved agent
  loses on at most floor(n/2) of the n seasons with held-out cases (a loss: fold winner's composite below the
  incumbent's by more than 1e-4; closer is a tie). Otherwise FAIL. A fold whose winner is the incumbent itself is a
  tie. Only a PASS lets an evolved agent be considered for site output, and then still with the physical checks of
  principle 1; a FAIL keeps it a research entry.
- Folds are ordinary training runs `<check_id>-<season>` (resumable); finished folds (`folds/<season>.json`) are kept
  on resume; the result goes to `result.json` and the run registry (kind `evolution`). An estimate (case-set builds,
  then per fold: round 1 from the engine-cache state of the same cases in the `all` set, later rounds as a range,
  the held-out scoring) is printed first.

## ADR-069 Training page: training runs as a detached process
The Streamlit **Training** page has the CLI's options (rounds, population, survivors, mutation strength, crossover
share, seed, plots, case types, workers, engine, initial families) and starts `python -m snowagent.cli lab train`
with `start_new_session=True` and its output in `<run>/stdout.log`: never inside the Streamlit process, so closing
the app does not stop a run and a run cannot block the UI. The page reads `status.json` (state, round, cases done;
a "running" state whose process is gone shows as interrupted), the committed rounds (live leaderboard per round, best
composite per round, the gap with its flags and the warning-signal note of ADR-067), the lineage of the current best
agent and, when present, the promotion checks (per-season table, pooled result, PASS/FAIL with the rule). A Stop
button writes a `stop` file; the loop stops at its next case and `--resume` continues. Research and
decision-support label on the page as everywhere in the lab.

## ADR-070 SNOWPACK physics genes: verified keys, forcing genes, ranges, genome schema 3
Milestone 5 lets evolution change the simulated snowpack, not only how its output is read. The SNOWPACK family and
the hybrid's engine member get a gene block `snowpack_physics` (`config/lab.yaml`, units, ranges and a source line per
gene; `lab.agents.physics`). Two kinds of gene:
- **Engine keys** written into the run's `io.ini`. The map gene -> (section, key) in `lab.agents.physics.INI_KEYS` is
  the allow-list: a physics gene that maps to nothing, or an ini override outside the map, is refused (`PhysicsError`;
  tested), and every gene value is range- or choice-checked by the genome contract. Verified in the installed source
  (SNOWPACK 20261002.b324cbd, `/opt/snowpack-src/snowpack-model/Source/snowpack/snowpack`), and each one run on a real
  case (BOW_20180301T0700Z_NP) where it changed the profile; an invalid value (`HN_DENSITY_PARAMETERIZATION =
  NOT_A_MODEL`) makes the engine exit 1, so the key is read, not ignored:

  | gene | key | section | read in | engine default | range |
  |---|---|---|---|---|---|
  | sp_hn_density | HN_DENSITY | SnowpackAdvanced | Snowpack.cc:111, Laws_sn.cc:1275 | PARAMETERIZED (template too) | PARAMETERIZED, FIXED |
  | sp_hn_density_parameterization | HN_DENSITY_PARAMETERIZATION | SnowpackAdvanced | Snowpack.cc:114 | LEHNING_NEW | LEHNING_NEW, LEHNING_OLD, JORDY, BELLAIRE, ZWART, PAHAUT, NIED |
  | sp_hn_density_fixed_kg_m3 | HN_DENSITY_FIXEDVALUE | SnowpackAdvanced | Snowpack.cc:115 | 100 | 50-250 kg m-3 |
  | sp_viscosity_model | VISCOSITY_MODEL | SnowpackAdvanced | Snowpack.cc:208 | DEFAULT | DEFAULT, KOJIMA |
  | sp_roughness_length_m | ROUGHNESS_LENGTH | Snowpack | Meteo.cc:43 | template 0.002 | 0.0005-0.01 m |
  | sp_hoar_thresh_ta_c | HOAR_THRESH_TA | SnowpackAdvanced | VapourTransport.cc:116 | 1.2 | -2 to 3 degC |
  | sp_hoar_thresh_rh | HOAR_THRESH_RH | SnowpackAdvanced | VapourTransport.cc:101 | 0.97 | 0.85-1.0 |
  | sp_hoar_thresh_vw_ms | HOAR_THRESH_VW | SnowpackAdvanced | VapourTransport.cc:109 | 3.5 | 1-6 m s-1 |
  | sp_hoar_density_buried_kg_m3 | HOAR_DENSITY_BURIED | SnowpackAdvanced | Snowpack.cc:292 | 125 | 80-250 kg m-3 |
  | sp_hoar_min_size_buried_mm | HOAR_MIN_SIZE_BURIED | SnowpackAdvanced | Snowpack.cc:302 | 2 | 0.5-5 mm |

- **Forcing genes**, because the engine key that sounds right is not the one that acts in this setup:
  `sp_precip_mult_bow|goat|simp` (0.7-1.5) multiply the plot's adopted gauge factor (ADR-024/038) on measured hours,
  not GFS hours; `sp_rain_snow_mid_c` (-0.5 to 3 degC, default 1.2) and `sp_rain_snow_width_k` (0.5-4 K, default 2)
  set the PSUM_PH ramp the forcing builder supplies (all snow below mid - width/2, all rain above mid + width/2;
  the defaults give the builder's 0.2/2.2 degC); `sp_wind_mult` (0.5-1.5) scales measured wind speed.

Differences from the task's list, recorded per CLAUDE.md:
- **THRESH_RAIN** (DataClasses.cc:3551) is only the fallback when the forcing has no PSUM_PH; ours always has it, so
  the rain-snow threshold is the forcing ramp above.
- **WIND_SCALING_FACTOR** (DataClasses.cc:3552) scales only the drift wind `vw_drift`; erosion is off in the template,
  so it has no effect. Measured-wind scaling is the forcing gene `sp_wind_mult`.
- **Snow thermal conductivity has no key** in this version: conductivity follows from the microstructure (Laws_sn);
  `SOIL_THERMAL_CONDUCTIVITY` is for soil layers and `SNP_SOIL = false`. No gene.
- **Settlement** is `VISCOSITY_MODEL`: `CALIBRATION` is excluded (the source calls its fudge function a "playground",
  Laws_sn.cc:1471; on the real case it gave a mean density of 769 kg m-3 against 248 for DEFAULT); KOJIMA kept
  (455 kg m-3 on that case: a large but physical change that the scoring can judge).
- **METAMORPHISM_MODEL = NIED** crashes the engine at start (std::bad_alloc in SnowStation::initialize, exit 1), so
  there is no metamorphism gene.
- New-snow density: `HN_DENSITY = EVENT` (Antarctic, event-driven) and `MEASURED` (needs a density input we do not
  have) and the parameterisation VANKAMPENHOUT (Antarctic firn, Laws_sn.cc:1253) are excluded.

Normalisation: a gene at its default writes nothing, so the default genome renders the incumbent's `io.ini` and
forcing byte for byte (`INCUMBENT_INI` lists the template or engine default of each key; the gene defaults are tested
equal to it), and it was checked on four real cases that new code with default genes gives exactly the M3/M4 engine
profiles. Physics is per plot (a Bow run ignores the Goat precipitation gene) and only active genes count
(`HN_DENSITY_FIXEDVALUE` only with FIXED, the parameterisation only with PARAMETERIZED). The normalised physics has a
`key` (`default` for the incumbent); results carry it (`model_metadata.physics_key`, the engine profile's
`physics_key`, a config hash over the rendered ini) and the engine cache is keyed by it, so output-only mutants still
reuse profiles and a new physics key always runs the engine.

Genome schema `lab-genome-3` (the hash covers the schema, so every genome hash changes). A `lab-genome-2` genome
(milestone 4) still validates against the blocks it had (`GenomeSpec.for_version`); `load_genome` upgrades it by
adding the physics block at its defaults (origin `file`, parent = the old hash), which predicts exactly as before.
The upgraded M4 winner (`snowpack-793c87b12d`) becomes `snowpack-63e51c08aa`, with the old hash as its parent, and
scores exactly as in M4 (0.5198 on the 340 cases).

## ADR-071 Shared restart segments within a plot and season, keyed by every input
A physics child needs a fresh engine run on every case, about 13 s each, and the cases of one plot and season repeat
the same early segments (snow-free start to the first pit update, then pit to pit). `VisiblePackageEngine` with a
`SegmentStore` (`lab.agents.segments`) stores each non-final segment's restart state (`.sno` bytes and modelled depth)
under a key hashing: the engine version, a store context (hash of the prediction code), the terrain unit, the
rendered `io.ini` (physics included), the exact SMET text of the segment's forcing slice, its end time, and its
start state (snow-free at a named time, or the previous key plus the full content of the pit used for the restart,
without its anonymous profile id). The last segment, which writes the profile, is never shared.

Leakage argument (owner: agents must not memorise the snowpacks): a case can only find a state whose key its own
visible forcing and its own visible pits reproduce exactly, so a stored state never contains data the case could not
see, and pit restarts only use pits visible to that case. Any visible difference (an hour withheld by availability,
an ERA5 hour younger than its latency, gap fills that depend on the case's whole visible series, a pit one case
cannot see) changes the key from that segment on. Tests (`tests/unit/test_lab_segments.py`, an engine replaced by a
hash chain): reuse gives exactly the profile of running every segment; every loaded state's provenance (its chain of
pit hashes and SMET hashes) is a subset of the case's visible pits and equal to its own SMET chain; a planted
temperature change before the first update shares nothing, between the first and second update shares exactly the
first segment; a case blind to a pit never loads a state restarted from it; a torn entry (content hash mismatch) is
recomputed. On real data, default physics with reuse equals the cached M4 profiles exactly (four cases checked).
Note: the forcing fills missing shortwave and longwave from the case's mean clearness over all its visible hours (the
incumbent's behaviour, unchanged). Every real case has such hours only in its last ~5 days (ERA5 latency), so early
segments are shared; a synthetic fixture without longwave shares nothing, as it should.

Concurrency: a per-key `flock` makes workers compute a shared segment once; entries are written atomically (`.json`
last) and verified by content hash on read. Scheduling: the training evaluation interleaves cases round-robin over
(plot, season) groups so workers do not all wait on one lock. The store lives under `outputs/cache/segments` and is
emptied when a round is committed (by then every profile those states lead to is in the engine cache), so it never
grows beyond one round. On by default for training (`--no-segment-reuse` turns it off); competitions do not use it.

## ADR-072 `lab train --screen-cases K`: physics children are screened on a fixed sample first
Off by default (the owner's loop is unchanged unless asked). With K, a child whose physics key is new to the run is
first scored on a fixed stratified sample of K training cases (strata plot x case type, proportional largest-remainder
allocation with at least one case per stratum, systematic sampling over the stratum sorted by season and case id with
a seeded offset: `lab.training.screen`). It is scored on all cases and ranked only if its leaderboard composite on the
sample beats the worst survivor's on the same sample (strictly); otherwise it is recorded with role `screened_out`,
its sample score in the round record and `screen_scores.parquet`, and cannot survive. Survivors, cheap-family
children and output-only children skip the screen. The sample and K are stored in the run plan (resume and
`check-loso` folds use them; a fold draws its own sample from its training cases). Rationale: the simplest two-stage
rule that keeps the full-case ranking for everything that can survive; the cost is that a child good on all cases but
not on the sample is lost, which is why it is optional and the sample is stratified. The estimate counts it.

## ADR-073 `lab train --family-slots`: one mutant per family each round
Off by default. In M4, from round 3 every agent was a SNOWPACK agent because a crossover keeps the first parent's
family, so the other families were never tuned. With `--family-slots`, from round 2 five of the population's places go
to one mutation of each family's best fully scored agent so far (rounds 1..r-1; else its initial or default genome),
labelled `rNN-fII-<family>`, lineage `slot: family`. They come from their own random stream
(`SeedSequence([seed, round, 1])`), so the owner's survivors and children are drawn exactly as without the option
(only fewer of them: population - survivors - 5). They compete in the same ranking; they are not protected.

## ADR-074 Depth score without the coverage bonus (scoring version 2); scores apart from predictions in the cache
Owner (Ben, 2026-10-05 14:19 UTC), asked whether to "drop that bonus and let the depth score measure only how close the
middle estimate is, leaving range quality entirely to the uncertainty score; old and new scores would no longer
compare directly, so I would re-run the stage 3 to 5 results under the new rule", answered: "yes, go ahead with your
suggestion".
Why: scoring version 1 had `snow_depth` = 0.75 exp(-|p50 - observed| / 0.15 m) + 0.25 [observed inside p10..p90]
(ADR-064). The coverage term has no width cost, so evolution widened the p10-p90 ranges (coverage 0.76 -> 0.95 from
the incumbent to the M5 winner): the depth score rose while the uncertainty score, whose interval score does charge
the width, fell (0.627 -> 0.562). Range quality was counted twice, once with the wrong incentive.
Choices:
- `snow_depth` = exp(-|p50 - observed| / 0.15 m), nothing else. `depth_covered` stays in every score row and the
  leaderboard's p10-p90 coverage as a diagnostic, never as a score. The weights, the interval score (alpha 0.2,
  scale 0.5 m) and every other component are unchanged. `scoring.SCORING_VERSION` = `lab-scoring-2`.
- Old and new scores do not compare: every run plan records `scoring_version`; a training run or competition never
  resumes under another one (the plan hash changes), and the `check-loso` plan now records it too, so a check started
  under version 1 (`m5-loso-full`) cannot be resumed under version 2.
- Cache (ADR-066): a scoring change must not cost a prediction or an engine run. The scoring module is taken out of
  the prediction-code hash (`code_hash`, which keys predictions, engine profiles and restart segments) and gets its
  own `scoring_hash`; prediction keys no longer hold the scoring version or the weights. Each cached entry records
  the scoring identity it was scored under (scoring version, scoring code, weights); an entry under another identity
  is re-scored by the worker from its stored prediction (same truth gate, `runner.score_rows`) and rewritten, never
  re-predicted and never used as it is. The one-time change of `code_hash`'s definition re-keys the engine profiles
  once; nothing was lost by it here, because the M5 cache lived in `/dev/shm` and was empty after the container
  restart.
- Stored competitions are re-scored without running an agent: `snowagent lab rescore --run-id <run>` writes a new
  competition run `<run>-lab-scoring-2` from the stored predictions (the source run is not changed; refused if its
  cases changed or the weights differ).

## ADR-075 Fresh clone to full training on the owner's Mac: `lab prepare`, portable setup and build
Owner (2026-10-05 15:01 UTC): "remember, I'm looking to run the complete training locally. I just need you to build
the system." Walked from a fresh clone of the branch to `lab train` and `lab check-loso`; gaps found and choices:
- **Inputs not in git.** `lab import` reads, besides tracked files, the restored station files and converted
  logger/dashboard history (`update bootstrap`), the observed profiles (`obs profiles`) and the ERA5 box cache
  (`data/interim/era5`, filled only by `snowagent ingest era5` or the daily update). New `snowagent lab prepare` runs
  the three: bootstrap, profiles if missing, and the ERA5 months the lab reads: September to June of every season
  in `config/lab.yaml` up to the current month, from the existing NSF NCAR mirror (no new source). It never
  overwrites, keeps each variable-month as it completes (resumable), and reports months the mirror has not
  published as failures without failing the rest. On a fresh clone it reproduced the 340 published cases exactly
  (the one month fetched equals the project's cache; 2014-15 months, which no case uses, are not fetched).
- **SNOWPACK on macOS.** Upstream's CMake installs into an app-bundle directory beside the prefix on Apple
  (`EXE_DEST`/`LIB_DEST` "../MacOS"), where neither the SNOWPACK build nor snowagent finds the binary; and the
  default prefix `/opt/snowpack` needs sudo there. `scripts/build_snowpack.sh` now installs bin/ and lib/ on every
  platform (a two-line edit of the APPLE branch in the pinned checkout), defaults to `~/.local/snowpack` on macOS,
  sets an install rpath, takes `JOBS` from `getconf`, and checks its tools; `find_engine` also looks in
  `~/.local/snowpack/bin`. Rebuilt on Linux into a scratch prefix; the macOS branch could not be run here.
- **Environment.** `scripts/setup_env.sh` (did not exist) creates `.venv` with the dev and lab extras from wheels,
  picks Python 3.11+ and warns about a Rosetta Python on Apple silicon.
- **Process start.** macOS starts worker processes with `spawn`, not `fork`; the smoke training and check were run
  with `spawn` and need no change (workers recompute the code hash from the same files).
The commands, times and disk space are in `docs/lab/run_locally.md`.

## ADR-076 Pits of 1997-98 to 2014-15 as training cases, on ERA5 weather (owner, 2026-10-05)
Owner (Ben, 2026-10-05 23:47 UTC), asked whether to add the roughly 320 pits from 1997 to 2015 that were unused
because they predate the station weather, with reanalysis weather: "yes, with those pits." Choices:
- **What weather exists before 2015-16.** No hourly station record exists at the plots before December 2014: the
  FTS360 archive, the converted logger exports and the dashboard history start at Bow Summit station 2014-12-05
  (humidity, wind; snow depth 2015-02-01), Simpson Lower and Upper 2015-01-12/13, Sunshine Village (Goat's Eye
  temperature and gauge, Simpson's gauge) 2015-08-15, Lookout 2015-11-14 and the Bow Summit gauge 2016-03-22.
  `archive/ghcnd` has daily GHCN records (Sunshine CS 1997-2007; Bow Summit PC 1999-2007 and AE 1998-2007:
  temperature, precipitation, snow depth), daily and partial; the lab's weather is hourly, so they are not used
  (open question: an independent depth check, as in ADR-025). So 1997-98 to 2013-14 are ERA5 only at every plot;
  2014-15 is ERA5 only at Goat's Eye and mixed at Bow Summit and Simpson (station temperature from December or
  January, ERA5 precipitation); 2015-16 is mixed at all three (ERA5 fills the early season and, at Bow Summit, the
  precipitation until the gauge starts). ERA5 is the NSF NCAR mirror the project already uses (ADR-021; its 120 h
  latency, ADR-033).
- **One switch.** `splits.include_reanalysis_seasons` (on) adds `splits.reanalysis_seasons` (1997-1998 to
  2014-2015) to `all_seasons` (modes all and loso) and to `development_seasons` (mode split) when the config loads,
  so every consumer of those lists, the UI included, sees them. Off, nothing changes: the older pits stay visible
  history only. Pits of every earlier season remain visible history to later cases exactly as before.
- **Import.** With the switch on and ERA5 cached for those seasons, a site's hourly table starts at the first
  reanalysis season (or the first cached ERA5 month, if later) instead of the stations' first hour; those hours
  are ERA5 values flagged `filled` with their source (principle 5), months the cache lacks are explicit missing
  rows. Values stay at the ERA5 cell height (the agents lapse temperature to the plot, as for any ERA5 hour); the
  ERA5-only transfer constants of the site runs (ADR-025) are not applied, as they are not to ERA5-filled hours of
  the station seasons.
- **Provenance.** Every manifest records `weather_source` (`station`: plot stations supplied at least 90 % of the
  hours with a value, for both temperature and precipitation; `era5_only`: no station value of either; `mixed`:
  otherwise) and `weather_station_share`, over season start to the pit (to as-of when an archived GFS run follows).
  Temperature and precipitation decide it because they decide the simulated snowpack; wind, radiation and pressure
  are ERA5 at some plots in every season. Additive contract change within the lab (ADR-056): `CaseManifest` gains
  the two optional fields (None on older builds), score rows a `weather_source` column; builder version 4. Build
  reports, `lab cases`, leaderboards (`by_weather_source`), `lab compete --weather-source`, `lab train` and
  `lab check-loso --weather-sources` (recorded in the training plan only when used) and the Leaderboard page filter
  and split by it, as by forecast source. On the data of 2026-10-06 the 340 existing cases are unchanged (every
  visible file identical); 297 are `station` and 43, all of 2015-16, `mixed`.
- **Leakage rules unchanged.** The same ten checks, the same availability delays: an ERA5 value is visible 120 h
  after its hour. In an `era5_only` case that leaves no temperature or precipitation in the 120 h before as-of
  (the stand-in carries ERA5 from as-of to the pit), and the SNOWPACK agent fills missing precipitation with zero,
  so those cases lose up to five days of snowfall before as-of. Kept as decided; tested on an ERA5-only case,
  including an ERA5 value planted inside its latency (the build fails). The older seasons have no archived GFS, so
  all their `forecast_h72` cases are stand-ins.
- **`lab prepare`.** Fetches, for each reanalysis season, September to the month of its last pit at a lab plot
  (from the observed profiles it has just built), nothing for a season without one (2002-03); station seasons keep
  September to June. 129 more months (241 in all), about 0.1 GB; resumable, never overwriting.
- **Not tuned.** The plot precipitation factors (1.15 Bow Summit and Simpson, 0.9 Goat's Eye; ADR-024/038) were
  chosen on station precipitation, and the SNOWPACK agent applies them to every non-GFS hour, ERA5 hours included.
  Measured, not changed (incumbent SNOWPACK agent, scoring version 2): on the 97 ERA5-only cases of 2006-07,
  2011-12 and Goat's Eye 2014-15, depth MAE 0.116 m and bias -0.051 m (Bow Summit +0.009, Goat's Eye -0.105) against
  0.114 m and -0.026 m on 97 station cases of the same plots and case types; and on those same 97 station cases
  rebuilt with ERA5 in place of every station value, MAE 0.131 m, bias -0.083 m (Goat's Eye -0.137 m, about 11 % of
  the observed depth; `forecast_h72` -0.115 m). Layer and critical-layer scores do not get worse (0.51 -> 0.52 and
  0.26 -> 0.28 on the paired cases). ERA5 weather makes the depth moderately low-biased, mostly at Goat's Eye; the
  pits the agent restarts from (ADR-039) keep it from drifting further.
- **Cost.** The case set grows from 340 to about 945 (expected from the pit tables: 320 `forecast_h72` and 285
  `next_pit` older cases); `check-loso` gets 28 folds instead of 11 (2002-03 has no pit). Training and the promotion
  check take about 2.8 and 7 times as long; `docs/lab/run_locally.md` has the times. Switching the seasons off
  restores the 340-case set exactly.

## ADR-077 The whole lab loop from the browser: `snowagent lab app` and background jobs
Owner (2026-10-05 23:47 UTC): "the local version I want to use a web browser interface". Until now the app could
browse, build cases (inside the Streamlit process), start and stop training and read results; `lab prepare`,
`init`, `import`, `compete`, `check-loso`, `rescore` and most of `lineage` needed a terminal.
- **Launcher.** `snowagent lab app [--port 8501] [--host 127.0.0.1] [--data-root] [--config] [--open/--no-open]`
  finds `lab_app/Home.py` of the checkout the package runs from (or of the working directory), runs
  `python -m streamlit run` with the same interpreter, prints the address and opens the browser. Local only by
  default; `--host 0.0.0.0` for another device on the home network, with a printed caution that there is no login.
  Streamlit's usage statistics are off and its deploy toolbar hidden (the lab sends nothing out).
- **Jobs.** Every step the browser starts runs the same `snowagent lab ...` command a terminal would, under a
  small runner (`python -m snowagent.lab.services.jobs <job dir>`) started with `start_new_session=True` (the
  ADR-069 pattern, generalised): `<data root>/outputs/jobs/<job id>/` holds `job.json` (kind, steps and commands,
  working directory, ids it produces, pid), `status.json` (the runner writes the job's and each step's state and
  exit code) and the log (`output.log`; a training keeps `<run>/stdout.log`). A job whose runner is gone without a
  final state is shown as interrupted (`ps` confirms the pid is still that runner, so neither a zombie nor a reused
  pid looks alive). One job per kind runs at a time (one set-up, one case build, one competition, one training,
  one check, one estimate, one re-score); a second start is refused, and a training is also refused while another
  training process runs, wherever it was started. Stop: a training is asked to stop at its next case (its `stop`
  file); every other job's process group gets SIGTERM. Every command resumes, so Resume runs the same commands
  again (training with `--resume`; a resume now also clears the training's `stop` file, which earlier made
  `--resume` stop again at once).
- **Pages.** Home "Set up data" (prepare, init and import as one three-step job, with what exists and a time
  estimate from the ERA5 months still missing); Benchmark Cases builds as a job instead of inside the app;
  Leaderboard "Run a competition" (agents, case set, plots, case types, workers, engine, first N cases, seed) and a
  re-score of a run of an older scoring version; Training: Resume, the run's log, the lineage of any agent, and
  the promotion check: estimate (`--estimate-only`) first, then start under a check id, resume an unfinished check
  from its stored plan by id; a Jobs page lists running and finished jobs with logs, Stop and Resume. Nothing is
  promoted from the browser (ADR-058). The research and decision-support label stays on every page.
- Simplest options chosen: no task queue or database (files in the data root, like runs), no authentication (local
  only by default), no automatic refresh of job panels (a Refresh button; the Arena page polls, ADR-078).
The guide for the owner is `docs/lab/web_interface.md`.

## ADR-078 The Arena: a live event feed and a page that shows runs as they happen
Owner (2026-10-05 23:55 UTC): "I'd like a cool interface which visualizes the competitions occurring".
- **Feed.** Runs append small JSON lines to `events.jsonl` in the run directory (`snowagent.lab.events`): run
  started/finished, case started (training workers), one `case_scored` per agent and case (status, case composite,
  the four per-case components, plot, case type, season, split, pit time from the case id; training also round,
  cached or not, and the cache key), round started (agents with role, operator, parents, changed genes), screen
  (ADR-072) and round committed (best, next survivors, gap, ranking). One `write` per line on an `O_APPEND` file:
  flushed at once, whole lines from several worker processes. `SNOWAGENT_LAB_EVENTS=0` turns it off.
- **No effect on results or cache keys.** The training cache keys hash the source of every module that can change a
  prediction (`code_hash`); the feed module is excluded from it, the training loop and evaluation already were,
  and the competition runner is not edited: a competition's events are written by the parent process
  (`CompetitionFeed`, wired in the CLI) from each case record as it is committed. Tests run a competition and a
  training with and without the feed and compare scores, leaderboards and cache entries.
- **Replay of older runs.** A run without a feed is replayed from its own files (competition case records in the
  order written; training round score tables, case order within a round), labelled as such.
- **Page.** Arena: Race (mean case composite so far per agent, family colours, the default SNOWPACK genome's value
  as the dashed bar to beat; in later training rounds its round-1 value on the same cases, labelled), Heat strip
  (agents x cases by case composite, hover with plot, type, season, pit time and components), Duel (the latest
  training/development case: observed pit, leader and incumbent profiles; the Leaderboard's truth rule) and, for
  training, Evolution (family tree by round and rank, size = composite, mutation/crossover/kept edges, survivors
  ringed, screened-out children faded, changed genes on hover; best per round and the gap with its flags as two
  separate charts, no second axis). While a run is live the page polls the feed every 2 s (`st.fragment`); a
  finished run has a replay slider and Play/Pause. Plotly is bundled with Streamlit: no external script, works
  offline. Family colours: five fixed categorical slots validated for colour-vision deficiency in light and dark,
  chosen by the Streamlit theme; families also differ by marker and every bar is labelled.
- The race shows the mean case composite, not the leaderboard composite (which adds robustness); the page says
  so and points to the Leaderboard and Training pages for the ranking.

## ADR-079 ERA5 months for the lab as a bundle branch, not hours of range requests (2026-10-06)
On the owner's Mac, `lab prepare` timed out on every ERA5 month (FSTimeoutError, cut-off range responses): reading
the plot box from the mirror's global netCDF files needs many large range requests per month, about 5 minutes per
month on a cloud machine and far longer at home. What the lab keeps is under 1 MB per month.
- **Decision.** The extracted box months (`era5_box_YYYYMM.npz` + `.json` provenance, and `era5_box_z.npz`) are
  published on an orphan branch `claude/lab-era5-box` under `era5/`, about 0.2 GB, extracted by the project's own
  `snowagent.ingest.era5.extract_month` from the same source (NSF NCAR mirror, ERA5, Copernicus Climate Change
  Service, CC-BY 4.0; attribution in the branch README). `lab prepare` (with `--bundle`, the default) fetches the
  branch and copies only `era5/era5_box_*` files that are missing; it never overwrites and falls back to the mirror
  for anything the bundle lacks or when git, the network or the branch is unavailable.
- **Cost.** A full `git clone` also fetches that branch (about 0.2 GB more); `git clone --single-branch` avoids it.
  The branch can be replaced by a release asset later without changing the data. Raw data stay immutable: the
  bundle is a derived cache, not a new source.

## ADR-080 The daily update is outside the lab's code hash (2026-10-06)

- **Context.** The lab's cache keys every prediction and engine profile by `code_hash`, a hash of every
  `snowagent` module outside `CODE_EXCLUDE`. With the lab on `main` (owner, 2026-10-06: merge every pull request),
  each change to the daily routine (`ops/`) would change that hash and make a resumed training run recompute every
  engine profile, although `ops/` cannot change a prediction: no lab agent, case builder or engine module imports it
  (only `lab/services/prepare.py`, itself excluded, calls `ops.update.bootstrap` to restore input files, whose
  content the case hashes already cover).
- **Decision.** `ops/` joins `CODE_EXCLUDE`. A unit test fails if any hashed module starts importing it, at which
  point it must come back into the hash. The site build `web/` stays in: `learn.steer`, which the SNOWPACK agent's
  steering uses, imports its forcing and profile helpers, so a change there can change a prediction.
- **Cost.** One-time: the hash differs from every earlier one (as the merged season-lifecycle changes to `ops/` and
  `web/` would have made it anyway), so the first run after this change recomputes its engine profiles once.

## ADR-081 Lab app: grouped menu, presets and a live run panel (owner, 2026-10-06)

- **Context.** The owner runs the lab only from the browser app and asked to clean it up. On the first night the
  page opened on an older run instead of the running one, Resume was hard to find, "already running" gave no way to
  stop the run, nine number boxes had to be set for every run, and progress needed Refresh.
- **Decision.** `lab_app/Home.py` only builds a grouped page menu (`st.navigation`: Lab, Evolve agents, Results,
  Data, Background); the old home page is `pages/0_Overview.py`, now led by what is ready, what is running with its
  finish time, and the best agent so far. The Training page leads with a run panel that refreshes itself every 5
  seconds (`st.fragment`), holds Stop and Resume, and redraws the page when a round commits; the run that is running
  is chosen first. Starting a run uses presets (`services.training.PRESETS`: Overnight, Quick check, Custom) with the
  rarely changed options under Advanced; Screen cases defaults to 30. Time left comes from the run's own measured
  rounds (`time_left`). The agent card shows changed genes in plain words (`ui/genes.py`). On-screen text drops ADR
  numbers; competitions choose 20, 100 or all cases instead of "0 = all".
- **Not changed.** No page was merged into another: the grouped menu gives the same clarity without rewriting pages,
  and every page stays its own script (tests run each one). Nothing here is in the cache code hash (`lab/ui/`,
  `lab/services/` and `lab_app/` are outside it), so cached predictions stay valid.

## ADR-082 Training reports in plain language, downloadable from the app (owner, 2026-10-06)
- **Context.** Owner (2026-10-06): "I'd like the app to produce analysis reports within the interface that can be
  downloaded as a document", "the reports I want dumbed down, so they can be interpreted by a lamen", and "how long
  it took to run the last training round ... build this into the reports".
- **Decision.** `lab/services/reports.py` writes a training run's report from its committed files only: agent rank
  k of round r (default 1 and the last round) against its family's default agent of round 1 on the same cases (else
  round 1's best). Plain sections: In short (better on its training winters; on the monitor winter, judged against
  two paired standard errors; proven by a promotion check or not), What the score means, What got better (scores
  out of 100, depth error in cm), Is it learning or memorising, Progress, How long it took (whole run, last round,
  typical round, SNOWPACK runs and seconds each, rounds per 8-hour night), What the agent changed (one sentence per
  setting, related settings combined, changes under 5% of a range counted), Things to keep an eye on, What to do
  next (fixed rules), Words used here, and a Reference table (run id, agent and genome hash, plan hash, scoring and
  SNOWPACK versions). An optional appendix holds the technical tables. The Reports page (Results › Reports) shows
  it and offers HTML (one self-contained file: inline style and SVG charts, no scripts or links; opens in a
  browser or Word and prints to PDF) and Markdown; a copy is kept in `outputs/reports/`.
- **Why these formats.** Word (.docx) would need a new dependency and a reinstall on the owner's Mac; the HTML file
  opens in Word and prints to PDF. Every sentence is chosen by fixed rules from the numbers; no text is generated
  freely (CLAUDE.md principle 1). Not in the cache code hash (`lab/services/`), so cached predictions stay valid.

## ADR-083 Locked test winters in every new training run (owner, 2026-10-06)
- **Context.** Owner (2026-10-06): "because these are the only sites and data we have, I'd like to make sure the best
  we can that the agents aren't getting good at forecasting just for these seasons and snowpack obs", then chose
  "Locked test winters" first among the safeguards offered. Split mode `all` (2026-10-05) selected on every season,
  so the per-round gap (ADR-067) was a warning signal only and the slow promotion check (ADR-068) the only test.
- **Decision.** A new training run locks the N most recent seasons of its selected cases (default N = 3:
  2023-24 to 2025-26 on the data of 2026-10-06; `--locked-seasons`, the Training form's Advanced option; 0 = off).
  Locked cases are not training cases: rounds, survivors, the screen sample, the monitor season and the case-set
  hash use the other seasons only, and the analogue library leaves the locked seasons out
  (`build_library(..., exclude_seasons)`). After a round's ranking, its leaders (round 1: every initial agent; later:
  the survivors chosen) are scored on the locked cases; `round.json` `locked_test` and `locked_scores.parquet` keep
  the result. Selection never reads it. The plan records `locked_seasons` and `locked_case_ids`, so a resume keeps the
  same split. A selection with fewer than N + 2 seasons locks none. Promotion-check folds lock nothing (a fold holds
  out its own season). The Training page shows the round's best on the locked winters beside standard SNOWPACK's,
  and the report (ADR-082) leads with it.
- **Why the default lives in code.** `training` options are outside the configuration hash, but `settings.py` is
  inside the prediction cache's code hash (ADR-080): adding a configuration key would make every cached prediction
  recompute. `LOCKED_SEASONS = 3` in `lab/training/loop.py` (outside the hash) keeps the cache valid.
- **Limits.** Three plots only: a locked winter tests new weather at the same plots, not a new site; per-plot genes
  (snowfall multipliers) are site-specific by design. Looking at the locked score of many runs and keeping the best
  slowly turns the locked winters into training data; the promotion check remains the decision gate.


## ADR-084 Experimental evolved agents on the public site, sent from the lab app (owner, 2026-10-06)
- **Context.** Owner (2026-10-06): "take the best evolved agent and use them on the banff-snowpack.netlify.app site
  ... Or an option to choose the top 3 agents", then chose "Now, as experimental" on the decision card offered, then
  "is there a way we can auto upload these agents?", and asked for agents to have names inspired by The Wire, The
  Sopranos, Curb Your Enthusiasm and The Crown. ADR-058 and CLAUDE.md principle 1 let an evolved agent reach site
  output only after passing the promotion check.
- **Decision.** The owner's choice relaxes that gate for display only, never for the site's model: up to 3
  SNOWPACK-family agents can be shown on the site as extra "Weather input" choices, each labelled "Experimental
  evolved agent: not validated", with a banner and dashed line. Standard SNOWPACK stays the default, the
  pit-steered nowcast, the forecasts and the public reports are unchanged, and nothing is promoted.
- **How an agent gets there.** Training › "Put on the public site (experimental)" writes one JSON file per agent
  (TV name, genome, source run, round, rank, training and locked-winter scores) to `site_agents/<agent_id>.json` on
  the `site-agents` branch and pushes it with the computer's own GitHub sign-in (git plumbing with a temporary index:
  the checkout, its branch and files are never touched; never a forced push). Remove deletes the file. The daily
  update (`ops/site_agents.py`) reads the branch, validates every file strictly (fixed keys, a short plain name,
  the genome contract with its allow-listed genes and ranges, SNOWPACK family, at most 16 kB) and runs the 3 oldest
  valid agents for the live season at each plot. Anything else is skipped with a warning on the status page; a
  failing agent never stops the update.
- **What runs.** Weather only (no pit steering), like the site's "without pit updates" input, with the agent's
  physics genes applied as in the lab (ADR-070): precipitation and wind multipliers on measured and reanalysis hours
  (not the GFS fill), the rain/snow ramp, and the allow-listed io.ini keys. The output genes (layer reading,
  uncertainty) are lab scoring choices and do not apply to the site's raw SNOWPACK layers. Output:
  `web/data/<plot>/<season>_agents.json` (profiles, daily depth, pit scores, run id, forcing and config hashes,
  engine version) and the index `web/data/agents.json`.
- **Names.** `lab/services/names.py` gives each genome a stable display name (a character's first name and a
  surname or place from another of those shows; The Crown contributes places, never real people). Display only:
  labels, ids and hashes are unchanged, and a family default keeps its plain name ("standard SNOWPACK").
- **Limits.** In-sample scores are not evidence of skill; the site's banner says so. Anyone with push access to the
  repository can write the branch, which is why its files are treated as untrusted data. Cost: one extra season run
  per agent and plot each day (about a minute each).

## ADR-086 Blind live test: freeze agents before a winter's pits exist (owner, 2026-10-06)
- **Context.** Overfitting is the owner's stated concern (2026-10-06: "as sure as possible" agents are not just
  getting good at these seasons and pits). Locked winters (ADR-083) are unseen by training, but anyone looking at
  many runs' locked scores slowly selects on them. A winter whose pits have not been dug cannot leak at all. The
  owner accepted this as the first of the remaining safeguards (blind live test of a frozen agent on 2026-27).
- **Decision.** Training › "Blind test on this winter" freezes the agent in the agent card: its genome, source run,
  the git commit and prediction code hash it ran with, and the scoring version go to
  `blind_test/<winter>/<agent_id>.json` on the `site-agents` branch, pushed with the Mac's GitHub sign-in by the
  same plumbing as Send to site (ADR-084), so the freeze time is recorded on GitHub. Entries are never edited or
  removed (a second freeze of the same agent in a winter is refused); at most 5 agents a winter. Any family may
  enter. Only pits observed after an entry's freeze time count for it; standard SNOWPACK is the comparison.
- **Scoring (next step).** Scoring needs the winter's pits and station weather in the lab, which today arrive on the
  daily-update branch. A follow-up builds the winter's cases from pits after each freeze and scores the entries and
  standard SNOWPACK with the lab's scoring, before the first pits at the plots. A code-hash mismatch between an entry
  and the scoring code is reported, not hidden.
## ADR-088 Critical-layer score: confidence on its own earns nothing (scoring version 3) (owner, 2026-10-06)
- **Context.** The first overnight run's winner gained most of its lead in critical layers (0.28 -> 0.38) while
  its Brier score got worse: it raised its layer confidence gene from 0.70 to 0.96. Version 2's soft CSI weighted
  hits by the presence probability, so saying "certainly there" about every weak layer paid even when no more
  layers were found. The owner asked for safeguards against agents that only get good at the score; fixing this
  loophole was the third of the four offered (2026-10-06).
- **Decision.** Scoring version `lab-scoring-3`: a predicted layer of concern is forecast when its presence
  probability is at least 0.5 (`PRESENT_P`); hits, misses and false alarms are counts, CSI = hits / (hits + misses +
  false alarms), and 1 / (1 + false alarms) with no observed layer of concern. How sure the agent is counts only in
  `uncertainty`, whose Brier score is proper (it is best at the honest probability), so over-confidence now costs
  and never pays. Other components and the weights are unchanged.
- **Runs already going.** A training run keeps the scoring version in its plan: `EvalContext` carries it and each
  worker scores inside `scoring.scoring_version(...)`, so the owner's run started under version 2 resumes under
  version 2 and its rounds stay comparable. Only runs started after the update use version 3. Competitions and
  promotion checks use the current version, as before (a stored competition can be re-scored with `lab rescore`).
- **Cache.** The scoring version is part of the scoring identity, not the prediction key: cached predictions are
  re-scored, never re-run (ADR-074). Editing `scoring.py` changes the scoring hash, so a version-2 run re-scores its
  cached pairs once with identical results; the prediction code hash is unchanged.
- **Limits.** The 0.5 threshold is a convention; a layer forecast at 0.45 is a miss even when it is there. The
  first run's scores cannot be recomputed here (its predictions are on the owner's Mac); a new run reusing them
  re-scores them under version 3 automatically.
## ADR-087 Choose survivors that are good everywhere (owner, 2026-10-06)
- **Context.** With three plots and a few dozen winters, an agent can raise its average by fitting a few winters or
  one plot. The owner accepted "selecting on consistency across winters and plots" among the safeguards
  (2026-10-06). The first overnight run's winner gained most at Goat's Eye and Simpson through per-plot snowfall.
- **Decision.** A new run ranks agents by the leaderboard composite less `CONSISTENCY_K` = 0.5 times its
  unevenness: the standard deviation, over season-plot groups with at least 3 scored cases, of the agent's group
  mean less standard SNOWPACK's group mean from round 1 (the yardstick: a hard winter counts against no one; without
  standard SNOWPACK in the run, the mean of the agents ranked). Survivors, the round's best and the locked-winter
  test follow that order; the composite and every score are unchanged (scoring version unchanged). Training ›
  Advanced "Choose survivors by": "Even across winters and plots" (default) or "Highest average";
  `--selection consistent|composite`. The plan records it; a plan without the key (runs before this change)
  resumes on the composite, so a running run is unaffected. The promotion check's folds inherit the run's choice.
- **Check on the first run.** On its rounds 10 and 20 the even ranking keeps agents within 0.002 of the best
  composite but prefers ones whose gains are spread more evenly (round 20: r19-x01 first instead of r20-m05).
- **Limits.** The screen (ADR-072) still compares children on the composite of its small sample. K = 0.5 is a
  judgement, not fitted; changing it is a new decision.

## ADR-089 Survivors pay a small penalty for drifting from standard settings (owner, 2026-10-06)
- **Context.** The owner wants to be as sure as possible that agents are not just learning these three plots and
  these seasons. The first overnight run's winner had moved 20 settings away from standard SNOWPACK; many moves were
  small and probably neutral passengers of mutation, and the round-20 leaders differed by 0.0001 to 0.004 in
  composite. Of the safeguards offered on 2026-10-06, a penalty for drifting from standard settings was the fourth.
- **Decision.** Drift = sum over the family's genes of |value - default| / (max - min), a changed choice 1 (the
  gene ranges of `config/lab.yaml`). New runs rank survivors by the composite (less the unevenness penalty of
  ADR-087 when on) less `DRIFT_K` = 0.002 x drift: moving one setting across its whole range has to gain 0.002
  composite. The first run's winner (drift 4.45, lead 0.038 over standard SNOWPACK) would pay 0.009, so real gains
  survive while near-ties go to the plainer agent. The plan records `drift_penalty`; a plan without it (every run
  started earlier, the owner's running one included) resumes with none. `--drift-penalty` / Training › Advanced set
  it (0 to 0.05; 0 = off). Leaderboard rows carry `drift` and `selection_score`; the composite itself, scoring, the
  screen threshold, locked-winter scores and promotion checks are unchanged.
- **Limits.** Range-normalised distance treats every gene alike although some matter more than others; a choice
  gene counts as a full unit. The penalty favours parsimony, it does not prove a change is physical.
## ADR-085 Start a training run from an earlier run's agents (owner, 2026-10-06)
- **Context.** Owner (2026-10-06): "is there a choice to include a couple of the agents we evolved last night?",
  then "so the next version I'll be able to use past agents?". The CLI took genome files (`--initial`); the app
  offered only the five family defaults. Agents of a run that trained on every winter have seen the winters a new
  run locks (ADR-083), so their descendants' locked-winter scores are optimistic.
- **Decision.** `lab train --seed-from RUN --seed-top N` (Training › Advanced: "Start from an earlier run's agents",
  "How many") adds the N best evolved agents of that run's last committed round (family defaults skipped) to the
  initial population. The plan records `seeded_from` (run, round, rank, agent, genome hash and the seasons each was
  trained or selected on, inherited through that run's own seeds) and `seeded_saw_locked`, the locked winters they
  had already seen. When that list is not empty, the start message, the Training page's locked-winter section and
  the report say the locked-winter result is not a clean test. Resumes keep the seeds (the plan's initial genomes).
- **Why allowed at all.** A warm start saves nights of training; the cost is a weaker locked test, which is named
  wherever the result is shown. The promotion check (ADR-068) still decides promotion.

## ADR-090 Blind test scoring in the daily update (owner, 2026-10-06)
- **Context.** ADR-086 lets the owner freeze up to 5 agents per winter before its pits exist. They still had to be
  scored on those pits as they arrive, on the same footing as training (the lab's cases and scoring), and without
  the owner's Mac: the live season's pits and weather arrive through the daily update, on its branch.
- **Decision.** A daily-update step (`ops/blind_test.py`, after the site agents) reads the winter's frozen entries
  from the `site-agents` branch and the live season's pits from `data/interim/obs/observed_profiles.jsonl`. When
  there is an entry, a pit observed after the earliest freeze, and something new since the last scoring (pits or
  entries, kept in `archive/blind_test/<season>/state.json`), it imports the checkout into a separate lab root
  (`data/lab_blind`, never the owner's data), builds the lab's next-pit and 72-hour cases for just those pits with
  the live season enabled in a copy of the config (mode `all`; `config/lab.yaml` is unchanged), and scores every
  entry and standard SNOWPACK on them, under each entry's recorded scoring version. An entry counts only pits
  observed after its freeze. Rows go to `archive/blind_test/<season>/scores.jsonl`: tracked and append-only, a
  scored (case, agent, version) is never rescored or changed. The summary (per entry: cases, its composite and
  standard SNOWPACK's on the same cases, cases better and worse, per plot) goes to `web/data/blind_test.json` and to
  `blind_results/<season>.json` on the `site-agents` branch, where the lab app's Training page reads it.
- **Lab extra.** The step needs the lab's tables (pyarrow). ADR-055 kept the lab extra out of the daily run; here
  it is optional: without it the step reports an info warning and does nothing else, so the daily update never
  depends on it. The runbook's environment step now installs `.[dev,lab]`.
- **Limits.** Few pits a winter (about 30 to 60 across the plots), so early numbers are noisy; the first pit of a
  plot has no next-pit case. Cases use the GFS archive and measured weather as they were on the day, so a late
  correction of a pit or the weather is not re-scored.

## ADR-091 Weak layers by kind in the training report (owner, 2026-10-09)
Ben: the weak-layer score is the most important part of the snowpack to get right. The critical-layer score lumps
surface hoar, facets, depth hoar and crusts into one number, so a run cannot tell which kind an agent misses. Every
scored full-profile case now also records, per kind, the observed layers, the forecast ones (probability at least
0.5) and the observed ones found, matched exactly as the critical-layer score matches them
(`scoring.concern_by_class`, keys `wl_<kind>_observed|forecast|found`). They are diagnostics: no score, weight or
scoring version changes; the scoring module's hash does, so a resumed run re-scores its cached rows once (no agent
runs). The training report has a "Weak layers by kind" section on the training and locked winters. For a run scored
before this change the report counts them from the run's cached predictions (`services.weak_layers.from_cache`),
which works while the prediction code, lab config and engine files are the ones the run used; otherwise the section
is left out.

## ADR-092 Weak-layer genes, and a small SNOWPACK patch for faceting (owner, 2026-10-09)
Ben: weak layers are the most critical part of the snowpack, and the genome should carry what forms them: faceting
that is faster in a shallow pack under cold air (depth, temperature gradient, air temperature, time), more faceting
above and below crusts, which act as vapour barriers, and the conditions for surface hoar. The second training run
(50 rounds) left the weak-layer score at 0.40 and stopped improving after round 8: the genes could tune snowfall and
wind but nothing that sets the temperature gradient or the faceting itself.

New block `snowpack_weak_layers` (genome schema `lab-genome-4`; a `lab-genome-3` agent loads and upgrades with the new
genes at their defaults, so it runs as before; `LEGACY_BLOCKS`):
- Forcing genes (as the precipitation factor, on measured and reanalysis hours, not GFS): air temperature offset per
  plot, an incoming-longwave offset (clear-night surface cooling: the longwave of most hours is an estimate), and the
  ground temperature TSG (the builder's 0 degC lower boundary).
- Engine keys verified in the installed source (20261002.b324cbd): `HOAR_DENSITY_SURF`, `HOAR_MIN_SIZE_SURF`
  (SnowpackConfig.cc advanced defaults 100, 0.5), `ATMOSPHERIC_STABILITY` ([Snowpack], Meteo.cc; the template's
  MO_SCHLOEGL_MULTI_OFFSET), `ENABLE_VAPOUR_TRANSPORT` (VapourTransport.cc, default false: vapour moves between
  layers and dense layers slow it).
- SNOWPACK has no key for the faceting rate: the kinetic-growth threshold is the constant `Metamorphism::mm_tg_dpdz`
  (5 hPa m-1) and the rates are fixed. `scripts/snowpack-patches/lab-facet-knobs.patch` (applied by
  `build_snowpack.sh`, which records it in `<prefix>/share/banff-snowpack/patches.txt`) adds three optional
  [SnowpackAdvanced] keys to the DEFAULT metamorphism of dry snow: `LAB_FACET_DPDZ` (that threshold),
  `LAB_FACET_RATE` (multiplies kinetic grain and bond growth and the fall of sphericity) and `LAB_CRUST_FACET`
  (multiplies them again in an element directly above or below a melt-freeze crust or ice layer, types 772/880, as
  Hazard.cc identifies them). Absent, they take the unpatched values. The depth, gradient, temperature and time
  dependence stays the engine's own physics; the genes scale it.
- Checked on a real Goat's Eye season (2024-25, first 150 days): the patched engine with default genes gives a
  byte-identical .pro to the unpatched one, so cached engine profiles stay valid and the engine identity is
  unchanged; each new gene changes the profile (e.g. faceting rate x2: season-mean depth hoar 16 to 26 cm, facets
  10 to 2 cm; vapour transport on: crusts 2.0 to 4.2 cm).
- Safety: an engine without the patch ignores unknown keys silently, so a training run refuses to start on it
  (`loop.check_engine_patches`) and an agent needing the patch reports the engine unavailable (lab) or is skipped
  with a warning (site agents). Rebuild once with `bash scripts/build_snowpack.sh`.

## ADR-093 Scoring version 4: weak layers by structure (owner, 2026-10-09)
Ben: "another useful criterion for determining a critical weak layer is a density change greater than one step, for
example Pencil to 4F. Remember, all critical layers need a harder bed surface, a weak layer and a slab." Versions 2
and 3 counted a layer of concern by grain class alone (surface hoar, facets, depth hoar, crusts), so a facet layer
inside uniform soft snow, or a crust, counted the same as a buried weak layer on a hard bed.

Version 4 (`scoring.structural`) applies one rule to the pit and to the forecast before the critical-layer score, the
class events of the Brier score and the weak-layer breakdown: a surface hoar, facet or depth hoar layer keeps its
class only when (1) a layer lies above it (slab), (2) the layer below is harder, or it is the bottom layer (the ground
is its bed), and (3) the hand hardness changes by more than one step (index F 1, 4F 2, 1F 3, P 4, K 5, +/- a third) at
its top or its bottom; otherwise it is `other`. Where the layer's hardness or both neighbours' are not recorded, the
structure cannot be judged and the grain class stands (as in version 3), so pits without hardness do not lose their
weak layers. Crusts are bed surfaces: they no longer count in the critical-layer score, but stay one of the four
Brier events and a row of the breakdown. Choices made where the owner's rule left room: the slab only has to exist
(any layer above); the jump may be at either edge; matching is unchanged (same class, within 0.15 relative depth).

Runs keep their scoring version (a run started under version 3, like the 50-round run, resumes and reports under
3); new runs, competitions and promotion checks use 4; blind-test agents keep the version of their freeze day.
Version-4 critical-layer scores do not compare with version 3. Standard SNOWPACK's version-4 numbers come with the
first run or competition on it.

## ADR-094 Training stops on its own when the locked-winter score is flat (owner, 2026-10-09)
The 50-round run gained almost all it would by round 8; rounds 9 to 50 added under a point on the locked winters and
cost about 22 hours. Ben approved the suggested changes before the next run, this among them. A new run now stops
after any round in which the best locked-winter composite (among that round's tested agents, standard SNOWPACK
included in round 1) has not beaten the best before it by more than 0.001 for 8 rounds in a row
(`training.loop.flat_rounds`). It then finishes normally: the winner is the last round's rank 1, the summary records
`rounds` (done), `rounds_planned` and `stopped_early`, the status says why, and the report notes it. A resume of a run
that stopped this way does not carry on. Choices made: the locked winters are the signal because they are the only
score never used to choose agents, so watching them cannot bias selection, though it does let them decide how long
the search runs (a mild use, accepted; the blind live test stays fully clean); the stop needs locked winters (with
`--locked-seasons 0` it is off); `--stop-when-flat N` and Training › Advanced set N (0 = off); runs started earlier
have no such key in their plan and resume as before.

## ADR-095 The group check: agents pooled, disagreement tested on the locked winters (owner, 2026-10-09)
Ben asked to use the agents' predictions "as a group" to find the characteristics forecasters should consider and to
flag high uncertainty and inconsistency, and chose to check first whether that helps before any site view. The
group check (`lab.services.group`, `snowagent lab group-check`, Reports › "The agents as a group") pools a group of
agents on a training run's locked test winters and scores the result. Choices made, the simplest consistent with the
principles:
- **Members.** Chosen for variety, one vote each: standard SNOWPACK, the hybrid agent, the top two agents of the last
  round of every training run whose locked winters cover the test winters and that was not seeded with agents that saw
  them (ADR-085), and four weather nudges (standard SNOWPACK with the measured precipitation x1.15 and x0.85 and the
  measured air temperature +1 and -1 K at every plot, the existing physics genes), because survivors of one run are
  close cousins and agree even when wrong. The analogue, persistence and weather-rule agents can be added but are
  out by default: they score well below SNOWPACK on layers and would drag a majority vote down. An agent that trained
  on the test winters is refused. Duplicates (the same genome) vote once.
- **Consensus profile.** Snow depth: median of the members' middle depths, range from the 10th and 90th percentiles
  of all their p10, p50 and p90. Structure on 40 relative-depth slices: the grain class most members give there,
  merged into layers (same class, hardness within 0.5), presence = share of members agreeing. Weak layers and crusts
  are thin and would vanish in a slice vote, so they are pooled separately: each member's forecast layers of concern
  (probability at least 0.5, classed as the active scoring version classes them) are grouped by kind within 0.10
  relative depth, one per member; a group layer forecast by at least a third of the members enters the profile with
  presence = that share. So a layer the majority forecast counts as forecast and a split one does not, and the Brier
  part sees an honest probability. Members that returned no answer count as doubt. The consensus is scored by
  `scoring.score_case` like any agent.
- **Disagreement.** Per pit: the spread of the members' middle depths (10th to 90th percentile), the share of the
  pack where they give different grain classes, and the weak layers forecast by a third to two thirds of them.
- **The three questions and their rules.** (1) Group vs standard SNOWPACK on the same pits: better when the mean
  composite is higher by more than 0.005 and it wins more pits than it loses, worse in the mirror case, else about
  the same; also against the member that did best (named after the fact, a tough bar). (2) Pits split into thirds
  by disagreement: disagreement is a useful warning ("yes") when the most-disagreed third's depth error is at least
  25% above the least-disagreed third's (layering: 0.05 lower layer score) and the middle third sits between; "weak"
  when only the ends differ that way; "no" otherwise. (3) Group weak layers by support (under 40%, 40 to 69%, 70% or
  more), each checked against the pit (same kind within the scorer's 0.15 relative depth): agreement means something
  when the 70%+ group is found at least 10 points more often than the under-40% group, with at least 5 layers in
  each. The report also counts pit weak layers no member forecast.
- **Cost and safety.** Members run on the test run's cases through the training cache (same seed, engine and
  analogue library as that run), so saved predictions are reused and new ones are saved. All code lives in
  `lab/services/` and the CLI, outside the prediction code hash, so no cached prediction is invalidated. Results go
  to `outputs/group_checks/<id>/`; nothing reaches the site. A group view on the site would follow only if the check
  shows it helps, after the blind live test, and on Ben's decision.


## ADR-096 Depth hoar genes, and wider limits for roughness and crust faceting (owner, 2026-10-19)
The third training run (19 rounds, stopped on its own) found 6% of the depth hoar layers in the locked winters'
pits (standard SNOWPACK 12%), the lowest of the four kinds, and its winner sat at the edge of two allowed ranges
(surface roughness, faceting next to crusts). Ben chose to add depth hoar settings and widen those limits before the
next run.
- SNOWPACK calls dry, non-dendritic faceted snow depth hoar only when its grain size (2 rg) is at least 1.5 mm and
  its sphericity below 0.4 (`ElementData::snowType`, installed source 20261008.b324cbd); grains reach that size only
  through kinetic growth in `Metamorphism::metamorphismDEFAULT`. No key sets either, so
  `scripts/snowpack-patches/lab-grain-size.patch` (applied after `lab-facet-knobs.patch`, recorded in
  `patches.txt`) adds two optional [SnowpackAdvanced] keys: `LAB_DH_GROWTH` multiplies the grain growth of old dry
  snow whose sphericity is below 0.5 (faceted grains), and `LAB_DH_SIZE` replaces the 1.5 mm threshold (the 0.7 and
  1.1 mm classes below it still apply when it is larger). Absent, they take the unpatched values.
- New block `snowpack_depth_hoar` (genome schema `lab-genome-5`; `sp_dh_growth` 0.5-3, `sp_dh_size_mm` 0.8-2.5 mm)
  for the SNOWPACK and hybrid families. Earlier agents load with both at their defaults and run as before.
- Wider limits: `sp_roughness_length_m` 0.0001-0.02 m (was 0.0005-0.01), `sp_crust_facet` 0.25-8 (was 1-4; values
  below 1 let an agent test less faceting next to crusts). Existing agents keep their values. The drift penalty is
  per allowed range, so a move of the same size now costs a little less on these two.
- Checked on the upstream MST96 example (Weissfluhjoch 1995-96; no Banff weather in the build container): with both
  patches and default genes the .pro is identical to the facet-patched engine's apart from its run stamp, so engine
  identity and saved engine profiles stay valid. Season-mean depth hoar 4.4 cm; `LAB_DH_SIZE` 1.2: 8.7 cm;
  `LAB_DH_GROWTH` 2: 11.3 cm, 0.5: 2.2 cm; snow depth unchanged (83 cm).
- The genome config changes, so new runs do not reuse earlier runs' saved predictions (round 1 runs SNOWPACK afresh).
  A training run refuses an engine without the new patch; rebuild once with `bash scripts/build_snowpack.sh`.

## ADR-097 A promotion check refuses a run seeded with agents that saw its held-out winters (2026-10-20)
A promotion check re-runs a training run once per held-out winter from the run's own starting population (ADR-085
seeds included). When those seeds came from a run that trained on that winter, every fold starts from agents that
have seen it, so the fold's winner is not tested on an unseen winter. Found when the fourth run (seeded from the
third run's best three) was about to be checked on 2020-21 to 2022-23, which the third run trained on.
`loso.seeded_saw(plan, seasons)` names those winters; `check_loso` (estimate included) refuses with a message that
names the source run, and the Training page shows the same and disables Estimate and Start. Check an agent of the
source run instead. Folds of winters the seeds never saw are unaffected. Seeds are not dropped from the folds:
that would check another procedure than the run's. The training report's suggested check says the same, and its
suggested population now leaves room for family slots (survivors plus one child per family; it said 6, which a run
with 3 survivors and family slots refuses).
Also: a run started under genome schema 4 (the third run's starting agents) crashed in its second round under the
depth hoar code (`KeyError: 'sp_dh_growth'` when mutating), which broke a promotion check of that run. The loop now
breeds from copies of the survivors and family bests upgraded to the current schema (new genes at their defaults);
the survivors themselves are kept unchanged. In `lab/training`, so no cached prediction is invalidated.

## ADR-098 Training reports and the group check get their own pages, answers first (owner, 2026-10-20)
The owner found Results › Reports hard to follow: a radio button chose between a training report and the group
check and reset to the training report on every refresh; a running group check showed a frozen "starting ..." for
hours though it had finished in 5 minutes (the page did not update itself); the training-run list defaulted to a
promotion check's fold, under an internal id. Now Results holds two pages. **Training reports** lists real training
runs only (folds of promotion checks are hidden, recognised by their case set as well as their name), each by start
time, rounds done, state and best agent, and writes the report as soon as a run is picked (cached for the session);
round, rank and the technical appendix sit in a collapsed box. **Group check** leads with the newest check's four
answers as coloured cards (the same fixed rules as the report) and the forecaster advice, then the downloads and the
full report; a running check's log updates itself every 5 seconds and the answers replace it when it ends; starting
a new check is one box, open only when there is no check yet. Pages have their own address, so a refresh keeps the
page. Only `lab_app` and `lab/services` changed; no cached prediction is invalidated.

## ADR-099 Scoring version 5: weak-layer structure judged on the pit, facets and depth hoar one family (owner, 2026-10-22)
Three studies of version 4 (in the project's shared folder, `lab/analysis/`, 22 Oct 2026: depth hoar misses, sharp
hardness changes, scoring options) found that whether a faceted layer has the "more than one step" hardness change
is close to a coin toss for SNOWPACK away from crusts (its pass or fail is independent of the pit's), and that two
real pits a few days apart keep a "sharp" call only 46% of the time. Judging it on the forecast too turned small,
unpredictable hardness differences into misses and false alarms: a forecast with no weak layers at all scored 31.8
on weak layers, standard SNOWPACK 35.2. Facets and depth hoar also differ only in grain size (SNOWPACK renames at
1.5 mm, observers by eye), so a facets-for-depth-hoar swap at the right depth counted as a miss and a false alarm.
Of three options tried on all 945 cases (standard SNOWPACK and run 4's Hesh Bucco), the owner chose the one that
separates a real forecast from fake ones best (Ben, decision card, 2026-10-22: "Option 2").

Version 5:
- The pit's surface hoar, facet and depth hoar layers go through version 4's structure test (slab above, harder bed
  or the ground below, more than one step of hardness change at top or bottom; unrecorded hardness keeps the class).
  Those that pass are the targets; those that fail keep their class, marked not sharp (`structural(keep=True)`).
- The forecast's layers are taken as they are: their hardness no longer matters to the weak-layer score.
- Families: facets and depth hoar are one (`faceted`); surface hoar is its own.
- A forecast weak layer (presence probability at least 0.5) is a hit when it pairs with a target of its family within
  0.15 relative depth (one to one, nearest first). A left-over forecast layer is a false alarm only when the pit has no
  weak layer of its family, sharp or not, within 0.15; otherwise it is ignored (the pit has that snow there).
  CSI = hits / (targets + false alarms); with no target, 1 / (1 + false alarms), as before.
- Brier events become three, judged the same way: surface hoar, faceted snow and crust. A weak-layer event happens
  when the pit has a sharp layer of that family; an event whose family the pit has only without the structure is left
  out; the forecast's probability is 1 - prod(1 - p) over its layers of the family, whatever their hardness.
- The weak-layer breakdown counts sharp pit layers as observed, finds across the family, and records false alarms
  per kind (`wl_<kind>_false`, kept for every version from now on; older rows fall back to forecast less found).

Checks: on the 945 cases the critical-layer score equals the option-2 study case by case. Standard SNOWPACK: weak
layers 35.2 -> 56.8, overall 52.3 -> 58.2 (57.6 with the old Brier events); Hesh Bucco 37.3 -> 58.6 and 54.2 -> 60.0;
the best fake forecast (every layer facets, or facets over depth hoar) scores 37.9 on weak layers, 18.9 below
SNOWPACK. Depth hoar found by SNOWPACK: 218 of the 244 sharp pit layers (38 under version 4).

What it gives up: the score no longer says whether a forecast told depth hoar from facets (the breakdown still
does), nor which faceted layer is the sharp one (the pit decides that). Runs keep their scoring version (ADR-088):
finished and resumed runs report under the version they started with; new runs, competitions and promotion checks
use 5; stored competitions can be re-scored from their predictions (Leaderboard › Re-score, or `snowagent lab
rescore`); blind-test agents keep the version of their freeze day. Version-5 scores do not compare with version 4.

## ADR-100 Snowfall from the plot's snow depth sensor, as an agent gene (owner, 2026-10-24)
Five training runs tuned SNOWPACK's settings to about +2 points on their training winters and nothing on others (the
full check of Vito Highgrove failed; the fifth run, the first under scoring version 5, overfit). The owner chose to
look at snow depth next (decision card, 2026-10-24: "Snow depth"). The plots' snow depth sensors read within 3 to 6 cm
of the observers' depth on pit days (correlation 0.97 to 0.99, 2015 on), while free-running SNOWPACK drifts from
them: by spring 20 to 50 cm shallow at Goat's Eye and 10 to 25 cm at Simpson, about 10 cm deep at Bow Summit in
October to December. SNOWPACK has a mode driven by measured snow depth, the one operational station runs use. The
owner chose to add it as an agent gene rather than a lab-wide switch (decision card, 2026-10-24: "Agent setting").

The gene `sp_snowfall_source` (block `snowpack_snowfall`, SNOWPACK and hybrid families, genome schema 6), choices
`precipitation` (default, the incumbent) and `snow_depth`:
- The case's observed snow depth readings with QC `ok` are despiked: a reading is dropped when it is further from
  the last kept one than 0.10 m + 0.08 m per hour since, capped at 0.6 m, and the first kept one must be under 0.5 m.
  Station QC passed stuck values (Bow Summit read 2.21 m for days in January 2023), and the engine only adds snow,
  so one such reading would stay in the profile all winter. Then a 3-hour centred running median; gaps up to 48 h are
  interpolated, longer ones hold the last value (the engine stops on a missing HS while driven by it, and holding is
  what it would do), and hours before the first reading are 0.
- The switch is 00 UTC on the day of the last observed hour: a segment shorter than a day writes no profile. Segments
  ending at or before it run with `ENFORCE_MEASURED_SNOW_HEIGHTS = TRUE` and the forcing's HS column; later ones run
  on precipitation without the column. A switch on a pit update day is that update; otherwise it is one more segment
  boundary that carries the state on unchanged (its shared-restart key records the switch instead of a pit).
- In the driven segments `THRESH_RH = 0` and `THRESH_DTEMP_AIR_SNOW = 100` (both [SnowpackAdvanced]). Snowpack.cc
  compSnowFall only accepts a rise in measured depth as snowfall when humidity is above THRESH_RH and air minus
  surface temperature is below THRESH_DTEMP_AIR_SNOW. With the reanalysis longwave (low in storms) the modelled
  surface runs several degrees below the air and the gate refused real storms (Bow Summit, December 2025: the sensor
  rose 83 -> 152 cm and the model stayed near 100). The rain/snow phase PSUM_PH still gates it.
- Coverage: a case whose kept readings cover less than 60% of the hours from the run start to the switch runs on
  precipitation throughout; the run's notes record which source it used. Before 2015 no plot has a sensor.
- Keys verified in the pinned source (SnowpackConfig.cc: ENFORCE_MEASURED_SNOW_HEIGHTS [Snowpack], THRESH_RH and
  THRESH_DTEMP_AIR_SNOW [SnowpackAdvanced], defaults 0.5 and 3.0; Snowpack.cc compSnowFall). The study plots are
  flat units, so the measured-height branch applies (it needs slope <= min_slope_angle). HS is written into the
  forcing file only when the forcing has the column, so default runs are unchanged byte for byte.

The standard model `snowpack-snow-depth` (`lab.genome.NAMED_MODELS`) is the default SNOWPACK genome with only this
gene changed, so it can be compared in competitions like a family default.

Checks: 327 cases with a sensor (2015-16 to 2025-26), scoring version 5, against standard SNOWPACK: overall 56.2 ->
57.5; snow depth error 10.3 -> 8.3 cm; weak layers 51.3 -> 52.2; layering 51.2 -> 51.4; better in 170 cases, worse in
127; better in all 11 winters (2015-16 tied) and 25 of 30 plot-winters; mean gain per winter +1.8 points (bootstrap
95% +1.0 to +2.5). The locked winters 2023-24 to 2025-26 (68 cases): 56.0 -> 57.3, weak layers 57.6 -> 60.1. Nothing
was tuned on these cases (the despiking and coverage limits were set from what snow can do and from one stuck
sensor), so the gain is not a training-winter gain. The lab implementation reproduces the prototype's snow depth to
the millimetre on the cases compared. Write-up: shared folder `lab/analysis/snow-depth-driven-2026-10-24.md`.

Not done here: the site's daily runs still use precipitation; a site change follows only if the owner promotes this.
Side finding for later: the low storm longwave probably also chills the surface of standard SNOWPACK.

## ADR-101 Site agents follow the snow depth sensor like the lab (2026-10-24)

Context: the site's experimental agents (ADR-084) applied the physics genes but not `sp_snowfall_source` (ADR-100),
so an agent sent to the site with snowfall from the sensor would have run on precipitation under its own name. The
daily update already collects the plots' snow depth (FTS360, the `hs_check` stations of config/plot_forcing.yaml) and
the site shows it beside the model.

Decision: `ops.site_agents.run_agent_season` runs such an agent as the lab does, with the same rules
(`lab.agents.snowpack.snow_depth_forcing`, shared): per hour the first `hs_check` station with a QC-ok reading (the
lab's weather ingest picks the same way, ADR-056); despiked, smoothed, gaps bridged; a run driven by it from
snow-free to the switch, then a precipitation run from that state to the season's end (now, for the live season).
The switch is 00 UTC of the last reading's day, a day earlier when that leaves under 6 h (the second run must write a
profile; the site writes one every 6 h). With too few readings (coverage under 60%) or in a reanalysis-only season
the agent runs on precipitation. The output records which (`snowfall`), and the forcing hash covers both runs.

Check: Goat's Eye 2024-25 in the container, standard SNOWPACK vs the standard model with the sensor: daily snow depth
against the sensor, mean absolute error 24.0 -> 7.7 cm over 229 days; same profile count; mid-season runs switch at
the expected 00 UTC. Nothing changes on the site until an agent with this setting is sent there; standard SNOWPACK
and other agents run as before.

## ADR-102 The site's SNOWPACK takes its snowfall from the snow depth sensor (owner, 2026-10-24)

Context: the lab's standard model with snowfall from the plot's snow depth sensor (ADR-100) beat standard SNOWPACK
in the owner's own competition on his machine (competition-20261024T134445Z-aeeaf7, all 945 cases, scoring version
5): 58.6 vs 58.1 overall; on the 340 cases from 2015-16 on 56.8 vs 55.2, better in 9 of 11 winters (2015-16 tied,
2022-23 -0.6) and 25 of 32 plot-winters, mean gain per winter +1.7 (bootstrap 95% +0.8 to +2.6), the locked winters
2023-26 56.9 vs 55.7, snow depth error 8.3 vs 10.2 cm; identical before 2015 (no sensor). Nothing in it is fitted to
these cases, so every winter is held out (Principle 3). The owner chose "Main forecast" on the card: the site's
SNOWPACK follows the sensor, with the previous standard kept beside it to compare.

Decision (`web.build`, `SNOWFALL_SOURCE = "snow_depth"`; a site choice, so not in config/plot_forcing.yaml):
- Seasons with measured weather (station or live) run the free run driven by the plot's measured snow depth (the
  `hs_check` stations, first QC-ok reading each hour, despiked and smoothed by the lab's rules,
  `snow_depth_forcing`) from snow-free to 00 UTC of the last reading's day (a day earlier when under 6 h remain),
  then on precipitation from that state (`engine.column.run_span`). The driven part uses the lab's settings
  (`ENFORCE_MEASURED_SNOW_HEIGHTS`, `THRESH_RH = 0`, `THRESH_DTEMP_AIR_SNOW = 100`, ADR-100).
- Pit updates (ADR-038) work as before; a continuation from an update before the switch is again driven by the
  sensor up to the switch (`learn.steer.steered_run` with `hs`, `switch`), as the lab's steered agent does.
- Forecasts start from the daily states of that run and run on GFS precipitation as before; forecasts already
  stored as issued stay as they were (ADR-054).
- Too few readings (under 60% of the hours to the switch) or a reanalysis-only season: precipitation, as before.
  The season file says which (`snowfall`), and its run id hashes both runs' forcing and settings.
- The previous standard (precipitation, with pit updates) is built beside it for seasons where the sensor drove the
  run: `nowcast_precip`, `daily.hs_model_precip`, pit scores `nowcast_precip`; the page offers it as the weather
  input "Previous standard: snowfall from precipitation" and as a dashed line in the depth chart.
  The reading and switch helpers moved from `ops.site_agents` to `baseline.snow_depth`, since the site build is
  inside the lab's code hash and must not import `ops/` (ADR-080).
  `build_season(..., snowfall_source="precipitation")` gives the previous output byte for byte (checked on Goat's
  Eye 2024-25 against `main` before this change).

Check (Goat's Eye 2024-25, built in the container): pit-updated nowcast at the 5 pits, depth error 6.6 vs 10.1 cm,
grain agreement 0.67 vs 0.61, boundary F1 0.27 vs 0.20, hardness difference 0.64 vs 0.73 steps. The build takes
about 1.7 times as long per sensor season (the comparison run). The live season (Bow Summit 2026-27) and two
forecast issues ran from the driven states without errors.

## ADR-103 Weak layers SNOWPACK forms in snow since the last pit count as unlikely (2026-10-25)

Context: five training runs showed that retuning SNOWPACK's settings has run its course (about +2 points on training
winters, nothing on others), and the owner asked to start changing the model itself (2026-10-25). Where standard
SNOWPACK with the snow depth sensors (ADR-100) loses most is the weak-layer score, and most of that loss is false
alarms. Splitting its forecast weak layers (probability 0.5 or more) in 945 cases by where they sit: in snow that
fell since the case's last visible pit there were 1384, of which 56 matched a pit weak layer and 763 had no pit weak
layer of their family near them (0.15 relative depth); in older snow 864 matched and 719 were false alarms. SNOWPACK
facets new snow far more than the pits show. The temperature profiles point to why: against the pits' measured
temperatures (859 cases), the model's gradient over the top 30 cm has a median of 21 to 35 K/m (sensor era, before)
where the pits show 0 to 4 K/m, and its surface is 5 to 9 degC colder, so new snow passes the 5 K/m faceting
threshold of the metamorphism scheme early. Two physics changes aimed at that cause did not beat it on a sample of
237 cases: the existing surface genes (stability scheme MO_MICHLMAYR or NEUTRAL, +15 W m-2 longwave, roughness
0.01 m) scored -0.4 to -1.6 points, and a test build moving the rounding/faceting threshold to 7.5 or 10 K/m -0.3
and 0.0. So this change works on the output: it calibrates how sure the agent is of a layer, from what the pits
showed, and adds no layer or property.

Decision: a SNOWPACK-family output gene `sp_new_weak_factor` (block `snowpack_new_weak`, genome schema 7, range
0.2-1, default 1 = unchanged) multiplies the presence probability of facets, depth hoar and surface hoar whose
middle is higher above the ground than `NEW_SNOW_FRAC` = 0.9 x the snow depth of the season's latest visible pit
with layers (`lab.agents.snowpack.new_snow_floor`; 0.9 because the old snow settles under the new). Cases without
such a pit are unchanged. The layers stay in the profile with their grain and hardness; only their probability
drops, and a weak layer under probability 0.5 does not count as forecast in the critical-layer score (ADR-099). The
prediction metadata counts the lowered layers (`new_snow_weak_layers`) and its limits name the rule. It changes no
engine run, so agents differing only in it share the engine profile, and older genomes behave as before (missing
gene = 1). The hybrid's engine member keeps 1, and the site's agents draw SNOWPACK's raw layers as before (output
genes do not apply there, ADR-084). The standard model `snowpack-new-snow-check` is `snowpack-snow-depth` with the
factor 0.4 (probability 0.7 x 0.4 = 0.28).

Choice of rule (offline re-score of the 945 predictions of `snowpack-snow-depth`, 2026-10-25): probabilities from
0.1 to 0.45 for the lowered layers all gave +2.46 points (the score only asks whether a layer is above 0.5); leaving
surface hoar out gave +2.37; also lowering surface hoar in old snow gave +2.58 overall but only +1.07 on the locked
winters, so it was not taken. The 0.9 share was not tuned.

Check (cloud competition of `snowpack-snow-depth` and `snowpack-new-snow-check`, all 945 cases, scoring version 5,
2026-10-25): overall 58.3 -> 60.8 (+2.46, standard error 0.20; standard SNOWPACK on precipitation is 57.7); weak
layers 57.0 -> 65.9; snow depth and layering identical, uncertainty 65.8 -> 65.9. Better in 299 cases, worse in 136,
the same in 510; better in 26 of 28 winters (worst 1998-99, -0.2) and 57 of 66 plot-winters, mean gain per winter
+2.4 (bootstrap 95% +1.8 to +3.0); Bow Summit +1.7, Goat's Eye +3.0, Simpson +4.6; from 2015 on +3.5, before +1.9.
The locked winters 2023-26 (68 cases): 57.3 -> 59.3, weak layers 60.1 -> 67.3. Pit weak layers found: facets 725 ->
705, depth hoar 219 -> 218, surface hoar 63 -> 56 (28 fewer); false alarms: facets 1339 -> 691, depth hoar 205 -> 96,
surface hoar 154 -> 126 (785 fewer). `snowpack-snow-depth` scored exactly as in the run before this change on every
case, so the default path is unchanged. The full-run gain equals the offline re-score's.

Caveat: the rule was found by looking at all 945 cases, the locked winters included, so they are not a clean test
of it. It has no fitted number that matters (any probability from 0.1 to 0.45 scores the same; 0.9 untuned) and it
gains in 26 of 28 winters, so it is unlikely to be luck, but the clean test is the owner's run on his machine and
this winter's pits. The gene is evolvable, so training runs can move it.

## ADR-104 The site marks weak layers in snow since the last pit as unlikely (owner, 2026-10-25)

Context: the new-snow check (ADR-103) was confirmed in the owner's own competition on his machine
(competition-20261025T131525Z-c58ad1, all 945 cases, scoring version 5): 60.9 for `snowpack-new-snow-check` vs 58.6
for `snowpack-snow-depth`, snow depth and layering identical. The owner chose "Add it" on the card "Show the new-snow
check on the public site?". The site draws SNOWPACK's raw layers and has no layer probabilities (ADR-084); its only
weak-layer mark is the grain-form flag (bit 2: FC, FCxr, DH, SH, the same forms as the lab's facets, depth hoar and
surface hoar).

Decision (`web/app.js`, display only): on the main forecast (weather input "Measured weather (nowcast)" and the GFS
forecasts) a weak-layer-flag layer whose middle is higher above the ground than `NEW_SNOW_FRAC` = 0.9 x the snow depth
of the latest pit with layers is marked unlikely (flag bit 4): drawn faded with a dashed outline, "unlikely (new
snow)" in the tooltip and the table, counted in the profile's summary line, and the pit used named in its trace line.
The pit's depth is its recorded HS, else its top layer's height, as the lab's `pit_snow_depth`. Which pit: a forecast
uses any pit before its issue time (as the lab's cases); a nowcast uses a pit once its pit update has run (00 UTC the
next day, ADR-038; the profile at that hour is still from before it), so the profile shown at a pit's own time never
uses that pit. A season without such a pit is unchanged. Not applied to the comparison inputs ("without pit updates",
"Previous standard") or to experimental agents, whose genomes predate the gene (ADR-084).
The rule runs in the page on the season file's pits, so the site data format, the stored as-issued forecasts
(ADR-054), the pit scores and the lab's prediction code hash are all unchanged, and every season shows it without a
rebuild. The share 0.9 is checked against the lab's constant by `tests/unit/test_web_new_snow.py`, which runs the
rule's block of `app.js` in node.

Check (the site's 2025-26 data, nowcast nearest each pit): at the 10 pits with an earlier pit that winter, 20 of the
89 weak-layer-flag layers are marked unlikely, at 7 pits (Bow Summit 4, Goat's Eye 2, Simpson 1). At 6 of those 7
the observers recorded no facets, depth hoar or surface hoar in the snow since the earlier pit; at Bow Summit on
2026-03-04 they did (two facet layers and surface hoar), and the check marked the model's 4 facet layers there unlikely all the same.

## ADR-105 Standard models can enter the blind test (2026-10-25)

Context: the new-snow check (ADR-103) was found by looking at the same 945 cases it was then scored on, the locked
winters included, so no lab winter is a clean test of it; the owner's own run confirmed it on those cases (ADR-104).
The blind test (ADR-086, ADR-090) is the one test nothing can leak into, but it froze only agents of training runs,
and `snowpack-new-snow-check` is a standard model (`lab.genome.NAMED_MODELS`), not a run's agent. No pit of 2026-27
existed when this was written.

Decision: Training › "Blind test on this winter" also offers "Or a standard model": any of `NAMED_MODELS` (standard
SNOWPACK itself is the comparison and is not offered), frozen with `lab.services.blind_test.standard_entry_record`.
The entry is the same record as an agent's (genome, code, scoring version, freeze time) with an empty source, since
no training run made it; it counts against the winter's five places and is permanent like any other. The daily
scoring (ADR-090) treats it like any frozen agent: on pits dug after the freeze, beside standard SNOWPACK. The entry
format (`BlindEntry`, `SiteAgentSource`) is unchanged; the app lists such an entry as "standard model". No prediction
module changes, so the lab's code hash is unchanged.


## ADR-106 Reanalysis precipitation takes its plot's own factor, not the gauge's (2026-10-25)

Context: after the new-snow check (ADR-103) the next change was looked for where `snowpack-new-snow-check` still loses
points (945 cases, scoring version 5). Layering (54.0) is close to what the pits allow: the engine's grain types were
recorded on every scoring slice, and in old snow the mismatches (pit rounds or depth hoar drawn as facets, pit facets
drawn as rounds or depth hoar) mostly repeat the last pit's call, which the pit restart (ADR-038) copies; the last pit
at the same relative depth agrees with the new pit on 61.9% of old-snow slices, the model on 64.7%. Copying the last pit
as it is (the persistence agent) scores layering 56.4 where that pit is 7 to 14 days old, the model 56.9 on the same
cases. Grain classes from other sphericity and grain-size thresholds lowered agreement. Snow depth has more room: the
model's error is 9.5 cm, while pit and plot sensor depths differ by 5.2 cm at the pit time (167 pits). Its largest bias
is at Goat's Eye before 2015-16: -8.9 cm (72-hour cases -12.2 cm). There the lab's cases have no gauge record and take
ERA5 precipitation (cell at 2004 m, 276 m below the plot), and `engine_forcing` multiplied every measured hour by the
plot's `psum_factor` 0.9, which ADR-038 chose for the Sunshine gauge (over-catch, 2015-26 station forcing). Bow Summit's
lab cases also take ERA5 until its gauge record, with its 1.15 (ADR-024), and are unbiased (+0.6 cm before 2015). The
training runs' agreement on more snow at Goat's Eye (x1.12, 2026-10-08) came from this: the gene also raised the gauge
hours of later winters.

Decision: a physics choice gene `sp_era5_precip` (block `snowpack_era5_precip`, genome schema 8): `gauge_factor`
(default, unchanged) or `era5_factor`, carried by SNOWPACK agents and the hybrid's engine member. With `era5_factor`,
hours whose precipitation source is an ERA5 cell take the plot's `era5_psum_factor` (config/plot_forcing.yaml) instead
of `psum_factor`; the plot's precipitation gene multiplies both and GFS hours stay raw. Goat's Eye 1.3; Bow Summit and
Simpson keep 1.15, so only Goat's Eye changes. The standard model `snowpack-era5-fix` ("SNOWPACK with sensors, new-snow
check and snowfall fix") is `snowpack-new-snow-check` with `era5_factor`. Site agents (`ops/site_agents.py`) do not read
the gene: the site's winters take precipitation from the gauges and new snow from the sensors. A schema version changes
every genome's hash, so the new-snow check frozen for the 2026-27 blind test under schema 7 has another id than the same
model built now; `lab.services.blind_test.frozen` also gives each entry's id under the current schema (`same_as`), which
the Training page and `freeze` use, so it still counts as frozen and cannot take a second place.

Choice of 1.3 (cloud, the 275 Goat's Eye cases of 1998-99 to 2014-15, every measured hour ERA5's, so the existing
`sp_precip_mult_goat` gave the same forcing; nothing else changed from `snowpack-new-snow-check`): factors 0.9 (now),
1.0, 1.1, 1.2, 1.3 and 1.35 (the gene's limit) scored 58.97, 59.63, 60.47, 61.37, 61.61 and 61.75; depth bias -8.9,
-7.6, -6.3, -5.0, -3.8 and -3.2 cm (mean error 11.3 cm now, 9.0 cm at 1.3); the next-pit cases' bias crosses zero at 1.3
(+0.1 cm) while the 72-hour cases stay low (-7.3 cm). Leave-one-winter-out picked the top of the range in all 16 folds,
with the score flat from 1.2; 1.3 is taken where the next-pit depth is unbiased rather than at the edge of the range.
1.3 against 0.9: +2.64 points, better in 178 cases and worse in 97, better in 14 of 16 winters (2014-15 38.3 -> 61.5;
without it +2.1); layering 54.0 -> 55.3, weak layers 66.2 -> 67.3, uncertainty 62.4 -> 65.4.

Check (cloud competition of `snowpack-era5-fix`, all 945 cases, against `snowpack-new-snow-check` of the ADR-103 run,
2026-10-25): leaderboard 60.96 -> 61.92 (case mean +0.81, standard error 0.15; robustness 62.5 -> 64.9); snow depth 61.0
-> 62.7, layering 54.0 -> 54.4, weak layers 65.9 -> 66.3, uncertainty 65.9 -> 66.8. Depth error 9.5 -> 8.8 cm, bias -2.6
-> -1.1 cm; Goat's Eye before 2015-16 11.3 -> 9.0 cm, bias -8.9 -> -3.8 cm. Better in 199 cases, worse in 112, the same
in 634: every Bow Summit and Simpson case scored exactly as before, and 36 of Goat's Eye's 127 later cases moved a
little (+0.16 on average over the 127; ERA5 hours filling gauge gaps). Better in 22 of 28 winters, worse in 2 (2003-04
-0.09, 2010-11 -0.25), the same in 4. The locked winters 2023-26: 59.28 -> 59.39.

Caveat: 1.3 was chosen on the cases it is scored on. ERA5 short by about a quarter at a plot 276 m above its cell is
plausible (orographic enhancement the reanalysis's smooth terrain lacks) but it is a fitted number. The 72-hour cases
stay biased low at both plots (Goat's Eye -7 cm, Bow Summit -3 cm before 2015), a separate question.

## ADR-107 The site is published from a `site` branch that Netlify deploys (owner, 2026-10-27)

Context: the daily update deployed the site with the Netlify connector's deploy-site command (ADR-045). The update
runs unattended at 07:05 Mountain time, and the cloud session's safety check refuses that production deploy unless
the owner types "deploy" in the thread that day. The permission rules in `.claude/settings.json` (since 2026-10-02)
and the owner's standing permission in the scheduled task's prompt (2026-10-26) did not change that (2026-10-27).
Pushing to the repository is allowed.

Decision (owner's choice, 2026-10-27): `snowagent update publish` runs the deploy check (ADR-045, ADR-047) on a copy
of `web/` and, only when it passes, force-pushes the copy as one commit with no parent to the branch `site`. The
Netlify site is linked to the repository with `site` as its production branch, so Netlify publishes each push; it
reads `netlify.toml` at the branch's root, the same file as `web/netlify.toml`. The branch holds one commit, so the
repository does not keep about 100 MB of site data a day (earlier copies are no longer referenced). The copy takes
every file of `web/` except hidden ones (a command-line deploy leaves `.netlify/` in the folder it deployed), so a
new page such as `pit/` is published without changing the command. The connector's deploy-site route stays for a
person's own deploy; the next push to `site` replaces it. A `netlify.toml` at the root of the other branches
cancels any Netlify build of them (`ignore = "exit 0"`), so linking the wrong branch by mistake, or a pull request,
cannot publish the repository's own files in place of the site.


## ADR-108 New sites outside Banff: Parker Ridge (Jasper) and Fidelity (Rogers Pass) (owner, 2026-11-02)

Context: the owner asked (2026-11-02) whether models can be built for Parker Ridge in Jasper and the Fidelity study
plot in Glacier National Park, and said to start building before the pits arrive (Parker Ridge pits expected in
a couple of weeks; none yet for Fidelity). The owner's "NOAA through the wx actuals app" is the GOES satellite
(LRGS) feed in the Rockies Weather Explorer: live readings only, and no Glacier stations on it, so it supplies no
history. Overfitting to the three Banff plots is the owner's main concern, and new plots in other snow climates are
the cleanest out-of-sample test of what was tuned in Banff.

Data found (2026-11-02):
- Parker Ridge: the Big Bend station (FTS360 agency 450, `BIG BEND 2125m`, 52.178 N 117.073 W, 2.9 km from the
  plot) is a full plot station in the same FTS360 feed as Banff: air temperature, humidity, wind, a cumulative
  gauge (`Precip`), snow depth (`SD`), a new-snow board, snow temperatures. Hourly from 2018-11-20 (readings at :58
  until 2019-02-05). Tangle Ridge (3009 m) adds ridgetop temperature, humidity and wind from 2020-03. The plot is
  located from the owner's map marker (2026-11-02): 52.19587 N 117.10408 W, 2010 m, 2.9 km north-west of Big Bend
  and 115 m below it. The snow depth check is Big Bend's sensor, the nearest one.
- Fidelity: not in FTS360. The Avalanche Canada weather API (README §6) has station 93 (FID_60, 1905 m) hourly from
  2023-05 (temperature, snow height, precipitation; some months part-missing). Its humidity field repeats the air
  temperature or reads 0-6 %, so humidity comes from Round Hill (station 99, 2100 m, 0.5 km away). The long
  Fidelity record would have to come from the Rogers Pass team.
- Both plots are outside the Banff ERA5 box (50.5-52.0 N, 117.0-115.25 W).

Data problems found and handled (flag, don't delete):
- From 2021-11-21 to 2023-06-12 the FTS360 copies of Big Bend and Tangle Ridge carry whole numbers only and almost
  nothing below zero: temperatures lost their sign (December means of +15 deg C). Those temperature readings are
  written as missing in the converted table and every hour is listed in the station's note
  (`data/interim/new_sites/stations/<key>/<key>.json`; Big Bend 13 113 h, Tangle Ridge 13 086 h); ERA5 fills them.
  Humidity, wind, snow depth and the gauge total in those months are whole numbers but cannot lose a sign, and
  are kept. Rule: a 3-day window of at least 24 readings, at least 80 % whole numbers and under 10 % negative
  (normal records have decimals on ~90 % of readings).
- Big Bend's gauge climbs ~40 mm a day for weeks in October 2024 and June 2025 (a drift, not snow). The baseline
  assembler's existing daily plausibility check against ERA5 (four times the usual ratio and over 15 mm) replaces
  such days.

Decision:
- New sites live apart from Banff so nothing in Banff changes: plot recipes in `config/new_sites.yaml` (same layout
  as `config/plot_forcing.yaml`, factors all 1.0, nothing tuned); stations in new config sections
  (`fts360_new_sites`, `avcan_weather`) that the daily update does not read; ERA5 for a `north_west` box
  (50.9-52.5 N, 118.1-116.6 W) in `data/interim/era5_north_west`; converted station tables with the Banff
  FTS360 column names in `data/interim/new_sites/stations/`, which `load_station` and the baseline assembler
  read unchanged. Raw files are archived like Banff's (`archive/fts360/<key>/`, `archive/avcan_weather/`) so a
  checkout without the FTS360 credential (the Mac) can rebuild them with `--offline`.
- The code is in a new package `snowagent.newsites`, outside the lab's prediction code hash (`CODE_EXCLUDE`); no
  hashed module imports it (a test checks). The Banff code hash and engine-files hash are unchanged
  (`1ac18aaf...`, `cfcb86cb...`), so the owner's training cache stays valid. If a new site joins the lab, the
  package comes back into the hash.
- `snowagent baseline --plot-config config/new_sites.yaml` runs SNOWPACK at the new plots (station-first forcing,
  ERA5 fill) and scores it against the plot's own snow depth sensor.
- Pits: `config/observations.yaml` lists `parker_ridge` and `fidelity` as study plots with folder aliases, so a pit
  filed under `profiles/<season>/Parker Ridge/` (or `Fidelity/`) is read like a Banff pit and carries the new key.
  The lab skips such records as not one of its sites (`not_a_lab_site:parker_ridge`), so the Banff cases do not
  change; the baseline scores them. The site's upload form still offers only the Banff plots (its code is in the
  hash), so a batch of new-site pits is filed into the folder directly. Fidelity is in British Columbia: whether its
  pit times are written in Mountain or Pacific time is to be checked when its first pits arrive (the intake reads
  times without a zone as MST for every plot).
- First use, once pits arrive: an out-of-sample test of the Banff-tuned model with Banff settings unchanged. Training
  on the new sites, putting them on the public site, or adding them to the daily update are each the owner's call.

Verification (2026-11-02, uncorrected baseline, plots as configured, nothing tuned; snow depth only, no pits yet):
daily HS against the plot's sensor (Big Bend for Parker Ridge, 2.9 km away and 115 m higher). Parker Ridge, eight
winters 2018-19..2025-26: MAE 12.5, 9.0, 7.5, 17.9, 8.3, 5.8, 8.2, 25.5 cm (mean 11.8 cm, bias -5.8 cm); 2021-22
runs mostly on ERA5 temperature (sign-lost readings); 2025-26, a deep winter, falls behind in the December and March
storms and melts early (peak 143 vs 188 cm). Fidelity, 2023-24..2025-26: MAE 10.7, 14.8, 12.5 cm (mean 12.7 cm, bias
+3.5 cm), peaks within 3 cm each winter (240/243, 283/284, 390/392 cm). For scale, the Banff plots' held-out HS MAE
was 16-18 cm uncorrected and 12-13 cm with their snowfall factors (ADR-024, ADR-038). Write-up for the owner:
`/mnt/project-files/lab/analysis/new-sites-first-runs-2026-11-02.md` (project files).

Open: whether Rogers Pass can share Fidelity's long record; Fidelity's exact plot location (placed at the station);
pits for both plots.

## ADR-109 The Snowpack Translator reads a spoken observation with a fixed word list (owner, 2026-11-14)

Context: the owner asked (2026-11-14) for the Snowpack Translator to take verbal input and build a snow profile that
exports as a PDF in the Snow Scope and Propagation Labs style, and to turn spoken weather and conditions into a
satellite text message on an iPhone. He supplied a Snow Scope profile and six screens of its phone recorder as the
layout reference, and said the tool is used mainly on a phone. His standing requirements for the Translator
(2026-10-27) still hold: no AI deciding layers, installs on a phone, works with no signal.

Decision:
- Words to text is the phone's job. The page is a text box: the keyboard microphone dictates into it, and that
  works offline on recent iPhones. A home-screen web app on iOS has no Web Speech API (WebKit bug 225298), so
  live listening is used only where the browser offers it, and never required.
- Text to observation is a fixed vocabulary, not a model (`web/pit/js/parse.js`): keywords split the sentence
  (layer, temperature, test, site and weather fields), a phrase table maps hardness, grain forms and their common
  mis-hearings ("for fingers", "faucets"), and anything left over is reported as "not understood", never guessed.
  Nothing is added until the observer taps Add, and the reading is shown first. This keeps principle 1: the page
  records what the observer said; it does not infer structure.
- One observation model (`model.js`) stores depths below the surface with a `ref` of height or depth, so heights
  from the ground (the recorder's convention and the default) and depths give the same profile. In height mode a
  corrected HS keeps the spoken heights; an HS below a recorded height is refused.
- One display list draws the screen (SVG) and the PDF (`draw.js`). The PDF is written directly with the base-14
  Helvetica fonts: no library, nothing to fetch, about 20 kB. Bars can grow from the right (the recorder and the
  owner's own profiles) or the left.
- Yellow flags are the Jamieson and Schweizer (2005) checklist counted per layer boundary from what the observer
  entered: grain size over 1 mm, softer than 1F, persistent grain type, size difference over 0.5 mm, hardness
  difference over one step, 20 to 85 cm deep. It is a count of structure, shown with the decision-support label.
- The satellite text is composed, not sent: Canadian observation shorthand, kept to plain SMS characters with a
  160-character count, handed to Messages through an `sms:` link. Messages sends it, by satellite when the phone
  has no signal (iPhone 14 or later, iOS 18 or later). A web page cannot reach the satellite link itself.
- Everything stays on the phone (browser storage, no server, no upload). CAAML 6.0.3 is the hand-off, the same
  shape the photo page writes; the daily update does not read it yet, so no data contract changes.

Consequences: the word list has to be widened when observers say things it does not know; the "not understood"
lines and `tests/unit/test_pit_voice.py` are where that shows. Dictation accuracy in wind is the phone's; the
sheets give a typed route for every field. The satellite hand-off needs a field check on the owner's iPhone.


## ADR-110 CAAML v6 snow profiles are read exactly, including the Snowpack Translator's (owner, 2026-11-14)

Context: the owner moved the Snowpack Translator out of this repository into its own (benfirth-parks/snowpack-translator,
2026-11-14): "the only connection between these two would be the profiles that are generated from this app be put
into the snowpack app". The Translator sends each profile's CAAML 6.0.3 to the site's observation upload (ADR-037),
but the observed set read only CAAML v5 (ADR-048) and listed v6 as kept, not read. Snow Scope exports v6 too.

Decision: `obs.caaml.parse_caaml_v6` reads CAAML v6 SnowProfileIACS (namespace `.../SnowProfileIACS/v6[.x]`) into
the same record as the v5 parser, with provenance `structured:caaml_v6` and confidence exact; `xml_kind` returns
`caaml_v6`, and the inbox files it as `filed_exact`. The reader also accepts two deviations of the Translator's export
from the schema: test results directly under the test instead of under `failedOn`, and a `locRef` without an
`ObsPoint`. Other CAAML versions stay kept and not read. No v6 file is in `profiles/` today, so the observed set and
the verification numbers do not change until one arrives.


## ADR-111 Profile times from 2026-11-01 are Alberta Time, UTC-6 (owner, 2026-11-15)

Context: profile exports carry no zone designator, and the owner confirmed on 2026-09-30 that they are in MST, so
`config/observations.yaml` reads them as fixed UTC-7. Alberta moved to Alberta Time, UTC-6 all year, on 2026-11-01.
Asked whether the exports now use local time or still MST, the owner answered "local time, now UTC-6".

Decision: `obs.localtime` reads a time written in the configured MST zone as UTC-6 when its local date is on or after
2026-11-01, and as UTC-7 before. Every place that turns an export's local time into UTC, or a UTC time back into the
observer's local date (inventory, observed set, CAAML without an offset, inbox upload dates, pairing and season
summaries), goes through it. Each observed record's `time_zone` names the zone actually used. A fixed date, not
`America/Edmonton`, so results don't depend on the machine's time-zone data and earlier observations keep exactly the
offset they were processed with. No 2026-27 profile is in `profiles/` yet, so the observed set and the verification
numbers are unchanged.

## ADR-112 SnowpackBC, an outside SNOWPACK forecast, is saved daily and scored in the blind test (owner, 2026-11-18)

Context: the owner asked how snowpackbc.com could fit the project. It runs SNOWPACK through the AWSOME framework
(gitlab.com/avalanche-warning, AGPL-3.0) for Banff, Rogers Pass, Whistler and the Mt St Anne area: station runs on
measured weather (Bow Summit, Lookout, Bosworth, Fidelity, among others) and runs on a 2-3 km weather-model grid,
about two days ahead, every 6 hours. Its map data and full layered profiles come from an open, unadvertised data
service (`/nivix/xs`), with no terms of use and no named operator. It keeps only the season in progress (from
2026-10-04) and replaces its forecast part every run, so it cannot join the 945-pit competitions, and what it
issued is lost unless it is saved the same day (research report
/mnt/project-files/lab/analysis/snowpackbc-dashboard-2026-11-18.md). The owner chose (2026-11-18, "yes, lets do
that") to save its forecasts daily and score them against this winter's pits beside the frozen agents, and to keep
them off the public site. A source not in README §6 needs the owner's OK (CLAUDE.md); that was it, and README §6
now lists it.

Decision:
- `update fetch` saves one snapshot a day (`ops.snowpackbc.fetch_snapshots`; a point saved less than 6 h ago is not
  asked again) of six points: the station runs at Bow Summit, Lookout (for Goat's Eye; the station is 360 m above
  the plot) and Fidelity (saved only: Fidelity has no lab plot or pits yet), and the grid point within 3 km of each
  Banff plot with the closest elevation (Simpson's is 185 m low, the nearest it has). Each is one request for the
  flat-field grain form, hardness, density and grain size over the last 3 days and the forecast beyond. The answer
  is stored unchanged (gzip) in `archive/snowpackbc/<season>/<run>/<location>/<time>.json.gz`, with URL,
  retrieval time and sha256 in `index.jsonl` (README §6: raw unchanged, source logged). About 100 KB a day. A
  failed point is an info warning, never a failed step: this is a comparison, never a model input.
- `update build`'s blind test scores two outside competitors, "SnowpackBC station runs" and "SnowpackBC
  weather-model grid", on the same next-pit and 72-hour cases as the frozen agents, under the current scoring
  version, on pits after the first snapshot, beside standard SNOWPACK on the same cases. As issued: a snapshot
  counts for a case only if it was saved by the case's as-of time (a `next_pit` case: by the pit time, since our
  agents get measured weather up to the pit there), and at most 72 h before it. Its profile at the pit (its last
  forecast step when the pit lies beyond its two-day reach, the gap recorded as `profile_lag_h`) goes through
  standard SNOWPACK's own output step (layer merging, presence, depth spread; `FixedEngineResult`, the reuse path),
  so the two differ only in the run. A case with no usable snapshot is not scored, rather than counted as a miss:
  that gap is ours. Rows go to the same append-only `archive/blind_test/<season>/scores.jsonl`; results under
  `outside` in `blind_test.json`, shown on the lab app's Training page under the frozen agents. It uses none of
  the five freezes.
- Not on the public site, and none of their code is copied (AGPL): we read their published data only. Asking the
  operator remains open (no contact found); the fetch identifies itself as a daily research client.
- The new module is in `ops/`, outside the lab's prediction code hash: no cached prediction is invalidated.

Consequences: the first comparison of our SNOWPACK setup with an independent operational one on unseen pits. Its
forecast reach (about 48 h) is shorter than our 72-hour cases, so in those it is held at its last step; its station
runs started 2026-10-04, three weeks after the first snow. If the site closes or changes its data format, the
snapshots stop with an info warning and what was saved is still scored.

## ADR-113 A weighing gauge that stops reporting while snow falls is flagged suspect and filled (2026-11-18)

Context: the owner asked why the precipitation-only model ("Previous standard") shows no snow at Bow Summit this
winter. The Bow Summit AB Env weighing gauge (`bow_summit_precip_ab_env`, `PC`) was emptied at its autumn service on
2026-10-21 (763 -> 200 mm, flagged bad as a reset) and has read exactly 200.0 mm every 15 minutes since 2026-10-22
19 UTC, while the depth sensor on the same mast (`SD`) went from 1 to 19 cm and the Bow Summit station's sensor
from -2 to 20 cm. The feed is current; the gauge reports no catch. QC accepted each flat hour as a measured 0 mm, so
no fill applied and the model saw no precipitation for four weeks. The main forecast takes its snowfall from the
depth sensor (ADR-102) and was unaffected. The same thing, shorter, followed the January 2026 emptying (exactly
200.0 for 6 days).

Decision: `ingest.fts360.stuck_gauge_hours` marks a gauge's hourly increments `suspect` over a run of at least 48
consecutive zero increments when the station's own snow depth (QC ok) gains at least 10 cm over the run: median of
the run's last 24 h minus median of its first 24 h. Start-to-end medians, not the largest swing: Sunshine's depth
sensor swings 20-30 cm from day to day, and a largest-swing rule marked eight quiet Sunshine spells (the snow pillow
showed no gain in them). Across every gauge-season in the record (Bow 2016-03 on, Sunshine 2015-08 on, API files
plus logger exports) the rule marks one run only: Bow Summit 2026-10-22 19 UTC to now (642 h). `baseline.assemble`
fills suspect gauge hours with the reanalysis (ERA5, or the GFS day-1 composite in the live season) times the
gauge's usual catch ratio, as it does for implausible gauge days, and writes a forcing note; the plot factor
(ADR-024) applies on top as before. Raw files are unchanged (flag, don't delete). The lab's canonical weather keeps
a suspect value with its flag when no other station is ok (ADR-056), so lab precipitation values are unchanged.

Consequences: the precipitation-only model at Bow gets snowfall again while the gauge is stuck, from GFS, which ran
too dry here (ADR-040), so it will likely stay shallow. A stuck gauge with no depth gain (a dry spell, or snowfall
that settles as fast as it falls) is not caught; nor is a stuck gauge at a station without a depth sensor. The
flag clears itself once the gauge moves again, but the stuck run stays flagged. Both files are in the lab's
prediction code hash, so cached lab predictions are recomputed on their next run; no stored case changes.

## ADR-114 The site shows a season timeline of every simulated profile (owner, 2026-11-18)

Context: the owner chose item 1 of the SnowpackBC product review (`lab/analysis/snowpackbc-product-review-2026-11-18.md`):
a picture of the whole season's layers per plot, like SnowpackBC's season view, with pit days marked. SnowpackBC's
viewer is AGPL, so none of its code is used.

Decision: a new card "Layers through the season" on the site page, drawn in the browser (`renderTimeline` in
`web/app.js`) from the season file the page already loads: one column per simulated profile (6-hourly, daily in
ERA5 seasons), height above ground up, IACS grain colours. It shares the snow depth chart's time axis and side
margins so the two line up. Observed pits with layers are drawn as outlined strips of their own layers at the pit
time, with a marker above. It shows the run the weather input names (main forecast, without pit updates, previous
standard, or an experimental agent); for GFS forecast inputs it shows the main forecast. On the main forecast the
new-snow check (ADR-104) fades unlikely weak layers, using for each column the pit a nowcast at that time could
know of. Hover shows the layer; a click opens that time's profile or that pit. Canvas, not SVG: a season has about
1,100 columns of 10 to 30 layers.

Consequences: no new data, no rebuild and no change to `snowagent.web.build`; the site data contract is unchanged.
Display only: scores, stored forecasts and the lab's prediction code hash are unchanged.

## ADR-115 Forecaster notes are distilled into bounded rules that must pass the usual checks (owner, 2026-11-18)

Context: the owner wants forecasters to give regular feedback on the modelled snowpack (agreement, disagreement,
considerations) and an LLM agent to keep these as heuristics that sit beside SNOWPACK. Three risks shape the
design: overfitting (three plots, few winters), leakage (a note written after a pit can tell an agent the answer)
and privacy (names and notes are internal; this repository is public). Principle 1 forbids the LLM inventing layers.

Decision:
1. Notes are written in the Rockies Weather Data Explorer's paired panes, under the study-plot profile (repo
   weather-explorer, `/api/plot-feedback`, Netlify Blobs, team code to post, admin token to list). Each note keeps
   the server receive time, the model run shown and the pit shown.
2. `snowagent lab feedback fetch` copies notes into `$SNOWAGENT_FEEDBACK_DIR` (default git-ignored
   `data/feedback/notes.jsonl`); notes are never committed or published. Raw notes are immutable: a key already
   held is never overwritten.
3. `snowagent lab feedback distil` asks Claude (`claude-opus-5-5`, structured output) to propose rules from the notes
   with names replaced by keyed pseudonyms (`FEEDBACK_SALT`). A rule may only multiply SNOWPACK's presence
   probability for surface hoar, facets, depth hoar or crusts in one depth zone (top 30 cm, deeper, or any) at named
   plots, by 0.5 to 1.5. It cannot add, remove or reshape layers. Every rule is saved as `proposed`; only the
   owner's `feedback decide <id> approve` makes it usable in the lab.
4. Leakage: a rule's `usable_from` is the receive time of its newest supporting note. It may touch a case only if
   the case's cut-off is after that, or the case predates forecaster notes (before 2026-11-01), where no note can
   know the pit. Notes themselves are filtered by receive time (strictly before the cut-off).
5. Promotion: an approved rule is one model change, tested like the new-snow check (ADR-103): one 945-pit
   competition with and without it plus the locked winters, then the blind test on this winter's pits, and the
   owner's call before it reaches the site. General rules can be tested on past winters; rules about single days can
   only be judged on 2026-27 pits.

Consequences: `lab/feedback/` is outside the lab's prediction code hash until an agent applies rules (the wiring
into `SnowpackAgent`, next step, moves `adjust_layers` into the hash and records the approved rulebook hash in
prediction metadata). The distiller needs the optional `feedback` extra and an Anthropic API key (paid, a few cents
a run). No model behaviour change yet.

## ADR-116 HRDPS forecasts: archived daily, an option for the site and the lab, scored beside the blind test (owner, 2026-11-18)

Context: the owner asked to replace GFS (0.25 deg, ~25 km) with ECCC's HRDPS (2.5 km) as the forecast weather,
retroactively too. GFS here is 2-4 K too cold and too dry (ADR-040/042); SnowpackBC runs on HRDPS. The MSC Datamart
(README §6) is the only open source of the full HRDPS runs and keeps them briefly: on 2026-11-18 hpfx.collab.science.gc.ca
held 2026-09-28 onward (~52 days), dd.weather.gc.ca ~30 days. Older HRDPS: Open-Meteo (README §6) keeps a stitched
short-lead series from ~2023-03 and the previous day's forecast (24-47 h) from ~2024-01/02, not the as-issued runs;
before 2023 only CaSPAr (account and request forms, not reachable from this environment, not in README §6).
HRDPS runs reach 48 h, our forecasts 72 h.

Decision:
- Archive. `ops/hrdps.py` extracts each 00 UTC run (leads 0-48, hourly) at the same points as the GFS archive: 2 m
  temperature and humidity, 10 m wind speed and direction, accumulated total and snow precipitation, accumulated
  shortwave and longwave radiation, surface pressure, and the model surface height; inverse-distance weights over
  the 4 nearest grid points. Files `archive/forecasts/hrdps/hrdps_YYYYMMDDHH.csv` with a gzipped provenance file
  (URL and sha256 of every GRIB file read), as for GFS (`scripts/sync_forecast_archive.sh hrdps`). `update fetch`
  gains an `hrdps` step: every run of the live season missing from the archive is extracted while the Datamart
  still holds it (45 days); a run still being published is retried next time; older gaps are reported as a
  warning and those days keep GFS. hpfx first, dd.weather.gc.ca second. The 2026-27 runs from 2026-09-28 were
  extracted on 2026-11-18, so this winter is covered in full.
- 72 h forecast weather from HRDPS (`forecast/hrdps_point.py`): HRDPS hours de-accumulated to hourly, then the GFS
  run of the same issue time for 48-72 h with its temperature moved to the HRDPS surface height (the forcing
  builder's fallback lapse rate); GFS alone when the HRDPS run is missing. The case or forecast timing does not
  change: HRDPS 00 UTC is published ~04 UTC, before the GFS run's assumed 5 h.
- Site: `forecast_source` in `config/plot_forcing.yaml` (`gfs` when absent, the default for now) or
  `build_season(forecast_source=...)`. A forecast on HRDPS records `weather: {source, hours per model}`. Forecasts
  already issued are never recomputed (ADR-054), so a switch applies from the next issue on. The site's default
  changes only after the owner sees the check below.
- Lab: `benchmark.forecast_h72.forecast_source` (`gfs` default; `hrdps` blends as above). The case (run, as-of
  time, pit) is chosen exactly as for GFS, so case ids are the same; the HRDPS file joins the case's forecast runs
  and data hash.
- Blind test (owner's choice 2026-11-18: keep GFS for the frozen agents this winter): the daily scoring also
  builds the 72 h cases of the new pits with HRDPS in a separate lab root (`data/lab_blind_hrdps`, the processed
  tables copied from `data/lab_blind`) and scores standard SNOWPACK there under the current scoring version, as
  `standard_hrdps` in the same append-only store; `blind_test.json` gains `hrdps`, the comparison with standard
  SNOWPACK on GFS on the same cases, shown on the lab app's Training page. Frozen agents' cases and scores are
  unchanged; standard SNOWPACK is now always scored under the current version too (the yardstick).
- Past winters stay on GFS: the Open-Meteo series are not as-issued runs (the stitched series uses runs issued
  after the forecast's start), so they are used for the station check only.

Consequences: `forecast/`, `lab/benchmark/` and `lab/settings.py` are in the lab's prediction code hash and the
lab config gains two fields, so cached lab predictions are recomputed once on their next run (no prediction
changes with the defaults).

Station check (2026-11-18, Nov-Apr 2023-24..2025-26, Open-Meteo HRDPS vs our archived GFS 00 UTC runs, temperature
moved to the station height at 6.5 K/km; precipitation on days every source and the gauge have): mean temperature
error HRDPS -0.7 to -1.8 K vs GFS -2.0 to -3.8 K; typical hourly error 1.9-2.6 vs 2.7-3.9 K (Sunshine, Simpson
Lower, Bow Summit). Precipitation, Sunshine gauge 1,350 mm: GFS 755-792, HRDPS 834 (short lead) and 1,048 (second
day); Bow Summit gauge 917 mm: GFS ~1,000, HRDPS 825-967.

Site switch (owner, 2026-11-18 23:35 UTC, "switch now", after seeing the depth check above): `forecast_source:
hrdps` in `config/plot_forcing.yaml`, from the next daily issue on. Forecasts already issued stay as issued; past
seasons never built live keep GFS (no HRDPS archive before 2026-09-28). The lab's cases keep their own setting
(`benchmark.forecast_h72.forecast_source`, GFS), so lab scores are unchanged; the file is in the lab's engine-files
hash, so cached lab predictions are recomputed once.

## ADR-117 The Jasper test set: plots outside Banff are scored in a lab of their own (owner, 2026-11-18)

Context: the owner now has the Jasper pits (Parker Ridge, and Bald Hills by Maligne Lake) and asked how to use them
to evolve the model (2026-11-18). Overfitting to three Banff plots is his main concern (ADR-087, ADR-097). The plan
given to him: first run today's best standard model at Parker Ridge with nothing tuned to Jasper, as an out-of-area
test; keep the Jasper pits as a held-out second scoring set while Banff stays the training set; aim the next model
changes at weak layers; and keep only agents that win in both places. The lab's sites were a fixed list of the three
Banff plots (`lab.schemas.common.SiteCode`), and its import read only the FTS360 API files and kept every station
value at the station's own height.

Decision:
- Two new site codes, PARK (Parker Ridge) and BALD (Bald Hills). config/lab.yaml does not list them, so the Banff
  lab's cases, config hash (`b8f5c5eb...`, unchanged) and training are as before.
- `config/lab_jasper.yaml` is the Jasper lab. It `extends: lab.yaml` (new in `load_lab_config`: the base file's keys,
  with this file's top-level keys replacing them whole), so the genome allow-list, scoring weights and benchmark
  rules are Banff's and cannot drift: an agent is the same genome and a score means the same thing in both labs. It
  sets its own plots (`plot_forcing_config: new_sites.yaml`, ADR-108), ERA5 folder (`data/interim/era5_north_west`)
  and seasons (2018-19 on, from Big Bend's record). It runs in its own data root (`--data-root data/lab_jasper`), so
  its cases never enter the Banff case set and no Banff training run can see a Jasper pit.
- Stations: the import reads the plots' station files from the plot file's `station_dir` when it names one (the
  converted Jasper tables, ADR-108), else from the FTS360 API files as before.
- Heights: Banff's stations stand at their plots, and the lab keeps values as measured. Jasper's do not: Big Bend is
  115 m above Parker Ridge and its fallback, Tangle Ridge, 1000 m. With `lab_move_to_plot_height: true` in the plot
  file (new_sites.yaml only), the import moves temperature (lapse rate) and humidity (dew point kept, at the
  station's own temperature) to the plot's height, as the baseline run does, and sources each such value
  `<station>_moved_from_<height>m`. Wind, precipitation and snow depth stay as measured.
- There is no archived GFS for the Jasper plots yet, so their 72-hour cases take measured weather as a stand-in
  (`measured_standin`), as Banff's cases without an archived run do.
- The SNOWPACK agent reads plot factors from config/plot_forcing.yaml, which has no Jasper plot, so they are 1.0
  there: nothing is tuned to Jasper (as in new_sites.yaml).

Check (2026-11-18): the Parker Ridge weather imports from 2018-11-20 (69,699 hours): temperature 54,545 hours from
Big Bend moved to the plot (+0.75 K), 375 from Tangle Ridge moved (+6.5 K), 12,252 from ERA5 (the months whose minus
signs were lost, ADR-108); humidity is kept as measured in the 13,113 hours without a Big Bend temperature.

The pits (owner's archive, 2026-11-18: a zip of every Jasper pit file, winters 1993-94 to 2025-26):
- 93 exact SnowPro files of the Parker Ridge study plot, 2001-02 to 2013-14 (2010 m in their headers, the owner's
  plot height), are filed under `profiles/<season>/Parker Ridge/` (90 pits after the obs pipeline's duplicate check).
  Those winters predate Big Bend, so they join the Jasper lab as reanalysis seasons (ERA5 alone, September to each
  season's last pit, as ADR-076 does for Banff). The 40 SnowPro pits of 1994-97 say 1849 m, about 160 m below the
  plot, and are not filed. About 38 pits of 2019-20 to 2024-25 are PDF charts and photos (Propagation Labs, SnowPilot,
  niViz) and wait for transcription; about 12 photos of 2015-18 likewise. Bald Hills' pits come from spots at heights
  from about 1900 to 2400 m and wait for the plot's location.
- Jasper's SnowPro file names put the year first ("psp05feb12" is 2005-02-12). The file-name date reader took
  "05feb12" as 5 February 2012; it now takes the year-first reading when the day-first one falls outside the season
  folder and the other inside it (`filename_date_yy_mon_dd_from_season`). No Banff file's date changes (all 1,558
  checked).

Training (owner's choice 2026-11-18, decision card "Score only, never train"): Banff stays the only training set.
`lab train --area-check jasper` (the Training page's checkbox) scores, after each round's selection, the same agents
as the locked winters (round 1: every initial agent, so standard SNOWPACK is the bar) on the Jasper cases too
(`lab/training/area_check.py`). Like the locked winters these scores never choose an agent or stop a run (a test
checks that a run with the check picks exactly the agents a run without it picks); the analogue library stays the
run's Banff library. The plan stores the area's config, data root and case ids, so a resume scores the same cases;
cases built later are left out, and a resume on a machine without them skips the check and says so. Each round writes
`area_scores.parquet` and `round.json` `area_check`; the summary, the Training page (chart against standard SNOWPACK)
and the training report ("Somewhere it has never been") show them.

Inputs on the owner's Mac: it has no FTS360 key and its connection times out on ERA5 downloads, so the Jasper weather
reaches it through a bundle branch, `claude/lab-jasper-data` (owner's OK 2026-11-18), as the Banff ERA5 box does
(ADR-079): `era5_north_west/` (the ERA5 box months the Jasper cases read) and `stations/` (the converted Big Bend and
Tangle Ridge tables). `snowagent lab prepare-area jasper` restores it (ERA5 months never overwritten, station tables
replaced when the bundle's copy differs) and builds the Jasper lab's own observed-profile set in its data root, so the
Banff lab's copy is untouched; then `lab init`, `lab import --profiles-file` and `lab build-cases` with the Jasper
config build its cases. The Training page's "Set up Parker Ridge check" button runs the four steps as one job.

Consequences: `lab/schemas/`, `lab/ingest/`, `lab/settings.py` and `obs/filenames.py` are in the lab's prediction
code hash, so it changes and cached predictions are recomputed on their next run; Banff predictions do not change
(same config, same weather tables, same pit dates). `lab/training/`, `lab/services/`, the CLI and the app are outside
it. Training with the check costs one more evaluation of the tested agents per round (165 cases at Parker Ridge,
89 three-day forecasts and 76 next-pit cases, against about 900 Banff training cases). Verification numbers are
unchanged for Banff. First Parker Ridge scores (all 165 cases, ERA5 winters 2001-02 to 2013-14, nothing tuned to
Jasper): standard SNOWPACK 0.539, with the new-snow check 0.550 (weak layers 0.546 to 0.586), depth error 16.1 cm,
snow too shallow on 72% of the pits; details in docs/lab/jasper_test_set.md.

Update (2026-11-18, the transcribed charts): the 37 Parker Ridge study plot charts of 2019-20 to 2024-25 are
transcribed (`observations/transcriptions/<season>/*_parker_ridge_*.json`, from the sources now filed under
`profiles/<season>/Parker Ridge/`; one more file, an annotated photo, is kept as a non-profile record). Left out as
not the study plot: ridge, nose, treeline and Parker 6 pits, and the Big Bend weather station's pits (200118 "BB Wx
Station" prints the station's co-ordinates). niViz saved one chart as SVG with its snow-symbol font embedded, so the
inventory now takes `.svg` and the page renderer draws it in headless Chromium at its viewBox's aspect. "PSP",
Jasper's short name for the Parker Study Plot, is listed as a printed name of the plot (`printed_site_names`), so the
pit printed "201216 PSP" is not flagged; no Banff record prints it. Three new pits are on the owner's review list and
are left out by his standing ruling (`exclude_flagged_pits_from_steering_and_scoring`): two print "Big Bend" or "Big
Bend Wx" (the second with the same co-ordinates as a "Parker Study Plot" pit, 0.6 km from the plot marker, so probably
the plot under another name) and one has a GPS fix 1.4 km from the plot. The Jasper lab now has 227 cases (123
three-day forecasts, 104 next-pit), 62 of them in the station winters 2019-20 to 2024-25 (39 on Big Bend's weather, 23
mixed with ERA5). Scores (scoring v5, nothing tuned to Jasper; the 165 ERA5-winter cases score exactly as before): on
the 62 station-winter cases standard SNOWPACK 0.632 (depth error 10.3 cm), the new-snow check 0.629, the snow-depth
model 0.610. The two sensor models are worse on depth (13.4 cm, 4.8 cm too shallow on average), most likely because
the only snow depth sensor is Big Bend's, 2.9 km away and 115 m higher, not the plot's (in Banff the same change
helped depth). The new-snow check's weak-layer gain carries over (0.618 to 0.712); on the precipitation base it would
score 0.647 (a test genome, not a standard model). All 227 cases: standard 0.561, new-snow check 0.573. Details in
docs/lab/jasper_test_set.md. `obs/inventory.py` and `obs/transcription.py` are in the lab's prediction code hash, so
cached predictions are recomputed on their next run; no prediction changes.

Open: the 12 or so Parker Ridge photos of 2015-18 (winters before Big Bend's record); whether the Jasper lab should
read Big Bend's snow depth as the plot's (the station is not at the plot); Bald Hills' plot location, its station (the
Maligne station at the north end of Maligne Lake, FTS360 agency 450 `6160c6b36469946308727b36`, 1700 m, hourly from
early 2020, the only one nearby) and a wider ERA5 box (Bald Hills is north of the north-west box's 52.5 N); the
archived GFS at the Jasper plots; keeping only agents that win in both labs when an agent is promoted.

## ADR-118 A column model of the lab's own, with no SNOWPACK, competes as an opt-in agent family (owner, 2026-11-18)

Context: settings tuning of SNOWPACK overfit and stalled (full 28-winter check 52.1 against 52.2); the gains that
held came from inputs (snow depth sensor, new-snow check, snowfall fix). The owner asked for an experiment with no
SNOWPACK in it, "to see if we can evolve something better for these specific locations", and chose the plan with
shared physics and only snowfall set per plot (decision card, 2026-11-18 22:28 UTC). The old weather-rule agent is
not that experiment: it starts every winter snow-free, ignores the pit's layers and takes no sensor, which is why it
scored 32 against SNOWPACK's 51 in milestone 3.

Decision:
1. New agent family `column` (`snowagent.lab.agents.column`): one flat column of snow elements stepped hourly from
   the latest visible pit of the season (its layers, grain forms and hardness; snow-free from the season start
   without one) to the valid time, with snowfall from the plot's snow depth sensor until the last observed hour
   (the SNOWPACK agent's ADR-100 sensor processing) and from precipitation after (the plot's adopted gauge or ERA5
   factor, ADR-024/038/106; raw GFS), a surface energy balance, implicit heat conduction, bucket water percolation
   with refreezing (melt-freeze crusts), viscous settlement (Anderson 1976 / Jordan 1991), temperature-gradient
   faceting and depth hoar, decomposition and rounding, and surface hoar. The forcing is the SNOWPACK agent's own
   builder (`engine_forcing`), so both models see the same hours and gap fills.
2. 42 genes in ten blocks (`col_*` plus the shared `new_snow`, `engine_output` and `uncertainty`), defaults textbook
   values set before any scoring. Physics is shared by the plots; only the precipitation factor is per plot.
3. Opt-in: `STANDARD_FAMILIES` (the five earlier families) make the default population and the family slots, so runs
   started before this ADR, and their resumes, keep exactly their populations. A run whose initial population is
   smaller than its survivors (the column default alone) is filled to the population with seeded mutants of it
   (`fill_initial`, labelled `start-mNN-column`); family slots then add the column family to the standard five.
   Training preset "Column model, no SNOWPACK" (30 rounds, population 20, survivors 3).
4. Judged as any agent: the same score, cases, leakage checks and locked winters, with standard SNOWPACK scored on
   the locked winters each round; then a 945-pit competition against the best standard SNOWPACK and, if it leads
   on the locked winters, the full leave-one-winter-out check, which is cheap here (no engine runs). Like every
   lab agent, its layers are benchmark entries only, never site output, unless it passes promotion (principle 1)
   and the owner's call.

Consequences: no change to any existing agent or run. Column agents need no SNOWPACK binary, so a round costs
seconds per agent and case (measured in the changelog entry); standard SNOWPACK still runs for the locked-winter
reference. Not yet built: per-plot physics, wind drift, slope aspect (study plots are flat).

## ADR-119 Lab app: it says what to do next, shows what is running on every page, splits the Training page and updates itself (owner, 2026-11-18)

Context: the owner, after starting the Parker Ridge set-up and an overnight run from the app: "is it finished? This
app isnt very intuative, might be a good idea to audit and make it better". The audit found five things. (1) A job
showed only inside the box that started it, often folded away, beside an older run's "finished, 15 / 15"; that is
how the Parker Ridge set-up was taken as finished while it was still running. Most panels needed a Refresh button.
(2) Nothing said what to do next. (3) Updating the app meant Ctrl-C, `git pull` and a relaunch in Terminal, and a
pull without the relaunch left the app running a mix of old and new code. (4) The Training page did five jobs on
one long page (start a run, follow it, read its agents, the site and the blind test, the promotion check) and
opened on whatever run it judged most informative, which could be an old one. (5) Job ids, file paths, commands and
internal words stood in the open. He chose to have all five fixed in one change (decision card), and approved names
for the lab's evolutions and competitions the same evening.

Decision:
1. **What is running, on every page.** `services/activity.py` reads the background jobs (ADR-077) and the training
   runs' own status files into plain lines: what it is, the step it is on and how long so far (a training run: the
   round, the time left and the finish time, from ADR-081's estimate), and how long the same job took last time.
   `ui/status.py` draws them under every page's title (`page_header`), running ones first, with a progress bar and a
   link to the job's page. A finished job stays an hour, a failed, stopped or cut-short one a day, or until **Hide**
   (a marker file beside the job; nothing is deleted); an older try of a job that was started again is left out.
   The bar re-reads the jobs every 5 seconds while one runs and redraws the whole page when one starts or ends, so
   the Refresh buttons are gone. `ui/jobs.py`'s job block says the same line, shows the steps as a checklist and
   keeps Stop and Resume; the log is under "Technical details".
2. **What to do next.** The Overview opens with one sentence from `activity.next_step`, in the order a person
   works: a run that is going (nothing to do), another job that is going, set up the data, build the cases, build
   the engine, start the first run, resume a stopped run, or see how the last run did; each with links.
3. **The Training page becomes five pages**, listed with every other page in `ui/pages.py` (one list for the menu
   and for links between pages): Start a run (`4_Training.py`, which keeps its file name so that its history and the
   other open branches still merge), Watch the run, Run results, Blind test and site, Promotion check. The run
   chosen on one is the run the next opens on (`ui/training.pick_run`: the run that is going, else the one last
   chosen, else the newest; promotion-check folds are left out). Watch the run says first whether the run is going
   now or when it ended ("It finished at 03:12 on 25 Oct, after 15 of 15 rounds. Nothing is running here now."),
   then the locked-winter verdict by the agent's name; the other charts, the settings and the log are folded. The
   menu follows the work: Lab, Evolutions (training), Competitions and checks, Data, Background.
4. **The app updates itself, on a press.** `services/update.py`. Started by `snowagent lab app`
   (`SNOWAGENT_LAB_UPDATE_CHECK=1`; `--no-update-check` turns it off; tests and a plain `streamlit run` never reach
   the network), the app runs `git fetch origin <its branch>` on a background thread when a page is opened, at most
   every 15 minutes, or on "Check for a newer version". When the branch on GitHub is ahead, every page shows what is
   new (the titles of the merged pull requests) and **Update and restart**: one background job, a fetch into `origin/<branch>`
   and `git merge --ff-only origin/<branch>` (2026-11-19: not `git pull`, see the changelog), then `pip install -e .[dev,lab]` only if `pyproject.toml` changed and `scripts/build_snowpack.sh` only if it or
   the engine patches changed. The button is disabled while any job runs, so no run gets new code half way. A copy
   with commits of its own is never updated by the app. Nothing is fetched or installed without the press.
   - Restart: the app process ends with exit code 75 and `snowagent lab app`, which was waiting on it, starts it
     again in the same Terminal window (`SNOWAGENT_LAB_SUPERVISED=1` tells the app that someone is waiting; started
     any other way it says how to restart by hand). The browser reconnects by itself. Replacing the process in place
     (`os.execv`) was built first and failed in the browser test: Streamlit's listening socket is inheritable, so the
     new server found its own port taken and exited. A fresh process has no such leftovers.
   - The app restarts without asking only when its own update job has finished since it started. After a `git pull`
     in Terminal it shows **Restart the app** instead. The version it started with is kept in its environment.
   - `snowagent lab app` now starts Streamlit with `--server.fileWatcherType none`: one version of the code until a
     restart. With the watcher, a pull reloaded the pages against modules already imported from the older version.
   - A page error while the files on disk are newer than the running app offers the restart (`lab_app/Home.py`).
5. **Build the SNOWPACK engine from the app.** The Overview's engine tick says "not built yet" or "needs a rebuild"
   (the engine lacks one of the repository's patches, the check a training run already makes before it starts) and
   offers `scripts/build_snowpack.sh` as a background job.
6. **Plain words.** Job ids, file paths and Terminal commands move under "Technical details" or "The same from
   Terminal"; states read "was cut short" for interrupted; times are the computer's local time; rarely needed
   options are folded. The decision-support label stays on every page (principle 6), once, under the title, with
   "research only" under the menu. Freezing an agent for the blind test, which cannot be undone (ADR-086), now needs
   a tick first.
7. **Names** (`services/labels.py`, display only). Evolutions have plain descriptive names in the repository:
   Tuned SNOWPACK (SNOWPACK with evolved settings), Column model (ADR-118), Column + site traits (not built yet).
   Competitions carry field units' names: Banff (the model-change trials on the Leaderboard), Jasper (the Parker
   Ridge check, ADR-117), Lake Louise, Yoho and Kootenay (the live blind test, ADR-086), Mount Revelstoke and
   Glacier (the forecaster rules trial, ADR-115, not in the app yet). A run's label and the kinds of run on Start
   a run carry the evolution's name; no run id, file, case or score depends on a name.
8. **A person's own names stay on their computer** (owner, 2026-11-19). The owner names the evolutions after
   colleagues and chose to keep those names out of the public repository. The Overview's "The names used in this
   lab" has a box per evolution; what is typed is kept in `names.json` in the lab's data folder (`data/lab/`,
   which `.gitignore` excludes) and shown in place of the plain name on that computer only
   (`labels.local_names`). Rejected: names in `config/lab.yaml` or any other followed file (they would be
   published), and an environment variable (the owner works in the browser, not the Terminal). New evolutions get a
   descriptive name in `labels.py`; a personal name never goes into code, tests, docs or screenshots.

Consequences: no change to scoring, training, cases, the job runner or any stored file; every command line works as
before (`lab app` gained `--no-update-check`). The update takes whatever is on the checkout's branch on GitHub, the
same trust as `git pull` by hand. The first update to this version is by hand once more; later ones are a button.
One Streamlit internal is relied on, and guarded: `PagesManager.uses_pages_directory`, which
`ui/app._through_the_menu` turns off so that a first page view that goes straight to a page (a refreshed tab, the
restart) is drawn through `lab_app/Home.py` and not with Streamlit's older automatic menu; if a later Streamlit
renames it, the old behaviour returns (a wrong menu until the next click) and nothing breaks. Old bookmarks of `/Training` open Start a run.

## ADR-120 Three more genome structures on the column model: process switches, layer stories, weather recipes (owner, 2026-11-19)

Context: the column model (ADR-118) has one genome shape, a flat list of physics settings. The owner asked to
"look at a few others with differing genome structures", after listing as many candidate variables as possible
(128, with what each needs, in the project's planning notes), and then: "Ok, start building these". The question
is which shape of genome learns something that holds on winters it has not seen, so the structures must differ in
shape and be judged the same way. A fourth structure, a weighted scorecard on site traits, waits for the dated site
sheet and is not part of this ADR.

Decision:
1. Three opt-in agent families, each alone in its own training run, judged exactly as the column model (same cases,
   score, leakage checks, locked winters with standard SNOWPACK as the bar, Parker Ridge score-only):
   - `process` (45 genes): the column model plus eight named processes, each an `on`/`off` choice gene with its own
     strength genes (kinetics by snow temperature and density, crust-adjacent faceting, dry snow on wet snow,
     near-surface faceting, surface hoar by wind and vapour, wind packing, colder ground under thin snow,
     gradient-dependent rounding). Evolution chooses which processes exist as well as how strong they are. With
     every switch off it is exactly the column model at default energy, water and settlement settings.
   - `story` (31 genes): the column model's heat, water and settlement, with grain forms decided by weighted sums
     of each element's fading history (ten features) and surface hoar by a stock of hoar-weather hours. The genes
     are the weights: each is constrained by every layer of every case, not by one plot.
   - `recipe` (39 genes): no heat physics. Forecaster-style weather recipes on the latest pit (hoar nights, clear
     cold spells, wind slab, melt and rain crusts, facets on a buried crust, a bulk-gradient rule low in the pack),
     with the column model's snowfall and settlement.
2. The column model gains hooks (`ColumnExt`: start, ground temperature, before snowfall, metamorphism, after step,
   hoar growth) and an optional per-element history table. Without an extension `simulate` is unchanged (checked:
   identical depth and elements on training-winter cases, and by test against `process` with all switches off).
3. Genome size: the families carry `plot_snowfall` (three per-plot snowfall multipliers, the only per-plot genes,
   as ADR-118 agreed) and only the blocks they evolve; the column settings they do not evolve are read at their
   `config/lab.yaml` defaults (`common.block_defaults`), so every genome stays under the 64-gene guard.
4. Starting values: published or textbook numbers (sources in each module's docstring and the gene docs), written
   before scoring, with four exceptions set on the training winters only (2023-24, 2024-25 and 2025-26 and the
   Parker Ridge set were not scored): `proc_sh_vapour_ref_hpa` (first 0.5, then 2.0), `sty_sh_hours` (first 8,
   then 60) and `rcp_sh_hours` (first 12, then 36), because the first values laid down five to ten times the
   column model's surface hoar layers, and the story model's hoar rule was changed from a weighted sum to a stock
   of hours. Recorded here so that nobody reads these defaults as untouched by data.
5. Names in code, config and docs are descriptive (`process`, `story`, `recipe`). The owner's working names for
   the evolutions are people's names and stay out of this public repository (owner, 2026-11-19).
6. Arena plots: the validated six-colour palette is not extended; the new families take the neutral colour and a
   marker of their own. Training presets "Process switches / Weather recipes / Layer life stories, no SNOWPACK"
   (30 rounds, population 20, survivors 3, as the column preset, so the runs are comparable).

Check on the training winters (877 cases, every non-locked winter, defaults, no training; composite 0-1):
column 0.599; process 0.587 (all switches off 0.599, identical to the column model); recipe 0.579; story 0.567.
All three defaults start behind the column model. The gap is mostly surface hoar: recipe and story lay down about
600 hoar layers against the column's 227 and find 68 and 71 of the 125 observed against 54, at the cost of about
450 false ones against 126. Recipe forecasts fewer facet layers (3133 against 4155) with half the false ones (494
against 903) but finds fewer (611 against 692 of 767), and its depth is worse (9.9 cm against 9.3 cm). These are
starting points for training, not results: nothing here says which structure generalises.

Consequences: no change to any existing agent, run or default population. The comparison that answers the
owner's question is four training runs of equal budget (column, process, story, recipe), read on the locked
winters and Parker Ridge. Not built: the site-trait scorecard, per-plot physics, slope and aspect.

## ADR-121 No observer names or e-mail addresses in the repository's text (owner, 2026-11-19)

Context: the repository is public. Transcription notes (`observations/transcriptions/`, `transcription_qa/`)
copied the observer name or work e-mail printed on each pit chart. The owner chose to clean the current files
only, with no history rewrite (decision card, 2026-11-19).

Decision:
- In the current transcriptions, observer names, initials, e-mail addresses and people named in comment boxes are
  replaced by `[name removed]`. Unit names ("Banff Visitor Safety", "Snow Safety") and blanks (`--`) stay. Measured
  fields are untouched: the observed set built from these files is byte-identical before and after, so no score
  changes.
- `snowagent.obs.redact.strip_observer_text` removes e-mail addresses and the value of observer labels
  (`Observer:`, `Obs:`, `observer '...'`, "Name printed in the org position:"). `transcribe_cli validate` applies it
  to a record's free text in place before validating, `transcribe_cli scrub` cleans a whole folder, and
  `validate_transcription` flags `observer_text_in:<field>`. Inbox receipts and the redacted inventory strip
  their notes the same way. The transcription guide's golden rule 7 forbids copying names; a name written outside
  a label cannot be recognised by rule, so the guide is the safeguard there. `tests/unit/test_obs_redact.py`
  checks every committed transcription.
- Raw pit files under `profiles/` (SnowPro/CAAML text, PDFs, photos) are raw data and were not changed; the owner
  decides separately what to do with them. Git history still holds the old text.

## ADR-122 A scorecard of fixed site traits steers the column model; site traits are dated before training (owner, 2026-11-19)

Context: the owner's original idea for an evolved model was a weighted scorecard of factors, including what never
changes about a plot (ground, plants, trees, wind, sun). With three training plots, any per-plot number is
memorisation of that plot's pits, so ADR-118 allowed only snowfall per plot. The owner filled in a site sheet for
the four plots and marked it final (2026-11-19 00:57 UTC), then asked whether satellite imagery and lidar could add
terrain details, and to keep going.

Decision:
1. `config/site_traits.yaml` holds each plot's traits: the sheet answers that differ between plots, coded by one
   rule for all plots, and terrain numbers from a 30 m elevation map (NRCan MRDEM-30) at the plot coordinates:
   height against the ground within 500 m, aspect, and shelter from each of eight wind directions within 300 m
   and 2 km. Both were fixed before any agent of this family was trained or scored and are never changed because
   of a score. Three sheet answers the owner left blank (cold-air pooling at Simpson and Parker Ridge, wind
   exposure at both) were read from the map and told to the owner the same evening; the file marks them.
2. New opt-in agent family `scorecard` (`snowagent.lab.agents.scorecard`, 39 genes): the column model with no
   per-plot gene at all. Three indices (ground, exposure, canopy; 0 to 1) summarise a plot. Eighteen shared
   weights set six dials (snowfall, wind, faceting, surface hoar, crusting, ground temperature) and three genes
   use the map's shelter from each hour's wind direction (slower wind, lee loading). Every weight starts at 0, so
   the default is exactly the column model: nothing about a plot is assumed before training.
3. What it can and cannot show. Within Banff the three indices can do no more than tell three plots apart, and
   the wind that matters blows from the south-west or west in 74 to 99 percent of windy hours at every plot, so
   the direction genes are close to a per-plot constant too. A gain on the Banff winters is therefore no evidence
   that site traits work. The evidence is Parker Ridge (never trained on, ADR-117): its dials come from its own
   traits through weights learned elsewhere. A plot without traits gets every dial at 1.
4. New sources, all free and public, added at the owner's request (README section 6): MRDEM-30 (model input, as
   above), the Meta/WRI 1 m canopy height map (a cross-check of the sheet only: it agrees on tree distance at Bow
   Summit and Simpson, reads tree heights at about half the owner's, and is blurred at Goat's Eye and Parker
   Ridge) and Sentinel-2 scene classification (spring melt-out brackets 2017 to 2026, a check, never trained
   on). Canada's public 1 m lidar has no coverage at or within 10 km of any plot. Scripts in
   `scripts/site_terrain/`, results in `scripts/site_terrain/site_terrain_2026-11-18.json`.
5. Not used: sheet answers that are the same at every plot, land cover (the 10 m map calls all four plots
   forest), tree heights from the map, and slope (the map reads 6 to 8 degrees over 90 m where the owner reports
   flat plots; the plots stay flat columns).

Open point for the owner: the tree map places the coordinates on file for Goat's Eye and Parker Ridge inside
trees, with open ground about 50 m away. If the coordinates are corrected, the map numbers of those plots are
recomputed and the change recorded here.

Consequences: no change to any existing agent or run. Training preset "Column + site traits, no SNOWPACK" with the
column preset's budget; in the app it is the evolution "Column + site traits" of ADR-119 (`labels.EVOLUTIONS`). Check on training winters at defaults: identical to the column model on every case
(147 cases compared).

## ADR-123 Trimmed genomes: a sensitivity screen on the training winters picks the settings a trimmed run evolves (owner, 2026-11-19)

Context: the five genome structures on the lab's own model carry 31 to 45 genes each (column 42, process 45, recipe
39, story 31, scorecard 39). The training winters hold about 877 cases, and they are far from independent: each pit
is scored as two case types, and the pits of one winter at one plot share that winter's history. Snow-model
calibrations usually tune 5 to 15 parameters, and a common rule of thumb asks for 10 to 20 independent cases per
tuned setting. The owner asked: "is there a way we can trim the current ones to bring it to a more acceptable
setting".

Decision:
1. A gene sensitivity screen, `snowagent lab sensitivity <family>` (`lab/training/sensitivity.py`). From the
   family's default genome each gene is moved on its own, a number halfway to its lower bound and halfway to its
   upper bound, a choice to each other choice, and every probe genome predicts a stratified sample (plot x case
   type) of the training winters. A gene's sensitivity is the largest absolute change of the mean case composite
   among its probes: whether the gene matters, not whether moving it helps. The locked test winters (ADR-083) are
   split off before sampling and never loaded; Parker Ridge (ADR-117) is in another lab and cannot be reached.
   Predictions go to a throwaway cache.
2. The rule, fixed before any result was read: a trimmed run evolves the twelve most sensitive genes of the family,
   leaving out any that move the score by less than 0.05 points of 100. The site scorecard gets two of its twelve
   places for site genes, however they rank, because without a site gene it is the column model; with three
   training plots no more than one or two site weights are learnable.
3. Genes are fixed, not removed. `genome.trimmed` in `config/lab.yaml` holds each family's short list.
   `lab train --trim` (and the plan of the run, `trimmed_genes`) makes mutation change only those genes; a genome
   still carries every gene, so agents, genome hashes, the cache, lineage and reports work unchanged, a resume and
   a promotion check trim the same way, and a gene goes back into play by adding it to the list. Crossover needs no
   change: it copies whole blocks between parents that already agree on the fixed genes. A run without `--trim`
   draws exactly the mutations it drew before.
4. Each structure gets a second kind of run beside the full one, with the same budget: "Column model, trimmed",
   "Process switches, trimmed", "Weather recipes, trimmed", "Layer life stories, trimmed", "Column + site traits,
   trimmed". A trimmed run's label says so.
5. The screen of 2026-11-19 (150 training-winter cases, seed 0, run in the cloud; the table of every gene is
   `docs/lab/gene_sensitivity_2026-11-19.md`): column 42 genes, 12 kept; process 45, 12 kept; recipe 39, 12 kept; story 31, 12 kept; scorecard 39, 12 kept (ten
   column settings and the site genes `sc_hoar_ground` and `sc_hoar_exposure`). What it found: the surface hoar
   growth rate matters most by far (raising `col_sh_growth_m_h` to 0.0011 costs 16 points of 100 in the column
   model and 6 with the process switches), which is also why the scorecard's two site genes are its hoar weights
   (9 points each); the genes that write the answer rank high in every structure (`col_new_weak_factor` at 0.6
   gains 1.8 to 3.9 points on the sample, the same effect ADR-103 found for SNOWPACK, and `depth_spread_frac`);
   Goat's Eye is the per-plot snowfall gene that is kept wherever a structure has one; and a third to a half of
   each genome moves the score by less than a quarter of a point. The twelfth and thirteenth genes are nearly
   tied in every structure, so twelve is a budget, not a finding. No default was changed: trimmed and full runs
   start from the same values, and `col_new_weak_factor` is in every short list for evolution to find.

What it does and does not show. Fewer free settings leave evolution less room to fit the training pits by chance,
and a short list makes a 30-round run search where the score responds. It does not make a result true: the lists
were chosen on the training winters, one gene at a time (a gene that matters only together with another is
missed), on a sample. The test of a trimmed run is the same as of a full one, the locked winters and the Parker
Ridge check, and the useful comparison is trimmed against full for the same structure and budget. The lists are
dated before any trimmed run and are not changed because of a locked-winter or Parker Ridge score; rerunning the
screen on more training cases (`--cases 0` on the owner's Mac) is allowed, since it reads training winters only,
and a changed list is recorded here.

Not done: a screen of SNOWPACK's own settings (the tuned-SNOWPACK evolution; it needs the engine, about 66 probes
of every sampled case, so it belongs on the owner's Mac: `lab sensitivity snowpack --engine auto`), methods that
measure interactions (Morris, Sobol: several times the cost), and removing genes from the families (a data
contract change that would also orphan every stored genome).

Consequences: no change to any existing agent, score or run; verification numbers unchanged. 9 new unit tests
(`tests/unit/test_lab_trim.py`).

## ADR-124 The pit reset stays as adopted; switches to test other resets (owner, 2026-11-19)

Context: the owner asked to try correcting the model with each new pit, running forward from it, and to score that
honestly. SNOWPACK runs have done this since ADR-038/039, the column model starts from the latest pit (ADR-118), and a
case never sees the pit it is scored against. What the lab lacked was a measure of what the reset is worth and a test
of better ones. This record covers both; the numbers and the method are in docs/lab/pit_reset.md.

Decision:
1. `VisiblePackageEngine` takes `pit_reset` (`layers`, the adopted reset; `depth`, ADR-038's; `layers_model_mass`,
   the pit's layers holding the model's own water equivalent; `off`), `sensor_trust` (0 to 1: where the snow depth
   sensor drives the snowfall, the reset goes to a depth between the sensor's and the pit's and the sensor then drives
   changes from it) and `learn_precip_cm` (the winter's snowfall error learned from its pits, with that many cm of
   snow at no error as the starting belief; the multiplier stays within 0.5 to 2.0). `lab compete` passes them as
   `--pit-reset`, `--sensor-trust` and `--learn-precip-cm`. The defaults are the adopted run: restart-segment keys,
   engine-profile keys, run plans and site-run reuse are as they were. A test names itself in the run plan, never
   reuses a site run and keeps restart segments and engine profiles of its own (`VisiblePackageEngine.reset_test`).
   Training has no switch.
2. Nothing is adopted. The rule, fixed before the runs: adopt only what helps on the 877 training-winter cases, then
   the locked winters and Parker Ridge confirm. Against the adopted reset, case-score points out of 100 on the
   training winters (90% winter-resampled interval): depth only -4.87 (-5.59 to -4.12), the model's own mass -0.75
   (-1.20 to -0.31), sensor trust 1.0 +0.11 (-0.05 to +0.29), sensor trust 0.5 +0.06 (-0.06 to +0.18), snowfall
   learning at 30 cm -0.26 (-0.46 to -0.07).
3. The reset is worth +7.9 to SNOWPACK on the training winters (better in 25 of 25), +7.9 on the locked winters
   (3 of 3) and +15.7 at Parker Ridge (18 of 18 winters with an earlier pit); the column model's starting pit is worth
   +4.1, +3.0 and +13.2. The pit's depth gives about a third of SNOWPACK's gain in Banff's training winters and most of
   it at Parker Ridge; the pit's layers give the rest.
4. Sensor trust 1.0 and snowfall learning help at Parker Ridge only. Sensor trust: +0.41 over its 227 cases, +1.51 on
   the 62 of winters with a sensor, which stands 2.9 km away and reads 25 cm shallower than the pits. Snowfall
   learning: +1.05, from the winters without a sensor (it acts only where precipitation drives the snowfall), where
   no snowfall factor exists. Made wrong on purpose, Banff's snowfall (factors times 0.7 or 1.4, 597 reanalysis-winter
   cases) costs about 2 points, and learning wins back a third to two thirds of that. Whether Parker Ridge runs with
   them is the owner's call. The evidence for them is Parker Ridge's own scores, so adopting them on it spends part of
   that set's independence; Bald Hills can test them cleanly.
5. Carrying the pit's hand hardness (and its layer edges) forward in old snow was tested by rescoring the stored
   adopted runs and not built. It gains on the training winters (+0.22 to +0.61) and nothing on the locked winters
   (-0.07 to -0.15), and its gain is in the reanalysis winters only (to 2013-14: Banff +0.82, Parker Ridge +2.21;
   station winters: +0.14 and -0.78). Those winters are 68% of the training cases. A gain on the training winters
   that the station winters do not show is a fit to the older pits, not evidence.
6. Using the pit's temperature readings at the reset, in place of the model's snow temperatures, was tested with a
   scratch engine and not built: +0.11 (+0.02 to +0.21) on the training winters, +0.18 (-0.07 to +0.45) on the locked
   winters and -0.02 (-0.31 to +0.24) at Parker Ridge. The model's temperatures below the top 30 cm are already
   within about 1 K of the pits'. A tenth of a point that Parker Ridge does not show is not enough to change the
   adopted run.

Consequences: no default, agent, score or stored result changes. `lab/agents/` and `lab/competition/` are in the
lab's prediction code hash, so cached predictions, engine profiles and restart segments are recomputed once on the
next run, as after any change to the model code. Checked on 12 cases: `lab compete` with `--pit-reset depth`, and with
`--sensor-trust 1.0 --learn-precip-cm 30`, gives the experiment runs' scores exactly.

## ADR-125 Winter-by-winter test: leave winters out to test a kind of training, with the locked winters kept out (owner, 2026-11-19)

Context: overfitting is the owner's main worry. The three locked winters (ADR-083) give one small reading (68
pits), and the promotion check (ADR-068) re-trains once per winter, but it checks one agent of a finished run and,
with SNOWPACK in training, took about 14 hours for a reduced check. The owner asked for leave-one-winter-out
testing, run on its own, next to the other work. The column-model families (ADR-118, ADR-120, ADR-122) run about
0.36 s a case with no SNOWPACK, which makes re-training per fold affordable. (Numbered 125: ADR-123 and ADR-124
are taken by two pieces of work open at the same time, trimmed genomes and the pit reset.)

Decision:
1. `snowagent lab winter-test` (the app's Competitions and checks › Winter-by-winter test) tests a training
   PROCEDURE, not an agent: the training options are given directly (the starting model, rounds, population), and
   there is no checked genome. It is `training.loso.check_loso` with `genome_ref` None. The promotion check is
   unchanged: its plan gains keys only for a winter test, grouped folds or excluded winters, so earlier checks keep
   their plans and resume as before.
2. Folds group winters: winter i (date order) is held out in fold i mod N (default N = 5), so every fold mixes
   the early reanalysis winters and the station winters and no fold holds one era out at once. `--every-winter` is
   one fold per winter (the promotion check's shape). A group's case set is `loso_<w1>+<w2>+...`: the builder's
   held-out season may now be a `+`-joined group, and a training case of that set sees no pit of any winter of
   the group (`visible_pits`), which the leakage check verifies for each winter. A single season works as before.
   The manifest field `holdout_season` keeps its type (a string); in a group's case set it holds the group
   (`2018-2019+2020-2021`), and `settings.holdout_group` reads either form. No existing case set changes.
3. The locked test winters (the three most recent of the whole case set, as ADR-083 picks them, whatever plots or
   case types a test is limited to) are kept out of every fold: not trained on, not held out, not in the analogue
   library, their truth never read (`TrainOptions.exclude_seasons`, recorded in a fold run's plan as
   `excluded_seasons`; a plan without it is unchanged). They stay a clean final test. Parker Ridge stays its own
   check (ADR-117). `--include-locked` puts them back in for a test where that does not matter.
4. Each held-out winter gets three scores: the fold's trained winner (rank 1 of the last round), the best untrained
   starting agent (the starting settings that ranked first in round 1 on the fold's training winters) and the best
   standard SNOWPACK (`snowpack-era5-fix`, the bar the locked-winters reading already uses for a training without
   SNOWPACK agents, ADR-118). A promotion check keeps the default SNOWPACK genome as its incumbent (ADR-068).
5. The result gives, per winter and across winters, trained minus SNOWPACK and trained minus untrained (what
   training added), each with its average, standard deviation, lowest and highest winter, winters better and
   worse, and a 90% range of the average from resampling the winters (2,000 resamples, seeded). Wins and losses
   for the ADR-068 rule are counted per winter.
6. Memorising is measured as what training added on the winters it trained on (each fold's winner less the same
   fold's untrained start on that fold's training winters, averaged over the folds) less what it added over all
   the held-out pits. Both are differences from the same untrained start, so some winters being easier than
   others cancels out; a first version compared the scores on trained and held-out winters directly and mostly
   measured which winters were easy. Under half a point the summary says there is no clear sign of memorising.
7. Cheap defaults, so a test fits one evening on the owner's Mac: the column model, 5 folds, 6 rounds of 10 agents,
   2 survivors. The page offers Quick (those), Overnight (12 rounds of 12) and Every winter on its own, for each
   column-model family and for tuned SNOWPACK (slow: days). A test of 6 rounds tests a 6-round training: the
   result says what that procedure does, not what a 30-round run would do. (ADR-126 replaced Overnight with
   Full training, 30 rounds of 20 agents, once the Mac's real speed was known.)
8. A test says how long it will take before it starts (`--estimate-only`; on the page the test cannot start
   before its estimate has finished) and how long it took. The estimate counts the mutants that fill a small
   starting set in round 1, the SNOWPACK runs of the bar on the held-out pits, the case sets to build at the
   computer's own build time (what its `all` set took), and only the families the children can have
   (`estimate.child_families`): a column-only training has no SNOWPACK run in a later round, where every estimate
   used to range up to the dearest family of the configuration. `lab train` estimates narrow the same way. The
   result records the computing time from the rounds' own records (`work_s`, `round_s_median`) and the time the
   case sets took (`build_s`), so a test that was stopped and resumed counts every part.
9. In the app a running test is one line of the bar at the top of every page ("part 2 of 5, about 1 h 40 min left,
   done around 23:10"), and so is a promotion check now; the part's own training is not listed as a second run.
   A test cannot be started while a training run is going. The summary is in sentences, the same on the page and
   from the command (`services.winter_test.plain_summary`).

Measured, 4 cloud cores, 2026-11-19: a smoke test (Simpson only, 9 winters in 2 folds, 2 rounds of 4 column agents)
took 11 min 3 s from an empty cache, 7 min 11 s of it building the two case sets (945 cases each, leakage 945 pass,
0 fail), and gave the same numbers twice: over 65 held-out pits the trained agents 52.3, their untrained start 51.6,
SNOWPACK 54.1; against SNOWPACK -1.5 points a winter on average (standard deviation 5.9, from -10.2 to +7.7,
better in 3 winters, worse in 6, 90% range -4.3 to +1.6). It proves the machinery, not the model: two rounds of
four agents on one plot. On the full data (877 cases of 25 winters outside the locked ones; an agent 0.36 s a case)
the estimates are 5.7 h for Quick, 12.4 h for Overnight and 30 h for every winter on its own. The owner's Mac has
not run it: with 8 workers it did one and a half to two times the cloud machine's work on SNOWPACK runs
(2026-10-06), which puts the three at about 3 h, 7 h and 16 h there. (Three to four times too long: the Mac's
first Quick test took 53 min. ADR-126 has the cause and the corrected times.)

Consequences: no change to scoring, agents, existing cases or existing runs. `lab/settings.py` and
`lab/benchmark/` (the builder and the leakage check) are in the lab's prediction code hash, so it changes and
cached predictions and SNOWPACK profiles are recomputed once on their next run, with the same results; the
builder version is unchanged, so no existing case set is rebuilt. A test builds one case set per fold (0.35 GB
each; 7.5 minutes each on a cloud core, several at once). The promotion check page and the training reports list
promotion checks only. Not done: a winter test of a run that starts from seeded agents (ADR-085), a winter test
of a trimmed training (ADR-123 reached main after this was built: `lab winter-test` has no `--trim`, so it
tests full runs; a promotion check of a trimmed run trims as that run did, through the run's plan), and feeding
the held-out scoring's SNOWPACK run times back into the estimates (done since, ADR-126).

## ADR-126 Time estimates rest on the computer's own measured speeds: an untimed family is timed first, and a guess is called a guess (owner's first winter test on the Mac, 2026-11-19)

Context: the owner's first winter test on his Mac (ADR-125: Quick, the column model, 8 workers) was estimated by
the page at "about 3 h 18 min on this computer, about 38 min for each of the 5 groups of winters" and took 53 min:
49 min of computing, a training round about a minute, and 4 min to prepare the cases. The labels of the kinds of
test said about 3, 7 and 16 hours. Two things were wrong, and checking them turned up a third.

1. The cause of the page's figure. `training/estimate.py` multiplies per-case costs that training rounds measure
   (`timings.json`, running means). The Mac had only ever trained SNOWPACK agents, so it had no time for a
   column agent, and `Timings.agent` silently returned the built-in number for the family: 0.5 s an agent a
   case, "a guess until measured" (ADR-118). The Mac needs about 0.06 to 0.10 s. That number alone is 3 h 03 min
   of the estimate (50 agent runs a case over the six rounds, 10 in the first and 8 new agents in each later
   one; 3,508 training cases over the five groups; 8 workers). Re-running the estimator with it, the test's case
   counts (719, 707, 695, 680 and 707 training cases, 877 held-out cases in all) and about 0.2 s to load a case
   gives 3 h 18 min and 38 min a group. The page called that "on this computer".
2. The labels were scaled from a cloud smoke run that measured 0.36 s an agent a case: a slow moment of a shared
   machine, with few agents a case and a cold disk. The same machine measures 0.12 to 0.17 s now.
3. Found on the way, an error in the other direction: an estimate could take SNOWPACK runs for cached that
   were still to come. The engine index kept, per case, the first profile key it ever saw; after an update of
   the prediction code every profile has a new key (the code hash is part of it) and is run again, but the
   older profile's file is still there and the index said "cached". In a winter test the bar's SNOWPACK runs on
   the 877 held-out pits are 5 to 15 minutes on the Mac (3 to 8 s a run, 8 at once). The Mac had been updated
   just before its test, so those runs were made; the page's figures fit an estimate that left them out, but do
   not prove it (a short SNOWPACK time and a shorter load fit too).

Decision:
1. Time before estimating (`training/calibrate.py`). When an estimate (a winter test, a promotion check, a
   training run) would rest on a family this computer has never timed, and it is an estimate of at least a
   minute, the family is timed first: its starting settings and seven seeded mutants (eight agents a case, about
   what a round runs, because a case's first agent also prepares the case's weather for the others) on a
   stratified sample of the run's training cases (24, or 6 for each worker), with the run's workers, through the
   worker code of a round. The predictions and scores go to a throwaway cache that is removed at once: nothing of
   them is kept, shown or used to choose anything. Each worker's first case is left out of the means (it also
   loads the code and warms the disk; the worker results now carry the process id for this). The locked test
   winters are never among the cases. Families that need SNOWPACK or the analogue library are not timed this
   way: the SNOWPACK families' cost is the engine run.
   The same is done for a family timed only by runs much smaller than the one to estimate (fewer agent runs
   than one round of it), because a family's mean is one number for all cases and a small trial's cases may be
   other ones: Simpson's take one and a half times the others'. The timing replaces such a mean and weighs in
   `timings.json` as one round of the run it was made for, so the same estimate made again does not time again,
   a later small trial cannot outweigh it, and the run's own rounds soon do.
   Nothing is timed while a training run of this lab is going in another process (a run of its own, or the
   training inside a winter test or a promotion check; `calibrate.run_going` tells it as the app does, by the
   run's `status.json` and its process). Its workers have the cores, so a timing beside it would measure a busy
   computer, call the agents slower than they are and keep that as the family's mean. The estimate names the run
   (`busy`) and says that it still guesses; the estimate made after the run has ended times.
2. A guess is called a guess. An estimate carries `guessed` (the families, and `engine` for the SNOWPACK run,
   that still rest on a built-in number where the estimate counts them) and `timed_here` (what it has just
   timed). The log says so in a line, and the page's sentence says one of: the speed was measured just now on N
   pits; the estimate is a rough guess from another machine's speed and can be several times off (with the
   reason where a run going now kept it from timing, and the advice to estimate again after it); the part for
   standard SNOWPACK uses another machine's speed. No built-in number is called this computer's.
3. The built-in numbers of the column model and the structures on it are replaced by measured ones (4 cloud
   cores, 10 agents a case, 2026-11-19): column 0.13 s, process 0.15, story 0.15, recipe 0.07, scorecard 0.13
   (they were 0.5, 0.5, 0.5, 0.2 and 0.5). They are still another machine's numbers and are treated as such.
4. An engine profile counts as cached only when the index shows one made by this code and this engine. The index
   entry of a case and physics now holds the latest profile key and a stamp (`cache.engine_stamp`: cache
   version, engine identity, prediction-code hash, engine settings files) and is rewritten when either changes;
   an estimate asks with the current stamp. Another stamp means the profile will be run again (not cached); an
   entry written before stamps says nothing and is counted as a run to come. A fold's held-out pits are looked
   up under the fold's own case set where it is built, because the scoring runs those cases and a winter test
   never refreshes the `all` set's entries. Over the folds of one check an incumbent profile is counted once (a
   later fold finds what an earlier one made). With `--engine none` no engine run is counted. A test of the pit
   reset (ADR-124) has profiles of its own and leaves the index alone.
5. The held-out scoring's times join `timings.json` too. It is where a training without SNOWPACK agents runs
   SNOWPACK (the bar), so where such a computer learns what an engine run takes.
6. The kinds of test, with times from the Mac's test (the column model, 8 workers): Quick, about 1 hour
   (measured 53 min); Full training, overnight, 5 to 7 hours: 5 groups, 30 rounds of 20 agents, 3 survivors, the
   budget of a full training run of the column model, so it tests what a real run does on unseen winters; Every
   winter on its own, 4 to 5 hours and 9 GB of disk. Full training replaces Overnight (12 rounds of 12 agents),
   which was sized to fill a night at the wrong speed, takes about an hour and a half at the real one, and
   tested a training nobody runs. The ranges are as wide as one test leaves them: its 49 min do not say how
   much was training and how much the bar's SNOWPACK runs (a later round took between 60 and 119 s). The page's
   own estimate is the one to go by.

Measured, 4 cloud cores, 2026-11-19: timing the layer-story agents, which this machine had never run, took 9 s
(20 cases counted, 8 agents each: 0.154 s an agent a case) and the whole estimate job 12 s. Repeated timings of
the column model gave 0.12 to 0.17 s (24 to 48 cases): a shared machine varies that much, which is the reason to
measure where and when the run happens. A case's first agent takes about twice the others' time (0.21 to 0.26 s
against 0.11 to 0.15 s), so the mean an agent depends a little on the agents a case; one mean per family stays.
By plot the column model takes 0.13 s (Bow Summit), 0.12 s (Goat's Eye) and 0.19 s (Simpson) an agent a case.
A small real test with SNOWPACK (Simpson only, 9 winters in 2 folds, 2 rounds of 4 column agents; the smoke test
of ADR-125) gave that test's scores again to the decimal (trained 52.3, untrained 51.6, SNOWPACK 54.1) in 1 min
41 s. Its estimate beforehand was 3.6 min and named its guess: this machine had never timed a SNOWPACK run, and
the built-in 11.8 s stood where a run took 2.9 s. Estimated again afterwards: no SNOWPACK run to come (the 65
profiles are in the index under this code's stamp), 37 s. That one-plot test left the column model's mean at
0.24 s (680 agent runs, most of them Simpson's); the next estimate of a full test timed it again on the full
set's cases (0.136 s) and the one after that did not.

Consequences: no prediction, score, case or cached result changes. `lab/training/`, `lab/services/` and the
command line are outside the prediction-code hash, so no cache is invalidated by this change. The first estimate
of a family on a computer takes some seconds longer. The index entries a computer has were written without
stamps, so the first estimate after this update counts their engine runs as to come: up to a quarter of an hour
too long for a winter test on the Mac if nothing else changed since its last test, exact once the cases have
been run or served once. Not done: timing the engine on a computer that has never run SNOWPACK (it is named as
a guess instead); a cost model of the weather preparation a case's agents share; counting once, over the folds,
the engine runs of children with new physics; means kept apart by the cases they came from (a large run on
one plot still shifts the one mean a family has); and telling other work that has the cores (a competition,
another program): a timing made beside it measures a slower computer and does not know it.

Addendum, the time left while a run goes (2026-11-19, the owner's promotion check of the 13th round's best agent, 3
winters, 5 rounds of 6 agents). An hour and a half in, the bar said "part 1 of 3, about 33 h 26 min left" where the
estimate before the start had said 7 min to 3 h. Two flaws, whatever the check's real length turns out to be. The
estimate before the start counted the SNOWPACK runs of the first round as made: the update that morning had changed
the prediction code, so none of the original run's profiles could be used, and the index kept the first key it had
seen (item 3 above, fixed by this ADR). And the time left divided a round's whole time by the first cases of its
full scoring: a round that screens new physics on a few cases first (ADR-072) counts those cases, then the full
scoring from 0, while the time ran from the round's start, so right after a screen of some minutes the first ten
cases of the full scoring stood for the whole round, and the line could show tens of hours for some minutes. A
round now notes when the step its counter belongs to began (`step_started_at`, at the round's start, the screen and
the full scoring), the time left takes that step's own pace, and the share done leaves the screen's counter out. A
run of older code has no such note and is read as before. Still rough: until a round of a part has ended, a part's
later rounds are taken to cost what its first round costs (with SNOWPACK agents the first round is the dearest: it
makes the profiles the later rounds reuse), and the parts still to come what the current one costs (a later fold
reuses most of an earlier fold's profiles).

## ADR-127 Stability check: do SNOWPACK's stability numbers point at the layers that broke in the pits' tests? (owner, 2026-11-19)

Context: the owner saw SnowpackBC's charts of Punstable and SK38 / critical crack length and asked how to use such
measures. An inventory of the observed set (2026-11-19, duplicates removed) found 448 of the 663 study-plot pits of
the four plots with a usable stability test (type, result and the height where it broke): 868 tests, 816 of them
compression tests, 27 extended column, 19 deep tap, 5 propagation saw, 1 rutschblock. Outside the locked winters
394 pits hold 714 broken layers. "No break" results are almost never recorded, so a test says where the column
broke, not where it held. The SNOWPACK profile files already hold SK38 (0533), critical cut length (0606) and RTA
(0607) for every element (lab template `OUT_STAB = TRUE`; codes as written in the profile header of the pinned
build), but the engine reader kept only SK38 and no score or agent used any. Punstable (Mayer and others 2022) is a
separate model; downloading SLF's would be a new data source and is not part of this change. The owner chose
"Build the check only" (2026-11-19): a check that scores nothing in the competition and tunes nothing.

Decision: `snowagent lab stability-check` and the app page Competitions and checks › Stability check
(`lab/services/stability.py`). For every case of the `all` set whose withheld pit has a test that broke at a known
depth (the locked winters left out unless `--include-locked`), each chosen agent's SNOWPACK run is made again
exactly as the agents make it (`VisiblePackageEngine`, the agent's physics genes), and the profile at the valid time
is read for SK38, critical crack length and RTA. A fourth number is the lemons count of the model's own layers
(McCammon and Schweizer 2002: persistent grains, grain size >= 1.25 mm, hardness <= 1.3, grain size difference
>= 0.75 mm, hardness difference >= 1.7, top 0.18 to 0.94 m deep). Per pit and number: does the layer it calls
weakest lie within 10 cm of a break (a share when layers tie), against chance (the share of the column within
10 cm of a break: what a pick at a random depth scores); and what share of the breaks it flags by its published
threshold (SK38 <= 1, crack length <= 0.4 m, RTA >= 0.8, 5 lemons) against the share of the rest of the column
it flags. Both for every break and for breaks that were easy and sudden (compression or deep tap test in 20 taps
or fewer, or while cutting, with a sudden planar, sudden collapse or pop break; an extended column or propagation
saw test that propagated). Pooled per agent, with a 90% range of (hit rate - chance) from resampling whole winters,
and per plot. The simplest choices consistent with the principles:
- Model depths are stretched to the pit's measured snow depth before matching (where in the column, not how deep;
  the depth score covers depth).
- The column looked at ends at 1.2 m or 10 cm below the deepest break, whichever is deeper (compression test
  columns rarely go deeper, so a model weak layer below that could not have been tested).
- Tests at depths within 2 cm in one pit are one broken layer.
- The SnowPro 3.0 and 3.1 files keep 339 compression test results only in the raw text ("Compression H - Hard
  21 SC"); `parse_test` reads them there. The pit reader (`obs/snowpro.py`) is left as it is for now: changing it
  changes the prediction-code hash and the observed set, so every cached forecast and case on the owner's Mac
  would be made again for no change in any forecast. Worth doing with the next change that rebuilds the cases.
- Agents that do not run SNOWPACK (column, analogue, persistence, weather rule) have no stability numbers and are
  not offered.

Consequences: no prediction, score, case or cached result changes; the module, the command line and the page are
outside the prediction-code hash. The check costs one SNOWPACK run per pit and agent (restart states shared within
the check, then deleted); each finished run is saved, so the same check id resumes. Its answers are a reading of
SNOWPACK's numbers against flat-plot tests, not a calibration: SK38 assumes a 38 degree slope, flat-plot tests
break less readily than slope tests, and Punstable was trained on slope rutschblocks. If a number finds the broken
layers clearly better than chance, the next steps are the owner's call: an instability-aware weak-layer score
(a scoring change), or a Rockies Punstable trained winter by winter on the open winters, with the locked winters
kept for its final test.

## ADR-128 The last pit's facets stay soft and faceted: a fixed on/off switch for the column model (owner, 2026-11-19)

Context: the owner's first winter-by-winter test of the column model (ADR-125, Quick) tied SNOWPACK overall (62.2
against 62.1) but lost 2014-15, 2018-19 and 2020-21 by 5 to 9 points. A cloud rerun of the three groups holding
those winters reproduced the Mac's trained and untrained scores exactly. On training winters only (the locked
winters and Parker Ridge were never read), the losses sit in forecasts that start from an old pit: over the 510
held-out pits of the rerun, the trained agents were +2.6 points against SNOWPACK with no earlier pit, +0.5 within two
weeks, -1.2 at two to four weeks and -9.5 beyond four weeks, and the three winters have the most long waits. In
the clearest case (Bow Summit, 2019-03-09, 57 days after the last pit) the model turned the pit's soft basal facets
(1F to 4F) into rounded grains at Pencil to Knife; the pit showed soft depth hoar. Two causes in the column model:
an element of the start pit takes the observer's hardness shifted by the density-hardness relation as it settles,
which hardens faceted snow that in reality stays soft, and facets round back to rounded grains after
`col_round_hours` under a weak gradient, which the model's basal gradient reaches in a few weeks. Write-up for the
owner (Claude Doc): https://claude.ai/artifact/8S38oatgzpm3Z5wfBrc7J8; scripts and per-case results in the
project's shared folder (lab/analysis/bad-winters-2026-11-19/).

Rule fixed before the checks: a change counts only if it also helps the 22 training winters other than these three.
The candidate below has no tuned number. On the untrained column model (with the new-snow weak factor at 0.4, the
setting training effectively finds) it added +0.38 points on the other 22 winters (90% range from resampling
winters +0.21 to +0.59, better in 18 of 22) and +1.25 on the three; on the three rerun groups' trained winners, on
winters they had never seen, +0.49, +0.37 and +0.72 (better in 13 of 15 winters). Rejected in the same way, because
they helped only the three winters: evaporative cooling in the surface energy balance (other winters -0.10), a
slower rounding setting alone (+0.02); also tried: the model's depth pulled down to the snow depth sensor (-0.11), no
faceting in dense snow (+0.06), faceting fastest near -5 degC (+0.19).

Decision:
1. A gene may be `fixed: true` in `config/lab.yaml`: a run-level switch, not a setting to evolve. Mutation and
   crossover never change it and draw no random numbers for it (a seeded run without the switch repeats exactly; a
   test pins the mutant and crossover hashes of the code before this change), the sensitivity screen (ADR-123)
   skips it and the drift measure (ADR-089) does not count it. A genome without the gene (any file saved before)
   takes its default, and at its default the gene is left out of the genome hash, so every existing genome keeps its
   id, name and lineage.
2. The column family gains the block `col_switches` with one such gene, `col_old_facets` (off/on, default off). On:
   the start pit's facets do not round back to rounded grains in dry snow (facets the model makes itself still can),
   and the pit's facet and depth hoar layers keep the observer's hardness instead of hardening as they settle.
   The other column structures (process, scorecard) do not carry the block and behave as before.
3. A run starts with it on from the standard model `column-old-facets` (`--initial column-old-facets`, or any
   genome file with the gene on); every agent of that run keeps it on. Off is the default everywhere, so nothing
   the owner has run or frozen changes. As with any code change, the training cache's prediction context changes,
   so stored predictions are made again once (column agents take seconds).
4. Whether to start the next column-model trainings with it on is the owner's call after the winter test with the
   switch on and off (results below).

Winter test, cloud, column model, Quick (5 groups, 6 rounds, 10 agents, seed 0), 2026-11-19, 877 pits of
25 training winters, locked winters not read. Off = the owner's run reproduced (same scores as on the Mac).
Mean of the held-out pit scores:

| | switch off | switch on | SNOWPACK |
|---|---|---|---|
| untrained model | 59.9 | 60.3 (21 of 25 winters better) | 61.8 |
| trained winners | 61.8 | 61.5 (13 of 25 winters better) | 61.8 |

Trained, the three bad winters: 2014-15 -0.9, 2018-19 +1.5, 2020-21 +2.3 (on minus off). By time since the
last pit, untrained: +2.2 beyond four weeks, +0.2 to +0.4 otherwise; trained: -1.2 to +0.4 with no pattern.
Two trainings that differ only in this switch end up with winners up to 4 points apart in a winter either way,
so the trained difference (-0.3) is within the training's own randomness, and training with the switch on
gained less (+1.2 against +1.9). Verdict: the switch helps the model it starts from, steadily but by little;
after this short training it makes no clear difference. It stays off by default; nothing is turned on.

## ADR-129 Score weights moved toward weak layers and layering; a run keeps the weights it started with (owner, 2026-11-19)
The owner: "I think we need to drop depth to 10% and raise weak layer, and layering ... Weak layers and layering is
really what we are looking for in the end", and approved the split depth 10, layering 35, weak layers 30,
confidence 15, robustness 10 (before: 20, 30, 25, 15, 10). The components themselves are unchanged (scoring
version 5 stays); only `config/lab.yaml` `scoring.weights` changes, so new runs, competitions, checks, the blind
test summary and the Jasper lab (which extends this config) use the new weights.

- A training run keeps the weights in its plan (like its scoring version, ADR-088): resuming a run started under
  other weights ranks, selects and stops as it began, with a note in its log, instead of refusing. So the run on
  the owner's Mac when this merges finishes under the old weights; its result is re-scored separately.
- The training report reads the run's own weights for "biggest improvement" and the specialists' table.
- Stored per-case component scores are enough to re-score any finished run, check or competition under any
  weights without running a model; the 2026-11-19 re-score did that for every run with saved scores.

Re-score of the saved results (scores out of 100, old weights then new; "SNOWPACK" is standard SNOWPACK on the same
pits):

| result | old | new |
|---|---|---|
| Training run of 2026-11-19, winner vs SNOWPACK, 25 training winters | 61.1 vs 58.3 | 60.2 vs 57.9 |
| same, locked winters 2023-26 (68 pits) | 58.9 vs 56.1 | 58.1 vs 55.5 |
| same, Parker Ridge (227 pits) | 58.4 vs 56.2 | 59.1 vs 56.7 |
| Promotion check of that winner (91 held-out pits, 3 winters) | 56.7 vs 56.3, pass | 55.7 vs 55.0, pass |
| Winter-by-winter test, column model (877 pits) | 62.2 vs 62.1, 14 of 25 winters better | 62.0 vs 61.6, 13 of 25 |
| Full check of the third run's winner (945 pits) | 52.1 vs 52.2, fail | 50.5 vs 50.8, fail |
| 945-pit comparison, snowfall fix vs new-snow check | 61.9 vs 60.9 | 61.4 vs 60.7 |
| 945-pit comparison, new-snow check vs snow-depth sensors | 60.9 vs 58.6 | 60.7 vs 58.1 |

No verdict flips on the stored scores. Two effects of selection under the new weights, which a re-score alone
cannot show:
1. Replaying the 2026-11-19 run's own selection rule (evenness across winters and plots, ADR-087, and the drift
   penalty, ADR-089) on all 58 agents it scored, standard SNOWPACK ranks first under the new weights (57.9 against
   57.8 for the best evolved agent); the winner ranks sixth. The winner's lead on the training winters came partly
   from snow depth (63.4 vs 59.2), which now counts half as much, while the evenness penalty is unchanged. In the
   three training runs of the promotion check the same replay picks standard SNOWPACK in all three folds, so the
   check rerun under the new weights would most likely end level with SNOWPACK, not pass. The October runs 3 to 6
   keep an evolved agent on top under the replay (their winners rank first to third).
2. On the locked winters and Parker Ridge the winner's lead holds or grows (+2.6 and +2.5 points), and on weak
   layers alone it is ahead on both (60.5 vs 56.8, 64.0 vs 56.8).

Cheat test (ADR-099's four fake forecasts made from standard SNOWPACK's 945 forecasts of the snowfall-fix
comparison, re-scored in the cloud from the stored forecasts and pits): the real forecast scores 61.9 against
52.1 for the best fake under the old weights, 61.4 against 49.8 under the new ones; its margin grows from 9.8 to
11.6 points. A fake keeps SNOWPACK's depth and loses on layering and weak layers, which now weigh more. Among the
real families, only the crude weather rule closes on SNOWPACK (19.5 to 18.3 points behind on training winters);
persistence and the analogue fall further behind.

## ADR-130 Training the lab's own models in a cloud computer: the same runs, checkpointed after every round (owner, 2026-11-19)

Context: the owner asked (2026-11-19) to run real training of the lab's own models in the cloud while his Mac does the
SNOWPACK work. A cloud computer here has 4 cores, is thrown away after a while, and work there pauses for hours at
usage limits. The lab's training already commits every round atomically and resumes from its run folder (the run
registry is repaired on resume), but that folder lives in the computer's own `data/lab`.

Decision: two small scripts, no change to the training loop, scoring or cases.
- `scripts/cloud_train.sh RUN_ID [lab train options]` runs `snowagent lab train` and, after every finished round,
  writes the run's folder and the scored-pair cache as two archives to a lasting folder (`CHECKPOINT_DIR`, default the
  project's shared folder `lab/cloud-runs`), each written beside and renamed so a reader never sees half of one. Called
  again on a computer that lacks the run, it restores both and adds `--resume` (the stored plan wins).
- `scripts/cloud_queue.sh` runs the lab's five no-SNOWPACK structures (column, process, recipe, story, scorecard),
  full and then trimmed, one after another with one budget, each with the Parker Ridge check; rerunning it skips
  finished runs and resumes a cut one.
- The first queue's budget: 15 rounds of 20 agents, 3 survivors, seed 0, the default locked winters (2023-24 to
  2025-26) and automatic stop (8 flat rounds). Half the rounds of the app's 30-round presets, chosen from measured
  speeds on the cloud computer (0.13 s an agent a case for recipe to 0.32 s for story, 4 workers: 9 to 21 min a
  round, about 2.3 to 5.3 h a run, about 20 h for the five full runs). Earlier runs gained their score by rounds 5 to 8
  and auto-stopped near round 13, so 15 rounds is expected to reach the same place for most of them.

Consequences: results are the same kind as a Mac run (same cases, scoring version and locked winters) and can be
copied into the Mac's `data/lab/outputs/training` to show in the app. The fresh-computer setup is
`bash scripts/setup_env.sh --data`, `snowagent lab prepare --workers 4`, `lab init`, `lab import`, `lab build-cases`
and the Jasper area setup (about 35 min; the SNOWPACK engine builds with the lab's patches, so SNOWPACK runs are
possible in the cloud too, slower than the Mac).

Addendum (2026-11-19): the first cloud queue (`cloud1`) started on main 211ee7b, before ADR-128 (old-facets switch)
and ADR-129 (score weights) merged. Its runs keep the scoring weights they started with, so they compare with each
other and with Mac runs of that code, not with runs started under ADR-129's weights.

## ADR-131 Keep one challenger among the survivors (2026-11-20)

Context: the owner's overnight run of 2026-11-20 (Tuned SNOWPACK, seed 3, Family slots on, 20 rounds, stopped at
round 18) named standard SNOWPACK the best agent in every round. Survivors are ranked by the composite less the
unevenness penalty (ADR-087) and the drift penalty (ADR-089), both measured against standard SNOWPACK, so standard
SNOWPACK always pays nothing: a challenger had to lead it by about 0.015 to 0.026 composite just to rank above it.
That is the safeguard working as designed for the choice of the best. The waste was in the second survivor slot:
in rounds 5 to 9 it went to near-copies of standard SNOWPACK (drift 0.07 to 0.12, spread 0.004) that scored below
it (0.5830 vs 0.5833), ahead of agents that beat it (0.5938, 0.5946), so the run bred from SNOWPACK and its copy.
From round 10 a real challenger held the slot (0.6087; locked winters 0.5786 vs 0.5607; Parker Ridge 0.5413 vs
0.5620) and stayed 0.0008 short of the best's selection score until the run stopped itself.

Decision: new runs keep one challenger. The best and the ranking are unchanged; when some agent beats the best on
the raw composite and no other survivor does, the last survivor slot goes to the first such agent in the ranking
(so the evenness and drift penalties still order the challengers). The locked-winter test and the Parker Ridge check
score the survivors as before, the challenger included. The plan records `challenger_slot: true`; a plan without it
(every earlier run and the promotion checks of those runs) keeps the plain order, so resumes are unchanged.

Limits: with two survivors this gives up the second slot's preference for evenness only when that slot would hold an
agent that does not beat the best. It does not lower the bar for being named the best or for promotion.

## ADR-132 The challenger slot keeps the highest average, not just any agent ahead of the best (2026-11-20)

Context: the owner's run of 2026-11-20 13:30 (seed 4, Family slots, ADR-129 weights, ADR-131 on) stopped itself at
round 10 with standard SNOWPACK best in every round (0.5792; locked winters 0.5548). From round 3 the second
survivor was r03-x01, a near-copy of standard SNOWPACK (drift 0.05, spread 0.002) that scored 0.5798, 0.0006 ahead of
it. ADR-131 acts only when no other survivor beats the best, so that hair's lead switched it off, and agents up to
0.6019 (rounds 5, 7, 10) were dropped every round. The near-copy's locked-winter score (0.5540) never moved, so the
stop rule ended the run after 8 flat rounds.

Decision: new runs record `challenger_slot: "highest"`. When the agent with the highest raw composite is not among
the survivors and beats the round's best on that composite, it takes the last survivor slot. The best, the ranking,
the scores, the locked-winter test, the Parker Ridge check and promotion are unchanged. Runs that recorded
`challenger_slot: true` (ADR-131) resume with that rule; plans without the key keep the plain order.

Limits: the challenger is chosen on the training average alone, so it can be uneven; it is scored on the locked
winters and at Parker Ridge every round like any survivor, and it can only be named best through the even ranking.
Under the ADR-129 weights the even ranking asks a challenger to lead standard SNOWPACK by about 0.025 composite
(spread ~0.03 x 0.5 plus drift ~5 x 0.002); whether that bar is right is the owner's call, not part of this change.

## ADR-133 A page that shows how agents' settings change as they evolve (owner, 2026-11-21)

Context: the owner asked for "something for the app that shows/visualizes the variables, genomes and weight
adjustments as the agents are evolved". A run already records every agent's full settings, parents, how it was made
and what it changed (`rounds/rNN/population.json`, ADR-066) and, while a round is being tested, its agents in the event
log (`round_started`). The Run results page shows one agent's changes as a table; nothing showed the run as a whole.

Decision: a new app page, Evolutions (training) › How agents change (`lab_app/pages/15_Agent_genes.py`, reading
through `snowagent.lab.services.genomes`). It shows, for the chosen run (the running one by default):
- what the run may change: the kind of model, how many settings its agents carry and how many the run may change
  (a trimmed run's short list, ADR-123; run switches never change, ADR-128);
- the score weights the run ranks agents with (frozen into its plan) next to today's (ADR-129), with a warning when
  they differ. These are the "weight adjustments" a reader might expect; they are not agent settings and training
  never changes them, which the page says;
- how far each round's best agent has moved from its family's standard settings: the total (the ADR-089 drift) and,
  per setting, a heat map in shares of each setting's allowed range (blue raised, red lowered, grey standard);
- one setting across every agent of every round, with the best agent's line and the standard value;
- one agent's settings (plain name, topic, standard, its value, change, allowed range, whether the run can change it,
  what it does) and its family tree inside the run, each step with how it was made and what it changed.
While a run is going, the round being tested appears at once (unscored, from the end of the event log, read
backwards because the log grows past 100 MB) and the page redraws itself when a round starts or finishes.
A run trained elsewhere (a cloud checkpoint `.tar.gz`, ADR-130) can be added from the page: one run folder holding
`run.json` and `rounds/`, extracted with the `data` filter; links, paths outside the folder, a cache archive or a run
already present are refused, and a checkpoint taken mid-run is marked stopped.

Plain names: every setting of the lab's own families now has a plain name (`ui/genes.py`), also used by the Run
results agent card; units read as words (°C per m, m/s). Agents keep their TV-character names; the evolutions' own
names come from the git-ignored `names.json` as before.

Limits: display only. Nothing is scored or changed, no run file is written except a run added from an archive.
"Standard settings" are the family's defaults, so a run started from a named standard model (for example
snowpack-era5-fix) or seeded from an earlier winner shows those starting changes as drift from round 1.

## ADR-134 Training starts from the best standard SNOWPACK and is measured against it (2026-11-21)

Context: the spot test of 2026-11-21 (top agents on 22 unseen winters, 295 pits) found every tuned SNOWPACK agent
+2.4 to +2.9 points ahead of plain SNOWPACK but only +0.4 to +0.8 ahead of the best standard SNOWPACK
(`snowpack-era5-fix`: snow depth sensors, new-snow check, snowfall fix), inside chance. The agents' one clear edge is
fewer false facet and depth hoar alarms. Training was built around plain SNOWPACK: round 1 started from it, the
drift penalty (ADR-089) counted distance from its settings, the evenness yardstick (ADR-087) was its winter-by-winter
scores, and the reports, the Watch the run page and the promotion check compared with it. The best standard sits
2.75 units of drift from plain SNOWPACK, a 0.55-point handicap in selection at the default penalty, as large as the
agents' whole lead over it. The top agents (Adriana Kensington, the seed-6 winner) found two of its three fixes but
not the new-snow check (new-snow weak factor 0.98 to 1.0 against 0.4), which is the fix that removes false weak
layers in new snow; the training reports credited them with gains the standard fixes already give.

Decision: new runs with SNOWPACK agents record `standard: snowpack-era5-fix` (`lab train --standard`, default the best
standard; `none` keeps plain SNOWPACK). Then: the standard model joins round 1 beside plain SNOWPACK (also in a
seeded run, so crossover can carry its fixes into the seeds); the drift penalty counts SNOWPACK agents' distance from
its settings; the evenness yardstick is its scores; the Watch the run page, the training report ("Compared with: best
standard SNOWPACK") and the Parker Ridge summary compare with it; a promotion check of such a run uses it as the bar.
The score, its weights, the locked winters, Parker Ridge (never trained on) and the blind test are unchanged. Plans
without the key (every run before this) resume and are checked as before. A run without SNOWPACK agents is unchanged
(ADR-118 already shows the best standard as its bar). A winter test of a kind of run with SNOWPACK agents now starts
its folds the same way, as new runs do.

Limits: round 1 costs one more agent (and SNOWPACK runs for its physics). The standard was itself picked from a few
standard versions using all winters, so beating it is a slightly harder bar than it looks. Whether the agents gain
on top of it is what the next run tests; the cloud check of the two top agents with the new-snow check added is in
the changelog entry.

## ADR-135 Training can aim survivor selection at the agent's weak spots (2026-11-22)

Context: the process switches winner passed its promotion check against plain SNOWPACK (pooled 61.5 vs 54.9 on 91
held-out pits) but on random unseen dates it is only about level with the best standard SNOWPACK
(`snowpack-era5-fix`, +0.5 to +1.1, not proven). It is better on facets, depth hoar and false weak-layer alarms, and
worse on crusts (44% found against 52%), on spring pits and on next-pit forecasts. Survivors are chosen on the
average over all cases, where those three kinds are a minority, so training has little reason to fix them.

Decision: `lab train --focus F` (0 to 3, default 0 = off). With F > 0 each case counts in survivor selection with
weight 1 + F x (next-pit forecast + pit dug March to June + pit with an observed crust), and the score adds
0.05 x F x the share of observed crusts the agent found. The consistency and drift penalties then apply as before.
The plan stores the value, so a resumed run keeps it; plans without it select as before. The score itself, its
weights, the locked winters, the Parker Ridge check, the reports and the promotion check are unchanged: focus only
changes which agents breed, and every result is still the plain score.

Limits: weighting the weak spots can cost the facet and depth hoar gain; the run's report compares both. F = 1
roughly doubles the weight of those cases; higher values were not tried.

## ADR-136 Process switches + melt, and training on spring and warm-spell pits (owner, 2026-11-22)

Context: on random unseen pits the process switches winner (Carver Daniels) is about level with the best standard
SNOWPACK (+0.5, not proven); it is better on facets, depth hoar and false alarms and worse on crusts (44% found
against 52%), spring pits and next-pit forecasts. The weak-spot run (ADR-135) gained nothing: the settings that make
spring crusts (melt, refreeze, water) are fixed at their textbook defaults in the process family (``FIXED_BLOCKS``),
so training cannot change them. The owner asked (2026-11-22) to "evolve Carver more", chose to unlock those
settings, "and then we will train and test on specific periods where there is warming or spring".

Decision:
- A new opt-in agent family `process_melt` ("Process switches + melt"): the process family's blocks plus the column
  model's `col_energy` (albedo, turbulent exchange, longwave offset, ground temperature, conductivity) and
  `col_water` (water held, refrozen share that makes a crust) blocks, 55 genes. The agent is the process agent; the
  genome's own energy and water genes replace the fixed defaults. At those defaults it predicts exactly as process
  switches (tested), so `process` genomes keep their meaning and ids, and nothing else changes for older runs.
- A process genome seeds a `process_melt` run with the new genes at their defaults (`genome.as_family`,
  `widen_seeds`: only when the new run starts with `process_melt` and not with `process`). Its parent is the
  process genome. So "Start from an earlier run's agents" with Carver's run starts from Carver exactly.
- `lab train --period spring | warm | spring_or_warm` (the Training page's "Pits to train and test on"): the run
  keeps only the cases of that part of the winter, for training, the locked test winters and the Parker Ridge check
  alike, so every score it reports is on that kind of pit. Spring: the pit was dug March to June (UTC month of the
  valid time). Warm spell: at least 6 hours with the air at or above 0 degC in the 72 hours before the pit, from the
  case's own visible weather (measured or reanalysis hours first, forecast hours where those are missing). These
  definitions were written before any run used them. The plan stores the period, so a resume keeps it; a plan
  without it uses every case. Selecting cases this way reads no score and no hidden pit.
- The Training page also gets the ADR-135 weak-spot weight ("Aim at weak spots", 0 = off), which was command-line
  only.

Limits: a period run's numbers are on its own pits and are not comparable with whole-winter runs; a winner still has
to be checked on all pits (and against the best standard SNOWPACK) before it replaces anything. Fewer cases make
the locked-winter and Parker Ridge results noisier. The new genes can also fit the training winters by chance;
the locked winters and Parker Ridge are the guard, as before.
## ADR-137 Carver Daniels, an evolved lab column model, is the site's main simulated snowpack (owner, 2026-11-22)

Context: the owner chose (2026-11-22, "lets put Carver as the main simulated snowpack on our app", then on the
decision card "Main, SNOWPACK one click away", and "keep it at Carver Daniels" for the name) to show the process
switches winner first on every plot. Carver Daniels is genome `2975778e…` (`r14-x04-process` of cloud run
`w129-process-seeded`): the lab's own column model with switchable processes (ADR-118, ADR-120), no SNOWPACK. The
evidence (`lab/analysis/process-vs-best-std-2026-11-21/report.md` in the project files): its lineage passed the
promotion check against plain SNOWPACK (pooled 61.5 vs 54.9 on 91 held-out pits); on 295 unseen pit cases it is about
level with the best standard SNOWPACK (`snowpack-era5-fix`, +0.5, 90% range crossing 0), better on facets, depth hoar
and false weak-layer alarms, worse on crusts, spring pits and next-pit forecasts. CLAUDE.md principle 1 and ADR-058
let an evolved agent reach site output only through that gate, and ADR-084 kept evolved agents to an experimental
option beside SNOWPACK.

Decision: the owner's choice overrides that gate for the site's default view only. What changes and what does not:

- **Which model.** `config/site_main_model.json` names the main model (display name, genome, source run, the
  evidence in a sentence). Swapping the genome for a better evolved one is replacing that file (the lab keeps
  evolving it); no page or pipeline code names the model. Only column-model families (`process`, `process_melt`, `column`) can be
  the main model; a SNOWPACK genome stays on the experimental route (ADR-084). No file: the site shows standard
  SNOWPACK first, as before.
- **How it runs** (`ops/main_model.py`). The lab agent's own code, not a copy: `lab.agents.column.run_hours` (the
  hourly loop of `simulate`, split out so the site can read the column at its output hours; the lab's predictions
  are unchanged, checked case by case on the synthetic lab) with the genome's genes and process extension. The
  season runs as the lab's cases see it: from bare ground at the season start until the first pit with layers, then
  from each pit (its layers, grains, hardness, temperatures) to the next. Weather: the site's plot forcing at the
  plot unit, with the lab's precipitation factors (gauge factor on gauge hours, ERA5 factor on reanalysis hours, raw
  on GFS hours, ADR-106) and the genome's plot snowfall gene; snowfall from the snow depth sensor to the switch
  (ADR-101), then precipitation. Profiles every 6 h (daily at 18 UTC in a reanalysis season) in the site's layer
  layout, daily snow depth, and a score at each pit against the last profile before it (from the run of the pit
  before, never the pit itself). A pit restarts the run at its observation time; the lab's cases see a pit only some
  hours later (profile delay), so the site's profile in those hours already uses it.
- **Traceability.** Each file carries run id, genome hash, forcing hash (of the hourly inputs), code version (hash
  of the column model's modules and this one), the model's name and family, and the pits the runs restarted from.
  Nothing writes back to any standard SNOWPACK state.
- **Files.** `web/data/<plot>/<season>_main.json`, listed in `sites.json` under the season's `main` key (so the
  deploy check and `restore-web` keep it, ADR-045/047), and `web/data/main_model.json` (the model's name, source and
  this decision). The daily `update build` runs the live season (about 11 s a plot); `snowagent update main-model
  --season Y` backfills past seasons, or reruns them after a swap. A plot whose run fails keeps its last file and the
  status page says so; the update never stops for it.
- **The page.** Weather input opens on the main model ("Carver Daniels: main model (evolved, no SNOWPACK)");
  every standard input is labelled "Standard SNOWPACK: ...". A banner under the profile says it is an evolved lab
  model, research and decision support only, not an avalanche forecast, with SNOWPACK one choice away. The season
  chart draws its depth first, with standard SNOWPACK beside it; the timeline follows the chosen input. A season
  without the main model's run opens on standard SNOWPACK.
- **Not changed.** Forecasts (fc1-3) are standard SNOWPACK's only; the main model shows measured-weather profiles
  until its own forecast runs are built. The pit-steered SNOWPACK nowcast, the new-snow check (ADR-104), the blind
  test, the public reports and the experimental agents are unchanged. Advisory label as before (principle 6).

Limits: the evidence is "about level, different strengths", not "better". The site's forcing is the site's
assembly, not the lab case builder's: the same stations and factors, but gap filling can differ hour to hour (on
the live season the two models' depths agree within 1 cm at all three plots on 2026-11-21). Past seasons show the
main model only after a backfill, which needs that season's ERA5 months where the run is.

Check on a past winter (2024-25, the site's own station forcing, 12 pits at Goat's Eye and Bow Summit, each scored
against the last profile before it): grain-class agreement 0.61 (standard SNOWPACK without pit updates 0.44,
pit-updated 0.63), hand-hardness error 0.68 steps (0.86, 0.71), layer-boundary F1 0.31 (0.27, 0.24), snow depth error
4.1 cm (6.7, 5.4). Few pits, and SNOWPACK's pit-updated scores use its nearest profile, so this shows the site run
behaves as in the lab, not that it is better.

## ADR-138 Training on Parker Ridge pits, with a plot left out for testing (owner, 2026-11-22)

Context: the owner asked (2026-11-22): "can we try training at Parkers and some others and then test at simpson?".
Until now Parker Ridge was score only (ADR-117, owner 2026-11-18): Banff's three plots trained and Parker checked. A
test at a plot the agents never saw needs both halves: Parker's pits as training cases, and Simpson kept out of
training, selection and tuning altogether.

Decision: `lab train --train-area jasper` adds the Jasper lab's cases (its own config and data root, as the area check
reads them) to every round's training cases, scored with the run's weights, seed and engine in that lab's own cache.
The run's locked winters apply to the area too: its pits from those winters are fixed in the plan
(`train_area.locked_case_ids`) and scored with the run's locked test after selection, so the stop rule and the
locked scores cover both areas. With `--plots` (e.g. `--plots BOW --plots GOAT`) a configured plot left out trains,
selects and locks nothing (as before), and now also keeps its own genes (named with its code, e.g. `snow_mult_simp`)
at their starting values: they are left out of the run's free-gene lists (plan `trimmed_genes`, with
`held_out_genes` recording why), since selection never sees that plot and mutation would only move them at random.
`--train-area` and `--area-check` cannot name the same area. The Simpson test itself is an ordinary
`lab compete --plots SIMP` of the winner beside the best standard SNOWPACK.

Limits: Simpson's snowfall comes from the Sunshine gauge near Goat's Eye (`plot_forcing.yaml`), so it shares storms
with a training plot and is not as independent as a new area. Agents must start from family defaults (not seeded
from runs that trained on Simpson). The analogue family's library still holds every plot's pits from training
winters; only the no-library families give a clean plot hold-out. Time estimates count the run's own cases only. A
run with free-gene lists shows in the app like a trimmed run.

## ADR-139 Parker Ridge on the public site, and a side-by-side view of the models (owner, 2026-11-22)

Owner, 2026-11-22: "can you add parkers profiles and study plot to the banff-snowpack app", "we also need to update
this site with how it works", "lets have the best evolved snowpack, Carver and observed beside each other ... as
visualizations on the main page", "you can show layers for the season for each simulated model as well"; and on a
decision card, "Yes, Claude adds it" (Bobby Bada Bing on the site-agents branch).

Decision:
- **A fourth plot, from its own recipe file.** `web.build.SITES` gains `parker_ridge`; its recipe stays in
  `config/new_sites.yaml` (ADR-108), whose new `site` block names the site plots and their forecast folders. Not
  moved into `config/plot_forcing.yaml`, which the lab reads as Banff's forcing (its engine-files hash and the
  Banff cases would change). `web.build._plot_cfg(plot)` gives a plot its file; `_cfg()` without a plot is
  plot_forcing.yaml with the new-site plot entries added, so `_cfg()["plots"][plot]` finds every site plot.
  `_dirs(cfg)` gives the station tables (`station_dir`), the ERA5 box (`era5_dir`) and the GFS/HRDPS folders.
- **Forcing.** Station weather from 2018-19 (Big Bend from November 2018; `STATION_SEASONS`), moved to the plot's
  height as the baseline does, with the north-west ERA5 box filling. Winters before that run on ERA5 alone with a
  neutral transfer (`era5_transfer: {ta_offset_k: 0, psum_ratio: 1}`), as the lab's Jasper test set runs them: only
  the winters with pits (2001-02 to 2013-14, each to the month of its last pit, as the data branch holds them).
  Nothing is fitted to Parker Ridge; it stays an out-of-sample test (ADR-117). The snow-depth sensor driving the
  site's SNOWPACK (ADR-102) is Big Bend's, 2.9 km away.
- **Forecasts and the live fill.** GFS and HRDPS at `parker_ridge_plot` (the plot's location) are extracted into
  `archive/forecasts/new_sites/{gfs,hrdps}`, never into the Banff archives (whose files the lab hashes). The GFS
  extracts of 2026-27 (14 September onward) were backfilled from the AWS archive with this change; the daily fetch
  retries GFS over the whole live season (AWS keeps every run) and HRDPS for 45 days. Past seasons have no forecasts
  at Parker Ridge.
- **Daily update.** `update fetch` gains a `new_sites` step (each part its own error boundary): Big Bend and Tangle
  Ridge from FTS360 since the start of the previous month (`newsites.jasper.update_stations`, shared with `ingest
  fts360 --section fts360_new_sites`: raw months archived in `archive/fts360/<key>`, converted to
  `data/interim/new_sites/stations`), GFS and HRDPS at the new points, and ERA5 months of the north-west box for the
  live season (and the previous one while a month is missing). `update bootstrap` restores the box's months from the
  Jasper data branch (`claude/lab-jasper-data`). `update build` needs nothing new: its loops run over `SITES`;
  `finish_season` checks the plot's own ERA5 box; the status page lists Big Bend and Tangle Ridge. The deploy check
  does not require a new site in `sites.json` until the deployed site lists it (then the reference check keeps it).
- **Models at Parker Ridge.** Standard SNOWPACK (pit-steered nowcast and free run), the main model (ADR-137) and the
  experimental agents (ADR-084, site code `PARK`, the lab's Jasper code; genes for other plots stay at their
  defaults there). The main model's pit restarts read Big Bend's snow depth like SNOWPACK.
- **Side by side.** A card at the top of the page: the main model, the best evolved SNOWPACK agent (the first
  SNOWPACK-family site agent with a run this season; standard SNOWPACK where none ran) and the observed pit at the
  selected time on one height scale, then the season's layers of every simulated model (main, agent, standard
  SNOWPACK) on one time axis. Names come from the data files. Bobby Bada Bing (training run
  training-20261119T001733Z-d5f826, round 12, snowpack-777a7e7a28; the only evolved SNOWPACK agent that passed a
  promotion check) was put on the site-agents branch on the owner's choice; site agents run the live season only,
  so past seasons show standard SNOWPACK in its place.
- **Text.** The brief and "How this works" describe the three kinds of model, Parker Ridge and its limits.

Check (this change's build, standard SNOWPACK, nothing tuned): Parker Ridge's modelled snow depth follows Big Bend's
sensor within 2-13 cm a day in most station winters (2022-23: 21 cm). Against the 34 plot pits of the station
winters (free run at the pit's time), snow depth is 26 cm too shallow on average (the plot, in the trees, holds
more snow than Big Bend's sensor reads), grain-class agreement 0.45, hardness error 1.1 steps; against the 86 pits of
the ERA5-only winters 42 cm too shallow, agreement 0.42, hardness 1.4 steps (the known ERA5 snowfall shortfall at
Parker, ADR-117). Banff (945 pits): agreement about 0.6. So Parker Ridge is shown as an honest out-of-area test,
not a calibrated plot; a depth or snowfall correction would be a separate, tested change.

## ADR-140 Named-layer check: observers' dated layer names score whether a forecast has that layer (owner, 2026-11-22)

Context: observers often name a layer by the day it formed ("Nov 5 crust complex", "April 10th suncrust", "Jan 7
interface"). The owner asked whether these notes could help training and chose "Build a layer-timing check". The
names are already kept on the evaluator side (`SnowLayer.date_tag`, or the layer comment in the SnowPro records) and
are forbidden in every visible file, so no agent can see them.

Decision: a read-only check, `snowagent lab named-layers --run <competition>` and the app page Competitions and checks
› Named-layer check. It reads a finished competition's stored forecasts and the withheld pits' named layers and asks,
for each named layer, whether the forecast holds a layer of the same kind (crusts with melt-freeze or ice forms,
facets and depth hoar together, surface hoar; or the grain class the pit recorded for that layer) present with
probability at least 0.5, within a tenth of the snow depth of it, depths as fractions of each column's own snow depth.
Chance is the share of random placements of a layer that thick that would also hit. Results are split by kind, by
when the layer formed (October-November, December-February, March-June), by training and locked winters, and by
whether the layer formed after the newest pit the agent saw (it had to build it from the weather) or before (it could
carry it forward). A tag is a named layer when a month can be read from it; the year is the pit's winter. Rules fixed
before any agent was scored with them.

Why not a formation date on forecast layers: forecasts carry no dates by design (agents see and return no absolute times), and
adding one would change the prediction contract. The pit's date is enough to tell built layers from carried ones.

Not a score change and not used in selection. It can become a score part only after it proves to separate agents.

First trial (cloud, all 945 cases; 193 named layers in 119 pits, 221 cases): Carver Daniels (process switches) 73%
hit, chance 50%; snowpack-era5-fix 77%, chance 53%; process default 73%, chance 53%. Layers formed since the last pit:
Carver 60% (chance 44%), era5-fix 64% (chance 45%), 98 cases. Locked winters: Carver 78%, era5-fix 72% (50 cases).
Above chance the two are tied (+23 and +24 points, 90% range by winter about +19 to +28 for both). Facets and depth
hoar hit by chance almost always (chance 78-91%), because both models put faceted layers through much of the column:
that row says little. The named-layer table is also exported for studies (crust formation and decay).

## ADR-141 Crust gate for the process switches: which warm spells leave a crust (owner, 2026-11-22)

Context: the crust study (2026-11-22) found that crusts at the plots form in warm spells (and in spring sun), but only
about one warm spell in six leaves a crust the next pit records; Carver Daniels made a new crust in 36 pit intervals
of which 8 matched. The owner approved teaching Carver which spells make crusts, learned on training winters only.

Decision: a fixed process switch `proc_sw_crustgate` (off) with four fixed genes. A warm spell starts with an hour
above 0 degC and ends after 24 hours below; its rain and hours above 0 degC count. Strong-sun days (24-hour mean
sunlight at least `proc_cg_sun_wm2`) count in a row. The gate is open when the spell had at least `proc_cg_rain_mm`
of rain or `proc_cg_warm_h` hours above 0 degC, or after `proc_cg_sun_days` strong-sun days in a row. A closed gate:
a refreeze leaves no crust. An open gate: the column's crusts form as before, and if none did, the topmost refrozen
element becomes one (once per spell or strong-sun day). Fixed genes keep every saved process genome's hash and
predictions (ADR-128); `genes_of` fills the new genes from the allow-list defaults.

Learning (training winters only, Banff 1997-2023): 18 settings (rain 1/3/30 mm x 8/24/96 h x 2/3 sun days), picked by
the F1 of new crusts between pits (the crust study's rule) with the composite no lower. Picked: 1 mm, 24 h, 2 days
(the genes' defaults stay neutral; the setting is in the genome). Leave-one-training-winter-out: the same pick 17 of
20 times; held-out new crusts 9 right / 17 extra vs Carver 4 / 19.

Result (one look at locked and Parker after the pick): new crusts right/extra, training 10/12 vs Carver 4/19 (best
standard SNOWPACK 14/18); locked 1/3 vs 0/5 (2 real); Parker 2/3 vs 2/4 (5 real). Composite per case vs Carver:
locked -0.24 (90% -0.86..+0.19), Parker -0.05: a tie. Not adopted for the site; the switch stays off. Report:
project files lab/analysis/crust-gate-2026-11-22/report.md.

## ADR-142 Facet and depth-hoar placement of the process switches: the old-facets switch joins the process families (owner, 2026-11-22)

Context: the named-layer check (ADR-140) on the owner's Mac competition of 2026-11-22 (945 Banff cases) gave Carver
Daniels (process switches, r14-x04) 78% hits on named facet and depth-hoar layers at 78% chance, and
snowpack-era5-fix 96% at 91%. The owner agreed to make facet placement Carver's next fix. Two checks first, both
from stored forecasts, on training winters only:

1. A depth-slice check (each column cut into 50 slices of its own snow depth; observed faceted slices against
   forecast faceted slices, presence probability at least 0.5). The pits are faceted in 66% of the column (87% of
   the bottom third), so any model that follows them hits a named facet layer "by chance" most of the time; the
   named-layer row rests on 31 pits. Carver forecasts facets in 63% of the column (found 78.5% of the faceted
   slices, 82.7% of its faceted slices right), era5-fix in 70.5% (85.5%, 80.3%). Above a random placement of the
   same amount both gain the same (+0.156 and +0.149). The gap is the upper third, the snow since the last pit:
   Carver finds 49% of its faceted snow, era5-fix 62%, both about half right there. Carver's missed slices are
   mostly forecast as rounded grains or decomposing snow. Facets Carver grows in new snow carry probability 0.499
   (presence 0.55 x new-snow weak factor 0.90), just under the forecast line, which training found pays.
2. Fourteen single changes to Carver, scored on the 877 training-winter cases (per-case composite against Carver,
   90% range from resampling winters): the last pit's facets kept faceted and soft (the ADR-128 switch) +0.42
   (+0.21 to +0.62, 21 of 25 winters better), with faster weak-gradient rounding off as well +0.49; showing the new
   facets (weak factor 0.95) -1.24; near-surface faceting on -0.9 to -1.0; a lower faceting gradient -0.46;
   faceting in denser snow -0.06 to +0.35 with the switch. Adding facets anywhere adds more false ones than real
   ones under the standard score.

Decision: the process and process_melt families carry the block `col_switches` (gene `col_old_facets`, fixed, off),
as ADR-128 did for the column family, and `process-old-facets` is a standard model. Off is the default, so every
saved process genome keeps its id, name and predictions. A cloud run (`oldfac-process-seeded`) retrains Carver's
genes with the switch on. Whether the site's main model changes is the owner's call after its locked-winter and
Parker Ridge results.

Results (cloud, 2026-11-23). The run `oldfac-process-seeded` (start: Carver with the switch on; 20 agents a round,
3 survivors, seed 11, Parker Ridge check) stopped itself after round 9 (no locked-winter gain for 8 rounds), 2 h 48
min. Per-case composite against snowpack-era5-fix on the same forecasts (training 877 / locked 68 / Parker Ridge
227): Carver +1.15 / +1.88 / +0.05; Carver with the switch +1.57 / +2.02 / +0.40; the run's winner r07-x01 +1.78 /
+1.66 / +1.44. The winner trades locked winters for Parker Ridge and forecasts even fewer facets in the upper third
(found 46%), so it is not used. Carver with the switch is a small gain in all three sets; the upper-third facets
need a model change (how facets grow in new snow), not tuning. Report: project files
lab/analysis/facet-placement-2026-11-22/report.md.

Owner's choice (2026-11-23, "stick with the Carver with the old facets"): the site's main model (ADR-137) is Carver
Daniels with the switch on, genome `0c817319d3…`, still shown as Carver Daniels.

## ADR-143 Facets by hours: faceting counts the time under a strong gradient, not how strong it is (owner, 2026-11-23)

Context: after ADR-142 the owner agreed to work on facets in the snow since the last pit, where Carver and
snowpack-era5-fix each find about half of the faceted snow. Diagnosis on training winters only (Carver with old
facets kept, every element of the snow since the last pit tracked hour by hour and labelled with the withheld pit's
grain at the same relative depth; 877 cases): the model's facets in new snow were right 47% of the time and found
54% of the faceted snow. The model's top 10 cm ran about 5 degC colder than the pits' thermometers (2 to 3 degC at 10
to 30 cm), but warming it (+20 W m-2 longwave, or stronger turbulent exchange) left placement unchanged. What
separates faceted from unfaceted new snow is how many hours it spent under a gradient above the faceting threshold
(alone, area under the curve 0.82), more than the model's faceting progress (0.76) or its facet/no-facet call
(0.68). The model's progress grows with how far the gradient is above the threshold, so brief, very strong
near-surface gradients made false facets and long moderate ones were missed.

Decision: a fixed switch `proc_sw_duration` (off by default, every saved genome unchanged) caps the excess at
`proc_facet_excess_cap` (fixed, default 1): above the threshold an hour counts about the same whatever the gradient.
Tested on Carver with old facets kept, training winters only (per-case composite, 90% range from resampling
winters): duration alone +0.37 to +0.66; the temperature and density brake (`proc_sw_kinetics`) off alone -0.43;
both together, by hours needed for facets, 70 h +0.65, 100 h +0.95 (23 of 25 winters), 120 h +1.18 (+0.84 to +1.57,
21 of 25), 140 h +1.25. 120 h, the middle of the three, was chosen before the locked winters and Parker Ridge were
read: cap 0.2, `col_facet_hours` 24, kinetics off. Standard model `process-facet-hours` (from the process
defaults with these settings and old facets kept).

Results, once, against snowpack-era5-fix per case (training 877 / locked 68 / Parker Ridge 227): Carver +1.15 /
+1.88 / +0.05; Carver with old facets kept +1.57 / +2.02 / +0.40; with facets by hours +2.75 / +3.32 (won 45, lost
23) / +1.99 (90% range +0.11 to +3.73, won 131, lost 96). Depth slices, training: faceted snow found 82% (was 79%),
right 84% (was 83.5%); top third found 51% (49%), right 58% (53%). Named-layer check: layers formed since the last
pit 66% at chance 46% (was 60% at 44%); facets and depth hoar 83% at 79%; rain crusts 45% (was 55%, 22 cases). Not
the site model until the owner says so.

Owner's choice (2026-11-23, decision card "Yes, put it on the site"): the site's main model (ADR-137) is Carver
Daniels with old facets kept and facets by hours, genome `b7caa2e918…`, still shown as Carver Daniels.

## ADR-144 Stability check for models without SNOWPACK: the four-sign count in a model's own layers (owner, 2026-11-23)

Context: the stability check (ADR-127) reads SNOWPACK's stability numbers (SK38, critical crack length, RTA) and the
lemons count of SNOWPACK's layers, and asks whether the layer each calls weakest sits where the withheld pit's
stability test broke, against chance. Carver Daniels, the site's main simulated snowpack since ADR-137 (process
switches, no SNOWPACK), writes none of those numbers and no grain size, so the check could not run on it. The owner
asked for an equivalent for Carver and the lab's other models without SNOWPACK, scored the same way so the results
compare directly with SNOWPACK's.

Decision:
- An agent that does not run SNOWPACK (column, process, process_melt, story, scorecard, recipe, persistence, weather
  rule) is checked on its own forecast at the case's valid time: the layers the site shows (median depths, first
  grain form, hand hardness). It runs as the competition runs it (same seed per case); no SNOWPACK. Analogue agents
  (they need the library of other winters) are not offered.
- One number for every model, the **four-sign count** (`lemons4`): the four lemons signs (McCammon and Schweizer
  2002) that need no grain size: persistent grains (FC, DH, SH, FCxr), hardness F+ or softer (index <= 1.3), a
  hardness jump of 1.7 or more to the layer above or below, top 18 to 94 cm deep. The layer with the most signs is the
  model's pick (ties share the pick by thickness, as before); 3 or more of 4 flags a layer as weak, the same share of
  signs short of all as the six-sign threshold (5 of 6). Fixed before any result; nothing tuned.
- SNOWPACK's runs get the same count from their own layers, beside their own numbers. The six-sign `lemons` is left
  out for a layer with no grain size (it would only cap the count at four). A SNOWPACK check finished before this
  ADR gets the four-sign count by running the same check id again: its runs are kept, so only the scoring is redone
  (the page offers **Re-score this check**).
- The report and the page open with one like-for-like table of the four-sign count for every agent of the check.
- The agent `main` is the site's main model (`config/site_main_model.json`) and is the page's default choice. The
  standard models without SNOWPACK (`column-old-facets`, `process-old-facets`, `process-facet-hours`) and training-
  run agents of those families, which the check refused or would have run through SNOWPACK, now run on their own
  layers.

Not done: a grain size for the column model (it has none; an assumed size per grain form would add signs that only
repeat the grain-form sign), and the column model's own state (faceting progress, temperature gradient) as an extra
pick: the check scores what the site shows. Both can follow if the four-sign count is close to chance.

Consequences: no prediction, score, case or cached result changes; the module and page are outside the
prediction-code hash. A check of a model without SNOWPACK takes minutes, not hours. The check version is
`lab-stability-check-2`. Decision support only, not an avalanche forecast.

## ADR-145 Stability check scores 1 cm slices, so coarse and fine layers compare fairly (2026-11-23)

Context: the first run of ADR-144 (cloud, 590 pits of the open winters, the same pits and SNOWPACK numbers as the
owner's Mac check) gave Carver Daniels 59% hits at 54% chance on the four-sign count, against 46% at 34% for
SNOWPACK. Carver's chance was higher because the check worked on whole model layers: a layer counted as "at the
break" if any part of it came within 10 cm, and Carver's merged layers are often 20 to 60 cm thick where SNOWPACK's
elements are 1 to 3 cm. Coarse layers raised the hit rate and the chance together, so the two models were not
measured on the same footing.

Decision: before scoring, every model layer (after stretching to the pit's depth and counting its signs) is cut into
equal slices of at most 1 cm with the same values. The weakest spot, the chance, found and also-flags then count
only the part of a layer that lies within 10 cm of a break. The signs themselves (neighbour jumps, depth) are still
counted on the model's own layers. Check version `lab-stability-check-3`; a finished check is re-scored by running
the same check id (runs kept).

Result (cloud check, 590 pits, 1,076 broken layers, winters 1999-2000 to 2022-23, locked winters left out; SNOWPACK
numbers moved by at most 1 point and match the owner's Mac check):

| Four-sign count | Hits | Chance | Easy and sudden: hits (chance) |
| --- | --- | --- | --- |
| Carver Daniels | 40% | 33% | 30% (25%) |
| standard SNOWPACK | 45% | 33% | 35% (25%) |
| snowpack-era5-fix | 45% | 33% | 35% (25%) |

Carver's pick is better than chance (90% range of hits minus chance from resampling winters +4.5 to +8.6 points)
but 4.9 points behind snowpack-era5-fix's on the same count (90% range -8.7 to -1.0) and 16 points behind
SNOWPACK's SK38 (57%). By plot: Bow 45% (chance 35%), Goat's Eye 37% (33%), Simpson 28% (29%).

## ADR-146 The site shows Alberta Time (UTC-6) from 1 November 2026, MST before (owner, 2026-11-23)

Context: the site showed every time in fixed MST (UTC-7, the station-log convention, `MST_H = 7` in `web/app.js`).
Alberta stays on UTC-6 all year from 1 November 2026 (ADR-111 already reads profile exports that way), so a time
shown as "07:15 MST" was an hour behind the clocks of the people using the page. Asked whether to switch the site to
UTC-6, the owner answered "yes, switch the time zone".

Decision: the page uses the same fixed switch as `obs.localtime` (ADR-111): times before 2026-11-01 07:00 UTC
(midnight MST) are shown in MST (UTC-7) as before, and times from then on in Alberta Time, "AT" (UTC-6). A fixed date,
not `America/Edmonton` from the browser, so the page does not depend on the browser's time-zone data and past seasons
read exactly as they always have. The local-time helpers sit in one block of `web/app.js` (`toLocal`, `fmtLocal`,
`localDateStr`, `localToUtc`, `outputHours`). The hours offered in the Time menu are the local hours of the model's
outputs (00, 06, 12, 18 UTC) on the selected day: 05, 11, 17 and 23 MST before the switch, 00, 06, 12 and 18 AT
after; seasons with one daily output (18 UTC) offer 11 MST or 12 AT. The local clock goes from 23:59 MST to 01:00 AT,
so 00:xx on 1 November 2026 does not exist; `localToUtc` takes it as the switch itself (an earlier draft mapped it
an hour back, and the month-by-month loops that draw the axes then never moved past October). The Date label loses
"(MST)", and "How this works" says which zone applies when. Data files, the build and the scores are unchanged:
data stay in UTC.

## ADR-147 SK38 for the lab's own column models, and SK38 of a column without layers (2026-11-23)

Context: the stability check (ADR-127, 144, 145) found Carver Daniels' four-sign pick 4.9 points behind
snowpack-era5-fix's (40% vs 45% hits, chance 33%) and gave models without SNOWPACK no other number. Asked to find
why and close the gap, the study (scripts and per-pit tables in the project files, `lab/analysis/weak-layer-pick-
2026-11-23/`) found:

- The four-sign gap is how layers are drawn, not physics. SNOWPACK is checked on its own elements (median 101 per
  profile), Carver on the merged layers the site shows (median 10). SNOWPACK's elements merged the same way (same
  grain class, hardness within 0.48) score 39.8%, the same as Carver's 39.9%; Carver's own elements score 42.1%. The
  observed pits themselves, as the observers drew them, score 42.4% (chance 34%). The count's depth sign is set by a
  layer's top, so a thick layer loses or gains it over its whole thickness.
- SK38 needs no grain size: shear strength from density and grain type, the load above and a skier's stress, all
  in a column model's elements.

Decision: for the column families (column, process, process_melt) the check also reads the agent's own column at
the valid time (the same run as its forecast) and computes SK38 element by element with SNOWPACK's own formula
(`lab/services/column_stability.py`, copied from SNOWPACK's `Stability.cc` and `StabilityAlgorithms.cc`, strength
model DEFAULT: Jamieson and Johnston strengths by grain type, the surface-hoar regression sh_mod 2, melt-freeze crusts 4 kPa, Foehn's skier, penetration from the top 30 cm with the 3 cm crust
rule, 38 degrees, limits 0.05 to 6). The profile's `elements` carry it; the site layers keep the four-sign count.
A new number, **depth alone** (`depth_only`), is the same formula on a column of one uniform snow (rounded grains at
the column's mean density) with the same depth: it is computed for the column models and, from the element
densities SNOWPACK writes (code 0502, now read), for SNOWPACK. A hit rate is read against it, not only against
chance: pit tests mostly break 20 to 40 cm down, where a skier's stress peaks. `--agent` also takes a genome JSON
file. Check version `lab-stability-check-4`. Nothing is fitted; no forecast changes (the module sits in
`lab/services`, outside the prediction-code hash).

Result (cloud check `wl-sk38-1`, 590 pits, 1,076 broken layers, winters 1999-2000 to 2022-23, locked winters left
out, 7 min):

| Model | SK38 hits | Depth alone | Chance | Four-sign count | Easy and sudden: SK38 (depth alone) |
| --- | --- | --- | --- | --- | --- |
| Carver Daniels (own elements) | 55.8% | 52.1% | 33.3% | 39.9% | 50.9% (49.3%) |
| snowpack-era5-fix | 56.1% | 51.3% | 33.0% | 44.8% | 50.7% (48.5%) |

Carver's SK38 pick ties era5-fix's: -0.3 points, 90% range from resampling winters -3.6 to +3.2. Its layering
skill (SK38 minus depth alone) is +3.6 points (+0.4 to +6.7); era5-fix's +4.8 (-0.9 to +10.4). By plot, Carver vs
era5-fix SK38: Bow 49.1% vs 54.6% (depth alone 47%), Goat's Eye 62.3% vs 56.1% (58-59%), Simpson 59.1% vs 63.4%
(42-44%; Carver's four-sign count there was 28%). Carver's SK38 picks are mostly too shallow: its top 30 cm is
denser than the pits' (186 vs 167 kg m-3 on the 160 pits with densities; era5-fix 140), which makes the ski
penetration, and so the pick, shallower.

Model changes tried, one at a time, on the training-winter pits only (SK38 hits, against 55.8%): wind packing off
56.1%, wind slab density 220 kg m-3 55.8%, near-surface faceting on (`proc_sw_surface`) 56.7% (four-sign count
46.1%). Only the last moved more than noise, and it costs the main score: per case vs snowpack-era5-fix it gives
+1.03 on training winters (Carver +2.75), +1.82 locked (+3.32), +0.57 Parker Ridge (+1.99). Nothing adopted; the
site model is unchanged.

## ADR-148 The Mac queue: the cloud queues heavy lab jobs, the owner's Mac runs them (owner, 2026-11-23)

Context: the jobs that need SNOWPACK at scale or many hours (training with SNOWPACK agents, `check-loso`, winter
tests, group checks, large competitions) run on the owner's Mac. Each one was started by hand in the lab app, and
its results were packed and uploaded to a cloud session (for example `stab-for-cloud-2026-11-23.tgz`), so the owner
sat in the middle of every round trip. The owner asked that the work "run whatever it can on the cloud, but use
the mac where it needs to", and that heavy jobs run on the Mac "without overwhelming it".

Decision: GitHub carries the queue and the results between the two, and nothing is carried by hand.
- The cloud writes `queue/<id>.json` to the `mac-queue` branch. Only the lab commands in
  `services/mac_queue.KINDS` can be queued, each as an argument list, never a shell string. `--data-root`,
  `--config` and `--workers` belong to the runner.
- On the Mac, launchd runs `snowagent lab mac-queue tick` every 30 minutes (`scripts/mac_runner/install.sh`). A
  tick resumes a queued job that was cut, records and publishes the ones that ended, and starts the next one
  through the lab's own job runner (ADR-077), so it shows in the app and Stop and Resume work as usual.
- Gentle: one job at a time and none beside another lab job, `nice -n 10`, the performance cores minus two as
  workers, `caffeinate -i -s` (awake only on mains power), and no new job on battery.
- Results: `results/<id>/` on `mac-results` (status, log tail, the run folder's small text files, never the cache),
  written with git plumbing so the checkout's working tree and index are not touched. They are kept in
  `outputs/mac_queue/outbox/` until a push succeeds. A daily `heartbeat.json` shows the runner is alive.

Light work stays in the cloud (the daily update, the stability check, the cloud queue of the lab's own models,
ADR-130). The queue adds no data source and changes no data contract or score.

## ADR-149 Bald Hills (Jasper) as a new-site test of Carver Daniels, with its own weather (owner, 2026-11-23)

Context: Carver Daniels (process switches, no SNOWPACK; the site's main model, ADR-137/143) was trained and tested on
Banff plots and Parker Ridge, whose weather comes partly from the same stations and reanalysis. The owner asked for a
tougher test at a plot it never saw, with independent weather ("do 2"). Fidelity has no pits in the archive, so the
Bald Hills study plot (Jasper, 52.716 N 117.688 W, 2170 m) was chosen.

Decision:
- 19 Bald Hills study-plot charts (2020-21 to 2025-26) are filed under `profiles/<season>/Bald Hills/` and
  transcribed by eye (schema transcription-1). The inventory QC puts 4 on the review list (location or printed-date
  problems), so 15 pits are scored: 26 cases (15 three-day forecasts, 11 next-pit) in 2020-21, 2022-23, 2023-24 and
  2024-25.
- Weather: Maligne (FTS360, 1700 m, `fts360_bald_hills` in `config/external_sources.yaml`), moved to plot height by
  the usual lapse rate; ERA5 box 52.5-53.0 N, 118.0-117.25 W fills gaps. The logger renamed snow depth (SD -> SDcm)
  and precipitation (Precip -> PC) in late 2024, which `parse_station` would drop, so
  `snowagent.newsites.bald_hills.convert` rewrites the months under the new names. The Maligne gauge under-catches
  (winter months 15-90 mm against pits of about 110 cm), so a second variant takes precipitation from ERA5 only.
- Labs `config/lab_bald.yaml` (gauge) and `config/lab_bald_era5p.yaml` (ERA5 precipitation); area keys `bald` and
  `bald_era5p` for `lab prepare-area` (no data branch bundle: inputs are made locally) and `--area-check`.
- A training run seeded from Carver (cloud, `bald-holdout-process`: 15 rounds x 20 agents, seed 0, Banff and
  Parker Ridge, Bald Hills never seen) tested whether more training helps at a new site.

Results (paired per case, scores out of 100, 90% bootstrap range; cases where SNOWPACK crashed left out of its pair):
- Carver vs snowpack-era5-fix: gauge 55.0 vs 58.3 (-3.3, -8.7..+1.8, 25 cases); ERA5 precipitation 58.6 vs 58.8
  (-0.2, -4.9..+4.5, 24 cases). Level within chance. Carver layers and weak layers slightly better, depth worse
  (low by 10-15 cm) and more false crusts.
- Training winner r09-x04-process (stopped itself after round 9, 2 h 16 min): vs Carver +2.5 (-0.1..+5.4) gauge,
  +0.6 (-1.2..+2.7) ERA5; vs snowpack-era5-fix -0.8 and +0.8. On the Banff locked winters it scored 60.4 against
  Carver's 61.9. Not adopted: Carver stays the main model.
- Standard SNOWPACK crashes on 8-9 of the 26 cases (era5-fix on 1-2) in the January 2024 cold snap, when the
  lapse-rate move turns a valley inversion into -48 degC air at the plot. Not fixed here.

Consequences: no prediction, score or site change; Banff and Parker inputs are unchanged. Decision support only,
not an avalanche forecast.

## ADR-150 The Mac queue in the lab app, and an empty queue is reported at once (owner, 2026-11-23)

Context: after ADR-148 the owner asked where he can see the queue ("could you show it in the app as well?") and
asked to be messaged when nothing is left in it.

Decision: the lab app gets a **Mac queue** page (Background). It lists every entry the runner has seen (running, then
waiting in queue order, then ended, refused or cancelled) with the cloud's one-line reason, its times and whether
its results were published. It also shows the Mac's workers, mains power and last report, links to issue #104 and
the two branches, and has a **Check the queue now** button that runs one `mac-queue tick`. The runner also
publishes `heartbeat.json` as soon as the queue goes from busy to empty or back, with `idle` and `idle_since`,
instead of only once a day. The cloud task reads that, messages the owner and refills the queue. The page only
reads; Stop and Resume stay on Jobs.


## ADR-151 The Mac queue runs on battery too (owner, 2026-11-23)

Context: after the promotion check ended, two queued winter tests waited on the Mac with "waiting for mains power"
(ADR-148 started no new job on battery). The owner: "dont worry about the battery, I will manage that".

Decision: the runner starts a queued job, and resumes a cut one, whether the Mac is on battery or mains power. The
other limits stay: one job at a time, none while another lab job runs, `nice -n 10`, cores minus two, and
`caffeinate -i -s` while a job runs. The Mac queue page still shows the power source. Research and decision support
only, not an avalanche forecast.

## ADR-152 Published weather fixes as process-switch options: humidity rain-snow split and wind gauge catch (owner, 2026-11-24)

Context: a literature review (`/mnt/project-files/lab/analysis/continental-research-2026-11-24/report.md`) found
three cheap fixes that use published numbers rather than new tuned settings. The owner asked to test them ("yes,
please start working on those"), adding that 0 degC should not be a hard rain-snow line and that rain should win
only when it is clearly warm or near spring.

Decision: two fixed run switches for the process family only, in their own block `proc_weather` (process_melt is at
the 64-gene cap; a process genome widens to process_melt only with them off, and then drops them). Off by default,
so every saved genome keeps its id and predicts as before.
- `proc_sw_phase` (off / on / cut): the solid share of precipitation from air temperature and humidity,
  p = 1 / (1 + exp(-10.04 + 1.41 (Ta - shift) + 0.09 RH%)) (Jennings and Molotch 2019, Eq. 1; the bivariate model
  of Jennings et al. 2018). `on` uses p as the share (a smooth band), `cut` the paper's all-or-nothing at 50 %.
  `proc_phase_shift_k` (fixed, default 0) lets snow persist that much warmer. Hours without humidity keep the ramp.
- `proc_sw_catch` (off / on / norm): single-Alter gauge catch from gauge-height wind and air temperature,
  CE = exp(-0.0348 U (1 - atan(1.366 Ta) + 0.779)), U capped at 7.2 m/s, CE at least 0.25 (Kochendorfer et al.
  2017, Eq. 3, Table 2). Gauge hours only. `on` divides the raw gauge by CE in place of the plot's fixed factor;
  `norm` divides by CE and rescales so the case's visible gauge total stays as the fixed factor gives it.
- Hooks `prepare`, `precip` and `snow_share` on `ColumnExt`; their base behaviour is the column model unchanged.

Results, Carver Daniels with each option, paired per case against Carver (points out of 100, 90 % winter-bootstrap
range; training = Banff winters before 2023-24, 877 cases; locked 2023-26, 68; Parker 227; Bald Hills 26):
- Phase `on` (published band as it is): training -0.33 (-0.57..-0.13), locked -0.71, Parker +0.18, Bald Hills
  gauge +0.95, ERA5 -0.24. More false crusts (386 -> 423 on training). Its long tail puts some rain below 0 degC.
- Leaning to snow, as the owner suggested: shift 1 K (`on`): training -0.01 (-0.13..+0.10), locked +0.74
  (-0.50..+2.06), Parker +0.34 (+0.04..+0.63), Bald Hills +0.43 (+0.26..+0.95) gauge and +0.37 (-0.04..+0.63) ERA5;
  false crusts 386 -> 354 on training, 107 -> 112 at Parker, crusts found 50 -> 49 %. Shift 2 K: training -0.04,
  locked -0.10, Parker +0.81 (+0.36..+1.37). `cut` with shift 1 K: -0.05, +0.02, +0.47. None is clearly better than
  the others on the training winters, so picking one uses the test sets (a mild selection effect).
- Gauge catch `norm`: training +0.06, locked -0.12, Parker -0.06, Bald Hills +0.21: no effect. `on`: training -0.70
  (-1.11..-0.34), locked -1.91: worse, because its totals no longer match the plots' calibrated factors. Most cases
  take snowfall from ERA5 or the depth sensor, not the gauge (gauge hours in about a third of cases).
- Night-sky heat (no switch): against 850 withheld pits' thermometers Carver's snow is too cold, by 5.2 degC at
  5 cm, 3.9 at 10 cm, 1.6 at 50 cm, more in cold weeks. ERA5's sky is not low (median emissivity 0.73 above a
  humidity clear-sky formula's 0.63). Extra sky heat of +15 / +30 W m-2 (process_melt genes) halves the error but
  lowers the score (training -0.40 / -1.04, locked -1.40 / -2.80, Parker -0.43 / -1.44); stronger air-to-snow
  exchange likewise (-0.26 / -0.75 / -0.90). Carver's faceting settings were evolved around its cold snow, so a
  temperature fix needs retraining with it, not a bolt-on.
- Against snowpack-era5-fix (stored per-case scores): Carver +2.68 / +3.30 / +1.99 (training / locked / Parker);
  with shift 1 K +2.67 / +4.04 / +2.33.

Consequences: no prediction, score or site change; the main model is unchanged. A lean-to-snow phase option is
available for a training run or a site switch on the owner's call. Decision support only, not an avalanche forecast.


## ADR-153 Published new-snow density as a process-switch option (owner, 2026-11-24)

Context: the weak-layer pick study (ADR-147) found Carver's top 30 cm at 186 kg/m3 against 167 in the pits, which
pushes its SK38 weakest point too shallow. The owner asked to fix it ("Both", 2026-11-24, to the offer "fix
new-snow density"). Diagnosis on the training winters (877 Banff cases before 2023-24; 271 pits with measured
densities in the top 30 cm, mean 163 kg/m3, Carver 186): the snow that fell since the last pit is only slightly
heavy (about +8 kg/m3 where the whole top 30 cm is new). Most of the excess is older snow from the start pit that
stays near the surface: it starts at 170 kg/m3 and ends at 222 after a median 13 days, nearly all from settlement
(creep under load and destructive metamorphism of DF, both at their published Crocus/Anderson constants). Near the
surface the pits are lighter at the same hand hardness than deeper down (4F 190 vs 240, 1F 210 vs 270 kg/m3).

Decision: a fixed switch `proc_sw_newsnow` in block `proc_weather` (process family only, off by default, saved
genomes keep their ids and predictions): `hedstrom` uses Hedstrom and Pomeroy (1998), 67.92 + 51.25 exp(Ta/2.59)
(Ta capped at +1 degC, 143 kg/m3); `pahaut` uses Pahaut (1976) as Crocus and SNOWPACK do, 109 + 6 Ta + 26 sqrt(U),
50 to 250 kg/m3. Settlement is not changed: a stiffer snow (viscosity x 1.5, exploration only, not a gene) helped
less and would be a newly tuned number. Carver and the site's main model are unchanged.

Results, Carver with each option, paired per case against Carver (points out of 100, 90 % winter-bootstrap range):
- Hedstrom: training +0.38 (+0.15..+0.61), locked -0.44 (-0.52..-0.35, worse in all three locked winters; layering
  55.1 -> 54.4, false crusts 77 -> 92), Parker +0.47 (+0.17..+0.72), Bald Hills gauge +2.51 (+1.65..+5.81), ERA5
  -0.20 (-0.58..+0.84). Weak-layer pick (SK38 on its own elements, ADR-147): training 57.8 vs 55.8 % (+2.0,
  +0.5..+3.7), locked 34.2 vs 28.9 % (+5.3, 0.0..+9.7, 60 pits). Top 30 cm 186 -> 180 kg/m3 on measured pits.
- Pahaut: training -0.01, locked +0.20, Parker +0.16, Bald Hills +1.43 / +0.35; SK38 +0.8 training, 0.0 locked.
- Best standard SNOWPACK (snowpack-era5-fix) for reference: Carver leads by +2.7 training, +3.3 locked, +2.0 Parker;
  Hedstrom by +3.1, +2.9, +2.5.
Not adopted on the site: the locked-winter score drop is small but consistent. Kept as an option for a training run
(possibly with ADR-152's lean-to-snow phase). Report: `/mnt/project-files/lab/analysis/new-snow-density-2026-11-24/`.

## ADR-154 Depth hoar only at the base of the snowpack, a switch for the lab's own models and for SNOWPACK's output (owner, 2026-11-24)

Context: the owner (Banff avalanche professional), looking at the site's current profiles: "99% depth hoar occurs at
the base of the snow pack, never at the surface. Make this a rule within the modelling", "you can put this rule
into the SNOWpack modeling as well", and "depth hoar is never near surface either, its most likely in the bottom
half, most likely in the bottom 10-20% if the conditions are right for it to form". The pits agree: of the 563 depth
hoar layers in 934 study-plot pits (heights above ground, Banff and Jasper plots), 90 % start in the lowest 20 % of
the snow depth, 99.5 % in the bottom half and 99.5 % within 0.5 m of the ground; 3 reach within 20 cm of the
surface (thin packs). The models: snowpack-era5-fix forecasts 967 depth hoar layers on the 945 Banff cases, 328 of
them above that base and 145 touching the top 10 cm; Carver Daniels 739, 13 above it, none at the top. The site's
nowcasts of 2026-11-24 show SNOWPACK depth hoar in the top 9 cm at Bow Summit (20 cm of snow) and the top 4 cm at
Parker Ridge (24 cm).

Decision: the base is the lowest half of the snow depth and at most 0.5 m above the ground (`DH_BASE_FRAC`,
`DH_BASE_M` in `lab.agents.common`), chosen from the pits and the owner's words before any scoring.
- Column model, process switches and process_melt: fixed switch `col_dh_base` (off / on) with `col_dh_base_m` and
  `col_dh_base_frac` (fixed, defaults 0.5). On, faceted elements turn into depth hoar only where the element's
  bottom lies within the base; higher up they stay facets (their growth counter still runs, so an element that
  settles into the base can change later). Depth hoar the observer drew in the start pit is left as drawn.
- SNOWPACK: fixed switch `sp_dh_base` (with `sp_dh_base_m`, `sp_dh_base_frac`) in a new block `snowpack_dh_base`.
  On, an engine element SNOWPACK calls depth hoar above the base is reported as facets (same hardness and density)
  before elements are merged into layers. The engine itself is unchanged (no rebuild, no new engine run).
- New standard models `process-dh-base` and `snowpack-era5-fix-dh-base`.
- All switches off by default, so every saved genome keeps its id and predicts as before (turning a fixed default
  on would change existing agents' forecasts under their old ids). Rule on for new work means starting from the
  standard models above, or from a genome with the switch on; the site's main model changes only on the owner's call.
- The genome size guard `max_genes` goes from 64 to 72: process_melt was at the cap (ADR-152).

Results, per pit, the same agent with the rule on minus off (points out of 100; 90 % case-bootstrap range; pits
better / worse / unchanged). Training = Banff winters 1997-98 to 2022-23 (877 pits), locked = 2023-26 (68),
Parker Ridge 227, Bald Hills 26 (station gauge; ERA5 precipitation variant):
- snowpack-era5-fix: training +0.27 (+0.19..+0.35; 166 / 26 / 685), locked +0.35 (+0.11..+0.65; 9 / 0 / 59), Parker
  +0.36 (+0.16..+0.54; 50 / 9 / 168), Bald Hills -0.07 (-1.50..+0.98) and -0.52 (-2.08..+0.60). False depth hoar
  alarms 91 -> 49 on training, 42 -> 20 at Parker; depth hoar found unchanged (205 of 228, 51 of 62); some of the
  relabelled layers become false facet alarms (639 -> 662 on training).
- Carver Daniels: training +0.00, locked +0.02, Parker -0.02, Bald Hills +0.75 and +0.22 (it seldom grows depth
  hoar high up; 1 to 15 pits change per set).
- Stricter base (lowest 20 %, a check of the owner's "bottom 10-20%", not adopted): SNOWPACK training +0.18
  (-0.01..+0.38), locked +0.29, Parker +0.71, Bald Hills -2.47 and -1.78; Carver +0.05, +0.05, +0.07, +1.10, +0.31.
  Not clearly better than the half on training winters, worse at Bald Hills.
- Carver against snowpack-era5-fix reproduces the stored numbers (+2.68 training, +3.30 locked, +1.99 Parker); with
  the rule on both, +2.42 / +2.98 / +1.61.
- A cloud retraining of Carver with the rule on (run `dhbase-process-seeded`) is reported in the changelog.

Site (owner's choice 2026-11-24 21:17 UTC, "Yes, on the site"): the main model Carver Daniels runs with
`col_dh_base` on (`config/site_main_model.json`, genome process-dbf18bab4b, same name), and the site's SNOWPACK
profiles show depth hoar above the base as facets (`web.build.web_layers`, `SITE_DH_BASE`), the same rule as
`sp_dh_base`. Past seasons change when they are rebuilt (`update build`, `update main-model --season`).

Consequences: SNOWPACK forecasts with the rule on lose their depth hoar near the surface and score slightly better
on every Banff and Parker Ridge set; Carver is all but unchanged. Saved lab agents and scores do not change;
`web/build.py` changed, so cached lab predictions are recomputed once. Decision support only, not an avalanche
forecast.

## ADR-156 Melt forms resist faceting: a process-switch option (owner, 2026-11-24)

Context: after facets by hours (ADR-143, kinetics off) Carver's named rain crusts fell from 55% to 45% found on the
named-layer check (ADR-140; 22 forecasts from 11 pits). The owner asked to "win back rain crusts but maintain new
gains". Diagnosis (945 Banff cases, the check's own rows): the whole drop is one pit, Goat's Eye 2019-12-04 (Nov 8
rain crust, both its forecasts). The last visible pit recorded that crust as a 1 cm pencil-hard melt form (MF). With
the kinetics off there is no density brake, so the dense melt form turned to facets within three weeks; with the
kinetics on it stayed. Pit crusts (MFcr, IF) never facet in the column model, so no other crust was lost. Over all
observed crusts in the withheld pits, those already in the last pit are kept 96-97%; those that formed since are
found about 42% (training) and are the real weak spot.

Decision: fixed choice `proc_sw_meltkeep` (off/brake/crust/both) in `proc_weather` (process family only, so
`process_melt` is unchanged at 64 genes). `brake`: a melt form's faceting is multiplied by the kinetics' room factor
(zero at `proc_facet_density_max`) even with the kinetics off (Marbouty 1980: dense snow has no room to grow facets).
`crust`: a dry start-pit melt form of pencil hardness or more starts as a melt-freeze crust, keeping its hardness (a
hard, dry melt form is a refrozen crust; observers often write MF for one). Off by default: every saved genome keeps
its id and predictions. No number was tuned: the hardness line is the column model's own crust minimum (pencil).

Results against Carver (per case, training 877 / locked 68 / Parker 227 / Bald Hills gauge 26 / Bald Hills ERA5 26):
brake +0.07 / -0.12 / -0.17 / -0.48 / -0.06; crust 0.00 / +0.05 / -0.01 / 0.00 / 0.00; both +0.11 / -0.14 / -0.18.
All three put named rain crusts back to 55%; facets and depth hoar unchanged (83%). `crust` raises weak-layer
crusts found (training 50 -> 52%, locked 57 -> 62%, Parker 41 -> 43%) with more false crusts (386 -> 408). On top of
`crust`, the two existing crust switches (crust gate ADR-141 at its learned 1 mm / 24 h / 2 days; lean-to-snow
ADR-152 at +1 K, both chosen on training winters before this study): gate + lean-to-snow -0.04 / +0.56 (-0.55..+1.75)
/ +0.74 (+0.33..+1.17) / -0.10 / +0.35; crusts found 55% / 68% / 45% but false crusts 405 / 96 / 138; named rain
crusts 50%, facets and depth hoar 86%. Against snowpack-era5-fix: Carver +2.68 / +3.30 / +1.99; Carver + crust
+2.68 / +3.35 / +1.98; + gate + lean-to-snow +2.64 / +3.87 / +2.73. Site model unchanged (owner's call). The
depth-hoar-at-the-base rule (ADR-154) touches depth hoar only; this switch touches melt forms only.

Re-check with the depth-hoar-at-the-base rule on (the site's Carver since ADR-154), against that Carver: hard melt
crusts + crust gate + lean-to-snow -0.04 / +0.55 (-0.55..+1.71) / +0.82 (+0.37..+1.37) / -0.38 / +0.18; against
snowpack-era5-fix +2.64 / +3.87 / +2.79.

Site (owner's choice 2026-11-24 21:45 UTC, "Crust fix + gate + lean-to-snow"): the main model Carver Daniels runs with
`proc_sw_meltkeep` crust, `proc_sw_crustgate` on (1 mm, 24 h, 2 days, 200 W/m2) and `proc_sw_phase` on with
`proc_phase_shift_k` 1 K, on top of ADR-142/143/154 (`config/site_main_model.json`, genome process-f010e90861, same
name). Past seasons change when their main run is made again (`snowagent update main-model --season <year>`).

## ADR-157 Known-answer test of training: fake pits from a known agent (owner, 2026-11-24)

Context: overfitting is the owner's main concern. The research report of 2026-11-24 (idea 11) suggested checking the
training loop where the right answer is known (as Cluzet et al. 2021 do for data assimilation). The owner said "Both"
to running it alongside the new-snow density fix.

Decision: `snowagent lab known-answer --out <root>` copies the lab's data root (no outputs) and replaces every
non-sealed case's withheld pit (`hidden/truth_profile.json`, `truth_layers.parquet`, the manifest's hidden hashes)
by the true agent's prediction for that case, every layer at its p50 depths whatever its presence probability, plus
seeded observer noise (`training.known_answer.NoiseModel`: depth 3 %, boundaries 1.5 cm, 15 % look-alike grain
forms with crusts and ice kept, hardness sd 0.4 steps, half of the layers under 1 cm missed). Visible files are
untouched, so training agents see exactly what the true agent saw. `--wobble gene=sd` varies the true genes per case
(model and weather error; not used yet). `snowagent lab known-answer-read RUN --start <genome>` writes the per-gene
table (start, true, found on the gene's range; share of the way closed). The real data, cases and scoring are not
changed.

Result (truth Carver Daniels, start = process defaults with Carver's fixed switches; 15 rounds x 20, 3 survivors,
locked winters 2023-26; about 2 h 54 min a run in the cloud): truth 85.1 / 84.8 (training / locked, out of 100),
start 74.8 / 72.9, seed-0 winner 84.3 / 82.8, seed-11 winner 84.9 / 83.8: 92-97 % of the gap closed on training,
84-92 % on locked; the winners trail the truth by about 1 point more on locked winters than on training (the size of
pure overfitting here). The winners match the truth's score with worse layering (79-80 vs 83) and better
uncertainty (88 vs 81). Of 18 effective genes Carver moved, seed 11 recovered 5 (switches kinetics and surface off,
faceting hours, Goat's Eye and Simpson snowfall) and moved 7 that should have stayed (surface hoar and wind
switches off among them). Seed 0 recovered 9, flattered because the random stream is `SeedSequence([seed, round])`
and Carver's own lineage was trained with seed 0 from the same defaults: six genes came out equal to Carver's to the
last digit. Consequence: confirming runs need distinct seeds; single gene values of a winner are not evidence of
physics unless several seeds agree. Report: `/mnt/project-files/lab/analysis/known-answer-2026-11-24/report.md`.
No prediction, score or site change. Decision support only, not an avalanche forecast.

## ADR-158 Mac queue disk guard and temporary-file clearing (owner, 2026-11-24)

**Context.** A Mac-queue training (`train-facet-hours-r10-p10-2026-11-25`, 6 workers) filled the owner's 460 GB disk
to under 1 GB, so apps such as Messages would not open. Free space kept falling after the training's main process was killed;
left-over SNOWPACK work folders were suspected (but see ADR-159: the training ran no SNOWPACK). A reboot freed about
255 GB. Owner: guard the disk and clear the cache
automatically.

**Decision.** In `services/mac_queue.py`: jobs get `outputs/mac_queue/tmp` as `TMPDIR`, cleared after each job and
whenever no lab job runs, with stray `sp_*` folders older than two hours in the system's temporary folder; no job
starts or resumes below 50 GB free; a running job is stopped below 20 GB free by SIGTERM to its process group
(workers included) and resumed at 50 GB without counting as an attempt; the training cache is cleared past 30 GB or
when the disk is low. The three limits are environment variables. launchd ticks every 5 minutes instead of 30.

**Consequences.** Clearing the cache costs recomputation on the next run, never results: run folders are kept. The
cache is derived data, so clearing it is not deleting data under the CLAUDE.md rule. Advisory only.

## ADR-159 Mac queue disk report: catch what fills the disk (owner, 2026-11-24)

**Context.** The published logs correct ADR-158's account: the disk was already full at 00:42 UTC, when the winter
test `winter-test-process-facet-hours-every-s0` failed with "No space left on device" writing the prediction cache,
before the training started (01:24 UTC); that training ran no SNOWPACK ("0 engine runs"). The space a reboot freed
(about 255 GB) was therefore not lab output in the data root, which a reboot does not touch, but something only a
restart clears (files deleted while still open, temporary folders, swap). The reboot erased the evidence.

**Decision.** When free space falls by 5 GB or more between two ticks, or is below the 50 GB start limit, the tick
writes a disk report (hourly at most) to `outputs/mac_queue/disk/` and publishes it to `disk/` on `mac-results`: the
biggest folders under `outputs/` and the home folder, the temporary folders and swap, and the biggest files deleted
but still open (`lsof +L1`) with the process holding each. The tick also records the last free space in its state.

**Consequences.** The next fall names its cause, readable from the cloud. A report costs a minute of `du`.

## ADR-160 Mac queue clean-up never holds up a tick (owner, 2026-11-24)

**Context.** ADR-158's clean-up measured the training cache by walking every file in Python and cleared it file by
file, inside the tick. On the owner's Mac the first tick after installing ran for 19+ minutes, holding the tick lock,
so no queued job started.

**Decision.** Sizes come from `du -sk` with a time limit; the cache is measured at most every 6 hours (unless the disk
is low); a folder is cleared by renaming it aside, putting an empty one in its place and deleting the old one with a
detached, `nice 19` background `rm -rf`. Leftover trash folders (a reboot cut a delete short) are deleted the same way.

**Consequences.** A tick takes seconds again; the space comes back over the following minutes.

## ADR-161 Train a named gene list, and adopt only what several seeds agree on (owner, 2026-11-24)

Context: the known-answer test (ADR-157) showed that one run recovers about a third of the genes that matter and
that seeds disagree on the rest. The owner agreed ("yes, merge and do this") to train Carver on a short list of
genes with three seeds and keep only the changes they share.

Decision: `snowagent lab train --genes a,b,c` (repeatable) evolves only the named genes of the initial families, as
`--trim` does with the configured lists (the run's plan records them as `trimmed_genes`, so a resume keeps them);
unknown or fixed genes are an error. Not a configuration change: `genome.trimmed` and every preset are unchanged.

Result: three runs (seeds 21, 22, 23; 15 x 20, 3 survivors, Parker check) from the site Carver (after #112/#113)
with 10 free genes (three plot snowfall factors, faceting gradient and hours, depth hoar gradient and hours, the two
crust boosts, new weak factor); each stopped itself after round 9 (1 h 57 min to 2 h 28 min in the cloud). All
three raised Bow Summit snowfall (1.01 -> 1.05..1.18), depth hoar hours (400 -> 449..566) and lowered the crust boost
above (1.81 -> 1.11..1.47); their medians make "carver-agreed". Per pit against the site Carver: training +0.19
(+0.07..+0.30, 90 % winter bootstrap), locked +0.22 (-0.16..+0.57), Parker +0.45 (-0.06..+1.01); two of the three
single winners were below Carver on the locked winters. Against snowpack-era5-fix +2.8 / +4.1 / +3.2. Bald Hills
not checked (its weather inputs were not on the cloud computer). Not adopted on the site (inside chance); carried as
the starting point for the next model change. Report:
`/mnt/project-files/lab/analysis/keygenes-3seeds-2026-11-25/report.md`. Decision support only, not an avalanche forecast.

## ADR-162 Pit file conversion audit: three exact-file fixes, crust code 9 left for the owner (2026-11-26)
Ben asked how far the pit conversions can be trusted. An audit (680 study-plot pits used by the lab: 400 exact
files, 280 read from images; spot checks of exact files against their source and of five image reads by eye) found
the conversions sound, with three bugs in the exact-file readers, fixed here:
- **SnowPro 2.1 hand hardness is a 0-based index** (0 = F ... 5 = I), not 1-based. Evidence in the 138 files: codes
  0-5 occur and 6 never; median layer density rises 110, 200, 270, 320, 340 kg/m3 for codes 0..4. Before, every
  2.1 layer read one step too soft and fist-hard layers had no hardness. 135 files change (25 lab pits, 1997-2002).
- **SnowPro Plus files saved "TopDown"** list layers top first (heights) and give temperatures and test failures
  as depths below the surface (coldest at depth 10; test depths land on layer boundaries). They were read as one
  layer. Now reordered and converted, flagged. Six files, none at a lab plot (Vermilion, test profiles).
- **A SnowPro 3 file with an empty date but a time** kept only the file-name date at midnight; the file's time of
  day is now used with it (`time_from_file_date_from_filename`). 58 files, pit times move later by hours.
Not changed (owner's call): the bare 1990 code "9" (crust or surface deposit, subclass not given) stays unmapped.
171 layers in 112 lab pits carry it; they are thin (median 3 cm) and hard (K/P), and comments call them rain, sun or
November crusts. As unmapped they do not count as crusts, so 99 pits with no other crust score as crust-free in the
crust term of the score.

## ADR-163 A bare 1990 code "9" counts as a crust (owner, 2026-11-26)
Ben, after the ADR-162 audit: "Yes, count them as crusts". Old SnowPro 3 pits record some crusts as the bare 1990 class
"9" (crust or surface deposit, no subclass): 171 layers in 112 lab pits, thin (median 3 cm), hard (K/P), named rain,
sun or November crusts in the comments. Choices:
- The reader marks such a layer `crust_unspecified`; its grain form stays unknown (no subtype is invented), so grain
  agreement still skips it.
- `lab.ingest.mapping.critical_class` makes it a crust (basis `grain_class:crust:1990_class_9`), even when a secondary
  form is given (the primary observation was a crust). A known primary form still decides.
- Effect: 99 lab pits whose only crust was such a layer now have a crust event; crust counts in diagnostics rise by
  about a third for the old winters (Parker Ridge most). Scores change when the lab's profiles are re-imported and
  cases re-scored; earlier crust results (crust gate, "crusts weakest") were judged without these crusts.

## ADR-164 MIN reports beside the main model each morning (owner, 2026-11-26)
Ben: MIN reports used in the morning meeting often name snowpack layers; asked how they could help, he chose the
cheapest first step ("Let's try it out"): compare the nearby reports with each plot's simulated profile and say
whether the main model (Carver Daniels, ADR-137) agrees. The same evening he chose to keep it out of the morning
meeting and off the site ("Lab only, off the site"): it is a lab check for finding what to improve. Scoring MIN
reports in training and holding them out as a test set are later, separate steps. Choices:
- Feed. Avalanche Canada moved MIN for 2026-27: the old list (`api.avalanche.ca/min/en/submissions`) received one
  report in Canada in November 2026 against 333 in November 2025, so the site had none from this winter. The new list
  `https://avcan-services-api.prod.avalanche.ca/min/submissions?fromdate&todate&bbox` (31-day window, no paging) and
  `/submissions/{id}` answer without a key; Avalanche Canada's API page calls them undocumented and subject to change.
  Same provider (README §6, ADR-037), so no new source. The listing is limited to a box around the plots. The first
  daily fetch on the new feed (`state.json` has no `api` = the new URL) scans the whole live season once.
- Parker Ridge (ADR-139) joins the plots searched (from config/new_sites.yaml's `site` block). Its earlier winters are
  not back-filled here.
- Format. New reports are "trip reports" (`data_3.0.0`): a local date, free-text comments, an instability list and
  avalanches; no structured snowpack part. They parse to the existing `PublicObservation` contract (unchanged): time
  = local noon (19:00 UTC), comments under `trip`, whumpfing/cracking from the instability list, avalanches mapped.
  Avalanche Canada also copied some old reports into the new format under new ids; the site shows a report once
  (same title, day and place; the old structured copy kept).
- Reading (`obs.min_layers`, reader `min-read-1`). Fixed word rules, not a language model: the same text always
  gives the same statements, each with the words it came from, and nothing is added that the report does not say.
  Kinds: snow depth, surface hoar (surface/buried), crust (wind crusts read but not compared: the column model has
  none), facets (also "under a crust"), depth hoar, and test results with their depth ("CTM13 30cm down"); negations
  in the same sentence ("no distinct crust") read as absent. Old-format structured fields (depth, test, surface)
  are used too. Hand check of the final rules: all 20 reports near the plots this winter and 20 random reports from
  2025-26, about 75 statements: one wrong (a wind crust inside a long "no signs of ..." list, not compared anyway);
  the misses are mostly depths in unusual wording ("down an average of 15cm") and depths given as height above
  ground, which are not read as depths on purpose.
- Check. A report is compared only within 300 m of the plot's elevation when it gives one, with the main model's
  6-hourly profile nearest the report (within 12 h). Snow depth agrees within the larger of 15 cm and 35 %; a layer
  at a stated depth within the larger of 10 cm and 25 %; a test depth agrees when a persistent layer, crust or
  candidate weak layer is near it. `snowagent obs min-check [--season Y]` reads the main model's runs from the daily
  build's `web/data` and writes `data/lab/min_checks/<season>.json` (every report, its statements and verdicts) and
  a plain-words `<season>.md`. The site's `<season>_public.json` and public card are unchanged, except that a report
  copied into the new format is listed once.
- Not a score: reports are other slopes, unverified, and the check feeds nothing (engine, training, site, blind test).
  First look: Carver never shows surface hoar, so every surface-hoar report differs; at Sunshine Meadows the crust
  over facets and the depth agree; at Bow Summit early-November depths reported on drifted glacier slopes 8 km away
  are far deeper than the plot's.

## ADR-165 The original pit files leave the public repository (owner, 2026-11-27)
Ben, 2026-11-27: "observer names dont stay in the public repo". ADR-121 cleaned the repository's text; what was left
was `profiles/`, the original pit files (1,704 files, 237 MB): scanned charts, PDFs and photos print the observer's
full name and some a work e-mail address, and SnowPro files carry initials. An image cannot be edited clean and the
transcriptions record each file's sha256, so the files leave git whole. Ben chose where they live (decision card):
the project's private folder and his Mac, no new repository. Choices:
- `profiles/` keeps its path and is git-ignored; no reader changes. The last commit that tracked it is the parent of
  this change.
- Private store: a folder of tar archives (`SNOWAGENT_PITS_STORE`, default `/mnt/project-files/private/pits`, the
  project folder every cloud thread mounts): `profiles.tar` holds every file the repository tracked, byte for byte,
  and `snowagent obs pits-save` adds a `new-<UTC time>.tar` of the files no archive has yet. Archives, not loose
  files, because the project folder rewrites images it is given (350 of the 1,704 files came back different when
  copied loose; the archive round-trips identical).
- `snowagent obs pits-restore` fills missing files from the store, else from the clone's own git history (works until
  a history rewrite); it never overwrites. `scripts/setup_env.sh --data` runs it.
- The owner's Mac keeps its files: its update fast-forward deletes the tracked files from disk, so the lab app (at
  start), the Mac queue (each tick) and every `snowagent` command (so a queue job started right after the queue's
  own pull) put back any file the removal deleted, from the commit before it, as untracked ignored files
  (`obs.pits.keep_pits`). Only on a clone whose HEAD once stood before the removal (its reflog): a fresh clone (CI,
  a new container) is left alone and uses `pits-restore`. New pits reach the Mac only when a thread copies them over (owner's choice).
- Daily update: new pit files are filed into `profiles/` by the inbox as before but are stored with
  `snowagent obs pits-save`, not committed. Receipts and transcriptions (clean text, ADR-121) stay in git.
- A unit test fails when any file under `profiles/` is tracked.
- Git history still holds every pit file and the pre-ADR-121 transcription text. Rewriting it is a separate step for
  the owner to decide (it changes every commit id and needs every clone made again).

## ADR-166 Promotion checks hold out winters drawn at random (owner, 2026-11-27)
Ben: "Can we test against random winters going forward? Not testing against the same winters", then "yes to the
random winter testing". Until now the training report told him to hold out the run's last three winters
(2020-21, 2021-22, 2022-23) in every reduced promotion check, so every candidate was judged on the same three winters
and a procedure could come to look good on them by luck or by repeated selection. Choices:
- `check-loso --random-winters N [--draw-seed S]` holds out N winters drawn at random (`loso.draw_winters`: Python's
  `random.Random("lab-winter-draw-S").sample` of the sorted pool, returned sorted). Without `--draw-seed` a new
  four-digit draw number is chosen and printed. The same pool and number always give the same winters.
- The pool (`loso.check_draw_pool`): the run's training winters minus the winters kept out of the test, the locked
  test winters (the run's own and the lab's three most recent, ADR-083), anything at or after the earliest locked
  winter (so the live 2026-27 blind-test winter can never be drawn) and the winters the run's seeding agents trained
  on (ADR-097: these used to make a check unfair; a draw now simply skips them).
- Recorded: the plan gets `draw` {winters, seed, pool, drawn, never_drawn} (part of the plan hash, so a resume must
  repeat the draw, and `resume_check_args` does); the result gets `held_out` and `draw`. A check with a hand-picked
  list keeps its old plan form (old checks resume unchanged).
- App: the Promotion check page offers Random draw (default, 3 winters) or Choose them myself, shows the winters the
  draw holds out before the estimate, and keeps the estimated draw across a page reload until a check uses it
  (`workflow.pending_draw_seed`). The default check id ends `-draw<S>-<N>w`. Results show whether the winters were
  drawn and the draw number; the training report's next step asks for a random draw and lists the held-out winters
  of a finished check.
- Unchanged: the pass rule (ADR-068), the bar, the fold procedure (a fold still trains on every other winter it had
  before), the winter-by-winter test (ADR-125, which already holds out every winter in turn). The draw is pure
  random with no memory of earlier checks' winters: simplest, and over several checks every winter gets its turn.
  Past results are not re-run; their held-out winters stay 2020-21 to 2022-23.


## ADR-167 Hard refrozen melt layers stay crusts: a `proc_sw_meltkeep` option (owner, 2026-11-27)
Ben, 2026-11-27, on the site's Carver Daniels showing knife- and pencil-hard facets in the shallow Goat's Eye pack
(37 cm): "These are likely a meltfreeze crust if they are this hard with a shallow snow pack." Diagnosis on that run
(no pit yet this season, so Carver builds the pack from bare ground): the bottom 2 cm formed as a crust in mid
October and was wetted and refrozen again and again up to about 510 kg/m3. Each wetting made it a melt form (MF);
each refreeze was too small for the column's crust threshold or came while the crust gate (ADR-141) was closed, so
the dry melt form stayed MF, and the strong gradient of a thin pack faceted it within a day. Carver takes a model
layer's hardness from density, so the near-ice layer read K+ facets. Crusts form but are then lost; hardness does not
grow with age (facets of the last pit keep the observer's hardness, ADR-128). The pits agree with the owner: in
packs under 60 cm observers drew 151 facet or depth hoar layers (Banff and Jasper), none K hard; over all packs
19 of about 3,200.

Decision: a fifth value `refreeze` of the fixed choice `proc_sw_meltkeep` (ADR-156). It does what `crust` does and,
each hour, turns a melt form that is dry and below 0 degC and dense enough for pencil hardness on the pits'
density-hardness line (ADR-039, 308 kg/m3) into a melt-freeze crust, whatever the crust gate says. Below 0 rather than
-0.1 degC because a melt layer on the ground dries at about -0.05 degC. A softer melt form can still facet. No number
was tuned: the line is the column model's own crust minimum (pencil). Default off, so every saved genome keeps its id
and predictions; the site's genome is unchanged.

Results against Carver (site genome f010e90861, per pit, 90 % bootstrap): training 877 -0.03 (-0.12..+0.06), 23
better 21 worse; locked 68 -0.38 (-0.95..+0.02), 2 better 5 worse; Parker Ridge 227 -0.07 (-0.24..+0.04). Weak-layer
crusts found 323 -> 330 (false 355 -> 392) training, 112 -> 121 (false 110 -> 120) Parker; facet false alarms 447 ->
432 training. K-hard facet layers in the forecasts 92 -> 64 (Banff), 45 -> 41 (Parker): most lab cases start from a
recent pit, whose hard facets are the observer's own. On the site's season runs (bare ground, restarted at each pit,
profiles every 6 h, winters 2019-20 to 2025-26) K-hard facet layer-profiles fall from 490 to 218 at Goat's Eye, 200 to
128 at Bow Summit and 307 to 66 at Simpson; the agreement with the 109 pits of those winters is unchanged (grain
0.583 -> 0.581, hardness error 0.606 -> 0.608, boundaries 0.358 -> 0.359). Most of what remains is in 2025-26, where
the restarts carry the observers' own hard facets. Today's Goat's Eye bottom layer becomes a K+ crust. Composite tie.

Site (owner's choice 2026-11-27 22:48 UTC, "Yes, put it on the site"): the main model Carver Daniels runs with
`proc_sw_meltkeep` refreeze (`config/site_main_model.json`, genome process-2ac9d1ec3b, same name). Past seasons
change when their main run is made again (`snowagent update main-model --season <year>`).

## ADR-168 Mac queue: measure the real system temporary folder and recover without a restart (owner, 2026-11-28)

**Context.** On 27–28 November free space on the owner's Mac fell from about 250 GB to 47 GB over Friday's jobs, then
kept falling about 1.4 GB every 5 minutes from 00:32 to 02:53 UTC Saturday with nothing running, down to 0.3 GB. A
reboot gave back about 310 GB. The disk reports (ADR-159) at 0.3 GB showed the home folder at about 53 GB, 1 GB swap,
43 MB in `/private/tmp` and only small deleted-but-open files, so about 400 GB was somewhere they do not look. The cause
of the blind spot: the tick sets `TMPDIR` to `outputs/mac_queue/tmp` (ADR-158) before `disk_report()` and
`clean_up()` call `tempfile.gettempdir()`, so both measured the jobs' folder twice and never the system's own
(`/private/var/folders/<x>/<y>/T`, with `C` and `0` beside it); the `sp_*` sweep looked in the wrong folder too.

**Decision.** In `services/mac_queue.py`:
1. The real system temporary folder is captured before `TMPDIR` is overridden: `TMPDIR` as the process started (or
   as it is now) unless it points into the jobs' folder, else `getconf DARWIN_USER_TEMP_DIR`, else `/tmp`. The disk
   report and the `sp_*` sweep use it.
2. The disk report adds the sizes of `/private/var/folders/*/*/{T,C,0}` and the 10 biggest folders in the owner's
   own `T`, `C` and `0`; the 15 biggest folders in `~/Library` (its `Application Support` included) and the size of
   `Application Support/Claude`; the 20 biggest open files (`lsof` sizes, not only `+L1`); and every
   snowagent/SNOWPACK/MeteoIO process of the owner's outside the current job (pid, group, start time, command),
   marked when orphaned.
3. When free space falls by `DROP_REPORT_GB` (5 GB) or more between two ticks while no lab job runs, the tick
   recovers: each orphaned snowagent/SNOWPACK/MeteoIO process group (the owner's processes, recognised by the
   program or module they run, whose group leader, the job runner, is gone) gets SIGTERM, and `sp_*` folders older
   than two hours in the real system temporary folder are removed. It logs what it stopped and freed. It never
   signals the runner's own group or a running job's group, and leaves groups whose leader still runs (a command the
   owner started in a terminal), the lab app (streamlit), other users' processes and every other file in the system
   temporary folder alone.

**Consequences.** The next fall names its cause, and leftover workers or work folders no longer need a restart to
free space. A process that ignores SIGTERM is left for the owner (no SIGKILL). If the space is held by another app,
the report shows where and the runner leaves it to the owner. Advisory only.

## ADR-169 Process switches + settling: Carver's settling speed as genes (owner, 2026-11-29)

Context: the depth study (`/mnt/project-files/lab/analysis/carver-depth-2026-11-29/report.md`) found Carver Daniels'
snow too shallow in cases without a snow depth sensor because it packs snow down too fast (Banff no-sensor pits with
full density: 245 against 221 kg/m3 at about the right mass). The process family keeps the column model's settling
block (`col_settlement`: viscosity and new-snow breakdown multipliers, maximum density) fixed at its textbook
defaults. A quick what-if with 1.5 times stiffer snow raised the depth score everywhere. The owner agreed ("yes") to
let training tune the settling speed and to judge the result on the full score, not depth alone.

Decision: a new opt-in family `process_settle` = the process family's blocks plus `col_settlement`, built by the
same `ProcessAgent` (its genes override the fixed defaults, as `process_melt`'s do). It keeps `proc_weather`, so the
site Carver (phase switch on) widens to it with every gene kept and at the settling defaults predicts exactly as
before (64 genes, at the cap). `WIDER_FAMILIES` lists every wider family of `process`; seeds widen to the one a run
starts with (`process_melt` first, as before). A preset "Process switches + settling, no SNOWPACK" is added. No
existing genome, preset, score or site output changes.

Training: from the site Carver as `process_settle`, only the settling genes free (`--genes`, ADR-161), three seeds,
training winters only (locked 2023-26 and the 2026-27 blind test untouched), corrected pits, Parker Ridge checked
each round, in the cloud.

Result: three runs (seeds 41, 42, 43; 12 x 12, 3 survivors, `--genes` the three settling genes; 1 h 47 min, auto-stopped
round 9; 2 h 16 min; 2 h 16 min). All three raised `col_viscosity_mult` (1.15, 1.24, 1.96); breakdown (0.68, 1.25,
1.44) and maximum density (542, 550, 547) did not agree. "carver-settle-agreed" = Carver with viscosity x1.24. Per
pit against the site Carver (full score, 90 % winter bootstrap): training +0.24 (+0.09..+0.41), locked -0.19
(won 35, lost 33), Parker -0.03 (-0.42..+0.37). Depth error training -3.7 -> -2.6 cm, Parker -13.8 -> -12.6 cm
(snowpack-era5-fix -1.1 / -9.9 cm). No single winner beat Carver on both the locked winters and Parker. Not adopted;
Carver stays. Report: `/mnt/project-files/lab/analysis/carver-settling-2026-11-29/report.md`. Decision support only,
not an avalanche forecast.

## ADR-170 Parker Ridge's ERA5 snowfall factor, and new-site factors reach the lab (owner, 2026-11-30)
Context: the depth study (2026-11-29) found Carver's Parker Ridge snow about 9% short of the pits' weight, and the
Jasper test set had shown snow too shallow on most Parker pits since ADR-117. The lab's agents read precipitation
factors only from `config/plot_forcing.yaml` (Banff), so a plot outside Banff always took 1.0 whatever
`config/new_sites.yaml` said. Ben: "Yes" (2026-11-29) to testing a fix, then "ok, move ahead with that" (2026-11-30).

Decision:
- `lab.agents.snowpack.plot_record` reads a plot's factors from `plot_forcing.yaml`, else `new_sites.yaml`; the
  column/process agents (`column._plot_factors`) and SNOWPACK agents use it. `new_sites.yaml` joins the engine
  settings hash, so a factor change re-runs predictions.
- Parker Ridge `era5_psum_factor` 1.3, taken from weather alone: the Big Bend gauge (uncorrected for undercatch)
  caught 1.29 times ERA5's nearest cell (52.25 N, 117.0 W) over November-April of 2018-19 to 2025-26, 1.11 to 1.53 in
  every winter (1.31 without the locked winters). Not fitted to the pits. Gauge hours keep 1.0.
- Test (all 227 Parker cases, full score): site Carver 60.2 -> 61.3 (165 ERA5-only cases 58.8 -> 60.3, depth bias
  -16.8 -> -12.2 cm; better in 8 of 13 ERA5-only winters, winter bootstrap +0.3 to +2.7; a leave-one-winter-out pick
  among 1.0/1.1/1.2/1.3 chose 1.2 or 1.3 every time). snowpack-era5-fix 58.3 -> 58.7 (depth 49.3 -> 51.3, critical
  layers 62.6 -> 61.7). Report: project folder lab/analysis/parker-snowfall-2026-11-29/.

Consequences: Banff is unchanged (its plots are found in `plot_forcing.yaml` first). On the site, the main model's
Parker runs take 1.3 on ERA5 hours (the 2001-14 winters and ERA5 gap fills); the site's standard SNOWPACK runs use
`era5_transfer` and are unchanged. Any code change re-runs the lab's cached predictions once. Advisory only.

## ADR-171 Small surface hoar from the last pit starts as facets (proposed, 2026-11-30)
Context: Ben asked (2026-11-30) to cut Carver's false weak-layer alarms. On the open winters (Banff 877 cases, Parker
227, corrected pits, site Carver `2ac9d1ec3b`) 14% of Carver's forecast weak layers (facets, depth hoar, surface hoar
at p >= 0.5) have no pit layer of their kind nearby (the score's false alarms; 612 at Banff, 176 at Parker). The
worst kind is surface hoar: 140 of 238 forecast hoar layers were false (59%). Every one of them was hoar the observer
drew in the last visible pit, which Carver kept as hoar to the end (model-grown hoar in new snow stays below the 0.5
line). In 132 of the 141 false cases the next pit had no hoar at all, and mostly facets at that depth (98). Grain
size separates them: hoar under 6 mm in the last pit was found again 52 times and missed 130 times; 6 mm or more was
found 47 times and missed 9 times. Other leads did not hold up: dropping facets in the top fifth of the snow helped
Banff (+0.5) but hurt Parker (-0.2); dropping alarms in November and April lost points at both.

Decision: `proc_sw_pitsh` (process family, `proc_weather` block, fixed, off) with value `facets` starts the start
pit's surface hoar whose grain size (`grain_size_mm`, else `grain_size_max_mm`) is under `proc_pitsh_min_mm`
(fixed, default 6 mm) as facets, keeping the observer's hardness. Hoar without a recorded size stays hoar.
The 6 mm default was picked on Banff training winters from 3/4/5/6/8/15 mm; a leave-one-winter-out pick chose 6 mm
in all 25 folds.

Results (per case, out of 100, vs site Carver; winter bootstrap 90% range):
- Banff training winters (877): +0.81 (+0.43 to +1.13), 21 of 23 changed winters better; false alarms 612 -> 532
  (hoar 120 -> 26), weak layers found 894 -> 879 (hoar 50 -> 33).
- Parker Ridge (227): +0.45 (-0.15 to +1.14), 4 of 5 changed winters better; false 176 -> 159.
- Locked winters 2023-26 (68, looked at once after the pick): -0.04 (-0.87 to +0.84), a tie (2023-24 +1.3,
  2024-25 0, 2025-26 -1.3; only 14 hoar forecasts there).

Consequences: no site or genome change; every saved genome predicts as before. A site change needs the owner's
decision after a promotion check with random held-out winters (ADR-166). Scripts and tables: project folder
lab/analysis/false-alarms-2026-11-30/. Advisory only.

Update (owner, 2026-11-30): a random-winter check (draw 1171: 2017-18, 2019-20, 2020-21; 5 rounds of 6 from
`process-facet-hours`, with and without the switch) gave 0.6434 with it, 0.6356 without, 0.5509 for plain SNOWPACK
(both PASS; +0.78 with the switch, 2 of 3 winters better). Ben: "yes, start" to putting it on the site. Carver
Daniels now runs with `proc_sw_pitsh: facets`, 6 mm (`config/site_main_model.json`, genome `process-1cde34ca4b`, same
name). The site's main runs restart from each pit, so the switch acts at every pit with small hoar. Past seasons
change when their main run is made again. Site season runs 2019-26 at Bow, Goat's Eye and Simpson (21 plot-seasons):
layer-profiles showing surface hoar 2,025 -> 568 of 21,522; agreement with the 109 pits there unchanged (grain
0.581 -> 0.581).

## ADR-172 Parker Ridge gets its own snowfall gene (owner, 2026-11-30)
Context: the lab's snowfall genes cover Banff's three plots (`snow_mult_bow`, `_goat`, `_simp`); every other plot
fell back to Bow Summit's (`column.PLOT_GENE`). Training on Parker pits (`--train-area jasper`, ADR-138) after the
ERA5 factor 1.3 (ADR-170) therefore raised Bow Summit's snowfall to add snow at Parker (three seeds: 1.05, 1.11,
1.36), which deepened Bow on the locked winters. The owner said "yes, start" (2026-11-30) to a separate setting
and a retrain.

Decision: a new `snow_mult_park` in the `plot_snowfall` block (0.6-1.6, default 1.0, multiplies Parker's adopted
factor). It is an *area gene* (`area: jasper` on the gene spec): fixed in the configuration, so Banff-only runs
never move it, and free only on a run whose `--genes` names it; naming it without `--train-area jasper` is refused.
Like a fixed gene it is optional in genome files and left out of the hash at its default, so every saved genome
keeps its id and cache entries. `column.plot_snow_mult` reads a plot's own gene where the genome has one, else
Bow's (families without the gene, and Bald Hills, as before).

Consequences: Banff predictions are unchanged (945 cases identical). At Parker, genomes now use 1.0 instead of
Bow's value: site Carver (Bow 1.01) 61.38 -> 61.31 over 227 cases. Code changes re-run cached predictions once.

Retrain (cloud, 2026-11-30/12-01; three seeds from site Carver `2ac9d1ec3b`, before ADR-171 went on the site; the 10 key genes plus `snow_mult_park`,
`--train-area jasper`, locked 2023-26 out): Bow's snowfall now stays put (1.01, 1.01, 1.04, against 1.05-1.36
before). Parker's own snowfall did not agree (1.15, 1.00, 1.43). The agreed candidate (facet hours 24 -> 27.6,
crust boost below 3.0 -> 1.8) gained on training pits (+0.26) but lost on the locked winters (92 pits -1.30;
Parker's 24 locked pits -5.2, mostly critical layers in 2023-24). Not adopted; the site keeps Carver. Advisory
only.

## ADR-173 Pits-hidden mode for competitions, training and promotion checks (owner, 2026-11-30)
Context: Ben asked (2026-11-30) to keep improving Carver. On the training winters (877 Banff cases) Carver scores 64.6
with its usual start from the latest visible pit, and gene sweeps and melt-form changes all stay at 64.6; its score
barely falls with the pit's age (65.5 under a week, 65.0 at two to three weeks), so most of it is the carried pit. A
pit used as the forecast of another pit at the same plot a few days later scores about 61, so the realistic ceiling
of the with-pits score is about 70-75. With every pit hidden Carver still scores 60.0 (plain SNOWPACK with pits
about 55). Most terrain never gets a pit, so the owner chose (decision card, 2026-11-30) to train for forecasts
without pits, adopting a change only if the with-pits score holds. `--pit-reset off` (ADR-124) reaches SNOWPACK only.

Decision: `EngineSpec.hide_pits` (`--hide-pits` on `lab compete`, `lab train` and `lab check-loso`): every agent sees
each case without its visible pits and pit observations (`runner.without_pits`); weather and forecasts are unchanged
and truth is never shown. The plan records `hide_pits: true` (so a run cannot resume in the other mode), site-run
reuse and SNOWPACK segment sharing are off, and the training cache keeps its engine profiles apart
(`engine_id` + `+hide_pits`). Off by default: plans, keys and results are as before.

Consequences: pits-hidden predictions of the column and process families run the whole winter from its start, about
4 times slower (1.6 s against 0.4 s per case in the cloud). A model trained this way reaches the site only if its
with-pits score holds and it passes a random-winter promotion check (ADR-166). Advisory only.

Update (2026-12-01): three pits-hidden training runs from the site's Carver (`process_settle` widening, 17 genes,
3-day forecasts only, 12 rounds of 12, seeds 71-73; 5-6 h each in the cloud and on the owner's Mac). Best (seed 72),
scored fresh with `lab compete`, against the starting Carver per case: pits hidden +1.78 training (877), +1.07
locked (68; 90% winter-resample range +0.33 to +1.74), +1.22 Parker Ridge (227; +0.17 to +2.39); with pits +0.14,
-0.21, -0.38 (ties). Random-winter promotion check in pits-hidden mode (draw 5521: 2007-08, 2008-09, 2016-17; 5
rounds of 6, `--genome nopit-carver-s71/9/1`): evolved 0.5782 vs SNOWPACK 0.4412, 3 wins of 3, PASS; fold winners
beat the starting Carver on the held-out cases by +2.32 per case (all three winters, 43 of 60 cases). Two bugs found
by the first check attempts and fixed: `_opts_from_plan` let a command line's engine drop a run's pits-hidden mode,
and the prediction cache key held `hide_pits` only for engine families. No site change.

## ADR-174 The site's main model becomes the pits-hidden Carver (owner, 2026-12-02)
**Context.** ADR-173 trained Carver Daniels to forecast with the pits hidden. The winner of run nopit-carver-s72
(process_settle, 8cd5c6f3b1) against the previous Carver (1cde34ca4b), pits hidden: locked winters +1.07, Parker
Ridge +1.33 over 17 non-locked winters (better in 12), random-winter checks +2.32 (draw 5521) and +0.14 (draw 3030;
5 of 6 winters better), and it beats standard SNOWPACK in every test. With pits visible it ties (+0.14 training,
-0.21 locked, -0.38 Parker). Owner 2026-12-02, after the extra tests: "Yes, switch the site to it".
**Decision.** `config/site_main_model.json` holds the s72 genome under the same display name, Carver Daniels. The
previous genome is kept in `config/site_main_model_previous.json` (read by nothing but a test); copying it back over
the main file reverts the site. Standard SNOWPACK stays one choice away on the page.
**Consequences.** The site restarts its main run from each pit, which is the with-pits case where the two tie, so
day-to-day profiles change little. The gain is in the stretch before a season's first pit, which runs from bare
ground on weather alone, and in forecasts for terrain with no pit. Past seasons' `<season>_main.json` files are
rebuilt with `snowagent update main-model --season Y` (the daily update rebuilds the live season).

## ADR-177 A learned hardness fix on the main model's layers (owner, 2026-12-02)
(ADR-175 and ADR-176 are taken by the unmerged local-weather work.)
**Context.** A study on 2026-11-30 found a small learned model that says how hard a pit will call each of Carver's
layers adds about +0.3 points per forecast on the locked winters, and that dropping doubtful weak layers or changing
grain forms does not hold up. On 2026-12-02 the same study on the pits-hidden Carver (ADR-174), with the model type
written down before looking: +0.36 locked with pits, +0.55 pits hidden, and two random-winter draws (4572: 2007-08,
2009-10, 2022-23; 6868: 1997-98, 2009-10, 2011-12) +0.22/+0.12 with pits and +0.74/+0.81 pits hidden. Owner
2026-12-02: "Yes" to putting it on the site.
**Decision.** `snowagent.lab.agents.hardness_fix`: boosted regression trees (sklearn HistGradientBoostingRegressor,
depth 3, 200 trees, learning rate 0.05, at least 40 layers a leaf) on 85 inputs per layer: the layer's hardness,
grain form, presence, place and thickness, its neighbours' grain and hardness, the snow depth, the start pit's age and
depth, the day of the year, the plot, and weather summaries over the last 1 to 60 days at the valid hour. It replaces
the layer's hardness (clipped F..I) and nothing else, so it never adds, removes or relabels a layer (principle 1). Two
fits: `pits` (column started from a pit) and `hidden` (no pit). Fitted by `scripts/fit_hardness_fix.py` on the
training winters of Banff and Parker Ridge only (the locked 2023-26 winters and later are never read), stored as
plain numbers in `config/hardness_fix.json` and evaluated with numpy, so no fitted-model file of a library version is
needed. The process families' fixed switch `proc_sw_hardfix` (default off, out of the hash at its default, so every
existing genome keeps its id) turns it on in the lab agent and on the site (`ops.main_model.site_rows`). The fit
file's hash joins the training cache key and the main model's code version; `SNOWAGENT_HARDFIX` names another fit (a
check's refit without its held-out winters). The site's Carver Daniels has it on (genome dec4af5e83; 8cd5c6f3b1
without it, so removing the one gene reverts it).
**Verification (in the lab, fix on vs off, the shipped fit).** Locked winters with pits: Banff +0.31 (62.64 to 62.95,
3 of 3 winters), Parker +0.35 (2 of 2). Pits hidden: Banff +0.58 (59.12 to 59.70, 3 of 3), Parker +0.48 (2 of 2).
Random-winter draw 4572 (refit without those winters): with pits Banff +0.21 (1 of 3 winters better, the others tie),
Parker +0.46; pits hidden Banff +0.83 (3 of 3), Parker +0.31. Training winters are in sample (+0.5 to +1.0).
**Consequences.** The site's main profiles get pit-like hardness (firmer facets, softer crusts and ice layers, as the
2026-11-30 study found); grain forms, layers and depths are unchanged. A future retrain of Carver should refit the fix
on the new genome's layers (`table` then `fit`), since it learns the column's habits. The 2026-11-30 suggestion to
write these lessons into Carver's own rules instead stays open.

## ADR-178 Parker Ridge's snowfall gene at 1.3 in the site's main model (owner, 2026-12-03)
**Context.** Three pits-hidden retrains of the main model with Parker Ridge's pits in training (ADR-138, ADR-173;
runs parkhide-carver-s101/102, 12x12, start = the site's Carver) tied or lost at Banff, and gained at Parker mostly by
raising Parker's own snowfall gene `snow_mult_park` (ADR-172) to 1.29 and 1.16. Changing only that gene on the main
genome (Banff identical by construction): training winters best at 1.3 (+1.92 with pits, +5.76 pits hidden over 203
forecasts); three random-winter draws (4572, 6868, 2813), each choosing the value on the other open winters, all chose
1.3 and gained on the held-out Parker winters +2.12/+2.06/+2.84 with pits and +6.37/+7.84/+4.84 pits hidden; locked
2023-25 (24 forecasts) +0.81 with pits, +1.91 pits hidden. Owner 2026-12-03: "Yes, open a pull request".
**Decision.** `config/site_main_model.json` sets `snow_mult_park: 1.3` (on top of the plot's ERA5 factor 1.3 of
ADR-170, so about 1.69 times ERA5's snowfall on reanalysis hours). The hardness fix (ADR-177) is refitted on the new
genome's layers (`scripts/fit_hardness_fix.py table` then `fit`). Genome 991196ba50.
**Consequences.** Only the site's Parker Ridge profiles change. The total factor is above the Big Bend gauge ratio
(1.29), so part of it likely makes up for the column settling too fast (2026-11-29 depth study); a settling fix would
call for refitting this gene. Report: project folder `lab/analysis/parker-hide-retrain-2026-12-02/`.

## ADR-179 Faceted grains settle more slowly, more so when cold (owner, 2026-12-03)
**Context.** The column model's settling (Anderson/Crocus viscosity, ADR-169) has one stiffness number for all old
snow. A grid over it on the main model (2026-12-03) found today's value best on the weather-only score, while runs
started from a pit still come out about 4.5 cm shallow at Banff and Parker Ridge 5-7 cm short in both modes: one
number fixes the average and harms some pits. Faceted snow and depth hoar are known to densify slowly under load
(Sturm and Benson 1997 for Alaskan depth hoar; SNOWPACK's viscosity depends on grain shape and temperature). Owner
2026-12-03: "Yes, move ahead with this".
**Decision.** Two fixed genes in `col_settlement`: `col_facet_visc_mult` (1-6, default 1) multiplies the viscosity of
FC and DH elements, and `col_facet_visc_cold` (0-0.15 per K, default 0) stiffens them further by
exp(k x degrees below 0 degC). At the defaults nothing changes and genome ids stay the same (ADR-128). Values are
chosen by a grid on the main genome, picked on the weather-only score with random-winter draws fixed beforehand
(ADR-166, ADR-173); the locked winters only confirm a winner.
**Consequences.** No site change by this ADR. A winner would need the hardness fix (ADR-177) and Parker's snowfall
gene (ADR-178) refitted, since both interact with depth. Grid result 2026-12-03 (24 versions): stiffer facets lose on
the weather-only score (Banff too deep, Parker weak layers worse) and gain about +0.5 to +0.7 with a pit shown; the
random-winter picks were near-neutral and mixed on held-out winters, so the genes stay at their defaults. Report:
project folder `lab/analysis/facet-settling-2026-12-03/`.

## ADR-180 Snow from the start pit can settle more slowly (2026-12-03)
**Context.** Pit-started forecasts without a depth sensor end about 7 cm too shallow at Banff (open winters, 317
forecasts), and the gap is about the same whatever the snowfall since the pit, so it is not missing snow. An
instrumented run puts much of the settling in the pit's own layers: decomposing snow (DF) built at about 140 kg m-3
from hand hardness gets the full new-snow breakdown, and the thick faceted layers settle too. Weather-only runs have no
pit snow. Owner 2026-12-03: try the pit-start follow-ups while away.
**Decision.** Two fixed genes in `col_settlement`: `col_pit_visc_mult` (0.5-6, default 1) multiplies the viscosity of
elements from the start pit (`Column.new` false), and `col_pit_destructive_mult` (0-1, default 1) scales their new-snow
breakdown. A third, `col_facet_visc_scope` (all/pit, default all), can limit ADR-179's facet stiffening to the
pit's facets. At the defaults nothing changes and genome ids stay the same; a weather-only run is unchanged by
construction. The genome size guard `max_genes` rises from 72 to 80. Values are chosen by a grid on the main genome in pit-shown mode with random-winter draws fixed
beforehand; the locked winters only confirm.
**Consequences.** No site change by this ADR. The site's main model restarts from each pit with layers, so a winner
would change the site between pits; that needs the owner's yes.

## ADR-181 Parker Ridge's snow depth sensor scaled to the plot (2026-12-03)
**Context.** Weather-only runs at Parker Ridge end on target in the ERA5-only winters (-2.2 cm, 165 forecasts) but
21-31 cm short in the Big Bend station winters (2019-23, 38 forecasts). The column follows the snow depth sensor's own
reading when no pit gives an offset, and Big Bend (2.9 km away, 115 m higher, windier) held 0.76 times the plot pit's
depth at the same hour (17 open-winter pairs, median; -30 cm mean). A wind-based gauge catch correction (ADR-152,
`proc_sw_catch on`) left Parker unchanged and overshot Banff by 7-28 cm.
**Decision.** An area gene `sensor_scale_park` (0.7-1.8, default 1, fixed, `area: jasper`) multiplies Parker's sensor
reading before the column uses it (also for the pit offset). Every other plot keeps 1. The value is chosen by a grid
with random-winter draws fixed beforehand; the locked winters only confirm.
**Consequences.** No site change by this ADR. The site's main model runs from snow-free to each season's first pit on
the same sensor, so a winner would change its early-season Parker profiles.

## ADR-182 Runaway weighing-gauge hours are bad (owner, 2026-12-03)
**Context.** The existing gauge check catches a gauge that stops (ADR-113), not one that keeps adding catch. Big Bend
added about 630 mm from 16 to 31 October 2024 while its depth sensor went from 1 to 35 cm (then a reset), which put
3 m of modelled snow at Parker Ridge by November in weather-only runs. Sunshine added about 337 mm from 26 March to
8 April 2024 (207 mm on 3-5 April) while its depth rose about 10 cm. Owner 2026-12-03: "Yes".
**Decision.** In `ingest.fts360.load_station`, over the merged record: in a 72 h window where the gauge's QC-ok
increments add more than 75 mm, the station's own snow depth (24 h median, QC ok) rises less than 5 cm from start to
end, and the mean air temperature is below -1 degC, every hour of that window that adds catch is flagged bad. The
forcing then takes ERA5 for those hours, as for any bad gauge hour. Raw data are unchanged (flag, don't delete).
**Consequences.** On the stations used it flags only those two spells (Bow Summit's gauge none). In the lab only
locked-winter cases change: Banff 2 Goat's Eye forecasts (April 2024; depth error +55/+63 cm -> -10/-2 cm, locked
+0.28 with pits, +0.25 weather only); Parker 2024-25 (depth error +123/+133 cm -> +7/+1 cm, locked weather only
+1.34; with pits -0.48, one pit whose 3 m column happened to score full marks on weak layers). No open-winter score
changes. The site's past-season Goat's Eye and Parker profiles for those weeks change on the next rebuild.

## ADR-183 Pit-snow settling on the site's main model (owner, 2026-12-03)
**Context.** The site's main model restarts from each pit (ops/main_model.py). Pit-started forecasts with no depth
sensor ended about 7 cm too shallow at Banff because the pit's own layers settled too fast. ADR-180 added fixed
genes that act only on start-pit snow.
**Decision.** Owner chose "Yes, open the PR" (2026-12-03 23:13 UTC): the main model (still Carver Daniels) sets
`col_facet_visc_scope` pit, `col_facet_visc_mult` 2.5, `col_pit_visc_mult` 1.5, `col_pit_destructive_mult` 0.2.
Genome 991196ba50 -> de4f448f89. The hardness fix (ADR-177) was refitted on the new genome (training winters only);
rescoring with the refit changed scores by under 0.1, so the refit is kept for consistency.
**Evidence** (vs today's main model, pits shown, QC-cleaned data of ADR-182): open winters Banff +0.55, Parker
+1.05 (depth error Banff -4.5 -> 0.0 cm, Parker -6.8 -> -1.8 cm); 2 of 3 pre-drawn random-winter checks picked it;
locked 2023-26 Banff +0.33, Parker +1.28. Weather-only forecasts identical pit by pit (945 Banff, 227 Parker).
**Consequences.** Site profiles change after the next `update build` + `main-model --season 2025`. Switching back is
removing the four genes from config/site_main_model.json.

## ADR-184 Parker Ridge's sensor scale only in runs without a start pit (2026-12-04)
**Context.** With the pit-snow settling of ADR-183 the main model's Parker depth is about right when a pit is shown
(open -1.8 cm), but weather-only runs in the Big Bend winters (2019-25) end 26 cm short (open) and 18 cm short
(locked). On the 11 such pits with full density, the model holds 23% less snow by weight (263 against 341 kg/m2) at
the right density (259 against 265 kg/m3): missing snow, not settling. The column copies Big Bend's depth, which
reads about 0.76 times the plot's (ADR-181). The ERA5-only winters are -2 cm.
**Decision.** Two fixed area genes, neutral by default (genome ids unchanged): `sensor_scale_scope` (all | nopit):
with nopit, `sensor_scale_park` applies only to runs with no start pit, because a start pit already sets the plot's
depth and offsets the sensor (ADR-100); `sensor_use_park` (on | off): off ignores Big Bend, so new snow comes from
the gauge/ERA5 with the plot's factors. The site's main model is not changed here (owner's call).
**Evidence** (Parker, 227 cases, vs today's main model de4f448f89; points out of 100). Open winters weather-only:
scale 1.15 +0.65, 1.3 +1.35, 1.45 +0.63, sensor off +1.54 (Big Bend winters +3.5, +7.2, +3.4, +8.2); pits shown:
+0.02, +0.09, +0.01, -0.21. Picking on pits + weather-only average, three pre-drawn random-winter draws (seeds 6107,
2754, 8830: one Big Bend winter and two ERA5 winters held out) picked 1.3, 1.3, off (held out weather-only +1.8,
+5.0, -1.5); leave-one-Big-Bend-winter-out picked 1.3 three times of four (held out +5.8, +1.0, +14.9) and off once
(2019-20, -7.1). Locked 2023-25 (24 cases): scale 1.3 weather-only +4.41 (2023-24 +6.6, 2024-25 -3.8), pits shown
-1.56 (grains and weak layers worse; depth error -1.2 -> +0.2 cm); sensor off +8.47 / -2.04. With scope nopit, the
pit-shown scores equal today's except the four open first-of-season cases that have no start pit (+0.14 open mean,
locked unchanged), and weather-only scores equal scale 1.3's case by case. The nopit scope was chosen after the locked
look showed scaling hurts pit-started runs; it adds no tuned number.
**Consequences.** If adopted on the site (scale 1.3, scope nopit), Parker's main-model profiles change only from the
season start to the first pit of each Big Bend winter (Banff never: the genes are Parker-only).

## ADR-185 Parker's Big Bend sensor scale on the site's main model (owner, 2026-12-04)
**Context.** ADR-184: weather-only Parker runs in the Big Bend winters end about 26 cm short because the column copies
Big Bend's depth; scaling it by 1.3 only in runs with no start pit fixes it without touching pit-started runs.
**Decision.** Owner chose "Yes, open the PR" (2026-12-04 03:50 UTC): the main model (still Carver Daniels) sets
`sensor_scale_park` 1.3 and `sensor_scale_scope` nopit. Genome de4f448f89 -> 0a7d51d8d3. The hardness fix (ADR-177)
was refitted on the new genome (training winters only).
**Evidence** (new genome + refit vs today's genome + today's fix, points out of 100): Parker weather-only open +1.37,
locked +4.34 (depth error open -6.6 -> -1.7 cm, locked -13.0 -> +2.4 cm); Parker pits shown open +0.12, locked
-0.04; Banff open and locked within ±0.03 in both modes (the refit only).
**Consequences.** On the site, Parker's main-model profiles change from the season start to the first pit of each
Big Bend winter (2018-19 on) after the next `update build` + `main-model` backfill; Banff unchanged. Switching back
is removing the two genes from config/site_main_model.json (and restoring the previous hardness_fix.json).

## ADR-188 Weak-layer rules for the process column: facets persist, slow faceting under moderate gradients (2026-12-05)
**Context.** Owner said yes (2026-12-05) to writing new rules, not only retuning settings, for how Carver forms weak
layers. A diagnosis of today's main model on the open winters (lab/analysis/weak-layer-rules-2026-12-05 in the project
files) found that in weather-only runs snow older than about two months is faceted in the pits 76-91% of the time even
where the model reports rounded grains or decomposing fragments: the model lets its own facets round back, and snow
under a gradient just below the faceting threshold never facets. The continental-snowpack literature calls such
grains persistent: facets round only slowly and are still drawn as facets (FCxr) while they do.
**Decision.** Four fixed genes in `col_switches`, off by default (genome ids unchanged): `col_facet_persist` (on: facets
the model made do not round back in dry snow, as the start pit's do under ADR-128); `col_slow_facet_frac` (below 1:
dry snow under a gradient between this share of `col_facet_gradient_k_m` and the threshold facets
`col_slow_facet_mult` times slower than `col_facet_hours`) and `col_slow_facet_where` (all, rounded, lower: only the
lower half of the snowpack). Slow faceting is in the process agent's metamorphism (the column family is unchanged).
`max_genes` 80 -> 96.
**Evidence** (per-case composite points vs today's main model, open winters; Banff 877 / Parker 203 cases):
persist + slow faceting 0.5 x g0, x10, lower half (`p_lo50`): weather-only Banff +0.43 [+0.31, +0.52] (19/25 winters),
Parker +0.42 [+0.12, +0.72] (14/17); with pits Banff +0.11, Parker -0.09. Persist alone: weather-only Banff +0.26, pits
0.00. Slow faceting everywhere or in rounded snow only added false weak layers at Banff. Three random-winter draws
(seeds 3141, 5926, 5358, fixed first) all picked `p_lo50`. Locked winters, looked at once: Banff weather-only +0.40
(3/3 winters), with pits +0.04; Parker +0.06 / +0.01. Gains are in grain agreement; the weak-layer score is unchanged.
**Consequences.** Off by default; the site changes only on the owner's word (config/site_main_model.json).

## ADR-189 Research notes page on the public site (owner, 2026-12-05)
**Context.** The owner asked for the snowpack site (not the weather explorer) to carry the findings so far, the
improvements, the testing method, progress graphs and the main model's genome and score weights, written for a
layman, with room for the instability work, which stays off the weather explorer.
**Decision.** A separate page `web/research.html` (with `research.js`), linked from the main page, rather than
growing `index.html`. Numbers are copied from the lab's reports and are static text; the genome view is generated by
`scripts/build_research_genome.py` from `config/site_main_model.json` and plain-words labels in
`docs/lab/genome_labels.json` into `web/research-genome.js`. Nothing under `web/data/` changes, so the weather
explorer's inputs keep their format. The page has an empty `#instability` section for that work. The three files are
added to `STATIC_FILES`, so the deploy check refuses a site without them.
**Consequences.** When the main model's genome changes, rerun the generator (the test fails until it is rerun).
Progress numbers after 1 December are estimates (score before plus the change's own measured locked-winter gain) and
are marked so on the page. No team surnames appear on the page.

## ADR-190 April rules on the site's main model: warm-pack facet boosts off, thin melt layers as one zone (owner, 2026-12-05)
**Context.** The main model scores worst in April (weather-only Banff 50.6 vs about 61 in March, open winters). In
April it forecasts 16 layers where the pits show 10, three times the pits' melt layers (mostly thin crusts and melt
layers stacked in the top 20 cm), and 1.6 false facet weak layers per pit (0.65 in March), most of them in the upper
half of the pack and half of them next to a crust: the process model's crust and wet-layer faceting boosts keep
making facets in a spring pack that the pits show rounded or melt-affected. Settings (albedo, water held, hours wet
to a melt form) and melt-form labels were already tried with no gain (2026-12-03), and slowing the wetting front lost
2 to 6 points weather-only (2026-12-05).
**Decision.** Owner chose "Open a PR for both rules" (2026-12-05 14:24 UTC). Two fixed genes in `col_switches`, at
their defaults left out of the genome hash and inactive, so every saved genome keeps its id and its predictions:
- `proc_boost_pack_tmax_c` (process families): the crust and wet-layer faceting boosts act only while the
  snowpack's mass-weighted mean temperature is below this; default 1 degC (always). Site: -5 degC.
- `col_melt_merge_m`: in the reported profile a melt layer (MF, MFcr, IF) thinner than this joins the melt layer it
  touches (thicker one's grain, thickness-weighted hardness and density), thinnest first; default 0 (off). Site: 4 cm.
The main model (still Carver Daniels) sets both (genome 0a7d51d8d3 -> b1a3e3d9b9); the hardness fix (ADR-177) was
refitted on the new genome (training winters only).
**Evidence** (fix off for every version, points out of 100, open winters unless said; picking on weather-only
scores with random-winter draws fixed before any score; locked winters looked at once, at the end). Cutoff grid
{off, -1, -2, -4} then {-4, -5, -6, -8, -10} degC: -4/-5 best with pits; the weather-only rule picked -6 in all
three draws (6188/1947/8402) but held out mixed, so -5 (best over all four open tests) was taken. Melt merge {2, 4,
8, 15} cm: all three draws (4127/8890/1563) picked 4 cm, held out +0.03 to +0.09 Banff. Combined vs main:
Banff pits +0.20 (22 of 25 winters better), weather-only +0.24 (20/25); Parker pits +0.24, weather-only +0.21.
April Banff weather-only: false facets 1.61 -> 1.22 per pit, layers 16.1 -> 14.1. Locked: weather-only Banff +0.67
(3 of 3 winters), Parker +0.63 (2 of 2); pits shown Banff -0.12 [-1.0, +0.8], Parker -0.79 [-1.0, +0.1]. A faster
rounding of warm facets (x5) lost 0.4 to 0.6 weather-only and was dropped. Site genome with the refitted fix vs
today's site genome with today's fix: Banff pits open +0.19 (19/25), locked -0.10 (1/3); Banff weather-only open
+0.27 (21/25), locked +0.68 (3/3); Parker pits open +0.25 (12/17), locked -0.64 (1/2); Parker weather-only open
+0.20 (10/17), locked +0.79 (2/2).
**Consequences.** Spring profiles on the site change after the next `update build` + main-model backfill. Switching
back is removing the two genes from config/site_main_model.json and restoring the previous hardness_fix.json.
Report: project folder lab/analysis/april-melt-2026-12-05/report.md.
**Merged after ADR-191** (owner "merge" for both, 2026-12-05): the site genome carries both rule sets (84e20e5f96 ->
b9317fd1f7) and the hardness fix was refitted on it. Combined + refit vs the ADR-191 site model + its fix: Banff pits
open +0.22 (20/25), locked +0.07; Banff weather-only open +0.38 (23/25), locked +1.01 (3/3); Parker pits open +0.24,
locked -0.78 (1/2); Parker weather-only open +0.13, locked +0.65 (2/2).

## ADR-192 Layer instability: the Swiss model in the lab, a Rockies retrain, results on the research page (owner, 2026-12-05)
**Context.** The owner asked for an instability graph like the Swiss "punstable" one, to find weak layers that
could start avalanches. Mayer et al. (2022) published a random forest (400 trees, six layer features) that gives a
SNOWPACK layer a probability of being unstable. Its trees are public in the CRAN package `sarp.snowprofile.pyface`
0.4.3 (CC BY-SA 4.0). The owner approved (2026-12-05) using the authors' code, Avalanche Canada's archived bulletins
as the first avalanche check, and keeping the weather explorer unaffected. He then chose a Rockies retrain and "more
data first". He decided the results go on the research page (ADR-189), not on the weather pages.
**Decision.** `lab/services/instability.py` keeps the forest as plain arrays (`models/punstable_mayer2022.npz`,
walked with numpy, no pickle at run time; matches scikit-learn exactly) and the six features. The lab stability
check (version 5) scores `punstable` beside SK38 and depth alone. Column models, which have no grain size or shape,
get them from a table by grain class and age fitted on open-winter standard SNOWPACK layers
(`models/grain_table.json`). Their strain rate comes from their own settling, and their shear strength from the
existing formula. The Rockies retrain and the bulletin checks are research scripts (`scripts/instability/`). The
findings are written up in the research page's instability section. Nothing is added to the site's profiles or
data files.
**Evidence** (open winters only; each winter scored by models trained without it; locked and blind winters untouched).
Pits with test breaks (698: 590 Banff, 108 Parker), weakest layer within 10 cm of a break: chance 33%, Swiss on
Carver 33% (on SNOWPACK's own layers 48%), depth alone 54%, SK38 55%, Rockies 56-57% (better in 11-13 of 24 winters,
not proven). Plot-days (6,700, 2012-13 to 2022-23) against the bulletin for Banff, Yoho and Kootenay, with the score
running from 0.5 (chance) to 1.0. For size 2+ slab avalanches that day or the next: snow depth and new snow alone
0.58, SK38 0.56, Swiss 0.60, Rockies trained on pits and bulletins 0.62 (but only 50% on pits), all together 0.62.
For Considerable or higher at treeline: 0.70, 0.57, 0.72, 0.72 and 0.74.
**Consequences.** No model, score weight, site output or data contract changes. Layer information adds only 0.01 to
0.04 to what new snow and depth already say about touchy days. The next real step is closer avalanche records (for
example the operation's InfoEx data, analysed by a program on the owner's computer that reports only summary
numbers), not a new site graph.

## ADR-191 The ADR-188 facet rules on the site's main model (owner, 2026-12-05)
**Context.** ADR-188 added two rules (model facets persist; slow faceting under a moderate gradient in the lower half
of the snowpack) that passed random-winter picking and one locked look. Owner chose "Both" (2026-12-05 14:04 UTC): a
site pull request now, and a weather-only Mac retrain with the rules on.
**Decision.** config/site_main_model.json (still Carver Daniels) sets `col_facet_persist` on, `col_slow_facet_frac`
0.5, `col_slow_facet_mult` 10, `col_slow_facet_where` lower. The hardness fix (ADR-177) is refitted on the new genome
(training winters only); against the old fix with the rules on, open winters move by at most ±0.01.
**Evidence.** As ADR-188 (vs today's main model, open winters, with the refitted fix): weather-only Banff +0.43 (21/25
winters), Parker +0.42 (14/17); with pits Banff +0.10, Parker -0.08. Locked (one look, before the refit): Banff
weather-only +0.40, with pits +0.04; Parker +0.06 / +0.01.
**Consequences.** The site restarts its main model from every pit, so profiles change mostly before a season's first
pit and low in the pack between pits, after the next `update build` + `main-model` backfill. Switching back is removing
the four genes (and restoring the previous hardness_fix.json). The April-melt site change (ADR-192) also edits this
genome: whichever merges second rebases, refits the fix on the combined genome and re-checks.

## ADR-193 Instability against the bulletins' named weak layers; the 2022-23 archive dropped (owner, 2026-12-05)
**Context.** ADR-192's bulletin checks used whole-region avalanche days, a coarse label. Bulletins often name the
layer of concern by its burial date ("the Dec 10 surface hoar"). The owner chose this next step (2026-12-05 20:27
UTC). While reading the archive, we found that its 2022-23 winter is the same November bulletin repeated all season
(3 distinct bulletins in 181 days).
**Decision.** `scripts/instability/named_layers.py` reads each bulletin's named layers (date, grain words, depth
range). In Carver's daily 18 UTC column, a named layer lies at the depth of the snow born since that date. A number
hits when its weakest layer below ski depth is within 10 cm of a named layer. The 2022-23 archive winter is left
out of every bulletin check, and the research page numbers were corrected to match.
**Evidence** (open winters 2012-13 to 2021-22, Banff plots and Parker; blind by winter). 1,704 mentions on 1,057
days. 2,232 plot-days have a named layer inside the column. Carver's depth for a named layer has median 50 cm
against the bulletins' 42 cm, and lies within the bulletin's range ±10 cm 43% of the time. Hits: chance 21%, Swiss
on Carver 34%, depth alone 48%, SK38 49%, Rockies (pits) 45%, Rockies (pits + named layers) 50% (+0.7 vs SK38,
range -3.9 to +5.2, 7 of 10 winters). Corrected bulletin-day results, without 2022-23 (6,157 plot-days): size 2+
slab days: weather only 0.59, SK38 0.57, Swiss 0.62, Rockies (pits + bulletins) 0.63, all 0.64. Considerable or
higher: 0.70, 0.57, 0.73, 0.73, 0.75.
**Consequences.** No model, site or data change. Of the numbers tested, the skier index and the Rockies version
point at the bulletin's layer about half the time, but neither clearly beats depth alone. Closer records (InfoEx)
remain the next real test.

## ADR-194 Weak layer tracker: a forecaster form of the instability work, on the research page (owner, 2026-12-05)
**Context.** Ben (2026-12-05) asked to turn the instability graphs into something forecasters can use. ADR-192/193
showed that no instability number clearly beats depth alone (pit failure layer: SK38 55%, depth 54%, Rockies 56-57%,
chance 33%), while the model's depths for the bulletins' named layers are close (middle 50 vs 42 cm). Instability
stays off the weather pages (ADR-189).
**Decision.** `snowagent.web.weak_layers` follows the main model's weak layers (FC, DH, SH; runs joined across a
crust or a row of 3 cm or less) through a season's daily 18 UTC site profiles. A layer is placed by the water
equivalent below it ("mass height"), which settlement does not change, and is the same layer next day when the mass
intervals overlap (gone after 5 days unseen). Its name is its burial date: the last day the surface stood at its
top. Per day: depth, 3-day depth change, 3-day new load (mm w.e.), slab thickness and mean hardness, the layer's
hardness, the four-sign count (ADR-144) and SK38 (column_stability.sk38 from the site rows), and a status (at
surface, loading >= 10 mm in 3 days, recently buried <= 7 days, deep >= 100 cm, dormant). Hints for problem types
use field-guide thresholds, shown with each hint: storm slab >= 25 mm w.e. in 3 days; persistent slab: a tracked
layer 20-150 cm down under a slab of mean hardness 4F- or harder; deep persistent: >= 150 cm, or basal under
>= 100 cm; wet: >= 0.5% water in the top 20 cm. The summary paragraph is written by code, not an AI. Page
`web/weak-layers.html` (linked from the research page) reads `web/research-data/weak_layers/`, built by
`scripts/build_weak_layers.py` from the site's `*_main.json` files; this change commits a snapshot (2025-26 and
2026-27 to 4 Dec). Every file carries the run's run_id, forcing hash and engine version.
**Not decided.** Daily refresh of the tracker files in the site build (touches the daily routine: Ben's call), and
the hint thresholds, which are untested: next, check named layers and hints against the 2012-13..2021-22 bulletins.
**Consequences.** No model, scoring or data-contract change. Pit restarts in station seasons can make depths jump
and rename a layer; the page says so.
**Check (2026-12-05, open winters 2012-13..2021-22, 36 plot-winters; Parker 2014-17 has no cloud weather).** As the
site runs (pit restarts) and weather-only gave the same picture. Hints against Avalanche Canada's daily problems
(6,200 plot-days, Nov-Apr): storm slab shown 36% of listed days vs 7% of others (driver AUC 0.75); wet 59% vs 8%
(0.77); persistent slab 83% vs 73% (no skill); deep persistent 8% vs 6% (no skill). Named layers (4,974 plot-layer
days, Banff plots): a tracked layer buried within 3 days of the named date 8% (7 days: 13%), chance by shifted dates
7%; model crust rows buried within 3 days of named crusts 22% vs 9%. Pit-test breaks (287 in 158 pits): inside a
tracked layer +-10 cm 64% vs 71% for a random depth (tracked complexes cover most of the column). The page states
these numbers. Not adopted on these winters: any retuning (it would be in-sample).
**Crusts and hint rules, held-out test (2026-12-05, Ben chose "Yes, try crusts").** Picked on 2012-13..2016-17,
tested on 2017-18..2021-22 (site-run main model). Named layer matched within 3 days, test winters: persistent units
only 10.6% (chance 8.0%); crusts joined into units 12.2% (8.0%); each crust its own layer 18.2% (12.9%), crusts
25%. Adopted: crusts followed on their own (`TRACK_CRUSTS = "separate"`). Persistent slab rules (age x depth range
x slab hardness, 48 tried): dev pick skill +0.13, test -0.04 (current rule +0.07/+0.09); deep persistent (12 tried):
dev +0.25, test +0.06. None held up, so both hints are removed; storm slab and wet hints stay.

## ADR-195 Crusts break down into facets under a strong gradient (lab switch, off by default) (owner, 2026-12-05)
**Context.** Owner asked (2026-12-05) for a smarter way to remove the false crusts the weather-only main model draws.
Open winters, weather only: about 2.5 crusts per Banff profile, 1 in 5 matching a pit crust; where a false crust sits
the pit shows facets or depth hoar in about 1,100 of 1,379 cases; false crusts had mostly sat under a strong gradient
for weeks, often in the bottom fifth of the pack. The age-only fade of 2026-12-04 (not in the repository) removed
about 4.5 false crusts per real one lost and gave no clear gain.
**Decision.** Fixed process genes `proc_crust_facet_mult` (0 = off, the default) and `proc_crust_facet_where`
(`all`/`lower`). A crust's faceting progress counts from the hour it became a crust (start-pit crusts start at 0);
a dry crust below -0.1 degC whose progress reaches the setting becomes facets. Physical basis: strong gradients
facet crusts from within (Fierz 1998; Jamieson 2006); Banff named crusts are about 4 in 10 facets after 6 weeks
(crust study, 2026-11-22). Old genomes are unchanged.
**Evidence.** Combined main model (ADR-188 + ADR-190), setting 5 picked by all three random-winter draws (seeds 7311,
2468, 9054 fixed before scores). Open winters: weather-only Banff +0.28 (17/25), Parker +0.18 (10/17); with pits
+0.02 / +0.06. Held-out Banff weather-only +1.47/+0.57/+0.73, Parker weather-only -0.30/-0.14/-0.21. Locked (one
look): weather-only Banff +0.54, Parker +0.95; with pits +0.18 / +0.13. Banff false crusts 1,150 -> 434 (real found
341 -> 197). Report: lab/analysis/crust-breakdown-2026-12-05 in the project folder.
**Consequences.** Nothing changes until a genome sets the gene; putting it on the site's main model is the owner's
call (and needs the hardness fix refitted).

## ADR-196 The ADR-195 crust breakdown on the site's main model (owner, 2026-12-05)
**Context.** ADR-195 passed random-winter picking (setting 5 in all three draws) and one locked look. Owner chose
"Yes, site PR" (2026-12-05 23:57 UTC).
**Decision.** config/site_main_model.json (still Carver Daniels) sets `proc_crust_facet_mult` 5 and
`proc_crust_facet_where` all (genome 783e059fdb, was b9317fd1f7). The hardness fix (ADR-177) is refitted on the new
genome (training winters only); against the old fix with the rule on, every test moves by -0.00 to +0.08.
**Evidence.** Site version vs today's site model: open winters weather-only Banff +0.28, Parker +0.18; with pits
+0.03 / +0.06. Locked (rescore of the same pick, no choice made on it): weather-only Banff +0.55, Parker +1.03; with
pits +0.20 / +0.13.
**Consequences.** Profiles change mostly before a season's first pit and low in the pack, after the next `update
build` + `main-model` backfill. Switching back is removing the two genes and restoring the previous
hardness_fix.json.

## ADR-197 Regional snowpack map on the research page, labelled not yet checked (owner, 2026-12-06)
**Context.** Owner (2026-12-06 01:54 UTC): "yes, start building this now, the whole thing": a map of Banff, Yoho and
Kootenay where a click on a spot shows its modelled profile, season chart and terrain, with height and aspect
filters and a region overview. Earlier choices (2026-12-05): regional results go on the research page first,
labelled not yet checked, never on the weather explorer pages; the main site only later on the owner's say.
**Decision.** `web/region.html` + `region.js`, linked from research.html `#region`. Data in
`web/research-data/region/` written by `scripts/build_region_map.py` (logic in `snowagent.web.region_map`) from the
region work's column runs (`region_columns*.tgz` from `scripts/region_terrain/region_columns.py`, read only) and the
90 m terrain layers. Spot files are gzipped per zone and height band (about 11 MB for three settings, against ~48 MB
as plain JSON) and unpacked in the browser (DecompressionStream). Any number of profile snapshots per winter is kept,
so weekly profiles appear without a page change. The default setting is the region work's preferred one
(`combined` once present, else `base`). Alpine spots (2500-2800 m band, or rock/ice ground) are marked less certain.
Shaded relief is drawn from the 90 m MRDEM-30 copy (an approved source); no outside map tiles or park boundaries.
**Traceability.** index.json records the archives' sha256, the model settings file's sha256, the spot list's
sha256, the run source (branch and commit) and the build time.
**Consequences.** Nothing about the model changes. Refreshing the page after a model change is: run the columns
again, then `python scripts/build_region_map.py --archive ... --source ...`. Spot forecasts from station actuals plus
weather forecasts are the next step and need the model thread's spot runner.

## ADR-198 Named places on the regional map: highway avalanche paths and ski touring areas (owner, 2026-12-06)
**Context.** Owner (2026-12-06 02:12-02:15 UTC): put the map's locations on known avalanche paths that affect the
highways in Banff, Yoho and Kootenay and on known ski touring areas, "not rogers pass", "use public data".
**Decision.** `config/region_named_places.json`: Parks Canada's highway closure areas (public area-closures page)
and Parks Canada's rated backcountry ski trips (public ATES class pages), Banff, Yoho and Kootenay only, located
with the Canadian Geographical Names Database (geogratis, public). Highway lines from the National Road Network
(NRCan, public) for Highways 1 and 93 in the map box (`web/research-data/region/roads.geojson`). Noseeum Peak and
Bison Peak have no official location and are left out; Eagle Mountain (Sunshine road, which the road file lacks)
found no start-zone cells facing a mapped highway and is skipped. `scripts/region_named_spots.py` picks real 30 m
cells by rule: two start-zone cells (30-45°, facing the road, ≥500 m above it, within 4 km) per highway place and
four touring slopes (25-40°, one per quarter, near median height) per trip: 150 spots in region_columns.json format
with the region work's terrain unit. The region work runs the model at them (its code, unchanged); the map shows
them as their own layer (triangles: highway paths, diamonds: touring), excluded from the balanced overview rose and
table. They are rule-picked slopes, not surveyed start zones, and not yet checked.

## ADR-199 Weather-only output: thin layers drawn into a neighbour, the faceted base as one layer (2026-12-06)
**Context.** Owner (2026-12-06 02:31 UTC) asked to close the layer-placement gap of weather-only forecasts. On the
main model of that day (open winters) the weather-only layer score had nearly caught up with runs shown a pit
(Banff 59.97 against 60.17; Parker 58.7 against 60.8), but weather-only profiles drew far more thin layers (30% of
layers under 3 cm against 13% in pits) and about twice as many facet and depth hoar layers in the lowest fifth of the
pack (2.9 per profile against 1.5 in pits). Thin false facet layers also cost weak-layer score. Stretching or
shifting the model's layers did not help (no depth bias in placement), and joining same-class layers everywhere lost
about 3 points (a joined layer's middle moves away from the pit's layers).
**Decision.** Two output rules on the process column (`layers_from_column`), fixed genes, off by default and left out
of the genome hash at their defaults: `col_thin_merge_m` (a reported layer thinner than this joins the touching
neighbour of its grain class, else the one nearest in hardness, thinnest first; it takes the neighbour's grain and
hardness), with `col_thin_merge_keep` (`crust` keeps thin MFcr/IF) and `col_thin_merge_scope` (`nopit`: only runs
without a start pit; `all`); and `col_base_merge_frac` (in the lowest share of the snow depth touching FC/DH layers
are one layer with the thicker one's grain; runs without a start pit only). Scoped to runs without a start pit
because in runs shown a pit the thin layers come from the pit and are real (offline test: -1.0 with pits).
**Evidence.** Main model of 2026-12-06, weather-only, random-winter picking with draws fixed before scoring
(report: lab/analysis/layer-placement-2026-12-06 in the project folder). Round 1 (thin 2/3/4 cm with or without
crusts, base 20%): all draws picked base 20%, but Parker's held-out winters lost (-0.88, -0.20, -0.83); not adopted.
Round 2 (new draws): base 15% picked by all three draws; held out Banff +0.26/+0.29/+0.42, Parker -0.34/+0.18/-0.04;
open winters Banff +0.42 (14/25 winters), Parker +0.37 (10/17). One locked look (base 15% only): Banff +0.28 (2/3),
Parker +1.86 (2/2, 24 cases).
**Consequences.** Nothing changes until a genome sets a gene; ADR-200 puts base 15% on the site.

## ADR-200 The ADR-199 faceted-base rule on the site's main model (owner, 2026-12-06)
**Context.** ADR-199's base rule at 15% passed random-winter picking and one locked look. Owner chose "Yes, open a
site PR" (2026-12-06 10:40 UTC).
**Decision.** config/site_main_model.json (still Carver Daniels) sets `col_base_merge_frac` 0.15 (genome 2d8cea6ce4,
was 783e059fdb). The hardness fix (ADR-177) is refitted on the new genome (training winters only; refit effect -0.02
to +0.02).
**Evidence.** Site version vs today's site model: open winters weather-only Banff +0.45, Parker +0.35; with pits
+0.04 / -0.02 (hardness refit only). Locked (rescore of the same pick, no choice made on it): weather-only Banff
+0.30, Parker +1.87; with pits +0.00 / +0.10.
**Consequences.** Profiles change only in runs without a start pit, low in the pack, after the next `update build` +
`main-model` backfill. Switching back is removing the gene and restoring the previous hardness_fix.json.

## ADR-201 Daily run of the main model at the named regional spots, from GFS (owner, 2026-12-06)
Context: the owner asked (2026-12-06, "let's do all this") for the regional page to show this winter at the 150
named spots (ADR-198), updated daily with the days ahead. ERA5 arrives months late; the site's own live fill is the
GFS day-1 composite (ADR-033).
Decision: `snowagent.ops.region_live`. The daily fetch extracts GFS 0.25 deg at the spots for each missing 00 UTC
run of the live season (leads 0-24 h, the newest runs to 72 h) into data/interim/forecasts/region/gfs, not into the
tracked archive (150 points would grow it by ~1 MB a day; the AWS archive keeps every run, so a fresh container
re-extracts the season in ~20 min). The daily build reruns each spot from the season start: GFS day-1 composite to
the newest hour, then the newest run's forecast to 72 h, moved to the spot's height and tilted onto its stored 30 m
slope with its horizon; the main model with the region settings of config/region_live.yaml (snowfall: the nearest
station's ERA5 depth-matching boost times that station's ERA5/GFS precipitation ratio of 2021-23, plus 0.14 per
100 m above the station; slower faceting under half forest; ADR-202's 5 mm albedo refresh). Output
web/research-data/region/live/{index.json, spots.json.gz} (git-ignored like web/data): daily depth, a profile every
7 days and at the newest hour, forecast profiles at +24/48/72 h with P(unstable) per layer. HRDPS is not used at the
spots yet (its per-variable files would double the day's 1.3 GB download unless taken from the Banff extraction).
Five snow-depth stations run as extra flat check spots, and index.json's `station_check` sets their daily model depth
beside the sensor (first run 2026-12-06: season mean differences -5..+6 cm). That is a running check only: the live
season is the blind-test winter, so nothing is tuned on it. Labelled not yet checked; no pits scored.

## ADR-202 Snowfall needed to refresh the surface albedo (`col_albedo_refresh_mm`), region runs only (2026-12-06)
Context: in the column model any snowfall reset the age of the surface to fresh (albedo 0.88). Reanalysis and
forecast weather drizzle often, so sunny slopes in the region runs stayed bright and melted out 18-21 days after
Sentinel-2 showed them bare (192 spots below 2200 m, springs 2017-2023; check only, ADR-122).
Decision: new gene `col_albedo_refresh_mm` (snowfall in mm water, summed within a storm, that refreshes the surface;
default 0 = the old behaviour, so the site's main model and every stored genome are unchanged). The region runs use
5 mm: melt-out error 21 -> 14 days, the sunny/shady difference 4 -> ~12 days (satellite 9); Parks field pits
unchanged (plots 13.0 vs 13.8 cm depth error, away 25.8 vs 25.1 cm). Not tried on the main model at the plots; that
needs the random-winter promotion check (ADR-166).

## ADR-203 Instability (punstable) and a heat map on the regional map (owner, 2026-12-06)
**Context.** Owner (2026-12-06 11:12 UTC): "for the regional map ... also use punstable instability. And then create a
heat map around that." punstable (ADR-192) needs the column's live state, so it must be computed in the region runs.
**Decision.** The region runs store each saved profile's layers as [thickness, grain, punstable] (and optionally
`pmax`); the map build keeps the largest value when merging like layers, works out each profile's most unstable layer
below the top 2 cm, and writes `instability_<setting>.json.gz` (weekly from 1 November, whole percent) for the
map. The page offers "Instability" as a colour-by choice with a week slider (single winter or average of winters),
instability bars beside each profile with the 0.77 "likely unstable" line from Mayer and others (2022), and a heat
map toggle for any colour-by choice: Gaussian smoothing (7 km) of the shown spots' values, faded where no spot is
near. All labelled not yet checked: the forest was built in Switzerland, never tested on these slopes, and the
model's facets are too many. Research page only.
**This winter (added 2026-12-06).** When the daily run's files `research-data/region/live/{index.json,
spots.json.gz}` (ADR-201 on the region work's branch; git-ignored) are on the site, the Winter choice offers "This
winter" first: the named places and the five snow stations coloured by snow depth, change from now, instability,
facet share or crusts, at now or each forecast step (a time slider), with the rose built from the named places and,
in place of the zone table, the daily run's model-against-sensor table for the stations. A spot shows its depth this
season with the forecast dashed, the station sensor where there is one, the usual range from its past winters, the
weekly, current and forecast profiles, and a forecast table. Not yet checked; the page reads the files as written and
falls back to past winters when they are missing. (ADR numbers 201 and 202 are the region work's daily run and
albedo refresh.)
**Melt-fix default (added 2026-12-06).** The region work's preferred setting is now `combined_v2` (combined plus
ADR-202's 5 mm albedo refresh); its runs with instability (claude/region-columns-results fc7c05d, code e301ec0) are
the map's default, with the plain combined runs kept as a comparison. Steep slopes, all training winters: melt-out
north day 156 / south day 142 (combined 165 / 154), so the sunny-shady gap widens from about 11 to 14 days.

## ADR-205 RDPS for the daily regional spot runs (owner, 2026-12-06)
**Context.** Owner (2026-12-06 13:00 UTC): "Use rdps" for the daily run at the named regional spots (ADR-201), which
used GFS 0.25 deg. RDPS (ECCC, 10 km, 84 h) is a README §6 source (MSC Datamart); the Datamart keeps about 7 weeks,
so runs must be extracted while published, and the oldest kept run this season was 16 October.
**Decision.** `ops.rdps` extracts RDPS at the spots in the HRDPS way (`ops.hrdps`, now taking the file-name pattern,
fields and leads as arguments): leads 0-24 h every 3 h for each 00 UTC run, the newest three to the forecast length,
into `rdps_dir` (data/interim, not archived; provenance URL + sha256 per file). The daily fetch adds step
`region:rdps`. The spot run takes RDPS's day-1 composite wherever it has the hour and GFS (ADR-201) before the oldest
RDPS run and for any missing day; the forecast comes from the newest RDPS run when it is at least as new as GFS.
Snowfall factor per source: station boost x `rdps_ratio` (ERA5/RDPS), else as ADR-201. Interim `rdps_ratio` =
ERA5/GFS x GFS/RDPS day-1 at the same spot, 17 Oct - 5 Dec 2026 (forecast against forecast, no observations; RDPS
gave 1.47x GFS at Bow, 1.02x Simpson, 1.33x Sunshine): Bow 0.65, Simpson 0.75, Sunshine 0.65. To be replaced by
RDPS/GEM against ERA5 on training winters (Open-Meteo historical forecasts, README §6) when reachable. Nothing is
tuned against 2026-27 observations; the station depth check stays a display only.
**Consequences.** Per spot the output adds `weather_hours` (RDPS/GFS hours), `forecast_source` and
`boost_by_source`; format unchanged otherwise. About 80 RDPS files a day (~80 MB) plus 225 for the forecast runs.

## ADR-206 Persistent-slab signal on the regional map, experimental (owner, 2026-12-06)
**Context.** The region's instability number (punstable, ADR-192/203) did not follow Avalanche Canada's
persistent / deep persistent slab days at treeline and alpine (archived bulletins 2014-15..2021-22, band x aspect:
AUC 0.52). Owner approved work on it (2026-12-06 14:33 UTC) and, after the checks below, chose "Add it, labelled
experimental" (14:48 UTC).
**Decision.** `web.ps_signal`: buried facets / depth hoar / surface hoar 15-150 cm down (cm), the slab above the
shallowest, and the longest dry spell (>= 10 days) of the last 75 days with >= 40 cm of snow onto it since, each a
z-score against the combined_v2 region runs (treeline and alpine, Dec-Apr weekly profiles, 2014-15..2021-22), summed
and shown as a 0-100 rank. Treeline and alpine spots only (2200 m and up). The map build writes
`ps_signal_<setting>.json.gz` (instability file layout) for the settings with instability; the page offers it as a
weekly colour-by and heat map, and the daily spot run (ADR-201) stores it at the nowcast and forecast profiles.
**Checks.** Bulletins, leave-one-winter-out with the terms and dry-spell setting chosen without the test winter:
0.64 (alpine 0.65, treeline 0.63; 7 of 8 winters above 0.5). Parks field pits at 2200 m and up with stability tests
(83; easy result on facets, depth hoar or surface hoar): 0.52 (instability number 0.41). The bulletin gain is not
confirmed by pits, so the page labels it experimental. No locked or blind winter used. Not a model change.

## ADR-208 Regional set-up: the one check on the locked winters (owner, 2026-12-07)
**Context.** Owner approved (2026-12-05 "Ok, let's do all this"; 2026-12-07 "Yes, move ahead") one check of the
regional set-up (ADR-197/201/202/206: nearest-station snowfall boost + 0.14 per 100 m above the station, slower
faceting on open slopes, 5 mm albedo refresh) on the locked winters 2023-24..2025-26, after which "not yet checked"
could go. Run once (scripts/region_terrain/locked_check.py, ~30 min cloud); nothing was tuned on it.
**Results.** 83 Parks field pits (48 away from the plots): depth error away 37 cm (one shared ERA5 boost 52, nearest
station only 44), facet-share error 0.29 (0.48 / 0.46); combined_v2 better than shared at 39 of 48 away pits; plots
16 cm (nearest 13, shared 23). Away depth still 28 cm too shallow. Snow stations (flat spots): 5 Parks stations
(boosts fitted on training winters) 12 cm (shared 20); 4 Avalanche Canada stations never used for fitting 28 cm
(shared 38, nearest only 25; the height term overshoots at Big Bend and Coleman); Boulder Creek (stuck sensor) and
East End of Rundle (sensor near bare, model 75-100 cm) left out. Melt-out vs Sentinel-2 at columns below 2200 m,
springs 2024-2025 (256): combined_v2 17 days off, 3 days early on average; combined 22 days, 20 days late.
Persistent-slab signal vs high-pit stability tests (34): 0.35, instability 0.49, i.e. no skill.
**Decision.** The map's label changes from "Not yet checked" to "Checked once on held-back winters" for snow depth,
facets and melt-out; instability and the persistent-slab signal stay experimental/unchecked, alpine stays "less
certain", this winter's forecast run stays unchecked. The locked winters are now used; no further regional rule may
be judged on them. No Banff-Yoho-Kootenay bulletins exist in Avalanche Canada's archive after 2022-23.

## ADR-209 Regional snowfall raised at spots wetter than their station (CaSR wetness, owner go 2026-12-07)
**Context.** The one locked-winter check (ADR-208) left regional depth away from the plots ~28 cm too shallow and an
overshoot north of Bow Summit (Big Bend, Coleman). The locked winters are spent, so this was worked on training
winters only (owner "yes, work on that", 2026-12-07).
**Diagnosis.** Training-winter Parks pits away from the plots (78, 2015-16..2022-23): short by 19 cm below 2250 m,
unbiased above; the short ones sit in places wetter than their nearest station (Takakkaw/Mt Field/Emerald, Crowfoot
and Dolomite). Ten GHCN-Daily snow-depth sites in the box (1997-2022, never used for fitting; Emerald Lake's record
is empty and was dropped) agree: Mistaya Lodge (11 km W of Bow Summit) 33 cm short with Bow's boost.
**Rule (`combined_v3`).** Station boost x wetness + 0.14 per 100 m above the station, where wetness = (CaSR v3.2 /
ERA5 Oct-Mar precipitation 2012-23 at the spot) / (same at the station), only when > 1 (never lowered) and at most
1.5 (the largest ratio among the test pits). CaSR is README §6. Letting CaSR also lower snowfall helped valleys but
made Parker Ridge 3x worse (129 study-plot pits 2001-02..2022-23: 12 -> 36 cm; GHCN Parker Ridge 7 -> 34 cm), so
it is one-sided. The exponent (1.0) was the pick in every leave-one-winter-out fold.
**Results (training winters, held out by winter).** Away pits depth error 25.6 -> 20.4 cm (better in 6 of 7
winters), bias -12.9 -> -4.6 cm, facet error 0.27 -> 0.26; plots 12.8 cm unchanged; Parker pits unchanged; Parks
stations treated as unknown one at a time 38 -> 36 cm; GHCN Mistaya 33 -> ~10 cm, others unchanged; Sentinel-2
melt-out at the 39 changed slopes below 2200 m, springs 2017-23: 13.4 -> 12.0 days, early bias ~6 days -> ~0.
Not fixed: the Big Bend/Coleman overshoot (training-winter evidence at Parker says the station boost fits there);
valley floors below ~1700 m stay too deep (Banff, Lake Louise, Field), outside the map's spots.
**Decision.** Map default and daily spot runs use `combined_v3` (spot files carry `wetness`; region_live.spot_boost
multiplies the station boost). The map replaces the superseded `combined` setting with it (data size unchanged).
Not checked on the locked winters; the page says so.

## ADR-210 Less snowfall on regional valley floors near a station (owner go 2026-12-07)
**Context.** After ADR-209 the map was still far too deep on valley floors (GHCN-Daily snow depth, training winters:
Banff CS +40 cm, Lake Louise +44, Yoho Park/Field +35, Castle Mountain +15): the station boosts are fitted at
1930-2210 m and were carried unchanged to spots 400-800 m lower. Owner: "yes, work on that" (2026-12-07).
**Rule (`combined_v4`).** combined_v3 minus 0.20 of boost per 100 m below 1800 m, only within 40 km of the spot's
station, boost at least 0.3. (Taking off per 100 m below the *station* instead hurt the away pits in Yoho side
valleys: 20.4 -> 24-35 cm.) (0.20, 1800 m) picked leave-one-site-out on the four parks valley records from a grid of
0-0.3 x 1700/1800/1900 m with the away-pit error kept within 2%: held-out 34.9 -> 13.4 cm. Bobbie Burns (Purcells,
64 km from a station, outside the parks) gets worse with any cut (15 -> 68 cm), hence the 40 km limit.
**Results (real runs, training winters).** GHCN: Banff 40 -> 6, Castle 19 -> 13, Lake Louise 44 -> 11, Field 35 -> 11
cm; mountain sites unchanged. Field pits away 20.4 -> 20.7, plots 12.8 same. Sentinel-2 melt-out at the 46 changed
grid columns (none of the 150 named spots are below 1800 m), springs 2017-23: 13.7 -> 12.2 days, late bias 8 -> 3.
**Decision.** Map default `combined_v4` (replaces `combined_v3` on the map; `combined_v2`, the locked-checked setting,
stays). Daily spot runs carry the same rule (config/region_live.yaml `valley`), which changes no current spot.
Not checked on the locked winters.


## ADR-214 Facet runs drawn as several layers (lab genes, off by default; 2026-12-08)
**Context.** Pits draw more back-to-back facet layers than the model (2.5 vs 2.1 touching facet pairs per pit), so
long model facet layers miss pit layers. **Genes** (reported profile only): `col_facet_max_m` (a facet or depth hoar
layer stops growing at this thickness; 0 = off) and `col_facet_merge_tol` (facet elements merge only within this hand
hardness step; below 0 = the usual tolerance). **Result** (push-to-70 study): split at 20 cm, open Banff +0.13 / +0.04,
Parker +1.02 / +0.95, all three random draws picked it; locked mixed (about zero). Kept as genes for retraining.

## ADR-216 New-snow fragments turn to facets sooner (lab genes, off by default; 2026-12-08)
**Context.** Model fragments (DF) older than about two weeks are mostly facets in the pits. **Genes:**
`col_df_facet_frac` (PP/DF become facets at this share of the usual faceting progress), `col_young_facet_prob`
(facet layers mostly made of such young facets get their weak-layer presence times this, after the hardness fix),
`col_df_max_days` / `col_df_old_fac` (age limit), and `col_slow_facet_where: lower_or_new`. **Result:** 0.8 / 0.85
helped weather-only on locked winters (Banff +0.76, Parker +1.22) but slipped about 0.3 from a pit; not adopted alone.
## ADR-217 Main model learns the fragments rule and the 20 cm facet split (owner go 2026-12-09)
**Context.** Two near-misses of 8 December: new-snow fragments turning to facets sooner, with young facets less sure
as weak layers (ADR-216 genes `col_df_facet_frac`, `col_young_facet_prob`, `col_df_max_days`, `col_df_old_fac`;
helped weather-only on locked winters, slipped about 0.3 from a pit), and long facet runs drawn as several layers
(ADR-214 genes `col_facet_max_m`, `col_facet_merge_tol`; clear at Parker on open winters, locked about zero). Owner
(2026-12-09): run a cloud retrain that learns both together with the other settings.
**Training.** Start = site main model (2d8cea6ce4) + df_facet_frac 0.8, young_prob 0.85, facet_max_m 0.2; 23 genes
free (the all-rules list plus those three), forecast_h72, Banff + Parker pits, pits hidden, 10 x 12, 3 survivors,
seed 101, cloud (4 h 53 min). Winner `ce78241e6f`: df_facet_frac 0.886, young_prob 0.829, facet_max_m 0.20; training
composite 0.6414 -> 0.6426. Seeds 102/103 stopped on the owner's choice.
**Results (change vs the main model, open winters; random-winter draws 7087, 2142, 7925 fixed before scoring).**
Banff weather-only +0.07, from a pit +0.08; Parker +1.11 (13 of 17 winters), +1.67 (14 of 17). All three draws picked
it (+0.62 to +0.78 on the rest; held-out 10 of 12 comparisons positive). Locked winters, looked at once: Banff
+0.39 (3/3), +0.64 (2/3); Parker +0.79 (2/2), 0.00. Hardness fix refitted on the new genome (in-sample hardness error
pits 0.700 -> 0.433, hidden 0.790 -> 0.459); with it a further +0.03 everywhere. Reduced random-winter promotion check
(ADR-166, draw 4054: 2006-07, 2016-17, 2019-20, 5 x 6, pits hidden): PASS, pooled 0.638 vs SNOWPACK 0.431, 3 wins of 3.
Caveat: on those three winters' 65 Banff 72 h cases the retrained-without-them winners scored 1.1 below the main
model (which had trained on them) and the new genome itself 0.9 below; Banff's gain is small, Parker's is clear.
**Site.** `config/site_main_model.json` gains the three genes; `config/hardness_fix.json` refitted. The site's run
code needs no change: the young-facet step only lowers weak-layer presence, which the site's layers do not carry.
**Decision.** Adopted as the main model on the owner's "merge"; standard SNOWPACK and the previous genome stay one
file away (git history).

## ADR-218 Blind test scores each frozen entry with the hardness fix it was frozen with (2026-12-09)
**Context.** The 2026-27 main-model entry (frozen 2026-12-03, ADR-086/090) switches on the learned hardness fix
(ADR-177), which is data the code reads from `config/hardness_fix.json`. That file was refit twice after the freeze
(2026-12-05, PR #197 on 2026-12-09), and the blind scoring read whatever file was current. On the first 2026-27 pit
(Bow Summit, 2026-12-09) the frozen entry scores 62.8 with the fit saved at the freeze (identical to the file at
the freeze commit 90d6d87) and 63.5 with today's: the test would score something that was never frozen.
**Decision.** `ops.blind_test.frozen_fix`: an entry whose genome has `proc_sw_hardfix: on` is scored with
`config/blind_test_hardfix/<season>/<agent_id>.json` (set through `SNOWAGENT_HARDFIX`, whose hash already joins the
prediction cache key), in its own run apart from the other entries and standard SNOWPACK; scoring stops with an
error rather than fall back to the current file when that file is missing. The 2026-12-03 entry's file is added.
A later freeze of a model using the fix must commit its fit file there before that winter's pits are scored.

## ADR-220 Lighter cold new snow at this winter's regional spots (2026-12-10)
**Context.** This winter the regional spots run short of snow after storms. On 8-9 Dec the station sensors rose
13-17 cm from 4-6 mm of RDPS water (about 30-40 kg m-3), while the main model's line makes new snow at
80 + 4 (T + 10) + 4 x wind (about 100-130 kg m-3 at -7 degC in model wind). Refitting the RDPS snowfall cut did not
help (see changelog 2026-12-10).
**Test** (`scripts/region_terrain/density_test.py`; training winters with station sensors 2015-16..2017-18,
2021-22, 2022-23; station boosts refitted per setting, each winter judged with its other winters' fit; no locked
or blind data). Settings: the main model's line, no wind term, temperature 8 / wind 2, and Hedstrom and Pomeroy
(1998, `proc_sw_newsnow: hedstrom`, ADR-153). Hedstrom: station depth Dec-Mar 14.7 -> 13.9 cm (16 of 25
station-winters better, 4 worse); Parks pits away depth 20.7 -> 20.3 cm, grain agreement 50.1 -> 51.2%, false
facets in the top 60 cm 3.6 -> 2.5%; plots depth 12.8 -> 11.9 cm, grain 58.7 -> 58.3%. The other two settings lose.
As a check only, this winter's station check spots: 1-9 Dec error 7.3 -> 6.3 cm (still short after 8-9 Dec).
**Decision.** `config/region_live.yaml` genes add `proc_sw_newsnow: hedstrom` for the daily spots. The main model, the
blind test and the past-winter map columns are unchanged (the columns would need a full rerun).

## ADR-221 Regional spots take this winter's snowfall from HRDPS 2.5 km (owner go 2026-12-10)
**Context.** This winter the regional spots run short of snow after storms. The station check spots (ADR-201) were
6-23 cm under the depth sensors on 9 Dec. Refitting the RDPS factor, station anchors (whole-winter and storm by
storm), a steeper height term and new-snow settling all failed to close it (ADR-220, changelog 2026-12-10). In the
8-9 Dec storm HRDPS day-1 precipitation at the stations was 1.5-2.5x RDPS's at four of five stations
(Stanley 7.9 vs 4.7 mm, Bosworth 15.4 vs 6.5, Sunshine 10.9 vs 4.3, Simpson 10.9 vs 8.4; Bow 12.5 vs 16.9).
**Test.** The five check spots were rerun from 15 Sep with HRDPS day-1 (00 UTC runs from 20 Oct, leads 0-24 h every
3 h, MSC Datamart) at 13 factors, and RDPS the same way, with today's settings (ADR-220 on). The factor was fitted per
station on 21 Oct-4 Dec and the depth error scored on 5-9 Dec: HRDPS 4.5 cm, RDPS refitted 9.4 cm, RDPS as configured
7.1 cm. Fitted on all of 21 Oct-9 Dec: error 2.1 vs 3.1 cm, and 1-9 Dec 2.8 vs 6.4 cm. On 9 Dec the depths were
42/46, 32/43, 48/53, 56/58 and 56/57 cm (model/sensor). No archive covers HRDPS before March 2023 (locked winters),
so this cannot be checked on training-winter pits; the 12-09 Bow treeline pit is a check only, never a fit.
**Decision.** `region_live` gets a `region:hrdps` fetch step (data/interim/forecasts/region/hrdps, not archived; same
files as RDPS, ~3.3 MB per field and lead) and uses HRDPS day-1 where it has the hour, then RDPS, then GFS.
`hrdps_ratio` holds each station's factor fitted on 21 Oct-9 Dec. The forecast ahead stays RDPS. Regional spots only:
the main model, the site plots and the blind test are unchanged. Refit the factors once more snow has fallen.

## ADR-222 The main model gets its own 72 h forecasts, on HRDPS 2.5 km then GFS (owner go 2026-12-11)
**Context.** The site's 72 h forecasts were standard SNOWPACK only (HRDPS for 48 h then GFS since ADR-116); the main
model (ADR-137) showed measured-weather profiles alone. Owner 2026-12-11: feed the main model's plot forecasts with
the 2.5 km HRDPS and check them against this winter's sensors; then, on the card "Add a 3-day main-model forecast to
the site, using the 2.5 km forecast?", "Yes, build it".
**Test** (`scripts/main_forecast_test.py`; this winter only, as the HRDPS archive starts 2026-09-28; 207 issues
15 Oct-7 Dec at all four plots; the season on measured weather to the issue hour, then 72 h on forecast weather only;
depth change against the plot's sensor). Depth-change error 24 h GFS 1.53 / HRDPS 1.40 / station weather with the
sensor hidden 1.18 cm; 48 and 72 h tie (2.22/2.22, 2.88/2.91). Storms (sensor rise of 5 cm or more): 24 h, 21 storms,
184 cm measured, GFS 64, HRDPS 91, station weather 134 cm; storm error 5.7 / 4.6 / 2.7 cm. Gains at Parker Ridge and
Goat's Eye, Simpson level. Top-40 cm grain agreement with the later nowcast level (0.80/0.81 at 24 h). A forecast
precipitation factor (0.8-2.0, pooled or per plot, fitted on issues before 15 or 25 Nov) never beat raw HRDPS on later
issues: not adopted.
**Decision.** In the live season `build_main` also writes `web/data/<plot>/<season>_main_forecasts.json` (sites.json
key `main_forecasts`, a deploy data key): for every 00 UTC issue with a forecast run, the season run on measured
weather to the issue hour (restarting from pits dug before it) then 72 h on the site's `forecast_source` (HRDPS 48 h
+ GFS) with raw precipitation and no sensor, profiles every 6 h, the forecast weather, forcing hash and the model's
genome hash and code version. Issues made by the same genome, code and forecast source are reused; any change
recomputes them all (about 1 min a plot), so these forecasts are labelled as recomputed, not as issued. The page
lists them under the main model as three lead choices; SNOWPACK's new-snow check and forecast scores do not apply.
The blind test and the lab are unchanged.

## ADR-223 Daily check of the main model's 3-day forecasts against the station sensors (owner go 2026-12-12)
**Context.** ADR-222 put the main model's 72 h forecasts on the site. They are recomputed whenever the genome, code
or forecast source changes, so the site only shows the latest version of each one, and nothing scored them once the
ADR-222 test ended. Owner 2026-12-12: yes to a daily check of these forecasts against the station sensors.
**Decision.** `update build` gets a step `main_forecast_check` after the main model (`ops/forecast_check.py`):
1. Each issue in `<season>_main_forecasts.json` not seen before is appended to
   `archive/main_forecast_check/<season>/issued/<plot>.jsonl` (model depth at the issue from the nowcast and every
   6 h after, hourly forecast temperature and precipitation, genome hash, code version, forecast source and weather
   used). A line is never rewritten, so a later recompute does not change what is scored. An issue first seen more
   than a day after its issue time (the season's backlog on the first run, a gap filled later) is marked
   `computed_after_issue` and reported apart as "recomputed".
2. Every kept issue whose hours have passed is scored per forecast day: depth change from the issue to +24/+48/+72 h
   against the plot's `hs_check` sensor (median of the QC-ok readings within 2 h), with "no change" (persistence)
   as the reference; that day's new snow on days the sensor rose 5 cm or more ("snow days", caught when the forecast
   gave at least half) and false 5 cm+ snowfalls on days it rose under 1 cm; that day's air temperature against the
   plot's first `ta` station with readings, moved to the plot elevation at 6.5 K/km (scored with 18 or more of the
   24 hours). Depth is not scored while both sensor and model show under 2 cm.
3. `scores.jsonl`, `summary.json` and a plain-words `report.md` are rewritten from the kept issues at each build;
   the build result carries a one-line `summary_line` for the daily report. A plot that fails is an info warning.
**Not done.** Nothing is tuned on these scores (2026-27 is the blind-test winter) and nothing goes on the site.
Precipitation against the gauge and grain structure are not scored (the pits do that, in the blind test).
**Backlog check, 12 Dec** (87 issues a plot from 16 Sep, rebuilt in the cloud, all "recomputed"): day 1 depth
change error 1.7 cm vs 2.0 for no change, day 3 3.3 vs 3.7; snow days 26 (233 cm on the sensors), day 1 forecast 115
cm, 10 of 26 caught; 3 false snowfalls in 172 dry days; temperature 2.6 deg C off on day 1, 2.2 too cold.

## ADR-224 Early-season focus in survivor selection (owner go 2026-12-12)
**Context.** Both of this winter's first pits (Bow Summit 9 Dec, Goat's Eye 11 Dec; blind test, never trained on)
show the main model drawing crusts and one-finger snow at the base where the pits have soft depth hoar. Retests of
the basal merge rule (2026-12-10) and slower depth hoar (ADR-212) tied. Owner 2026-12-12, "Yes" to: retrain the main
model on the Mac with extra weight on early-season pits (November and December, past winters only), three seeds.
**Decision.** `lab train --early-focus W` (0 to 3, default 0 = off): in survivor selection, a case whose pit was dug
in November or December weighs `1 + W` in the mean case composite (the ADR-135 focus machinery, with `focus` adding
its own terms if both are set; no crust term from `--early-focus` alone). The composite, the reports and the locked
winters are scored as before; the run's plan keeps `early_focus`, so a resume selects the same way. The 2026-27 pits
are not lab cases and the three locked winters stay out, as in every run. The start genome is committed as
`config/lab_starts/site-main-ce78241e6f.json` (the genes of `config/site_main_model.json` at 9 Dec) so a Mac queue
entry can name it. A winner is judged against the main model itself on random open winters plus a November-December
slice; nothing reaches the site without the owner's merge.

## ADR-227 Fixes from the outside audit: name filter, private ids, full CI tests, main-model bar, auto-stop off (owner go 2026-12-13)
**Context.** An outside AI audited the project from the audit pack of 2026-12-13 (`lab/analysis/audit-guide-2026-12-13.md`
in the project files). The owner chose to act on its privacy, test, and evaluation points first ("Looks good, keep
the drive folder with this years pits public, the rest can be private").
**Decision.**
1. `obs/redact.py`: an observer value is kept only when every word is an agency or unit word ("Banff Visitor Safety",
   "Snow Safety") or the value is blank. Before, any unit word anywhere kept the whole value, so "Jane Doe, Banff
   Visitor Safety" kept the name. Committed transcriptions were already clean under the new rule.
2. The Netlify site and form ids leave the public docs (environment `NETLIFY_SITE_ID` / `NETLIFY_FORM_ID`, or the
   private notes in the project files). The Drive pit folder id stays public by the owner's choice.
3. CI installs `.[dev,lab]`, so the 47 lab test files that skipped without `pyarrow` run; `-rs` lists any skip, and
   `node --check` parses every `web/*.js`. The unit job may take 45 min (about 25 min of tests with the lab extra).
4. `lab check-loso --main-model <genome file>` also scores that genome (normally `config/site_main_model.json`) on
   every fold: `vs_main` per fold and winter, `pooled_vs_main`, `beats_main`. The main model trained on the held-out
   winters, so the comparison is tilted in its favour (`main_in_sample`); PASS still follows ADR-068 against SNOWPACK.
5. `STOP_WHEN_FLAT` (ADR-094) defaults to 0: the auto-stop watched the locked winters, which let them steer when a
   run ended. Recent runs set 0 by hand; a run can still ask for it.
**Reporting.** After more than 20 one-time looks, the three locked winters are reported as a second practice check
(a validation set), not as a clean test. Clean evidence is the blind 2026-27 pits and sites never trained on.

## ADR-228 Hardness-fix guard and situational depth ranges: tested, not adopted (outside audit, owner go 2026-12-13)
**Context.** The outside audit (ADR-227) said the learned hardness fix (ADR-177) flattens the contrast between a
crust and the soft weak layer below it, and that the p10-p90 depth range should depend on the situation.
**Hardness guard.** Gene `proc_hardfix_guard` (process family, fixed, default `off`, so today's genome hash is
unchanged): `crust` never makes a crust or ice layer softer than the model drew it; `contrast` also never makes
facets, depth hoar or surface hoar harder than the model drew them or 4F. Main model ce78241e6f, all open winters,
weather-only / with pit: `crust` Banff -0.07 / -0.05, Parker -0.02 / -0.02; `contrast` Banff -0.36 / -0.21, Parker
-0.36 / -0.27 (hardness agreement with the pits falls, e.g. Banff weather-only 0.727 -> 0.718 / 0.681). All three
random-winter draws (6203, 3871, 9542) pick the main model. The pits themselves show the smaller contrast, so the
guard is not adopted; the gene stays for a later look at forecaster display only.
**Depth ranges.** Offline on the main model's stored forecasts: half-width max(a x p50, b) + c x sqrt(lead days)
per mode and weather source, grid-fitted on open winters. Open winters in-sample +0.01 to +0.14; held-out draws
(4471, 8023, 1359) with pit +0.02 to +0.48, weather-only -0.62 to +0.01, and the fitted ranges cover the pit only
48-67% of the time. Not adopted: the depth part of the score is lost to off-centre depths, not to the range rule.
Reports: `lab/analysis/audit-response-2026-12-13/` in the project files.

## ADR-232 Site fixes from the outside audit (R3, R4, R16; owner 2026-12-14)
**Context.** Outside audit (2026-12-13), plan step 5, picked by the owner on 2026-12-14.
**Decisions.**
1. *Go to observation (R3).* Scores are stored at the simulated time each pit was scored against: for the main model
   the last 6-hourly output before the pit (later outputs are already restarted from it), for SNOWPACK the pit's
   `nowcast`/`nowcast_free`/`nowcast_precip` times. "Go to observation", the pit menu, the timeline click and a
   season's first view now go to that time for the chosen weather input (`scoredTime` in web/app.js; forecasts keep
   the pit's own time). Before, the page snapped to the output nearest the pit, so for the main model it often showed
   the after-pit profile and no scores. A plot or season that fails to load no longer changes anything on the page:
   the plot and season menus go back to what is shown and the status line says so (before, the new plot's name could
   sit over the old plot's profile).
2. *Weak layer tracker (R4).* `snowagent.web.weak_layers.build_files` (moved from scripts/build_weak_layers.py, which
   still calls it) runs in the daily update after `sites.json` is written (step `weak_layers`), rebuilding every
   season with a main-model file into `web/research-data/weak_layers/`. Without `sites.json` it writes nothing.
   Page text: Parker Ridge is no longer described as never trained on (its snowfall gene ADR-172/178, sensor scale
   ADR-181 and the ADR-217 retrain use its pits); the main-model summary gives the measured Banff locked-winter lead
   (64.5 vs 56.1, 13 Dec), says SNOWPACK leads at Parker on those winters and that the locked winters are no longer a
   clean test; research-notes dates brought to 13 Dec.
3. *Provenance and files (R16).* `config/site_main_model_previous.json` now holds the genome ADR-217 replaced
   (2d8cea6ce4); the 30 Nov one (1cde34ca4b, before weather-only training) is kept as
   `config/site_main_model_with_pits_2026-11-30.json`. The regional map index gets `run_id`, `engine` and `model`
   (name, genome hash, code version of the model config given to the build); the committed index was given these
   from its recorded model-config sha256 (code version unknown, marked). The daily regional spots' index gets
   `run_id`, `config_sha256`, `forcing_hash` (the forecast run files on disk) and `engine`. README status banner
   updated.
**Not changed.** No model, score or data contract changes.

## ADR-237 Published similarity beside our score in checks (owner 2026-12-16)
**Context.** The 13 Dec study (`lab/analysis/scoring-standards-2026-12-13/` in the project files) scored the main
model on the published profile similarity (Herla et al. 2021, ADR-029) and found our score's lead over SNOWPACK much
larger than the published measure's. It suggested showing the published measure beside ours in checks, as a second
look, without using it to pick. The owner chose this on 2026-12-16.
**Decision.** Every promotion check and winter-by-winter test (`check_loso`) aligns each held-out (case, genome)
forecast from the evaluation cache with its withheld pit through `r/dtw_similarity.R` (package defaults, as ADR-029)
and stores `published_sim` (0-1) on the held-out rows. `result.json` gets `published`: per role the mean (x100) and
cases, and evolved minus SNOWPACK / main model / untrained start with a 90% range from resampling cases. The CLI prints
one line under the rule. Conversion as in the 13 Dec study (`snowagent.lab.training.published`): pit layers without a
grain type dropped, forecast layers under 0.5 presence dropped, grain types reduced to the main class with MFcr kept.
**Not changed.** The pass/fail rule, picking, training, cache keys and plan hashes. Where R or
sarp.snowprofile.alignment is missing, or `SNOWAGENT_PUBLISHED=off`, the check runs as before and reports why the
published line is absent. On the Mac this needs R with `sarp.snowprofile` 1.4.1 and `sarp.snowprofile.alignment`
2.0.2 (CRAN archive); a 945-case check adds about a minute or two of R time per fold.

## ADR-239 Parker SNOWPACK switch, off by default, judged once on 2026-27 Parker spring pits (owner 2026-12-17)
**Context.** On the held-out (locked) Parker Ridge winters with pits, the best standard SNOWPACK (`snowpack-era5-fix`)
beats the main model by about 7 on the published measure (58.7 against 51.7, 16 Dec) and the SNOWPACK-tuned agent
Adriana Kensington by about 7 too (59.0, 17 Dec), mostly from six March-April 2024 pits. The idea of handing Parker
runs to SNOWPACK therefore came from a locked look and can't be judged on those winters, and the 14 Dec blend study
found every always-SNOWPACK rule loses on the open winters. The owner picked (card, 2026-12-17) building the switch,
off, and testing it only on 2026-27 Parker spring pits, check only.
**Decision.** `config/parker_snowpack_switch.json`: `enabled: false`; at `PARK`, a run that starts from a pit (visible
pits, pits not hidden) valid 1 March to 30 June (`spring_only`, so what is applied is what is tested) would use `use`
(best standard SNOWPACK) instead of the main model. Both alternatives are pinned
by genome fingerprint (best SNOWPACK `1fdd0e82`, Adriana `754f6808`); a changed genome is refused.
`snowagent.lab.services.parker_switch.model_for` is the decision. `snowagent lab parker-switch-check` runs the check:
the area lab's cases of the 2026-27 Parker pits dug 1 March to 30 June (season added to `config/lab_jasper.yaml`'s
seasons for that run only), with pits visible, main model (from `config/site_main_model.json` at check time) against
both alternatives, our score and the published measure (ADR-237). The rule, fixed now before any of those pits exist:
an alternative passes if there are at least 5 spring pits, it is ahead of the main model on our score and on the
published measure (mean over cases both have), and it wins at least half the cases on our score. If both pass, the
switch takes best standard SNOWPACK (the simpler, untuned one). 95% ranges (resampled by pit) are reported, not used.
Parker spring pits are few (1 to 5 a winter in the archive, 3 in 2023-24), so the check may not reach 5 pits;
then it reports "fail" for want of pits and the switch stays off (pooling with 2027-28 would be a new decision).
The check runs once, after 30 June 2027, and writes `archive/parker_switch/2026-2027/` (`result.json`, `report.md`,
`cases.csv`); it refuses a second run over a written result. `--rehearsal <winter>` tries the plumbing on an open past
winter (never a locked winter or 2026-27), writes under `data/lab_rehearsal/`, and decides nothing.
**Not changed.** Nothing is trained, tuned or picked on 2026-27 pits. The site's main-model step does not read the
switch (it runs the lab column model only); handing site runs at Parker to SNOWPACK is follow-up work only if the
check passes, with the owner's go. No genome family or data contract change: the lab scores the switch by running the
models side by side on the same cases, since the choice depends only on the plot and whether a pit is visible.

## ADR-242 Regional spots: HRDPS snowfall factor re-matched half-way to the station sensors every day (2026-12-19)
**Context.** The regional daily spots (ADR-201) take day-1 snowfall from HRDPS times a per-station factor
(`hrdps_ratio`, ADR-221) fitted once to the five Parks depth sensors, 21 Oct to 9 Dec. In the 11 and 18-19 Dec storms
the station check spots fell further behind (19 Dec: Bosworth 59 against 94 cm, Stanley 41 against 55, Simpson 70
against 81). Rerunning the check spots at a grid of factors showed every station wanted 15-60% more snowfall in
10-19 Dec than its fitted factor: the forecast's snowfall error drifts from storm to storm, and Bosworth's 0.55 came
from a few early storms. Storm-by-storm factors from the other stations did not carry over (season error 3.17 cm
own static against 3.21-3.41 cm with the neighbours' storm factors), as on old winters (2026-12-10).
**Decision.** `config/region_live.yaml` `hrdps_anchor`: every build reruns each station check spot at factors 0.4 to
2.0 (step 0.1), picks the one with the smallest mean depth difference from the station's sensor from 1 Nov to
yesterday (`fit`), and uses `0.5 x fit + 0.5 x 1.0` (half-way back to the old-winter station boost alone) for that
station's spots in that run (`ops.region_live.anchor_hrdps`). Fewer than 20 sensor days or no HRDPS on disk: the
configured `hrdps_ratio` stays as the fallback. The index records `hrdps_anchor` (fit, used, days, configured) and the
factors used; `config_sha256` stays the hash of the configuration file. About 85 extra check-spot runs a day (~1 min).
**Evidence.** This winter, walk-forward (fit through each day, judged on the next 7 days, station sensors only, no
pits): factor as configured 5.9 cm mean depth error (11.1 cm for fits from 9-18 Dec), full season refit 5.1 (7.5),
last-14-day refit 4.3 (6.3), half-way refit 4.2 (5.2); weights 0.25-0.75 all beat 0 and 1. Training winters
2015-16 to 2022-23 with ERA5 (`scripts/region_terrain/anchor_test.py`, variant `anchor_station_half`, against
`fixed_other`, the fair fixed boosts): Parks pits away from the plots -0.3 cm depth error (28 better, 20 worse), grain
agreement +1.2 points; plot pits -2.7 cm (56 better, 26 worse), grain +0.7 points; leave-one-station-out depth
35.1 -> 31.1 cm (16 of 25 station-winters better). The full refit was +1.1 cm worse on away pits.
**Not changed.** The main model, the study plots, the blind test and the past-winter map. No 2026-27 pit is read. The
fit uses this winter's station depth sensors, as ADR-221 did. The forecast hours (newest RDPS run x `rdps_ratio`) are
unchanged. The fit depends on the season's start: a check spot whose late-October snow is wrong (e.g. HRDPS archive
lost) fits a biased factor; fitting on depth change instead was better then but worse with a good start, so not used.

## ADR-243 Promotion checks: locked winters kept out of fold training, main model scored with the same rule, caveats stated; blind winter never trained on (2026-12-19)
**Context.** Audit of the model and training path (owner, 2026-12-19: "run a full audit and system check"). Three gaps
in the promotion check (`snowagent lab check-loso`, ADR-068/166/227), confirmed on the Mac's own check records:
1. Each fold re-trains on every season of its loso case set except the held-out ones. The CLI never passed
   `exclude_locked`, so all 46 recent checks read (27 Nov to 18 Dec, about 142 Mac hours) trained their folds on the locked winters
   2023-24 to 2025-26 (`seasons_trained` lists them in every fold), unlike the training runs being checked
   (`LOCKED_SEASONS = 3`). No fold winner was ever adopted, so the site model is not affected, but the check tested a
   different procedure from the one it was meant to test.
2. PASS compares the fold winner with plain SNOWPACK (ADR-068). Since ADR-137 the incumbent of CLAUDE.md principle 3
   is the main model. `--main-model` (ADR-227) was optional and none of the 46 checks used it, so all 46 passed (by
   about +0.2) without saying anything about beating the main model.
3. Checks of main-model retrains start from the main model, which trained on every open winter, and its learned
   hardness fix (ADR-177) was fitted on every open winter: the "held-out" winters were seen by both. Not stated in the
   result. Separately, the locked winters were the 3 newest seasons of the cases, so adding 2026-27 to the case sets
   would have made 2023-24 a training winter and the blind winter a locked one.
**Decision.** (a) `check-loso` keeps the locked test winters out of every fold's training by default, like the training
runs (`--include-locked` restores the old behaviour, needed to resume a check started before this ADR). (b)
`--main-model` defaults to `config/site_main_model.json` (`none` skips it) and the result adds `passed_vs_main`,
`vs_main_wins`, `vs_main_losses`: the ADR-068 rule against the main model, printed under the SNOWPACK result and marked
in-sample. PASS/FAIL itself still follows ADR-068. (c) The result lists `caveats`: hardness fix fitted on the held-out
winters (and how to refit it: `scripts/fit_hardness_fix.py fit --exclude-season`, `SNOWAGENT_HARDFIX`), start genomes
whose training history is not recorded, locked winters included, main model not scored. (d) `training.loop`
names the locked winters (`LOCKED_TEST_WINTERS`) and refuses a new run whose newest three would differ while all
three are present; `BLIND_FROM = "2026-2027"`: that winter and later are dropped from every training run and check
(owner 2026-12-11). Moving either is an owner decision.
**Not changed.** No model, genome, score, case or site output. Existing check results stay as recorded. A check
started before this ADR resumes with `--include-locked --main-model none` (its plan hash is unchanged that way).

## ADR-244 A training area's pits obey the run's held-out, excluded and blind winters (2026-12-19)
**Context.** Second pass of the owner's audit (2026-12-19). `prepare` built a `--train-area` run's area training list
(ADR-138, Parker Ridge) as every area case outside the run's locked winters. In a `check-loso` fold `locked_seasons`
is 0 and the held-out and locked winters reach the fold only as its case set's splits and `exclude_seasons`, which
were applied to the Banff cases alone. So folds of plans with a training area trained on the area's pits from the
held-out winter itself and from the locked winters 2023-25 (seen in the seed-116 and draw-7127 fold plans), and
nothing barred a 2026-27 area case once that season enters the area's case set (ADR-239 adds it to Jasper's). A fold's
`seasons_trained` listed only the Banff winters, so the records did not show it.
**Decision.** `prepare` drops the area cases of the blind winter and later (`BLIND_FROM`), of the run's
`exclude_seasons`, and of every winter of the run's case set with a case outside the selected splits (a fold's
held-out winters). The plan's `train_area` records them as `excluded_seasons`. Runs without a training area, and
the locked-winter handling of ordinary training runs, are unchanged. Tests added.
**Not changed.** No model, genome, case or site output. Past check verdicts of plans with a training area (seed 111
onward) were optimistic by an unknown amount and stay as recorded; a fold resumed from before this ADR fails with
"exists with another plan" and has to start again.

## ADR-245 `check-loso --hardfix FILE`: a queued check can use a hardness fix refitted without its held-out winters (2026-12-19)
**Context.** ADR-243 states the caveat that the hardness fix (ADR-177) was fitted on the held-out winters and names
the remedy: refit with `scripts/fit_hardness_fix.py fit --exclude-season` and set `SNOWAGENT_HARDFIX`. Mac queue
entries are argument lists and cannot set environment variables (ADR-148), so no queued check could use the remedy.
**Decision.** `check-loso` takes `--hardfix FILE`, which sets `SNOWAGENT_HARDFIX` for the whole check (its workers
inherit it). A missing file stops the check. The fit's hash is already in every cache key and the caveat reads the
fit's `excluded` list, so the result records which fit was used. A resume must give the same option.
**Not changed.** Default behaviour, models, scores and site output.

## ADR-251 Deep slab flags: the Conlan and Jamieson (2017) checklist read from the main model and plot weather (2026-12-20)
**Context.** Owner (2026-12-20): add a deep slab avalanche predictor from the paper on flags for deep slab release
("major step changes etc."), with an estimate of probability. The paper is Conlan and Jamieson (2017), *A decision
support tool for dry persistent deep slab avalanches for the transitional snow climate of western Canada*, Cold
Regions Science and Technology 144, 16-27 (background: their 2016 Journal of Glaciology pair and the 2014 ISSW
expert survey). It is a threshold sum: 11 yes/no questions, points 1-3 from the survey, sum 0-5 natural deep slab
avalanches unlikely, 6-7 possible, 8+ likely (on the authors' own 103 days: 16 of 18 avalanche days at 8+, false
alarm ratio 60%).
**Decision.** `snowagent.web.deep_slab` answers the questions it can and leaves the rest open: three snowpack
questions from the main model's published layers (persistent grain form buried 80 cm or more; one hand-hardness step
softer than the layer under it; a pencil-hard melt-freeze crust directly under it), six weather questions from the
plot's hourly forcing up to the profile hour (snowfall 15/38/68 cm in 24 h/3 d/7 d, the paper's station values, at
1 cm per mm with the model's rain/snow split; rain 13 mm; daily high up 8 C in 24 h or 13 C in 3 d reaching -2 C;
14 C fall within 12 h; first 24 h without a freeze; first sunny day after a storm). The field-test question and the
recent-avalanches question are `None` unless a person answers them. No layer or property is invented. Departures
from the paper, stated on the page: no grain size in the model, so its 2 mm / 4 mm limits are not applied; wind
loading is not counted; its SWarm solar warming regression is replaced by its alternative wording (first sun after a
storm), from the forcing's shortwave.
**Probability.** The paper gives bands, not a probability. `deep_slab_chance.json` holds the share of days, by sum,
on which Avalanche Canada's Banff-Yoho-Kootenay bulletin rated a deep persistent slab problem "likely" or higher
(2012-13 to 2021-22, the highest sum of the three Banff plots, pooled so it never falls as the sum rises). It is a
measured frequency against a regional bulletin, not against avalanches, and it is labelled so.
**Check (bulletins, one winter held out; no pits, no locked or 2026-27 data).** 1,737 Banff days. Sum never reached
8; 6-7 on 12 days. Bulletin "likely or higher" (10% of days): 2% at 0 points, 10% at 2, 21% at 4-5, 25% at 6-7. Rank
skill of the sum 0.65 against 0.61 for a fitted snow depth / new snow / temperature baseline (gain -0.05 to +0.12,
not shown to beat it); flags added to the baseline 0.70 (gain +0.04 to +0.14) with pit restarts, but 0.57 on
weather-only runs. Brier skill of the chance table +0.01. Problem merely listed: no skill (0.54). Parker Ridge
against Jasper: no skill. The "softer" question never fires (the model's facets and depth hoar are 1F or harder).
Loading is the one flag with clear signal (30% against 7%).
**Status.** Research preview only: `web/deep-slab.html`, `scripts/build_deep_slab.py`, `scripts/deep_slab/`. Not
linked from the site menu, not in the deploy list and not in the daily update until the owner decides. No model,
genome, score or site output changes.

## ADR-252 Deep slab flags: looser "softer" and depth rules do not hold up; the paper's rules stay (2026-12-20)
**Context.** ADR-251: the "softer than the layer under it" question never fires on the main model's layers, and the
authors suggest scaling the 80 cm depth to local snow depth. `scripts/deep_slab/refine.py` tried 54 versions on the
saved daily rows (no model runs): depth 80 or 60 cm, optionally capped at 50% or 60% of snow depth; the layer
compared with the layer under it, the layer above it or either; a step of 1, 2/3 or 1/3 of a hand hardness. Picked
on bulletin winters 2012-13 to 2016-17 (rank skill against "deep persistent slab likely or higher"), tested once on
2017-18 to 2021-22. No pits, no locked or 2026-27 data.
**Result.** Picked: 80 cm, the layer under it, a third of a step. First five winters 0.74 against 0.67 for the paper's
rule; the next five 0.59 against 0.62 (difference -0.05 to +0.03). It does not hold up. Depth scaling and
comparing with the slab above were worse already on the first five winters.
**Decision.** Defaults unchanged (80 cm, one full step, the layer under it). `weak_layers` and `snowpack_answers`
keep `softer` and `step` as study options. The test winters have now been used once for this question; a further
version needs a different check (for example real avalanche records) rather than a second look.
## ADR-246 Mac queue kind `hardness-fit`: a refit of the hardness fix without named winters, run on the Mac (2026-12-20)
**Context.** ADR-245 lets a queued check use a hardness fix refitted without its held-out winters, but the refit itself
(`scripts/fit_hardness_fix.py table`, then `fit --exclude-season`) could only be run by hand in Terminal. The owner chose
(dashboard, snowpack-104-p23, option B) to add a fit kind to the Mac queue, which changes the queue contract, so it is
recorded here. The draw of ADR-166 (seed 5296) needs it: its winters 2000-2001, 2003-2004 and 2013-2014 must be left out
of the fit before its check counts as clean.
**Decision.** A queue kind `hardness-fit` runs `snowagent lab hardness-fit --fit-id <id> [--exclude-season S]... --workers N`.
It builds the training table once (reused on a resume), fits without the named winters, and writes
`outputs/hardness_fit/<id>/hardness_fix.json` and `fit.json`, both published to `mac-results`. The queue passes `--fit-id`
and `--workers`, takes no `--config` (the fit reads none), and the fit's table is built from the repository's `data/lab` and
`data/lab_jasper` folders exactly as the script reads them. A check then names the file with `--hardfix` (ADR-245).
**Not changed.** The fit's features, trees, settings, the scoring, the site model and the default behaviour of every
command. The script stays the one place the fit is made.
**Consequence.** Queue entries of this kind must wait until the change is on `main` (the Mac runs the code on `main`);
an older runner rejects an unknown kind.

## ADR-240 Stuck gauge after a storm: rise from the run's low, pillow veto (2026-12-19, awaiting owner)
Context: the owner reported that the site's Bow Summit precipitation for the 18 Dec 2026 storm was wrong (about
30 cm of storm snow observed). The Bow Summit AB Env gauge has read 266.0-266.1 mm since 11 Dec 21 UTC, right after
the 8-11 Dec storm it caught normally (211 -> 266 mm). In the 18 Dec storm its own depth sensor rose 55 -> 69 cm and
the Bow Summit station sensor 58 -> 74 cm; Sunshine's gauge added about 15 mm. ADR-113 compares the run's last-24 h
depth median with its first-24 h median. The run began on a fresh pack that then settled 75 -> 55 cm, so start-to-end
showed a loss, the flat hours stayed `ok`, and the storm went in as 0 mm. The main model takes snowfall from the depth
sensor (ADR-102) until the last nowcast, so its storm layer (about 14 cm, 18 mm water) was not affected.

Decision: `stuck_gauge_hours` takes the larger of the ADR-113 gain and the run's last-24 h median minus the lowest
trailing 24 h median inside the run; both end on the run's last day. Where the station has a QC-ok snow pillow, a
pillow gain under 5 mm over the run vetoes the flag (`STUCK_GAUGE_SWE_RISE_MM`). On the FTS360 records 2020-10 to
now (Bow gauge, Sunshine) the rule marks: Bow 22 Oct-26 Nov 2026 (already marked), Bow 15-19 Dec 2026 (new: this
storm), Bow 25 Dec 2025-7 Jan 2026 (new: gauge flat at 966.5 mm while the 4-7 Jan storm added about 20 cm and
Sunshine's gauge 29 mm), and nothing at Sunshine. Without the pillow veto it also marked Sunshine 11-14 Jan 2025
(depth +8 cm from a low, pillow flat), so the veto stays. The ADR-113 synthetic noisy-dry case now carries Sunshine's
flat pillow: a station with a noisy depth sensor and no pillow could be marked, which no station in the record shows.

Consequences: site forcing only (suspect hours take the reanalysis or GFS day-1 composite times the catch ratio, as
ADR-113). Lab canonical weather keeps suspect values with flags (ADR-056), so lab cases and scores do not change.
No tuning, no 2026-27 pit involved. Goes on the site only on the owner's word.

## ADR-253 Deep slab flags on the research site, marked experimental, rebuilt with the daily update (2026-12-20)
**Context.** Owner (2026-12-20): "put the deep slab tool on the site". ADR-251 left the page unlinked. Standing rule
(2026-12-05): instability work goes on the snowpack research pages, never the weather explorer.
**Decision.** `web/deep-slab.html` joins the site menu and the research notes' instability section, titled
"experimental", with the measured chances and the held-out check stated on the page. `run_main_season` returns the
day rows under `_deep_slab` (computed from the run's own profiles and forcing; a failure leaves it out and never stops
the run); `build_main` pops it, as it does `_forecasts`, and writes `web/research-data/deep_slab/<plot>_<season>.json`
and `index.json`. So the live season follows the main model each morning with no extra model run, and each file
carries the run id, model hash, weather hash and the pits the run started from. The `*_main.json` files and
`sites.json` are unchanged (no data contract change). The page, its script and the index are in the deploy's static
list; a snapshot of 2025-26 and 2026-27 (cloud data to 25 Nov) is committed so the page works before the next update.
**Not changed.** No model, genome, score or profile output. Nothing on the weather explorer pages.

## ADR-254 Deep slab flags at the regional map's steep high spots: the share of spots at 6+ points tracks the bulletin (2026-12-20)
**Context.** Owner picked "run it on regional start zones" (2026-12-20). The paper's flags are for start zones; the
plots are flat and sheltered. `scripts/deep_slab/region_daily.py` ran the 96 steep columns at 2,200 m and above of
`scripts/region_terrain/region_columns.json` (three east-west bands, two height bands, eight aspects, two each) as
the regional map does (`combined_v3` snowfall rule, open-slope settings), winters 2012-13 to 2021-22, 960 runs, with
the tool read on every 18 UTC column from the column's own weather. These columns are read without the plots'
hardness correction (ADR-177 is fitted at plots). No pits, no locked winter, nothing from 2026-27.
**Result (1,754 days against the Banff-Yoho-Kootenay bulletin's "deep persistent slab, likely or higher", 10% of
days).** The share of spots at 6 or more points (the paper's "possible"): rank skill 0.81, against 0.56 for a fitted
snow depth / new snow / temperature baseline (gain +0.12 to +0.35, better in 6 of 8 winters with such days); 0.80 on
2012-17 and 0.83 on 2017-22. Bulletin "likely or higher": 1% of days when no spot is at 6+, 3% under a tenth of
spots, 13% at 10-30%, 37% at 30% or more. Held-out Brier skill 0.11. The plain mean of the sums is weaker (0.65).
The "softer" question fires here (11% of spot-days) and is the strongest single flag (0.78). Plots re-run without
the hardness correction: "softer" fires and the sum reaches 8+ on 91 days (bulletin "likely" on 30% of them), but
rank skill stays 0.65, so the gain is mostly from reading many start-zone spots, not the hardness alone.
Caveats: four summaries were looked at (mean, highest, share at 4+, share at 6+) and the best is reported; 6 is the
paper's own line and both halves agree. "Problem listed at all": 0.64, weaker. The bulletin is a stand-in for
avalanches.
**Decision.** Recorded; nothing changes on the site with this ADR. Candidate next step (owner's call): a daily
regional deep slab number from the live regional spots (ADR-201), shown on the deep slab page.

## ADR-255 Deep slab flags: a daily regional number from the spots the site already runs (2026-12-20)

Context: ADR-254 found that the share of steep high spots at 6 or more of the paper's points follows the bulletin's
"deep persistent slab likely" days (0.81 against 0.56 for plain weather; ten winters), where a single plot does not
(ADR-251). The owner asked for that reading on the deep slab page every day.

Decision:
- `region_live.run_spot` reads the tool (`deep_slab.region_day`) on each 18 UTC column of a spot that is steep, at or
  above 2,200 m and not a station check spot (`deep_slab.region_spot`; 88 of the 150 named spots). Layers are the
  site's display layers without the hardness fix, as in ADR-254 (the fix is fitted at the plots). A spot counts on a
  day from 30 cm of snow. Days after the end of the measured-weather composite are kept apart as forecast days.
- `build_region_live` takes those readings out of the map's spot records (`spots.json.gz` is unchanged) and writes
  `deep_slab.json` beside it: per day the number of spots, the share at 6+ points, the ladder step, mean and highest
  sum and the share of spots answering yes to each question; the spots on the newest measured day; the regional run's
  run id, config hash, forcing hash and model. No day gets a reading with fewer than 20 spots (the rule of the check).
- The measured chance is the ADR-254 ladder as counted (no spot 1%, under 1 in 10 spots 3%, 1 to 3 in 10 13%, 3 in
  10 or more 37%; all days 10%), stored as constants. It is not refitted here and nothing from 2026-27 sets it.
- `deep-slab.html` shows the regional reading first and keeps the plot view under it. The section is hidden when the
  file is missing.

Limits, stated on the page: the ladder was the best of four regional summaries; the bulletin is a stand-in for
avalanche records; the live spots are the map's named places, not the 96 columns of the check, and run on forecast
weather (HRDPS, RDPS, GFS) with this winter's station-matched snowfall factors, not ERA5; the two field questions
are not counted. Research preview and decision support only.

## ADR-256 Site overhaul: Today page, simpler profile viewer, research page brought up to date (2026-12-20)
Context: Ben (2026-12-20) asked for an audit of the public site and a more user-friendly version; he picked "all three
steps" of the proposal. The front page showed the first profile 1,076 px down on a laptop (2,274 px on a phone), its
"Weather input" menu mixed the model with the forecast day (11 options), and the research page stopped on 13 December.
Decision: three page-only steps, each its own pull request: (1) quick fixes (labels, update stamp, phone menu, one
regional warning, research summary to 20 Dec); (2) a Today front page built from the existing data files, the profile
viewer with its controls first and the model and forecast day as two choices, the method text on its own page;
(3) the research page rebuilt around a one-screen "where things stand". No file under `data/` changes (the weather
explorer reads them live, see reference notes), every page keeps its disclaimer, instability and deep slab work stay on
this research site, and old anchors keep working.



## ADR-261 Second outside audit: honest wording, held-out deep slab ranges, a frozen-model guard, one spring result (2026-12-21)

Context: two independent reviews of the work since 13 December (cloud, review only; reports outside the repository,
`lab/analysis/second-audit-2026-12-21/` and `lab/analysis/fable-audit-2026-12-21/`). No leak and no new overfitting
went into the site model, but several published claims went beyond the evidence:
- the 9 December main model never passed a retrain-with-winters-hidden check against its predecessor (its random-winter
  picking compared versions trained on the drawn winters; its promotion check trained on the locked winters and was
  compared with SNOWPACK only);
- the locked winters have had more than 35 looks and are used to choose what to work on, so they are a strict check,
  not an untouched test;
- on our own score the main model drops about 2.5 points from station practice winters to locked winters while the
  best SNOWPACK stays flat (66.9 to 64.5 from a pit), so "not memorised" is too strong;
- the regional deep slab ladder (ADR-254) percentages are in-sample counts; by halves the top step was 49% (2012-17)
  and 26% (2017-22), and steps fitted on one half barely beat a constant 10% on the other. Its "0.56" weather bar is a
  poorly behaved cross-winter fit; a fair weather-only figure is about 0.65, and the share-at-6 summary was the best of
  four picked after the results;
- the honest recipe test (20 Dec) reset 31 of 86 settings; its "does not overfit" reading does not follow;
- the blind test runs frozen genomes on today's code, and nothing checked that this leaves them unchanged.
A new baseline was also measured: copying the last pit (persistence, presence 1, half-life 60 days) scores 51.9 on
locked Banff with-pit cases, against 64.5 for the main model and 59.7 for the best SNOWPACK.

Decision:
1. `REGION_LADDER` steps carry `half_lo` / `half_hi`, the lowest and highest share in the two halves of the check; the
   deep slab page shows that range instead of one percentage (the pooled `chance` stays in the data file, unchanged).
2. Research and deep slab pages reworded for each point above, with the copy-the-last-pit bar.
3. `tests/unit/test_blind_frozen_reproduces.py`: the frozen 2026-27 main-model entry (freeze record in
   `tests/fixtures/blind_frozen_2026-27_main.json`, its frozen hardness fit) is scored on the fixed synthetic lab and
   must give the golden composites, which the freeze commit 90d6d87 and today's code both give exactly. A failure
   means a code change altered a frozen blind-test model. (By hand, 80 real past cases also gave identical scores.)
4. One official spring result, written down now: the frozen 3 December model against standard SNOWPACK on this
   winter's Banff pits, scores as issued (re-scores with later weather shown beside, never instead). The Parker Ridge
   switch keeps its own pre-written pass rule (ADR-239). Every other idea waiting for spring pits is checked for
   interest only and cannot change the model this season.
No model, gene, score or site-data change; the daily regional reading is not yet archived as issued (a follow-up if
the regional number is to be scored in spring).

## ADR-262 Regional map checked against this winter's pits and MIN reports (2026-12-21)
Context: Ben (2026-12-21, "Yes, both") asked for a regular, check-only comparison of the regional map's live run
(ADR-201, `web/research-data/region/live`) with this winter's pits from his Drive pit folder and with Avalanche
Canada MIN reports. The map had only been tested on past Parks pits. 2026-27 is the blind test, so nothing may train or
tune on it (owner 2026-12-11). The ADR-164 MIN check keeps only reports within 15 km of the plots and compares them
with the plots' main model, not the map.
Decision: a lab command `snowagent obs region-check` (`obs/region_check.py`), kept off the site and the weather
explorer:
- Matching: each pit or report goes to the spot with the smallest cost, km + 0.5 km per 100 m of height + 0.5 km per
  45 degrees of aspect (0.5 km for a slope against a flat spot). Unknown height or aspect adds nothing. Not compared
  beyond 10 km.
- Profiles: the live file has a profile every 7 days and one at the last nowcast hour. The command first keeps that
  last nowcast profile of every spot (`archive/region_live/<season>/<nowcast hour>.json.gz`, written once, never
  changed), so later pits meet what the map showed that day; until those build up, the nearest weekly profile within
  3.5 days is used and labelled "weekly rerun" (rerun each day with that day's station-matched snowfall, ADR-242, so
  it knows the station sensors after the date). Depth is taken from the map's daily depth on the pit's day.
- Pits (`observations/transcriptions/<season>`): snow depth; layer type (new snow, rounded, facets/hoar, wet, crust)
  at the same share of the depth, beside a plain guess of facets in the bottom half and new snow on top; weak layers
  (facets, depth hoar, surface hoar) matched within the larger of 10 cm and 15% of the depth; crusts; whether the map
  has a weak layer or crust near each stability-test failure. No hardness (the map has none).
- MIN: the same feed and raw archive rules as ADR-164 into `archive/min_region` (reports within 10 km of any spot),
  read with the ADR-164 word rules plus the photos' captions; photos are listed for a person, not read.
- Output `data/lab/region_checks/<season>.json` and `.md`. Nothing feeds training, tuning, the engine or the site.
Limits: few pits so far, coarse layer classes, and early-season packs are simple, so the plain guess is a hard bar.

## ADR-263 The daily regional deep slab reading is kept as issued (2026-12-21)

Context: the regional deep slab number (ADR-254/255) was picked after looking at past winters and has never been tested
on new ones (ADR-261). Owner (2026-12-21, "Yes, save it daily"): keep each day's reading as issued so it can be scored
once against this winter's bulletins in spring. The live file `web/research-data/region/live/deep_slab.json` is
git-ignored and rewritten each day.
Decision: `region_live.build_region_live` writes the day's reading to
`archive/region_live/<season>/deep_slab/<nowcast day>.json` (the same season folder as the map snapshots of ADR-262),
with the time it was kept and the run's weather sources and settings (the run record already
carries run id, forcing hash, genome and code version). The first reading of a day is kept and never rewritten (`archive_deep_slab`); a rerun the
same day changes nothing. No model, ladder or page change; ops code, outside the lab code hash.
Spring test, written down now: score the kept readings once against this winter's Banff-Yoho-Kootenay bulletins
(deep persistent slab "likely" or higher), on the share of spots at 6+ points, the ADR-254 measure. A ranking of 0.70
or more counts as holding up, and under 0.60 as failing; between the two is not proven.

---

# Decisions recorded from side branches (2026-12-21, ADR-270)

The decisions below were written on lab branches that were never merged, because the experiment did not win (or
was a tool that was not adopted). They are copied here word for word so `main` holds every tried idea. Six
numbers were used twice, so the later copies are renumbered (ADR-264 to ADR-269) and say so under their titles.
Code and comments on those branches keep their old numbers. ADR-247 to ADR-249 stay unused on purpose: they were
the deep slab tool's first numbers, renumbered to ADR-251 to ADR-254 before merging. ADR-261 to ADR-263 belong to
open pull requests. The one-line summary of every experiment is in `docs/lab/experiments.md`.

## ADR-231 Regional map: full snowfall on steep slopes (audit R7), tested, not adopted (2026-12-14)
_Written from the report `lab/analysis/region-slope-snowfall-2026-12-14`; the branch no longer exists._
Context: the regional map cut snowfall on a slope by the cosine of the slope angle (snow per square metre of tilted
ground) and then showed the result as depth measured straight down, so a 30 degree slope lost 13% of its snow and a
40 degree slope 23%. The site's plots are flat and were never affected.
Decision: a switch that puts full snowfall back for the map's spots. Checked on 181 Parks field pits from the 8 open
winters (no locked winters, no 2026-27 pits), with the map's wetness setting re-tuned leave-one-winter-out for both
versions: held-out depth error 15.3 cm old against 15.6 cm fixed, grain match the same. The pits are mostly on gentle
ground (average 9 degrees; 22 of 181 at 25 degrees or more), so they cannot settle it. Not adopted; worth checking
again if depth measurements on steep open slopes become available.

## ADR-186 Claude as designer: Claude rewrites Carver's rules, scored on the training winters (owner, 2026-11-30)
_Recorded from branch `claude/project-thread-ncd00c` (not merged), 2026-12-21._
Context: Ben, 2026-11-30: "yes, lets work on both of these" (a small correction net, and Claude rewriting Carver's
rules instead of only turning its knobs, as in published LLM-driven code evolution). Knob tuning of Carver has
plateaued (ADR-169, ADR-172 retrains tied). No Claude API key existed in the project; Ben chose to pilot the loop by
hand in a Claude Code thread first and add a key later (decision card).

Decision: `snowagent.lab.designer`, outside the agent code it edits.
- A *version* is a copy of the package source in `<work>/versions/<id>/src` with edited copies of the only two
  editable files, `lab/agents/process.py` and `lab/agents/column.py`; it is scored in a subprocess with that copy on
  PYTHONPATH (the checkout is never changed) by `designer.score`: a competition of the site Carver genome on the
  training winters only. The locked winters 2023-24, 2024-25, 2025-26 and 2026-27 onward are refused by name
  (`allowed_season`), whatever the lab config says; a test pins this.
- Selection against luck: the training winters are split into *fit* winters (shown to the designer) and every 4th
  winter by name as *check* winters (read only by the accept rule). Kept when the fit gain is at least 0.15 points
  per forecast, at least 55% of fit winters improve, and the check winters lose no more than 0.2 points. The paired
  comparison also gives a winter-bootstrap 90% range.
- Proposer: Claude (`claude-opus-5-5`, adaptive thinking, structured JSON output) sees the two files, the fit-winter
  breakdown (score parts, layer counts, weak-layer counts, by plot), the ideas tried with their outcomes, and an
  optional note of where points are lost. It never sees a case id, a pit, a check, locked or blind winter. It returns
  an idea, a rationale and exact text edits; rules forbid keying on dates, winters, plots or observers. The key is
  read only from `SNOWAGENT_CLAUDE_KEY` (its own name, so it never changes a Claude Code session's billing); without
  it the proposer refuses to start. Spend is logged per version and the run stops at `--budget-usd`.
- The hand pilot (`loop try`) puts a version written by a person or a Claude Code thread through the same scoring
  and rule.
- A kept version is a candidate, not a site change: it goes to the locked winters once, then a random-winter
  promotion check (ADR-166), then the owner (Principle 1, ADR-058/137). The LLM writes model code; the model, not the
  LLM, produces every layer and probability.

Pilot (site Carver, 877 training forecasts: 660 fit, 217 check; about 2 minutes per version on 4 cloud cores):
start 64.33 fit / 65.62 check. Three hand rewrites, none kept: thin model layers (< 2 cm, not crusts or hoar) merged
into the neighbour closest in hardness +0.13 (-0.19 to +0.49; check -0.25); faceted snow on depth hoar turns to depth
hoar 3x faster +0.02; rounded grains harden with age -0.01. Most of a forecast is the last pit carried 72 hours, so
rules that act on new snow move the score little. Advisory only.

First unattended run (owner chose 100 tries, $25 cap; 2026-11-30/12-01): 39 Claude tries (v010-v048) for about
$15, 12-64 cents each and about 2.5 minutes, before the API account's credit ran out. One kept: model-made facet
layers get a presence probability that grows with faceting progress, +0.59 fit (-0.15 to +1.38), +0.29 check. It
failed the locked winters once: -1.80 (all three winters worse, critical layers -5.4) and Parker -0.56, the same
trap as the correction net's weak-layer filter. Carver unchanged. The history sent to Claude now carries each
idea's first line only, and the prompt names a realistic ceiling (70-75, pit-to-pit) instead of 90 (owner dropped
that target).

Update (owner, 2026-12-01, "Yes" to tightening the loop): a version must also gain at Parker Ridge (open winters
2001-2025, never shown to Claude; the parent is scored there too) to be kept, and Claude is told not to propose
changes whose main effect is a weak layer's presence probability. Each version now carries its own copy of
`config/` (copied from its parent) so code and settings stay in step after main moves on. About 3.5 minutes per
version with Parker. A fresh work folder starts from current main (site Carver 64.33 fit / 65.62 check).

## ADR-187 The designer loop runs on the owner's Claude subscription through `claude -p`, with a usage governor (owner, 2026-12-05)
_Recorded from branch `claude/project-thread-ncd00c` (not merged), 2026-12-21._
Context: Ben, 2026-12-05: the paid API is not affordable; run the designer loop (ADR-186) through Claude Code headless
on his Max plan, using more or less depending on how the plan's weekly usage looks, so it never eats the usage he
needs for his own work and the project threads. The Dec 1 keeper failed the locked winters and Parker (a
confidence-only weak-layer change).

Decision:
- `designer.claude_cli` runs one `claude -p` per proposal: no tools, no MCP servers, no slash commands, no saved
  session, user settings only, prompt on stdin, `--json-schema` for the reply. The child's environment drops every
  variable that could bill an API key or route through the parent session (`ANTHROPIC_*`, `SNOWAGENT_CLAUDE_KEY`,
  `CLAUDE_CODE_*` except a subscription `CLAUDE_CODE_OAUTH_TOKEN`). The run refuses to start unless
  `claude auth status` reports a claude.ai sign-in, and refuses any call whose init names an API key source. The
  binary is `$SNOWAGENT_CLAUDE_BIN`, else `claude` on PATH, else the copy bundled with the Claude desktop app.
- What Claude Code exposes (checked on the Mac, Claude Code 2.1.334): there is no usage command for scripts, but
  `--output-format stream-json` emits a `rate_limit_event` after a call whose `unifiedWindows` carries the plan's
  5-hour and weekly windows: fraction used, reset time and status (allowed / allowed_warning / rejected). First
  reading 2026-12-05 11:03 UTC: weekly 59% used (resets 2026-12-06 06:00 UTC), 5-hour 10%, overage off. The field is
  marked internal by Claude Code and may change; the governor falls back to fixed caps without it. The loop sees the
  windows only when it calls; usage by Ben's own sessions shows up only through those shared windows.
- `designer.budget.Governor`, before every call: a full window or a usage-limit error waits for that window's reset;
  a fresh reading at or above the weekly ceiling (default 80%) or the 5-hour ceiling (70%) waits for the reset; below
  the weekly ceiling the remaining headroom is spread over the time to the weekly reset using the measured share of
  the week one call costs; always at most 24 calls a day, 80 a week, 5 minutes apart, errors back off 5, 10, 20 ...
  minutes and six in a row stop the run. A wait longer than `--max-wait-h` ends the run. Every call is logged in
  `<work>/usage.jsonl` (tokens, API-equivalent cost for reference, the windows).
- Accept rule additions: no Parker Ridge score, no keep (it was skipped when Parker data were missing); and a gain
  with snow depth and layer structure both flat (< 0.05 points) that comes mostly from critical layers and
  uncertainty is rejected as a confidence-only change. Each version records why it was kept or rejected.
- Unchanged: training winters only in the loop (locked winters and 2026-27 onward refused by name), a kept version
  goes to the locked winters once, then the random-winter promotion check, then the owner. No site change without
  the owner's "merge". Advisory only.

## ADR-204 Weather-only weak-layer confidence; facet persistence by faceting progress (2026-12-06)
_Recorded from branch `claude/project-thread-327u55` (not merged), 2026-12-21._
**Context.** Owner (2026-12-06 11:18 UTC) asked to close the weather-only weak-layer gap at Banff. On the main model of
that day (open winters) the critical-layer score was 71.2 weather-only against 73.7 with a pit; the gap is false facet
alarms (0.57 per case against 0.42), not missed weak layers. Diagnosis on internal state: forecast facet layers whose
faceting progress had only just reached 1 (1.0-1.2: 37% false, 13% hits) and facet layers lying on rounded or
decomposed snow (40% false) are where the next pit usually shows rounded grains. Crust calibration (crust layer
probability 0.45-0.85) changed nothing.
**Decision.** Fixed genes, off by default and out of the genome hash at their defaults: `col_weak_conf_below` (a
facet or depth hoar layer lying on RG/DF/PP gets presence `col_weak_conf_p`, default 0.45, so it is reported but not
counted as a weak layer), `col_weak_conf_fac` (same for a layer whose faceting progress is below this), both in runs
without a start pit only; `col_facet_persist_fac` (under `col_facet_persist`, only facets past this faceting progress
stay facets).
**Result (round 1, weather-only).** `col_weak_conf_below` on: open Banff +0.45 (19 of 25 winters), Parker +0.08
(3 of 17); picked by all three random-winter draws (9407, 5602, 9949; Banff held-out +0.01, +0.64, +0.32; Parker
-0.41, -0.51, +0.05). Locked winters once: Banff -0.05 (68 cases), Parker +0.76 (24 cases). Persistence by progress:
within 0.15 of the main model everywhere. Not adopted on the site.
A learned per-layer facet confidence (logistic, internal features, both areas pooled) was checked offline on three
more random draws (3525, 7341, 1195): held-out Banff -0.79, +0.11, +0.84, Parker -0.53, +1.02, -1.15. Not built.

## ADR-207 Old stations' daily snow depth as a stand-in sensor in the lab (owner, 2026-12-06)
_Recorded from branch `claude/project-thread-5nzw9z` (not merged), 2026-12-21._
**Context.** Weather-only runs (ADR-173) score worse on depth in the 1997-2015 winters, which had no snow depth sensor
at the plots (Banff open winters, depth -5.75 vs pit-started). GHCN-Daily (archive/ghcnd, ADR-025/076) holds daily
snow depth for Sunshine CS (near Goat's Eye) and Bow Summit for 1997-2007. Owner approved the test (2026-12-06
18:33 UTC).
**Decision.** Lab only, off by default. `weather.hs_standin_ghcnd` (config/lab.yaml, default false): `lab import`
puts each plot's GHCN snow depth (plot_forcing.yaml `hs_check_ghcnd`, first station first) on 15 UTC of its day in
hours no station supplied, sourced `ghcnd_<id>`; a non-zero value held 14 days or more is QC suspect after its first
day (Sunshine CS read 1.07 m for 60 days in 2004). Gene `col_standin_depth` (off | on, fixed): with no sensor, the
column takes its snowfall from the stand-in readings where they exist (straight lines between readings up to 48 h
apart; zero readings not used, since Bow Summit AE reports only zeros) and from precipitation elsewhere; with a pit,
the offset is set at the first reading. The sensor path never reads stand-in readings, so every other run and the
site are unchanged. 2015 onward and live forecasts have real sensors, so nothing changes there.
**Checks** (data root built with the switch on; site main model 2d8cea6ce4 with and without the gene; Banff old
winters, 636 forecasts). Weather-only: 105 forecasts use it; full score +3.2 on those (Goat's Eye +4.7 on 79, Bow
-1.3 on 26), depth error 12.4 -> 8.6 cm; +0.5 over all 636; 5 plot-winters better, 5 worse. Pit-started: 48 use it,
+1.65, depth error 9.9 -> 7.3 cm; 6 better, 3 worse, 1 tie. No setting was picked by score (the two QC rules came
from the station records); locked winters and the blind test have sensors and are untouched. Not adopted on the site
(no effect there); the switch makes old-winter weather-only cases closer to live forecasting for future training.
**Retrain (2026-12-06/07, Mac).** Weather-only retrains from the main model, seed 91, switch on vs off: both
auto-stopped after 6 rounds; locked / Parker: main 0.6193 / 0.6270, switch-on winner 0.6180 / 0.6270, switch-off
winner 0.6235 / 0.6277. No gain from training with the switch on; not adopted.

## ADR-211 Faster faceting of an old surface just after burial (`col_bury_facet_*`), tested, off (2026-12-08)
_Recorded from branch `claude/project-thread-9shgxo` (not merged), 2026-12-21._
**Context.** Following the bulletin's named weak layers by burial date, the main model (weather only) holds them weak
once formed but is about two weeks late: in the first week after burial it has them as facets or hoar 10% of the
time (mostly decomposing new snow). Faceting before burial (near-surface facets, tried earlier the same day) lost at
every strength. Owner chose this test (2026-12-08): faster faceting of the old surface under thin new snow.
**Rule (process families, fixed genes, off).** An old surface is an element at least `col_bury_facet_gap_h` (48 h)
older than the snow directly on it. For `col_bury_facet_days` (14) after burial, while at most
`col_bury_facet_depth_m` (0.5 m) of snow lies on it, the old surface and the snow down to `col_bury_facet_below_m`
(5 cm) under it facet `col_bury_facet_mult` times faster, from `col_bury_facet_frac` x the faceting gradient;
`col_bury_facet_inst` on uses the hour's gradient where stronger than the day mean. Crusts and hoar are left out.
`col_bury_facet_mult` 1 (default) is off; the main model's genome hash is unchanged.
**Results (today's main model, open winters, weather only).** Round 1 (x3, x6, x3 from half the gradient, x3 hourly
gradient in the top 30 cm, x6 from half the gradient): Banff -1.90 to -3.74, Parker -1.09 to -2.99; Banff facet
layers found 650 -> 703-719 but false 441 -> 839-1,104. Round 2 (x1.5; x2 or x4 only for surfaces 7+ days old):
Banff -0.23 to -0.35, Parker -0.27 to +0.37 (x1.5). Random-winter picking (draws 7468/5679/7982 fixed before
scoring): today's model kept in 2 of 3; the third picked x1.5 (+0.06) and lost on its held-out winters (Banff -0.60,
Parker -1.38). Pit runs skipped. Locked and blind winters not used.
**Decision.** Not adopted; genes stay off. As with near-surface facets, the plot pits rarely show facets at a freshly
buried surface, so making them sooner costs more false facets than it finds. The two-week lag behind the bulletin
looks like plot versus region (sheltered study plots against the open slopes the bulletin describes).

## ADR-212 Slow depth hoar: later start, thicker basal depth hoar (lab only, 2026-12-08)
_Recorded from branch `claude/project-thread-tq655w` (not merged), 2026-12-21._
**Context.** Owner asked to check basal depth hoar against the pits in thin early winters. On today's main model
(2d8cea6ce4), open winters, weather-only runs start depth hoar 2-3 weeks before the pits (Banff Nov-Dec: shown in
53% of pits vs 34% observed; Parker 39% vs 11%) and draw it as thin slivers (Banff 6-9 cm vs 13-16 cm observed;
Parker 3.5 vs 8.8 cm). Runs from a start pit are already close.
**Rule (fixed genes, off by default).** `col_slow_dh_frac` / `col_slow_dh_mult`: facets under a gradient between
that share of `col_dh_gradient_k_m` and the threshold still gain depth hoar progress, `mult` times slower;
`col_slow_dh_hours` replaces `col_dh_hours` where the rule acts (0 = keep it); `col_slow_dh_scope` all/nopit.
**Results (open winters, change vs main, winters better / all).** Best setting frac 0.5, mult 3, 600 h, weather-only
runs only: weather-only Banff +0.19 (17/25), Parker +0.07 (10/17); with pits -0.01 / +0.05. Depth hoar thickness
Banff ~9 -> ~11 cm, Parker 3.5 -> 7.5 cm, early-winter false depth hoar fewer, more found later. Random-winter
picking (draws 4417/8263/1925, fixed before scoring): two picked it, held-out winters mixed (Banff weather-only
+0.12 / -0.12, Parker +0.37 / -0.18); the third picked 700 h, held-out Banff -0.52. A tie; not adopted, no locked look.

## ADR-213 Deep-pack faceting and warm facet rounding: tried, not adopted (owner go 2026-12-08)
_Recorded from branch `claude/project-thread-vktv0p` (not merged), 2026-12-21._
**Context.** Owner asked to find the worst false weak-layer alarms left in today's main model (weather-only, all
December rules) and fix the biggest cause. Diagnosis on the open winters (Banff 877 pits, Parker 203), tagging when
and how each element turned to facets: at Banff, facets that start forming once the snow is already over 1.2 m deep
were the largest group (166 false vs 62 found, a third of all false; April 55 vs 3; the pits mostly call them rounded
grains). At Parker the same group is mostly right (Feb-Mar more found than false). Facets that stay facets after a
warm spell (14-day mean air temperature above about -7 degC) were more false than found at both areas.
**Genes (fixed, off by default, process families).** `col_deep_facet_hs` / `_mult` / `_where`: once the snow is at
least this deep, snow that is not yet facets facets this many times as fast (all, or upper half only).
`col_warm_round_c` / `_mult`: dry facets at or above this temperature under a gradient below the faceting threshold
round this many times faster and are not held by `col_facet_persist`.
**Results (open winters, weather-only, change vs main; winters better).** Deep pack (1.0-1.6 m, x0 or x0.3):
Banff -1.00 to +0.27 (8-12/25), Parker -4.13 to -0.29 (2-5/17); false facets fall up to 40% but found ones fall too.
Warm rounding (-5/-3/-1.5 degC, x3-x10): Banff -2.02 to -0.92 (1-4/25), Parker -2.02 to -0.75 (1-3/17). Flag-only
what-ifs on stored predictions (deep-born, weak gradient, barely faceted, April, warm snow) gave no rule that helps
both areas. Random-winter picking (draw seeds 9209 2834 4446, fixed before scoring) was not run since every version
loses on the open winters at Parker; locked and blind winters not touched.
**Decision.** Not adopted; the site's main model is unchanged. The genes stay in the code, off.

## ADR-215 CaSR v3.2 as the lab's weather backfill at the plots (experiment, off)
_Recorded from branch `claude/project-thread-p6du8m` (not merged), 2026-12-21._
Owner 2026-12-08 ("try the finer weather input"). `weather.backfill_source: casr` (config/lab_casr.yaml,
config/lab_jasper_casr.yaml) fills the hours and variables no plot station supplies from the nearest CaSR v3.2 cell
(README §6) instead of ERA5, sourced `casr_cell_<height>m`; `casr_variables` limits CaSR to some variables (the rest
ERA5, each value labelled by its own source). Cells are extracted by `scripts/casr_lab_cells.py` (one tile,
rlon211-245_rlat421-455, holds all four plots). CaSR's temperature and dew-point analyses are 3-hourly, so the hourly
model fields are nudged by the analysis increment. CaSR hours count as reanalysis hours everywhere ERA5 hours do
(`REANALYSIS` prefixes: availability latency, weather-source class, cell-height temperature move, precipitation
factor); their factor is `casr_psum_factor` in the plot record, else ERA5's, overridable by `SNOWAGENT_CASR_PSUM`.
Result on the main model (2d8cea6ce4), open winters: full CaSR -3.4/-1.3 Banff (weather-only/with pits), -1.3/-1.1
Parker; snowfall x0.85/x1.15 worse; one variable group at a time all lose or tie (snowfall -2.7/-1.0, temperature
-0.8/-0.4, radiation -0.6/-0.3, wind -0.1/-0.3). CaSR precipitation correlates worse with the plot gauges than ERA5
and CaSR ends 2024 (no live data). Not adopted; default stays era5. Report:
lab/analysis/casr-plots-2026-12-08/report.md (project folder).

## ADR-219 Gentler basal-merge options tested; the 0.15 rule stays (lab genes, off by default; 2026-12-10)
_Recorded from branch `claude/project-thread-75yxj2` (not merged), 2026-12-21._
**Context.** On the first 2026-27 Bow Summit pit (2026-12-09, no earlier pit, so a weather-only run) the main model
(genome ce78241e6f) lost its thin depth hoar near the ground to the ADR-199 basal merge (`col_base_merge_frac` 0.15)
and scored 43 against 63 for the 2026-12-03 frozen model. One pit is an anecdote, so the rule was retested on the
open winters, not on that pit or on the locked/blind winters.
**Decision.** Two fixed lab genes, at their defaults inactive and out of the genome hash: `col_base_merge_same`
(`on` joins facets only with facets and depth hoar only with depth hoar) and `col_base_merge_max_m` (join only when
the thinner layer is under this). `max_genes` 96 -> 100. Weather-only runs, open winters, change vs main (Banff 877
cases / Parker 203): rule off -0.44 / -0.49; lowest 10% -0.15 / -0.18; lowest 5% -0.36 / -0.29; same class only
-0.41 / -0.46; thinner under 2 cm -0.23 / -0.10; thinner under 4 cm -0.12 / +0.03. Turning it off loses in every
season part and pack depth at Banff (Nov-Dec -0.24, packs under 60 cm -0.38) and raises false facet calls (527 ->
568 at Banff). All three random-winter draws (6203, 3871, 9542, fixed before scoring) keep the main model. The site
keeps `col_base_merge_frac` 0.15; from-pit runs are unaffected by the rule.

## ADR-225 Goat's Eye sensor scale: lab gene, not adopted (2026-12-12)
_Recorded from branch `claude/project-thread-m2cwye` (not merged), 2026-12-21._
Context: the 11 Dec 2026 Goat's Eye pit held 85 cm while the Sunshine Village sensor the plot follows read 61-69 cm. Owner go (2026-12-12) to test a Goat's Eye sensor scale on past winters only (2026-27 is blind).
Decision: add `sensor_scale_goat` (fixed, default 1.0, genome id unchanged at 1.0), applied like `sensor_scale_park` and under the same `sensor_scale_scope`. Not adopted: over open winters 2015-16 to 2022-23 the pit/sensor depth ratio is 0.97 (57 pits; Nov-Dec 1.04); weather-only scores fall with every scale above 1 (1.1: -1.3 all open winters, -5.9 sensor winters); 0.95 gains +0.2 but random-winter draws 5821/1437/7703 give -1.05/+0.19/-0.70 and Nov-Dec -1.5. Site main model unchanged. Report: lab/analysis/goats-eye-depth-scale-2026-12-12.

## ADR-226 Storm-snow boost for the main model's 3-day forecasts: tested, not adopted (owner go 2026-12-12)
_Recorded from branch `claude/project-thread-ih4bv4` (not merged), 2026-12-21._
Day-1 forecasts call about half the snow on days the sensors rise 5 cm+ (ADR-223). Fitted on past winters only
(2026-27 is the blind winter): GFS 00 UTC runs Nov-Apr 2021-26 (the HRDPS archive starts Sep 2026), Bow Summit,
Goat's Eye, Simpson, 2,650 forecasts; main model on measured weather to the issue, then 72 h of forecast weather,
scored with ops/forecast_check (depth change vs sensor). 66 rules (storm-day multipliers by 2/5/10 mm threshold,
the same only when the previous run agreed, storm boost plus light-day cut, flat factors, +1/+2 K), chosen
leave-one-winter-out; the leaders rerun for real (scripts/storm_boost/). Depth-change MAE day 1/2/3: raw
3.03/4.17/5.19 cm; x1.5 on 5 mm+ days 3.11/4.37/5.52 (storm snow 35 -> 53 %, false 5 cm snowfalls 23 -> 53, worse in
5/5 winters); x1.25 on 10 mm+ days with run agreement 3.01/4.16/5.20 (tie); +1 K 3.03/4.14/5.15 (held-out pick,
~0.5 %, 3/5 winters). This winter (HRDPS, extra look only) agrees. Not adopted: no rule clearly beats raw. The
storm shortfall is mostly selection (raw forecasts are nearly unbiased over all days, -0.2 cm/day); a single run
cannot tell real from false storms (as ADR-040/042 found for SNOWPACK). Report
lab/analysis/storm-boost-2026-12-12/report.md.

## ADR-229 Parker 2023-24 facet misses: canopy shade and crust water barrier tried, neither adopted (2026-12-13)
_Recorded from branch `claude/project-thread-1fjqqo` (not merged), 2026-12-21._
**Context.** The head-to-head locked re-measure (2026-12-13) put SNOWPACK 6-8 points ahead of the main model at Parker
with a start pit (55.7 vs 61.8/63.4), nearly all in 2023-24. Layer by layer, 11 of the 13 pit facet/depth hoar layers
the main model missed are March-April layers between melt-freeze crusts: a warm sunny spell in mid-March 2024 (Big
Bend +9 to +14 C daily maxima, above ERA5) gives the column 37 mm of melt in four days, and the bucket percolation
spreads it through the whole 1.2 m pack, so every layer turns to melt forms; SNOWPACK, on the same forcing, only wets
the top 20-30 cm. The six locked spring cases explain about 5.9 of the 6.1-point gap; the rest of 2023-24 ties.
On the 17 open Parker winters the main model beats plain SNOWPACK in 15 (with pit), springs included, but those
springs are almost all ERA5-forced (2001-14), so station-forced Parker springs are nearly untested.
**Decision.** Three fixed, off-by-default experiment genes, scored on open winters with random held-out winters
(draw seeds fixed before scoring) and one locked look: `sw_scale_park` (Parker area gene: share of the open-sky
shortwave that reaches the plot's snow under the trees), `sw_canopy_lw` (the hidden sky sends longwave at air
temperature) and `col_crust_barrier` (water stops on a frozen crust or ice layer and ponds above it). Shade alone
helps weather-only spring cases (+0.6 to +1.7) but costs midwinter sun crusts (open Parker weather-only -0.17..+0.17,
with pit -0.15..-0.28); shade with canopy longwave loses everywhere; the crust barrier ties on open winters (Banff
weather-only -0.27, with pit +0.04; Parker +0.26/+0.21; held-out mixed) while lifting the locked Parker winters
(+4.5 weather-only, +2.0 with pit). None is adopted: the gain is one winter's spell, not borne out on open winters.
`max_genes` rises to 100 for the extra genes. Report: lab/analysis/parker-facet-misses-2026-12-13/report.md.

## ADR-230 Softer crust water barrier (pass share, ponding cap, run-off, crust temperature) tried, not adopted (2026-12-14)
_Recorded from branch `claude/project-thread-6veg20` (not merged), 2026-12-21._
**Context.** ADR-229's full stop (water ponds above any frozen crust) fixed the March 2024 Parker soak but tied on open
winters and added false crusts at Banff (439 to 527, weather-only). **Decision.** Four fixed, off genes refine the
barrier when `col_crust_barrier` is on: `col_crust_pass_frac` (share passing each hour), `col_crust_pond_mult` (ponding
capped at a multiple of the normal hold, the rest breaks through), `col_crust_drain_frac` (share of the stopped water
that runs off along the crust) and `col_crust_cold_c` (crust must be colder than this; default -0.1 = ADR-229). Tested
on the site genome (ce78241e6f): full stop, pass 0.25/0.5, cap 3/8, run-off 0.5, cold -1 C, Banff and Parker, with and
without pits, open winters, three random-winter draws fixed before scoring (1829, 1715, 9382). The softer versions
remove the extra Banff false crusts but every version is within +-0.13 of the main model on open winters; all draws
picked the full stop by +0.06 to +0.08, held-out mixed (Banff weather-only -0.25/-0.04/+0.20). The rule acts on few
open cases (open Parker springs are cold reanalysis weather); the open Parker spring gain is one 2003 case pair. On the
published similarity (Herla 2021) the barrier helps Parker a little (full stop +0.6 weather-only, +0.3 with pit; run-off
+1.3 weather-only) and ties Banff; not used for picking. None adopted; `max_genes` 104. Report:
lab/analysis/crust-barrier-2026-12-14/report.md.

## ADR-233 Parker warm-spell melt: stable-layer damping, SNOWPACK water holding, slower wet facets tried, none adopted (2026-12-14)
_Recorded from branch `claude/project-thread-1fjqqo` (not merged), 2026-12-21._
**Context.** After ADR-229/230 the Parker 2023-24 gap (main model finds 6 of 16 pit facet layers, SNOWPACK all) was
still open. A side-by-side run on the 16-20 March 2024 warm spell (Parker, start pit) shows SNOWPACK melting about
11 mm and refreezing it in the top 15 cm, while the column melts 25-40 mm and wets the whole pack. Albedo is similar
(0.80-0.85 in both); the gap is the sensible heat: 25-41 W m-2 daily mean in the column (`col_turb_base` +
`col_turb_wind` x wind, no stability term) against 6-12 W m-2 in SNOWPACK, which damps turbulent exchange in a stable
surface layer. **Decision.** Fixed, off-by-default experiment genes in `col_switches`: `col_turb_stable_b` (exchange x
1 / (1 + b Ri), bulk Richardson number at 2 m, only when the air is warmer than the surface), `col_hold_scheme`
(`coleou`: SNOWPACK's density-dependent residual water, Coleou and Lesaffre 1998) and `col_hold_mult`, `col_wet_mf_h`
and `col_wet_mf_fc_mult` (hours of wetting that make a melt form; facets and depth hoar slower), and a Douville et al.
1995 albedo (`col_albedo_scheme`, `col_albedo_dry_decay_day`, `col_albedo_wet_min`; traced only, more melt here, not
scored). `max_genes` 104. Scored on open winters (Banff 877, Parker 203 cases, with and without pits) with three
random-winter draws fixed before scoring (6047, 3391, 8152). Damping b = 5 lifts Parker weather-only +0.42 (spring
+2.6) but loses Parker with pit (-0.31) and Banff (-0.16 / -0.04); stronger damping and the water-holding versions
lose; slower wet facets tie (+0.25 Parker weather-only, about 0 elsewhere; draws picked them by +0.07..+0.11,
held-out 0.00 / -0.25). Near-surface faceting on (`proc_sw_surface`, for the 11 Feb thin facets between crusts)
costs about 5 points. None adopted; no locked or 2026-27 score was used. Recheck damping 5 and wet facets x10 on the
2026-27 Parker spring pits (check only). Report: lab/analysis/parker-melt-energy-2026-12-14/report.md.

## ADR-234 ERA5 from the Copernicus CDS for this winter's blind-test rescore (owner 2026-12-14)
_Recorded from branch `claude/project-thread-1gi6en` (not merged), 2026-12-21._
This winter's blind-test cases were built without ERA5 (the NSF NCAR mirror the lab reads runs about three months
behind), so the lab filled a fixed half-clear sky and carried one wind speed for months, which grows false base
crusts (report lab/analysis/false-base-crusts-2026-12-13). The owner chose on 2026-12-14 to fetch the same
reanalysis from the Copernicus Climate Data Store, which publishes it about five days behind (ERA5T, later replaced
by final ERA5). Choices:
- New source host `cds.climate.copernicus.eu` (owner approval; ERA5 itself is already an approved source). The key
  is a free CDS account token, read from `CDSAPI_KEY` or injected by the network proxy, never stored in the repo.
- `snowagent ingest era5-cds` writes the mirror's `era5_box_YYYYMM.npz` layout (same box, grid, variables, units,
  orientation; fluxes the mean over the hour ending at the valid time) plus a provenance JSON with the stream, the
  last hour and whether the month is complete.
- It writes to a scratch directory only, never `data/interim/era5` or the bundle branch (ADR-079): the mirror fetch
  skips months that already have a file, so a partial or preliminary month there would never be replaced.
- The lab's own fairness rule already assumes ERA5 is known 5 days late (`era5_latency_h`), which matches the CDS.
- Rebuilding the blind-test cases with it changes the blind test's inputs, a data-contract change: the owner is asked
  on a card before any rescore, and the rescore is reported next to the original scores, never replacing them.
  Nothing is trained or tuned on 2026-27 pits.

## ADR-235 Facet-to-depth-hoar rules by grain size and depth (lab only, off; 2026-12-15)
_Recorded from branch `claude/project-thread-l41s57` (not merged), 2026-12-21._
**Context.** Path-to-70 idea 4 (owner picked 2026-12-15): about 2.9 points per forecast are lost on facets against
depth hoar near the ground. On open winters (weather-only, lowest half of the pack) the main model (ce78241e6f) draws
about 8 cm of facets per forecast where the pit shows depth hoar at Banff and 2.5 cm the other way.
**Decision.** Four fixed genes, off by default (max_genes 96 -> 100): `col_dh_size_fac` (faceting progress keeps
growing past 1 and stands in for grain size; facets that reach it become depth hoar where depth hoar is allowed),
`col_dh_size_mode` (`or`: size alone is enough; `and`: depth hoar needs the gradient hours and the size),
`col_dh_low_m` and `col_dh_low_grad_frac` (a lower depth hoar gradient threshold near the ground).
**Result.** Best: size 10 with `col_dh_base_m` 0.2: open weather-only Banff +0.22 (16/25), Parker +0.18 (7/17),
with-pit runs about 0. Fresh random held-out draws (7776, 7208, 3014): Banff -0.20..+0.36, Parker -0.24..+0.33: tie.
The gradient-near-the-ground rule and the `and` mode lose. Pit depth hoar is only about half of the model's best
candidate facets, so the call is close to observer variation. Not adopted; locked winters not used. Report
`lab/analysis/facet-dh-rules-2026-12-15/report.md` in the project files.

## ADR-236 Melt-layer and ice-layer rules for the process families (path-to-70 idea 5; owner 2026-12-15)
_Recorded from branch `claude/project-thread-uahq6a` (not merged), 2026-12-21._
**Context.** Melt layers and ice cost the main model about 3.1 points per forecast. In weather-only runs on the open
winters the model never reports an ice layer (IF), while the pits hold one in about 1 case in 5 (Banff 172 in 859,
Parker 74 in 201; median 1-2 cm), and the score's grain class of IF is its own (`major_class` = first two letters), so a
pit ice layer can only be matched by a model ice layer. Pit melt layers mostly sit where the model has facets, in the
lower half, often where the model's snow was once a melt form that then faceted. Model crusts are not dense (median
~326 kg m-3), and `frz` is counted per hour, so a refreeze-share test never marks ice.
**Decision.** Fixed genes, all off by default (`max_genes` 104):
- `col_ice_rho` > 0: a crust at least this dense is reported as an ice layer (IF), at least knife hard
  (`ICE_MIN_HARD`); `col_ice_rain_mm` > 0: a crust that forms after a warm spell with at least this much rain is IF
  (needs the crust gate's spell record); `col_ice_persist` on: IF does not break down into facets (ADR-195);
  `col_ice_keep_own` on: the melt-zone merge (ADR-190) leaves IF on its own.
- `col_mf_facet_mult`: dry melt forms need this much faceting progress to become facets (1 = as rounded grains);
  `col_mf_resist_tmin_c`: only while the pack's mass-weighted mean temperature is at least this (-99 = always).
**Result** (open winters, random-winter picking, draw seeds fixed before scoring; report
`lab/analysis/melt-ice-rules-2026-12-15/`). Ice by density (310-400) and by rain (2-10 mm): -0.27 to +0.04; only about
1 in 10 model ice layers lies near a pit ice layer. Melt forms slower to facet everywhere: -0.3 to -1.8 (April +1 to
+2); sooner: tie. Melt forms that keep their form while the pack is at least -4 degC (mult 4): Banff weather-only
+0.24 (12 of 25 winters better), with pit +0.12, Parker tie; picked in all 6 draws of two rounds, held-out Banff -0.01
to +0.77. One locked look: Banff -0.61 weather-only / -0.94 with pit (all from March-April 2024), Parker +2.17 / +0.35.
**Not adopted** (held-out mixed on the strict test). Recheck the warm-pack melt-form rule on 2026-27 spring pits
(check only, no training).

## ADR-238 Parker gap on the published measure: tree wind shelter and earlier warm-spell genes, none adopted (2026-12-17)
_Recorded from branch `claude/project-thread-1fjqqo` (not merged), 2026-12-21._

**Context.** On the published similarity measure (Herla et al. 2021, ADR-237) held-out Parker Ridge winters with pits
score the main model about 7 below best standard SNOWPACK. Breakdown: 5.6 of it is the six March-April 2024 pits (the
warm-spell soak of ADR-229/233); the other 18 held-out pits nearly tie.

**Decision.** New experiment gene `turb_wind_park` (Parker area gene, fixed, default 1 = off and out of the hash):
share of the forcing wind that drives the air-snow heat exchange at the plot in the trees. Tested with the ADR-229 and
ADR-233 genes (merged onto this branch) on open winters, scored on both measures; three random-winter draws
(2417/8833/5096, fixed before scoring). Picks differed by draw and held-out results were mixed, so nothing is adopted.
One locked look at the end: less-melt versions close part of the Parker gap (damping 5 +2.7 with pits, +6.4
weather-only) but the open winters do not support them. Recheck on 2026-27 Parker spring pits (checking only).
Report: project folder `lab/analysis/parker-gap-published-2026-12-17/`.

## ADR-241 Snow depth sensor bare-ground offset in weather-only runs, a switch, off by default (owner 2026-12-19)
_Recorded from branch `claude/project-thread-esbiex` (not merged), 2026-12-21._
**Why.** The Sunshine Village depth sensor (Goat's Eye's `hs_check`) read 5 to 9 cm all summer 2026 with QC ok, and
about 4 to 6 cm more than the station's second sensor (SD2) right through November. A weather-only run (no start
pit) adds snow whenever the sensor reads `col_sensor_add_m` above the model on a snowy hour, so from 15 September it
kept adding phantom snow and melting it again, which left false crusts at the base of Goat's Eye (blind-test rescore
with real reanalysis, 2026-12-19). A test on 2026-12-13 that took the July to September median off only until
1 November did worse on 14 past Goat's Eye pits (4 better, 8 worse); it also put the offset back as a jump on
1 November, while this year's offset stayed under the snow. Other plots show the same thing on a smaller scale
(Simpson lower 2 to 4 cm in 2021-2023; 10 to 12 cm in September 2024 that went away on 29 September).
**Decision.** New genome switch `sensor_start_offset` (`plot_snowfall` block, `fixed: true`, every plot): `off`
(default, today's behaviour, genome ids unchanged), `min`, `median` or `min_signed`. In a run with no start pit, the
offset starts as the lowest (`min`, `min_signed`) or middle (`median`) daily median reading of the run's first
14 days and from then on follows the lowest daily median read so far, so an offset that goes away stops being
removed and one that stays under the snow keeps being removed. Under 2 cm counts as none, more than 30 cm is capped;
only `min_signed` also adds back a sensor that reads below zero (Sunshine 2024 read about -25 cm in September). It
uses only readings up to each hour's own past or the run's first 14 days, which lie before every case's issue time.
A run that starts from a pit keeps the existing pit offset (`col_sensor_offset_weight`). `max_genes` 96 -> 104.
**Test.** The three settings against today's main model, same genome otherwise, on past winters (Banff and Parker,
pits hidden and shown), picked with random held-out winters (ADR-166); locked winters looked at once at the end.
No 2026-27 pit is used. The switch goes onto the site only if it clearly helps and the owner says "merge".

## ADR-250: Keep the bed step under facets after the hardness fix (switch, off) — 2026-12-20
_Recorded from branch `claude/project-thread-qorj3p` (not merged), 2026-12-21._

Context: the deep slab flags (ADR-246, draft PR #233) found that the main model's facets and depth hoar are never a
hand-hardness step softer than the layer under them. Measured on open winters (Banff 875, Parker 201 cases): the
model's facet/DH hardness matches the pits on average at every depth (within 0.1), but pits show the step under 20-45%
of facet layers and the model under 0-5%. The learned hardness fix (ADR-177), fitted layer by layer, flattens it; it
pulls crusts under facets from about 4.5 to 3.3.

Decision: new fixed gene `proc_hardfix_step` (off, soften, split, raw, bed) with `proc_hardfix_step_size` (default
1.0), applied after the fix (`hardness_fix.keep_steps`), lab and site code paths. Hardness only; no layer added,
removed or relabelled. Default off; the main model is unchanged.

Result: all versions tie or lose slightly on open winters (-0.01 to -0.11 on our score, all three random draws 4119,
8826, 1593 pick the main model; published measure within +0.03/-0.30). Not adopted. Report:
lab/analysis/facet-hardness-step-2026-12-20/report.md in the project folder. `max_genes` 96 -> 98.

## ADR-257 Per-layer facet confidence in weather-only runs: doubted facets held below the weak-layer line (2026-12-20)
_Recorded from branch `claude/project-thread-oq2zzs` (not merged), 2026-12-21._
**Context.** Owner picked "give each facet layer its own confidence" (2026-12-20). Every facet layer of the main model
(ce78241e6f) carries `presence_confidence` 0.552 (young facets x 0.83, ADR-216), so false facets (the biggest loss,
pit-misses report 2026-12-20) count as forecast weak layers like real ones. ADR-204 (6 Dec) tried a fixed rule and a
learned score; neither held.
**Findings (open winters only, exact offline rescoring of the main model's own predictions, layer histories kept).**
A layer's presence matters only at the 0.5 line: under scoring version 5 the critical-layer score counts layers at
0.5 or more, and the Brier part barely moves (all false facets to 0.45 or to 0.05: +5.77 / +5.80 Banff weather-only).
So per-layer confidence is a keep-or-doubt choice per layer. Ceiling with a perfect sorter: +5.8 Banff, +4.5 Parker
(weather-only). Learned sorters (logistic, boosted trees; 27 features incl. hardness, depth, month, faceting progress,
strong-gradient hours, hours since the last strong gradient, peak gradient, wet hours, neighbours) reach AUC
0.74-0.78 for false vs hit, yet leave-one-winter-out gains stay at Banff +0.2 to +0.9 and Parker -0.4 to +0.5: only
10% of flagged layers are worth doubting (mean +5.4) and doubting a real one costs about twice that (-11.6). A
learner of that gain directly: Banff +0.5, Parker 0. A per-profile cap (keep the k strongest) loses everywhere.
With a pit, doubting hurts (pit-started facets are mostly real), so the rule is for weather-only runs.
**Rule.** `col_facet_doubt` (off by default) and `col_facet_doubt_p` (0.45): in a run without a pit, a facet or depth
hoar layer valid in April, lying on rounds, fragments or new snow, or with mean snow temperature above -0.5 degC is
drawn but held at presence 0.45. Picked from 63 combinations of seven clues and the learned versions on three random
draws (seeds 8701, 1487, 1764, fixed before scoring); all three picked it. `max_genes` 98.
**Result.** Open winters (real compete runs, same as offline): Banff weather-only +0.59 (16 of 25 winters; false facet
layers 527 to 353, found 669 to 645), Parker +0.32 (5 of 17), with pits -0.06 / +0.03. Held-out winters: Banff
+2.53 / +0.85 / +2.26, Parker -3.49 / 0.00 / -0.74. Most of the Banff gain is April (+4.5 per test). Locked winters,
read once after the pick: Banff weather-only -1.25 (68 tests; 2023-24 -3.2), Parker +1.90 (24), with pits 0.
**Decision.** Not adopted; the switch stays off. Same outcome as ADR-204: false facets can be sorted from real ones
only weakly from what the model knows about a layer. The April part overlaps the April/November rounding work.

## ADR-258 Layer-count cap for the column model's reported profile: lab genes, off; does not hold up (2026-12-20)
_Recorded from branch `claude/project-thread-1rfewd` (not merged), 2026-12-21._
**Context.** Owner picked "cut the model's extra thin layers" (2026-12-20) after the pit-misses report: the main model
(ce78241e6f) draws 10.5 layers per Banff pit against 8.6 observed. ADR-199 (thin-layer and basal merges) and
ADR-219 (gentler basal merge) were not repeated, except the thin-layer merge, rerun on today's model.
**Change (lab only).** Fixed genes in `col_switches`, at their defaults left out of the genome hash:
`col_layer_cap` (0 = off): while the reported profile has more layers, the touching pair with the lowest
"unlikeness" (hand-hardness step + `col_layer_cap_pen` if the grain class differs + thinner layer in tenths of a
metre) is joined (thicker one's grain, thickness-weighted hardness and density); surface hoar is never joined;
`col_layer_cap_pen` >= 99 joins only the same class. `col_layer_cap_scope` {nopit, all}; `col_layer_cap_sites`
{all, banff} (banff: Bow, Goat's Eye, Simpson only). `layers_from_column` takes the plot code. `max_genes` 96 -> 100.
**Result (weather-only, open winters, vs main).** Banff caps 7-10: +0.32 to +0.42 (13-17 of 25 winters better), all
of it in packs over 1.5 m; cap 6 -0.30. Parker: every cap loses (cap 8 -1.61, cap 10 -0.32): Parker observers draw
about 14 layers in deep packs. Thin-layer merge 2/3 cm: Banff +0.20/+0.22, Parker 0.00/+0.04. Random-winter picking
(seeds 9168, 9545, 3005 fixed before scoring, Banff-only versions included): picks lose on held-out winters in all
three draws (Banff -0.18, +0.07 with Parker -0.73, -1.01). Locked (read once): cap 8 Banff -0.15, Parker +1.03;
cap 10 +0.41/+0.52.
**Decision.** Not adopted; genes stay off. Report `lab/analysis/layer-cap-2026-12-20/report.md` (project folder).

## ADR-259 Facets at the wrong depth: cold faceting and the faceted band reaching up (lab only, off) (2026-12-20)
_Recorded from branch `claude/project-thread-3117xt` (not merged), 2026-12-21._
Context: Ben picked "facets at the wrong depth" from the ranked pit misses (payoff 0.5 to 1.4 points). Diagnosis on
open winters, weather only, element by element: the misses are pit facets 13 to 32 cm under the surface where the
main model still has fragments (at Parker also melt forms); the model's nearest facets lie about 16 cm deeper, usually
the old surface it already has right. It is not a burial or settling error: across all tests the model's top facet
layer is as often too high as too low (median 0 cm). Among the model's fragments in the top 40% of the pack only 20%
are facets in the pit, and a learned classifier held out by winter could not pick fragments that are more than half
likely to be facets. Two places looked open: fragments just above a facet element are facets in the pit 42% of the time
(0-2 cm) against 22% higher up, and the pit-facet fragments are colder, while the model slows faceting by
exp(0.05 T).
Decision: two fixed genes, off by default (genome ids unchanged): `col_facet_temp_coeff` (faceting's own cold
slowdown, apart from rounding; below 0 = the shared `col_temp_coeff`) and `col_facet_up_m` (the reported profile shows
dry fragments or rounds within this distance above a facet or depth hoar element as facets). `max_genes` 96 -> 98.
Tested on open winters against the main model with random-winter draws fixed before scoring; locked winters only for a
winner. Result: see the report `lab/analysis/facet-wrong-depth-2026-12-20/`.

## ADR-260 Warmer snow surface switches: the model's top snow is about 4 degC too cold (2026-12-21)
_Recorded from branch `claude/project-thread-u4422s` (not merged), 2026-12-21._

Context: the owner picked a check of the main model's near-surface snow temperatures against plot thermometers after
the "facets at the wrong depth" work (ADR-259 branch) suggested temperature could be why near-surface facets are
missed. Only Big Bend (Parker Ridge's station) has snow thermistors (TS0, TS30, TS60, TS90, TS120: heights above the
ground in cm; the FTS360 sign loss of 2021-11 to 2023-06 hits them too, so 2019-20 and 2020-21 are the usable open
winters). The Banff plots have none, so their check is the pits' own temperature profiles. Open winters only.

Findings (main model ce78241e6f, weather only): against 816 Banff pits the model is 4.2 degC colder in the top 10 cm,
3.2 at 10-20 cm, 2.5 at 30-40 cm, within 0.6 below 60 cm; at every plot and month (Simpson in March the exception);
morning and afternoon pits alike; larger in the reanalysis-only winters (-4.4 before 2005, -1.8 from 2018). Parker pits
(195) the same (-4.7 to -3.6). Big Bend's thermistors, hourly, at the same depth below the surface: -4.2 to -4.3 at
10-40 cm, every month, night and day. The model surface averages 6.5 K below the air. The gradient over the top 40 cm
is about right on a round-the-clock basis (thermistors 11 K/m median, model 13); the pits' much smaller midday value
(3.5 K/m) is a daytime snapshot. Pit temperatures do not pick out which near-surface fragments the pits call facets:
a held-out-by-winter classifier on the model's element state gives AUC 0.744 (Banff) and 0.682 (Parker); adding the
pit's measured temperature and gradient gives 0.751 and 0.686.

Decision: two fixed genes in `col_switches`, both off (0): `col_sky_lw_add_wm2` (added to the incoming longwave on top
of `col_lw_offset_wm2`, which the process families do not carry) and `col_turb_add` (added to `col_turb_base`).
`max_genes` 96 -> 98. Not adopted: scored against the main model on all open-winter pits (Banff 877, Parker 203,
weather only and from a pit), every version lost or tied: longwave +20 W m-2 -0.18/-0.57/-1.34/-0.96, +35 (closes the
10-40 cm bias) -2.26/-0.94/-3.67/-1.51, +35 with the facet threshold at 9 or 6 K/m -2.3 to -3.0 weather only,
turbulence +6 +0.01/-0.36/-1.08/-0.92 (Banff weather only, Banff from a pit, Parker weather only, Parker from a pit).
Warmer snow settles and melts faster in a model whose settling, melt and faceting settings were trained on cold
snow: the snow ends 4 to 9 cm shallower than the pits and the layering score drops. All three random-winter draws
(2305, 6849, 2122, fixed before scoring) keep the main model; no locked look. A warmer surface could only pay off
with a retrain of those settings alongside it.

## ADR-264 SNOWPACK can take Parker Ridge's snowfall and sensor scale, for a fair comparison (owner go 2026-12-14)
_Renumbered 2026-12-21: written as ADR-225 on branch `claude/project-thread-2ephjc`, a number also used elsewhere._
**Context.** The 13 Dec audit re-measure had plain SNOWPACK ahead of the main model at Parker on the locked winters with
a pit. The main model gets Parker's snowfall x1.3 (ADR-178) and Big Bend's depth x1.3 with no pit (ADR-184/185);
SNOWPACK got neither. Owner said yes (2026-12-14) to a fair rerun.
**Decision.** Two fixed Parker-only genes in `snowpack_physics`, neutral by default (genome ids unchanged):
`sp_precip_mult_park` (the per-plot precipitation factor, as for Banff's plots) and `sp_sensor_scale_park` (scales the
sensor in snow-depth-driven runs with no visible pit of the season). Not adopted anywhere.
**Result** (227 Parker forecasts, 14 Dec, about 43 min on the Mac). With the main model's inputs, SNOWPACK with a pit
on the locked winters drops from 59.8 to 57.5 (main 54.8; published similarity 56.5 vs 50.7). The audit comparison did
not favour SNOWPACK. The locked gap is the main model's (2023-24 facet layers). On open winters the main model leads
every SNOWPACK version by 10-12 (ours) and 5-7 (published) with a pit. Report: project folder
`lab/analysis/parker-fair-snowpack-2026-12-14/`.

## ADR-265 ERA5 temperature corrected hour by hour by its own temperature (quantile map); not adopted (2026-12-15)
_Renumbered 2026-12-21: written as ADR-234 on branch `claude/project-thread-g8op8c`, a number also used elsewhere._
**Context.** The outside audit's last plan item was a retrain on corrected reanalysis weather. ADR-175/176 had
already corrected ERA5 air temperature by the month's mean (whole day, then nights) and retrained twice: ties or
losses, from extra false crusts. Owner (2026-12-15) chose one cheap untried version instead of the full retrain.
**Decision.** `src/snowagent/lab/agents/era5_bias.py` (ported from the ADR-175/176 branch, temperature only) moves
each ERA5 temperature hour to the station temperature of the same rank in that month (`ta_qmap` in
`config/era5_bias.yaml`, fitted by `scripts/fit_era5_bias.py` on station winters to 2022-23, never locked or blind).
Genes in `proc_weather`, fixed and off: `proc_sw_e5ta` (off/month/qmap), `proc_e5ta_frac`, `proc_e5ta_top_c`
(the correction fades out from that ERA5 temperature to 3 K above). `max_genes` 96 -> 100. A held-out fold's own
table (`SNOWAGENT_ERA5_BIAS`) joins the prediction cache key.
**Findings.** Station-minus-ERA5 gap by ERA5 temperature (Nov-Apr): Goat's Eye 5.4 K at -25..-20 C but 0.2 K at
-3..0 C; Simpson 6.3 vs 1.0; Parker 5.7 vs 2.4 (night 0.8); Bow flat 2-3 K. Against the main model (ce78241e6f)
on open winters, Banff/Parker, without/with pits: month -1.31/-0.04/-5.41/-1.87; qmap -1.28/-0.08/-5.57/-2.18;
qmap below -10 C only -0.10/+0.06/-0.99/-0.64 (cold nights warmer -> weaker gradients -> fewer facets at Parker).
Random-winter draws 2718/5059/7331 all pick the main model. No retrain, no locked look, no site change. The
weather-correction line is closed. Report: lab/analysis/era5-cold-hours-2026-12-15/report.md (project folder).

## ADR-266 Small-hoar rule variants (owner card pick 2026-12-17)
_Renumbered 2026-12-21: written as ADR-238 on branch `claude/project-thread-26qih3`, a number also used elsewhere._
Context: held-out Banff 2025-26 loses to best SNOWPACK on the published measure because the ADR-171 small-hoar rule
turned a persistent 2-6 mm buried hoar layer from the start pit into facets. Decision: test rule off, gentler size
limits (4, 3 mm) and a new fixed gene `proc_pitsh_keep_deep_m` (small hoar deeper than this below the pit surface
stays hoar, 0 = off) on the main model, picking only on open winters (random draws 5521/3307/7740), with pits (the rule
does nothing without a pit). Result: all versions lose on our score at Banff and Parker; all three draws keep the main
model; published measure ties. Not adopted; gene stays off. Recheck on 2026-27 pits only as a check.

## ADR-267 Second opinion from the weather-driven column for pit-started runs; near-surface faceting re-tried (2026-12-19)
_Renumbered 2026-12-21: written as ADR-244 on branch `claude/project-thread-1o4oob`, a number also used elsewhere._
**Context.** Hand rewrite of the main model's rules (thread "Rewrite Carver's rules by hand", no paid API). On the open
winters, main model `ce78241e6f`, grain at the 20 scoring depths: started from a pit the model scores 0.599, on weather
alone 0.621. Where the pit-run says rounded grains (RG) and the weather-only run says facets (FC), the next pit says FC
636 times and RG 302 times (Banff); pit-run DF against weather-only FC: FC 255, DF 91. The pit start knows the
observer's call but none of the winter's gradient history.
**Decision.** Fixed genes, off: `proc_pit_second` (off/rg/rgdf/rgdfmf), `proc_pit_second_frac` (0.5),
`proc_pit_second_prob` (0 = unchanged). With a start pit the agent also runs the same genome on the case without its
pits (`runner.without_pits`); a pit-run layer of the named classes (never a crust) with at least `frac` of its
relative depth faceted (FC/DH) in the weather-only column is drawn as FC, presence capped at `prob`.
`max_genes` 96 -> 104. Not on the site: `ops.main_model` unchanged.
**Results** (composite x100, change vs main, pits mode; hide mode unaffected by construction). Prob uncapped: layer
structure +0.85..+1.46 but critical layers -1.8..-2.8 (every relabelled layer a facet weak layer): Banff -0.09..-0.36,
Parker -0.85..-1.03. Prob 0.45: Banff open +0.34..+0.58 (rgdf +0.57, 22/25 winters; grain +3.1, F1 +1.0, weak
layers 0), Parker -0.12..+0.08. Random-winter draws 5813/2947/7461 (fixed before scoring) all picked a second-opinion
version (rgdfmf, rgdf 0.75, rgdf 0.75); held-out Banff +1.03/+0.50/+0.82, Parker -1.19/+0.02/+0.31. Locked, one look,
rgdf frac 0.75 prob 0.45 fixed in advance: Banff +0.18 (11 cases better, 4 worse; 3/3 winters >= main), Parker +1.70
(6/3; 2023-24 +2.15). Published Herla similarity (ADR-029 tooling): open Banff +0.21 (13/25 winters), Parker +0.07;
locked Banff +0.13, Parker -0.84. Our score's gain is FC-vs-RG labels, which our grain agreement scores 0/1 and the
published measure gives partial credit: a tie there. **Not adopted**; recheck on 2026-27 pits (check only).
Near-surface faceting (`proc_sw_surface` on, gradient 78/50/30 K/m), weather-only Banff open: -5.6/-6.5/-7.7 (false
facet weak layers, critical -13 to -15). Closed.

## ADR-268 Warm-pack release of facets (2026-12-20, tested, not adopted)
_Renumbered 2026-12-21: written as ADR-255 on branch `claude/project-thread-66hk9n`, a number also used elsewhere._
Context: the owner picked "April and November facets" from the 20 Dec ranking of the main model's pit misses
(`lab/analysis/pit-misses-2026-12-20`). False facet layers are the largest loss in bad pits, and April and November
carry about a fifth of it. With `col_facet_persist` on, a facet element never rounds back in dry snow.
Decision: fixed genes, off by default (the main genome hash is unchanged): `col_warm_release_c` (while the
mass-weighted pack temperature is at or above it, dry facets under a smoothed gradient below
`col_facet_gradient_k_m` may round back, lifting `col_facet_persist` and `col_old_facets`), `col_warm_release_where`
(all or upper half), `col_warm_release_days` (the pack must have stayed warm that many days in a row) and
`col_warm_release_mult` (faster rounding). `max_genes` goes to 104.
Result (open winters, weather only): whole pack -0.06 to -0.37 at Banff, 0 to +0.25 at Parker (Parker April +3.4,
Banff March and April worse); upper half +0.00 to +0.01; waiting 3 to 14 days changes nothing. Runs that start from a
pit: no change. November packs are never warm enough to trigger it. Random-winter draws 9598/1150/6080 (fixed before
scoring): 0.00 to +0.05 on held-out winters. A tie, so no locked look and no site change.

## ADR-269 Surface hoar builds up over a night (2026-12-20, tested, not adopted)
_Renumbered 2026-12-21: written as ADR-256 on branch `claude/project-thread-66hk9n`, a number also used elsewhere._
Context: in weather-only runs the main model never reports surface hoar (0 layers in 943 Banff tests; pits have 257).
Cause: each hour's deposit (`col_sh_growth_m_h` times the wind and vapour terms, usually under 0.2 mm) is appended as
its own element and removed by `_tidy` (`MIN_DZ` 0.2 mm) in the same hour, so hoar only grew in rare hours with a
large deposit and was never buried at 2 mm or more.
Decision: fixed switch `col_sh_store`, off by default: deposits under 0.5 mm add up in a store that becomes an
element once thick enough; snowfall, rain, melt or strong wind empties it, and daytime sublimation shrinks it.
Result (open winters): with the trained growth rate x0.6 to x4, weather only Banff -2.5 to -12.9, Parker -2.2 to
-12.5; with pits -0.4 to -3.2. Even the slowest makes about 12 false hoar layers per real one found (Banff 222 false,
19 found; Parker 45 false, 1 found). All draws keep the main model. The switch stays off; the old behaviour, though
accidental, scores better because the weather does not tell which hoar survives burial.

## ADR-270 Experiment log, side-branch decisions on main, and a test card before each experiment (owner card pick, 2026-12-21)
Context: the ChatGPT audit of 21 Dec asked for an experiment registry and pre-registered tests. About thirty
decisions existed only on unmerged lab branches (above), and six numbers were used twice.
Decision:
- Copy the side-branch decisions onto `main` (above) and renumber the second copy of each clashing number.
- `docs/lab/experiments.md`: one row per model experiment since 1 Dec 2026, with the question, how it was judged,
  the result and whether it was adopted. A thread adds its row when the experiment ends, win or lose.
- `docs/lab/test_card.md`: a short card a thread fills in and saves to its report folder **before** scoring anything:
  the question, the change, the winters used and kept out, the random draws, the measure, the pass mark and what
  would make it fail. A result that only passes on a measure or a pass mark chosen after scoring is reported as
  "for interest".
- Housekeeping only: no model, score, site or config change, so verification numbers are unchanged.

## ADR-271 Fixes from the Antigravity code audit: locked winters named after the blind winter is dropped, frozen-fit cache key, leak-check hardening, run records, a spring pass mark (owner card pick, 2026-12-21)
Context: an outside code audit (Antigravity, 21 Dec; response `lab/analysis/antigravity-audit-response-2026-12-21/`)
found that ADR-243's guard was incomplete, and listed smaller gaps. Owner picked "items 1-4" on a card.
Decision:
1. **Locked winters (audit D1).** `loop.lab_locked_winters` names the locked test winters as the newest
   `LOCKED_SEASONS` winters *after* the blind winter and later are dropped, and refuses a set other than
   `LOCKED_TEST_WINTERS` while those are all present. Used by `loso.check_draw_pool`, `estimate_check`,
   `check_loso --exclude-locked` and the sensitivity screen (which also never screens or trains on the blind winter
   now). `check_loso`'s Python default is `exclude_locked=True`, as the CLI's already was. The analogue library and
   area checks never take a case from the blind winter. Latent until this winter's cases are built into the main lab;
   no past run was affected (the main lab holds no 2026-27 case).
2. **Blind test (D2).** Each hardness-fix group gets its own `EvalContext`, built after `SNOWAGENT_HARDFIX` names the
   file, so a frozen entry's predictions are cached under its frozen file's hash. Stored blind scores are unchanged:
   the frozen genome was only ever run with its frozen file.
3. **Leak checks (D10).** String columns are found under pandas 3 as well (`is_string_dtype`); a layer row whose
   `pit_key` the manifest does not name fails the check; a forecast hour with no availability time fails it.
4. **Run records (D11).** The main model's 3-day forecast hash covers every forcing variable over the whole run, not
   four variables over the forecast hours (`forcing_hash_scope` says so), and each issue lists all its restart pits
   (`restart_pits`; `restart_pit` kept). Past issues are still kept as issued: a pit filed after an issue does not
   rewrite it. The regional run's forcing hash reads file contents, not names and sizes. `status.json` is unchanged
   (the weather explorer reads it).
5. **Deep slab page (D3).** The single-plot percentage is labelled as a count over the same ten past winters, and
   the page no longer says every fitted number was made with one winter held out.
6. **Spring blind result, pass mark (D9), written before any further 2026-27 pit is scored.** It adds the pass mark
   to ADR-261's one official result. Models: the frozen 3 Dec main model (`process_settle-991196ba50` with its frozen
   hardness fix) against the blind test's standard SNOWPACK (the plain default genome, as stored since October), with
   the 25 Oct frozen SNOWPACK entry shown beside. Cases: this winter's Banff plot cases as issued
   (`archive/blind_test/2026-2027/scores.jsonl`), scored once after 2027-06-30. The ERA5 re-score is shown beside,
   never instead. Measure: the mean paired case composite (failures count 0), with the published measure (Herla)
   alongside. Pass mark:
   - fewer than 15 cases: **inconclusive**, whatever the sign;
   - **pass:** at least +2.0 on our score, more than half the cases won, and no worse than -1.0 on the published
     measure;
   - **fail:** -2.0 or worse on our score, or -3.0 or worse on the published measure with more than half the cases
     lost;
   - anything else is a **tie** (keep the model, read nothing into it).
   Parker keeps ADR-239's own rule; the regional deep slab reading keeps ADR-263's; every other idea is "for interest".
Not changed: the gauge-catch normalisation (D12) stays as it is, because `wx.t` is hours after as-of in lab cases
but not in site season runs, and the switch is off in the site model. The station QC look-ahead (D4) is measured, not changed: recomputing
QC with no data after each case's cut-off changes flags in 4 of 410 station-era cases, all in 2025-26 (one Bow
case where hindsight marks the stuck gauge of 25 Dec 2025 to 7 Jan 2026 and ERA5 fills it; three cases with 2-5
depth-spike hours). Same weather for every model, so it is recorded as a known caveat of claim C1.
No model setting, score or site profile changes.

## ADR-272 — Flat-lined humidity sensors are suspect (2026-12-21)
Context: the Lookout humidity sensor (Goat's Eye's only humidity source) has read exactly 100% every hour since
2026-03-23 (3,040 logged hours, still so in December 2026). Station QC checked only the range, so every hour passed
as ok. The site's Goat's Eye humidity this winter was a flat ~83% (100% at the ridge moved down to the plot), and the
lab's Goat's Eye cases in spring 2026 used it too. Found in the buried surface hoar diagnosis
(`lab/analysis/buried-hoar-2026-12-21`).
Decision: `ingest.fts360.parse_frame` marks humidity `suspect` inside any run of at least `STUCK_RH_MIN_H` = 336 h
(14 days) of exactly the same reading; a missing hour or a gap in the record ends a run. Suspect humidity is not
used (the assembler takes only QC-ok station values), so those hours take the reanalysis or GFS day-1 fill, named in
the forcing sources as before. The threshold sits above the longest believable flat runs in the archive (Simpson
Upper 101% for 240 h in Jan 2024; Bow Summit 100% for 114 h) and below the stuck ones (Lookout 3,040 h; Vulture 72%
3,940 h; Whymper, Lake Louise, Bosworth Lower). Of the stations that supply a plot's humidity, only Lookout is hit.
Effect: Goat's Eye humidity from 23 Mar to Jun 2026 and in the 2026-27 winter comes from the fill. The lab's
2025-26 spring Goat's Eye cases (a locked winter) see different humidity after the next `lab import`, for every
model alike. Flag, don't delete: the raw readings are unchanged.

## ADR-276 — Reported surface hoar beside the main model (owner card pick, 2026-12-21)
**Context.** The main model does not keep thin buried surface hoar, and three ways of putting it into the model lost
on open past winters (ADR-256 weather-grown hoar, ADR-274 hoar from reports, ADR-275 ageing). This winter the
reactive layers at Goat's Eye and Bow Summit are buried surface hoar that people reported. The owner chose to pause
model work on it and show forecasters the reported layers beside the model instead.
**Decision.** `web/reported_hoar.py` reads surface hoar statements from MIN reports within 15 km of each plot
(`obs.min_layers`, the site's report radius) and the plot's own pits (top layer SH; buried layers drawn as SH or
tagged as surface hoar). Each sighting is placed in the main model's daily profiles by mass height, like the weak
layer tracker's own layers: on the surface at the model's surface that day; buried at its depth (a pit's depth scaled
by the pit's snow depth). It is named by the last day the model's surface stood at it, and sightings within 2 days
of each other are one layer. Its depth each later day and the model's own grain there go in the tracker file
(`reported`), and the tracker page lists them and draws them as dotted lines. Buried reports with no depth are
listed, not placed. The model is unchanged; nothing is invented: every layer comes from a report, and the page quotes
the report's own words and links it.
**Limits.** Reports from other slopes up to 15 km away may not describe the plot; depths are the model's.

## ADR-280 — InfoEx local-only verification tools (owner, 2026-12-21)
**Context.** The owner may get research access to InfoEx (avalanche observations, stability tests, profiles,
persistent weak layer tracking, hazard assessments, optional weather) to check the model against professional
observations (proposal drafted 2026-12-20). His rule (2026-12-05): InfoEx reports must never be sent to AI; any tool
for them runs locally without Claude seeing the data. Whether aggregate scores may ever reach the AI assistant is
his open decision. The exact InfoEx CSV headings are not published (the help wiki only says each report table
downloads as a CSV file).
**Decision.** A separate command, `snowagent-infoex` (`src/snowagent/infoex/`), never called by the daily run, the
lab or any scheduled routine. Written and tested by the AI assistant on invented files only (`make-samples`).
- *Vault.* Records live in one folder with a marker file (`.infoex-vault.json`, kind `real`), on a macOS
  AES-256 encrypted disk image (`vault create/open/close` wrap `hdiutil`; the owner types the password into macOS,
  never into a chat). Before reading a real vault the tool refuses when: an AI coding agent's environment variables
  are present (Claude Code, Codex, Cursor, Gemini CLI and others), the command is not run from an interactive
  terminal, the folder is inside the repository or a cloud-synced folder, or macOS does not report the volume as
  encrypted. Sample vaults (kind `fake-samples`) skip those run checks, but every file in them must start with the
  FAKE SAMPLE marker line, so a real export put there is refused. `.gitignore` blocks vault markers and disk images;
  a unit test fails if any tracked CSV looks like an InfoEx table without the marker.
- *Reading.* Each record type has a list of accepted headings; the owner can add his own in the vault's
  `settings.yaml` (`columns:`). Only listed fields are loaded (`usecols`): observer names, comments and any other
  column are never held. Error messages name a file, row count or field, never a cell's value; unexpected errors
  print their type only (rich tracebacks off, since they can print local values). Dates stay as the observer's local
  calendar date: every check is by whole days and the model's daily profile is late morning local (18 UTC).
- *Places.* A vault table maps InfoEx location names to plots; otherwise records with coordinates go to the nearest
  plot within 15 km and 400 m of its height. Persistent weak layer tracking and hazard assessments without a mapped
  location apply to the Banff plots (operation-wide).
- *Checks* (model side: the public weak layer tracker files, ADR-194; deep slab flags, ADR-246; optional daily
  signal CSVs such as the instability graph): persistent weak layers found by burial date (±3 days) and grain, with
  a chance rate from shifted model dates, model weak layers InfoEx never named, and end-date differences; stability
  test failure depths against model weak layers (±10 cm), with the chance rate from how much of the column the model
  covers; avalanche days (size 2+ persistent, 2.5+ deep persistent, size 2+ natural; signal on day d against
  avalanches on d..d+1) and persistent / deep persistent problems in hazard assessments, as area under the ROC curve
  with a 90% range from resampling whole winters, and likelihood rank correlation; profiles (snow depth, observed
  persistent layers found, with chance) and weather-plot snow depth.
- *Output.* Results (summary and one-row-per-record details, with tool version, input file hashes and the model
  files' run ids) go to `<vault>/results/<time>/` only. The terminal prints nothing about them unless `--show` is
  given. `export-summary` is refused unless the owner sets `allow_summary_export: true` in the vault; even then it
  writes aggregates only (blocks with fewer than `min_cell` = 10 records suppressed, no settings, locations or file
  names) inside the vault, for him to read and move himself.
- *Blind test.* Winters after 2025-26 are left out unless the owner turns on `include_current_season` (2026-27
  records are not requested until the season ends). No InfoEx record is ever a model input or training target.
**Model files for past winters.** `scripts/build_infoex_model_files.py` runs the site's main model for each plot
and winter 2012-13 to 2024-25 as the daily update does, but on public weather alone (no pit restarts: pits may be
InfoEx records too, and weather alone is the fair test), and writes tracker and deep slab files in the layout the
checks read, with a manifest of run ids and forcing hashes. Built 2026-12-21 in the cloud (3 min 22 s, 4 workers):
48 of 52 plot-winters; Parker Ridge 2014-15 to 2017-18 fail for want of weather. 2012-13 to 2014-15 (and Parker
2012-14) run on ERA5, the rest on station weather; the two oldest end in April with their ERA5 months.
**Limits.** Headings are guesses until the first real export: `check` lists headings it did not use. The profile check is a simple layer-presence check, not
the lab's full pit score. Nothing about the model or site changes.

## ADR-288 — How sure the main model is of each layer, on the profiles page (owner, 2026-12-22)
**Context.** The owner asked to show forecasters how sure the main model is of each layer, not just one answer. The
model's own layer probability is one number for every layer (presence_confidence, about 0.55; ADR-257 found
per-layer facet confidence does not hold up), so it cannot be shown as confidence.
**Decision.** A lookup table of past outcomes, not a model output. From the main model's per-depth comparison with
every past pit (pit-misses extract, genome ce78241e6f, 20 depths per test, Banff and Parker Ridge, run from the last
pit and from weather alone), count, for the model's grain group (new snow PP/DF, rounds, facets/depth hoar, melt/ice,
surface hoar) x run type x third of the pack x part of the winter (Oct-Dec, Jan-Feb, Mar on), the share of pits that
showed each group there; thin cells are shrunk towards their parents with 30 pseudo-counts
(`snowagent.web.layer_confidence`, `scripts/build_layer_confidence.py`, `web/research-data/layer_confidence.json`).
Only open winters are counted (26); the locked test winters and 2026-27 are dropped before counting. For weak-layer
flags (FC, DH, SH) two rates by grain only: pit had the same family within 0.15 of the pack (89-93%), and a clear
weak layer with the scoring's structure there (FC 34%, DH 44%; 10th-90th percentile of single winters FC 15-55%,
DH 19-84%). The profiles page shows, for the main model only, a grey bar beside each layer (darker = the model's own
group was seen more often), the shares in the hover text and a table column, with an explanation. Layers, depths and
scores are unchanged.
**Checks.** Leave one winter out on open winters: Brier score of the share given to the model's own group 0.142 vs
0.191 for one number for every layer (Banff), 0.165 vs 0.194 (Parker); all shares said vs seen within 3 points at
Banff and within 7 at Parker (largest bins). Once on the locked winters (table counted on open winters): Brier 0.153
vs 0.217 (Banff), 0.121 vs 0.245 (Parker); said vs seen within about 4-10 points per bin (largest miss: Banff says
65%, seen 75%). Depth third and month did not sort the weak-layer rates on held-out winters and the per-layer clear
weak layer rate did worse than one number on the locked winters, so those stay one rate per grain with the spread.
**Limits.** Calibrated on the model's past mistakes, not this winter's pits; rebuild the table when the main model
changes (genome hash in the file).

## ADR-291 Spring retrain tools and a dress rehearsal (owner card picks, 2026-12-22)
Context: the owner chose "Two steps, then new blind" for the after-season retrain (plan doc "After-season retrain plan
for spring 2027"): score this winter once as issued (ADR-271), retrain on every winter to 2025-26 with 2026-27 kept
out and look at 2026-27 once, then add 2026-27 with the same recipe; 2027-28 becomes the blind winter. He then said
"Yes, start now" to building the tools and rehearsing them on 2025-26 in the cloud. Building them showed three places
that still chose test winters by date: the stability check and the named-layer check locked "the newest three
winters" of the built cases, and the hardness-fix fit skipped "2023-2024 and later". With 2026-27 built, the first two
would have locked 2024-27 and opened 2023-24, and the fit would have kept skipping 2023-26 after they joined training.
Decision:
1. Those three read `training.loop`: `lab_locked_winters` (the named `LOCKED_TEST_WINTERS`) and `blind_from()`. The
   two checks never score the blind winter and later, locked or not.
2. `blind_from()` is `BLIND_FROM` unless `SNOWAGENT_REHEARSAL_BLIND` names an EARLIER winter, for a rehearsal. A later
   or malformed value is refused, so the variable can only keep more winters out and can never let 2026-27 in.
   `drop_blind`, the training-area guard, the analogue library and the run's case filter all use it.
3. `snowagent lab spring close --season S` writes `archive/season_close/<S>.json` once (each pit's sha256 of its
   canonical record, per plot counts, a set hash); `verify` lists pits added, removed or changed since.
4. `snowagent lab spring blind-final` gives ADR-271's verdict from the blind store: paired case composites (failed or
   missing count 0), cases won/lost, per plot, the published measure from a CSV made beside it. Without the published
   measure a passing score reads "pending", not "pass". It refuses before 1 July after the winter, writes
   `final.json` once, and a `--rehearsal` must name a past winter and write outside `archive/`.
5. `scripts/spring_rehearsal.sh` runs the plan's steps 4-11 on a past winter (small rounds: plumbing, not results),
   with `scripts/spring_tools.py` for case lists, store rows and the published measure. `fit_hardness_fix.py` takes
   `SNOWAGENT_HARDFIT_GENOME` to refit on a retrain winner.
Not changed: `LOCKED_TEST_WINTERS` and `BLIND_FROM` stay as they are until the spring steps that move them, each an
owner decision with its own ADR. Rehearsal (22 Dec, cloud, 2 h 20 min, report `lab/analysis/spring-rehearsal-2026-12-22`): every step ran on
2025-26. It also showed that a pit the published measure cannot read must be left out of its mean (it was counted 0
for both models), and that the spring edit which retires the locked winters is `LOCKED_SEASONS = 0` with
`LOCKED_TEST_WINTERS = ()`: until then a check never draws them and the hardness refit never reads them, whatever
`--include-locked` says. No model setting, score or site profile changes.

## ADR-299 — Read SnowPilot profile photos in MIN reports (owner, 2026-12-22)
**Context.** Some MIN reports carry the observer's full SnowPilot profile as a photo (the program's standard 994 x 840
"graph" export); the region check (ADR-262) read only the captions. Since 2023, 85 such photos were posted within the
region box (5 this winter, 1 near a regional map spot). Older MIN photos (before about 2023) are no longer served.
Cropped or resized screenshots of the chart exist too (9 found) and are not handled.
**Decision.** Read the export by its pixels, with no vision model and no paid service (`obs.snowpilot_chart`, reader
`snowpilot-chart-1`): layer boundaries from the connector lines' left ends on the height axis (axis labels OCR'd and
fitted, so broken axes and depth-down charts work); hardness from the left edge of the blue bar against the scale's
tick marks; grain forms by exact bitmap match to a table of known glyphs (`config/snowpilot_glyphs.json`; an unknown
glyph is left empty and flagged, never guessed); grain size by the size font's known digit bitmaps, else OCR with
hyphens and points put back from the cell's own marks; moisture, density, tests, layer comments and header by OCR.
OCR uses the free `tesseract` command (optional system package; without it nothing is read and the run says so).
The observer's name column is never read. `obs.min_profiles` finds photos by the size the feed lists, fetches each
once, and writes transcription-1-shaped records (photo URL and sha256, not the photo) to
`observations/min_profiles/<season>/`; date and place come from the report where the chart has none. The output keeps
`transcriber.method = "snowpilot-chart-1"` in the same dict, but the transcription-1 pydantic model is not changed
(no data contract change); these records live in their own folder. `snowagent obs min-profiles` reads them;
`obs region-check` reads them first and compares them with the map like pits, labelled "MIN profile photo,
machine-read". Check data only: this winter's are part of the blind test and train nothing (owner 2026-12-11).
**Checks.** Against 134 earlier hand reads of the lab's SnowPilot chart images (1,055 matched layers): layer
boundaries F1 0.999, snow depth identical, grain class agreement 97% (median 98%; most differences are RG vs RGsr
naming), grain form 1,036 of 1,055 layers, hardness 1,047 (MAE 0.04 class), moisture 1,051, grain size 1,029, tests
237 of 254, every weak layer found. This winter's 5 MIN photos checked by eye: one test score misread (ECTN9 as
ECTN5), the rest right.
**Limits.** Only the standard export size; OCR slips remain in test scores and grain sizes (about 1 in 40). A
machine read is unreviewed: compare, don't score.
**Addendum (owner, 2026-12-22: "Read historical pictures in this seasons min reports").** All 681 photos in this
winter's 277 MIN reports in the region box were looked at: 22 show a pit. Most are not the standard export (phone
app screenshots, app print-outs, a field book page), so the near-spot ones were read by eye into the same record
format (`transcriber.method = "vision_model"`). The region check labels each MIN pit "machine-read" or "read by
eye" from its transcriber. Two of them were the same pits as Drive pits already in the check (and read the same).

## ADR-289 — Regional map north end: columns up to Parker Ridge and Big Bend for the live spots (owner, 2026-12-22)
**Context.** The owner asked to extend the regional map north, "Jasper should just go to Parker's": the map stops at
Parker Ridge. The named spots already reached Parker Ridge (Parker Ridge, Hilda Peak, Saskatchewan Glacier), but the
background columns stopped near 52.10 N, because the main draw keeps 18 km from the terrain box edge for the
mountain horizon, and every north-end spot took its snowfall from Bow Summit, 67-73 km away. Big Bend (FTS360, 2125 m,
3 km from the Parker Ridge plot) has a depth sensor from 2019; it reads about 1.3x shallower than the plot (the main
model's `sensor_scale_park`, ADR-181).
**Decision.** (1) A taller terrain box for the north end only (`build_region_terrain.py --north`, 51.75-52.45 N,
30 m, `data/raw/region_terrain_north`) gives full horizons; `region_columns.py pick-north` draws the usual classes
(4 heights x 8 aspects x 2 steepness x 2) between 51.95 and 52.24 N, zone `north`, 128 columns in
`region_columns_north.json`, same snowfall rule as the rest (Bow Summit's boost x wetness + height, valley cut). The
map build reads both columns files; nothing north of 52.25 N is run or drawn. (2) The daily regional run adds Big
Bend as a station (check spot and daily re-match, ADR-242) with its sensor scaled 1.3x (`station_depth_scale`), and
the 12 named spots nearer Big Bend than Bow Summit use it (`live_station` in the spot file; wetness 1 within 9 km of
the station: CaSR's cell edge there jumps 1.0 -> 1.47 over 8 km). The past-winter map keeps Bow Summit, since Big
Bend has no record before 2019 and its fixed boost did not beat Bow's.
**Evidence (training winters only).** `north_end_test.py`, 24 Parker Ridge plot pits 2019-20..2022-23, typical
depth miss: Bow Summit (today's rule) 11.0 cm, Big Bend fixed boost (1.3x sensor, leave one winter out) 12.1 cm,
Big Bend re-matched half-way to that winter's sensor so far 9.7 cm (better in 3 of 4 winters, tie in 2022-23).
Another thread's check (`lab/analysis/region-north-valley-2026-12-22`): a boost fitted to the raw sensor (0.8) wrecks
the plot pits (11.9 -> 37.5 cm) and the GHCN Parker Ridge snow course (7.1 -> 28.9); fitted to 1.3x the sensor
they stay (12.2, 6.9). This winter the live Parker Ridge spots ran 8-18 cm below the unscaled Big Bend and Coleman
sensors (20 Dec).
**Limits.** 24 pits in 4 winters is a small check. The 1.3 scale was set from Parker plot pits vs the sensor. The
first daily run after this change fetches the season's forecasts again for the new Big Bend point (one-off).
Research preview, decision support only.

## ADR-311 Forecast snowfall shortfall: diagnosis, fixes tested (none adopted), forecast-check spike filter and "days the forecast called" (owner go 2026-12-22)
**Context.** The daily forecast check (ADR-223) reported day-1 forecasts giving 42 of 69 cm on this winter's snow
days. Owner asked why, using past winters (2026-27 is blind: no pits used, nothing chosen on this winter).
**Method.** `scripts/forecast_snowfall/diag.py`: archived GFS 00 UTC runs Nov-Apr 2021-26, Bow Summit, Goat's Eye,
Simpson, 2,627 issues; the main model (ce78241e6f) runs to the issue on measured weather, then 72 h five ways: raw
forecast (as the site), the measured weather itself (sensor hidden, a perfect forecast), measured weather with the
forecast's water, a time-lagged mean of three runs' water, and forecast water x the plot snowfall gene. Scored against
the despiked depth sensor (`analyze.py`, `fit.py`). Test card written before the last three winters were scored
(lab/analysis/forecast-snowfall-2026-12-22/test-card.md).
**Findings (day 1, 371 sensor snow days).** Sensor 4,042 cm; raw forecast 1,640 (41 %); perfect weather 2,982
(74 %); measured weather + forecast water 1,451 (36 %). Forecast water on gauge snow days 2,313 vs 4,007 mm measured.
In the fair direction (days the forecast itself called 5 cm+) the forecast gave 1,711 cm and the sensor 2,056 on
day 1, and 1,800 vs 1,714 on day 3: close. So the "half" is mostly storms the single forecast run under-calls or
misses, plus about a quarter of the sensor's snow-day rise that no precipitation-driven run explains even with the
measured weather (sensor jumps on snow days beyond the gauge water: wind, gauge catch, choosing days by the rise).
Colder forecast temperatures add a little snow (fluffier), they do not cause the gap. HRDPS this winter (side look):
same pattern; Simpson's HRDPS cell is dry (ADR-226 note) and the 18 Dec storm water was short.
**Fixes (pass mark: day 1-3 mean depth-change error >= 0.05 cm better and >= 4 of 5 winters).** Plot snowfall gene on
forecast water: 3.671 -> 3.655 cm, 4/5 winters, snow-day catch 1,640 -> 1,784 cm: fails the size mark. Per-plot
factor picked leave-one-winter-out (Bow 0.8-0.85, Goat 0.95-1.05, Simpson 1.1-1.15): 3.653, 4/5: fails. Lagged
three-run mean: worse in 5/5 (day 1). None adopted; the site is unchanged. Depth sensors favour raw water even where
gauges see 1.5-1.8x more (the model makes 0.68 cm per gauge mm, the sensor 0.59).
**Check fix.** Bow's sensor read 2.21 m for a day three times in 2022-23 and passed station QC; the forecast check
(not the model, whose forcing is already despiked) would count each as a 140-186 cm snow day. The check now despikes
the sensor (`despike_hs`, seeded with the first day's median) and also reports the days the forecast called 5 cm+
with what the sensor got. No model or site change; this winter's numbers are unchanged by the filter.
## ADR-277 — Heat flow by grain type (owner card pick, 2026-12-22; tested, not adopted)
**Context.** The 22 Dec literature review found that the column model gives every grain type the same thermal
conductivity for its density (Sturm et al. 1997), while measured depth hoar conducts about 0.05 W m-1 K-1 against
about 0.09 from that formula at 250 kg m-3 (Dutch et al. 2022). A base that conducts less should hold more of the
temperature difference and leave less to drive false facets higher in the pack, the main model's largest loss.
**Decision.** Fixed genes `col_cond_fc_mult` and `col_cond_dh_mult` (block `col_switches`, default 1 = unchanged)
multiply the conductivity of facet and depth hoar elements in `column.element_conductivity`, used by the heat
conduction step and the surface balance. `max_genes` 96 -> 98. Test card written before scoring
(`lab/analysis/grain-conductivity-2026-12-22/test-card.md`).
**Result (open winters, main model ce78241e6f, no retrain; Banff weather-only / from a pit, Parker the same).**
DH 0.55: +0.16 / +0.10 / -0.32 / -0.08. DH 0.55 + FC 0.75: -0.12 / -0.13 / -1.19 / -0.28. DH 0.40 + FC 0.60:
-0.68 / -0.35 / -1.64 / -0.65. FC 0.75: -0.16 / -0.22 / -1.02 / -0.22. False facet layers at Banff weather-only
fell as expected (527 -> 512 with DH 0.55, 464 with FC 0.75) but found ones fell too (669 -> 666, 650) and grain
agreement dropped with any FC change. All three random draws (1237, 8452, 4096) keep the main model. Pass mark not
met; no locked look; genes stay at 1. Not adopted.

## ADR-278 — The start pit as a noisy reading: second opinion from the weather-only run (owner go-ahead, 2026-12-22; passes, off by default)
**Context.** Idea 2 of the 22 Dec literature review: a pit is one noisy observation (Schweizer et al. 2006), yet a
from-a-pit run takes its grain calls as given. A 19 Dec branch test relabelled pit-run rounded layers as facets where
the same model on weather alone had facets; it gained on our score and tied on the published measure.
**Finding.** Offline blend of the main model's two stored forecasts per case (from a pit, weather-only), with tables
of what the next pit showed learned leaving the scored winter out. Only one cell passes 50 %: a pit-run layer of
fragments, rounds, melt forms or ice where the weather-only run has facets is facets in the next pit 54-76 % of
the time. Doubting the pit-run's weak layers loses at Parker. The 19 Dec published-measure tie was an artefact: the
relabelled layers were given presence 0.45 and `herla.pred_r` drops layers under 0.5, so they were scored as missing.
**Decision.** `process.second_opinion` (modes `proc_pit_second` off/rg/rgdf/rgdfmf, `proc_pit_second_frac`,
`proc_pit_second_prob`) with the new `proc_pit_second_keep`: the relabelled layer is drawn as rounding facets (FCxr),
keeps its presence and is classed as ordinary snow (`Lyr.extra["not_weak"]`), so no weak-layer count changes. All
four genes fixed, default off: saved genome ids are unchanged. `max_genes` 98 -> 104. Test card written before
scoring; the keep version was added after the first our-score results and before any published-measure score, and
that is recorded on the card.
**Result (main model ce78241e6f from a pit, no retrain; rgdfmf, frac 0.5, keep on, run in the model).** Open
winters, our score: Banff 66.33 -> +0.57 (22 of 25 winters), Parker 67.72 -> +0.09 (11 of 17). Published measure
(x100): Banff 61.99 -> +0.71 [+0.40..+1.01] (20 of 25), Parker 60.96 -> +0.47 [-0.22..+1.13] (12 of 17). Draws
9187 / 4194 / 7331 (offline versions) all picked it; held-out Banff +0.81 / +0.58 / +0.52, Parker -0.05 / -0.03 /
+0.18. One planned look at the locked winters (offline version, tables from open winters): our score Banff +0.42
[+0.14..+0.70], all three winters up, Parker +1.63 [+0.35..+2.98]; published Banff +0.33 [-0.47..+1.06], Parker
+0.67 [-0.78..+1.97]. Weak layers found and false: unchanged by construction. Weather-only runs: unchanged.
**Status.** Passes its pass mark. The lab default stays off.
**On the site (prepared 2026-12-22 for the owner's merge decision).** `config/site_main_model.json` carries the rule
(`proc_pit_second` rgdfmf, frac 0.5, keep on; genome 7ab692eacb, the lab's tested entry; ce78241e6f moves to
`site_main_model_previous.json`). `ops.main_model.step_season` lets the snow-free run carry on past the first pit as
the weather-only column and `site_rows` applies `process.second_opinion_layers`, the same function the lab agent
calls. A relabelled row is `FCxr` with flag bit 4 and without bit 2; the weak layer tracker (`weak_layers.Row.kind`,
`sk38_class`) and the deep slab check (`deep_slab._persistent`) do not count it as a persistent layer. Real-data
check, site run with and without the rule: Goat's Eye 2022-23 810 of 8,074 stored layers relabelled, Simpson
2021-22 489 of 9,381, Bow Summit 2022-23 636 of 5,851; no other field of any row, no depth and no deep slab answer
changed. Runs with no start pit, the regional map and standard SNOWPACK are untouched. Cost: one more column run
per plot season. Not tried: retraining with it on.
Report: `lab/analysis/pit-noisy-reading-2026-12-22/report.md`.

## ADR-341 — Reported surface hoar on the regional map, found by date (owner card pick, 2026-12-22)
**Context.** The regional map shows none of this winter's buried surface hoar, the reactive layer in the owner's pits
and in MIN reports (0 of 18 statements, ADR-262). The cause is the column model: it does not keep thin buried
surface hoar, and growing it from weather, adding it from reports and ageing it all lost on open past winters
(ADR-256, ADR-273, ADR-274, ADR-275). ADR-276 shows the reported layers beside the model at the plots; the map had
nothing. This winter the hoar was reported across the whole map (Cory Pass, Sunshine, Bow Summit, Parker Ridge).
**Decision.** Display only, the model is unchanged and nothing is invented.
- `region_live.day_surfaces`: with every saved nowcast profile the live run stores, for each day since 1 October,
  how far below the surface that day's surface lies (from the elements' ages, which the model already keeps;
  `surfaces`, `surfaces_from` in `spots.json.gz`; an added field).
- `web/region_hoar.py` writes `reported_hoar.json` beside the live spot file each run. Sightings: MIN reports near
  the spots (`archive/min_region`, text and captions, `obs.min_layers`), the owner's pits and SnowPilot charts in
  MIN photos (`observations/transcriptions`, `observations/min_profiles`; SH layers and layers tagged surface
  hoar). Each is dated at its nearest spot: hoar on the surface by the last day before 2 cm of the snow now on it
  had fallen; hoar buried at a depth by the day whose surface lay that deep at the time (the report's depth as a
  share of its own snow depth when given; "about"). Dates within 3 days across the region are one layer, named by
  its most common date. For every spot the file gives the depth now of that day's surface, the model's grain just
  under it and the distance to the nearest report of the layer.
- `web/region.js`: under "This winter", one "Colour by" choice per reported layer (depth now), crosses where it was
  reported (report text on hover, link on click), spots with no report within 15 km faded, a dotted line in the
  spot's profiles and a table of the layers with their reports.
**Limits.** The line is where that day's surface lies in the model, not proof the hoar formed or survived at the
spot: surface hoar varies with wind, sun and trees over tens of metres. Depths carry the map's snow depth error
(typical miss 18 cm against this winter's pits). A day's surface in a merged element is approximate (ages are
mass-weighted on merging). MIN reports arrive with the daily region check, so a report can be a day late. 2026-27
reports and pits are shown and used as a check only; nothing is trained or tuned on them.

## ADR-352 — Chance of a big snow day from the GEFS ensemble (owner card pick, 2026-12-22)
**Question.** ADR-311 found that single forecasts under-call or miss storms. Does an ensemble give a useful chance?
**Check.** GEFS 00 UTC (31 members, 0.5 deg) against the despiked depth sensors, November-April 2021-26, Bow Summit,
Goat's Eye, Simpson, 2,627 forecasts, each winter held out in turn; test card written first. Chance = logistic fit per
plot and day on the share of members reaching W mm. No pits used; 2026-27 looked at only on the side.
**Result (Brier skill over each plot's usual rate).** 15 cm+ in a day: day 1 0.194 (4 of 5 winters above 0), day 2
0.173 (5 of 5), day 3 0.113 (5 of 5): passes. 30 cm+ over 3 days: 0.071 but only 3 of 5 winters: fails, not shown.
**The ensemble does not beat one run.** The same calibration on the single GFS run scores 0.165 over days 1-3 against
0.160 (difference -0.005, 95% -0.042 to +0.029). Two continuous versions tried after seeing this (ensemble average,
and with GFS) score 0.168: also ties. The gain is having a calibrated chance at all, not the 31 runs.
**Limits.** Day 1: when it said 30% or more, 23 of 53 days were big; 22 of the 69 big days had been given under 5%.
**Decision.** Show the test-card version for the 15 cm day on the Today page, in November-April, at the three plots
checked; Parker Ridge says "not checked". GEFS is used, as the owner picked, and is a new source (README section 6).
No model, profile or forecast depth changes. Report: `lab/analysis/storm-chance-2026-12-22/report.md`.

## ADR-307 Tak Falls (Yoho) as a score-once new-site test of the main model (owner, 2026-12-22)

Context: the owner picked "Tak Falls (Yoho)" on a card (2026-12-22) for a clean, score-once test at a plot no model
has seen. The Tak Falls study plot (51.498 N 116.496 W, about 1790 m, valley floor below Takakkaw Falls) has about
130 pits in the archive (SnowPro files and transcribed charts, 1997-2026) that no training run, promotion check,
hold-out or blind test ever scored. It has no station; Bosworth Lower (FTS360, 2210 m, 10.6 km ESE, snow depth from
May 2021) and Bosworth Upper (ridge wind) are the nearest, and neither has a precipitation gauge.

Decision:
- Site code `TAK`, plot recipe `config/tak_falls.yaml`, lab `config/lab_tak.yaml` (data root `data/lab_tak`, area key
  `tak`). Temperature, humidity and snow depth from Bosworth Lower, wind from Bosworth Upper, precipitation from ERA5
  every hour; every factor 1.0 and the snowfall gene is Bow's (`plot_snow_mult` fallback), so nothing is fitted to
  the site. Station winters 2021-22 to 2025-26; ERA5 seasons from 1999-2000 (the 1996-99 pits print 1560 m, a
  lower spot). 190 cases (103 three-day forecasts, 87 next-pit). Corrected by ADR-353: Bosworth Lower's temperature
  and depth start in November 2015 and only its humidity in 2021, so the 2016-17 to 2020-21 cases ran on it too.
- First setup (decided before scoring): Bosworth's temperature and humidity moved down 420 m to the plot by the usual
  lapse rate, as for Parker Ridge and Bald Hills.
- Variant `config/tak_falls_asis.yaml` / `config/lab_tak_asis.yaml` (area `tak_asis`), added after the first
  scores: Bosworth values as measured, the rule the Banff labs use. It differs from the first setup in that one
  switch only. Because it was chosen after seeing the first scores, it explains them; it is not a clean second test.

Results (main model vs snowpack-era5-fix vs copy-last-pit; scores x100, paired, 90% range resampled by winter):
- First setup, with pits: our score 52.7 vs 48.0 (+4.7, +2.6..+6.5) vs 46.6; published measure (Herla) 51.3 vs 51.5
  (-0.2, -2.4..+1.5), a tie. Weather-only: our score 42.6 vs 32.4 (+10.2); published 40.2 vs 37.9 (+2.3, +0.2..+4.2).
  The 2021-26 sensor winters lose on the published measure (-7.0 with pits, -5.5 weather-only): the main model makes
  false melt layers (a third of its snow with pits, 62% weather-only, against 2% in the pits). Moved down 420 m,
  Bosworth gives the valley floor -4 to -8 degC winter means and up to a quarter of winter hours above 0 degC.
- Variant (values as measured), with pits: our score 54.2 vs 47.3 (+6.9, +5.0..+9.0) vs 46.7; published 54.3 vs
  52.2 (+2.1, +0.5..+3.7). Weather-only: our score 45.6 vs 32.7 (+12.9); published 44.6 vs 41.0 (+3.6,
  +2.0..+5.1). Sensor winters: published +2.6 with pits (-4.1..+7.0), -0.6 weather-only (tie).
- Weather-only runs in ERA5-only winters are about a third too shallow (about 1.0 m against pits of about 1.5 m).

Consequences: no prediction, score or site change; Banff, Parker and the blind test are untouched. The lapse-rate
move of a pass station to a valley-floor plot is a known weak point for any new site. Decision support only, not an
avalanche forecast.

## ADR-340 Research page "Latest updates", written by the daily update (owner ask 2026-12-22)
**Context.** The owner (2026-12-22): "set up a schedule where every day the site is updated with new changes,
developments, adjustments, genome etc so that people reading it have the most recent info". The research notes
page (ADR-189) is hand-written and falls behind between site PRs; the daily update already runs every morning and
already publishes the site.
**Decision.** A "Latest updates" section (`#updates`, second in the page's links) rendered by `web/research.js`
from `web/research-data/updates.json`, one entry a day, newest first. The daily update writes the day's entry after
the build (docs/operations.md step 4c) rather than a second schedule: one run, one publish. The run writes the items
in an academic register (precise, quantitative, published sources cited author-year in the text and listed in full in
the day's `references`) from main's changelog, the day's lab reports and its own checks (owner, 2026-12-22: academic
wording on the site); `snowagent.web.research_updates` validates them (pydantic: kinds, verdicts, length, reference
length, and a refusal of decision numbers, hex ids, gene keys and file names, which are internal identifiers); each
item may name its lab report folder in `source`, kept in the file but not shown and fills in the main model from `config/site_main_model.json`: its name,
its lab genome id (first 10 characters, as the site's data files carry it), the settings fingerprint the genome
picture shows, and, when the genome differs from the last entry's and the old one is the one kept in
`site_main_model_previous.json`, each changed setting with its plain label from `docs/lab/genome_labels.json`.
A first entry with no earlier one counts the model as changed when it was chosen that day. Re-running a day
replaces that day's entry; earlier days are never rewritten. Only the daily run writes the file after this PR's
seed entry, so merging main into the daily branch does not conflict.
**Simplest options rejected.** Generating the entries from the changelog text alone: the changelog is written for
developers, and lab results that were not merged (most failed ideas) are not in it. A separate page: the research
page is where readers already look.
**Status.** Page and data only; no model, score or data contract change.

## ADR-360 — A likely hardness range for each layer on the profiles page (owner, 2026-12-22)
**Context.** The page draws one hand hardness per layer. The owner queued showing a likely range. An earlier test
learned ranges per grain type and depth on training winters: on held-out winters they did no better than a flat one
step either side, and the centre needed no shift.
**Decision.** Show a fixed range of one hand hardness step either side of the main model's value, cut at F and I, for
the main model only: a thin line across each layer, the hover text and a table column. With it goes the share of past
pits that fell inside, by the model's grain group (`hardness` in `web/research-data/layer_confidence.json`, built by
`scripts/build_layer_confidence.py` from the ADR-288 inputs). Layers, hardness values and scores are unchanged.
**Checks.** Main model genome ce78241e6f, 41,552 depth points, 26 open winters, from a pit and weather only. Inside:
91.2% overall; rounds 95.1%, new snow 93.0%, facets and depth hoar 90.8%, melt forms and ice 81.9% (ice alone 71% of
102 points). Surface hoar has 24 points, so its rate is mostly the overall one. Single winters, 10th-90th percentile:
84-96%. Leave one winter out, said against seen: Banff 91.1 / 92.0%, Parker Ridge 91.2 / 87.5%. One look at the locked
winters 2023-26: Banff 86%, Parker Ridge 83%, so the page says so. Nothing was chosen from that look.
**Limits.** The earlier "9 in 10 for every grain type" does not hold for melt forms and ice; the width stays flat and
the lower rate is shown instead. The counts are from ce78241e6f; the ADR-278 genome changes some grain labels under a
pit but not hardness. Rebuild when the main model changes.

## ADR-365: groups of similar snowpacks on the regional map (2026-12-22)

Context: the "This winter" view of the regional map shows about 150 named slopes, each with its own profile. The
owner asked for spots with similar snowpacks to be grouped so the map reads faster. Horton, Herla and Haegeli (2025,
doi:10.5194/gmd-18-193-2025) cluster simulated profiles by profile similarity to form forecast regions.

Decision: `snowagent.web.region_groups` groups the named slopes by their modelled profiles at each daily build and
writes `live/groups.json` (now and each forecast step). A light version of the published method: profiles are cut
into 20 slices of their own height holding grain-class shares; slices are compared with a grain similarity table
simplified from Herla et al. (2021, doi:10.5194/gmd-14-239-2021); structure and snow depth (`min/max`) are mixed
0.7 : 0.3; average-linkage clustering, 3 to 6 groups by best silhouette; forecast steps keep today's group count.
No dynamic time warping (all spots are runs of one model, and the build must stay cheap: under a second). Groups
are numbered thinnest first and carry a plain-word summary, a depth range and a typical (most central) spot. The
page offers them as one more "Colour by" entry plus a short table; nothing else on the map changes and the default
view is unchanged. Settings were fixed before the check below and not tuned on it.

Check (test card written first, `lab/analysis/region-groups-2026-12-22/test-card.md`): past-winters map
(combined_v4, weekly profiles, main model ce78241e6f, weather-only) grouped every week of 2014-15 to 2022-23; 193
located field pits matched to their nearest spot; 91 pairs of pits in the same week at different spots at least
2 km apart. Pit-to-pit likeness (same measure) of same-group pairs 0.755 against 0.722 for different-group pairs:
gap +0.033 (95% range over winters -0.029..+0.113, shuffle p = 0.70). Baselines on the same pairs: same zone and
height band -0.093; same model depth class +0.040 (p = 0.34). The pass mark (gap above 0 at p < 0.05 and at least
the zone-and-band baseline) is NOT met: the pits cannot show that the groups carry field meaning. Most pits sit at
three plots, so the test has little power. Exploratory, not pre-registered: pair by pair, model likeness and pit
likeness correlate weakly (Spearman 0.35, range over winters -0.08..+0.62).

Consequences: the groups are labelled on the page as a summary of the model's own output, not checked against
field pits. They add no layer, property or probability (principle 1) and no model, score or verification number
changes. Data contract: one new optional file `live/groups.json`; `index.json` and `spots.json.gz` are unchanged,
and the page works without the file. Decision support only, not an avalanche forecast. Recheck when this winter's
pits away from the plots allow a stronger test.

## ADR-371 — Goat's Eye humidity while Lookout is stuck: Simpson Lower, then Stanley Lower (owner queue item, 2026-12-22)
Context: Lookout is Goat's Eye's only humidity source and has been stuck at 100% since 2026-03-23. Since ADR-272 the
site uses the GFS day-1 fill instead. That fill is far too wet: at the sensors that stand at plot height, GFS moved
to their height reads up to 26 points high on average over Nov-Apr. The lab does not even take a fill: it keeps a
`suspect` reading when no station is `ok`, so its Goat's Eye cases still carry the stuck 100%.
Test (weather only): every source was moved to the height of four stations with a humidity sensor at plot height
(Simpson Lower, Bow Summit, Stanley Lower, Bosworth Lower) and compared with the measured value, never with its own.
Ranked on Nov-Apr 2021-23, re-measured on 2023-26. Mean hourly error in humidity points, Simpson Lower against GFS:
Bow Summit 14.0 / 17.7 then 12.5 / 16.6; Stanley Lower 8.1 / 26.0 then 9.0 / 23.4; Bosworth Lower 12.1 / 18.2 then
14.4 / 17.9. Stanley Lower also beats GFS at all three plots it can be tested at. Simpson Upper loses to GFS at Bow
Summit. Stanley Lower and Bosworth Lower have no GFS point of their own: the Simpson and Bow Summit points stand in.
Whymper and Bosworth Upper follow Lookout's good winters best (error about 5 points), but they are ridge stations:
keeping the dew point and warming the air down to plot height makes a ridge station read 3-27 points too dry at a plot.
Decision: `rh: [lookout, simpson_lower, stanley_lower]` for Goat's Eye, and Stanley Lower's height (1930 m) in
`station_elevation_m`. Both stations are already downloaded daily. A repaired Lookout takes over again by itself.
The GFS fill stays as the last resort. A new recipe key, `rh_from`, counts the two stand-ins only from 2026-09-15, in
the site forcing and the lab import alike. Without it the lab's Goat's Eye winters 2014-15 to 2017-18, 2024-25 and
the gaps of others would swap ERA5 humidity for Simpson Lower and move every stored score; with it past winters are
unchanged. Spring 2026 (from 23 March, a locked winter) therefore keeps the stuck reading in the lab.
Effect on scores (Goat's Eye cases of open winters, main model / best standard SNOWPACK, our score x100). 24 cases
2021-23, Simpson Lower against the GFS fill: from a pit +0.0 / +1.6, weather-only -0.2 / +0.1, so the main model is
level. The ridge chain (Whymper, Bosworth Upper) scored higher there, so a rule was written first and both were run on
31 unused cases of 2018-21: ridge chain against Simpson Lower -0.2 / +2.4 from a pit and -0.3 / +3.3 weather-only. The
rule required the main model not to fall behind, so Simpson Lower stays. SNOWPACK does prefer the drier air; whether
the plot is drier or the dry air offsets another error is open. This winter's weather-only run: main model depth
within 0.1 cm; SNOWPACK also buries a surface hoar layer on 18 December. Past winters' lab weather is identical.
Limits: no humidity sensor has ever stood at the Goat's Eye plot, so its true humidity is unknown; the evidence is
that plot-height stations predict each other better than the fill or a ridge station does. The same evidence says
Lookout moved to plot height is probably too dry too; it stays first so past winters do not change.
Report: `lab/analysis/goat-humidity-2026-12-22/report.md`.

## ADR-353 Tak Falls as a live plot, with Bosworth's temperatures as measured (owner, 2026-12-22)

Context: the owner queued "add Tak Falls as a live plot, with its temperature setup fixed" after the score-once test
(ADR-307). There, Bosworth Lower's temperatures moved down 420 m to the plot by the lapse rate made a valley floor
where cold air pools too warm, and the models drew melt layers the pits do not have.

Decision:
- **A fifth plot, from a recipe file of its own.** `config/site_tak_falls.yaml` (layout of `config/new_sites.yaml`).
  Not added to `plot_forcing.yaml` or `new_sites.yaml`: the labs hash both. `web.build.NEW_SITE_FILES` maps each plot
  outside Banff to its file; `NEW_SITE_PLOTS` is its keys.
- **Station values as measured.** A recipe file with `stations_as_measured: true` keeps temperature and humidity at the
  station's height in `baseline.assemble` (and in the daily forecast check). Only Tak Falls sets it; every other plot
  is moved as before. The reanalysis fill is still shifted by its mean offset to the station, so it follows.
- **Weather.** Bosworth Lower (2210 m, 10.6 km) for temperature, humidity and snow depth; no gauge, so ERA5
  precipitation (live season: GFS day-1), factor 1.0. Station winters from 2016-17; earlier winters with pits (2000-01,
  2001-02, 2003-04, 2009-10 to 2013-14) on ERA5 alone with the neutral transfer. The 1996-99 pits (a spot at 1560 m) are
  left out. Site code `TAK`; the main model uses Bow Summit's snowfall setting there, as in ADR-307.
- **Forecasts.** GFS and HRDPS at `tak_falls_plot` go to `archive/forecasts/tak_falls/{gfs,hrdps}`, not to
  `new_sites/`: a run is complete only with every point of its folder, so a second point there would have marked Parker
  Ridge's archived runs incomplete, and HRDPS runs older than 45 days could never be completed. This season's runs are
  backfilled here (GFS from 14 September, HRDPS from 7 November, the oldest still published).
- **Public reports** (MIN) are searched near Tak Falls as well.
- **Nothing is fitted to the plot**, and its pits stay out of training. The as-measured setup was chosen after seeing
  the ADR-307 scores, so the past pits do not test it. The 2026-27 pits are the first clean check, on both scores,
  against best standard SNOWPACK; nothing is tuned on them.

Correction to ADR-307: Bosworth Lower's temperature and snow depth start on 13 November 2015, not May 2021 (humidity
does start in 2021). The sensor winters are 2016-17 to 2025-26. Main model against best standard SNOWPACK on their 74
cases (x100, 90% range resampled by winter):
| Setup | With pits, ours | With pits, published | Weather-only, ours | Weather-only, published |
|---|---|---|---|---|
| Moved to the plot's height | +3.1 (0.0..+6.9) | -2.8 (-7.5..+1.2) | +10.2 (+7.2..+12.8) | -1.9 (-5.0..+0.6) |
| As measured | +8.9 (+5.6..+12.8) | +3.1 (-0.8..+6.4) | +17.0 (+14.1..+19.3) | +1.3 (-0.7..+3.4) |

The scores over all 190 cases are unchanged. The ADR-307 recipe files keep their old comment, since they are the files
that were scored.

A fault found while building this winter: the snow depth plan despikes a station's whole record, and at Bosworth Lower a
reading stuck in June 2026 made the rule reject every later one, so the plot would have run on forecast precipitation
alone (61 cm on 22 December against 91 cm at the sensor). `baseline.snow_depth.snow_depth_plan` now tries the season's
readings alone when the whole record gives no plan. Seasons that had a plan are unchanged, by construction.

Check (this change's build, nothing tuned):
- 2026-27 to 22 December: standard SNOWPACK 88.8 cm and the main model 90.8 cm, Bosworth Lower 91 cm; no Tak Falls pit yet.
- Past sensor winters, standard SNOWPACK against 37 plot pits: 22 cm too shallow on average with pit updates (30 cm in
  the free run), grain-class agreement 0.44, hardness error 1.1 steps. The plot holds more snow than Bosworth's sensor
  reads. A depth scale would be a separate, tested change; it is not made here, since it would be fitted to these pits.
- The weather inputs of the other four plots are identical before and after (season hashes, 2024-25, and Bow Summit
  2005-06).

Decision support only, not an avalanche forecast.

## ADR-402 — Regional map: open slopes facet like forest spots (owner queue item, 2026-12-22)

The regional map slowed faceting 2.5x (`col_facet_gradient_k_m` 29.95 against the main model's 11.98) wherever tree
cover in the 210 m square is under half (set 2026-12-06 on the facet share of the pack, on an older main model). The
map-blend test of 22 December found the map draws rounded grains where pits show facets over 9.6% of the depth and
220 crusts against the pits' 168. Looked at by spot, the rounded-for-facets error sits at the open-slope pits (22% of
the depth at away pits at 2250 m and up) and the extra crusts at the base of the pack.

Test card written first (`lab/analysis/map-grain-crust-rules-2026-12-22/test-card.md`). 183 Parks field pits,
2015-16 to 2022-23, the map column at each pit's spot and day (`scripts/region_terrain/rule_fix_pits.py`), settings
chosen leaving each winter out. Layer-type match (`obs.region_check.compare_pit`):

| Setting | All | Away | Plots | Winters better | Map crusts near a real one / false |
|---|---|---|---|---|---|
| Map as drawn (2.5x) | 65.7% | 58.0% | 70.3% | | 99 / 121 |
| 2.0x / 1.5x | 67.7% / 69.3% | 61.2% / 64.4% | 71.5% / 72.3% | 8 of 8 | 97 / 108, 91 / 94 |
| No slow-down | 72.6% | 69.7% | 74.3% | 8 of 8 | 90 / 74 |
| x0.75 / x0.5 (added after the first table) | 72.8% / 72.8% | 69.7% / 69.0% | 74.6% / 75.1% | 8, 7 of 8 | 87 / 69, 85 / 63 |

No slow-down was picked in every fold: +6.9 points (+3.9 to +10.3 resampling pits), weak layers found 283 against 264,
false ones 47 against 75, depth unchanged. Crust settings tried alone (faster breakdown, more rain or a longer warm
spell at the crust gate, more refrozen water) all removed real crusts about as fast as false ones and none passed.
The learned guess of the blend test scores 71.8%.

One check on this winter's 12 pits (live map rerun at their 6 spots, same forecast weather): 68% as it is, 82%
without the slow-down; weak layers found 13 and 14 of 15; crusts drawn 8 and 4 (1 real).

Decision: `open_slope_genes` in `config/region_live.yaml` is empty, so the live map's open slopes use the main model's
faceting setting. The hook stays. The main model, the plots and their verification numbers are unchanged. The
past-winters view of the map (`region_columns.py`, combined_v4) still holds runs made with the slow-down until that
batch is rerun. Caveat: the gain is largely more facets drawn, and the error the other way (facets where pits show
rounded grains) rose from 6.4% to 8.3% of the depth.

Decision support only, not an avalanche forecast.

## ADR-420 — What changed since the last pit, counted from the model's first profile (owner, 2026-12-22)
**Context.** The owner queued a view of what the model says has changed at each plot since its last pit: depth, hardness,
new facets, weak layers going away. The change score of 22 December gave the main model skill on all four at Banff. It
compared the forecast with the pit. The site shows a run that restarts from the pit, and on the first day the model
redraws parts of a pit its own way: the learned hardness fix shifts hardness by up to a step, the second opinion
(ADR-278) and the small-hoar rule (ADR-171) relabel layers. None of that happened to the snow.
**Decision.** `web/since-pit.js` compares the main model's profile with its own first profile after the pit, following
snow by the water below it. The profiles page gets a card with four rows, the Today cards one line (depth and hardening).
Each row carries how often it held at the next pit, counted by `scripts/build_since_pit.py` with the same JavaScript
(`web/research-data/since_pit.json`). No layer, model or score changes.
**Checks.** 408 Banff and 92 Parker Ridge pit pairs of open winters, main model; 95 Banff pairs of six winters with models
rebuilt without them (draws 4416 and 8823, their own hardness fixes). Share of the snow where the next pit agreed:

| Line | Banff | Banff, hidden winters | Parker Ridge |
|---|---|---|---|
| Depth, average miss | 8.4 cm | 7.8 cm | 12.5 cm |
| Harder by half a step or more, where said / where little change said | 70 / 27% | 64 / 28% | 75 / 31% |
| Facets in snow since the pit, where drawn / elsewhere | 60 / 15% | 40 / 15% | 68 / 14% |
| Facets in the pit's own snow, where drawn / elsewhere | 55 / 41% | 50 / 48% | 69 / 35% |

Against a guess from grain, depth, date and gap alone (other winters), hardening adds 5 to 12 points at Banff and 3 to 14 at
Parker Ridge (90% ranges), facets in new snow 5 to 32 and 1 to 32. Facets in the pit's own snow add nothing at either.
Weak layers: once the first-day redrawing is taken out, the model drops 1 of 495 Banff pit weak layers, so it cannot say one
has gone. The skill in the change score was the small-hoar rule: thin pit surface hoar was gone at 25 of 37.
**So the page** calls depth and hardening reliable, facets in new snow less so (not proven at Parker Ridge, where there is
no hidden-winter test), states that facets in the pit's snow are no better than a guess, and lists the pit's weak layers
as assumed still there. Softening, rounding, depth hoar growth and grain amounts are left out. Tak Falls borrows the
Banff rates and says it is untested.
**Limits.** Pits differ from spot to spot, which lowers every rate. The Banff and Parker Ridge columns are winters the
model learned from; the page uses the hidden-winter rates for hardness and facets at Banff. Rebuild with the main model.

## ADR-437 — Reported surface hoar on the profiles page, and placed right across a pit restart (owner list, 2026-12-23)
**Context.** ADR-276 lists reported surface hoar on the weak layer tracker page and ADR-341 on the regional map. The
profiles page did not show it. Checking the plots first found two faults in ADR-276's placement. (1) A layer was
followed by the water below it, straight through a restart from a pit. The restart replaces the column, so the
number then meant other snow: at Bow Summit the 7 December layer went from 17 to 4 cm down on the day of the
9 December pit while snow was falling. (2) A public report's depth with no snow depth was dated by the model's surface
at that depth: "down 40" at Bow Summit on 8 December became "about Nov 6", at the model's base.
**Decision.**
- Across a restart a layer keeps its share of the snow depth, the way a pit's depths are already scaled.
- A public depth with no snow depth joins the dated layer within 8 cm or 20% (the map's rule), else it is listed
  without a line or a date.
- A pit layer its observer dated ("Jan 24 SH") keeps that date (`lab.services.named_layers.parse_tag`); it was
  dated by depth.
- The tracker file gives each layer's mass height per restart (`mass`), so `web/reported-hoar.js` finds it in any
  main model profile, forecasts included. The profiles page draws it as a dashed line and lists the reports in a card.
- No layer, model or score changes. Public reports and the project's pits only.

**Check.** Layers dated by observers in two pits in a row (any kind, open winters, main model, extracts of ADR-420): where
the layer lay in the second pit against each way of carrying it over, depth below the surface.

| Rule | Mean miss, 24 layers | Median |
|---|---|---|
| Same water from the ground (before) | 8.0 cm | 5.1 cm |
| Same depth below the surface | 8.3 cm | 6.4 cm |
| Same height above the ground | 5.8 cm | 5.1 cm |
| Same share of the snow depth (chosen) | 4.6 cm | 2.0 cm |

Share against depth, 26 layers with the 2 that have no later run, whole winters resampled: 3.5 cm better (90% range 2.0
to 4.0). This winter, looked at once and not used to choose: a pit on a Bow Summit slope on 12 December had surface hoar 55 cm
down, and the model's 7 December layer is now 49 cm down that day (33 before).
**Limits.** 24 layers from 6 winters, crusts and facets included, few of them surface hoar. A report from another slope
may not describe the plot. The tracker's own model layers (ADR-194) were still matched by water across a restart; see ADR-438.

## ADR-438 — Weak layer tracker carried across a pit restart by share of the snow depth (2026-12-23)
**Context.** The tracker (ADR-194) follows the model's own layers, dates them and measures three days of new snow by
the water above the ground. A restart from a pit replaces the column, so the difference in water between the pit and the model
read as new snow, or hid it. ADR-437 fixed this for reported layers only.
**Decision.** The tracker uses ADR-437's rule: across a restart a height keeps its share of the snow depth. This applies to
matching layers, their burial dates and the three-day new snow. In the three days after a restart a layer's load is the
new snow since, not the change in the slab's water. `weak_layers.SeasonMass` holds the rule for both modules.
Tracker version `weak-layers-3`; same file format.

**Check.** Published main model files, winter 2025-26 and this winter to 22 December: 18 restarts at Bow Summit, Goat's
Eye, Simpson and Tak Falls. A display check; nothing was fitted.

| | Before | After |
|---|---|---|
| Three-day new snow against the model's own precipitation input, 54 days after a restart, mean miss | 44 mm | 9 mm |
| Those days on the same side of the 25 mm storm slab line as that precipitation | 54% | 74% |
| Date at an observer-dated pit layer's height, 18 layers, mean miss | 15.8 days | 11.7 days |
| Same, median | 10.0 days | 10.5 days |
| Date of the tracked layer nearest an observer-dated layer, 15 layers, mean miss | 32.5 days | 35.0 days |

The new snow is clearly better: 15 false storm slab days go and 6 missed ones appear. The dates are not: by height, 8 layers
improve and 7 get worse, and of the nearest tracked layers 3 improve and 6 get worse. The date rule is kept so that model layers and
reported layers on the same page use one rule, not because it dates layers better.
**Limits.** Mostly one winter. Many layers change name near a restart. Seasons and plots without a restart are unchanged.
No layer, model or score changes.

## ADR-482 — Reported surface hoar beside the model's facets on the weak layer page (owner list, 2026-12-23)
**Context.** The weak layer page lists surface hoar people reported (ADR-276, ADR-437) and, in another table and in
the season chart, the model's own weak layers. A reader had to match the two by depth by hand.
**Decision.** The reported section draws both for the chosen day on one depth axis: reported layers on the left, the
model's facets, depth hoar and surface hoar on the right, reported depths dotted across. The table says which model
layer each reported layer lies in, or the model's grain there and the distance to the nearest weak layer. Crusts are
left out. The logic is in `web/weak-beside.js`; the tracker files are unchanged, so there is no new daily step.
**What it may claim.** The page states the share of the day's snow depth that the model's weak layers fill, because thick
weak layers match many depths by chance (pit breaks fell in them no more often than random depths, ADR-194). It says that
a match does not mean the model found the hoar, that the model's dates are rough after a pit, and that a run restarted
from a pit carries that pit's own layers, so the two are then not independent.
**Limits.** Display only: no skill was measured, and no layer, model or score changes. Reports can come from slopes up to
15 km away.

## ADR-440: Past-pit reliability on the regional map (2026-12-23)
**Question.** The map draws one answer per layer. How often is it right, and does that depend on the place?
**Data.** The map's own column (setting since ADR-402) at 154 Parks field pits, December to April 2015-16 to 2022-23, 45 of
them away from the study plots. Copies of a pit, and pits with grain types on under half their depth, are left out. No
locked winter and nothing from this winter.
**Decision.** Beside each layer the page shows how often past pits had the same layer type where the map drew it: a count
by layer type and third of the pack, each cell weighed by its pits and borrowing 3 pits from its parent. Crusts are
counted as right when the pit had one nearby. The map can be coloured by the depth-weighted value, and "Past pit checks"
shows where the pits were and how each did. Display only: no layer, depth or model setting changes.
**Held out by winter.** Squared error of the stated chance 0.1765 against 0.1997 for one overall number, better in 8 of 8
winters. Away from the plots alone the gain (0.011) has a 90% range from -0.004 to +0.022. Stated against seen: 70% and
68% away, 71% and 75% at the plots. Pits in the lowest, middle and highest third of the stated value matched 64%, 77%, 77%.
**Not by place.** Adding height, tree cover, aspect or part of the winter gave no gain (ranges span zero), so the number is the
same everywhere. Height results are shown separately with ranges: below 1,900 m 65% (17 pits), 1,900 to 2,250 m 79% (11),
2,250 m and up 63% (17), where the table states about 10 points too much.
**Changed after the first scores.** Cells were first weighed by depth, which hid that wet surface snow was right at 0 of 24
pits; and the half-depth rule was added. All three runs are in the project's analysis folder; none changes a decision.
**Limits.** The model was trained on the plots' pits of these winters. Most pits below 1,900 m are at one site. No pit north of
52 N was used. This winter's map uses forecast weather. Rebuild (`scripts/build_map_reliability.py`) with the map.

## ADR-474 — What to check when you dig: name the model's most doubtful layers (owner list, 2026-12-23)
**Context.** The owner asked for a daily note per plot of what to look for when digging, listing the layers most likely
wrong. The confidence bars (ADR-288) hold much of this, but a reader has to hover every layer to find it.

**Decision.** `web/what-to-check.js` names up to three layers of the main model's profile whose chance of being wrong is
at least 25%, from counts of past pits (`snowagent.web.what_to_check`). A drawn layer is wrong when the pit has no layer of
its grain group centred within 15% of the pack and another group at its centre. The chance is counted by grain group,
then thickness, third of the pack, run type and part of winter, each shrunk to the one before by 30 layers. Crusts and
buried surface hoar the model leaves out are listed where at least 25% of pits had one. No layer, model or score changes.

**Check.** Main model 7ab692eacb, 870 Banff and 201 Parker Ridge pits of the open winters, each winter named from the
others. Pass marks were written before counting, for the three highest chances of each profile with 5 or more layers:

| | Named three wrong | Rest wrong | Gap (90% range by winter) | Over the 3 thinnest | Over the 3 lowest bars |
|---|---|---|---|---|---|
| Banff, weather alone | 30% | 12% | 18.0 (14.8 to 21.4) | +9.6 (7.4 to 12.0) | +2.0 |
| Banff, from a pit | 28% | 10% | 18.0 (15.2 to 20.9) | +9.3 (7.0 to 11.6) | +0.3 |
| Parker Ridge, weather alone | 30% | 10% | 20.0 (13.0 to 28.4) | +11.1 | +0.8 |
| Parker Ridge, from a pit | 26% | 11% | 15.1 (9.5 to 21.8) | +5.8 | -2.2 |

All marks passed (gap 15 or more, clear of 0; 80% of winters; 3 or more over the thinnest; said within 7 points of seen).
The 25% cut was added after that look, because always naming three named sound layers too. With it, named layers were wrong
49% (weather alone) and 40% (from a pit) at Banff against 12% and 11%, and 53% and 39% at Parker Ridge against 10% and 11%;
the said chances were 50%, 41%, 50% and 42%. 22% to 41% of profiles get no named layer.

**Limits.** The ranking is hardly better than the ADR-288 bars; the gain is a plain list with a rate for the layer itself.
The model learned from these winters, so live rates may be worse. About 6 in 10 wrong layers are not named. The counts are
of the model before ADR-450 switched three small rules off. Tak Falls has no past test and the card says so. The left-out
rates swing from 0% to over half from winter to winter. Another kind of snow is not a weaker layer.
Files: `lab/analysis/what-to-check-2026-12-23/` in the project folder.

## ADR-470 — The regional map's daily numbers are kept as issued (2026-12-23)
**Context.** The owner asked (23 December list, item 10) that the map's daily numbers be saved as they are issued, so spring
scoring is fair. Each daily run redoes the whole season with that day's station-matched snowfall (ADR-242), and the live files
are git-ignored and overwritten. Kept so far: the current layers and depth of each spot (ADR-262, from 21 December, written by
the region check, which is allowed to fail) and the deep slab reading (ADR-263). Lost each day: the forecasts, the
instability and persistent-slab numbers, the day's snowfall factors, the station check and the day surfaces.
**Decision.**
- `update build` writes one record per full regional run, `archive/region_live/<season>/issued/<nowcast hour>.json.gz`
  (`ops/region_issued.py`), never rewritten: the run header with its settings, and per spot the nowcast and every forecast
  step. Layers are stored by column without rounding. A record that cannot be written is a warning; the map still publishes.
  About 90 KB a day in December.
- 19 runs published from 7 to 22 December were recovered from the replaced commits of the `site` branch, which GitHub
  still served (`scripts/recover_region_issued.py`). They are the files the site showed, not reruns; each names its
  commit. The two older snapshots (21 and 22 December) hold the same layers and depths and stay as they are. The map's
  live run was first published on 7 December, so there is nothing earlier.
- **Which record counts:** the first run of each UTC day. Later runs of a day are kept but not scored.
- The region check (ADR-262) now takes both depth and layers from what the map showed. It used the depth of today's
  rerun, and a weekly rerun profile could win over the one shown that day. A profile shown within 24 hours goes first;
  a rerun is used only where nothing was kept, and is labelled.
**Limits.** Records from 7 to 14 December carry no run id or hashes (added by ADR-232). Day surfaces start with the first
build after ADR-341. The sheet of reported surface hoar is not kept: it follows from the day surfaces and the archived
reports. The recovered deep slab file of 20 December is not added to the ADR-263 set, which starts on 21 December. Check only:
no model, setting or page changes, and nothing trains on these records.

## ADR-444 — Mark where the last pit's stability tests broke on the profiles page (owner list, 2026-12-23)
**Context.** Building pit test breaks into the model did not raise its score (2026-12-22), but break locations do
repeat for about a month. The owner asked for them on the profiles, as an observation.
**Decision.**
- `web/pit-breaks.js` takes the last pit with a stability test on file and places each break (the lab's own rule for what
  counts as one, `lab.services.stability.parse_test`) at its share of the pit's snow depth in the model's first profile
  after the pit, then follows it by the water below it. Across a restart from a newer pit without a test it keeps its
  share of the depth (ADR-437).
- If that pit's tests did not break, nothing is marked. Marks stop 30 days after the pit.
- The marks never appear without the past repeat rate, on the card and in the hover text. No layer, model or score
  changes.

**Check.** Past pit pairs of open winters (extracts of ADR-420), breaks up to 30 days old whose next pit recorded a break:
372 breaks, 203 pits, 23 winters, four plots. Share with a break of the next pit within 10 cm; chance is the same spot
against up to ten pits of the same plot in other winters, within 21 days of the season. Depths scaled by the snow depths.

| Place looked at in the next pit | Hit | Chance |
|---|---|---|
| The mark as drawn, scaled by snow depth | 45% (90% range 41 to 51) | 31% |
| The mark's depth, not scaled | 42% | 30% |
| Height above the ground written in the first pit | 50% | 28% |

The mark leads chance by 14 points (9 to 20, whole winters resampled). By plot: Bow Summit 56 v 33%, Parker Ridge 41 v
30%, Simpson 38 v 28%, Goat's Eye 37 v 30%. The measured height does better than the mark by 5 points (2 to 8), so the
card shows both; the mark stays with its snow, because the profile it is drawn on has settled.
**Correction.** The 54% against 29% of 2026-12-22 is not like for like: the 54% allowed a further 10% of the height for
settling and the 29% did not. With the same 10 cm for both it is 50% against 29%.
**Limits.** Rates count only next pits that recorded a break. Carrying a mark across a newer pit was not tested on breaks.
Tak Falls was not tested, and the card says so. Older SnowPro files have no test result in the site's data, so those
winters show no mark.

## ADR-456 — Two tougher bars beside every score (owner list, 2026-12-23)
**Context.** SNOWPACK is not the hardest thing to beat. A simple guess built from other winters' pits ties the model from
weather alone on the published measure, and a real pit up to two weeks old scores about 60 (studies of 2026-12-22).
The owner asked for both beside every score.
**Decision.**
- `lab/training/bars.py` scores two bars on the cases of every competition, promotion check and winter test: *the usual
  pit* (most common grain and median hardness per tenth of the height and month, other winters of the same area; the
  settings of the study, not tuned again) and *an earlier real pit* (the newest of the same plot, 1 to 14 days before,
  layers certain, depth within 10 cm). Leads are paired case by case, on our score and on the published measure
  (ADR-237) where R is installed, with 90% ranges from resampling whole winters.
- Reporting only. No pass rule, pick, training round or score changes, and the module is outside the prediction-code hash,
  so no cached prediction is lost. A failure is reported beside the check and never stops it.
- The usual pit never learns from the scored winter, a locked winter or the blind winter. A check's kept-out winters are
  not opened. Cases of the blind winter get no bars until its season is closed.
- The research page shows the bars on the nine winters hidden from the rebuilt models. They were not run on the locked
  winters: that would be a new result there, which is the owner's call.

**Check.** The module gives the studies' averages on the open winters: usual pit 50.0 / 57.9 at Banff and 41.6 / 55.8 at
Parker Ridge (our score / published), earlier pit 60.6 and 65.4 on our score (studies: 60.5 and 65.7, which also counted
second-newest pits). New: the earlier pit scores 61.1 and 60.1 on the published measure.
Rebuilt models on winters hidden from them, Banff, 118 forecasts with an earlier pit:

| Lead over the earlier real pit | Our score | Published |
|---|---|---|
| From a pit | +5.7 (+2.5 to +9.1) | +1.7 (-0.1 to +4.0) |
| Weather only | +3.0 (-0.3 to +5.9) | -1.5 (-6.7 to +3.7) |

So the finding that the weather-only model is closer to the next pit than an earlier pit is (65.4 against 60.5) comes from
winters it trained on; on hidden winters it is within chance.
**Limits.** The earlier pit can be newer than the forecast's start, so it measures agreement between observers, not a
forecast. Nine winters, Banff only; Parker Ridge has 6 such forecasts.

## ADR-452 Spring 2027 pass rules: one list of every check on the 2026-27 pits, with the marks still missing (owner list pick, 2026-12-23)
**Context.** The 21 December audits found about ten ideas "waiting for spring pits", two sets of blind scores and no
single place saying what each planned check must show. ADR-261 and ADR-271 fixed the official blind result, ADR-239
the Parker switch and ADR-263 the deep slab reading, but three later checks had no pass mark: Tak Falls' snowfall at
1.30 (ADR-382 follow-up, which said "write the pass mark first"), the after-season retrain's one look at 2026-27
(ADR-291) and the Tak Falls plot setup (ADR-353). Owner picked "write the spring blind-test pass rules now, before any
2026-27 scores come in" (sixth list, item 9).
**Decision.** `docs/lab/spring_pass_rules_2026-27.md` is the record. It copies the existing marks unchanged and adds:
1. Scores as issued are official wherever a forecast was saved on its day. A check that must be rerun counts its
   first complete run on the closed pit set, built under the lab's time rules; a rerun needs a proven fault and both
   results are reported.
2. Tak Falls snowfall, 1.30 against 0.956 on the site main model at the season close, at least 5 pits: weather-only
   our score +2.0 or more with over half the forecasts better; weather-only published no worse than -1.0; from a pit
   neither measure worse than -0.5; and the model's depth on pit days closer to the pits' depth. All four, else it
   stays 0.956 and the question is closed.
3. Retrain one look: the step-one winner against both the frozen 3 December model and the site main model at the
   close, Banff plots, at least 15 forecasts from a pit. Pass: from a pit +1.0 or more on our score with over half the
   differing forecasts better and published no worse than -1.0; weather-only no worse than -1.0. Fail: -1.0 or worse
   on our score from a pit or -2.0 or worse published against either. Otherwise a tie; only a pass leads to the
   promotion check and a merge ask.
4. Tak Falls plot setup (main model against best standard SNOWPACK there): reported beside; only a published loss of
   3.0 or more with over half the forecasts lost relabels the plot's page and reopens the setup.
5. Tak Falls forecasts, live after the freeze, do not count in the official blind result.
6. The parked ideas (ADR-229, 230, 233, 236, 238, 266, 267) run once as one batch at fixed values listed in the file,
   for interest only; 3.0 or more ahead on both measures with at least 5 pits earns a new test card on past winters,
   nothing more. The list shuts at the season close.
7. Order: season close; official blind result first, on or after 1 July 2027; the fixed-rule checks; lab cases and
   re-scores; the for-interest batch; baselines; step-one retrain and its look; promotion check; then 2026-27 joins
   training.
**Not changed.** No code, model, score or site data. The marks of ADR-239, 261, 263 and 271 stand as written. Two
2026-27 plot pits (9 and 11 December) had been scored before this was written, as ADR-271 already records; no
2026-27 pit or score file was read to write it.

## ADR-450 — Main model: wind packing, the hoar growth rule and dry-on-wet faceting switched off (owner, 2026-12-23)
**Context.** The main model's rules were adopted one at a time since November, each tested against the model of its day.
Some could have stopped helping once later rules were on. The owner asked (list of 22 December, item 3) to switch each
rule off in turn and drop any that no longer help.

**Test.** Design and pass marks were written before scoring (`DESIGN.md` in the analysis folder). Main model 7ab692eacb
and 27 versions, each with one rule at its off or neutral value and nothing retrained. Past open winters only; the locked
winters 2023-26 and the 2026-27 pits were not used. Banff and Parker Ridge, on weather alone and from a pit, our composite
x100. Stage 1: all 27 on a fixed random half of the Banff cases (441 of 877) and all 203 Parker Ridge cases; a rule is a
candidate when switching it off does not lose on the mean of its cells and no cell's 95% range is wholly below zero.
Stage 2: the candidates together on every open case, the published (Herla) measure, and random-winter picking with draws
2545, 2085 and 4620 fixed beforehand.

**Result, stage 1 (off minus main, mean of cells).** Three candidates: wind packing +0.08 (Banff weather-only +0.21, from a
pit +0.10, no Parker Ridge case changes), hoar growth rule 0.00 (6 of 1,288 scored forecasts move), dry-on-wet faceting 0.00
(10 move). Every other rule loses when off: facets by hours -4.7, Parker Ridge snowfall -3.5, Parker Ridge sensor scale
-0.8, hardness fix -0.8, small pit hoar -0.5, facet split -0.4, pit-start settling -0.4, rain or snow phase -0.3, second
opinion -0.2, warm-pack switch-off -0.2, crust breakdown -0.2, fragments rule -0.2, slow faceting -0.2, base merge -0.2,
young-facet confidence -0.1, facets persist -0.1, crust gate -0.1, rounding -0.1, and melt merge, depth hoar at the base,
pit facets, ground cooling, crust-side boost and melt-forms-stay-crusts between -0.02 and -0.05.

**Result, stage 2 (three off, all open cases).**

| Test | Our score | Published measure |
|---|---|---|
| Banff, weather alone (877) | +0.34 (+0.19..+0.49), ahead in 8 winters, behind in 1 | +0.08 (-0.11..+0.28) |
| Banff, from a pit (877) | +0.13 (+0.04..+0.23) | +0.01 (-0.12..+0.12) |
| Parker Ridge, both (203) | 0.00 | 0.00 |

Held-out winters of the three draws, Banff, our score: weather-only 0.00, +0.32, +0.45; from a pit -0.02, +0.08, +0.28.
Adding the crust-side faceting boost to the three fails: Parker Ridge weather-only -0.62 on the published measure.

**Decision.** The owner chose to drop the three (card, 23 December). `config/site_main_model.json` sets `proc_sw_wind`,
`proc_sw_hoar` and `proc_sw_wet` to off; id 7152a43151, was 7ab692eacb, kept in `config/site_main_model_previous.json`. The
rules' code and genes stay in the lab. With `proc_sw_hoar` off, surface hoar growth follows the column model's own rule.
The hardness fix file is not refitted.

**Limits.** A small gain on our own score and a tie on the published measure; the main effect is a simpler model. The other
settings were trained with all rules on, which favours keeping a rule, so the near-zero rules above may still be idle. The
open winters were used to build the rules; the 2026-27 pits are the clean check. The frozen blind-test model is unchanged.
Files: `lab/analysis/rule-switch-off-2026-12-22/` in the project folder.

## ADR-466 — When each layer formed, and why, on the profiles page (owner list, 2026-12-23)
**Context.** The owner's list asks to show when each layer formed and what weather caused it. The weak layer tracker already
dates weak layers, but its dates had only been shown to be mixed (ADR-438), so they were checked before showing more.
**Check.** Test card written first. Main model 7152a43151, as the site runs it, open winters, Banff plots: 139 layers dated to the day
by observers, 80 pits, 18 winters. A pit layer's top is found at its share of the snow depth; its date is the last day the model's
surface stood there. Compared with even snowfall since the first lasting snow, and with the model's date at that share and day of
year in other winters.

| Snow | Layers | Median miss | 80% within | Even snowfall, median | Other winters, median | Even snowfall minus model, mean (90% range) |
|---|---|---|---|---|---|---|
| Before the first pit | 20 | 1.5 d | 9 d | 11.5 d | 6.5 d | +7.5 d (2.7 to 12.5) |
| Older than the last pit | 91 | 8 d | 17 d | 9.5 d | 8 d | +1.8 d (0.1 to 3.9) |
| Newer than the last pit | 28 | 11 d | 17 d | 8.3 d | 3 d | -1.2 d (-3.5 to 1.7) |
| Weather-only runs | 139 | 7 d | 14 d | 9.3 d | 7 d | +3.2 d (1.9 to 4.5) |

Dated crusts: air above 0 degC or 1 mm of rain within a day on 31 of 36 days (86%), against 53% of all days.
**Decision.** `web/layer-dates.js` lists the main model's layers with a burial date by those marks: "about" a day before the first
pit (up to 20 December, the last tested date), a range of 14 days either side later on weather alone, 17 days either side for
snow already there at the last pit (never later than that pit), and no date for newer snow. Each layer also gets the weather of the
time its grains took their form: warmth and rain for crusts, the temperature gradient and air temperature for facets. Grains already in
the pit are said to be so. No layer, model or score changes; no new daily step.
**Limits.** After a pit the ranges are no better than the date that depth usually has in other winters, and the page says so. "Before
the first pit" was not a group named on the card. Reasons for facets and rounds are the model's rules, not checked against pits.
Parker Ridge and Tak Falls were not checked. Files: `lab/analysis/layer-dates-2026-12-23/` in the project folder.

## ADR-490 — A one-page plot summary to print (owner list, 2026-12-23)
**Context.** The owner's list asked for a one-page plot summary that prints for the field. The Profiles page prints over
many pages, relies on hover text, and loses its meaning without colour.

**Decision.** `web/plot-sheet.html` draws one page per plot (`?site=` for one) in the browser, from the files and the rule
modules the Today, Profiles and Weak layers pages already use (`since-pit.js`, `reported-hoar.js`, `pit-breaks.js`). It
always shows the main model's latest profile, not a chosen date. Every layer is written out beside its bar, so a black and
white print is readable. Hit rates are printed beside the lines they belong to, with the rate elsewhere. The sheet prints
the experimental label, the run, genome, code and forcing ids and the pit used, and a boxed warning when the numbers are
over 36 h old or the site has data warnings. No layer, number, rate or claim is new.

**Limits.** The weak layer tracker is a daily file, so its depths can be a day older than the profile; the sheet prints its
date. A very full sheet gets smaller type (down to 6.5 pt) to stay on one page.

## ADR-521 — A daily check for stuck, jumping, silent or drifting sensors (owner list, 2026-12-23)
Context: the daily update reports a station that stops sending, but not a sensor that keeps sending wrong values. Lookout's
humidity stood at 100% from 23 March 2026 and was found by hand in December. Station QC marks single bad hours for the
models; nobody is told.
Decision: `ops.sensor_health.check_sensors` runs in `update build` from October to May on the 26 sensors the site's plots
read (temperature, humidity, snow depth, precipitation gauge), using only hours up to the run. One finding per sensor:
silent (48 h without a value while the station reports); stuck (same value for 24 h temperature, 36 h humidity, 96 h
depth; humidity near 100% after 72 h if the other stations dried out, else 14 days); snow depth jumped by 50 cm with no
other depth sensor moving, standing now or at some hour of the last day; gauge stuck or running away (the rules of ADR-113,
ADR-240 and ADR-182, decided on the record so far); humidity too wet (a quarter of the hours below -10 °C in 30 days at
least 8 points above ice saturation); temperature off (21-day difference to the other stations over 3 °C from the same time
of year in at least 3 earlier winters, and still so in the last 5 days). Findings go to status.json as data notes and to the
build result's `sensor_health.summary_line`. A warning is a sudden fault of a plot's first-choice sensor that QC lets
through; everything else is a note. No data, forcing, model or score changes.
Replay: every morning (13 UTC), October to May, 2016-17 to 22 December 2026, 2,515 mornings. Lookout's humidity: flagged 4
days after it stuck, in March and again in October 2026. Bow Summit's depth at 2.21 m (the sensor's own height): 20 of 25
spells of 6 h or more, the missed ones 8 h or shorter except one in March 2026 on a deep pack. Runaway gauges (ADR-182): Big
Bend from 19 October 2024 (began on the 16th), Sunshine from 29 March 2024 (began on the 26th). Stuck Bow Summit gauge
(ADR-113, ADR-240): all three spells, but 18 days into the first one, because the rule waits for 10 cm of new snow.
Also flagged, and confirmed by looking at the readings: Sunshine's depth at 1.9 m for about half of each day, 1 November to
mid December 2025 (the models' own filter had dropped it); Sunshine's temperature about 8 °C too warm in the morning sun,
April-May 2024; Tangle Ridge's temperature about 4 °C colder since autumn 2023; dead or frozen channels at Big Bend,
Bosworth Lower, Sunshine and Simpson Lower. Judged false: Bow Summit temperature on 2 mornings of March 2019 (cold valley
air); Sunshine depth on 16 December 2025 is a real storm on top of a faulty sensor.
New finding: Bow Summit's humidity reads too wet in every winter since 2021-22. At -15 to -20 °C its 90th percentile was
75-82% in the seven winters before and 86-100% since; Simpson Lower stayed at 79-84% throughout. It is Bow Summit's only
humidity source. Nothing is changed here: a correction would alter the lab's cases and needs its own test.
Limits: thresholds were set on the same record as the replay, so the false-flag count is not an independent test. A humidity
sensor drifting dry, a slow depth drift, wind sensors (no plot uses them) and summer are not covered. A temperature offset
that lasts three winters becomes the new normal.

## ADR-514 — The regional map's raw weather is kept as issued (owner list, 2026-12-23)

The map's RDPS and HRDPS extracts sat only in `data/interim`, and the Datamart drops runs after about 7 weeks (on
23 December the oldest still served was early November). A later test of the winter could not use the weather the map
had, and a fresh container silently filled the older days from GFS.

- `update fetch` keeps each run once it reaches the hours asked of it (72 h for the newest three RDPS runs, 24 h
  otherwise) in `archive/forecasts/region/<rdps|hrdps>/`, gzipped with its file provenance, never rewritten.
- A kept run is copied back when the extract is missing. This changes the daily map only where it would otherwise
  have lost the higher-resolution days.
- Values are stored to 6 significant figures (relative difference at most 5e-6), which halves the size: about
  0.2 MB a day, roughly 50 MB for a whole winter.
- GFS is not kept (every run stays on the public AWS archive). Station readings are already in `archive/fts360`.
  The numbers the map showed are kept separately (ADR-470).
- A run is not rewritten when spots are added later. Runs before 2 November lack only the Big Bend station check
  spot, added on 22 December.

## ADR-405 — Forecast snowfall from a blend of weather models (owner list item 15, 2026-12-23)

The main model's 3-day forecasts give too little snow on snow days because single forecast runs under-call storms
(ADR-311); a storm boost (ADR-226), per-plot factors and lagged runs (ADR-311) did not pass. This tests blends of
different models. Test card first (`lab/analysis/forecast-blend-2026-12-22/test-card.md`); truth is the despiked depth
sensor at Bow Summit, Goat's Eye and Simpson; no pits; each winter scored with fits from the other winters.

- GEFS 31-member average against one GFS run, 2021-26: miss 0.9 / 2.2 / 3.1 % lower on days 1 / 2 / 3, false
  5 cm calls 29 -> 37. Fails the 3 % mark.
- Nine models from the Open-Meteo Previous Runs archive (GFS, ECMWF, GDPS, RDPS, HRDPS, ICON, ARPEGE, UKMO, JMA), Jan
  2024 to Apr 2026. "1 day back" is hours 24-48 of a forecast (the site's HRDPS day), "2 days back" hours 48-72 (the
  site's GFS day); hours 0-24 are not in the archive. Plain average: 3.3 % lower miss than HRDPS at 24-48 h, 6.8 %
  lower than GFS at 48-72 h, 3 of 3 winters each, fewer false calls. Median the same; top-3, fitted weights and the
  four North American models alone are no better.
- Stage 2 (`scripts/forecast_blend/stage2.py`): 1,308 issues through the main model with the water of hours 24-72
  swapped; the average scaled per plot to the GFS total of the other winters. Hours 48-72: miss 3.08 -> 2.82 cm
  (-8.3 %, 3 of 3 winters, all plots), false calls 25 -> 11, share of snow-day snow 0.29 -> 0.36: passes. Hours
  24-48 in place of HRDPS: miss -10 % and false calls 35 -> 11, but snow-day share 0.52 -> 0.40: fails the card.

Decision (owner, 2026-12-23, "Build it for day 3"): the main model's forecast at Bow Summit, Goat's Eye and Simpson
takes the precipitation of hours 48-72 from the plain average of the nine models, scaled per plot to the GFS total of
the three test winters (0.963, 1.072, 1.313; `config/forecast_blend.json`). HRDPS stays for 0-48 h; weather other
than precipitation is unchanged; standard SNOWPACK forecasts are unchanged. `ops.model_blend.fetch_blend` stores the
models' hourly precipitation once a day from the Open-Meteo forecast API (README section 6 source) under
`archive/forecasts/model_blend`; with no file of the day, or fewer than five models covering the hours, the forecast
keeps GFS water and says so. Each forecast records the models, the scale and the file hash under
`weather.day3_snowfall`. Differences from the test to watch in the daily forecast check: the live fetch takes each
model's newest run on the morning of the issue day, so the lead is 48-72 h, a little longer than the archive's
48-54 h. Limits:
under three winters, all of them check winters; Parker Ridge and Tak Falls untested; 15 cm days at 48-72 h are still
missed (1 of 37).

## ADR-545 — The column model's hourly loop runs compiled, with identical numbers (owner's eighth list, item 11, 2026-12-23)

Training, checks and rule tests spend nearly all their time stepping the lab's column model in Python (about a second a
winter). Test card first (`lab/analysis/fast-column-2026-12-23/test-card.md`); open winters only.

- `lab/agents/fastcol.c` repeats `column.run_hours` with `ColumnExt` or `process.ProcessExt`, every switch included.
  `column.simulate` uses it; the site's and the regional map's runs (`run_hours`, read hour by hour) stay in Python.
- Same numbers to the last bit, not nearly: the C code keeps numpy's order of operations and pairwise sums, calls
  numpy's own `exp` loop and scipy's own `dgtsv` through their function pointers (a C library's `exp` differs in the
  last bit for about 1 value in 20), and is built without fused multiply-adds.
- Python stays the reference and the fallback. The compiled copy is used only while the hash of the live reference
  functions equals `fastcol.REFERENCE_SHA`, so a rule changed on a branch, or replaced by an experiment script at run
  time, runs in Python by itself with the right answer. Also Python: story and scorecard, no C compiler, a failed
  self-test, a computer where a first made-up run is not identical, `SNOWAGENT_FASTCOL=off`.
- No new dependency: compiled with the computer's own C compiler on first use, kept in `~/.cache/snowagent`. numba would
  have added a large package and could not promise numpy's `exp`.
- Two slow steps around it: a case's hours are read a column at a time (`hours_from_table`, same validated records), and
  the tougher bars (ADR-456) read only the last day of weather, the only part they use. The second opinion (ADR-278)
  builds its weather once per case instead of once per genome.

Changing a rule: edit the Python, match `fastcol.c`, run `scripts/check_fastcol.py`, then set `REFERENCE_SHA`.

Results (cloud, 4 cores):

- Main model on every open-winter case (877 Banff, 203 Parker; weather-only, and from the pit where there is one):
  2,083 of 2,083 runs identical in every element, grain and note. 90 random genomes over all switches and ranges of the
  process and column families: 639 of 639 identical.
- The main model scored again (genome 7152a43151) reproduces the scores stored on 23 Dec: 1,080 cases, both modes, all 48 score columns.
- One simulated winter 1.0-1.4 s -> 11-15 ms (about 90 times). A whole scoring run on 48 Banff cases: one genome 64 ->
  15 s weather-only and 68 -> 19 s from a pit; twelve genomes at once, as a training round, 334 -> 17 s.
- Repeated after main gained the start pit's second grain type (ADR-504, `Column.code2`), on that day's main model
  (ADR-506): 2,083 of 2,083 and 696 of 696 random runs identical, second types and their marks included; stored scores
  reproduced exactly again.

## ADR-506 — Main model: the hardness fix keeps the step under facets (owner's call, 2026-12-23)
**Context.** The learned hardness fix (ADR-177) works layer by layer and flattens the step between a facet or depth hoar layer
and the layer under it. Four ways to bring it back were tried on 20 December (ADR-250) and tied or lost by up to 0.1 on our
score, which judges a weak layer's structure in the pit only. A new measure, the strict slab score, asks the forecast itself
to draw the weak layer weaker than a firm slab (20 cm or more on top, 4F or firmer). On it the main model found the layers
but drew only a third of them as weak from a pit.

**Rule.** `proc_hardfix_step: split`. Where the model drew a facet or depth hoar layer at least one hand-hardness step softer
than the non-faceted layer under it and the fix left less, both layers move half the shortfall. No layer is added, removed or
relabelled. Lab and site share the code (`hardness_fix.keep_steps`).

**Test.** Pass marks written before each run. Open winters only; the locked winters 2023-26 and the 2026-27 pits were not
used. Eight versions on all open cases (split was the best balanced), then split alone, once, on hidden sets B and C (six
winters) with rebuilt models and hardness fixes that never saw them.

| Split minus unchanged (90% range) | Strict slab score | Our score | Published measure |
|---|---|---|---|
| Hidden, Banff from a pit (206) | +9.6 (7.7 to 11.5) | -0.02 (-0.07 to 0.02) | +0.05 (-0.06 to 0.17) |
| Hidden, Banff weather-only (206) | +4.0 (2.3 to 5.7) | -0.02 (-0.04 to 0.01) | -0.08 (-0.19 to 0.04) |
| Open, Banff from a pit (875) | +8.0 (5.6 to 10.8) | -0.02 (-0.03 to -0.01) | |
| Open, Banff weather-only (875) | +4.4 (2.8 to 6.3) | -0.02 (-0.02 to -0.01) | |
| Open, Parker Ridge from a pit (201) | +9.4 (4.6 to 14.6) | -0.02 (-0.04 to 0.00) | |
| Open, Parker Ridge weather-only (201) | +2.2 (-1.4 to 6.5) | -0.02 (-0.03 to 0.00) | |

**Decision.** The owner chose to switch split on (card, 23 December): `config/site_main_model.json`; the model before is in
`config/site_main_model_previous.json`.

**Limits.** The gain is only on the new measure, made on the same day; our score and the published measure do not move. False
weak layers on the strict count about double (0.11 to 0.23 per hidden test from a pit, 0.12 to 0.28 weather-only). Which
layers the model finds does not change. Parker Ridge has too few hidden tests to judge. The frozen blind-test model is
unchanged. Files: `lab/analysis/slab-weak-layers-2026-12-23/` and `slab-strict-hardness-2026-12-23/` in the project folder.
## ADR-458 — Say when to trust the main model's profile less (owner list, 2026-12-23)

**Context.** Earlier work found single causes of low scores (Simpson low because its snow is deep, April and November
over-represented in the worst tests) and that no per-layer confidence sorts the clear weak layers (ADR-257, ADR-288).
None tested whole-profile conditions a forecaster can see beforehand, against a pass mark, on rebuilds that never saw
the scored winter.

**Test.** Stored scores only, test card first (`lab/analysis/trust-less-2026-12-23/test-card.md`). Eight conditions
with thresholds fixed from the spread of the inputs: deep snow (model depth 1.5 m or more), April, November, warm or
wet snow (model's mass-weighted mean snow temperature above -3 C, or any wet snow), thin snow (under 0.6 m), 8 or more
weak layers, 14 or more layers, 60 mm or more of new snow since the start pit. Held-out: the rotation rebuilds on
folds A to D (14 winters, 504 Banff and 100 Parker tests). In-sample: the site's model on all 26 open winters (875 and
201). Gap = flagged minus unflagged mean score; 90% ranges resample whole winters. No locked winter, no 2026-27 pit.

| Banff, held-out gap in points (90% range) | Weather-only | From a pit | Verdict |
|---|---|---|---|
| Deep snow | -6.3 (-9.1 to -3.2) | -5.1 (-8.2 to -1.6) | pass |
| Warm or wet snow | -7.6 (-13.0 to -1.9) | -5.3 (-8.8 to -2.2) | pass |
| April | -4.7 (-11.4 to +2.4) | -5.9 (-9.9 to -1.1) | fail: 28 tests on 14 pits, below the 30 and 15 asked |
| November | -2.4 (-7.8 to +3.2) | -8.1 (-12.8 to -2.6) | fail: 29 tests |
| Many layers | -4.1 (-7.0 to -1.4) | -2.9 (-6.7 to +0.8) | fail: -1.6 once deep and warm are allowed for |
| Thin snow | +8.9 | -1.9 | fail |
| Many weak layers | +0.2 | -0.5 | fail |
| Much new snow since the pit | n/a | -1.6 (-4.8 to +1.3) | fail |

The note as a whole (deep, or warm or wet): held-out Banff 55.1 against 62.8 weather-only (-7.7, range -11.6 to -3.7;
29% of tests flagged; 43% of flagged tests under 50 against 21%) and 59.7 against 65.7 from a pit (-6.0, -8.8 to -2.9;
27% flagged). Published measure -9.7 and -8.7. In-sample -6.9 and -7.3. The gap holds without Simpson and in sensor
winters alone. Best standard SNOWPACK drops more in the same tests, so the main model's lead over it is no smaller
when flagged (+15.3 against +8.2 weather-only). An earlier real pit scored as the forecast drops about 3 points in
flagged tests where the model drops about 8, so most of the gap is the model's.

**Decision.**
- `web/trust-less.js` reads depth, mass-weighted mean temperature and wet layers from the main model's site profile.
  The profiles page shows a note when a condition holds, with the past scores for that run type (from a pit or weather
  alone) from `research-data/trust_less.json`. Nothing is shown otherwise. No layer, model or score changes.
- Warm or wet snow is flagged only at 0.6 m or more (added after the first site check: early thin snow is warm near
  the ground, only 2 of the 80 warm tests were thinner, and thin snow scored no worse). The file's numbers use the
  same rule.
- Parker Ridge: warm or wet snow only, with in-sample numbers and a line saying so. Deep snow did not lower Parker's
  held-out scores (+3.6 and +3.0 on 22 and 26 tests), so the whole note passed the card's Parker line (same sign) only
  just, and deep snow is left out there. Other plots (Tak Falls) use the Banff numbers and say they are untested.
- Rebuild the file with `scripts/build_trust_less.py` after the rotation's folds E to G arrive or the model is retrained.

**Limits.** Thresholds are the card's first guesses, not tuned: most of the depth effect sits above 1.75 m. The site
reads temperature and wet snow from display layers (one decimal), the lab from model elements; moving the lines by
0.2 C or to 2% wet snow changes under 10 flags in 504 and leaves the gap between -6 and -9. Simpson is flagged most of
the winter. A flagged profile can be right and an unflagged one wrong (about 2 in 10 score under 50).

## ADR-530 — Scores before and after each main model change, on the research page (owner list, 2026-12-23)
**Context.** The owner's list asked for a log of model and site changes with scores before and after. "Latest updates"
(ADR-340) lists the changes each day, but the scores were only in the changelog, the ADRs and the lab reports.

**Decision.** `web/research-data/model_changes.json` holds one entry per change of the site's main model since it became the
main model (ADR-137): 20 changes, newest first, each with the scores of the version before and after on the same
forecasts. Our score and the published measure, past and check winters, from a pit and weather-only are kept apart. The
page shows them in a table below "Latest updates" and, for a day whose entry records a new main model, under that day.
`snowagent.web.research_updates` checks the file: the change must match the two scores, no internal identifiers in the
text, and the newest entry must be the current main model, so a pull request that changes the model has to bring its scores.

**Where the numbers come from.** Each change's own report or its stored per-forecast scores in `lab/analysis/` (`source` in
the file). Nothing was rerun. What was not measured is shown as "not measured"; ADR-167's report gives only the difference.
ADR-506 was adopted for the strict slab
score, which is not a column here: its text gives that gain and its cost. For ADR-200 the earlier scores are the later ones minus the change measured in its site rescore. For ADR-183 the check
winters use the records cleaned under ADR-182.

**Limits.** The past winters were used to develop the model. The rows do not chain exactly, because weather and pit records
were corrected in between and a few changes were scored before the final hardness refit. Changes to the site itself have no
score and stay in "Latest updates" only.

## ADR-522 — The day in plain sentences on the Today page (owner list, 2026-12-23)
**Context.** The owner's list asked for a plain-language daily summary per plot ("buried facets 60 cm down, slowly
rounding"). The site had the pieces on several pages, in short labels.

**Decision.** `web/plain-summary.js` writes three to six sentences per plot in the browser, by fixed rules and with no
language model, from the main model's latest profile, the weak layer tracker, `since-pit.js` and `trust-less.js`. Bands
thinner than 5 cm or a tenth of the pack are folded into the thicker neighbour, and at most four are named. The weak layer
is the one the Today page already put first; the tracker is a day behind, so its depth is moved to the latest profile by the
water below it. The sentences replace the card's weak layer and last pit lines.

**Left out on purpose.** Burial dates (after a pit no better than the usual date at that depth, ADR-466), a weak layer's
hardness (the model drew facets too hard; the step rule that corrects it doubles the false ones, ADR-506), a weak layer healing (the model dropped 1 of 495 past pit weak layers, ADR-420),
and facets growing or rounding over time (within chance for the pit's own snow on hidden winters). So "slowly rounding" is
never written; "rounding facets" appears only where the profile itself carries that label (ADR-278).

**Limits.** Display only: no layer, number or rate is new, and the wording was read on past days, not scored. A thin crust
is not mentioned. On the first update after a pit the tracker has no day after the restart, and the text says so.

## ADR-498 — Daily check of the main model's snow load against the Sunshine snow pillow (owner card pick, 2026-12-23)
**Context.** The daily check (ADR-223) scores depth, snowfall and temperature. Nothing checked the weight of the snow. The
22 Dec study (`lab/analysis/snow-pillow-2026-12-22`) found the main model 7% light against the pillow from December to
April over eight open winters, and the pillow usable. Since autumn 2024 it reports millimetres directly.
**Decision.** `update build` gets a step `pillow_check` after `main_forecast_check` (`ops/pillow_check.py`), for every
plot with a `swe_check` station (today only Goat's Eye, against `sunshine_village_ab_env`):
1. Water, depth and density of the model beside the pillow and its depth sensor, at 00 UTC of each day and at the
   latest hour both have. Percentages only with 30 mm and 30 cm or more on both sides.
2. The gap is called "heavier" or "lighter" than usual outside the 5-95% range of days in the same month of seven past
   open winters (2015-16 to 2022-23 without 2018-19, whose pillow zero drifted). About one day in ten falls outside by
   construction, and days in a row are not independent: it is a prompt to look, not a test.
3. Water added per day, 00 to 00 UTC, in the model and in the precipitation of the kept forecasts, against the pillow's
   gain, on loading days (pillow up 5 mm or more) and on the days the model or forecast itself gave 5 mm (ADR-311).
   Days with a mean plot temperature above 0 deg C or without 18 hours of it are left out (rain and melt drain through),
   and so are days on which the model restarted from a pit.
4. A pillow silent for over 24 hours, or whose readings fail the station QC, is reported as not reading.
**Limits.** One pillow, 2 km from the plot. The model's depth there follows the sensor beside the pillow, so depth is not
independent; water and density are. The usual range was made with main model 7ab692eacb on weather alone, before ADR-450
switched three rules off, and the site also restarts from pits; it was not remade for 7152a43151.
**Not done.** Nothing is tuned on it (2026-27 is the blind-test winter), nothing goes on the site.
**First look, data to 22 Dec 2026** (published run, model 7ab692eacb): 167 against 160 mm (+4%), density 190 against 188
kg/m3. From 17 Nov to the 11 Dec pit the model was 22-32 mm (31-50%) heavier than the pillow at the same depth, far
outside the usual range; the restart from the pit cut the gap to 14% and it has narrowed since. About half of it was
there by early November (46 against 30 mm): the model carried 10-15 mm through October while the pillow was bare. On 14
loading days the model added 123 mm, the pillow 110.

## ADR-504 — Mixed layers: a second grain type on drawn layers (owner list, 2026-12-23)
**Context.** Observers write about a third of a pit's depth as two grain types (a second type, or FCxr / RGxf). The model drew
one, and our score and the published measure read only the first type on both sides.

**How it is judged.** Neither score is changed. A separate "mixed grain match" treats a layer as a blend, 2/3 first and 1/3
second type (FCxr = facets with rounds, RGxf the reverse), and takes the overlap of the two blends at the score's 20 relative
depths. A mixed drawing against a plain pit layer gets 2/3, so marking everything mixed does not pay. Test card first.

**Result (open winters).** Second type from the progress counters, cut-offs picked leave-one-winter-out, weather-only: Banff
+2.07 (90% range 1.39 to 2.73), Parker Ridge +2.01 (0.61 to 3.34); a second type by grain class alone -0.04 at Banff. On the main
model of ADR-450: +2.08 and +2.24. From a pit the counters fail on the pit's own layers (Banff -0.04, Parker -1.13), as they know
nothing of that snow's past. There the layer keeps what the observer wrote until its first type changes, and only snow since the
pit is marked. On the finished layers: Banff +0.80 (0.51 to 1.08), Parker Ridge +0.39 (-0.05 to 0.81, not clear); a layer-by-layer
estimate before the build gave +1.29 and +0.61. That rule was settled after seeing the counters fail; it adds no tuned setting.

**Decision.** The site draws second types on the Profiles page (`column.mark_mixed`, `main_model.site_rows` flag bits 8 to 64,
`web/mixed-layers.js`), for the model and for pits. First types, boundaries, hardness, weak-layer flags and scores do not change.

**Not adopted: a head start from the start pit's second type** (`col_pit_mix_fac`, `col_pit_mix_dhp` at 0.25, 0.5, 0.75; rounds
with facets start part-way to facets, facets with depth hoar part-way to depth hoar). From a pit, open winters, ours / published:
Banff 0.00 to +0.02 / +0.03 to +0.08, Parker Ridge +0.04 to +0.17 / +0.01 to +0.37. All three draws pick 0.75, held-out Banff
-0.23, -0.12, 0.00 on ours. The pass mark was +0.3. Both stay in the lab, off.

**Limits.** Observers differ on when to call a layer mixed (observer-naming study, 22 December). Where the model draws facets
with rounds, the pit has that mix 32% of the time. Files: `lab/analysis/mixed-layers-2026-12-23/` in the project folder.

## ADR-410 — Lab wind at Goat's Eye and Simpson: plot-level wind for past winters (owner's card pick, 2026-12-23)
Context: the lab took wind at Goat's Eye from Lookout (a ridge 2.6 km away at 2640 m) and at Simpson from Simpson Upper
(the ridge crest 205 m above the plot). They blow three to five times harder than the reanalysis wind at the plots. The
live site uses the fill's plot-level wind for every plot. On the 287 open cases of 2014-23 the ridge wind cost the best
SNOWPACK 5.8 points weather-only on our score and the main model 0.8, so it inflated the model's lead.
Decision (owner): past winters use the fill's wind (ERA5) at both plots. `sites.<CODE>.wind_from` in `config/lab.yaml`
gives the date a wind station starts to count, 2026-09-15, so the 2026-27 blind-test inputs stay as they were frozen.
The date never reaches a case file. Bow Summit keeps its own sensor.
Best standard SNOWPACK re-picked on the open cases, rule set beforehand (our score averaged over both modes; the
incumbent stays unless beaten by more than 0.5): `snowpack-era5-fix-dh-base` 57.80, `snowpack-era5-fix` 57.26,
`snowpack-new-snow-check` 56.92, `snowpack-snow-depth` 55.96, `snowpack-default` 53.57. The title moves, by 0.53.
Locked winters, one look (Banff 2023-26, 68 cases a mode; 95% range over cases), the 16 Dec main model minus the new best:
published +0.4 (-2.4 to +3.2) from a pit and +1.5 (-2.3 to +5.2) weather-only; ours +3.0 (-0.2 to +6.2) and +10.0 (+6.9
to +13.5). It was +1.1 and +3.8, +5.4 and +12.7. Parker Ridge (24 cases, weather unchanged, new pick): published -7.8
(-13.2 to -2.7) and 0.0 (-8.0 to +7.1). So on the published measure the model is not shown better than the best SNOWPACK in
either mode. SNOWPACK crashed on one weather-only case (BOW_20240227T2000Z_NP) in both tables and scores 0 there on our
score; without that case the weather-only lead on ours is +9.1.
Consequences: lab scores from before this change are not comparable with later ones at Goat's Eye and Simpson. Every lab
data root needs `snowagent lab import` and `snowagent lab build-cases` after the merge. The main model and the hardness
fix were trained under ridge wind and are not retrained here. `LOCKED_REFERENCE` and the `--standard` default still name
`snowpack-era5-fix`: moving the promotion bar is a separate choice.

## ADR-760: raw files to scores in one command, checked against stored scores (2026-12-24)
Context: outside audits need the main model's scores to be repeatable by someone else, from the raw
files, without a list of steps to follow by hand. The steps existed as separate commands and each test ran them its own way.
Decision: `scripts/rebuild_scores.sh` sets up Python with pinned versions and calls `snowagent lab rebuild-scores`,
which runs the ordinary commands (pits-restore, prepare, import, build-cases), scores the site's main model on the open
winters both ways and compares every score field with `config/rebuild_reference.csv.gz`. Only an exact match
succeeds. It refuses to start on top of earlier built data, never scores the locked or blind winters, and stops when the
reference belongs to another main model. The first rebuild was compared with
scores a separate test had stored (model 1cbb9e3acc, 82,080 numbers, none different), so it was a real test. After ADR-680 and
ADR-775 the reference was renewed for model 4a58533d4e; its overall scores also equal a separate test's, all 2,160.
Consequences: a change to the main model, a rule, the scoring or a past pit makes the stored reference out of date;
`--write-reference` renews it. Not covered: SNOWPACK's scores, the published measure, training. Guide: `docs/lab/rebuild.md`.

## ADR-590 Forecasters judge profiles blind (2026-12-23)

- **What.** `web/judge.html` shows a real past pit beside three unlabelled predictions of it and asks which is closest:
  the site's main model, the best standard SNOWPACK (`snowpack-era5-fix-dh-base`, ADR-410) and the previous pit carried
  forward. All three start from the plot's previous pit and see the weather up to the day of the pit (measured, standing
  in for a forecast: the lab's `next_pit` cases).
- **Pits.** Open winters only, at Bow Summit, Goat's Eye and Simpson; no locked winter, no 2026-27 pit; previous pit at
  least 5 days older, so it is not nearly the answer itself. Only grain type, hand hardness, depths and the plot and
  date are published.
- **Answers.** Netlify form `blind-judge` (forms are already on for the site; no new service). Option ids are opaque;
  which id is which model is in `config/blind_judge_key.json`, not on the site.
- **Caveat.** The main model was tuned on these open winters and SNOWPACK much less so, so the tally flatters the main
  model. It says what forecasters find convincing on past pits; it is not a promotion test and changes nothing by itself.

## ADR-690: ten-day range of snow depth and a typical day-ten profile (owner's ninth list, item 35, 2026-12-24)
Today's main-model snowpack is run on for ten days through GEFS ensemble weather. Test card and report:
`lab/analysis/ten-day-range-2026-12-24`; log row of 24 Dec. Past forecasts: the GEFSv12 reforecast (5 runs, 2000-2019)
and the operational archive (11 runs, Sep 2020-Apr 2023). Each winter was run by a rebuilt model that never saw it, with
the weather correction, the range and the chances fitted on other winters. No locked winter and no 2026-27 pit was used.
- **Depth range passes at Banff** (1,027 forecasts, 8 sensor winters): range error 4.69 cm against 6.45 for the sensor's
  usual change and 6.45 for other winters' weather (27% better, 8 of 8 winters each); one run alone 4.95; the 8-in-10
  range held 80%. Parker Ridge: 11% better than usual, range touches zero (-0.1 to +1.5 cm): fails, not shown.
- **Day-ten profile passes at Banff** (408 pits, 23 winters): against today's profile left as it is +2.9 on our score (1.5
  to 4.3) and +1.8 on the published measure (0.8 to 2.8). Against one run: +1.1 and +0.2 (the second is chance). On the
  published measure other winters' weather does as well (-0.3), so much of the gain there is the snow ageing.
- **Chances fail**: a crust in the top 30 cm (worse than the usual rate), facets or hoar there (+4 to 5%, not clear).
- Built: `ingest.gefs.extract_ten_day` (control and 10 runs, the number tested; seven variables, 6-hourly; about 40 s and
  85 kB a day in `archive/forecasts/gefs_ten_day`), `ops/ten_day.py`, `config/ten_day_range.json`
  (`scripts/ten_day/fit.py`), new file `web/data/ten_day_range.json`, `web/ten-day.js` on the Today cards of the three
  plots, issues 1 November to 5 April. No existing file, profile, forecast or score changes.
- The live main model is not one of the seven rebuilds, and the second-opinion rule (ADR-278) is off in these runs, as in the test.
  The range counts on depth sensor changes, which include wind and settling. Refit when the main model's settling or
  snowfall settings change.
- Checked again the same day with the eight rules of ADR-680 on in the seven rebuilds, all else the same: depth range error 4.68
  against 6.45 (27% better, 8 of 8 winters, one run 4.92, holds 79 to 80%); day-ten profile +3.4 ours (2.0 to 4.7) and +1.6
  published (0.7 to 2.5): both still pass. The depth fit in the config is from these runs (it moved by up to 1.4 cm). The runs set
  the date the calendar rules need. The chance of facets or hoar now meets its marks (7.5% better than the usual rate, 0.1 to
  3.2), but on a second look at the same pits: a lead, not shown. The crust chance still fails.

## ADR-610: nine models' average temperature in the main model's forecast: not adopted (owner's eighth list, 2026-12-24)
Test card first (`lab/analysis/forecast-blend-temperature-2026-12-23/test-card.md`), same archive, plots and winters as
ADR-405 (January 2024 to April 2026, each winter held out where anything is fitted; no pits; hours 0-24 not testable).
- Thermometers. Hours 24-48: the plain average misses by 2.48 K against 2.30 for HRDPS, worse; with an offset per plot
  fitted on the other winters 1.78 K, a pass, though HRDPS with the same offset gets 1.85. Hours 48-72: 2.59 K against
  3.73 for GFS, a pass in every winter and at every plot. All nine but ARPEGE run cold at the plots.
- Through the main model, 1,308 forecasts, snowfall as the site has it. Average on day 3: depth-change miss 2.830 ->
  2.832 cm (+0.1 %, luck range -1.2 to +1.3), fails. Offset average on day 2: 2.894 -> 2.855 cm (-1.4 %, -3.6 to +0.7)
  but the share of snow-day snow falls 0.49 -> 0.41, fails. Layers in the top 40 cm agree with the measured-weather run
  as often as before (0.838 / 0.837 on day 3). The blind winter's side look agrees (day 2 +4.8 %, day 3 +1.2 %).
- Reading: warmer forecasts lay down denser, thinner new snow, and the forecasts already have too little snow. A better
  temperature therefore does not make a better forecast of depth or layers until the snowfall is right.
Decision: the forecast keeps its temperatures (HRDPS, then GFS). No model, score or site output changes.

## ADR-611: the 3-day forecast on each of nine weather models, on the Today page (owner's eighth list, 2026-12-24)
Owner asked for the forecast run on each of the nine models with the spread shown. Display only.
- `ops.model_runs.fetch_runs` keeps the nine models' temperature, humidity, wind, sun and precipitation at the five
  plots once a day (November to April) in `archive/forecasts/model_runs`; its own request, so that a failure cannot
  touch ADR-405's. Open-Meteo gives each model's newest run at the time of the fetch, so the hours can come from
  different start times. HRDPS ends after two days and goes on as GFS. A variable a model lacks, and always the
  longwave, is the site forecast's. Precipitation is each model's own, not scaled.
- `ops.main_model.main_forecasts` steps the newest issue on each model from the same measured state and stores the snow
  depths as `models` in that issue of `<season>_main_forecasts.json` (a new optional key; nothing existing changes).
  Copies only; the forecast shown, its layers and every score are made without them. The compiled column (ADR-545)
  gives the same numbers as the season run to the printed digit; without it Python does.
- How far to trust it, measured on ADR-610's 1,308 past forecasts (each model's temperature and precipitation, days 2 and
  3 together, half a centimetre allowed): the sensor ended inside the range 54 % of the time, 23 % above and 23 % below;
  on the 282 cases with 5 cm or more, 35 % inside and the rest above. The range is therefore too narrow to be read as
  limits, and the page says so. Its width does carry information: the forecast's average miss was 2.8 cm where the
  models were under 5 cm apart and 7.1 cm where they were 10 cm or more apart. Parker Ridge, Tak Falls and the first
  day are not tested.

## ADR-566: mark weak layers that have just appeared "new, less certain" (2026-12-23)
Owner chose "Mark them" after the layer flicker check. Weak layers that first appear at least 10 cm under the surface
were in the next pit much less often (66% and 58%, against 92% and 93%), though they are mostly thin, and at the same
depth and thickness the gap is +11 to +23 points. The Profiles page marks them for 3 days on the main model's
measured-weather profiles. Display only. Forecasts and other models are not marked, because neither was checked.
The count of days uses the daily 18 UTC profiles, as the check did.

## ADR-750: the regional map builds on the compiled column model (2026-12-24)
Owner's ninth list, item 46. ADR-545 compiled the column model for the lab, which needs only a run's final state. The
regional map also reads the snow depth every hour and the profile at chosen hours, so it had stayed on the Python loop.
- `fastcol_run` can copy the column at a list of hours and the depth after each hour; neither changes the run.
  `fastcol.run_at` gives both, compiled where ADR-545's checks allow it and from `column.run_hours` otherwise. It lives
  in `fastcol.py` so the main model's `code_version` stays the same: nothing that makes a profile changed.
- Users: `ops.region_live.run_spot` and `scripts/region_terrain/carver_at_point.py` (its hour-by-hour `trace` option
  still steps in Python). The plots' daily main model (`ops.main_model`) stays on Python; it was not part of this item.
- With the model fast, reading the weather files is most of the time. The station check (ADR-242) ran each station 17
  times on the same weather and now reads it once (`spot_weather`). Reading the forecast files per spot is what is left.

Results (cloud, 4 cores; the 24 December 06 UTC build, 150 map spots and 6 station checks, same weather files):
- Whole build 289 s -> 160 s. `spots.json.gz` identical byte for byte; the other six files identical except the build
  time and the run id.
- Before rounding: 156 of 156 spots identical to the last bit, in the depth of all 385,788 hours and in every number of
  the 382,694 layers read.
- Past-winters map: 48 of its columns (every eighth), 2021-22 with weekly profiles and instability: 45.6 s -> 11.2 s, all
  48 files identical.

## ADR-580: the confidence bar uses ten runs on slightly different weather (2026-12-23)
Owner chose "Build it with the 10 copies" after the weather disagreement test (test card and report in
`lab/analysis/weather-disagreement-2026-12-23`; experiment log row of 23 Dec). The main model, unchanged, was run with
10 copies on drifting weather (temperature sd 1.5 K with longwave, precipitation x exp(0.5 N) over about a day, sun
x exp(0.2 N) and wind x exp(0.3 N) over about three days; sensor depth untouched) on every open-winter case. Snow
where at most 1 copy in 10 drew another grain group matched the next pit about 85% of the time, snow where 3 or more
differed about 49% (a fifth of the snow, weather-only; a sixth from a pit). Against the layer confidence table
(ADR-288), leave one winter out, the Brier score was 3.3% better at Banff (2.3 to 4.4) and 5.0% at Parker Ridge
weather-only, 3.3% and 6.6% from a pit; all pass marks written beforehand were met. One recheck with rebuilt models
on six hidden winters (sets B and C, one look each): 3.7% (1.9 to 5.5), five winters of six.
- What is built: the daily run steps the live season ten more times per plot (`ops.main_model.weather_spread`,
  `web.weather_copies.perturbed`) and writes `<season>_main_spread.json` beside the main run: per daily 18 UTC profile
  and the latest one, the share of copies with another grain group in each shown layer. `sites.json` lists it as
  `main_spread` (a new optional key; no existing file or key changes). The page moves each layer's confidence share
  with a logistic fit per run type (`research-data/weather_copies.json`, `scripts/build_weather_copies_fit.py`) and
  says in the hover text how many of the ten differ.
- The copies never change a layer and none is shown (principle 1: the shown structure is the one model run). The
  average copy scores 1 to 4 points below the plain run, so there is no ensemble mean.
- Known limits, stated on the page: much of the signal is distance to a layer boundary (that alone gives 3.4% at
  Banff; the copies add 1.1% weather-only and 1.7% from a pit on open winters, 2.4% and 4.0% at Parker Ridge; on the
  hidden winters the copies did better than the boundary rule). It does not say which weak layer matters: clear-hit
  rates were the same. Forecast profiles and past seasons have no copies.
- The fit was made on main model 7152a43151; today's model differs from it only in a hardness-only switch (ADR-506),
  so grain groups are the same. Rebuild the fit when the main model's grain rules or the confidence table change.
- Cost: about 90 s per plot for a full season on the cloud machine (ten season runs), less early in the winter. A
  failed spread never stops the run; the page uses a spread file only with the run it was made for (`run_id`).
- Simplest option kept: the fit uses the table's share and the layer's mean disagreement only. Boundary distance was
  left out of the page's sum because it was added in hindsight and did not hold as well on the hidden winters.

## ADR-740 — The sensor check reports a depth sensor that reads its own height (2026-12-24)
**Context.** An ultrasonic depth sensor without an echo reports one fixed number, its height above the ground. ADR-521 sees
that only as a jump of 50 cm or more. Bosworth Lower read exactly 2.771 m for 230 hours in winter 2021-22 over about 2.4 m of
snow, and nothing flagged it (found while testing ninth list item 40).
**Decision.** `sensor_health.own_height`, asked after silent, stuck and jump: the highest reading of the last 30 days came at
least 6 times in the last 24 h to within 2 mm, and at most one reading for every five at that top lies in the 10 cm below it
(new snow climbs through those depths and then settles). A warning for a plot's first-choice sensor, as a jump is.
**Evidence.** Card first, rule unchanged since. Every morning October to May: 2016-23, 8 new spells, 0 false; then one check on the
sensor readings of 2023-26 (no pits, no scores), 5 new, 0 false. Report `lab/analysis/own-height-check-2026-12-24`.
**Limits.** Spells under 6 hours, and snow within 10 cm of the sensor's height, are missed. Report only: the readings still
reach the models unless station QC or despiking drops them; removing them would change lab weather and needs its own test.

## ADR-695: a what-if for 30 cm of new snow on the Profiles page (owner list, 2026-12-24)
Ninth list item 39: "30 cm of new snow, or 3 degrees warmer, and what the profile does."

**Decision.** The daily run steps the main model's newest 72 h forecast again on changed weather
(`ops.what_if`) and writes `<season>_main_whatif.json` per plot; `sites.json` lists it as `main_whatif` (a new optional
key; no existing file or key changes). The Profiles page shows a what-if beside the forecast as it stands after 1, 2 or
3 days, the differences in plain words, and a table of which parts to trust.
- Storm: 30 cm in the first 24 h in place of the forecast's own snow there, sized so the pack stands 30 cm higher at
  24 h than with no snow. That day's air is held between -9 and -3 C, humidity at least 90%, overcast longwave, sun x 0.4,
  the forecast's wind. The -9 C floor was added after the first live run: at about -18 C the model's new snow was near
  45 kg/m3, and 9 in 10 past storms of this size averaged warmer than -9 C.
- A second what-if, 3 C warmer on every forecast hour with the matching longwave, was built and left out: it failed its
  check below, and the owner chose "Merge the snow button only" (2026-12-24).
- The runs never touch the nowcast or the forecasts (principle 4). A plot's what-ifs are written only when the rebuilt
  forecast weather has exactly the forcing hash the forecast was stored with; otherwise the card is hidden and the data
  notes say so. It is a step of its own, not part of `main_model.py`, so the stored forecasts are not recomputed.

**Checks** (open winters, marks written beforehand, `lab/analysis/what-if-2026-12-24`).
- Storm settling, 136 sensor storms at five plots: typical miss at 72 h 2.8 cm, against 8.6 cm if the new snow stayed put
  (mark: 5 cm or less and better than that). Met.
- Storm layers, 21 tests on 12 pits: +8.6 [1.7 to 17.1] weather-only and +10.9 [6.6 to 15.2] from a pit over the run
  without the storm; +0.1 and +0.7 against the run on the real weather (mark: above 0, and within 2). Met, on few pits.
  Hardness of the top 40 cm was no better with the storm than without.
- Warmer, 254 tests on 185 pits after 72 h at least 3 C warmer than the 72 h before: -0.3 [-0.8 to 0.3] weather-only and
  -0.4 [-0.9 to -0.05] from a pit against the same run made 3 C colder. Mark missed: left out.
- The main model was trained on these winters, so the levels are somewhat flattering.

## ADR-743: ten weather runs show where the regional map is unsure (2026-12-24)
**Question.** The regional map draws one snowpack per spot from one set of weather. Do ten more runs on slightly different
weather (the drifts of ADR-580, unchanged) mark the layers and the spots the map gets wrong, beyond the past-pit table
(ADR-440)? Test card written first: `lab/analysis/map-unsure-copies-2026-12-24` (project files).
**Data.** The 154 Parks pits of ADR-440, 45 away from the plots, 2015-16 to 2022-23. No locked winter, nothing from this
winter. The plain run equals the stored ADR-440 run at all 193 pits run.
**Result, each winter judged by the others.** Snow where at most 1 run in 10 differed matched the pit 82% of the time, where 3
or more differed 48% (gap 34 points, 28 to 41; away pits 34, 21 to 44); a quarter of the snow is in the second class.
Squared error 6.4% below the table's (3.8 to 9.8), 8 of 8 winters; away pits 7.7%. Distance to a layer boundary alone, which
needs no runs, gives 5.8%; the runs add 2.1% on top of it (1.2 to 3.4), 8 of 8. Whole pits: error 9.2% lower, but only just
clear of zero (0.2 to 22.9); the third with most disagreement matched 62%, the least 82%. All four marks met. Ten other
runs gave the same answer (6.9%, whole pits 10.5%).
**Fails.** A snow depth range from the runs' spread is no better than a fixed percentage (+0.6%, -2.6 to +4.9): not built.
**Decision.** The daily regional run steps each spot ten more times to "now" on the compiled column (ADR-545) and writes
`region/live/unsure.json` (a new optional file; `spots.json.gz` and `index.json` are unchanged). The page moves the past-pit
number beside each layer, and the "How sure the layers are" colour, with the fit in `region/weather_copies.json`
(`scripts/build_map_copies_fit.py`). Crusts keep their own past-pit count. Display only (principle 1): no layer changes and no
other run is shown. Without a C compiler, or if the compiled plain run is not the shown profile, a spot keeps the table.
**Limits, stated on the page.** High ground: at the 17 away pits from 2,250 m up the runs disagree least, yet the map was
right on 63% against 76% said. Within each height band disagreement still sorts the pits, so spots are to be compared at
similar heights. At those 17 pits the gain is not clear (1.3%, -2.4 to +6.7; whole pits slightly worse), and the number moves from
73% to 76%, away from what pits showed. In a trial run for 24 December, 120 of the 156 live spots were that high, and the spots
read 67% to 82%. Forecast steps, earlier weeks and past winters have no runs. Tested on ERA5 weather, not on the forecast
weather this winter's map uses. The model learned from the plots' pits of these winters.
**Rebuild** the fit with the past-pit table whenever the map's rules or the main model's grain rules change.

## ADR-747: how unusual today is against past winters (2026-12-24)
Owner list item. Test card and results in `lab/analysis/how-unusual-2026-12-24` (project files). For each open winter with
station measurements, the value before every pit was ranked among the plot's other winters on the same date and compared
with the pit's own rank among other winters' pits within 21 days. Marks set beforehand: calls beyond 80% of winters on
the pit's side of the usual pit at least 80% of the time, and a rank correlation of 0.4 or more, clearly above 0.
- Banff, 111 to 118 pits, 8 winters: sensor depth 97% and 0.89; model ground-layer hardness 81% (70 to 91) and 0.63
  (81% and 0.59 as shown, a 48 h median that cuts day-to-day flips by a third);
  share of weak grains 69% and 0.37; share of crusts 75% and 0.47. The first two are shown, the others are not. The
  hardness result is not depth in disguise: ranking by depth instead gives 49%. It is weakest at Simpson (72%) and Goat's Eye (76%). Snow
  weight could not be tested (too few pits with densities). Parker Ridge has too few open winters to test at the set rule.
- Depth comes from the sensor on both sides, not from the model, so it is a like-for-like measurement. Winters with
  reanalysis weather only are left out: their modelled packs are too thin and would make today look deep.
- The table holds finished winters, the locked ones included: they are measurements and one finished model's runs, and
  nothing is chosen on them. The test used open winters only.
- `scripts/build_past_winters.py` is run by hand: once a year, and when `config/site_main_model.json` changes. Until then the
  page drops the hardness line, because the table names the model it was made with. No new daily step.

## ADR-775: three pit reading errors fixed (2026-12-24)
The 50 worst-scoring open-winter pits were read against their original files (test card, findings and report in
`lab/analysis/worst-pits-reread-2026-12-24`, project files). Owner decision the same day: "Fix our own mistakes". What was
wrong on our side:
- **SnowPro 3.x `LayerDown=1` was ignored.** In these files the observer entered depths from the surface: layers are listed
  from the top and each carries its bottom depth, and temperatures and tests are depths too. Two files in the archive have
  it, both Parker Ridge: 2007-04-19 was stored upside down and 2009-03-05 lost all its layers. Both are now turned into
  heights above the ground and flagged `snowpro_3_layerdown_heights_from_depths`. Without a snow depth, depths cannot be
  placed, so the layers are left out with a flag rather than guessed. Evidence for the reading: the coldest snow
  temperature then lies at the surface and the new snow on top.
- **Grain sizes without a leading zero** (".5") were read as 5 mm, ".25" as 25 mm. Grain size is not scored.
- **Chart symbols left blank.** An asterisk over an open triangle is graupel (PPgp) and a V with a crossbar is rime (PPrm):
  the niViz symbol font lists both between irregular particles and machine-made snow, in the order of the international
  classification. A thin dash is a sun crust (IFsc) only where the observer's note says so. The Simpson page of 2019-01-02
  was saved without its symbol font; its letters were read with the same font from another chart (e FC, d RG, C FCxr, S IFrc).
  The symbol as seen stays in each transcription, the comment names this ADR, and the transcription guide has the symbols.
- Not changed: slips in the original files (a 150 cm snow depth over 55 cm of layers, two deep bases entered as surface hoar),
  pits with no grain types, and symbols whose meaning was not confirmed. Charts from the check winters (2023-26) and this
  winter still have the same symbols blank, so those test sets stay as they were; no record from them changes.
- Effect on the main model, all 2,160 open-winter forecasts rerun on the corrected pits: Banff +0.08 weather-only and +0.08
  from a pit, Parker Ridge +0.04 and -0.04. 58 forecasts change: those judged on, or started from, a corrected pit.

## ADR-620: known-answer tests of the column model's physics; surface and water switches, off (2026-12-24)
Ninth list items 1 and 2. The column model was run on textbook cases. Heat conduction, melt amount, settling,
refreezing and water entering cold snow match. Three faults were found: (1) `_surface_temperature` balances the
surface against the top element's temperature at the start of the hour while `_conduct` uses the one at the end, so a
thin top element holds the surface near its old value (top element under 1 cm in 41 % of hours; under 0.5 cm the
surface misses by 2.3 K on average) and the heat books do not close; (2) water held by a melting element is lost when
the element vanishes (0.1 % of a winter's water); (3) snowfall of about 0.02 mm an hour or less on bare ground is
dropped (0.2 %). Halving elements and time steps leaves depth unchanged and changes 3 to 5 % of the grain forms.

Two fixed switches, off by default (an off genome keeps its hash and its numbers): `col_surface_joint` solves the
surface together with the implicit heat step; `col_tidy_keep` hands a vanishing element's ice and water to its
neighbour. On the open winters without retraining both tie (-0.35 to +0.03) and miss the pass mark, so the main model
is unchanged. They are meant for the next retrain, compared with the same retrain without them. Fault 3 is left as is.
`max_genes` 108 -> 110. Tests: `tests/unit/test_lab_known_answers.py`. Report: known-answers-2026-12-24.

## ADR-605: April's melt and facet errors fixed together (2026-12-24, tested, not adopted)
Context: ninth list, item 5. On plot-station weather the main model melts too much of the upper snowpack in March and
April. Brighter old snow on station hours (ADR-495, branch `claude/project-thread-gjblod`) halved the false melt, but the
unmelted snow became false facets; letting facets round back in a warm pack (ADR-268) tied. The pair was untested.
Decision: fixed genes, off by default (main genome hash 1cbb9e3acc unchanged; `max_genes` 114), in `column.py`,
`process.py` and `fastcol.c`. `Forcing.station` marks hours whose air temperature is a plot station's; the site's and the
regional map's forcing leave it unset, so the station-only genes are inert there.
- `proc_st_albedo_old`: old-snow albedo on station hours (0 = off). `proc_st_turb_b`: ADR-233's stable-layer damping on
  station hours (0 = off).
- `proc_st_warm_c`: while the pack's mass-weighted mean temperature is at or above it, in the upper half of the pack,
  new faceting runs at `proc_st_facet_mult` and dry facets under a weak gradient round back `proc_st_round_mult` times
  faster, lifting `col_facet_persist` and `col_old_facets`. `proc_st_warm_scope`: station hours or every hour.
Result (`lab/analysis/april-pair-2026-12-24`, test card first, open winters only): 3 melt x 5 facet versions on 280 Banff
station tests, nested leave-one-winter-out: weather-only +0.24 (-0.46 to +0.98) against a mark of +0.5, from a pit -0.08.
**Fails, not adopted.** The best pair (albedo 0.84; -5 degC, rounding x10, faceting x0.25) is +0.87 looked up afterwards,
+0.82 (+0.24 to +1.40) more than its halves add up to, but not clearly so in March-April (+1.32, -0.27 to +3.05). April
+11 on 6 pits comes from the facet side alone. In March the facet side also removes facets the pits show. Damping
costs 1.9 weather-only. On reanalysis winters the facet side alone, on every hour: nested +0.05 against a mark of +0.3.
Not to be tuned further on these winters; a candidate for a retrain with the shelved rules free, or one fixed check on
2026-27 spring pits.

## ADR-680: main model: eight small rules switched on together (2026-12-24)
Context: ninth list, item 6. Eight rules that each gained too little to pass alone sat on separate branches: depth hoar by
age (ADR-235), slow depth hoar (ADR-212), late or deep layer joining (ADR-441), melt grains that resist faceting in a warm
pack (ADR-236), faster settling of deep old snow (ADR-461), less trust in facets on rounded snow (ADR-204), near-ground
crust breakdown (ADR-449) and a colder ground from 1 February (ADR-297). `past-experiments-2026-12-24` shortlisted them.
Code: all are genes in `column.py`, `process.py` and `fastcol.c`, fixed and off by default (the genome 1cbb9e3acc and
its stored scores unchanged). New scope genes: `col_deep_visc_scope` and `col_slow_dh_scope` (with or without a start pit) and
`col_late_merge_where` (Banff only: Parker's observers draw as many layers in deep snow as the model). The date rules
need the forcing's day of year; `ops/main_model.py` now passes it, which ADR-297 lacked on the site. `max_genes` 160,
`max_bytes` 8192.
First result, test card written before any score: the eight switched on together, at their old settings, in the seven rebuilds
that never saw the winters they are judged on. Ours, Banff weather-only / from a pit / Parker weather-only / from a pit:
+1.33 (+0.74 to +1.95) / +0.38 / +1.93 (+0.86 to +2.99) / +0.13, mean +0.94; published +1.10 / -0.03 / +2.95 / +0.21. **All
marks met.** Caveat: the rules were designed on these same winters. The ADR-620 surface fix alone ties (-0.07), and the
ADR-605 pair adds +0.03 at Banff weather-only on top of the eight, so it is not retrained.
Second result, retrained from scratch (12 rounds of 12, two blocks of hidden winters, starts 41-46, against the stored outside-pick
trainings, one of which reproduced exactly): with the eight on and 15 of their numbers free, the mean of the four scores is
**-0.84** (Banff weather-only +0.39, from a pit -0.36, Parker -1.45 / -1.91) and published Banff -1.23 / -0.64: **fails.** With
the ADR-620 surface fix: +0.20, inside its error: **fails.** With the site's drawing settings on every side the rules still trail
(-0.37). Switched on untouched in the twelve winners trained without them, the rules gain again (+0.67 on the mean).
Decision: no retrain is kept and the surface fix stays off. The owner asked for one locked look before the rules go to the site
(card, 24 December). Marks written first, the same as for the ADR-403 look, site model with the eight against without, 68 Banff
and 24 Parker forecasts. **All three met.** Ours +0.59 (-0.75 to +1.82) / -0.07 (-0.59 to +0.47) at Banff weather-only / from a
pit, +3.17 / +0.85 at Parker, mean +1.14; published +1.89 / -0.32 / +0.90 / +2.10, mean +1.14. Scored again on the ADR-775 pits
with identical numbers (no corrected pit is from 2023 or later). `config/site_main_model.json` has the eight on (hash
4a58533d4e); the model before is in `site_main_model_previous.json`. The regional map was not tested, so
`config/region_live.yaml` pins it to the model without them; a rebuild of its past winters needs the same pins.
Limits: the rules were designed on the open winters; the locked winters have been looked at more than 35 times, and four of the eight
had passed a look there inside the ADR-403 set and one had lost its own (ADR-236, Banff); 92 forecasts cannot confirm half a point.
From a pit at Banff nothing is gained on the locked winters. A refit of the ADR-177 hardness fix for the new model adds 0.04, so the fix on the site stays. The page's confidence, "what to check" and "since the last pit"
tables were counted on earlier versions of the model and were not rebuilt. Report: retrain-shelved-2026-12-24.

## ADR-845: the nine weather models are fetched just after 00 UTC (2026-12-25)
**Context.** Open-Meteo's free limit is counted per internet address and starts again at 00 UTC. The daily run at 13 UTC was
refused on 24 and 25 December, so neither ADR-405's day-3 snowfall nor ADR-611's spread reached the site. The cloud's addresses
are probably shared with others: on 25 December one small request passed and the next ten were refused.
**Decision.** `update fetch-models` makes the two requests and nothing else, at 00:05 UTC. `from_hour_utc` (0) in the two configs
replaces the fixed 06 UTC; the morning fetch still asks when a day's file is missing. No repeated tries to get round the limit;
a dropped connection gets one second try. First try, 26 December 00:04 UTC: all nine models arrived for both requests, one of them
on a second try after a dropped connection.
**Cost.** The files hold runs started 6 to 12 hours before the 00 UTC issue in place of the 00 UTC runs. ADR-405's test took
values forecast 48 to 72 hours ahead, so day 3 is now up to 12 hours further out than tested; not tested on past winters.

## ADR-780: InfoEx local tools leave out fatality-related records (owner, 2026-12-24)
**Context.** The owner's rule: exclude any data that is fatality related. The InfoEx tools (ADR-280) skip comments and have
no field that marks such a record, so they cannot find them.
**Decision.** `fatality_exclusions` in the vault's `settings.yaml`: entries with a date or a first and last date, and an
optional place. `snowagent.infoex.exclude` drops matching records from every table before any check.
- *Unclear means out.* Without a place the whole day goes. With one, records with no place or one that cannot be told apart
  go too, and so do records without a readable date. A place found nowhere in the settings or files stops the run.
- *Must be answered.* A missing list stops `check` and `score`; `[]` says there are none.
- *Days are unknown, not quiet.* A model day whose avalanche window touches a listed day leaves the avalanche comparison.
- *Output.* The terminal gives entry numbers and counts only. Results carry a hash of the list, not its dates;
  `export-summary` refuses results made with a different list, and says only that such records are excluded.
**Limit.** A related record on a day that is not listed is still read.

## ADR-785: InfoEx local tools read the stacked data download (2026-12-24)
**Context.** The readers expected one table per file with guessed headings (ADR-280). InfoEx's download, `operationData.csv`,
stacks ten tables, each after a line such as `****avalanche****`, and their columns differ between winters. The owner read
out the column names; no record was seen, so how cells are written is still unknown.
**Decision.** `snowagent.infoex.download` maps the columns of six tables to the existing record types.
- *Only listed columns are kept.* A stability test's wording is turned into code, score, depth and grain family, then dropped.
- *Repeats.* Records carry an ID; one found in several files counts once.
- *Dates* are read year first or with the month as a word. `03/04/2020` could be two days, so it is reported, not guessed.
- *No likelihood column.* Sensitivity (1-4) plus distribution (1-3) gives a rank for the rank correlation only. It is not the
  published likelihood scale.
- *Assessments without a persistent problem* count as days without one, in winters where any problem is named.
- *Places.* The download has names, not coordinates. `locations` lists them in the vault for the owner to match to plots.
- *Fatality list.* An avalanche is left out if it was reported or happened on a listed date.
- *Layer names.* The weak layer table's own name column came out blank on the owner's files. In a winter where it has no
  dated name, dated names in the `pwls` columns of the other tables are used; they carry no dormant status.
**Limit.** `check` prints how much of each key column was understood; the owner describes low figures in words. The download's
snow profile column is not read.

## ADR-791: train with the InfoEx records on the owner's computer only (owner, 2026-12-24)
**Context.** ADR-280 kept InfoEx for checking only. The owner decided to use his operation's records in training, with no AI
seeing a record: he runs the training himself and only the trained settings come out.
**Decision.** `snowagent-infoex train` and `train-export` (`snowagent.infoex.train`).
- *The records choose, they are not an input.* Two trainings from the same start and random draws: `P` picks versions on the pit
  score, `I` on the pit score plus 0.25 of an InfoEx score (0-100). A version more than 0.5 below its start on the pits cannot be picked.
- *InfoEx score.* 70% buried weak layers (F score, 3 days, half credit for another weak grain type, no crusts), 30% snow depth after one
  ratio per plot, because the weather plots stand elsewhere.
- *Left out.* 2023-26 (locked), 2026-27 (blind), the fatality list, and each start's hidden winters, for pits and records alike.
- *Pack.* `scripts/build_infoex_training_pack.py` gathers the public half (starts, pit cases, weather) on another computer.
- *What comes out.* `train-export` writes settings only. Scores stay in `<vault>/training/` and are never printed. Settings chosen with the
  records do carry a faint trace of them, a few dozen numbers per training; the owner is told so before he exports.
- *Code hash.* `infoex/` joins `CODE_EXCLUDE`, since no prediction module imports it (a test checks), so editing the tools re-runs nothing.
**Test.** The seven stored rebuilds, judged on their hidden pits outside the vault. The marks were written before any training. Nothing
changes on the site unless they are met.

## ADR-795: InfoEx layer table joined to its dates; stored models ranked on the records (owner, 2026-12-25)
**Context.** The layer table's name column is blank in the owner's files, so its depths, grain types and status had no date. And before more
training on the records, we should know whether a good score against them goes with a good score on hidden pits. Both run on the owner's computer only.
**Decision.**
- *Join (`layerlink.py`).* By layer ID where another table's cell holds the ID beside a dated name. Otherwise by days: the layer and the name
  share 3 or more days, balance (F score) 0.5 or more, 0.15 ahead of the next name, grain types agree, and the layer is not assessed before its
  burial date. Joined layers go by date and grain, so one layer with an ID in several areas counts once. Names not joined still stand in.
  In invented winters the day join was wrong for 0 to 9% of layers, most often with weekly entries and seldom-used names, where most layers
  are left undated. `check` prints counts only.
- *Bank (`bank.py`).* Rank match between the training's InfoEx score on each model's open winters and its Banff weather-only score on its
  hidden pits, only between models that hid the same winters. Yes: 0.25 or more and 5% or less by shuffling. No: the 90% range is below 0.25.
  Weights and marks were set before any stored model was scored on the records. The answer stays in the vault.
- `check`, `score` and `bank` use the join. `train` does not, so trainings started before it stay valid; a new training can turn it on.
**Test.** Invented files only. The models file reproduces 380 of 380 sampled stored pit scores exactly.

## ADR-790: drawn layers as one best set of cuts, priced by real layer thickness (2026-12-25, lab switch, off)
**Context.** Eleventh list, ideas 67 and 68. The column's thin elements were joined into drawn layers step by step, by six rules added one at a
time. Every single join rule tried on top gave little, and usually lost at Parker.
**Decision.** `col_layer_cuts` (fixed, default off) replaces all six joins (element, facet split, thin melt, base, thin, late/deep cap). Dynamic
programming weighs every set of cuts and draws the cheapest: grain mismatch and hardness spread inside each layer, a price per layer, and how
unusual the layer's thickness is for its grain class, depth and snow depth. Those odds come from past pits (`config/layer_thickness_odds.json`,
per area, open winters only; `SNOWAGENT_LAYER_ODDS` names a file with winters left out). Nothing else in the physics or the output rules changes.
**Result.** Test card first; numbers picked and odds fitted without the winter being scored. See the changelog and best-layer-cuts-2026-12-25.
**Limits.** The hardness fix was fitted on the old drawing. The same open winters have been used for many tests. The regional map was not tested.

## ADR-801: fourth 2026-27 blind-test freeze: the main model with three pieces (2026-12-25)
**Context.** The owner chose on 25 December to freeze a candidate built from the pieces that passed on past winters. Four were listed:
Hedstrom new-snow density (ADR-153), the steady grain blend, the published-score pick for Banff, and the layer cuts (ADR-790). The pick
chooses between several finished trainings of one recipe. The site's model came from a single finished training, so there is nothing to
pick from; asked again, the owner chose to freeze the three others and keep the pick for the next set of trainings.
**Decision.** Frozen 2026-12-25 15:19:42 UTC (code commit ce2e342d, `site-agents` 060931c4). Entry `process_settle-eca70207d4` = the main model of ADR-680 (`4a58533d4e`) with `proc_sw_newsnow: hedstrom`,
`proc_grain_blend: v1` and `col_layer_cuts: on`. Nothing else differs.
- *Grain blend as a gene.* It was a script on finished forecasts. `agents/grain_blend.py` does the same inside the agent, with numpy
  instead of torch. The 21 stored networks are in `config/grain_blend_v1.npz` (half precision, hash checked in the code; a new set of
  networks is a new version, never a new file under the old name).
- *Which networks.* On past winters each forecast was read by the three networks that had its winter left out. No network has seen a
  winter after 2022-23, so the frozen entry averages all 21. That average could not be tested on past winters without a leak.
- *Frozen files.* The hardness fix and the thickness odds are data the code reads, so copies are kept under
  `config/blind_test_hardfix/` and `config/blind_test_layer_odds/`, and the entry is always scored with them (ADR-218 extended).
**Evidence it rests on.** The pieces switched on in models already trained, on winters hidden from them (reports combined-pieces and
best-layer-cuts, 24-25 December): over today's eight-rule recipe at Banff, seven rebuilds, +1.66 weather-only and +1.46 from a pit on our
score, +1.51 / +1.53 published. Those winters have been used for many tests; with luck removed the blend and Hedstrom are likelier
+0.4 / +0.7 (true-gains). Training from the start with Hedstrom and the eight rules on met five of six marks and missed the sixth,
the published score from a pit, by 0.17 (branch claude/project-thread-axebr1, lab-packs/pieces-retrain/test-card.md). By that card
the candidate therefore rests on the switched-on results only. The layer cuts and the blend were not part of that retrain.
**Limits.** Parker Ridge is not in the blind test. The hardness fix was fitted on the old drawing. This entry is B11 of the spring pass
rules: shown beside the official result, never official. One freeze is left for 2026-27.

## ADR-880: our own instability measure, first round (2026-12-25, tested, not adopted)
**Context.** The owner asked for an instability measure of our own, apart from the snowpack model, in three parts (storm,
persistent, deep slab), each built from published signs, with likelihood and size as outputs.
**Decision.** `scripts/instability_measure/` holds a separate research tool: the regional column model at 96 steep start-zone
spots, published signs with their direction fixed, weights and turning points evolved leaving one winter out (2012-13 to
2021-22), judged against Avalanche Canada's public bulletins (problem listed at "possible to likely" or higher; avalanches
described the next day). It changes no model rule, score or page.
**Result.** All three parts miss marks written beforehand (0.50 is a coin toss): storm 0.687 against 0.694 for plain weather,
persistent 0.579 against 0.627, deep 0.543 against 0.648. Evolving beat the unevolved rules for storm and persistent only.
Joining winters on each version's own scale penalised the deep part; put on a common scale afterwards it scores 0.671, still
inside chance of plain weather. The skier stability index alone gave 0.659 and 0.668, found after scoring, so a lead only. The deep slab page (ADR-246) read at
12 of the spots scores 0.665, so the new deep part does not beat it either.
**Consequences.** Nothing is shown to users. Settings were evolved with an answer key whose keyword search counted "Sunshine" as
sun on 19 of 1,542 storm days; all scores use the corrected key. The winters are now well used: a next round needs new marks and,
for proof, 2026-27 bulletins scored once.

## ADR-881: buried-layer instability learned from Swiss pits (2026-12-25, tested, not adopted)
**Context.** Round one (ADR-880) failed and the owner chose to learn from the open Swiss block-test pits (EnviDat
10.16904/envidat.351, ODbL), a new source he approved for this.
**Decision.** `swiss.py` learns the structure signs on the Davos pits, reading the simulated Swiss layers through our own formulas, and
`retest.py` scores the frozen result on the bulletins. The pit files are not committed.
**Result.** On pits from the rest of Switzerland it separates unstable from stable pits at 0.789 and finds the failed layer at 0.858
(skier index 0.572, 0.644). On our bulletins it misses the written marks: persistent 0.561 and deep 0.677, against 0.627 and 0.648
for plain weather (deep better in 4 of 10 winters only). Added to plain weather it gains +0.039 (+0.011 to +0.071) for persistent and
+0.036 (-0.002 to +0.068) for deep, repeated on 48 held-back spots and absent when the number is taken from another winter.
**Consequences.** The combination is a lead on well-used winters, listed on the test card as information and not as a pass mark. It
needs one frozen test on unseen days before it is shown.

## ADR-882: the weather plus snowpack instability number is fixed for one spring test (owner, 2026-12-25)
**Context.** The combination in ADR-881 is a lead on well-used winters. The owner chose to fix it now and test it once in spring.
**Decision.** Numbers in `config/instability_measure_2026-12-25.json`, rules and marks in `docs/lab/instability_spring_2027.md`, scorer
`spring.py`. Rehearsed on the ten past winters. This is apart from the five blind-test freezes of the snowpack agents.
**Consequences.** No tuning on 2026-27 bulletins. One winter decides little: past winters would mostly have read "unclear".

## ADR-883: storm part stays plain weather; an instability tab labelled unproven (owner, 2026-12-26)
**Context.** The owner asked for the storm part to be reworked and for the measure to have its own tab, before the spring test decides
the persistent and deep parts (ADR-882).
**Storm, second try.** Five additions to plain weather, marks written first (`storm.py`): the storm snow's own strength and load, the worst
slopes, a load that heals with time, three separate problems, and all of them. The version picked inside each hidden winter scores 0.695
against 0.694 for plain weather (better in 5 of 10 winters, needed +0.02 and 7); 0.695 against 0.695 on the held-back spots. It fails and storm
work stops until better ridge wind exists. Wind slab alone reads 0.688 against 0.657: best of four looks, so a lead only.
**Decision.** `web/instability.html` shows three daily ranks for the regional map's steep spots at or above 2,200 m: storm from plain weather,
persistent and deep slab from the locked numbers, read but never refitted. `ops/instability.py` repeats the past-winter code and a unit
test holds the two together. The spots run a second time with the past-winter check's model settings, so later map changes do not move
the number. `config/instability_tab.json` (`tab.py`, ten past winters only) turns a value into a rank and gives, per group of days, how
often the bulletin listed the problem. Three groups, not four: with four the top one did not order the persistent days. Size is
shown for deep slab only (typical miss 0.26 against 0.34 for the average size; storm and persistent gain nothing).
**Consequences.** The word "unproven" stays until a part holds in July 2027 and the owner agrees. Forecast weather differs from ERA5. Its hourly wind has the same middle but a longer tail
(99th percentile 6.7 against 4.5 m/s), which put storm days at the top of the scale, so wind is matched to the record by percentile first. Inputs beyond the
ten winters are held at the edge and named on the page. Readings are kept once a day under `archive/region_live/<season>/instability/`.
The spring test still uses the frozen code and ERA5, not these readings. If bulletin writers read the page, their bulletins are no longer
fully independent of it; that is noted in the spring rules.

## ADR-890: an AI weather model as the backup for day 3 snowfall (owner, 2026-12-26)
**Context.** Day 3 snowfall of the main model's forecast comes from the nine-model average (ADR-405). Open-Meteo refuses that request on
some days, and the forecast then fell back to one GFS run, which misses storms.
**Test.** Pass marks written first. Candidate: the average of NOAA's two GraphCast runs (started from GFS and from ECMWF), scaled per plot to
the GFS total of the other winters, 6-hour amounts spread evenly. 2,426 forecasts through the main model, January 2022 to April 2026, three
plots, truth the depth sensors: day 3 miss 2.66 -> 2.46 cm (-7.6 %, range -11.0 to -4.2; 5 of 5 winters, all plots), false 5 cm calls 43 -> 19,
snow days caught 93 -> 116 of 317. On the 1,319 with the nine-model average, that average is still best (2.81 against 2.87 cm). Adding AI
models to the nine gained 1.2 % where 3 % was needed: not adopted.
**Decision.** Owner's card, "Build the backup". `ops/ai_backup.py` stores both runs' water at the plots, only on a day without a usable
nine-model average, and `day3_psum` picks nine-model average, then backup, then GFS. It needs both runs, as tested. Scales use all five
winters (1.001, 1.061, 1.209; `backup` in `config/forecast_blend.json`). The forecast records it as `weather.day3_snowfall.backup` and the page
names it. New data source: README section 6.
**Consequences.** On backup days the forecast calls no 15 cm day (0 of 58; GFS called 5), so a big storm on day 3 will read too low. The five
winters are the ones the check used. Parker Ridge and Tak Falls are untested and keep GFS. An issue already stored is not made again when
one of the files arrives later.

## ADR-930: the locked instability measure on 2023-24 to 2025-26 (owner, 2026-12-27; persistent holds, deep fails)
**Context.** The owner asked why the test had to wait for July 2027 and approved one look at the three kept-aside winters: this measure's bulletins and weather only.
Their pits stay closed, 2026-27 bulletins stay unread, and the July test is unchanged.
**Method.** Marks written first. Numbers of ADR-882, code of commit de31e2a, 48 spots, 525 days. The older bulletin archive stops in 2022-23; the same public service
lists later bulletins by date in the same layout (`fetch_bulletins.py`). Scored once with `three.py`.
**Result, weather plus ours against weather.** Persistent holds: 0.685 against 0.643, gain +0.042 (+0.015 to +0.070), better in 2 of 3 winters (+0.064, +0.064, -0.002).
Deep fails: 0.681 against 0.686, gain -0.005 (-0.035 to +0.025), better in 2 of 3 (+0.007, -0.085, +0.062). Both together, shown only: +0.027 (0.000 to +0.054).
**Follow-up, a lead only (all 13 winters were looked at before).** `daily_layers.py`, marks first: the part of our persistent number that weather and date do not explain, moved to other
days of the same winter, loses 0.052 (+0.032 to +0.073; 11 of 13 winters; +0.055 on the held-back spots). Other winters' same dates lose 0.041. The locked version on the three new winters: +0.066, +0.071,
+0.028. So the daily layers do carry signal. A first check, with the number held flat all winter, had suggested otherwise; it also removed the weather-driven part the weights were fitted with, so it is withdrawn.
2025-26 was weakest: the number moved least that winter, and across winters it helps more when it moves more.
**Winter 2022-23, scored once (owner's yes, 2026-12-27; marks first).** Persistent against weather: 0.720 v 0.680, +0.040, range -0.007 to +0.100: unclear by the one-winter marks. Daily layers moved to other days
(`unseen_winter.py`): -0.054, all 20 moves beaten: supports the lead. Beside: deep -0.005; both labels as one -0.010. Four unseen winters: persistent +0.041 (+0.017 to +0.067), deep -0.005, as one +0.018 (-0.004 to
+0.040). That winter's bulletins carry no title and are found by area id (`fetch_bulletins.py`). The snow model had trained on pits of 2022-23.

**Consequences.** The instability tab lists the four winters (owner's yes, 2026-12-27) and stays labelled unproven; nothing is refitted. These winters are used up for this measure. The snow model, but not these bulletins, had met pits of these winters before.

## ADR-940: a stronger weak-layer slab version (owner, 2026-12-27; no room, stopped at the first check)
**Question.** Can loading on the weak layer, a fading memory of it, or the share of weak spots beat the locked form (ADR-882)? Target: a persistent or a deep problem, since forecasters swap the labels.

**Result.** 14 used winters, each hidden (`scripts/instability_measure/stronger.py`, marks first): weather 0.661, locked form 0.678, all three added 0.682 (+0.004, -0.001 to +0.011), a small tree model on the same
inputs 0.677. One of the last two needed +0.010, so the single versions were not scored. Afterwards: repeating yesterday's bulletin scores 0.699; an invented signal right on 65% of days adds 0.012.

**Consequences.** Nothing is locked beside the July 2027 entry, which is unchanged. New formulas on these inputs are closed; reopen only with new information.

## ADR-941: the locked persistent slab number on Jasper's bulletins (owner's yes, 2026-12-27; fails)
**Test.** Scored once, marks first (`neighbour.py`), numbers of ADR-882 unchanged, on eight Jasper winters with stored weather (2012-13, 2013-14, 2016-17 to 2021-22). Spots: Banff's 48 steep slopes on three Jasper weather squares.
Because the numbers were fitted on Banff bulletins of the same winters, a refit without the judged winter had to pass too.

**Result.** 0.572 v weather 0.581: -0.010 (-0.041 to +0.030), 4 of 8 winters; refit -0.014. Daily layers moved to other days: -0.013, 5 of 8, unclear. Beside: deep -0.027. Afterwards: the two parks' bulletins agree little on this
problem (described avalanches: 53 shared days, 45 by chance), while our number is nearly the same in both.

**Consequences.** The gain over weather is claimed for Banff, Yoho and Kootenay only, and the instability tab says so once the owner merges it. July 2027 is unchanged. Jasper 2014-15 and 2015-16 stay unread.

## ADR-950: the Mac queue can run the model bank's trainings (owner's card, 2026-12-28)
**Context.** The bank judges an idea by switching it on in many models trained alike. Its recipe could not run in the Mac queue: it evolves 17 settings that `config/lab.yaml` keeps fixed, and an entry may not name another configuration. The early-season retrains the Mac did instead stopped gaining (seeds 117 to 129 all within 64.2 to 65.5), and the owner chose to stop them and ready the Mac for this.

**Decision.** One command, `snowagent lab bank-train --block N --seed S --run-id ID`, and a queue kind of the same name. The recipe is data in `config/model_bank/` (start genome, 65 evolving settings, the 17 to free, four blocks of hidden winters, a start hardness fix per block), and an entry chooses only block and seed. The 17 are freed by an environment variable the command sets for itself and its workers (`SNOWAGENT_FREE_GENES`); `config/lab.yaml`, its hash and every other run are unchanged. Letting the queue take any configuration was rejected: it would open far more than this needs.

**Guards.** Before round 1 the plan is refused if a hidden, locked or blind winter trains at either area. The start genome's round-1 score must equal the bank's, or the result is refused as made on other pits, weather or code. No hidden winter is scored. The winner's hardness fix is refitted without them (`fit_hardness_fix.py table` can now leave winters out).

**Consequences.** Nothing about the site, its model or any score changes. When pits, weather or the column model change, the bank and `start_scores` must be redone together; until then the command refuses its own result at the start-score check.

## ADR-951: the Mac queue's disk report stays on the Mac and covers only the runner's own folders (owner, 2026-12-29)

**Context.** The disk report (ADR-159, widened by ADR-168) measured the home folder and listed open files, and was
pushed to `mac-results`. That branch is public, so 43 reports showed private folder and file names there. The owner had
them removed, with their history, on 2026-12-29.

**Decision.** This replaces the disk-report parts of ADR-159 and ADR-168. The report is written to
`outputs/mac_queue/disk/` only and is never published. It measures a fixed list of the lab's own output folders by name
(`REPORT_FOLDERS`) and swap, and counts leftover work folders and processes. It lists no folder, open file or command
line. Separately, the publishing step refuses any path other than `results/` and `heartbeat.json`.

**Consequences.** The cloud sees free space (heartbeat) but not what filled the disk. A cause outside the lab's own
folders is no longer named; finding it is a separate, asked-for check. The guards and the recovery step are unchanged.

## ADR-952: the Mac queue waits while the owner's vault is open (owner's card, 2026-12-29)

**Context.** The queue had to be switched off by hand for a vault run, and could come back on unnoticed.

**Decision.** A tick first asks macOS for its list of open disk images (`hdiutil info -plist`). Any encrypted image, or one
with InfoEx in its file name or mount point, counts as the vault being open. The queue never reads a volume or an image
file, and keeps no name from the list. Open: the queue's running job is stopped with its workers and the tick ends
before any fetch, process listing or push. No clear answer: nothing new starts; a running job goes on (the low-disk
stop still works). The question is asked again just before a job starts. Once the vault is closed the stopped job resumes, without
costing an attempt.

**Private.** The wait is recorded in `runner.log` and at the top of `state.json`, both on the Mac only, never in `entries`,
which the public heartbeat carries.

**Consequences.** Any other encrypted disk image also holds the queue. A job may run for up to 5 minutes after the vault
opens. AI tools must still be closed first: this covers the queue only.

## ADR-900: layers named and cut in one search (2026-12-26, lab option, off)
**Context.** Drawing the pit's own layers with the site's rules loses about 6 points at Banff on weather alone (5.3 measured on 25 December). Switching rules off one by one:
the learned hardness fix costs 2.0, the lower trust in lone facets (ADR-204) 2.8, the joins 1.4. On real forecasts the first two help (0.8 and 0.2 on weather alone), so most of the
loss is not room. The drawing also cut the layers first and renamed them afterwards (second opinion, grain blend), so the cuts never saw the final names.
**Decision.** `proc_grain_blend: v1-cuts`, off by default, needs `col_layer_cuts`. The second opinion acts on the thin elements, then each plain element counts 0.2 as its own
grain and 0.8 as the grain blend's shares at its height, and one exact search picks cuts and names (`layer_cuts.Naming`). Crusts, ice and surface hoar stay the
column's. The ADR-790 prices are unchanged. A choice on an existing gene, so no stored genome or frozen entry changes.
**Test.** Marks written first; base = the fourth freeze's recipe; 95 stored models on winters hidden from them. This version: Banff +0.70 weather-only / +0.84 from a pit, Parker
+0.86 / +1.02; published at Banff +0.91 / +0.73 (seven rebuilds) and +0.60 / +0.57 (others). With prices repicked on other winters: +0.69 / +1.09, +1.27 / +0.85.
Choosing among 21 drawings per forecast by past look-alike pits added nothing over one fixed drawing.
**Consequences.** On the site model itself the gain is +0.30 / -0.02 at Banff (published +0.13 / +0.33), within chance, so no site change. It stays an off switch.
**Trained in (26 December).** Six 60-round trainings with it on from round 1, against the same starts with the frozen pieces switched on afterwards: mean of the four Banff numbers
+0.47 (90% -0.02 to +0.94; mark +0.5), so it fails narrowly. Against switching it on afterwards: +0.07, a tie. Not worth a training of its own.
Reports: lab/analysis/drawing-rework-2026-12-26 and drawing-retrain-2026-12-26 in the project folder.

## ADR-960: the site's main model draws layers with names and edges chosen together (owner's yes, 2026-12-29)
**Context.** ADR-900's drawing was off everywhere. The owner asked to switch it on for the site (card "Do both", 29 December 22:00 UTC; "yes on new layer drawing", 22:11).
**Decision.** `config/site_main_model.json` gets `col_layer_cuts: on` and `proc_grain_blend: v1-cuts` (`3972524578`, was `4a58533d4e`, kept in `site_main_model_previous.json`). Hedstrom
density, the third piece of the fourth freeze, is not switched on. `ops/main_model.site_rows` now draws this way: it reads the 21 networks once per run and hour of the day
(`grain_blend.run_shares`), the same shares as the lab's `case_shares`, never weather after the profile's hour. The snow itself (depth, water) does not change.
**Kept as it was.** `config/region_live.yaml` pins both settings off, so the regional map and its deep slab reading are the same; the instability numbers read the undrawn snow. The four frozen
blind entries are untouched and reproduce (`test_blind_frozen_reproduces`). With the code in and the switch off, all 2,160 past forecasts score the same, and this winter's 2,115 site profiles are equal to
those published on 29 December.
**Scores.** 1,080 open past forecasts, networks and thickness odds without the scored winter, against the site model before. Weather only / from a pit: Banff ours +0.90 (+0.32 to +1.55) / +0.49 (+0.04 to +0.94),
published +1.13 / +1.79; Parker Ridge +0.21 / +0.81, published +1.62 / +1.29. Bow Summit +0.85 / +0.11, Goat's Eye +1.13 / +0.98, Simpson -0.12 / +0.23 (65 forecasts, range about 2 either way). Weaker from a pit in
November (-0.5) and February (-0.3). These gains are larger than ADR-900's +0.30 / -0.02 because that base already had the freeze's pieces. Tak Falls was not looked at again: there the drawing
gave +1.5 / +1.3 on top of Hedstrom density (tak-frozen-pieces-2026-12-26).
**Weak layers, per 100 profiles.** False facets fall in every group (Banff 41 to 37 on weather alone, 40 to 33 from a pit). False crusts fall at Parker Ridge (36 to 25 from a pit) but rise at Banff from a pit,
29 to 46, mostly in April (0.37 to 1.63 a profile, while real crusts found go from 0.69 to 1.20 of 1.81). All kinds together, Banff from a pit draws more false ones than before (76 to 89).
The April score still gains 2.1. Real facet layers found at Banff from a pit fall from 73 to 68 per 100 profiles.
**Limits.** The site model trained on these winters. The three check winters and this winter's pits were not scored. The confidence, "what to check", "since the last pit" and past-winter hardness
tables were counted on earlier versions and are not rebuilt. The first daily run after the merge makes every 3-day forecast of this winter again.
**Undo.** Copy `site_main_model_previous.json` back. Report: lab/analysis/site-new-drawing-2026-12-29.

## ADR-961: a thin crust is drawn from a pit only where there is enough of one (prepared 2026-12-29, off until the owner's merge)
**Context.** ADR-960's drawing made false crusts at the Banff plots from a pit more common, mostly in April (0.37 to 1.63 a profile; 1.81 real ones). Cause: from a pit a drawn layer costs only 5 mm, crusts
do not take part in the network's naming, and the old late-winter limit of eight layers no longer acts, so nearly every 3 cm crust of a melting pack was drawn.
**Decision.** New fixed gene `col_crust_price_m` (0 = off): with `col_layer_cuts` on, a melt-freeze crust costs that much more than another layer. It acts only from a start pit and not at Parker Ridge, which
does not have the problem. The site's main model gets 0.005 (`dab696a510`, was `3972524578`, kept in `site_main_model_previous.json`). The simulated snow, weather-only runs, Parker Ridge, the regional map and
the frozen entries do not change.
**First test, NOT passed.** Twelve versions on open past winters, the pick remade with each winter left out. False April crusts 0.59 a profile and real ones 1.09, as asked; but published -0.13 at Banff and ours
-0.16 at Parker Ridge, over the -0.10 allowed. Both came from the few winters whose pick was another version (a higher price for every layer).
**Second test, passed.** The one rule above, fixed before the run, at the Banff plots only (a narrowing made after the first result). 23 stored models, each on winters it never saw: false April crusts 1.61 to
0.53 (all 18 models with an April winter), real ones found 1.00 to 0.93, ours +0.09 (90% +0.05 to +0.14, 18 winters up, 4 down), published +0.14 (+0.02 to +0.27).
**Site model.** Banff from a pit: false April crusts 1.63 to 0.61, real ones 1.20 to 1.11, ours +0.08 (+0.04 to +0.13), published +0.02 (-0.20 to +0.22). Over the year false crusts go from 46 to 29 per 100 profiles
(as before ADR-960) and real ones found from 36 to 33. The published April score of the site model alone is 0.8 lower on 54 pits, on the bank's models 0.2 higher.
**Limits.** The second test uses the same past pits as the first, so it checks the rule on other models, not on new snow. The three check winters and this winter's pits were not scored. None of this
winter's site profiles so far changes. **Undo.** Copy `site_main_model_previous.json` back. Report: lab/analysis/april-crusts-2026-12-29.

## ADR-1000: grain colours of the AWSOME dashboards (owner's ask, 2026-12-31)
**Context.** The pages drew grain types in the older international colours (new snow green, crusts dark red, surface hoar magenta). The owner asked to bring profiles up to the standard the AWSOME site uses.
**Decision.** The palette of Horton, Nowak and Haegeli (2020), as in the AWSOME viewer and the R package sarp.snowprofile: PP and graupel ffde00, DF f1f501, RG ffccd9, FCxr dacef4, FC b2edff, DH 4678e8, SH
ee3a1d, MF d5ebb5, MFcr addd8e, IF a3ddbb, machine-made 999999. Layers get a thin grey outline because several colours are pale. The table lives in `forecast/plots.py` and in each page's `GRAIN`; a test keeps
them equal. The weather explorer and the morning meeting take the same colours in their own repositories.
**Limits.** New snow and graupel can only be told apart by the hover text. **Undo.** Revert this commit; no data changes.

## ADR-1001: SK38-CCL replaces the Swiss instability model (owner's ask, 2026-12-31)
**Context.** The owner asked to move from punstable (Mayer et al. 2022, ADR-192) to the number the AWSOME dashboards show, to take punstable out of the system completely, and to work the new one out from our own models' layers.
**Decision.** `lab/services/sk38_ccl.py`: critical crack length over the crack a skier starts, on a virtual 38 degree slope, written from the published equations (Gaume et al. 2017, Richter et al. 2019, Monti et al. 2016, Gaume and Reuter 2017). Under 1 a skier's crack could spread; capped at 5; no value for the top element or for layers the ski sinks through. Nothing is copied from the AWSOME code (AGPL-3), which was only used to compare answers: 2,976 of 3,000 random profiles agree within 0.002; the other 24 have a crust that stops the ski exactly at its own top. The forest, its stored trees, its fixtures and the scripts that trained and scored it are removed (git history keeps them). The July 2027 tests are not touched: they run from their own locked commit. The empty `p_unstable` slot in the forecast data contract stays, because changing a contract needs the owner's word.
**Data shape.** Region files and issued forecasts carry `ccl` (`[lowest value, depth in cm of that layer's top]`) where they carried `pmax`; the third number of a layer is now SK38-CCL, so low is unstable. Past winters' map files lose the old number and gain the new one at the next rebuild. Issued files already in `archive/` are left as they were.
**Test (marks written before scoring, past winters only, used before).** 698 pits, two starts, 24 winters, hits within 10 cm of the broken layer: SK38-CCL 44.6%, punstable 33.5%, chance 33.7%, depth alone 55.1%, SK38 57.4%. Passes the mark to replace punstable (+11.1, 90% range +4.5 to +17.9); fails the marks to stand level with SK38 or above depth alone, so it may not be described as finding the weak layer. The average of eleven strong models does not beat the main model (-0.4), so the main model is used alone. Days (48 start-zone spots, 1,569 days, danger considerable or higher): lowest value 0.675 against 0.693 for 3-day snow, failing its mark (+0.02); SK38 typical spot 0.597.
**Limits.** Not tuned here. The dashboards' cut-offs do not fit this model (97% of spot-days "rather stable"). Grain size comes from the grain table, not the model. Decision support only, not an avalanche forecast. **Undo.** Revert this commit.

## ADR-1010: site cleanup, step 1: five menu items, one colour table, one date style (owner's ask, 2026-12-31)
**Context.** The owner asked to modernize, organize and clean up the site, and chose to start the plan in its order. The six-item menu ran off the edge of a phone, the weak layer tracker drew facets and depth hoar in
its own colours, dates were written two ways, and "How it works" gave another score than the research page.
**Decision.** The menu has five items: Today, Profiles, Map, Instability, Research. Weak layers and Deep slab become tabs of Instability; their addresses do not change. `web/common.js` holds the grain colours
(ADR-1000), their names and the date format; the weak layer, deep slab, instability and judging pages use it now, the others move to it as each is redone. "How it works" quotes the research page's scores (64.1
for the 9 December version, 61.1 best SNOWPACK, 58.4 plain SNOWPACK) and says that the 29 December version has not been scored on those winters.
**Limits.** The Map and Research pages only get the new menu here: other work is open on both. Display only: no model, data or score changes. **Undo.** Revert the commit.

## ADR-1011: site cleanup, step 2: shared look and a shorter Today page (owner's ask, 2026-12-31)
**Context.** Step 2 of the owner's cleanup plan. The Today page had grown to about 9 phone screens: every card added since ADR-256 was shown in full, and each page kept its own copy of the grain table and text styles.
**Decision.** A Today card shows the depth and its 7-day change, the profile, the weak layer to watch first (marked on the profile), the depth in 3 days with the range of the weather models, and how the depth compares with
past winters. The plain sentences, sensor strip, models one by one, chance of a big snow day, ten-day range, layers to check and print link move unchanged under "More detail". Two cautions are never folded: "trust this one
less", and a chance of 30% or more of a big snow day. All profiles share one height scale, so depths compare by eye. Input errors and warnings from `status.json`, and a missed daily update, show at the top of the page; small notes stay on
Profiles. The explanation of the page is kept, folded. `web/common.js` now holds the only grain table except the Map's, and the small profile drawing; the text pages share one copy of their styles.
**Limits.** The Map page keeps its own table until its redesign (step 5). The large drawings on Profiles wait for step 3. Display only: no model, data or score changes. **Undo.** Revert the commit.

## ADR-1012: site cleanup, step 3: one comparison and four tabs on Profiles (owner's ask, 2026-12-31)
**Context.** Step 3 of the owner's cleanup plan. Profiles stacked 17 cards over about 17 phone screens, and drew the main model's profile, the pit and the season picture twice each.
**Decision.** The side-by-side card and the old simulated and observed cards become one comparison: the model chosen in the menus, the pit within 24 hours, and one more model under "Compare with" (off at first; kept in the link as `vs`).
Under it, four tabs hold every other card once: Layers (what to check, since the pit, test breaks, layer dates, reported surface hoar), Season (every model on one height scale, then snow depth), Weather (inputs, what-if, data status) and
Reports and scores (scores, public reports, upload). Only the open tab is drawn. The notes on how to read the profile, the main model's label and its trace are folded under the comparison, uncut. The page label, input warnings, the "not
validated" note of experimental agents and "trust this profile less today" stay in view above the tabs; small input notes fold. A link to a card (`#since-card`, `#upload-card`) opens its tab; `tab` in the link keeps the open one.
**Limits.** Display only: no model, data or score changes. **Undo.** Revert the commit.

## ADR-1013: site cleanup, step 4a: folded tests on the Instability pages (owner's ask, 2026-12-31)
**Context.** Step 4 of the owner's cleanup plan. The three Instability pages ran 6 to 7 phone screens, mostly tables of past tests and notes on method.
**Decision.** The warning, today's readings and the winter charts stay in view. Tables of past days and tests, the eleven deep slab questions, the notes on how each number is made and "How much to trust this" become folded sections, with their text
unchanged; one repeated plain sentence says what the deep slab checklist is. On the weak layer page the season chart moves above the reported surface hoar. The Map page writes "Big Bend" for that station and drops decision numbers from its menu.
**Limits.** The Research page follows as its own step. Display only: no model, data or score changes. **Undo.** Revert the commit.

## ADR-1014: site cleanup, step 4b: a short Research page and a full test record (owner's ask, 2026-12-31)
**Context.** Step 4 of the owner's cleanup plan. The research page ran about 40 phone screens, so the answer to "how good is it?" and this winter's blind test were hard to find.
**Decision.** `research.html` is a summary: scores on the three winters kept out of training beside SNOWPACK, copying the last pit and a second observer, with the limits next to them; the blind test, drawn from `data/blind_test.json` (our frozen main model entries only); the newest day of updates, first sentence shown; the newest model change. The old page moves to `test-record.html` with its text unchanged, and links to its sections forward there. "How it works" gets a short plain explanation; its details are folded, unchanged, and the older "In short" text, which repeated them, goes. `site.js` opens a folded section when a link points inside it. A test keeps the headline scores the same on the three pages.
**Limits.** The 23 December wording inside the record is not updated. Display only: no model, data or score changes. **Undo.** Revert the commit.

## ADR-1015: site cleanup, step 5: map first, one model setting, page guards (owner's ask, 2026-12-31)
**Context.** Last step of the owner's cleanup plan. The map page ran 11.5 phone screens, with seven controls and a menu of six model settings, and its files were 77 MB.
**Decision.** Winter, colour and time stay in view above the map; the other options, the overview tables, the checks and the caveats fold with their text unchanged. A picked spot opens in a side panel (under the map on a phone). Only the main setting stays on the site: `index.json` keeps that setting's numbers, unchanged, and the five older settings' files leave `web/`, with a copy in the project folder and in git history. `test_web_guards.py` limits the words in view on each page and refuses internal codes there; `test_grain_colours.py` allows one colour table. A page over its limit needs something folded or moved, not a higher limit.
**Limits.** The 2.5 km hexagons are a later layer choice in the same panel; there is no hazard class on the map. No model, data or score changes. **Undo.** Revert the commit.

## ADR-1020: pit records written as CAAML v6 files (owner's card "Build it, all pits", 2026-12-31)
**Context.** Pits come as PDFs, photos, SnowPro files and a few CAAML files. The code could read CAAML but not write it. The owner asked for standard files for every pit, kept private.
**Decision.** `snowagent obs caaml` (`obs/caaml_write.py`) converts the observed records, so a PDF or photo is first read into a record as before. Namespace v6.0.3, which niViz reads and writes; the layout follows the published schema (its current file calls itself v6.0.4; only the version in the namespace differs in what we use). One file a pit: repeated exports of one pit give one file, a pit without a date or layers gives none and is listed. The files go to `data/` (git-ignored) or a private folder, never to git, because they hold the observers' own notes.
**Nothing made up.** Missing values are left out. What CAAML has no code for goes into a comment: deep tap and shovel tests, tests without a depth, wind words, a second hardness at the bottom of a layer. The schema has a pair of fields for that hardness, but niViz draws them wrongly. A compression test written "Hard 6" becomes CTH, not 6 taps; the comment keeps the original words.
**Grouping.** Failures of one kind of test at different depths share one element, because niViz draws only the first element of a kind. It does not mean they came from one column.
**Checks.** Every file is read back and its layers, snow depth and time compared with the record on every run; a difference makes the command fail. **Undo.** Remove the command; nothing reads the files.

## ADR-1021: the CAAML files take the rest of the pit sheet from the SnowPro original (audit of 2026-12-31)
**Context.** An independent audit of the 1,224 CAAML files found the layers right but the rest of the sheet incomplete for the pits that came as SnowPro files: weather, penetration, aspect, wetness and surface grains were missing without a word, and 194 pits carried the program's title instead of the place. The observed records do not hold these fields.
**Decision.** `snowpro.sheet_details` reads them from the original, and the CAAML export adds them (`caaml_write.with_sheet_details`) when the original is there and has the record's checksum. The observed records keep their fields and values, because the lab cases, site matching and scores read them.
**Read or inferred.** SnowPro 2.1 stores the sky and wind as menu numbers and SnowPro 3 the aspect; no table of them was found. The order is inferred from the archive, so these go in a comment with the number and "probably", never in the CAAML field.
**Also.** Old rutschblock results get their CAAML element. When a SnowPro Plus file marks every layer as rimed the mark is left out and the file says so. A date settled by the file's name says so. The lowest layer of 2010-01-23 Crowfoot Glades ends where the pit did, 47 cm above the ground, in the CAAML file only; the record still runs to the ground.
**Records changed.** Three codes of the 1990 snow classification were translated to the wrong subtype: 5b is DHch (was DHpr), 5c is DHla (was DHch), 4b is FCsf (was FC). 46 grain entries in 33 pits. Everything that scores or groups pits uses the main type (depth hoar, facets), which does not change. Seven SnowPro 2.1 pits of 1998 and 1999 were stored upside down: the file's level indicator (last header value) is 1, which means depths from the surface, as `LayerDown=1` does in version 3 (ADR-775). One of them says "Profile done from top down", and new snow sits on top once turned. None is at a study plot or has a site key, so no lab case, training pit or score changes. **Still to check.** Two pits (2012-12-08 St Nicholas, 2014-02-18 Goat's Eye) have a ground colder than the surface; they are kept as recorded and the CAAML file says so. **Misread charts.** A second audit found nine hardness values in seven chart readings that differ from the sheet, and one 2002 Takakkaw chart that repeats a pit of 10 January 2002 under a printed date of 17 November. `observations/caaml_corrections.json` corrects them in the CAAML files only. The transcriptions and records, which training and scoring read, are unchanged; correcting those is the owner's call. A third audit found one test missed on a chart (2016-02-25 Bow Summit, CT23 SP at 92 cm); the owner chose "Add it to the CAAML file only" (card, 2026-12-31), so the same file adds it (`tests_missed`). **Undo.** Revert; the export then writes the shorter files again.

## ADR-1022: SK38-CCL accuracy: tested at pits and across start zones; first cut-offs of our own; nothing changed in the model (owner's priority, 2026-12-31 to 2027-01-01)
**Context.** The owner put SK38-CCL accuracy first ("when I say SK38 I mean SK38-CCL"), then asked for the route others take: grow grain size, feed it to SK38-CCL, fit cut-offs to our own snow. Seventeen test cards, marks written first, in `/lab/analysis/sk38-accuracy-2026-12-31` (report.md). Training winters only at pits; the 2012-22 bulletins as fitting ground, used before.
**At single pits (698 with a test).** No version of SK38 or SK38-CCL sorts touchy persistent layers from the rest beyond depth, on the model's layers or the observers' own; published layer picking (relative threshold sum, multi-layer SK38) does not help. The model's weak-layer hardness follows the pit's about as well as a pit dug two to three weeks earlier does (rank link 0.37 against 0.36).
**Tried and not kept.** Hardness correction off (worse). A hardness fit from layer properties and history (worse than the drawn hardness). A per-element grain-growth tally after Marbouty (1980), built into the column and its compiled copy on a branch with every other output identical: it matches measured grain size better than the table (0.42 against 0.27) and sorts sudden breaks at pits (0.77 against 0.60 for depth), but inside SK38-CCL it lowers the start-zone score (0.750, and 0.739 with a rounding term, against 0.815), and beside SK38-CCL it adds nothing (0.810). Removed again; the commits stay in the branch history of pull request 350.
**Kept as a finding.** SK38-CCL as merged (ADR-1001), read as the share of start zones under a cut-off, sorts the forecasters' "likely or higher" persistent-slab days at 0.815 inside hidden winters (3-day snow 0.702, season 0.670). A fixed rule has true skill 0.44 (snow 0.25, season 0.20). Fitted on ten winters: alpine under 1.0 in at least 7% of start zones; treeline under 1.3 in at least 27%. It over-calls (about one call in five is such a day) and cannot say whether the problem is listed. **Decision.** No code change. These cut-offs are the starting point for the likelihood step of the hazard work; their clean test is July 2027. The site's test record carries the write-up.

**Audit addendum (2027-01-01, owner's card "Yes, add it").** An independent re-run from the raw files reproduced tests 1, 2, 15 and 18 exactly and test 14 to two places (`/lab/analysis/sk38-audit-2027-01-01`). It added the comparison tests 14 and 15 left out: the fuller weather line of the start-zone hazard study (snow over 1, 3, 7, 14 and 30 days, days since snow, depth, cubic season; winters hidden; not tuned). That line sorts the "likely or higher" days at 0.822 against 0.813 for the SK38-CCL share (difference -0.009, 90% range -0.040 to +0.023) and as a rule has true skill 0.57 against 0.44 (-0.13, -0.20 to -0.04); weather plus SK38-CCL gains +0.006 (-0.018 to +0.025). Plain SK38 share 0.500; other winters' reading on the same dates 0.612. So "SK38-CCL works across start zones" is narrowed to: it sorts these days as well as a weather-history line and is not shown to add to it on 2012-22. The check was added after the scores, on used winters. The July 2027 test scores the weather line beside the reading. The 0.815 reading was test 14's comparison arm, not its marked one. No code change.

## ADR-1024: alpine persistent slab chart on the regional map page, research (owner, 2026-12-31: "the hazard chart needs (where it exists) to be for alpine terrain"; card 2027-01-01 "Merge, then start hazard chart")
**Decision.** A folded section on the regional map page draws one dot a day: likelihood against size for the alpine band. Likelihood is the share of alpine start zones whose lowest SK38-CCL in a buried persistent layer is under 1.0: under 1% unlikely, 1 to 7% possible, 7 to 30% likely, 30% and over very likely (7% is the level fitted in ADR-1022; 1% and 30% were written down before the check). On ten past winters the forecasters rated persistent slabs likely or higher on 2%, 6%, 19% and 26% of days in those steps. Size is the middle depth of that layer on AWSOME's steps and is labelled a rough guide: it tracks the forecasters' size weakly (0.22; snow depth 0.43).
**Scope.** Not a danger rating and not the rule locked on 2026-12-31, which is unchanged and scored in July 2027. The page reads `research-data/start-zones/alpine_chart.json`, a snapshot to 2026-12-31 made from the start-zone runs on 2.5 km weather; a daily refresh is a later step for the daily update. **Undo.** Remove the fold, `region-alpine-chart.js` and the data file. **Colours and refresh (owner's cards, 2027-01-01).** The dots and bands take the danger scale's green, yellow, orange and red by likelihood step, and the page says they are not a danger rating. The daily update adds one day each morning with `/mnt/project-files/lab/ops/alpine-chart-daily/refresh.py` (fetches the hexagons' 2.5 km weather, reruns the alpine start zones, appends; earlier days are never rewritten).

## ADR-1025: SK38-CCL through the season and by layer, at the study plots and the map's named places; research page (owner, 2027-01-01: "Create a time series and profile version of sk38 structures for the sites on the regional map and study plots")
**Decision.** A fourth tab under Instability, "Skier reading" (`web/sk38.html`, `sk38.js`), shows for one place: the season as a picture (one column a day, each layer coloured by its SK38-CCL or by its snow type), the lowest reading each day as a line, and one day's profile with a bar per layer. Places: the study plots (every season the main model runs) and the regional map's named places and station check spots (this winter, from 1 November, with the forecast days marked). The map's place panel links to it.
**Data.** The calculation is ADR-1001's, unchanged (`lab.services.sk38_ccl.column_sk38_ccl` on the model's own column). `web/sk38_series.py` only keeps it for each day's 18 UTC column: `ops.main_model.step_season` fills it during the season run it already makes (`research-data/sk38/<plot>_<season>.json`), and `ops.region_live.run_spot` during the map's daily run (`research-data/region/live/sk38/<spot>.json`, one small file per place, read on demand; the map's own spot file is unchanged). Neighbouring elements with the same grain and reading are written as one layer; nothing else is merged. No new model run, no data contract changed (`web/data` files are as before), and a failure never stops the update.
**Wording.** The audit (ADR-1022 addendum) found the reading is not shown to add to the weather record, and the published cut-offs do not fit this model. So the page draws no line at 1, uses no stable/unstable words, and says so. The colour scale runs 0 to 3 (the map's runs to 1.5) so that layers above 1.5 still differ. **Limits.** The study plots are flat; the reading treats every place as a 38 degree slope. The plots' layers are the model's working elements, so they can be cut differently from the drawn profiles (ADR-900/960). The plots' three-day forecasts are not included yet. **Undo.** Remove the tab, the two page files and the two hooks.
**Addendum: past winters at the study plots (owner's card, 2027-01-01 "Past winters on Skier tab").** Every finished winter the site lists for a study plot, 1996-97 to 2025-26, was rerun once with the main model as it stood on 2027-01-01 (genome dab696a510) and its file is kept in git (`web/research-data/sk38/<plot>_<season>.json`, added with `git add -f`; the folder stays ignored so that the live season's file and the index, which the daily update writes, are not committed). Station weather from the first station winter, reanalysis (the plot's ERA5 transfer) before it; each file says which (`mode`) and the page says so. These are replays, not forecasts made at the time: the model was trained on pits from most of these winters and restarts from each pit. Nothing was scored, no rating or avalanche record was read, and the held-back winters 2023-26 are shown to look at only. A snapshot: after a main model change the past winters keep the old model's run id until `snowagent update main-model --season <year>` is rerun and the files added again.

## ADR-1026: grain types the chart reading left blank, filled in the CAAML files only (outside audit, 2027-01-01)
**Context.** An outside reader (Antigravity) read 50 of the 158 chart pits nobody had read by eye, 386 layers and 90 test results, without seeing the files first. It found no wrong date, depth, boundary, hardness or test score. Of its 56 listed differences, checked one by one against the sheets, 43 are storage choices (the detail is in the file's notes), 6 are its own misreads ("=" is the rain crust IFrc in the 2009 international classification, as the files say; Q3 is printed on the sheets), one is unclear, and six are real gaps: three grain types drawn on the sheet and left blank, and three second grain sizes missing from the file's note.
**Symbols.** Settled from the tables of the 2009 International Classification for Seasonal Snow on the Ground: the rounded arch with a crossbar and no box beneath is DHla (large striated depth hoar), not DHxr; the V with a crossbar is PPrm (rime), as ADR-775 already had it. The same two symbols were blank on 13 more layers in 11 pits; all were read on their sheets and match.
**Decision.** `observations/caaml_corrections.json` gains `grain_form` (fills a blank only, main or second type) and `grain_size_2` (for the layer's note); `caaml_write.corrected` applies them and says so in the file. 16 layers get a grain type (9 DHla, 2 DH on the one Avanet sheet, whose symbol has a flat top, so the class is recorded; 7 PPrm) and 3 layers their second grain size, in 16 files. The transcriptions, and so training and scoring, are not changed: ADR-775 left these symbols blank in the check winters on purpose, and the records wait for the spring pass with the hardness fixes of ADR-1021. Six of the seven PPrm layers are 14 to 45 cm thick, which is thick for rime; the file records the symbol as drawn.
**Not done.** 108 of the 158 chart pits are still unread by eye.

## ADR-1027: 2.5 km hexagon layer on the regional map, research preview (owner's card, 2027-01-02: "Hexagon layer on the map")
**Decision.** Under "This winter" the regional map gets a tick under "More map options" (the three controls in view stay three, ADR-1015), off by default (`region.html?hex` opens with it on), that draws the 683 hexagons of 2.5 km (ADR-1022's grid, the HRDPS spacing) under the roads and spots. Each hexagon is coloured by SK38-CCL (ADR-1001, unchanged) of the weakest layer at its typical start zone: the area-weighted median over the hexagon's start zones, for the alpine (default), treeline, below-treeline or all height bands, with the range across the zones, that layer's depth and the snow depth on hover or tap. A hexagon with no start zone is an outline; one whose zones hold nothing to read is grey. Nothing is interpolated.
**Data.** `scripts/build_hex_layer.py` runs the site's main model at all 3,342 start zones with the live map's settings and the day's snowfall factors on the saved 2.5 km weather (GFS to 21 Oct, HRDPS at the nearest map spot 22 Oct to 10 Nov, HRDPS at each hexagon from 11 Nov) and `snowagent.web.hex_layer` gathers it into `web/research-data/start-zones/hexagons.json` with run id, settings, weather and model hashes. The committed file is a snapshot for 2027-01-01 (0 failed runs, 529 hexagons with a reading, median 1.84); a daily refresh is a later step for the daily update, like the alpine chart's.
**Limits (owner, audit of 2027-01-01).** Research preview and decision support only. No hazard class, no cut-off at 1 and no stable/unstable wording on the layer; the colour scale runs 0 to 3 as on the Skier reading tab, and dots coloured by the weakest layer share it while the hexagons are on. The note under the map says the reading sorted past days no better than the weather record alone, and that nothing was compared with this winter's pits or bulletins. No wind loading; terrain from 90 m layers. This winter's ratings, 2026-27 pits and InfoEx were not read. **Undo.** Remove the tick, `region-hex.js`, the data file and the few lines marked ADR-1027 in `region.js`.
**Addendum, 2027-01-02 (owner's card "Do all three").** The map's older SK38-CCL wording follows the same limits: the dot legend, the profile's layer bars, the spot forecast table and the caveat no longer state a cut-off at 1; the dashed line at 1 beside the profile is removed and the bars take the map's colour scale. `unstable_below` stays in the map index but the page no longer reads it. The alpine and treeline charts (ADR-1024, ADR-1028) keep their stated steps.

## ADR-1028: treeline persistent slab chart on the regional map page, research (owner's card, 2027-01-02 "Do A, B and C": C, a treeline version of the alpine chart)
**Decision.** A second folded section on the regional map page, a twin of ADR-1024's for the treeline band. Likelihood is the share of treeline start zones (1,043) whose lowest SK38-CCL in a buried persistent layer is under 1.3: under 5% unlikely, 5 to 27% possible, 27 to 60% likely, 60% and over very likely. 27% at 1.3 is the level fitted in ADR-1022 (test 15); 5% and 60% were written down, with a hash, before the check (`/mnt/project-files/lab/analysis/sk38-accuracy-2026-12-31/treeline-chart/rule.md`) and not changed after it. Size is the middle depth of that layer on AWSOME's steps. Same colours as the alpine chart (the danger scale's, by likelihood step), and the page says they are not a danger rating.
**Check shown, not a pass mark.** Ten past winters (2012-22, the fitting ground, used before; every fifth start zone rerun, the alpine table reproduced exactly from the same run): the forecasters rated persistent slabs likely or higher on 2%, 3%, 14% and 30% of days in the four steps (857, 373, 287 and 237 days); treeline danger averaged 1.8, 2.0, 2.3 and 2.7; a persistent avalanche was reported on 20%, 25%, 34% and 43%. Size tracks the forecasters' size weakly (rank link 0.26). **Wording.** Because of the audit (ADR-1022 addendum: a fuller weather record sorts the "likely" days as well as the reading), both folds now say the reading is not shown to add to the weather record; the treeline fold also says most of its "likely" days were not likely days for the forecasters and that size is a weak guide.
**Scope.** Not a danger rating and not the rule locked on 2026-12-31. `web/region-alpine-chart.js` now draws both charts, each from its own file (`research-data/start-zones/treeline_chart.json` carries band, cut-off and steps). The file starts with 15 Nov 2026 to 1 Jan 2027 from the start-zone runs on 2.5 km weather; the daily update can add a day with `/mnt/project-files/lab/ops/treeline-chart-daily/refresh.py` (about 4.5 minutes, run after the alpine one so the weather is already fetched; earlier days are never rewritten). No model, score or data contract changed; this winter's ratings and pits unread. **Undo.** Remove the fold, the data file and its line in `STATIC_FILES`.

## ADR-1029: four more blank grain types filled in the CAAML files only (by-eye check of the last 108 chart pits, 2027-01-02)
**Context.** ADR-1026 left 108 of the 158 chart pits unread by eye. All 108 were read blind against their sheets (87 SnowPilot, 21 Propagation Labs charts; 896 layers, 132 test results; winters 2019-20 to 2025-26, none from 2026-27). No wrong date, depth, boundary, hardness, grain type, grain size or test score was found. Every chart pit has now been read by eye at least once.
**Gaps.** Five layers carry a symbol the first reading left blank. Four can be named by rules already on record: the flat-topped arch with a crossbar at the base of 2026-01-12 Goat's Eye is depth hoar (class DH only, as for the flat-topped symbol of ADR-1026); the second type in brackets on the two lowest layers of 2020-01-09 Bow Summit is DHla; the thin dash at 68-67 cm on 2020-12-09 Dolomite Shoulder is a sun crust (IFsc) because the observer's layer note says "Dec. 7th SC" (ADR-775: a dash is a sun crust only where the note says so).
**Decision.** Four `grain_form` entries in `observations/caaml_corrections.json`, applied by the existing `caaml_write.corrected`; no code change. The transcriptions, and so training and scoring, are not changed (spring pass, with ADR-1021 and ADR-1026).
**Not done.** The same dash at 176-174 cm on 2020-04-11 Goat's Eye stays blank: no note calls it a sun crust. Three thin crusts (2025-12-24 Vermillion, 2025-12-20 Bow Summit) keep a blank hardness because the test label box hides the end of the bar on the sheet. Three rounded depth hoar symbols on the Simpson sheet of 2023-03-06 stay plain DH where 2022-02-24 Bow Summit has DHxr; same family.


## ADR-1030: keep the what-if already made from a stored forecast when that forecast's weather can no longer be rebuilt exactly (owner's card, 2027-01-02 "Do all three")
**Context.** `build_what_if` (ADR-695) rebuilds the weather of the newest issued forecast and refuses to run unless its hash equals the one the forecast was stored with. In a season with a station gap, `baseline/assemble.py` fills the missing temperature hours with the reanalysis or forecast series plus a constant offset, the mean of station minus that series over every overlapping hour up to `now`. Goat's Eye 2026-27 has six such hours (1 October, 16 to 21 UTC). Each new station hour moves the mean, so the forcing hash of an already-issued forecast changes in any build that has more station hours than the build that issued it and issues no new forecast (evening pit pickup, off-schedule publishes). On 2027-01-01 the step then deleted the Goat's Eye what-if and `update publish` refused because the deployed site listed a file the build lacked. The daily update thread reported that cutting the data at the issuing build's hour reproduces the stored hash exactly.
**Decision.** When the weather cannot be reproduced (hash differs, or no forecast weather), keep the existing `<season>_main_whatif.json` untouched if it was made from the same stored forecast: same `issue`, same `forecast.forcing_hash`, same `model` block, same what-if `version`, and it has runs. The plot is returned in `plots` and in a new `kept` list. In every other case the file is dropped as before. The kept file is exactly the what-if of the forecast the page shows beside it, so traceability (principle 2) holds: its hashes are those of the stored forecast.
**Not done.** The fill offset is not frozen or changed: that would alter the weather record the model runs on, a model-behaviour change needing its own verification. The what-if is not rebuilt on the new, slightly different weather either, since it would then no longer match the stored forecast it is shown against.
