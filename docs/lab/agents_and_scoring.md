# Snowpack Agent Lab: agents, scoring and competitions

Research and decision support only, not an avalanche forecast. Milestone 3 (ADR-060 to ADR-065); SNOWPACK physics
genes milestone 5 (ADR-070). The benchmark cases these agents run on are described in `benchmark_protocol.md`.

## 1. Genomes

An agent is its genome: a family and a flat map of genes (`lab.schemas.genome`, ADR-061). The allow-list is
`config/lab.yaml` `genome:` (part of the config hash): each gene has a kind (float, int, choice), a range or choices,
a default, a unit and a meaning; each family names the gene blocks it carries.

| family | blocks | genes |
|---|---|---|
| persistence | pit, forcing, new_snow, settlement, uncertainty | 20 |
| weather_rule | forcing, new_snow, settlement, crust, facets, surface_hoar, rule_pit, uncertainty | 31 |
| analogue | analogue, uncertainty | 13 |
| snowpack | engine_output, uncertainty, snowpack_physics, snowpack_weak_layers, snowpack_depth_hoar, snowpack_snowfall, snowpack_new_weak, snowpack_era5_precip | 38 |
| hybrid | blend, pit, forcing, new_snow, uncertainty, snowpack_physics, snowpack_weak_layers, snowpack_depth_hoar, snowpack_snowfall, snowpack_era5_precip | 52 |
| column (opt-in, ADR-118) | col_forcing, new_snow, col_energy, col_settlement, col_water, col_metamorphism, col_surface_hoar, col_output, engine_output, uncertainty, col_switches (ADR-128: one fixed switch, never evolved) | 43 |
| process (opt-in, ADR-120) | plot_snowfall, col_metamorphism, col_surface_hoar, col_output, engine_output, uncertainty, proc_switches, proc_strengths | 45 |
| story (opt-in, ADR-120) | plot_snowfall, story_facets, story_depth_hoar, story_surface, col_output, engine_output, uncertainty | 31 |
| recipe (opt-in, ADR-120) | plot_snowfall, col_settlement, rcp_surface, rcp_crust, rcp_pack, col_output, engine_output, uncertainty | 39 |
| scorecard (opt-in, ADR-122) | col_metamorphism, col_surface_hoar, col_output, engine_output, uncertainty, sc_dials, sc_shelter | 39 |

A genome holds no profile, layer, date, pit or case field, at most 64 genes and 4096 bytes of JSON; unknown,
missing or out-of-range genes are rejected. Identity is the genome hash (sha256 of schema version, family and
genes); the agent id is `<family>-<first 10 hex>`. `lab.genome`: `default_genome(family)`, `load_genome(path)`,
`save_genome`, `mutate(genome, strength, rng)` and `crossover(a, b, rng)` (pure, seeded, always valid).

A genome file:

```json
{"schema_version": "lab-genome-4", "family": "persistence", "label": "persistence-trusting",
 "genes": {"pit_trust": 0.9, "depth_change_weight": 0.8, "...": "every gene of the family's blocks"}}
```

Genome schema `lab-genome-3` (milestone 5) added the `snowpack_physics` block. A `lab-genome-2` file still loads:
`load_genome` fills the physics genes at their defaults (which reproduce the old engine run exactly) and records the
old hash as parent. Schema `lab-genome-4` (ADR-092) added `snowpack_weak_layers` the same way: a `lab-genome-3` agent
(the runs of 2026-10-06 to 10-08) loads and upgrades with those genes at their defaults, so it runs exactly as before.
Schemas `lab-genome-5` (ADR-096, `snowpack_depth_hoar`), `lab-genome-6` (ADR-100, `snowpack_snowfall`),
`lab-genome-7` (ADR-103, `snowpack_new_weak`) and `lab-genome-8` (ADR-106, `snowpack_era5_precip`) did the same. The
genome hash includes the schema version, so an upgraded agent has a new id; the blind test matches a frozen entry by
its id under the current schema as well (`lab.services.blind_test.same_as`).

### SNOWPACK physics genes (milestone 5, ADR-070)

The SNOWPACK agent and the hybrid's engine member run SNOWPACK with these genes. A gene at its default writes nothing,
so the default genome is the milestone-3/4 incumbent byte for byte. Each engine key was verified in the installed
SNOWPACK source (20261002.b324cbd) and on a real case; unknown keys and out-of-range values are refused.

| gene | acts on | default | range |
|---|---|---|---|
| `sp_precip_mult_bow`, `_goat`, `_simp` | forcing: multiplies the plot's gauge factor (ADR-024/038) on measured hours | 1.0 | 0.7-1.5 |
| `sp_rain_snow_mid_c`, `sp_rain_snow_width_k` | forcing: the PSUM_PH rain-snow ramp (mid, width) | 1.2 degC, 2 K | -0.5-3 degC, 0.5-4 K |
| `sp_wind_mult` | forcing: measured wind speed | 1.0 | 0.5-1.5 |
| `sp_hn_density` | `HN_DENSITY` | PARAMETERIZED | PARAMETERIZED, FIXED |
| `sp_hn_density_parameterization` | `HN_DENSITY_PARAMETERIZATION` | LEHNING_NEW | LEHNING_NEW, LEHNING_OLD, JORDY, BELLAIRE, ZWART, PAHAUT, NIED |
| `sp_hn_density_fixed_kg_m3` | `HN_DENSITY_FIXEDVALUE` (with FIXED) | 100 kg m-3 | 50-250 |
| `sp_viscosity_model` | `VISCOSITY_MODEL` (settlement) | DEFAULT | DEFAULT, KOJIMA |
| `sp_roughness_length_m` | `ROUGHNESS_LENGTH` | 0.002 m | 0.0001-0.02 |
| `sp_hoar_thresh_ta_c`, `_rh`, `_vw_ms` | `HOAR_THRESH_TA`, `_RH`, `_VW` (surface hoar formation) | 1.2 degC, 0.97, 3.5 m s-1 | -2-3, 0.85-1, 1-6 |
| `sp_hoar_density_buried_kg_m3` | `HOAR_DENSITY_BURIED` | 125 kg m-3 | 80-250 |
| `sp_hoar_min_size_buried_mm` | `HOAR_MIN_SIZE_BURIED` | 2 mm | 0.5-5 |

Not genes, and why (ADR-070): `THRESH_RAIN` (unused when the forcing has PSUM_PH, as ours does), `WIND_SCALING_FACTOR`
(scales only the drift wind; erosion is off), snow thermal conductivity (no key in this version), `VISCOSITY_MODEL =
CALIBRATION` (a calibration playground; unphysical densities on a real case), `METAMORPHISM_MODEL = NIED` (crashes the
engine at start).

### Weak-layer genes (ADR-092, depth hoar ADR-096)

What drives faceting and surface hoar in the engine. Same rules as above: defaults write nothing, so the default
genome is unchanged. The five `LAB_*` keys exist only in an engine built with `scripts/snowpack-patches` (which
`scripts/build_snowpack.sh` applies); a training run refuses to start on an engine built without them, and an agent
that needs them reports the engine unavailable there.

| gene | acts on | default | range |
|---|---|---|---|
| `sp_ta_offset_bow_k`, `_goat_k`, `_simp_k` | forcing: added to air temperature on measured hours | 0 K | -3-3 |
| `sp_ilwr_offset_wm2` | forcing: added to incoming longwave (measured or estimated) on measured hours | 0 W m-2 | -40-40 |
| `sp_ground_temp_c` | forcing: TSG, the ground temperature under the snow | 0 degC | -3-1 |
| `sp_atmospheric_stability` | `ATMOSPHERIC_STABILITY` ([Snowpack]) | MO_SCHLOEGL_MULTI_OFFSET (template) | 8 schemes |
| `sp_vapour_transport` | `ENABLE_VAPOUR_TRANSPORT` | false | false, true |
| `sp_hoar_density_surf_kg_m3` | `HOAR_DENSITY_SURF` | 100 kg m-3 | 50-200 |
| `sp_hoar_min_size_surf_mm` | `HOAR_MIN_SIZE_SURF` | 0.5 mm | 0.1-3 |
| `sp_facet_dpdz_hpa_m` | `LAB_FACET_DPDZ` (patched): vapour pressure gradient for full-speed kinetic growth | 5 hPa m-1 | 2-15 |
| `sp_facet_rate` | `LAB_FACET_RATE` (patched): multiplies dry-snow faceting (kinetic growth, falling sphericity) | 1 | 0.5-3 |
| `sp_crust_facet` | `LAB_CRUST_FACET` (patched): further multiplies it in dry snow next to a crust or ice layer | 1 | 0.25-8 |
| `sp_dh_growth` | `LAB_DH_GROWTH` (second patch, ADR-096): multiplies the grain growth of dry faceted snow | 1 | 0.5-3 |
| `sp_dh_size_mm` | `LAB_DH_SIZE` (second patch): grain size from which dry faceted snow is depth hoar | 1.5 mm | 0.8-2.5 |

Pit restarts (ADR-038/039) still re-anchor the modelled depth at each visible pit, so physics genes act mostly on
what happens after the latest pit: new-snow density and settlement, surface hoar, the rain-snow split. What the reset
is worth, and switches that run a competition with another reset: docs/lab/pit_reset.md (ADR-124).

### Snowfall source (ADR-100)

| gene | effect | default | choices |
|---|---|---|---|
| `sp_snowfall_source` | where new snow comes from until the forecast starts | `precipitation` | `precipitation`, `snow_depth` |

With `snow_depth` the engine runs driven by the plot's snow depth sensor (`ENFORCE_MEASURED_SNOW_HEIGHTS`): a rise of
measured over modelled depth is new snow, with the humidity and air-surface temperature gates opened
(`THRESH_RH = 0`, `THRESH_DTEMP_AIR_SNOW = 100`; the rain/snow phase still decides). Readings with station QC `ok`
are despiked (no jump faster than 10 cm + 8 cm per hour since the last kept reading, at most 60 cm), smoothed (3 h
running median), gaps to 48 h interpolated and longer ones held. The run splits at 00 UTC on the day of the last
observed hour: before it, segments are driven by the sensor; after it, by precipitation as before (the sensor's
future is not visible). A case whose sensor covers less than 60% of the hours to the switch runs on precipitation
throughout (the run's notes say which). The plots have sensors from 2015 on (Goat's Eye: Sunshine Village's).

The standard model `snowpack-snow-depth` is the default SNOWPACK genome with this one gene changed; a competition can
include it (Leaderboard › Run a competition, or `snowagent lab compete --agents snowpack --agents snowpack-snow-depth`).

### Weak layers in new snow (ADR-103)

| gene | effect | default | range |
|---|---|---|---|
| `sp_new_weak_factor` | multiplies the presence probability of facets, depth hoar and surface hoar in snow that fell since the last pit | 1 | 0.2-1 |

An output gene of the SNOWPACK family (the hybrid's engine member keeps 1): it changes no engine run, so agents that
differ only in it share the engine profile. A layer is in new snow when its middle is higher above the ground than
0.9 x the snow depth of the season's latest visible pit with layers (old snow settles, so the old surface sinks a
little); a case without such a pit is unchanged. The prediction's metadata counts the layers it lowered
(`new_snow_weak_layers`) and its limits say so. A weak layer counts in the critical-layer score only at probability
0.5 or more, so with the default `presence_confidence` (0.7) any factor below about 0.71 takes these layers out of
that score while keeping them in the profile.

The standard model `snowpack-new-snow-check` is `snowpack-snow-depth` with `sp_new_weak_factor = 0.4` (probability
0.28): `snowagent lab compete --agents snowpack-snow-depth --agents snowpack-new-snow-check`.

### Reanalysis precipitation (ADR-106)

| gene | effect | default | choices |
|---|---|---|---|
| `sp_era5_precip` | the factor of hours whose precipitation is ERA5's | `gauge_factor` | `gauge_factor`, `era5_factor` |

A plot's `psum_factor` (config/plot_forcing.yaml) corrects its gauge, and the lab applied it to every measured hour,
including hours whose precipitation comes from an ERA5 cell (Goat's Eye until 2014-15, Bow Summit until its gauge
record, gap fills). With `era5_factor` those hours take the plot's `era5_psum_factor` instead: 1.3 at Goat's Eye (its
gauge factor is 0.9), 1.15 at Bow Summit and Simpson (unchanged). The plot's precipitation gene multiplies both; GFS
hours stay raw. A physics gene: it changes the engine run, so it is part of the physics key.

The standard model `snowpack-era5-fix` is `snowpack-new-snow-check` with `sp_era5_precip = era5_factor`:
`snowagent lab compete --agents snowpack-new-snow-check --agents snowpack-era5-fix`.

## 2. Agents (`lab.agents`, ADR-062)

Every agent implements `predict(case: VisibleBenchmarkCase, seed) -> SnowpackPrediction` and sees nothing else: the
anonymous visible package (hours relative to as-of, day of year, pit keys) and its genome. It answers with snow
depth quantiles, layers (depth quantiles, grain, hardness, presence probability, critical class) and its limits, or
`insufficient_data` with a reason. The harness stamps the case id and real times on the answer.

- **persistence**: the latest pit of the season carried forward: measured depth change since the pit, new snow on
  top, forecast snowfall, settlement, degree-day melt; layer presence fades with the pit's age.
- **weather_rule**: a column built from the weather in 6 h steps: storms, rain, melt-freeze crusts, settlement,
  rounding, near-surface facets, depth hoar, surface hoar; nudged toward the latest pit depth.
- **analogue**: k nearest past cases by weather and depth features; their depth change and the nearest one's pit
  structure. The library holds cases of other seasons only (never the scored case's season, never holdout,
  validation or sealed pits) and no season, date or id: an analogue agent cannot memorise the pits it is scored on.
- **snowpack** (the incumbent): SNOWPACK run from the visible package with the adopted settings and the pit restart
  (ADR-063); skipped when the binary is missing. Weak layers in snow since the last pit can take a lower
  probability (ADR-103). A site season run is reused only when it used nothing unavailable
  at as-of (today none qualifies: they use ERA5 wind and radiation up to the profile time). With physics genes
  (milestone 5) the run uses the genome's engine settings and forcing modifiers; the engine profile is cached by its
  case and normalised physics, so agents differing only in output genes share it.
- **hybrid**: SNOWPACK structure, depth blended with the carried pit and the rule column, plus pit and near-surface
  rule layers of concern the engine does not have. Its engine member runs the hybrid's own physics genes.

## 3. Scoring (`lab.competition.scoring`, ADR-064, ADR-074)

Scoring version `lab-scoring-5` (ADR-099, 2026-10-22; version 4 is ADR-093, version 3 ADR-088, version 2 ADR-074). Each component is in [0, 1], 1 =
perfect.

| component | per case |
|---|---|
| snow_depth | exp(-\|p50 - observed\| / 0.15 m): how close the middle estimate is, nothing else |
| layer_structure | 0.5 ordered layer match F1 + 0.3 grain agreement + 0.2 hardness agreement, on relative depth |
| critical_layers | critical success index over the pit's structural weak layers (SH, FC/DH as one family; slab, bed and hardness jump judged on the pit; presence p >= 0.5) |
| uncertainty | 0.5 (1 - Brier of the class-present events: surface hoar, faceted snow, crust) + 0.5 exp(-interval score / 0.5 m) |
| robustness | 1 if the agent answered, 0 if not; on the leaderboard (1 - failure rate) x min(1, P10 / mean) |

- Ordered match: the longest order-preserving pairing of predicted and observed layers of the same major grain class
  (first two letters of the IACS code) whose mid-depths are within 0.15 of the column (relative depth = depth / own
  snow depth, so a depth error is counted once). F1 = 2 pairs / (predicted + observed layers).
- Grain and hardness agreement: at 20 relative depths, equal major class; 1 - |hardness index difference| / 2.
- Critical layers: a predicted layer of concern is forecast when its presence probability is at least 0.5; a
  forecast layer matches an observed one of the same class within 0.15 relative depth (each once, nearest first).
  Hits = matched, misses = unmatched observed, false alarms = unmatched forecast (counts);
  CSI = hits / (hits + misses + false alarms). No observed layer of concern: 1 / (1 + false alarms). How sure the
  agent is earns nothing here; the Brier part of `uncertainty` judges it.
- Weak layers by structure (version 4, ADR-093; owner: "all critical layers need a harder bed surface, a weak
  layer and a slab", marked by a hardness change of more than one step). In the forecast and in the pit alike, a
  surface hoar, facet or depth hoar layer counts only when a layer lies above it (slab), the layer below is harder or
  it lies on the ground (bed), and the hand hardness changes by more than one step (F 1, 4F 2, 1F 3, P 4, K 5) at its
  top or bottom: Pencil to 4F counts, Pencil to 1F does not. Where the hardness is not recorded the grain class
  stands. Crusts are bed surfaces: they no longer count as weak layers here (they stay one of the four events of the
  Brier score and a row of the report's weak-layer breakdown).
- Version 5 (ADR-099, owner 2026-10-22) judges that structure on the pit only. A forecast surface hoar, facet or
  depth hoar layer is a hit when it pairs with a pit weak layer of its family that passes the test; near a pit weak
  layer of its family that fails it, it is ignored; it is a false alarm only where the pit has no weak layer of its
  family within 0.15. Facets and depth hoar are one family (faceted snow), surface hoar its own; the forecast's
  hardness does not count. The Brier part uses three events (surface hoar, faceted snow, crust) judged the same way:
  an event whose family the pit has only without the structure is left out. Why: whether a faceted layer has the
  hardness jump was close to a coin toss for SNOWPACK and repeat pits agree on it only half the time, and a
  facets-for-depth-hoar swap counted twice; under version 4 a forecast with no weak layers scored 31.8 against
  SNOWPACK's 35.2.
- Scoring version 2 weighted hits, misses and false alarms by the presence probability. That rewarded raising every
  layer's probability: the first overnight run's winner gained most of its critical-layer score by moving its layer
  confidence from 0.70 to 0.96 while its Brier score got worse (ADR-088). A training run started under version 2
  keeps version 2 when resumed (its plan's `scoring_version`), so its rounds stay comparable; likewise a run started
  under version 3 or 4 keeps it. New runs, competitions and promotion checks use version 5.
- Interval score (alpha 0.2): (p90 - p10) + 10 x how far the observed depth lies outside. The p10..p90 range is
  judged here only: whether the observed depth lies inside it (`depth_covered`, the leaderboard's "p10-p90
  coverage") is a diagnostic, never a score.
- Scoring version 1 (milestones 3-5) had `snow_depth` = 0.75 exp(-|error| / 0.15 m) + 0.25 [observed inside
  p10..p90]. That coverage bonus had no width cost, so evolution widened the ranges (coverage 0.76 -> 0.95) and the
  depth score rose while the uncertainty score fell; the owner dropped it (ADR-074). Scores of different versions
  do not compare: every run records its `scoring_version`, no run resumes under another, and stored competitions
  are re-scored from their predictions with `snowagent lab rescore --run-id <run>` (a new run `<run>-<current version>`;
  no agent runs). The training cache re-scores its stored predictions the same way when the scoring changes.
- Depth-only targets (pits without placed layers) score depth and the interval part only; the weights are
  renormalised. `insufficient_data` and agent errors score 0; cases an agent could not run on are skipped.
- Composite: case composite = weighted mean of the components present with the frozen weights of
  `config/lab.yaml` (`scoring.weights`: depth 0.10, structure 0.35, critical 0.30, uncertainty 0.15, robustness 0.10;
  until 2026-11-19 depth 0.20, structure 0.30, critical 0.25, ADR-129; a run keeps the weights it started with);
  leaderboard composite = 0.9 x mean case composite + 0.1 x robustness.
- Truth: read only for the scoring splits of the case set's mode (all: training; loso: training and holdout; split:
  development and validation), never sealed-test truth.

## 4. Competitions (`snowagent lab compete`, ADR-065)

```bash
snowagent lab compete --workers 4                                   # default agents, every scorable case
snowagent lab compete --agents my_genome.json --agents persistence  # genome files and/or family defaults
snowagent lab compete --plots BOW --case-type forecast_h72 --forecast-source archived_gfs --limit 20
snowagent lab compete --engine none                                 # no SNOWPACK binary: skipped, hybrid falls back
snowagent lab compete --run-id <run_id>                             # resume an interrupted run (same plan)
snowagent lab compete --heldout-season 2023-2024                    # also print the train-vs-held-out gap
snowagent lab leaderboard [--run-id <run_id>] [--heldout-season S]  # print a finished run
snowagent lab bars [--run-id <run_id>]                              # the tougher bars on both measures (needs R)
```

**The tougher bars (ADR-456).** SNOWPACK is an easy bar on some measures, so each competition, promotion check and
winter test also shows every agent beside two bars that need no model: *the usual pit* (the grain type and hardness
other winters' pits most often showed at each height and month) and *an earlier real pit* (the newest pit of the same
plot, 1 to 14 days before, scored as if it were the forecast). Leads are paired case by case, with 90% ranges from
resampling whole winters. They never decide a pass, a pick or a round. `compete` adds them on our score; `bars` adds the
published measure. Code: `lab/training/bars.py`; files: `bars.parquet` and `published.parquet` in the run's folder,
`bars.parquet` and the `bars` part of `result.json` in a check's.

`--source <checkout>` names the checkout whose site runs (`web/data`) may be reused (read only). Outputs:
`data/lab/outputs/competitions/<run_id>/` with `run.json`, `genomes/`, `library.json`, `cases/<case_id>.json`,
`scores.parquet`, `leaderboard.json`, and a `competition` run manifest in the registry (run id, config hash, genome
hashes, case-set hash, seed, scoring weights, SNOWPACK version, code version, profile ids used). The Streamlit page
**Leaderboard** shows the scores with plot, case type and forecast-source filters, and a scored case's predicted
profile beside the observed pit.

Held-out gap: `heldout_gap(scores, season)` (and `--heldout-season`) returns per agent the composite on the other
seasons, on the named season and the gap. A large positive gap is what memorising would look like; milestone 4 runs
it on a leave-one-season-out case set before promoting an evolved agent.

## 5. First competition (2026-10-05, the 340 cases of mode `all`)

Run `m3-default-agents`: the default genome of each family on all 340 cases (186 `forecast_h72`: 72 archived GFS,
114 stand-in; 154 `next_pit`; BOW 143, GOAT 127, SIMP 70), seed 0, 4 workers, 19.4 min wall. SNOWPACK
20261002.b324cbd ran from the visible package on every case (no site run qualified: the site runs of all 340 cases use ERA5
forcing; 23 cases fall in a live-mode and 15 in an ERA5-mode season); profile lag at most 7 min. No case was skipped; the only failure is one
persistence case with neither a pit nor a measured depth.

| agent | composite | depth | structure | critical | uncertainty | robustness | depth MAE (m) | bias (m) | p10-p90 coverage |
|---|---|---|---|---|---|---|---|---|---|
| snowpack | **0.509** | 0.638 | 0.513 | 0.266 | 0.627 | 0.670 | 0.102 | -0.013 | 0.76 |
| hybrid | 0.500 | 0.618 | 0.505 | 0.269 | 0.621 | 0.641 | 0.116 | -0.067 | 0.75 |
| analogue | 0.489 | 0.657 | 0.486 | 0.222 | 0.593 | 0.677 | 0.104 | 0.001 | 0.77 |
| persistence | 0.407 | 0.539 | 0.461 | 0.164 | 0.559 | 0.362 | 0.190 | -0.111 | 0.65 |
| weather_rule | 0.324 | 0.286 | 0.337 | 0.150 | 0.464 | 0.582 | 0.288 | -0.260 | 0.26 |

These are scoring-version-1 numbers (depth with the coverage bonus). **Re-scored under version 2** (ADR-074;
`snowagent lab rescore --run-id m3-default-agents` -> run `m3-default-agents-lab-scoring-2`, from the stored
predictions, no agent re-run; only snow depth and, through the case composites, robustness change):

| agent | composite v1 -> v2 | depth v1 -> v2 | structure | critical | uncertainty | robustness v1 -> v2 | depth MAE (m) | p10-p90 coverage |
|---|---|---|---|---|---|---|---|---|
| snowpack | 0.5089 -> **0.5022** | 0.638 -> 0.597 | 0.513 | 0.266 | 0.627 | 0.670 -> 0.686 | 0.102 | 0.76 |
| hybrid | 0.4996 -> 0.4901 | 0.618 -> 0.574 | 0.505 | 0.269 | 0.621 | 0.641 -> 0.634 | 0.116 | 0.75 |
| analogue | 0.4893 -> 0.4802 | 0.657 -> 0.618 | 0.486 | 0.222 | 0.593 | 0.677 -> 0.663 | 0.104 | 0.77 |
| persistence | 0.4070 -> 0.4042 | 0.539 -> 0.502 | 0.461 | 0.164 | 0.559 | 0.362 -> 0.409 | 0.190 | 0.65 |
| weather_rule | 0.3236 -> 0.3258 | 0.286 -> 0.293 | 0.337 | 0.150 | 0.464 | 0.582 -> 0.590 | 0.288 | 0.26 |

The order is unchanged; every agent with a useful range loses about 0.04 of depth score (the bonus it earned), the
weather rule, whose ranges rarely covered the pit (0.26), gains a little. Version 2 by group: snowpack archived GFS
0.492, stand-in 0.505, BOW 0.527, GOAT 0.502, SIMP 0.452, forecast_h72 0.483, next_pit 0.519; the analogue agent
still leads on `forecast_h72` (0.489) and at Simpson (0.461).

Composite by forecast source, plot and case type (version 1):

| agent | archived GFS (72) | stand-in (268) | BOW | GOAT | SIMP | forecast_h72 | next_pit |
|---|---|---|---|---|---|---|---|
| snowpack | 0.496 | 0.514 | 0.536 | 0.507 | 0.458 | 0.487 | 0.531 |
| hybrid | 0.484 | 0.503 | 0.534 | 0.505 | 0.436 | 0.487 | 0.512 |
| analogue | 0.485 | 0.493 | 0.491 | 0.496 | 0.475 | 0.499 | 0.477 |
| persistence | 0.394 | 0.422 | 0.422 | 0.424 | 0.357 | 0.408 | 0.410 |
| weather_rule | 0.332 | 0.322 | 0.320 | 0.377 | 0.230 | 0.324 | 0.324 |

Runtime per case (mean / median / p90, s): snowpack 11.8 / 10.8 / 20.6 (the engine run, longer late in the season);
hybrid 0.24 (it reuses the case's engine profile); weather_rule 0.23; persistence 0.05; analogue 0.02.

Reading: the uncorrected SNOWPACK incumbent leads overall and on next-pit cases; the analogue agent (other seasons
only) has the best depth score and leads on `forecast_h72` and at Simpson; critical layers are weak for every agent
(at best 0.27). The default weather-rule genes are hand-set and under-predict depth by 0.26 m on average, a target
for the evolution loop. The hybrid's fixed default blend does not beat SNOWPACK yet. `heldout_gap` for 2023-24 (21
cases): snowpack +0.036, hybrid +0.035, analogue -0.031, persistence +0.067, weather_rule -0.018; none of these
agents was tuned on any season, so the gaps show how 2023-24 differs, the baseline the evolution loop's gaps are
compared with.

## The column model (ADR-118)

The lab's own layered snowpack model, with no SNOWPACK in it (`snowagent.lab.agents.column`; owner, 2026-11-18). One
flat column of 3-6 cm snow elements, stepped hourly from the latest visible pit of the season (its layers, grain
forms and hardness; snow-free from the season start without one) to the valid time:

- snowfall from the plot's snow depth sensor (despiked and gap-bridged as ADR-100) until the last observed hour, and
  from precipitation after (the plot's adopted gauge or ERA5 factor x `col_precip_mult_<plot>`, raw GFS); the
  sensor's offset from the start pit's depth is removed;
- a surface energy balance (albedo decaying after snowfall, longwave, bulk turbulent exchange, conduction) gives
  the surface temperature and melt; implicit heat conduction (Sturm et al. 1997 conductivity) to the ground;
- melt and rain percolate as a bucket; water reaching cold snow refreezes; refrozen elements become melt-freeze
  crusts (`col_crust_water_frac`), elements wet for 12 h melt forms;
- settlement under load (Crocus viscosity, Vionnet et al. 2012) and new-snow decomposition (Anderson 1976);
- faceting and depth hoar from the temperature gradient averaged over about a day (the diurnal swing near the
  surface cancels), decomposition and rounding under weak gradients; surface hoar grows below the air's dew point
  in light wind and sublimates by day; hoar under 2 mm does not survive burial.

It uses the SNOWPACK agent's forcing builder, so both see the same weather and gap fills. Its genes (all textbook
defaults, set before any scoring) are listed under `col_*` in `config/lab.yaml`; physics is shared by the plots and
only snowfall is per plot. It is opt-in: the default population and family slots stay the five earlier families
(`STANDARD_FAMILIES`). Choose it as the initial population (Start a run page, kind of run "Column model, no SNOWPACK", or
`snowagent lab train --initial column`); a starting set smaller than the survivors is filled with seeded mutants of
it. Its layers are benchmark entries only, like every lab agent, until the promotion check and the owner's call.

## Three more genome structures on the column model (ADR-120)

The same snowpack question asked with differently shaped genomes (owner, 2026-11-19), so that it shows which shape
of genome learns something that holds on unseen winters. All three are opt-in families like `column`, take the
column model's snowfall and start from the latest pit, carry `plot_snowfall` (the only per-plot genes), and keep
the column model's own settings that they do not evolve at their `config/lab.yaml` defaults (`block_defaults`).
The column model itself is unchanged: it gained hooks (`ColumnExt`) that do nothing unless a family supplies them.

- **process** (`lab/agents/process.py`, 45 genes): the column model with eight named processes, each with an
  `on`/`off` choice gene and its own strengths: faceting kinetics by snow temperature and density (Marbouty 1980),
  faster faceting next to a crust (Hammonds et al. 2015), dry snow on wet snow (Jamieson and Fierz 2004),
  near-surface faceting (Birkeland 1998), surface hoar growth by wind and vapour (Stoessel et al. 2010), wind
  packing while snow drifts (Li and Pomeroy 1997; Sommer et al. 2018), colder ground under thin snow, and rounding
  that speeds up as the gradient weakens. With every switch off it is exactly the column model at its default
  energy, water and settlement settings (tested).
- **story** (`lab/agents/story.py`, 31 genes): the column model's heat, water and settlement at their defaults,
  with its grain rules replaced. Each element keeps ten fading histories (gradient dose, hours near the surface
  under a strong gradient, next to a crust, on wet snow, in a thin pack, under a weak gradient, warm, dense, and
  whether the pit reported facets); a weighted sum decides facets, a second one depth hoar, and a stock of
  hoar-weather hours on the surface decides whether new snow buries a surface hoar layer. The genes are the
  weights, so each is learned from every layer with that history, not from one plot.
- **recipe** (`lab/agents/recipe.py`, 39 genes): no heat physics at all. From the latest pit, hourly: the column
  model's snowfall and settlement (on a straight-line temperature), degree-hour melt, and forecaster-style
  recipes from the weather since snow last fell: surface hoar nights, near-surface facets in clear cold spells,
  wind slab, melt-freeze and rain crusts, facets on a freshly buried crust, and a bulk-gradient rule for facets and
  depth hoar low in the pack.

Starting values are published or textbook numbers, except four set on the training winters (never the locked
winters) so that a default does not start far behind for a reason unrelated to its structure: the hoar-hour
thresholds `sty_sh_hours` and `rcp_sh_hours`, the hoar vapour scale `proc_sh_vapour_ref_hpa`, and the story
weights' units. Training presets: "Process switches, no SNOWPACK", "Weather recipes, no SNOWPACK", "Layer life
stories, no SNOWPACK" (each 30 rounds, population 20, survivors 3, as the column preset).

## The site scorecard (ADR-122)

`scorecard` (`lab/agents/scorecard.py`, 39 genes) is the column model with no per-plot gene. What differs between
plots comes only from `config/site_traits.yaml`: the owner's site sheet and terrain numbers from a 30 m elevation
map, both dated before any training and never changed because of a score. Three indices (0 to 1) summarise a plot:
`ground` (damp ground, deadfall, cold air pooling), `exposure` (wind exposure, standing above the surroundings)
and `canopy` (trees closing in). Each of six dials takes one shared weight per index, as
exp(sum of weight x (2 index - 1)): `snow` (precipitation), `wind` (wind speed at the plot), `facet` (faceting and
depth hoar rates), `hoar` (surface hoar growth), `crust` (ease of crusting) and `ground` (ground temperature,
additive, 2 K per unit). `sc_shelter_wind` and `sc_lee_snow` use the map's shelter from each hour's wind direction.
Every weight starts at 0, so the default is exactly the column model.

Read its results with care: three training plots cannot show that a site trait matters, only that the plots
differ. The evidence is the Parker Ridge check, where the dials come from Parker Ridge's own traits through
weights learned in Banff. Preset "Column + site traits, no SNOWPACK"; always run it with the Parker Ridge check on.


## Trimmed genomes (ADR-123)

Each structure on the lab's own model has a short list of genes, `genome.trimmed` in `config/lab.yaml`, that a
trimmed training run (`lab train --trim`) evolves. Every other gene keeps the value it starts with. The lists come
from the gene sensitivity screen (`snowagent lab sensitivity <family>`, `lab/training/sensitivity.py`): one gene at
a time, halfway to each bound, on a stratified sample of the training winters only.

| Family | Genes | Evolved in a trimmed run | What is kept |
|---|---|---|---|
| `column` | 42 | 12 | surface hoar growth, three faceting settings, Goat's Eye snowfall, new-snow density by temperature, sky longwave, fresh-snow albedo, new-snow breakdown, and three output settings |
| `process` | 45 | 12 | surface hoar growth and its vapour scale, the near-surface faceting switch and its gradient, the faceting density limit, new-snow age, Goat's Eye snowfall, and five output settings |
| `recipe` | 39 | 12 | three surface hoar settings, the cold-spell hours, two faceting settings low in the pack, depth hoar hours, settling, Goat's Eye snowfall, and three output settings |
| `story` | 31 | 12 | three history weights (gradient, strong gradient, thin snow), three surface hoar settings, new-snow age, Bow Summit and Goat's Eye snowfall, and three output settings |
| `scorecard` | 39 | 12 | two site weights (surface hoar by ground and by exposure), surface hoar growth, four faceting and depth hoar settings, and five output settings |

The table of every gene with its sensitivity is `docs/lab/gene_sensitivity_2026-11-19.md`. Sensitivity says a gene
matters, not that moving it helps, and one gene at a time misses combinations; a trimmed run is judged on the
locked winters and the Parker Ridge check like any other, against the full run of the same structure.
