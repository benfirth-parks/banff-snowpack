# Training agents locally (milestones 4 and 5)

Research and decision support only, not an avalanche forecast. Evolved agents are benchmark entries: the site keeps
publishing SNOWPACK structure unless an agent passes the promotion check below (CLAUDE.md principles 1 and 3).
Design: ADR-066 (loop, cache, lineage), ADR-067 (anti-memorisation monitor), ADR-068 (promotion check), ADR-069
(the training pages; ADR-119 split them into Start a run, Watch the run, Run results, Blind test and site and
Promotion check); milestone 5: ADR-070 (SNOWPACK physics genes), ADR-071 (shared restart segments), ADR-072
(`--screen-cases`), ADR-073 (`--family-slots`).

## What a training run does

The owner's design (2026-10-05): "One training round should be taking the historical weather forecasts and weather
actuals before every observed pit for all seasons. The two top agents then get mutated to create a new set of agents
we can have compete against each other."

1. **Round 1** scores the initial population (the default genome of each of the five families, or `--initial`
   genome files / family names) on every training case: with the default split mode `all`, one `forecast_h72` and
   one `next_pit` case per usable pit of every season 2015-16 to 2025-26 (340 cases on the data of 2026-10-05) and,
   since ADR-076 (switch `splits.include_reanalysis_seasons`, on), of every season 1997-98 to 2014-15, whose weather
   is ERA5 alone (about 605 more cases once `lab prepare` has fetched their ERA5 months).
2. Agents are ranked by the leaderboard composite (the frozen scoring weights of `config/lab.yaml`; the loop never
   changes them). Ties: mean case composite, then fewer failures, then the genome hash.
3. **Each later round** keeps the top two (`--survivors`) unchanged and fills the population (`--population`) with
   children: a quarter (`--crossover-share`) block crossovers of the two survivors, the rest mutations of each
   survivor (`--mutation-strength`). A child whose genome was already evaluated in the run is re-drawn, so every
   round tries new genomes.
4. Every round logs the train-vs-held-out composite gap of the top two on a monitor season and flags it when it
   widens three rounds in a row (see "What the gap does and does not show").

A genome is a family plus a few dozen bounded numbers (ADR-061): it cannot hold a profile, a date or a case. Since
milestone 5 the SNOWPACK family and the hybrid's engine member also carry SNOWPACK physics genes (new-snow density,
settlement, roughness, surface hoar, the rain-snow split, precipitation per plot, measured-wind scaling; see
`agents_and_scoring.md`), so evolution can change the simulated snowpack, not only how its output is read.

## Running it

```bash
snowagent lab train --rounds 10 --population 10 --seed 0 --workers 4
```

Options: `--rounds N`, `--population M`, `--survivors` (2), `--mutation-strength` (0.2), `--crossover-share`
(0.25), `--seed` (same seed, same run), `--plots BOW --plots GOAT`, `--case-types forecast_h72`, `--workers`,
`--run-id`, `--resume`, `--initial <file or family>` (repeat), `--monitor-season`, `--gap-flag-rounds`,
`--engine auto|none`, `--snowpack-bin`, `--estimate-only`, `--weather-sources station|mixed|era5_only` (repeat;
ADR-076: only cases of those weather sources; recorded in the run's plan, inherited by `check-loso`). Defaults live
in `config/lab.yaml` (`training`). Every round's `leaderboard.json` splits the scores by weather source
(`by_weather_source`) as by forecast source, plot and case type.
Milestone 5 adds, all off or unchanged by default:

- `--screen-cases K` (ADR-072): a child with SNOWPACK physics genes new to the run is first scored on a fixed
  stratified sample of K cases (every plot and case type, spread over the seasons); only one beating the worst
  survivor there is scored on all cases and can survive. The others are listed as `screened_out` with their sample
  score. Use it when the estimate is too long; K = 30-40 keeps every stratum represented.
- `--family-slots` (ADR-073): from round 2, five of the population's places go to one mutant of each family's best
  agent so far, so the other families keep being tuned (in milestone 4 every agent from round 3 was SNOWPACK). Needs
  population - survivors >= 5. The other children are drawn exactly as without it, only fewer.
- `--no-segment-reuse`: run every engine segment (ADR-071; for checking only, results are identical).

**The column model (ADR-118).** `snowagent lab train --initial column --rounds 30 --population 20 --survivors 3`
(Start a run page, kind of run "Column model, no SNOWPACK") evolves only the lab's own snowpack model, with no SNOWPACK in
the agents. With locked winters, round 1's locked test also scores the best standard SNOWPACK
(`snowpack-era5-fix`, plan key `locked_reference`) as the bar; it is never in the population and does not count
as the run's own best for the automatic stop. When the initial population
is smaller than `--survivors`, it is filled to `--population` with seeded mutants of it (`start-mNN-column`). With
`--family-slots` the column family joins the five standard families' slots. Runs that do not choose it are
unchanged.

**Other genome structures (ADR-120).** `--initial process`, `--initial recipe` and `--initial story` (Training page
presets "Process switches, no SNOWPACK", "Weather recipes, no SNOWPACK", "Layer life stories, no SNOWPACK") work
the same way: one opt-in family alone, filled with seeded mutants (`start-mNN-<family>`), standard SNOWPACK as the
locked-winter bar. Give each the same rounds, population and winters as the column run it is compared with, and
compare them on the locked winters and the Parker Ridge check, not on the training score.

**The site scorecard (ADR-122).** `--initial scorecard --area-check jasper` (preset "Column + site traits, no SNOWPACK",
with the Parker Ridge box ticked). Its default is the column model, and its gains on the Banff winters say only
that the plots differ; judge it on the Parker Ridge check.

**Trimmed runs (ADR-123).** `--trim` (presets "Column model, trimmed", "Process switches, trimmed", "Weather
recipes, trimmed", "Layer life stories, trimmed", "Column + site traits, trimmed"; or the Trimmed box under
Advanced) evolves only each family's short list of genes, `genome.trimmed` in `config/lab.yaml`. Every other gene
keeps the value it starts with: it is fixed, not removed, and goes back into play by adding it to the list. The run's
plan records the lists (`trimmed_genes`), so a resume and a promotion check trim the same way, and the run's label
says "trimmed". The lists come from `snowagent lab sensitivity <family>`: each gene is moved on its own, halfway
to each of its bounds, on a stratified sample of the training winters (the locked winters are never loaded), and
the twelve genes that move the score most are kept (the site scorecard: two site genes and ten others). Rerun it
on every training case with `--cases 0 --workers 8`; it prints the table and the configuration line and writes
`outputs/sensitivity/<family>.json`. A trimmed run is judged like a full one, on the locked winters and the Parker
Ridge check, against the full run of the same structure with the same budget.

A genome file from milestone 4 (`lab-genome-2`) works as `--initial`: it is upgraded with the physics genes at their
defaults, which predict exactly as before.

Before round 1 the command prints a time estimate from measured per-case timings (at first those of the latest
`snowagent lab compete` run, then its own) and warns when SNOWPACK-family agents dominate the cost. At the end it
prints the best composite per round with the gap, the winner with its changed genes, and the cache hit rate. Then:

```bash
snowagent lab lineage <agent id | genome hash prefix | label>   # e.g. snowagent lab lineage r07-m02-hybrid
streamlit run lab_app/Home.py                                    # page "Training"
```

The **Training** page has the same options and starts the run as a separate process (closing the app does not stop
it); it shows the live per-round leaderboard, the best composite per round, the gap with its flags, the lineage of
the current best agent and the promotion-check results. Its Stop button asks the run to stop at its next case.

**Resuming.** A run killed at any point (Ctrl-C, laptop asleep, power) continues with
`snowagent lab train --resume` (the latest unfinished run) or `--resume --run-id <id>`: committed rounds are kept,
and in the interrupted round every agent-case pair that finished comes from the cache. A resume uses the run's
stored options.

**Where things go.** `data/lab/outputs/training/<run_id>/` (`run.json`, `status.json`, `train.log`, `rounds/rNN/`,
`summary.json`); every round is also a run-registry entry (`<run_id>-rNN`, kind `evolution`).
`data/lab/outputs/cache/` holds the prediction, score and engine-profile cache shared by all runs (about 4 kB per
agent-case pair and 10 kB per engine profile; engine profiles are keyed by case and physics genes); deleting it
only costs time. `outputs/cache/segments/` holds the shared restart states of the running round (ADR-071, about
10-20 MB per physics genome) and is emptied when the round is committed.

## Run time

The cost is almost all SNOWPACK and grows with the number of cases: the figures below are for the 340 cases of
2015-16 to 2025-26. With the older seasons (ADR-076, about 945 cases) multiply round and training times by about
2.8 and the full promotion check by about 7 (28 folds instead of 11, each on about 2.8 times the cases);
`run_locally.md` has the scaled table. On the 340 cases (Linux, 4 cores; a recent Mac is similar or faster per core):

| step | time |
|---|---|
| round 1 (five defaults; 340 SNOWPACK runs of about 12 s, shared by the SNOWPACK and hybrid agents) | about 18-22 min |
| each later round (8 new agents; engine profiles cached) | about 2-3 min |
| a rerun of the same genomes (seed, cases and code unchanged) | seconds (all cached) |
| `--rounds 10 --population 10` from scratch | about 40-45 min |
| promotion check, full (11 folds x the same training, plus 11 case-set builds) | several hours, see below |

With SNOWPACK physics genes (milestone 5) a child whose physics is new to the cache needs one engine run per case,
so later rounds are no longer cheap. Measured on the same machine (restart-segment reuse on; a recent Mac with 4
workers should be similar, it was not measured there):

| step (340 cases, 4 workers) | time |
|---|---|
| round 1 from an empty cache (six initial agents; 340 engine runs at about 6.7 s with restart reuse, 13 s without) | about 12 min |
| one child with new physics, scored on all cases (340 engine runs) | about 9-10 min |
| screening with `--screen-cases 30` (4-5 new-physics children on 30 cases) | about 5-7 min |
| a later round, `--population 8 --screen-cases 30` (1-5 children pass the screen) | about 14-47 min |
| a later round, `--population 10`, no screening (up to 8 new-physics children) | up to about 80 min |
| `--rounds 6 --population 8 --screen-cases 30` after round 1 (the milestone-5 run) | 2.5 h |
| `--rounds 10 --population 10` without screening | up to 12 h |

The estimate printed before a run uses the measured mean engine time and assumes that every child carries new
physics and that half of the screened ones pass; it is an upper bound in practice (output-only children, the
survivors and the cheap families cost seconds). Engine profiles are cached by case inputs and physics, so a rerun or a
promotion-check fold that meets the same physics on the same cases does not run the engine again.

Every engine profile is cached by its inputs, so a second training run (another seed, more rounds) skips the
18 minutes of round 1 engine work, and the promotion check's folds reuse the same profiles. Changing any code that
can affect a prediction (anything in `src/snowagent` outside the loop, UI and CLI) invalidates the cache on purpose.

## Building SNOWPACK on a Mac

The SNOWPACK and hybrid agents need the engine; without it they are skipped (`--engine none` does so explicitly) and
the other three families still train.

```bash
xcode-select --install                     # Apple's compiler (clang, C++17) and make
brew install cmake                         # needs Homebrew: run_locally.md section 0
bash scripts/build_snowpack.sh             # pinned SNOWPACK b324cbd into ~/.local/snowpack, about 5 minutes
~/.local/snowpack/bin/snowpack -v          # prints the SNOWPACK, libsnowpack and MeteoIO versions
```

On macOS the script installs to `~/.local/snowpack` (no sudo) with `bin/` and `lib/` as on Linux (upstream's macOS
layout would put them in an app-bundle directory beside the prefix; ADR-075), and snowagent finds it there without
`SNOWPACK_BIN`. Another location: `PREFIX=/path bash scripts/build_snowpack.sh` and
`export SNOWPACK_BIN=/path/bin/snowpack`. `snowagent lab train --estimate-only` then shows SNOWPACK runs in the
estimate; when the binary is missing the agents are reported as skipped. The whole fresh-clone path is
`run_locally.md`.

## What the gap does and does not show

Each round the loop compares the top two agents' composite on all other seasons with their composite on the monitor
season (default: the most recent completed season with cases at every plot that has cases, 2025-26 today). **In split
mode `all` the monitor season is also training data**: the agents were selected on it, so a small or steady gap
proves nothing. A gap that widens round after round (flagged after three) suggests selection is fitting the seasons
rather than the snowpack process; it is a warning signal only. The evidence is the promotion check.

## The promotion check

```bash
snowagent lab check-loso --genome <run_id>/<round>/<rank> --workers 4 --estimate-only   # the estimate
snowagent lab check-loso --genome <run_id>/<round>/<rank> --workers 4 --source /path/to/checkout
snowagent lab check-loso --genome <run_id>/<round>/<rank> --random-winters 3 --draw-seed 4242 ...  # ADR-166
```

ADR-166: `--random-winters N` holds out N winters drawn at random instead of a fixed list (`--season`). The draw
number (`--draw-seed`, a new one printed when left out) fixes the draw: the same number repeats it. The pool is the
run's winters minus the locked test winters, anything later, and winters the run's starting agents trained on. The
draw (number, pool, winters drawn, winters never drawn) is in the check's `check.json` plan and `result.json`; a
resumed check repeats it. The app's Promotion check page draws at random by default.

ADR-243 (audit 2026-12-19): each fold trains without the locked test winters, like the training runs
(`--include-locked` resumes a check started before 19 Dec, with `--main-model none`). Today's main model
(`--main-model`, default `config/site_main_model.json`) is scored on every fold and the same rule is applied against
it (`passed_vs_main`, printed under the SNOWPACK result). It trained on every open winter, so that comparison is tilted
towards it; a retrain that cannot beat it there has not shown a gain. The result's `caveats` say what makes the
held-out winters less than unseen: a hardness fix fitted on them (refit with `scripts/fit_hardness_fix.py fit
--exclude-season ...` and point `SNOWAGENT_HARDFIX` at it), or a start genome that already trained on them.

It re-runs the whole training (same options and seed) once per season with that season held out (split mode `loso`;
one fold per season with training cases: 28 with the older seasons, 11 without;
missing case sets are built from the checkout's archived GFS runs, about 4-5 minutes each), scores each fold's best
agent and the SNOWPACK incumbent on the held-out cases, and reports per season, pooled and PASS/FAIL. Rule
(ADR-068): PASS only if the evolved agents' pooled held-out composite beats SNOWPACK's on the same cases and the
evolved agent does not lose on a majority of seasons. A PASS is necessary, not sufficient, for site output (the
physical checks of principle 1 still apply). It is resumable (`--check-id`); `--season` limits the folds; fewer
`--rounds` / `--population` give a cheaper (weaker) check, stated as such in the result.

## Results on the data of 2026-10-05

### Training run `m4-train-r10-p10-s0`

`snowagent lab train --rounds 10 --population 10 --seed 0 --workers 4` on the 340 cases of mode `all` (186
`forecast_h72`, 154 `next_pit`; seasons 2015-16 to 2025-26), SNOWPACK 20261002.b324cbd, Linux, 4 cores. Monitor season
2025-2026 (23 cases).

| round | best agent | composite | gap (monitor) | flag | cache hit rate | wall |
|---|---|---|---|---|---|---|
| 1 | snowpack-default | 0.5089 | +0.0518 | | 0% (340 engine runs) | 22.1 min |
| 2 | r02-x01-snowpack | 0.5089 | +0.0534 | | 20% | 2.6 min |
| 3 | r03-m02-snowpack | 0.5110 | +0.0544 | | 20% | 56 s |
| 4 | r04-x01-snowpack | 0.5117 | +0.0564 | FLAG | 20% | 65 s |
| 5 | r05-x01-snowpack | 0.5155 | +0.0586 | FLAG | 20% | 69 s |
| 6 | r05-x01-snowpack | 0.5155 | +0.0605 | FLAG | 20% | 68 s |
| 7 | r07-m04-snowpack | 0.5159 | +0.0612 | FLAG | 20% | 56 s |
| 8 | r08-m01-snowpack | 0.5169 | +0.0611 | | 20% | 58 s |
| 9 | r09-x02-snowpack | 0.5188 | +0.0632 | | 20% | 56 s |
| 10 | r10-m01-snowpack | 0.5198 | +0.0602 | | 20% | 56 s |

Round 1 reproduces the milestone-3 competition exactly (SNOWPACK 0.5089, hybrid 0.4996, analogue 0.4893,
persistence 0.4070, weather rule 0.3236). Wall time of the rounds 32.7 min (round 1 was slowed by the unit tests
running beside it: 22 min against the 18 min estimate); 6,120 of 32,300 agent-case pairs came from the cache (19%:
the survivors), and SNOWPACK ran 340 times in total (round 1 only).

Winner `snowpack-793c87b12d` (`r10-m01-snowpack`), composite 0.5198 vs 0.5089 for the default SNOWPACK agent
(+0.011). Its genes against the default: `hardness_merge_tol` 0.50 -> 0.40, `depth_spread_frac` 0.12 -> 0.16,
`depth_spread_floor_m` 0.05 -> 0.20, `boundary_spread_m` 0.05 -> 0.02, `presence_confidence` 0.70 -> 0.85. Components
(winner vs default): snow depth 0.673 vs 0.638 (p10-p90 coverage 0.90 vs 0.76, MAE unchanged 0.102 m), layer
structure 0.513 vs 0.513, critical layers 0.301 vs 0.266, uncertainty 0.575 vs 0.627, robustness 0.698 vs 0.670.

Reading:
- The gain is calibration, not snowpack physics. The SNOWPACK family carries only output and uncertainty genes
  (ADR-061), so the evolved agent draws the same engine profile with wider depth intervals, slightly finer layer
  merging and more confident layer presence. Depth error and layer structure are unchanged. SNOWPACK settings as
  genes (milestone 5) are what can change the simulated snowpack.
- From round 3 every agent was a SNOWPACK-family agent: with two SNOWPACK survivors, every child is SNOWPACK (a
  crossover keeps the first parent's family). The other families were never tuned. This is the owner's design taken
  literally; an open question is whether to keep a slot per family.
- The gap of the top two on 2025-26 widened six rounds in a row (rounds 2-7, flagged in rounds 4-7) from +0.052 to
  +0.061, then levelled off (+0.060 in round 10). Per ADR-067 this is a warning signal only (2025-26 was also
  training data); it is consistent with the loop fitting the other seasons a little better than 2025-26, and is why
  the promotion check exists.

### Winter-by-winter test (ADR-125)

`snowagent lab winter-test --initial column --workers 8` tests a training procedure on winters it never saw. The
winters (minus the three locked ones, which stay out of everything) are dealt out into 5 folds, winter i (in date
order) to fold i mod 5, so every fold has old and recent winters. Each fold trains on the other folds' winters only
(its case set `loso_<w1>+<w2>+...` hides the fold's pits from every training case, and the leakage check verifies
it for each held-out winter) and then scores three agents on each held-out winter: the fold's winner, the best
untrained starting agent (the starting settings that ranked first in round 1) and the best standard SNOWPACK
(`snowpack-era5-fix`, the bar the locked-winters reading uses too).

The result, `outputs/loso_checks/<test>/result.json`:

| key | what it is |
|---|---|
| `per_winter` | one row a held-out winter: `cases` (pits), `evolved`, `start` and `snowpack` (composites 0-1), `difference` (evolved minus SNOWPACK), `training_gain` (evolved minus start), `fold` |
| `vs_snowpack`, `training_gain` | the per-winter differences summed up: `mean`, `sd`, `lowest`, `highest`, `better` and `worse` (winters), `range90` (90% range of the mean from 2,000 resamples of the winters) |
| `pooled_evolved_composite`, `pooled_incumbent_composite`, `pooled_start_composite` | the three agents over all held-out pits (each pit forecast by its own fold's agents) |
| `pooled_training_gain` | trained minus untrained over all held-out pits |
| `gain_on_training_winters` | trained minus untrained on the winters each fold trained on, averaged over the folds |
| `memorising_gap` | `gain_on_training_winters` minus `pooled_training_gain`: what training added that did not carry to unseen winters. Both gains are against the same untrained start, so winters being easier or harder cancels out |
| `work_s`, `round_s_median`, `build_s` | computing time of the training rounds and the held-out scoring (from the rounds' own records, so a resumed test counts every part), the median later round, and the time the folds' case sets took to build |

`snowagent lab winter-test` prints the table of winters and the same sentences as the app page. Options:
`--folds N` (5), `--every-winter` (one fold a winter), `--rounds` (6), `--population` (10), `--survivors` (2),
`--initial` (repeat; default `column`), `--include-locked` (put the locked winters back in, for a test where a
clean final test does not matter), `--season` (repeat: only these held-out winters), `--plots`, `--case-types`,
`--estimate-only`, `--check-id` (a name; the same name resumes, finished folds are kept). There is no `--trim`
yet: it tests full runs, not trimmed ones (ADR-123).

Times, column model (no SNOWPACK while training; SNOWPACK runs once per held-out pit for the bar). Measured on
the owner's Mac with 8 workers, 2026-11-19, the default (5 folds, 6 rounds of 10 agents; each fold trains on about
700 of the 877 cases of 25 winters): 49 min of computing, a training round about a minute, and 4 min to build the
five case sets (0.35 GB each): 53 min. From that, 5 to 7 hours for a full training's budget in each fold (30
rounds of 20 agents, 3 survivors) and 4 to 5 hours for one fold a winter. An agent takes 0.06 to 0.10 s a case
there; on 4 cloud cores 0.12 to 0.17 s, and that shared machine has measured 0.36 s at a slow moment.
`--estimate-only` (the page's **1. Estimate the time**) gives the figure for the computer it runs on, before
anything starts.

How an estimate gets its speeds (ADR-126). Training rounds and the held-out scoring time what they run (an agent
of each family on a case, a SNOWPACK run, loading a case) and keep running means in
`<data root>/outputs/cache/timings.json`. A family the computer has never run has no mean, only a built-in number
from another machine. Before an estimate of a minute or more relies on one, the family is timed on the spot
(`training/calibrate.py`): its starting settings and seven seeded mutants on a sample of the run's training cases
(24, or 6 a worker; never the locked winters), with the run's workers, into a throwaway cache that is removed.
A family timed only by runs much smaller than the one to estimate (fewer agent runs than one round of it, a
trial on one plot for instance) is timed again the same way, and the new mean counts as one round of the run.
The estimate's `timed_here` says what was timed and `guessed` what still rests on a built-in number (a family
that needs SNOWPACK or the analogue library, or `engine` on a computer that has never run SNOWPACK); the log and
the page say the same in words. Nothing is timed while a training run is going in another process (a run of its
own, or the training inside a winter test or a promotion check): its workers have the cores, so the timing would
measure a busy computer. The estimate's `busy` then names that run, and the estimate made after it has ended
times. An engine profile counts as cached only if the cache's index shows one made by this code and this
SNOWPACK build: after an update of the prediction code every profile is run again, and the estimate counts
those runs.

### Promotion check

`snowagent lab check-loso --genome m4-train-r10-p10-s0/10/1 --workers 4` (check `m4-loso-full`, full configuration:
10 rounds, population 10, seed 0, re-run once per held-out season; wall time 2.4 h in the cloud container).

| Held-out season | Cases | Fold winner | Winner | SNOWPACK | Difference | Result |
|---|---|---|---|---|---|---|
| 2015-2016 | 43 | r10-m01-snowpack | 0.5570 | 0.5503 | +0.0067 | win |
| 2016-2017 | 33 | r10-m03-snowpack | 0.4998 | 0.4878 | +0.0120 | win |
| 2017-2018 | 33 | r10-m01-snowpack | 0.5270 | 0.5176 | +0.0094 | win |
| 2018-2019 | 27 | r10-m01-snowpack | 0.5407 | 0.5175 | +0.0231 | win |
| 2019-2020 | 45 | r10-m01-snowpack | 0.4973 | 0.4885 | +0.0088 | win |
| 2020-2021 | 29 | r10-m01-snowpack | 0.5329 | 0.5062 | +0.0267 | win |
| 2021-2022 | 37 | r10-m01-snowpack | 0.5017 | 0.5028 | -0.0011 | loss |
| 2022-2023 | 25 | r10-m01-snowpack | 0.5421 | 0.5378 | +0.0043 | win |
| 2023-2024 | 21 | r09-x01-snowpack | 0.4878 | 0.4754 | +0.0124 | win |
| 2024-2025 | 24 | r10-m01-snowpack | 0.5575 | 0.5458 | +0.0117 | win |
| 2025-2026 | 23 | r08-m01-snowpack | 0.4723 | 0.4587 | +0.0136 | win |

Pooled over 340 held-out cases: evolved 0.5187 vs SNOWPACK 0.5089
(+0.0098); 10 wins, 1 loss, 0 ties. **Result: PASS** under the ADR-068 rule.

Pooled components (evolved vs SNOWPACK): snow depth 0.671 vs 0.638, layer structure
0.513 vs 0.513, critical layers 0.294 vs 0.266, uncertainty 0.582 vs
0.626, robustness 0.698 vs 0.670; depth MAE 0.102 m for both.

Reading: the calibration gain holds on seasons the loop never saw, so it is not memorisation. It is small (+0.01
composite), it comes from depth intervals, critical-layer confidence and robustness, and it costs some uncertainty
score. Depth error and layer structure are unchanged, as expected when only output genes evolve. Passing this check
makes the agent eligible under CLAUDE.md principle 3; it does not by itself change site output (ADR-058).

### Training run `m5-train-r6-p8-sc30-s0` (milestone 5: physics genes)

`snowagent lab train --rounds 6 --population 8 --screen-cases 30 --seed 0 --workers 4 --initial <M4 winner file>
--initial persistence --initial weather_rule --initial analogue --initial snowpack --initial hybrid` on the same 340
cases. The M4 winner (`snowpack-793c87b12d`, upgraded to schema 3 as `snowpack-63e51c08aa`, physics at defaults)
and the five family defaults form round 1; round 1 had been run once before as a warm-up (`m5-warm-r1`, 12 min, 340
engine runs, 691 of 1378 restart segments reused) and came from the cache. Printed estimate 5 min-4.4 h (upper bound:
every child new physics, half passing the screen); wall time 2.5 h.

| round | best agent | composite | depth MAE | screen: passed / new-physics children | engine runs | cache hit rate | segments reused | wall |
|---|---|---|---|---|---|---|---|---|
| 1 | r10-m01-snowpack (M4 winner) | 0.5198 | 0.102 m | - | 0 (cached) | 100% | - | 2 s |
| 2 | r02-m03-snowpack | 0.5260 | 0.096 m | 2 / 4 | 740 | 36% | 54% | 25 min |
| 3 | r03-m02-snowpack | 0.5339 | 0.098 m | 5 / 5 | 1,487 | 31% | 54% | 41 min |
| 4 | r03-m02-snowpack | 0.5339 | 0.098 m | 1 / 4 | 430 | 42% | 54% | 14 min |
| 5 | r05-m03-snowpack | 0.5399 | 0.092 m | 2 / 4 | 740 | 36% | 54% | 22 min |
| 6 | r05-m03-snowpack | 0.5399 | 0.092 m | 5 / 5 | 1,700 | 31% | 54% | 47 min |

Engine runs include the screening runs (30 per screened child). Over the run: 5,097 engine runs (33,000 s of engine
time on 4 workers), 6,190 of 14,220 agent-case pairs from the cache (44%), 10,073 of 20,681 restart segments reused
(49%); 22 children screened, 7 screened out. The gap on 2025-26 stayed between +0.051 and +0.060 and was never flagged.

Winner `snowpack-c276ebef53` (`r05-m03-snowpack`), against the incumbent (`snowpack-default`) and the M4 winner:

| | composite | snow depth | layer structure | critical layers | uncertainty | robustness | depth MAE | depth bias | p10-p90 coverage |
|---|---|---|---|---|---|---|---|---|---|
| M5 winner | 0.5399 | 0.703 | 0.533 | 0.339 | 0.562 | 0.702 | 0.092 m | +0.012 m | 0.95 |
| M4 winner | 0.5198 | 0.673 | 0.513 | 0.301 | 0.575 | 0.698 | 0.102 m | -0.013 m | 0.90 |
| SNOWPACK incumbent | 0.5089 | 0.638 | 0.513 | 0.266 | 0.627 | 0.670 | 0.102 m | -0.013 m | 0.76 |

Per plot (composite; depth MAE) the winner beats both at every plot: Bow 0.561 / 0.089 m (incumbent 0.536 / 0.097 m),
Goat's Eye 0.544 / 0.088 m (0.507 / 0.099 m), Simpson 0.498 / 0.106 m (0.458 / 0.119 m); and for both case types:
forecast_h72 0.523 (0.487), next_pit 0.559 (0.531).

Its genes against the default. Physics: `sp_hn_density_parameterization` LEHNING_NEW -> PAHAUT,
`sp_rain_snow_mid_c` 1.2 -> 1.36 degC (ramp 0.36-2.36 degC instead of 0.2-2.2), `sp_roughness_length_m` 0.002 ->
0.00085 m, `sp_hoar_density_buried_kg_m3` 125 -> 106. (`sp_hn_density_fixed_kg_m3` 100 -> 81 also changed but is
inactive with PARAMETERIZED, so the physics key ignores it.) Output genes, all inherited from the M4 winner except
the first: `depth_spread_frac` 0.12 -> 0.19, `depth_spread_floor_m` 0.05 -> 0.20, `boundary_spread_m` 0.05 -> 0.02,
`presence_confidence` 0.70 -> 0.85; `hardness_merge_tol` is back at its default 0.5. No precipitation, wind,
viscosity or surface-hoar-formation gene changed.

Reading:
- For the first time the simulated snowpack changed and got better: depth MAE 0.102 -> 0.092 m (-10%) and layer
  structure 0.513 -> 0.533, where the M4 winner could only re-read the incumbent's profile. Critical layers improved
  further (0.301 -> 0.339). Uncertainty is again the component that loses a little.
- Physical check of the winner's engine profiles against the incumbent's on the 339 cases where both ran: mean bulk
  density 268 vs 273 kg m-3, top 10 cm 119 vs 103 kg m-3 (PAHAUT makes denser new snow: on the case used to verify the keys
  its surface element was 62 kg m-3 against 32 for LEHNING_NEW), maximum 372 vs 377 kg m-3, mean modelled depth 1.30 vs 1.27 m; more faceted thickness
  (50% vs 43%) and less rounded (9% vs 12%) and melt-freeze (0.9% vs 1.7%). No unphysical values; principle 1's
  physical checks still need a snow scientist's look before any site use.
- Every agent from round 2 was again a SNOWPACK-family agent (`--family-slots` was off to keep the owner's loop).
- `--screen-cases 30` held 7 of 22 new-physics children back. Rounds where all five passed cost 41-47 min against
  14-25 min otherwise; the screen threshold is the worst survivor, which is lenient once the survivors are close.
- Restart reuse halved the engine work of each case in a (plot, season) group: about 6.5 s per run against 13 s.

### Promotion check, reduced (milestone 5)

The full check of this run (`check-loso --genome m5-train-r6-p8-sc30-s0/6/1`, 6 rounds per fold) printed 1.1-29.5 h
(20.9 h expected from the run's measured rounds), so a **reduced, weaker** check was run instead:
`snowagent lab check-loso --genome m5-train-r6-p8-sc30-s0/6/1 --rounds 2 --workers 4` (check `m5-loso-r2`;
population 8, `--screen-cases 30` and seed 0 from the run; printed 27 min-6.1 h, wall time 48 min because the fold
runs met engine profiles already in the cache). It tests round 1 plus one round of physics children, not the six
rounds that produced the winner.

| Held-out season | Cases | Fold winner | Winner | SNOWPACK | Difference | Result |
|---|---|---|---|---|---|---|
| 2015-2016 | 43 | r02-m03-snowpack | 0.5610 | 0.5503 | +0.0107 | win |
| 2016-2017 | 33 | r02-m03-snowpack | 0.5113 | 0.4878 | +0.0234 | win |
| 2017-2018 | 33 | r02-m03-snowpack | 0.5417 | 0.5176 | +0.0241 | win |
| 2018-2019 | 27 | r02-m03-snowpack | 0.5470 | 0.5175 | +0.0295 | win |
| 2019-2020 | 45 | r02-m03-snowpack | 0.5048 | 0.4885 | +0.0163 | win |
| 2020-2021 | 29 | r02-m03-snowpack | 0.5557 | 0.5062 | +0.0495 | win |
| 2021-2022 | 37 | r02-m03-snowpack | 0.5071 | 0.5028 | +0.0043 | win |
| 2022-2023 | 25 | r02-m03-snowpack | 0.5444 | 0.5378 | +0.0066 | win |
| 2023-2024 | 21 | r02-m03-snowpack | 0.4969 | 0.4754 | +0.0215 | win |
| 2024-2025 | 24 | r02-m03-snowpack | 0.5622 | 0.5458 | +0.0164 | win |
| 2025-2026 | 23 | r02-m03-snowpack | 0.4710 | 0.4587 | +0.0124 | win |

Pooled over 340 held-out cases: evolved 0.5260 vs SNOWPACK 0.5089 (+0.0171); 11 wins, 0 losses. **Result: PASS**
under the ADR-068 rule, for the reduced procedure. Pooled components (evolved vs SNOWPACK): snow depth 0.693 vs
0.638, layer structure 0.519 vs 0.513, critical layers 0.308 vs 0.266, uncertainty 0.579 vs 0.627, robustness 0.681
vs 0.670; depth MAE 0.096 vs 0.102 m.

Reading:
- Every fold picked the same agent, `r02-m03-snowpack` (the M4 winner's output genes plus new-snow density FIXED at
  89 kg m-3 and Bow precipitation x0.98), which the main run also found in round 2. It was chosen in each fold
  without that fold's season, and it beats the incumbent on all 11 held-out seasons, so its physics change is not
  fitted to one season. Because the fold winner is the same genome everywhere, the pooled held-out score equals that
  genome's score on all cases.
- The check does not cover the run's final winner `r05-m03-snowpack` (PAHAUT density, rain-snow ramp, roughness,
  buried-hoar density; 0.5399 in-sample). Rounds 3-6 remain untested on held-out seasons. A full check would follow
  the same trajectory in most folds and so meet many cached engine profiles; it is likely much shorter than its
  printed estimate, which assumes every later-round engine run is new.
- As in M4, a PASS makes an agent eligible under principle 3; it changes no site output (ADR-058), and principle 1's
  physical checks still apply.

## Scoring version 2 (ADR-074, 2026-10-05)

The results above are scoring version 1. The owner dropped the depth score's coverage bonus (ADR-074): `snow_depth`
is now exp(-|p50 - observed| / 0.15 m) only, and the p10-p90 range is judged by the uncertainty component alone. The
two versions do not compare; every run records its `scoring_version`.

### Milestones 3-5 re-scored, no agent re-run

The M3 competition from its stored predictions (`snowagent lab rescore --run-id m3-default-agents`), the M4 winner
from its predictions in the M4 cache (they reproduce the stored M4 rows exactly), and every agent of the M4 and M5
training runs from their stored score rows (the new depth score is a function of the stored `depth_error_m`; the
other components are unchanged):

| agent | composite v1 -> v2 | snow depth v1 -> v2 | layer structure | critical layers | uncertainty | robustness v1 -> v2 | depth MAE | p10-p90 coverage |
|---|---|---|---|---|---|---|---|---|
| SNOWPACK incumbent | 0.5089 -> 0.5022 | 0.6380 -> 0.5967 | 0.5129 | 0.2661 | 0.6265 | 0.6700 -> 0.6855 | 0.102 m | 0.76 |
| M4 winner `r10-m01-snowpack` | 0.5198 -> 0.5020 | 0.6733 -> 0.5967 | 0.5126 | 0.3014 | 0.5750 | 0.6982 -> 0.6729 | 0.102 m | 0.90 |
| M5 winner `r05-m03-snowpack` | 0.5399 -> 0.5216 | 0.7034 -> 0.6232 | 0.5334 | 0.3389 | 0.5620 | 0.7020 -> 0.6795 | 0.092 m | 0.95 |
| M5 `r02-m03-snowpack` (reduced-check fold winner) | 0.5260 -> 0.5105 | 0.6931 -> 0.6221 | 0.5186 | 0.3075 | 0.5790 | 0.6805 -> 0.6671 | 0.096 m | 0.91 |

Reading:
- The M4 winner's whole gain was the bonus. It draws the incumbent's engine profile with wider depth ranges: under
  version 2 its depth score equals the incumbent's (same p50), its better critical-layer confidence (+0.035) is
  offset by the uncertainty it gives up (-0.052) and lower robustness, and it ends level with the incumbent (0.5020
  vs 0.5022). In the M4 run the version-2 best of the last round would have been `r09-x02-snowpack` (0.5031); the
  version-1 winner ranks 6th of 10 there.
- The M5 winner keeps a clear lead (+0.019) because its gain is in the simulated snowpack (depth MAE 0.102 -> 0.092
  m, layer structure, critical layers), not in the ranges. Under version 2 the M5 run's per-round best is the same
  agent in every round from round 2 (0.5105, 0.5148, 0.5148, 0.5216, 0.5216).
- The milestone-4 and reduced milestone-5 promotion checks were judged under version 1 and are not re-judged here.

## Promotion check of the 2026-11-23 SNOWPACK training winner (reduced, 3 winters)

Run on the owner's Mac through the Mac queue (ADR-148), entry `training-20261123T000134Z-3c2aa9-r11-k1-loso-reduced-3s`:
`snowagent lab check-loso --genome training-20261123T000134Z-3c2aa9/11/1 --engine auto --season 2020-2021
--season 2021-2022 --season 2022-2023 --rounds 5 --population 6 --source .` (6 workers, 3 h 47 min of computing,
code `e1c17e44`). The checked agent is `snowpack-era5-fix` (`snowpack-1fdd0e8215`): the training run's winner was
its starting standard SNOWPACK, which since ADR-134 is also the check's incumbent.

| Held-out season | Cases | Fold winner | Winner | SNOWPACK | Difference | Result |
|---|---|---|---|---|---|---|
| 2020-2021 | 18 | snowpack-era5-fix | 0.6766 | 0.6766 | 0.0000 | tie |
| 2021-2022 | 26 | snowpack-era5-fix | 0.5978 | 0.5978 | 0.0000 | tie |
| 2022-2023 | 20 | snowpack-era5-fix | 0.6469 | 0.6469 | 0.0000 | tie |

Pooled over 64 held-out cases: 0.6328 vs 0.6328; 0 wins, 0 losses, 3 ties. **Result: FAIL** under the ADR-068 rule
(the pooled score does not beat the incumbent's), for the reduced procedure (5 rounds of 6, not 20 of 10).

Reading:
- In every fold, five rounds of SNOWPACK physics children found nothing that beat standard SNOWPACK on the fold's
  training winters, so each fold's winner is the incumbent itself and the held-out scores are identical by
  construction. The check confirms that this training run did not find an agent better than `snowpack-era5-fix`;
  it says nothing about held-out skill beyond that.
- Some children did better on the Parker Ridge check without winning on the training winters (2022-2023 fold,
  round 5: `r05-m02-snowpack` 0.5966 vs 0.5825).
- When a training run's winner is its own standard SNOWPACK, its promotion check can only tie; such a check is
  not worth Mac time and is not queued again.

Research and decision support only, not an avalanche forecast.

## Promotion check of Adriana Kensington (2026-11-19 SNOWPACK training winner, reduced, 3 winters)

Run on the owner's Mac through the Mac queue (ADR-148), entry `training-20261119T191922Z-2a9be2-r17-k1-loso-reduced-3s-p7`:
`snowagent lab check-loso --genome training-20261119T191922Z-2a9be2/17/1 --engine auto --season 2020-2021
--season 2021-2022 --season 2022-2023 --rounds 5 --population 7 --source .` (6 workers, 2 h 46 min of computing,
code `54947f7f`). Population 7, not 6: the 2026-11-19 run used family slots, which need at least 5 children a
round (population minus 2 survivors); the first try with population 6 stopped at once on that settings error.
The run predates ADR-134, so its folds start from, and are measured against, plain SNOWPACK (`snowpack-default`).

| Held-out season | Cases | Fold winner | Winner | SNOWPACK | Difference | Result |
|---|---|---|---|---|---|---|
| 2020-2021 | 29 | snowpack-default | 0.5566 | 0.5566 | 0.0000 | tie |
| 2021-2022 | 37 | snowpack-default | 0.5163 | 0.5163 | 0.0000 | tie |
| 2022-2023 | 25 | snowpack-default | 0.5946 | 0.5946 | 0.0000 | tie |

Pooled over 91 held-out cases: 0.5496 vs 0.5496; 0 wins, 0 losses, 3 ties. **Result: FAIL** under the ADR-068 rule,
for the reduced procedure (5 rounds of 7, not 20 of 10).

Reading:
- In every fold, five rounds of SNOWPACK physics children found nothing that beat plain SNOWPACK on the fold's
  training winters (fold composites 0.578, 0.580, 0.577), so each fold's winner is the incumbent and the held-out
  scores are identical by construction. Adriana Kensington came out of 17 rounds; five rounds do not repeat that
  search, so this reduced check cannot test her and says nothing about her held-out skill.
- As in the era5-fix check, a child did better on the Parker Ridge check (227 cases) without winning on the
  training winters: `r02-f04-snowpack` 0.5851 vs 0.5666 in the 2020-2021 and 2021-2022 folds.
- Both reduced checks of SNOWPACK training winners have now tied on every fold. A meaningful check of a SNOWPACK
  winner needs more rounds per fold (the full procedure), which is several times the Mac time.

Research and decision support only, not an avalanche forecast.

## Winter-by-winter tests of two training starts: facets-by-hours vs plain process (Quick, seed 0)

Run on the owner's Mac through the Mac queue (ADR-148), 6 workers, the Quick settings of ADR-125 (5 groups,
6 rounds of 10 agents, 2 survivors, seed 0; 877 pits of 25 winters; the locked winters 2023-2024 to 2025-2026
kept out of every part). Entries `winter-test-process-facet-hours-quick-s0` (`snowagent lab winter-test
--initial process-facet-hours --seed 0`, code `c3bfb88a`) and `winter-test-process-quick-s0` (`--initial process
--seed 0`, code `98eb4fa8`). `process-facet-hours` is the untrained base of the site's main model, Carver
Daniels (ADR-143).

| | from `process-facet-hours` | from `process` |
|---|---|---|
| Pooled, all held-out pits: trained / untrained / SNOWPACK | 0.6318 / 0.5990 / 0.6161 | 0.6136 / 0.5861 / 0.6161 |
| Against SNOWPACK, mean per winter (90% range) | +0.0122 (-0.0002 to +0.0247) | -0.0071 (-0.0192 to +0.0042) |
| Winters better / worse than SNOWPACK | 13 / 12 | 11 / 14 |
| Training gain, mean per winter (90% range) | +0.0334 (+0.0249 to +0.0423) | +0.0257 (+0.0174 to +0.0340) |
| Winters training helped / hurt | 23 / 2 | 18 / 7 |
| Memorising gap | 0.005 | 0.006 |
| Computing time (median round) | 60 min (1.9 min) | 94 min (3.0 min) |

Reading:
- Starting from facets-by-hours, training on other winters beat standard SNOWPACK on unseen winters by about
  1.2 points a winter; the 90% range just touches zero, so on one seed it is a likely edge, not a sure one.
  Starting from plain process, trained agents were level with or slightly below SNOWPACK (-0.7 a winter).
- Training itself carries to unseen winters from both starts (+3.3 and +2.6 points a winter), with no sign of
  memorising (half a point between the training winters and the unseen ones). Part of the difference between
  the two starts is in the start: untrained facets-by-hours already scores 1.3 points above untrained process.
- Both are seed 0 only. Seeds 1 and 2 of the facet-hours test were approved by the owner (results below);
  nothing here changes the site, the scores or `config/site_main_model.json`.
- The weakest winter for both is 2014-2015 (15 pits; -8.4 and -10.7 points against SNOWPACK).

Research and decision support only, not an avalanche forecast.

## Facets-by-hours winter-by-winter test: seeds 1 and 2 (Quick)

Same settings as the seed-0 test above (ADR-125 Quick, 5 groups, 6 rounds of 10, 2 survivors, 877 pits of 25
winters, locked winters 2023-2024 to 2025-2026 kept out), run on the owner's Mac through the Mac queue, 6 workers.
Entries `winter-test-process-facet-hours-quick-s1` (`--initial process-facet-hours --seed 1`, code `98eb4fa8`) and
`winter-test-process-facet-hours-quick-s2` (`--seed 2`, code `f2626e66`), both approved by the owner.

| from `process-facet-hours` | seed 0 | seed 1 | seed 2 |
|---|---|---|---|
| Pooled, all held-out pits: trained / SNOWPACK (untrained 0.5990) | 0.6318 / 0.6161 | 0.6380 / 0.6161 | 0.6391 / 0.6161 |
| Against SNOWPACK, mean per winter (90% range) | +0.0122 (-0.0002 to +0.0247) | +0.0179 (+0.0077 to +0.0278) | +0.0191 (+0.0074 to +0.0303) |
| Winters better / worse than SNOWPACK | 13 / 12 | 16 / 9 | 18 / 7 |
| Training gain, mean per winter (90% range) | +0.0334 (+0.0249 to +0.0423) | +0.0392 (+0.0329 to +0.0458) | +0.0404 (+0.0334 to +0.0476) |
| Winters training helped / hurt | 23 / 2 | 25 / 0 | 25 / 0 |
| Memorising gap | 0.005 | 0.000 | -0.000 |
| Promotion rule of the check (pooled beats SNOWPACK, loses at most 12 of 25) | pass | pass | pass |

Reading:
- All three seeds beat standard SNOWPACK on unseen winters: on average +1.6 points a winter (+1.2, +1.8, +1.9),
  pooled about 0.636 against 0.616. On seeds 1 and 2 the 90% range is clear of zero, so the seed-0 "likely edge"
  holds up across seeds.
- Training carries to new winters on every seed (+3.3 to +4.0 points a winter; seeds 1 and 2 helped in all 25
  winters), with no sign of memorising.
- 2014-2015 (15 pits) stays the weakest winter on every seed (-8.4, -3.9, -7.7 against SNOWPACK); 2018-2019 and
  2008-2009 were level on seed 0 but below SNOWPACK on seeds 1 and 2.
- Computing time: seed 2 took 1 h 24 min (median round 2.7 min). Seed 1 took 9 h 36 min of wall time with the same
  ~3 min rounds; the slow stretch was the last group's final rounds overnight, most likely the Mac sleeping.
- These are tests of the training method from this start, not of a single agent; they change nothing on the site,
  in the scores or in `config/site_main_model.json`. Next, approved by the owner: the thorough one-winter-at-a-time
  test (`--every-winter`, seed 0) and a 10-round, 10-agent training run from `process-facet-hours`.

Research and decision support only, not an avalanche forecast.

## Facets-by-hours: thorough winter-by-winter test, a 10x10 training run and its winner's stability check

Run on the owner's Mac through the Mac queue (ADR-148), 6 workers, all approved by the owner. The locked winters
2023-2024 to 2025-2026 were kept out of the winter test and the stability check.

**Thorough winter-by-winter test** (`winter-test-process-facet-hours-every-s0-b`: `snowagent lab winter-test
--initial process-facet-hours --every-winter --seed 0`, code `0a1ce04e`; each of 25 winters held out on its own,
6 rounds of 10, 877 pits; a re-run of the first attempt that the full disk stopped on 2026-11-24).

| from `process-facet-hours`, every winter held out | |
|---|---|
| Pooled, all held-out pits: trained / untrained / SNOWPACK | 0.6277 / 0.5990 / 0.6161 |
| Against SNOWPACK, mean per winter (90% range) | +0.6 points (-0.5 to +1.8) |
| Winters better / worse / level (check rule, 1e-4) | 12 / 12 / 1 (to 0.1 point: 11 / 12 / 2) |
| Training gain, mean per winter (90% range) | +2.7 points (+2.0 to +3.6); helped in 21, hurt in 3 |
| Memorising gap | 0.009 |
| Promotion rule of the check (pooled beats SNOWPACK, loses at most 12 of 25) | pass, at the limit (12 losses) |
| Computing time | 9 h 33 min (median round 3.6 min) |

- With one winter held out at a time, training from facets-by-hours still beats standard SNOWPACK pooled
  (0.628 vs 0.616), but the per-winter edge shrinks from about +1.6 (three Quick seeds) to +0.6, and its 90% range
  includes zero. It passes only at the limit, losing 12 of 25 winters.
- Training itself carries to unseen winters (+2.7 a winter), with about 0.9 points memorised.
- Best winters 2016-2017 (+8.9) and 2019-2020 (+7.6); worst 2014-2015 (15 pits, -6.2), 1999-2000 (-4.1) and
  2013-2014 (-3.6).

**10 rounds of 10 from `process-facet-hours`** (`train-facet-hours-r10-p10-2026-11-25-b`: `snowagent lab train
--initial process-facet-hours --rounds 10 --population 10 --seed 0`, code `54947f7f`, 28 min of rounds; a re-run of
the run the full disk stopped). Winner `r10-x01-process` (`train-facet-hours-r10-p10-2026-11-25-b/10/1`), training
composite 0.6418 (round 1 best 0.6331; gains flattened after round 6, 0.6406). Locked test winters (68 cases):
0.6278. Main changes from the default genes: facets form faster (`col_facet_hours` 72 to 44), depth hoar slower
(400 to 572), rounding faster (720 to 610), new snow and decomposing grains faster (24 to 18, 120 to 70).

**Stability check of the winner beside Carver Daniels** (`stability-train-facet-hours-r10-p10-2026-11-25-b`:
`snowagent lab stability-check --agent train-facet-hours-r10-p10-2026-11-25-b/10/1 --agent main`, code `54947f7f`;
590 pits with a test that broke at a known depth, 1076 broken layers, 350 of them easy and sudden; 2 h 19 min).

| | 10x10 winner | Carver Daniels | Chance |
|---|---|---|---|
| SK38 weakest-spot hits / depth alone (layering skill) | 56% / 53% (+2.8 pts) | 56% / 53% (+3.0 pts) | 33% |
| Four-sign count hits | 38% | 39% | 33% |
| Easy and sudden: SK38 / depth alone | 52% / 49% | 51% / 49% | 25% |
| Easy and sudden: four-sign count | 28% (no better than chance) | 29% | 25% |
| SK38 by plot: BOW / GOAT / SIMP | 49% / 62% / 60% | 49% / 62% / 59% | 35% / 33% / 29% |

- The 10x10 winner and the site's main model pick weak layers equally well; nothing here favours either.
- Carver's numbers differ slightly from the 2026-11-23 smoke check (+3.6 pts layering skill) because of code
  changes in between (`54947f7f` here).
- The 10x10 winner's promotion check (`check-loso`) is the next step (result below: PASS). Nothing here changes the site, the scores or
  `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Promotion check of the 10x10 facet-hours winner (reduced, 3 winters): PASS

Run on the owner's Mac through the Mac queue (ADR-148), entry
`train-facet-hours-r10-p10-2026-11-25-b-r10-k1-loso-reduced-3s`: `snowagent lab check-loso --genome
train-facet-hours-r10-p10-2026-11-25-b/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023
--rounds 5 --population 6 --source .` (6 workers, 44 min of computing, code `b15016c6`). The checked agent is
`r10-x01-process` (`process-05eb26e86f`). The run has no standard model (ADR-134 applies to runs that start from a
SNOWPACK standard), so the bar is plain SNOWPACK (`snowpack-default`): the same 91 held-out cases and SNOWPACK scores
as Adriana Kensington's check above.

| Held-out season | Cases | Fold winner | Evolved | SNOWPACK | Difference | Result |
|---|---|---|---|---|---|---|
| 2020-2021 | 29 | r03-x01-process | 0.6400 | 0.5566 | +0.0834 | win |
| 2021-2022 | 37 | r05-m02-process | 0.6243 | 0.5163 | +0.1080 | win |
| 2022-2023 | 25 | r04-m02-process | 0.6028 | 0.5946 | +0.0082 | win |

Pooled over 91 held-out cases: 0.6189 vs 0.5496 (+0.0693); 3 wins, 0 losses, 0 ties. **Result: PASS** under the
ADR-068 rule, for the reduced procedure (5 rounds of 6, not 10 of 10).

| Pooled component | Evolved | SNOWPACK |
|---|---|---|
| Snow depth | 0.615 | 0.597 |
| Layer structure | 0.574 | 0.510 |
| Critical layers | 0.643 | 0.489 |
| Uncertainty | 0.656 | 0.646 |
| Robustness | 0.653 | 0.678 |
| Depth MAE | 0.085 m | 0.097 m |

Reading:
- The first promotion check in the lab that an evolved agent's training procedure passes: training from
  `process-facet-hours`, with each test winter held out, beats plain SNOWPACK in all three winters, most of it on
  critical layers and layer structure, with a smaller depth error. Robustness is the one component below SNOWPACK.
- The margin is large in 2020-2021 and 2021-2022 (+8 and +11 points) and small in 2022-2023 (+0.8 points).
- What this tests: the reduced procedure from the run's start, not `r10-x01-process` itself. Each fold's winner is
  a 5-round agent (fold training composites 0.632 to 0.637, against 0.642 for the 10x10 winner), and three winters
  are a small sample. A PASS is necessary, not sufficient (principle 1's physical checks still apply).
- The bar is plain SNOWPACK, not the best standard (`snowpack-era5-fix`) or the site's main model, Carver Daniels.
  The stability check (above) has the winner level with Carver.
- Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Plain-process winter-by-winter tests: seeds 1 and 2 (Quick)

Same Quick settings as the seed-0 test (ADR-125: 5 groups, 6 rounds of 10, 2 survivors, 877 pits of 25 winters,
locked winters 2023-2024 to 2025-2026 kept out), on the owner's Mac through the Mac queue, 6 workers, both approved
by the owner. Entries `winter-test-process-quick-s1` (`snowagent lab winter-test --initial process --seed 1`, code
`54947f7f`) and `winter-test-process-quick-s2` (`--seed 2`, code `821e765d`).

| from `process` | seed 0 | seed 1 | seed 2 |
|---|---|---|---|
| Pooled, all held-out pits: trained / SNOWPACK (untrained 0.5861) | 0.6136 / 0.6161 | 0.6144 / 0.6161 | 0.6212 / 0.6161 |
| Against SNOWPACK, mean per winter (90% range) | -0.0071 (-0.0192 to +0.0042) | -0.0044 (-0.0144 to +0.0052) | +0.0023 (-0.0076 to +0.0123) |
| Winters better / worse than SNOWPACK | 11 / 14 | 11 / 14 | 12 / 13 |
| Training gain, mean per winter (90% range) | +0.0257 (+0.0174 to +0.0340) | +0.0284 (+0.0218 to +0.0350) | +0.0352 (+0.0268 to +0.0435) |
| Winters training helped / hurt | 18 / 7 | 23 / 2 | 22 / 3 |
| Promotion rule of the check (pooled beats SNOWPACK, loses at most 12 of 25) | fail | fail | fail (13 losses) |

Reading:
- From plain `process`, trained agents are level with standard SNOWPACK on unseen winters on every seed (-0.7,
  -0.4, +0.2 a winter; every 90% range includes zero), and all three fail the check's rule. From
  `process-facet-hours` the three Quick seeds gave +1.2, +1.8 and +1.9. Facets-by-hours is the better training start.
- Training carries to new winters from plain `process` too (+2.6 to +3.5 a winter), with no sign of memorising.
- Seed 2's pooled score beats SNOWPACK's, but it is below SNOWPACK in 13 of 25 winters, one more than the rule
  allows. It gains on layer structure (0.562 vs 0.547) and critical layers (0.675 vs 0.661) and loses on snow depth
  (0.613 vs 0.630; depth MAE 0.094 vs 0.087 m).
- Seed 2 took 8 h 51 min of computing time although its rounds took about 3 min each (seed 1: 1 h 31 min); the Mac
  was most likely asleep for part of it.

Research and decision support only, not an avalanche forecast.

## 10x10 facet-hours runs, seeds 1 and 2, and their reduced promotion checks: both PASS

Two repeats of the 10x10 run from `process-facet-hours` (ADR-161: adopt only what several seeds agree on), on the
owner's Mac through the Mac queue, 6 workers, code `b15016c6`: `snowagent lab train --initial process-facet-hours
--rounds 10 --population 10 --seed 1` (entry `train-facet-hours-r10-p10-s1-2026-11-27`, 33 min) and `--seed 2`
(`train-facet-hours-r10-p10-s2-2026-11-27`, 39 min of computing).

| 10x10 from `process-facet-hours` | seed 0 | seed 1 | seed 2 |
|---|---|---|---|
| Winner | `r10-x01-process` | `r10-x01-process` | `r08-x01-process` |
| Training composite | 0.6418 | 0.6415 | 0.6412 |
| Locked winters (68 cases) | 0.6278 | 0.6176 | 0.6144 |
| Reduced promotion check (3 winters, 5 rounds of 6): pooled evolved / SNOWPACK, 91 cases | 0.6189 / 0.5496 | 0.6299 / 0.5496 | 0.6245 / 0.5496 |
| Check wins / losses / ties; result | 3 / 0 / 0; PASS | 3 / 0 / 0; PASS | 3 / 0 / 0; PASS |

Checks: entries `train-facet-hours-r10-p10-s1-2026-11-27-r10-k1-loso-reduced-3s` and `...-s2-...`: `snowagent lab
check-loso --genome <run>/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023 --rounds 5
--population 6 --source .` (38 and 43 min of computing). The check re-runs training with the run's own seed, so
these are two independent repeats of seed 0's PASS. The bar is plain SNOWPACK (`snowpack-default`), the same 91
held-out cases and scores as seed 0's check.

| Held-out season (cases) | SNOWPACK | seed 0 | seed 1 | seed 2 |
|---|---|---|---|---|
| 2020-2021 (29) | 0.5566 | 0.6400 | 0.6441 | 0.6523 |
| 2021-2022 (37) | 0.5163 | 0.6243 | 0.6157 | 0.6067 |
| 2022-2023 (25) | 0.5946 | 0.6028 | 0.6391 | 0.6178 |

| Pooled component | SNOWPACK | seed 0 | seed 1 | seed 2 |
|---|---|---|---|---|
| Snow depth | 0.597 | 0.615 | 0.613 | 0.624 |
| Layer structure | 0.510 | 0.574 | 0.572 | 0.587 |
| Critical layers | 0.489 | 0.643 | 0.657 | 0.633 |
| Uncertainty | 0.646 | 0.656 | 0.663 | 0.659 |
| Robustness | 0.678 | 0.653 | 0.718 | 0.679 |
| Depth MAE | 0.097 m | 0.085 m | 0.085 m | 0.082 m |

Reading:
- The PASS repeats on all three seeds: 9 of 9 held-out winters won, pooled margins +6.9, +8.0 and +7.5 points.
  2022-2023 stays the closest winter (+0.8, +4.4, +2.3 points). Most of the gain is again on critical layers and
  layer structure, with a smaller depth error.
- Seed 0's low robustness (below SNOWPACK) does not repeat: seed 1 is above SNOWPACK and seed 2 level.
- The three runs reach the same training score (within 0.0006). On the locked winters seeds 1 and 2 are 1.0 to 1.3
  points below seed 0, so seed 0's locked score was partly luck.
- What the seeds agree on, beyond the `process-facet-hours` start: all three winners turn off the surface and wind
  process switches. Faceting hours (44 / 24 / 24), depth hoar hours (572 / 404 / 400) and the plot snowfall factors
  disagree, so they are not adopted from these runs.
- Same caveats as seed 0: the reduced procedure (5 rounds of 6, not 10 of 10), three winters, and plain SNOWPACK as
  the bar rather than `snowpack-era5-fix` or Carver Daniels. Next, approved by the owner: the full-strength check of
  the seed-0 winner (10 rounds of 10 per fold), then the stability check of the seed-1 and seed-2 winners.
- Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Stability check of the 10x10 facet-hours seed-1 and seed-2 winners: level with seed 0 and Carver

Run on the owner's Mac through the Mac queue (ADR-148), entry `stability-train-facet-hours-r10-p10-s1-s2-2026-11-27`:
`snowagent lab stability-check --agent train-facet-hours-r10-p10-s1-2026-11-27/10/1 --agent
train-facet-hours-r10-p10-s2-2026-11-27/10/1` (6 workers, code `ce1e6e10`, 1 min 16 s of computing, no failed runs;
the same 590 pits with a test that broke at a known depth, 1076 broken layers, 350 of them easy and sudden, locked
winters left out). The lab names the seed-1 winner Kima Baccalieri and the seed-2 winner Avon Funkhouser. Seed 0 and
Carver Daniels are from the seed-0 check above (code `54947f7f`); Carver was not re-run.

| | seed 0 (`r10-x01`) | seed 1 (`r10-x01`, Kima) | seed 2 (`r08-x01`, Avon) | Carver Daniels | Chance |
|---|---|---|---|---|---|
| SK38 weakest-spot hits / depth alone (layering skill) | 56% / 53% (+2.8 pts) | 56% / 53% (+3.7 pts) | 57% / 53% (+4.0 pts) | 56% / 53% (+3.0 pts) | 33% |
| Four-sign count hits | 38% | 39% | 40% | 39% | 33% |
| Easy and sudden: SK38 / depth alone | 52% / 49% | 52% / 49% | 52% / 49% | 51% / 49% | 25% |
| Easy and sudden: four-sign count | 28% (no better than chance) | 29% (no better than chance) | 30% | 29% | 25% |
| SK38 by plot: BOW / GOAT / SIMP | 49% / 62% / 60% | 49% / 63% / 60% | 50% / 63% / 60% | 49% / 62% / 59% | 35% / 33% / 29% |

Reading:
- All three 10x10 winners pick weak layers about as well as each other and as Carver Daniels: SK38 hits within one
  point, layering skill +2.8 to +4.0 points over depth alone. The spread between seeds is about the size of the
  spread between code versions, so nothing here separates them.
- The 9 of 9 promotion-check wins come from depth, structure and critical-layer scores, not from better
  weakest-spot picking; on this check the winners stay level with the site's main model.
- The check took about a minute, against 2 h 19 min for the seed-0 check (which also ran Carver); the earlier
  estimate of 2 to 3 h was too high.
- Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Full-strength promotion check of the 10x10 facet-hours seed-0 winner (3 winters): PASS

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-2026-11-25-b-r10-k1-loso-full-3s`
(owner approval on the dashboard, `snowpack-104-p2`): `snowagent lab check-loso --genome
train-facet-hours-r10-p10-2026-11-25-b/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023
--source .` (6 workers, code `ce1e6e10`, 1 h 40 min of computing). No `--rounds`/`--population` override, so each fold
re-ran the run's own 10 rounds of 10 from `process-facet-hours` with seed 0. Same 3 winters and same 91 held-out cases
as the reduced check above.

| Held-out winter | Cases | Fold winner | Evolved | SNOWPACK | Diff | Reduced check diff |
|---|---|---|---|---|---|---|
| 2020-2021 | 29 | `r09-x01-process` | 0.6311 | 0.5566 | +0.075 | +0.083 |
| 2021-2022 | 37 | `r07-x02-process` | 0.6302 | 0.5163 | +0.114 | +0.108 |
| 2022-2023 | 25 | `r08-x02-process` | 0.5995 | 0.5946 | +0.005 | +0.008 |
| Pooled | 91 | | 0.6206 | 0.5496 | +0.071 | +0.069 |

3 wins, 0 losses, 0 ties: **PASS**. Pooled components (evolved vs SNOWPACK): snow depth 0.615 vs 0.597, layer
structure 0.573 vs 0.510, critical layers 0.640 vs 0.489, uncertainty 0.671 vs 0.646, robustness 0.658 vs 0.678;
depth error 0.084 vs 0.097 m.

Reading:
- The full-strength check repeats the reduced PASS almost exactly (pooled +0.071 vs +0.069), so the "weaker test"
  caveat on the reduced check does not change the outcome: 5 rounds of 6 were already enough here.
- 2022-2023 stays the closest winter and is thinner at full strength (+0.5 points, against +0.8 reduced). One more
  close winter like it would turn into a loss, so three winters remain a small sample.
- Robustness stays below SNOWPACK (0.658 vs 0.678) for seed 0; the gain is again on critical layers and structure.
- The bar is still plain SNOWPACK, not Carver Daniels or `snowpack-era5-fix`.
- Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## 10x10 facet-hours run, seed 3: lower score, and the seeds' agreement narrows

A fourth repeat of the 10x10 run from `process-facet-hours` (ADR-161), on the owner's Mac through the Mac queue,
entry `train-facet-hours-r10-p10-s3-2026-11-27`: `snowagent lab train --initial process-facet-hours --rounds 10
--population 10 --seed 3` (6 workers, code `1ee2bee3`, 38 min of computing, cache hit rate 18%, no engine runs).

| 10x10 from `process-facet-hours` | seed 0 | seed 1 | seed 2 | seed 3 |
|---|---|---|---|---|
| Winner | `r10-x01-process` | `r10-x01-process` | `r08-x01-process` | `r08-x02-process` |
| Best composite, round 1 | 0.6331 | 0.6327 | 0.6331 | 0.6223 |
| Training composite | 0.6418 | 0.6415 | 0.6412 | 0.6338 |
| Locked winters (68 cases) | 0.6278 | 0.6176 | 0.6144 | 0.6006 |
| Faceting hours | 44 | 24 | 24 | 24 |
| Depth hoar hours | 572 | 404 | 400 | 252 |
| Surface / wind / kinetics switches | off / off / off | off / off / off | off / off / off | off / on / on |

Reading:
- Seed 3 started about 1 point lower in round 1 (0.6223 against 0.633) and never caught up: it stalled at 0.6338
  from round 8, 0.8 points below the other three, and 1.4 to 2.7 points lower on the locked winters.
- The train-vs-held-out gap on the monitor winter (2022-2023) widened four rounds in a row (flags in rounds 9 and
  10). That is a warning signal only, since the monitor winter is also training data; `check-loso` is the evidence.
- What all four seeds agree on: the surface switch off, and faceting hours at the 24 h floor on three of four. Seed 3
  keeps the wind and kinetics switches on, so "wind off" is no longer unanimous. Depth hoar hours keep disagreeing
  (252 to 572). Under ADR-161 nothing new is adopted from this run.
- Next, by the queue's rule: its reduced 3-winter promotion check, after the approved full-strength checks of the
  seed-1 and seed-2 winners.
- Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Full-strength promotion checks of the 10x10 facet-hours seed-1 and seed-2 winners (3 winters): both PASS

Run on the owner's Mac through the Mac queue (ADR-148), entries
`train-facet-hours-r10-p10-s1-2026-11-27-r10-k1-loso-full-3s` and
`train-facet-hours-r10-p10-s2-2026-11-27-r10-k1-loso-full-3s` (owner approval on the dashboard, `snowpack-104-p3`):
`snowagent lab check-loso --genome train-facet-hours-r10-p10-s<N>-2026-11-27/10/1 --engine auto --season 2020-2021
--season 2021-2022 --season 2022-2023 --source .` (6 workers; seed 1 code `7eb1f27d`, 2 h 0 min of computing; seed 2
code `92a74014`, 2 h 8 min). No `--rounds`/`--population` override, so each fold re-ran the run's own 10 rounds of 10
from `process-facet-hours` with the run's seed. Same 3 winters and 91 held-out cases as the reduced checks; the
SNOWPACK scores are identical, so the held-out cases did not change between the two code versions.

| Held-out winter | Cases | SNOWPACK | Seed 0 full | Seed 1 full | Seed 1 reduced | Seed 2 full | Seed 2 reduced |
|---|---|---|---|---|---|---|---|
| 2020-2021 | 29 | 0.5566 | +0.075 | +0.073 | +0.088 | +0.108 | +0.096 |
| 2021-2022 | 37 | 0.5163 | +0.114 | +0.122 | +0.100 | +0.116 | +0.090 |
| 2022-2023 | 25 | 0.5946 | +0.005 | +0.046 | +0.044 | +0.057 | +0.023 |
| Pooled | 91 | 0.5496 | +0.071 (0.6206) | +0.082 (0.6319) | +0.080 | +0.098 (0.6474) | +0.075 |

Both: 3 wins, 0 losses, 0 ties: **PASS**. Pooled components (seed 1 / seed 2 / SNOWPACK): snow depth 0.615 / 0.625 /
0.597, layer structure 0.581 / 0.586 / 0.510, critical layers 0.667 / 0.694 / 0.489, uncertainty 0.664 / 0.684 /
0.646, robustness 0.674 / 0.688 / 0.678; depth error 0.084 / 0.081 / 0.097 m.

Reading:
- All three seeds now pass at full strength as well as reduced: 6 checks, 18 held-out winter folds, no losses.
- Full strength scored as well as or better than reduced for seeds 1 and 2 (+0.082 vs +0.080, +0.098 vs +0.075), as
  it did for seed 0, so the reduced 5x6 check is not flattering these runs.
- 2022-2023, the close winter for seed 0 (+0.005), is clearer for seeds 1 and 2 (+0.046, +0.057).
- Seed 2 is the first evolved agent here to edge SNOWPACK on robustness (0.688 vs 0.678); seeds 0 and 1 stay just
  below. The gain remains mostly critical layers and layer structure.
- The bar is still plain SNOWPACK, not Carver Daniels or `snowpack-era5-fix`; three winters remain a small sample.
- Next, by the queue's rule: the reduced 3-winter promotion check of the seed-3 winner.
- Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Carver Daniels retrained on the corrected pits (seed 31): level with the start

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-carver-pitfix-s31-2026-11-27` (owner's
approval, 2026-11-27 20:34 UTC): `snowagent lab train --initial data/lab/outputs/exports/carver-site-genome.json
--rounds 15 --population 20 --survivors 3 --seed 31 --area-check jasper` (6 workers, code `d126ae6b`, 1 h 23 min of
computing), after the pit-reader fixes and crust-code change (ADR-162/163) and the case rebuild of 2026-11-27. The
start is the site genome as exported before ADR-167 (`proc_sw_meltkeep` crust, not refreeze). It stopped itself
after round 11 (no locked-winter gain above 0.001 in 8 rounds, ADR-094).

| | Start (site Carver, `carver-facet-hours-dh-base-crusts`) | Winner `r11-x04-process` |
|---|---|---|
| Training composite (877 cases) | 0.6403 | 0.6433 (+0.003) |
| Locked winters 2023-24 to 2025-26 (68) | 0.6332 | 0.6341 (+0.001) |
| Parker Ridge check (227) | 0.6036 | 0.6045 (+0.001) |

`snowpack-era5-fix` scored 0.5881 on the same locked winters. Best locked score in the run: 0.6363
(`r03-m03-process`, round 3, not selected). Winner reference `train-carver-pitfix-s31-2026-11-27/11/1`, genome
`process-e9b4a6b404`.

Largest moves from the start: Bow Summit snowfall 1.01 -> 1.19 and Simpson 1.13 -> 1.01; crust boost above
1.81 -> 1.53; new-surface-facet gradient 78 -> 100 K/m and hours 32 -> 21; precipitation particle hours 24 -> 36.

Reading:
- On the corrected pits the retrain gains almost nothing over Carver's own settings: +0.003 on training winters and
  +0.001 on the locked winters and Parker Ridge, well inside the round-to-round wobble. Carver's settings were
  already near the best this search finds; the corrected pits did not open a new direction.
- More Bow Summit snowfall and a weaker crust boost above repeat what the three ADR-161 seeds agreed on.
- No promotion check queued: every fold would restart from Carver's site genome, which was trained on all the
  held-out winters (ADR-097's reason; the draw pool of ADR-166 cannot see an `--initial` genome's history), so the
  check would not test unseen winters.
- Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Reduced promotion check of the 10x10 seed-3 winner, and seed 2 on 3 winters drawn at random: both PASS

Run on the owner's Mac through the Mac queue (ADR-148), 5 rounds of 6 per fold, `--engine auto`:

- `train-facet-hours-r10-p10-s3-2026-11-27-r10-k1-loso-reduced-3s`: `snowagent lab check-loso --genome
  train-facet-hours-r10-p10-s3-2026-11-27/10/1 --season 2020-2021 --season 2021-2022 --season 2022-2023 --rounds 5
  --population 6 --source .` (code `d126ae6b`). It started on 2026-11-28 and was cut by the power outage; it resumed
  and finished on 2026-11-29 (26 h on the clock, most of it the Mac being off; a normal round took 2 to 3 min).
- `train-facet-hours-r10-p10-s2-2026-11-27-r10-k1-loso-draw4127-3w` (ADR-166): `snowagent lab check-loso --genome
  train-facet-hours-r10-p10-s2-2026-11-27/10/1 --random-winters 3 --draw-seed 4127 --rounds 5 --population 6
  --source .` (code `9402aef2`, 47 min). Draw 4127 held out 2007-2008, 2017-2018 and 2021-2022 (3 of a pool of 25).

| Seed 3, fixed winters | Cases | Fold winner | Evolved | SNOWPACK | Diff |
|---|---|---|---|---|---|
| 2020-2021 | 29 | `r03-m03-process` | 0.6494 | 0.5566 | +0.093 |
| 2021-2022 | 37 | `start-m07-process` | 0.5850 | 0.5163 | +0.069 |
| 2022-2023 | 25 | `r04-x01-process` | 0.5984 | 0.5946 | +0.004 |
| Pooled | 91 | | 0.6085 | 0.5496 | +0.059 |

| Seed 2, draw 4127 | Cases | Fold winner | Evolved | SNOWPACK | Diff |
|---|---|---|---|---|---|
| 2007-2008 | 40 | `r05-x01-process` | 0.6560 | 0.6436 | +0.012 |
| 2017-2018 | 33 | `r05-x01-process` | 0.6361 | 0.5861 | +0.050 |
| 2021-2022 | 37 | `r05-x01-process` | 0.6067 | 0.5163 | +0.090 |
| Pooled | 110 | | 0.6309 | 0.5803 | +0.051 |

Both: 3 wins, 0 losses, 0 ties: **PASS**. Pooled components (evolved vs SNOWPACK), seed 3: snow depth 0.609 vs 0.597,
layer structure 0.561 vs 0.510, critical layers 0.607 vs 0.489, uncertainty 0.661 vs 0.646, robustness 0.701 vs
0.678; depth error 0.086 vs 0.097 m. Seed 2, draw 4127: 0.648 vs 0.636, 0.583 vs 0.518, 0.656 vs 0.577, 0.675 vs
0.661, 0.641 vs 0.633; depth error 0.081 vs 0.093 m.

Reading:
- Seed 3, the weakest of the four training runs, still passes, by the smallest reduced margin so far (+0.059,
  against +0.069 to +0.080 for seeds 0 to 2). 2022-2023 is again the close winter (+0.004, the thinnest fold yet).
  All four seeds now pass the reduced check; 12 of 12 fixed-winter folds won.
- Seed 2 also passes on randomly drawn winters, the first check off the 2020-23 winters. Only 2 of the 3 winters are
  new (2021-2022 was in the fixed set and scores the same, +0.090 against +0.090 reduced). On the new ones the margin
  is smaller: +0.050 on 2017-2018 and +0.012 on 2007-2008, where SNOWPACK itself scores well (0.644). The pooled
  margin, +0.051, is below the fixed-winter +0.075, so the fixed winters were somewhat flattering, but the result holds.
- The gain stays mostly in critical layers and layer structure; seed 3 is above SNOWPACK on robustness, seed 2 on the
  drawn winters just above.
- Next, by the queue's rule: random-draw reduced checks (ADR-166) of the seed-1 (draw 5813) and seed-0 (draw 2690)
  winners.
- The bar is still plain SNOWPACK, not Carver Daniels or `snowpack-era5-fix`. Nothing here changes the site, the
  scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Seed-1 winner on 3 winters drawn at random (draw 5813): PASS

Run on the owner's Mac through the Mac queue (ADR-148), entry
`train-facet-hours-r10-p10-s1-2026-11-27-r10-k1-loso-draw5813-3w` (ADR-166): `snowagent lab check-loso --genome
train-facet-hours-r10-p10-s1-2026-11-27/10/1 --engine auto --random-winters 3 --draw-seed 5813 --rounds 5
--population 6 --source .` (6 workers, code `9402aef2`, 45 min of computing). Draw 5813 held out 2005-2006, 2008-2009
and 2014-2015 (3 of a pool of 25), none of them in any earlier check.

| Held-out winter | Cases | Fold winner | Evolved | SNOWPACK | Diff |
|---|---|---|---|---|---|
| 2005-2006 | 34 | `r04-x01-process` | 0.6665 | 0.6245 | +0.042 |
| 2008-2009 | 40 | `r04-x01-process` | 0.6263 | 0.6006 | +0.026 |
| 2014-2015 | 15 | `r04-x01-process` | 0.4373 | 0.3795 | +0.058 |
| Pooled | 89 | | 0.5998 | 0.5660 | +0.034 |

3 wins, 0 losses, 0 ties: **PASS**. Pooled components (evolved vs SNOWPACK): snow depth 0.560 vs 0.552, layer
structure 0.557 vs 0.524, critical layers 0.649 vs 0.568, uncertainty 0.650 vs 0.637, robustness 0.567 vs 0.615;
depth error 0.111 vs 0.114 m.

Reading:
- Seed 1 passes on three winters no check had used, but by less than half its margin on the usual 2020-23 winters
  (+0.034 against +0.080 reduced). With seed 2's draw (+0.051 against +0.075), the usual winters look somewhat
  flattering for this family; every fold is still a win.
- Robustness is clearly below SNOWPACK here (0.567 vs 0.615); the gain is critical layers and layer structure.
- 2014-2015 is a hard winter for both (15 cases, SNOWPACK 0.38).
- Next: the seed-0 winner's random draw (2690), then the owner-approved seed-4 10x10 run.
- The bar is still plain SNOWPACK. Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Seed-0 winner on 3 winters drawn at random (draw 2690): PASS

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-2026-11-25-b-r10-k1-loso-draw2690-3w-b` (ADR-166; re-queued after the first entry was cancelled to make room for seed 4): `snowagent lab check-loso --genome train-facet-hours-r10-p10-2026-11-25-b/10/1 --engine auto --random-winters 3 --draw-seed 2690 --rounds 5 --population 6 --source .`. Draw 2690 held out 2007-2008, 2010-2011 and 2012-2013 (3 of a pool of 25). 2007-2008 was also held out by the seed-2 draw.

| Held-out winter | Cases | Fold winner | Evolved | SNOWPACK | Diff |
|---|---|---|---|---|---|
| 2007-2008 | 40 | `r04-x01-process` | 0.6491 | 0.6436 | +0.0055 |
| 2010-2011 | 38 | `r04-m02-process` | 0.6412 | 0.5958 | +0.0455 |
| 2012-2013 | 38 | `r04-x01-process` | 0.5886 | 0.5759 | +0.0126 |
| Pooled | 116 | | 0.6240 | 0.6062 | +0.018 |

3 wins, 0 losses, 0 ties: **PASS**.

Reading:
- The pass holds, but this is the smallest random-draw margin so far (+0.018, against +0.034 for seed 1 and +0.051
  for seed 2). The 2010-2011 win carries most of it; 2007-2008 is only +0.0055, where SNOWPACK already scores 0.644.
- Against the fixed 2020-23 winters the seed-0 reduced check was +0.069. All three random draws (seeds 0, 1 and 2)
  pass, with smaller margins each time, so the fixed winters have flattered this family consistently.
- The bar is still plain SNOWPACK. Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## 10x10 facet-hours run, seed 4: best training composite, lower locked score

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-s4-2026-11-29` (Ben's approval on the dashboard, proposal 4): `snowagent lab train --initial process-facet-hours --rounds 10 --population 10 --seed 4`. The leaderboard was flat from round 3 (0.6395) to round 9 and rose to 0.6430 in round 10. The winner is `r10-m05-process` (process-cdd506b767).

| Seed | Winner | Training composite | Locked winters |
|---|---|---|---|
| 0 | `r10-x01-process` | 0.6418 | 0.6278 |
| 1 | `r10-x01-process` | 0.6415 | 0.6176 |
| 2 | `r08-x01-process` | 0.6412 | 0.6144 |
| 3 | `r08-x02-process` | 0.6338 | 0.6006 |
| 4 | `r10-m05-process` | 0.6430 | 0.6050 |

Reading:
- Seed 4 has the highest training composite of the five, but its locked-winter score (0.6050) is level with seed 3 and
  below seeds 0 to 2. Training composite alone does not pick the winner (ADR-161): the promotion checks decide.
- Its winner turns the kinetics switch off and the duration switch on, where seed 3 kept kinetics on, and it
  moves many other genes (listed in its `train.log`). The seeds still split on the depth-hoar and switch settings, so
  nothing new is adopted.
- Queued next, by the queue's rule: a reduced random-winter check of this winner (draw 7318), and the first random-draw
  check of the seed-3 winner (draw 4480), which has had only the fixed-winter checks.
- The bar is still plain SNOWPACK. Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Seed-4 winner on 3 winters drawn at random (draw 7318): PASS

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-s4-2026-11-29-r10-k1-loso-draw7318-3w` (ADR-166, the random-winter check of the seed-4 winner queued after its 10x10 run): `snowagent lab check-loso --genome train-facet-hours-r10-p10-s4-2026-11-29/10/1 --engine auto --random-winters 3 --draw-seed 7318 --rounds 5 --population 6 --source .`. Draw 7318 held out 2005-2006, 2015-2016 and 2020-2021 (3 of a pool of 25). It took about 2 h 50 min on the clock, finishing at 11:17 UTC.

| Held-out winter | Cases | Fold winner | Evolved | SNOWPACK | Diff |
|---|---|---|---|---|---|
| 2005-2006 | 34 | `r04-x01-process` | 0.6849 | 0.6245 | +0.0604 |
| 2015-2016 | 43 | `r04-x01-process` | 0.6413 | 0.5522 | +0.0891 |
| 2020-2021 | 29 | `r03-m01-process` | 0.6397 | 0.5566 | +0.0831 |
| Pooled | 106 | | 0.6513 | 0.5719 | +0.079 |

3 wins, 0 losses, 0 ties: **PASS**.

Reading:
- The largest random-draw margin of the five seeds' random checks so far (+0.079), with all three winters won. Its locked-winter
  score (0.6050) was below seeds 0 to 2, so the training composite (0.6430, the highest) did not pick the winner: the
  promotion check decides. Seed 4 has no fixed-winter reduced check yet, so its margin is not yet compared with the 2020-23 winters.
- Still to do for seed 4: its reduced fixed-winter check (queued) and the full-strength check.
- The bar is still plain SNOWPACK. Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Seed-3 winner on 3 winters drawn at random (draw 4480): PASS, smallest margin yet

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-s3-2026-11-27-r10-k1-loso-draw4480-3w` (ADR-166): `snowagent lab check-loso --genome train-facet-hours-r10-p10-s3-2026-11-27/10/1 --engine auto --random-winters 3 --draw-seed 4480 --rounds 5 --population 6 --source .`. Draw 4480 held out 2008-2009, 2013-2014 and 2022-2023 (3 of a pool of 25). It took about 46 min on the clock, finishing at 12:03 UTC.

| Held-out winter | Cases | Fold winner | Evolved | SNOWPACK | Diff |
|---|---|---|---|---|---|
| 2008-2009 | 40 | `r03-m03-process` | 0.6173 | 0.6006 | +0.0167 |
| 2013-2014 | 36 | `r03-m03-process` | 0.6096 | 0.5967 | +0.0129 |
| 2022-2023 | 25 | `r04-x01-process` | 0.5984 | 0.5946 | +0.0038 |
| Pooled | 101 | | 0.6103 | 0.5983 | +0.012 |

3 wins, 0 losses, 0 ties: **PASS**.

Reading:
- The pass holds, but it is the smallest margin of any promotion check so far (+0.012). 2022-2023 is only +0.0038. Seed 3 had
  the lowest training composite (0.6338) and locked score (0.6006) of the five seeds, and it is the weakest on the
  drawn winters too. Its margin on the fixed 2020-23 winters was +0.059 (reduced), so it shrank here as well.
- Seed 3 has now had its reduced fixed-winter check, this random-draw check and, queued next, the full-strength check.
- The bar is still plain SNOWPACK. Nothing here changes the site, the scores or `config/site_main_model.json`.

Research and decision support only, not an avalanche forecast.

## Known-answer test (ADR-157)

`snowagent lab known-answer --out data/lab_ka --truth config/site_main_model.json --workers 4` builds a copy of the
cases whose withheld pits are a known agent's predictions plus observer noise (`--noise 0` for none, `--wobble
snow_mult_bow=0.1` to vary true genes per case). Train on it with `--data-root data/lab_ka` as usual, then
`snowagent lab known-answer-read <run> --start <start genome> --data-root data/lab_ka` prints, per gene, the start,
true and found value and how much of the way the run went. First result (2026-11-24, Carver as the truth): training
closes nearly all of the score gap, the locked winters come out about 1 point lower than the training winters from
overfitting alone, and only about a third of the settings that matter are recovered; use a new seed for every run
meant to confirm another (the random stream depends only on seed and round).

## Random-winter check of the pit-hoar switch (ADR-171): PASS, fix on beats fix off

Run in the cloud (4 workers, code `48f8d3d`), 2026-11-30, the owner's "Yes". Two checks on the same draw (1171:
2017-2018, 2019-2020, 2020-2021, of 25 open winters; locked winters never drawn), each 5 rounds of 6 from the standard
`process-facet-hours` genome as a file, so the bar is plain SNOWPACK: `snowagent lab check-loso --genome <file>
--initial <file> --random-winters 3 --draw-seed 1171 --rounds 5 --population 6` with `proc_sw_pitsh: facets`
(`pitsh6-draw1171`, 1 h 30 min) and without (`pfh-draw1171`, 1 h 19 min).

| Held-out season | Cases | Fix on | Fix off | SNOWPACK | On minus off |
|---|---|---|---|---|---|
| 2017-2018 | 33 | 0.6325 | 0.6133 | 0.5849 | +0.0192 |
| 2019-2020 | 45 | 0.6650 | 0.6464 | 0.5281 | +0.0186 |
| 2020-2021 | 29 | 0.6434 | 0.6526 | 0.5615 | -0.0092 |
| Pooled | 107 | 0.6434 | 0.6356 | 0.5509 | +0.0078 |

Both PASS (3 wins of 3 against plain SNOWPACK). The switch adds +0.78 points per held-out case, as on the training
winters (+0.81), better in 2 of 3 winters. Reduced procedure, three winters: a small sample. The site is unchanged.
A genome file used to crash `check-loso` (no training plan, so no standard model); it is now measured against plain
SNOWPACK.

## Carver-pitfix seed-31 winner: promotion check, reduced on 3 fixed winters: PASS

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-carver-pitfix-s31-r11-reduced-3s` (queued 2026-11-30 23:50 UTC): `snowagent lab check-loso --genome train-carver-pitfix-s31-2026-11-27/11/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023 --rounds 5 --population 6 --source .`. The winner is `r11-x04-process` (training composite 0.6433). It took about 1 h 48 min on the clock, finishing at 01:43 UTC on 1 December.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome |
|---|---|---|---|---|---|
| 2020-2021 | 29 | 0.6685 | 0.5566 | +0.1119 | win |
| 2021-2022 | 37 | 0.6333 | 0.5163 | +0.1170 | win |
| 2022-2023 | 25 | 0.6190 | 0.5946 | +0.0243 | win |
| Pooled | 91 | 0.6413 | 0.5496 | +0.0917 | 3 wins, 0 losses |

PASS under the rule in ADR-161: the pooled composite beats plain SNOWPACK on the same cases, and the agent loses on no
season. This is the largest reduced fixed-winter margin of any run so far (the seed-3 and seed-4 reduced checks were
+0.075 and +0.083). The check tests the cheaper procedure (5 rounds of 6), so it is a weaker test of the training run.
Queued next, by the cloud as the step seeds 0 to 3 already took: the full-strength check on the same three winters.
The site is unchanged. Random-winter checks for this run are not queued yet.

## Fifth seed of the 10x10 facet-hours run (2026-11-30)

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-s5-2026-11-30`, queued by the cloud
as a fifth seed within the documented family (ADR-161), with the settings of seed 4: `snowagent lab train --initial
process-facet-hours --rounds 10 --population 10 --seed 5`. It ran from 03:41 to 04:26 UTC on 1 December (about 45 min).
The leaderboard rose slowly: 0.6366 in round 1, 0.6364 at round 6, and 0.6377 in round 9, which stayed the best in round 10.
The winner is `r09-x01-process` (training composite 0.6377), between seed 3 (0.6338) and seed 4 (0.6430) on training
composite. Its locked-winter score is not yet measured. Its reduced fixed-winter promotion check is queued (5 rounds of
6, the same 3 winters). The monitor season in the training log is training data, as in every run, so it is not evidence
of generalisation. The site is unchanged.

## Sixth seed of the 10x10 facet-hours run (2026-12-01)

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-s6-2026-12-01`, queued by the cloud as a sixth seed within the documented family (ADR-161), with the settings of seeds 4 and 5: `snowagent lab train --initial process-facet-hours --rounds 10 --population 10 --seed 6`. It ran from 21:45 to 22:31 UTC on 1 December (about 46 min).

The leaderboard was flat for most of the run: 0.6313 in round 1, 0.6383 from round 3 to round 8, and 0.6386 in round 9, which stayed the best in round 10. The winner is `r09-x02-process` (process-fac69245c3, training composite 0.6386). On training composite it ranks fifth of the seven 10x10 seeds (0 to 6): below seeds 4, 0, 1 and 2 (0.6430 to 0.6412), above seeds 5 and 3 (0.6377 and 0.6338). Its winner turns the kinetics, surface and wind switches off and the duration switch on, sets `col_old_facets` on, and moves the depth-hoar genes (`col_facet_hours`, `col_dh_hours`). The seeds still split on those depth-hoar and switch settings. Its locked-winter score is not yet measured, and its reduced fixed-winter check is queued when a slot is free. The monitor season in the training log is training data, as in every run, so it is not evidence of generalisation. The site is unchanged.

## Seed-5 winner: full-strength promotion check, 10 rounds of 10 on 3 fixed winters: PASS

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s5-2026-11-30-r10-k1-loso-full-3s` (approved on the dashboard as snowpack-104-p5): `snowagent lab check-loso --genome train-facet-hours-r10-p10-s5-2026-11-30/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023 --source .`. The check used the run's own 10 rounds of 10 in every fold. It started at 23:48 UTC on 1 December and finished at 01:57 UTC on 2 December (about 2 h 9 min).

The genome is round 10, rank 1 on the leaderboard (`r10-x01-process`). The training summary names `r09-x01-process` (0.6377) as the run's winner, so the two labels differ for this run. The reduced check used the same genome, so the comparison is like for like.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome |
|---|---|---|---|---|---|
| 2020-2021 | 29 | 0.6153 | 0.5566 | +0.0587 | win |
| 2021-2022 | 37 | 0.6258 | 0.5163 | +0.1096 | win |
| 2022-2023 | 25 | 0.6055 | 0.5946 | +0.0109 | win |
| Pooled | 91 | 0.6163 | 0.5496 | +0.0667 | 3 wins, 0 losses |

PASS under the rule in ADR-161. The full-strength margin (+0.067) is close to the reduced check's (+0.071), so the seed-5 result holds at the stronger procedure. The site is unchanged. Random-winter checks for this winner are not queued.

## Carver-pitfix seed-31 full check: failed at fold 2, re-queued (2026-12-01)

The full-strength check of the seed-31 winner (`check-loso-train-carver-pitfix-s31-r11-full-3s`, 08:07 to 11:49 UTC on 1 December) stopped at fold 2 with a genome validation error about `snow_mult_park.area`. The Mac's checkout was updated while that job was running, so the running code and the config disagreed. The winner's genome (`e9b4a6b4…`) validates against current `main` (`config/lab.yaml`, ADR-172), so no code or schema change was needed. The check is re-queued under a new check id, with the same three fixed winters and the same settings as the first attempt. Results will be recorded here when it finishes.

## Seed-4 winner: full-strength promotion check, 10 rounds of 10 on 3 fixed winters: PASS — 2026-12-02

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s4-2026-11-29-r10-k1-loso-full-3s`, queued by the cloud after the seed-4 reduced check passed, as for seeds 0 to 5: `snowagent lab check-loso --genome train-facet-hours-r10-p10-s4-2026-11-29/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023 --source .`. The check used the run's own 10 rounds of 10 in every fold. It ran from 15:53 to 18:04 UTC on 2 December (about 2 h 11 min).

The genome is round 10, rank 1 on the leaderboard (`r10-m05-process`, the seed-4 winner with training composite 0.6430).

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome |
|---|---|---|---|---|---|
| 2020-2021 | 29 | 0.6228 | 0.5566 | +0.0662 | win |
| 2021-2022 | 37 | 0.6377 | 0.5163 | +0.1214 | win |
| 2022-2023 | 25 | 0.6223 | 0.5946 | +0.0277 | win |
| Pooled | 91 | 0.6266 | 0.5496 | +0.0770 | 3 wins, 0 losses |

PASS under the rule in ADR-161. The full-strength margin (+0.077) is a little below the reduced check's (+0.083) and still wins all three held-out winters. The site is unchanged.

## Seventh seed of the 10x10 facet-hours run (2026-12-02)

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-s7-2026-12-02`, queued by the cloud with the settings of seeds 4 to 6 (ADR-161): `snowagent lab train --initial process-facet-hours --rounds 10 --population 10 --seed 7`. It ran from 18:07 to 18:52 UTC on 2 December (about 45 min).

The leaderboard rose from 0.6261 in round 1 to 0.6351 by round 6, and 0.6373 in round 10. The summary winner is `r10-x01-process` (process-55794a8309, training composite 0.6373). On training composite it ranks seventh of the eight 10x10 seeds (0 to 7): above seed 3 (0.6338) and below the rest (0.6430 to 0.6386). The round-10 leaderboard's top overall entry is `r10-m05-process` (0.6397), so the two labels differ for this run, as they did for seed 5. The check uses the summary winner, `train-facet-hours-r10-p10-s7-2026-12-02/10/1`. The monitor season in the training log is training data, as in every run, so it is not evidence of generalisation. Its locked-winter score is not yet measured.

Queued next, by the cloud:
- The reduced fixed-winter promotion check of the seed-7 winner (`check-loso-train-facet-hours-r10-p10-s7-2026-12-02-reduced-3s`, 5 rounds of 6 on the same three winters, about 1 h).
- An eighth seed with the same settings (`train-facet-hours-r10-p10-s8-2026-12-02`, about 45 min), to see whether the depth-hoar and wind/kinetics splits settle.

The site is unchanged. Random-winter checks for this run are not queued.

### Results since (2026-12-03)

- Reduced fixed-winter promotion check of the seed-7 winner (`check-loso-train-facet-hours-r10-p10-s7-2026-12-02-reduced-3s`, 5 rounds of 6, same three winters, about 44 min of job time, finished 05:13 UTC on 3 December). Pooled 0.6242 vs SNOWPACK 0.5496 on 91 held-out cases, **+0.075**, 3 wins and 0 losses (2020-21 +0.072, 2021-22 +0.111, 2022-23 +0.027). **PASS** under ADR-161.
- Full-strength check of the seed-6 winner (`r09-x02-process`, `check-loso-train-facet-hours-r10-p10-s6-2026-12-01-full-3s`, 10 rounds of 10, same three winters, about 2 h 12 min, finished 04:28 UTC on 3 December). This is the check approved as snowpack-104-p8. Pooled 0.6354 vs SNOWPACK 0.5496 on 91 held-out cases, **+0.086**, 3 wins and 0 losses (2020-21 +0.083, 2021-22 +0.129, 2022-23 +0.028). **PASS** under ADR-161. Its reduced check (+0.077) passed earlier.
- The seed-7 winner's full-strength check has not been queued; it would need the owner's approval.

Queued on the Mac, by the cloud: the eighth seed of the 10x10 facet-hours run (`train-facet-hours-r10-p10-s8-2026-12-03`, same settings, about 45 min), and a reduced random-winter check of the seed-6 winner with draw seed 9021 (`check-loso-train-facet-hours-r10-p10-s6-2026-12-01-draw9021-3w`, ADR-166, about 1 h). The seed-8 entry from 2 December was cancelled to keep two heavy jobs and is re-queued under the new id.

The site is unchanged.

## Eighth seed of the 10x10 facet-hours run, and a random-winter check of the seed-6 winner (2026-12-03)

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-s8-2026-12-03`, with the settings of seeds 4 to 7 (ADR-161): `snowagent lab train --initial process-facet-hours --rounds 10 --population 10 --seed 8`. The run's log says its rounds took 2405 s (about 40 min), and it finished at 12:16 UTC on 3 December. The Mac runner's record shows the job ending at 13:16 UTC, an hour later; the cause of that gap is not known, and the run's log and status both say 12:16.

The summary winner is `r10-x01-process` (process-881a4531a4, training composite 0.6382). That is the same label as seed 7's winner (process-55794a8309, 0.6373), but a different genome. Seeds 4 to 8 now sit in a band of 0.6373 to 0.6430 (seed 4 highest). The seed series is there to show whether the splits settle, and this run's winner sits in that band without settling the genes. The monitor season in the training log is training data, as in every run, so it is not evidence of generalisation.

Random-winter promotion check of the seed-6 winner (`check-loso-train-facet-hours-r10-p10-s6-2026-12-01-draw9021-3w`, ADR-166): reduced configuration (5 rounds of 6), the three winters drawn at random by draw 9021 (1998-99, 2001-02 and 2012-13, 3 of a pool of 25). It ran from 08:36 to 09:23 UTC on 3 December, about 47 min of job time.

| Held-out winter | Cases | Evolved | SNOWPACK | Diff | Outcome |
| --- | --- | --- | --- | --- | --- |
| 1998-1999 | 28 | 0.6430 | 0.6068 | +0.0362 | win |
| 2001-2002 | 34 | 0.6475 | 0.6058 | +0.0418 | win |
| 2012-2013 | 38 | 0.6174 | 0.5759 | +0.0415 | win |
| Pooled | 100 | 0.6343 | 0.5946 | +0.0397 | 3 wins, 0 losses |

**PASS** under ADR-161 and ADR-166. The margin (+0.040) is smaller than the fixed-winter reduced check's (+0.077), but these are different winters, so the two are not directly comparable. The draw did not include any locked winter (2023-25 are never in the pool). The fold winners were `r05-x01-process` for each winter.

Queued next, by the cloud: a reduced random-winter check of the seed-8 winner with draw seed 3519 (`check-loso-train-facet-hours-r10-p10-s8-2026-12-03-draw3519-3w`, about 1 h). A full-strength check of the seed-7 or seed-8 winner, and a ninth seed, would need the owner's approval.

The site is unchanged.

## Random-winter check of the seed-8 winner (draw 3519, 2026-12-03)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s8-2026-12-03-draw3519-3w` (ADR-166): reduced configuration (`--random-winters 3 --draw-seed 3519 --rounds 5 --population 6`, `--genome train-facet-hours-r10-p10-s8-2026-12-03/10/1`). Draw 3519 held out 2001-02, 2012-13 and 2015-16 (3 of a pool of 25). It ran from 15:54 to 17:18 UTC, about 1 h 24 min.

| Held-out winter | Cases | Evolved | SNOWPACK | Diff | Outcome |
| --- | --- | --- | --- | --- | --- |
| 2001-2002 | 34 | 0.6454 | 0.6058 | +0.0396 | win |
| 2012-2013 | 38 | 0.6126 | 0.5759 | +0.0367 | win |
| 2015-2016 | 43 | 0.6448 | 0.5522 | +0.0926 | win |
| Pooled | 115 | 0.6343 | 0.5756 | +0.0587 | 3 wins, 0 losses |

**PASS** under ADR-161 and ADR-166. The locked test winters (2023-24, 2024-25, 2025-26) were never in the pool. The margin is the largest of the three random draws for seed 6 and seed 8 so far, but the winters differ between draws, so the figures are not directly comparable.

## Reduced promotion check of the seed-8 winner, 3 fixed winters: PASS (2026-12-04)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s8-2026-12-03-reduced-3s`, queued by the cloud after the seed-8 training run, as for seeds 4 to 7: `snowagent lab check-loso --genome train-facet-hours-r10-p10-s8-2026-12-03/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023 --rounds 5 --population 6 --source .`. It ran from 23:52 UTC on 3 December to 01:10 UTC on 4 December (about 1 h 18 min).

The genome is the seed-8 summary winner (`r10-x01-process`, training composite 0.6382).

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome |
| --- | --- | --- | --- | --- | --- |
| 2020-2021 | 29 | 0.6325 | 0.5566 | +0.0759 | win |
| 2021-2022 | 37 | 0.6443 | 0.5163 | +0.1280 | win |
| 2022-2023 | 25 | 0.6279 | 0.5946 | +0.0333 | win |
| Pooled | 91 | 0.6348 | 0.5496 | +0.0852 | 3 wins, 0 losses |

**PASS** under the rule in ADR-161. This is the reduced configuration (5 rounds of 6), so it tests the cheaper procedure, not the 10x10 training run itself. The margin (+0.085) is the largest reduced margin of seeds 4 to 8 so far (seed 4 +0.083, seed 6 +0.077, seed 7 +0.075, seed 5 +0.071). The site is unchanged.

## Full-strength promotion check of the seed-10 winner: PASS (2026-12-06)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s10-2026-12-05-full-3s`. The cloud queued it as the documented next step after the seed-10 reduced check, under the same rule as seeds 4 to 9. The command is `snowagent lab check-loso --genome train-facet-hours-r10-p10-s10-2026-12-05/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023 --source .`, with the full settings of 10 rounds of 10. The runner recorded it from 07:50 UTC to 09:41 UTC on 6 December (about 1 h 51 min).

The genome is the seed-10 summary winner (`r10-m03-process`, training composite 0.6406). The three fixed winters are the same as the seed 4 to 9 checks. The locked test winters were not in the pool.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 2020-2021 | 29 | 0.6410 | 0.5566 | +0.0844 | win | `r09-x02-process` |
| 2021-2022 | 37 | 0.6388 | 0.5163 | +0.1225 | win | `r10-x01-process` |
| 2022-2023 | 25 | 0.6229 | 0.5946 | +0.0283 | win | `r10-x01-process` |
| Pooled | 91 | 0.6347 | 0.5496 | +0.0851 | 3 wins, 0 losses | |

**PASS** under the rule in ADR-161 (pooled held-out composite beats SNOWPACK, and the evolved agent loses on at most floor(n/2) = 1 of 3 seasons). The margin (+0.085) is in line with seeds 7 to 9 (+0.083, +0.084, +0.089). The site is unchanged. Research and decision support only, not an avalanche forecast.

## Reduced promotion check of the seed-10 winner: PASS (2026-12-06)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s10-2026-12-05-reduced-3s`, on the same three fixed winters with 5 rounds of 6. The runner recorded it from 09:44 UTC to 10:11 UTC on 6 December (about 27 min). It is the reduced configuration, so it tests the cheaper procedure, not the 10x10 training run itself.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 2020-2021 | 29 | 0.6471 | 0.5566 | +0.0904 | win | `r04-m02-process` |
| 2021-2022 | 37 | 0.6252 | 0.5163 | +0.1089 | win | `r04-m02-process` |
| 2022-2023 | 25 | 0.6215 | 0.5946 | +0.0269 | win | `r04-m03-process` |
| Pooled | 91 | 0.6288 | 0.5496 | +0.0792 | 3 wins, 0 losses | |

**PASS** (+0.079, 3 wins of 3). Seed 10 now has its reduced check (+0.079) and full-strength check (+0.085). The margins over SNOWPACK are in the same range as seeds 7 to 9, and the training composite (0.6406) is the one to compare with seeds 0 to 9 in the table above. Whether a seed 11 is worth Mac time is open: it is on the dashboard for the owner's decision, and nothing further is queued. The site is unchanged.
## Reduced random-winter check of the seed-5 winner, draw 8842: PASS (2026-12-04)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s5-2026-11-30-draw8842-3w`, under ADR-166: `snowagent lab check-loso --genome train-facet-hours-r10-p10-s5-2026-11-30/10/1 --random-winters 3 --draw-seed 8842 --rounds 5 --population 6 --source .`. It ran from 13:21 UTC to 14:54 UTC on 4 December (about 1 h 33 min).

The genome is the seed-5 summary winner (`r05-m01-process` in the held-out folds). The draw picked 3 of 25 winters: 2001-2002, 2009-2010 and 2013-2014. Draw seed 8842 was not used before. The locked test winters (2023-24, 2024-25, 2025-26) were not in the pool.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome |
| --- | --- | --- | --- | --- | --- |
| 2001-2002 | 34 | 0.6428 | 0.6058 | +0.0371 | win |
| 2009-2010 | 40 | 0.6302 | 0.5664 | +0.0639 | win |
| 2013-2014 | 36 | 0.6424 | 0.5967 | +0.0458 | win |
| Pooled | 110 | 0.6383 | 0.5847 | +0.0536 | 3 wins, 0 losses |

**PASS** under the rule in ADR-161. This is the reduced configuration (5 rounds of 6), so it tests the cheaper procedure, not the 10x10 training run itself. Seed 5 now has its fixed-winter reduced and full checks and this random-winter check.

## Reduced random-winter check of the seed-7 winner, draw 6063: PASS (2026-12-04)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s7-2026-12-02-draw6063-3w`, under ADR-166: `snowagent lab check-loso --genome train-facet-hours-r10-p10-s7-2026-12-02/10/1 --random-winters 3 --draw-seed 6063 --rounds 5 --population 6 --source .`. It ran from 14:55 UTC to 16:24 UTC on 4 December (about 1 h 29 min).

The genome is the seed-7 summary winner (`r10-x01-process`, training composite 0.6373). The draw picked 3 of 25 winters: 2012-2013, 2016-2017 and 2020-2021. Draw seed 6063 was not used before. The locked test winters (2023-24, 2024-25, 2025-26) were not in the pool.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome |
| --- | --- | --- | --- | --- | --- |
| 2012-2013 | 38 | 0.6072 | 0.5759 | +0.0313 | win |
| 2016-2017 | 33 | 0.6429 | 0.5383 | +0.1046 | win |
| 2020-2021 | 29 | 0.6283 | 0.5566 | +0.0717 | win |
| Pooled | 100 | 0.6307 | 0.5587 | +0.0720 | 3 wins, 0 losses |

**PASS** under the rule in ADR-161. This is the reduced configuration (5 rounds of 6), so it tests the cheaper procedure, not the 10x10 training run itself. Seed 7 now has its fixed-winter reduced check (+0.075, PASS) and this random-winter check. Its full-strength check is still waiting on the owner's answer (`snowpack-104-p6`). The site is unchanged.

## Full-strength promotion check of the seed-8 winner: PASS (2026-12-04)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s8-2026-12-03-full-3s` (approved as `snowpack-104-p9`), under ADR-161: `snowagent lab check-loso --genome train-facet-hours-r10-p10-s8-2026-12-03/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023 --source .`, with the full settings of 10 rounds of 10. It ran from 19:23 UTC to 23:30 UTC on 4 December (about 4 h 6 min).

The genome is the seed-8 summary winner (`r10-x01-process`, training composite 0.6382). The three fixed winters are the same as the seed 4 to 7 full checks. The locked test winters (2023-24, 2024-25, 2025-26) were not in the pool.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 2020-2021 | 29 | 0.6300 | 0.5566 | +0.0733 | win | `r08-x01-process` |
| 2021-2022 | 37 | 0.6365 | 0.5163 | +0.1202 | win | `r07-x02-process` |
| 2022-2023 | 25 | 0.6364 | 0.5946 | +0.0417 | win | `r07-x02-process` |
| Pooled | 91 | 0.6336 | 0.5496 | +0.0840 | 3 wins, 0 losses | |

**PASS** under the rule in ADR-161 (pooled held-out composite beats SNOWPACK, and the evolved agent loses on at most floor(n/2) = 1 of 3 seasons). The pooled gain is close to the reduced check's +0.085, so the cheaper procedure did not overstate the result. Seed 8 now has its fixed-winter reduced check (+0.085), this full-strength check (+0.084) and its draw-3519 random-winter check (+0.059).

The site is unchanged. Research and decision support only, not an avalanche forecast.

## Full-strength promotion check of the seed-7 winner: PASS (2026-12-05)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s7-2026-12-02-full-3s` (approved as `snowpack-104-p10`), under ADR-161: `snowagent lab check-loso --genome train-facet-hours-r10-p10-s7-2026-12-02/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023 --source .`, with the full settings of 10 rounds of 10. The runner recorded it from 10:38 UTC to 13:34 UTC on 5 December (about 3 h).

The genome is the seed-7 summary winner (`r10-x01-process`, training composite 0.6373). The three fixed winters are the same as the seed 4 to 8 full checks. The locked test winters (2023-24, 2024-25, 2025-26) were not in the pool.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 2020-2021 | 29 | 0.6416 | 0.5566 | +0.0849 | win | `r10-x01-process` |
| 2021-2022 | 37 | 0.6340 | 0.5163 | +0.1178 | win | `r10-x01-process` |
| 2022-2023 | 25 | 0.6236 | 0.5946 | +0.0289 | win | `r10-x01-process` |
| Pooled | 91 | 0.6325 | 0.5496 | +0.0829 | 3 wins, 0 losses | |

**PASS** under the rule in ADR-161 (pooled held-out composite beats SNOWPACK, and the evolved agent loses on at most floor(n/2) = 1 of 3 seasons). Seed 7 now has its fixed-winter reduced check (+0.075), this full-strength check (+0.083) and its draw-6063 random-winter check (+0.072). The site is unchanged. Research and decision support only, not an avalanche forecast.

## Ninth seed of the 10x10 facet-hours run (2026-12-05)

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-s9-2026-12-05`, with the settings of seeds 4 to 8 (ADR-161): `snowagent lab train --initial process-facet-hours --rounds 10 --population 10 --seed 9`. The runner recorded it from 07:54 UTC to 09:32 UTC on 5 December (about 1 h 38 min; the run's log says it finished at 09:28).

The summary winner is `r07-x01-process` (process-c614ebda05, training composite 0.6313). That is below seed 3 (0.6338) and below the 0.6373 to 0.6430 band of seeds 4 to 8, so the new seed does not sit where the earlier seeds did. ADR-161 asked whether the splits settle; this seed points to them not having settled yet. The monitor season and locked-test lines in the training log are training data, not evidence of generalisation.

## Reduced promotion check of the seed-9 winner: PASS (2026-12-05)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s9-2026-12-05-reduced-3s`, queued by the cloud after the seed-9 training run: `snowagent lab check-loso --genome train-facet-hours-r10-p10-s9-2026-12-05/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023 --rounds 5 --population 6 --source .`. The runner recorded it from 13:34 UTC to 14:20 UTC on 5 December (about 46 min).

The genome is the seed-9 summary winner (`r07-x01-process`, training composite 0.6313).

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 2020-2021 | 29 | 0.6405 | 0.5566 | +0.0838 | win | `r05-x01-process` |
| 2021-2022 | 37 | 0.6266 | 0.5163 | +0.1103 | win | `r05-x01-process` |
| 2022-2023 | 25 | 0.6297 | 0.5946 | +0.0351 | win | `r05-x01-process` |
| Pooled | 91 | 0.6291 | 0.5496 | +0.0795 | 3 wins, 0 losses | |

**PASS** under the rule in ADR-161. This is the reduced configuration (5 rounds of 6), so it tests the cheaper procedure, not the 10x10 training run itself. The margin is close to the seed 8 reduced check (+0.085) and the seed 7 one (+0.075), even though the seed 9 winner sits lower on training composite. The site is unchanged.

Queued next, by the cloud: the full-strength check of the seed-9 winner (`check-loso-train-facet-hours-r10-p10-s9-2026-12-05-full-3s`, 10 rounds of 10, about 2 h) and a reduced random-winter check with draw seed 1357 (`check-loso-train-facet-hours-r10-p10-s9-2026-12-05-draw1357-3w`, ADR-166, about 1 h). Draw seed 1357 was not used before.

## Full-strength promotion check of the seed-9 winner: PASS (2026-12-05)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s9-2026-12-05-full-3s`. The cloud queued it as the documented next step after the seed-9 reduced check, under the same rule as seeds 4 to 8, so it had no separate approval. The command is `snowagent lab check-loso --genome train-facet-hours-r10-p10-s9-2026-12-05/10/1 --engine auto --season 2020-2021 --season 2021-2022 --season 2022-2023 --source .`, with the full settings of 10 rounds of 10. The runner recorded it from 15:53 UTC to 17:40 UTC on 5 December (about 1 h 47 min).

The genome is the seed-9 summary winner (`r07-x01-process`, training composite 0.6313). The three fixed winters are the same as the seed 4 to 8 full checks. The locked test winters (2023-24, 2024-25, 2025-26) were not in the pool.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 2020-2021 | 29 | 0.6458 | 0.5566 | +0.0892 | win | `r08-x02-process` |
| 2021-2022 | 37 | 0.6438 | 0.5163 | +0.1275 | win | `r08-m03-process` |
| 2022-2023 | 25 | 0.6405 | 0.5946 | +0.0459 | win | `r10-x01-process` |
| Pooled | 91 | 0.6385 | 0.5496 | +0.0889 | 3 wins, 0 losses | |

**PASS** under the rule in ADR-161 (pooled held-out composite beats SNOWPACK, and the evolved agent loses on at most floor(n/2) = 1 of 3 seasons). The full-strength margin (+0.089) is a little above the reduced check's +0.080, in the same range as seeds 7 and 8 (+0.083 and +0.084), so the cheaper procedure again did not overstate the result. Seed 9 now has its fixed-winter reduced check (+0.080), this full-strength check (+0.089) and its draw-1357 random-winter check (+0.055). The site is unchanged. Research and decision support only, not an avalanche forecast.

## Random-winter check of the seed-9 winner (draw 1357): PASS (2026-12-05)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s9-2026-12-05-draw1357-3w`, under ADR-166: `snowagent lab check-loso --genome train-facet-hours-r10-p10-s9-2026-12-05/10/1 --engine auto --random-winters 3 --draw-seed 1357 --rounds 5 --population 6 --source .`. It is the reduced configuration (5 rounds of 6). The runner recorded it from 17:40 UTC to 18:21 UTC on 5 December (about 41 min).

The draw picked 2004-2005, 2011-2012 and 2022-2023 from the pool. The draw left out 2023-24, 2024-25 and 2025-26, so the locked test winters were not in the pool. The SNOWPACK composite is lower here than on the fixed winters because these are different seasons.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 2004-2005 | 42 | 0.6857 | 0.6338 | +0.0519 | win | `r05-x01-process` |
| 2011-2012 | 46 | 0.6580 | 0.5826 | +0.0754 | win | `r04-m01-process` |
| 2022-2023 | 25 | 0.6297 | 0.5946 | +0.0351 | win | `r05-x01-process` |
| Pooled | 113 | 0.6576 | 0.6026 | +0.0550 | 3 wins, 0 losses | |

**PASS** under the rule in ADR-161, with the same 3 wins of 3 as the fixed-winter checks. The margin is smaller than the fixed-winter margins, which is the more useful sign: the gain is not confined to the three fixed winters. This check uses one draw, so it is not a full random-winter study. The site is unchanged. Research and decision support only, not an avalanche forecast.

Queued next, by the cloud, from the documented family and the open random-winter step (ADR-166): a tenth seed of the 10x10 facet-hours run with the settings of seeds 4 to 9 (`train-facet-hours-r10-p10-s10-2026-12-05`), and a second random-winter check of the seed-9 winner with a new draw seed, 2468 (`check-loso-train-facet-hours-r10-p10-s9-2026-12-05-draw2468-3w`).

## Random-winter check of the seed-9 winner (draw 2468): PASS (2026-12-06)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-facet-hours-r10-p10-s9-2026-12-05-draw2468-3w`, under ADR-166: `snowagent lab check-loso --genome train-facet-hours-r10-p10-s9-2026-12-05/10/1 --engine auto --random-winters 3 --draw-seed 2468 --rounds 5 --population 6 --source .`. It is the reduced configuration (5 rounds of 6). The runner recorded it from 23:54 UTC on 5 December to 01:08 UTC on 6 December (about 1 h 14 min).

The draw picked 2003-2004, 2011-2012 and 2022-2023 from the pool. The locked test winters (2023-24, 2024-25, 2025-26) were not in the pool.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 2003-2004 | 36 | 0.6734 | 0.6219 | +0.0515 | win | `r05-x01-process` |
| 2011-2012 | 46 | 0.6580 | 0.5826 | +0.0754 | win | `r04-m01-process` |
| 2022-2023 | 25 | 0.6297 | 0.5946 | +0.0351 | win | `r05-x01-process` |
| Pooled | 107 | 0.6551 | 0.5999 | +0.0552 | 3 wins, 0 losses | |

**PASS** under the rule in ADR-161, with 3 wins of 3. Together with the draw-1357 check (+0.055), this is the second random-winter draw for the seed-9 winner, and both draws give a margin of about +0.055. The two draws share two held-out winters (2011-2012 and 2022-2023) and give the same fold numbers for them, which is what a fold that trains on everything except its held-out winter would produce; that reading has not been checked in the code. The site is unchanged. Research and decision support only, not an avalanche forecast.

## Seed 10 of the 10x10 facet-hours run (2026-12-06)

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-s10-2026-12-05`, with the settings of seeds 4 to 9 (10 rounds of 10). It ran from 01:08 UTC to 01:54 UTC on 6 December (about 46 min); the rounds took 2748 s. The run used 877 cases on the `all` set.

- Summary winner: `r10-m03-process`, training composite 0.6406. The seed-9 winner was 0.6313 (`r07-x01-process`). Training composites are not comparable with the held-out pooled scores in the checks above, which use different cases.
- Best per round rose from 0.6269 (round 1) to 0.6406 (round 10), with the best agent changing in rounds 3, 4, 6, 7, 9 and 10.
- Changed genes against the default: snow multipliers for bow, goat and simple terrain rose to 1.26, 1.12 and 1.23; the facet hours fell from 72 to 24; the round hours rose to about 747; the precipitation-to-pit hours fell to about 20.
- The training log carried flag lines for a widening train-versus-held-out gap in rounds 5 and 6. The monitor season is also training data, so these are warnings only; the evidence that an evolved agent generalises comes from `snowagent lab check-loso`.

Queued next, by the cloud, as the documented promotion steps for this winner: the reduced check (`check-loso-train-facet-hours-r10-p10-s10-2026-12-05-reduced-3s`, about 1 h) and the full-strength check (`check-loso-train-facet-hours-r10-p10-s10-2026-12-05-full-3s`, about 2 h). Neither has run; no pass or fail is claimed here. The site is unchanged.

## Random-winter checks of the seed-10 winner (draws 5731 and 8610): both PASS (2026-12-07)

Run on the owner's Mac through the Mac queue (ADR-148), entries `check-loso-train-facet-hours-r10-p10-s10-2026-12-05-draw5731-3w` and `...-draw8610-3w`, under ADR-166: `snowagent lab check-loso --genome train-facet-hours-r10-p10-s10-2026-12-05/10/1 --engine auto --random-winters 3 --draw-seed <S> --rounds 5 --population 6 --source .`. Both are the reduced configuration (5 rounds of 6). Draw 5731 ran from 23:53 UTC on 6 December to 00:46 UTC on 7 December (about 53 min); draw 8610 ran from 00:50 to 01:30 UTC on 7 December (about 40 min). Both draw seeds were new, so no winter had been held out before by these draws.

**Draw 5731** (pool winters held out: 1999-2000, 2004-2005, 2005-2006)

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 1999-2000 | 38 | 0.6169 | 0.5915 | +0.0254 | win | `r04-m02-process` |
| 2004-2005 | 42 | 0.6882 | 0.6338 | +0.0543 | win | `r04-m02-process` |
| 2005-2006 | 34 | 0.6613 | 0.6245 | +0.0367 | win | `r04-m02-process` |
| Pooled | 114 | 0.6524 | 0.6148 | +0.0376 | 3 wins, 0 losses | |

**Draw 8610** (pool winters held out: 1997-1998, 2006-2007, 2016-2017)

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 1997-1998 | 19 | 0.6884 | 0.5829 | +0.1055 | win | `r04-m02-process` |
| 2006-2007 | 44 | 0.6333 | 0.5699 | +0.0634 | win | `r04-m02-process` |
| 2016-2017 | 33 | 0.6634 | 0.5383 | +0.1251 | win | `r04-m02-process` |
| Pooled | 96 | 0.6533 | 0.5608 | +0.0925 | 3 wins, 0 losses | |

**PASS** under the rule in ADR-161 for both draws, 3 wins of 3 each. Across the seed-10 checks so far, the fixed-winter reduced check was +0.079 and the full-strength check +0.085, and the two draws add +0.038 and +0.093. The 1997-1998 fold has only 19 cases, so its margin is the least certain. The fold winner is the same agent in all six held-out seasons. The site is unchanged. Research and decision support only, not an avalanche forecast.

Queued next, by the cloud, under the random-winter step (ADR-166): a third reduced check of this winner with draw seed 4417 (`check-loso-train-facet-hours-r10-p10-s10-2026-12-05-draw4417-3w`), and a second draw for the seed-6 winner with draw seed 2903 (`check-loso-train-facet-hours-r10-p10-s6-2026-12-01-draw2903-3w`). The question of an 11th seed is with the owner and nothing is queued for it.

## Random-winter checks of the seed-10 and seed-6 winners (2026-12-07): draws 4417 and 2903

**PASS** for both under the rule in ADR-161 (pooled held-out composite beats SNOWPACK, and the evolved agent loses on at most floor(n/2) = 1 of 3 seasons), with 3 wins of 3 in each draw.

- Seed-10 winner, draw 4417 (1998-99, 2016-17, 2020-21): pooled 0.6395 vs SNOWPACK 0.5626 on 90 held-out cases, +0.077.
- Seed-6 winner, draw 2903 (1997-98, 2005-06, 2010-11): pooled 0.6490 vs SNOWPACK 0.5992 on 91 held-out cases, +0.050.

Seed 10 now has three random-winter draws (5731 +0.038, 8610 +0.093, 4417 +0.077), all PASS, next to its fixed-winter checks (+0.079 reduced, +0.085 full). Seed 6 has two (9021 and 2903), next to its fixed-winter checks. Both checks use the reduced configuration (5 rounds of 6), so they test the cheaper procedure, not the 10x10 training run itself. The site is unchanged. Research and decision support only, not an avalanche forecast.

Run on the owner's Mac through the Mac queue (ADR-148), entries `check-loso-train-facet-hours-r10-p10-s10-2026-12-05-draw4417-3w` and `check-loso-train-facet-hours-r10-p10-s6-2026-12-01-draw2903-3w`, under ADR-166: `snowagent lab check-loso --genome <winner> --engine auto --random-winters 3 --draw-seed <S> --rounds 5 --population 6 --source .`. Draw 4417 ran from 07:52 to 08:28 UTC on 7 December (about 36 min); draw 2903 ran from 08:28 to 09:07 UTC on 7 December (about 39 min). Both draw seeds were new.

Queued next, by the cloud, under the random-winter step (ADR-166): a second reduced draw for the seed-8 winner (draw seed 6218, `check-loso-train-facet-hours-r10-p10-s8-2026-12-03-draw6218-3w`; its first draw 3519 passed +0.059) and for the seed-7 winner (draw seed 3307, `check-loso-train-facet-hours-r10-p10-s7-2026-12-02-draw3307-3w`; its first draw 6063 passed +0.072). The question of an 11th seed is with the owner and nothing is queued for it.

## Seed 11 of the 10x10 facet-hours run, and two earlier draws (2026-12-08)

Run on the owner's Mac through the Mac queue (ADR-148), entry `train-facet-hours-r10-p10-s11-2026-12-08`, approved on the dashboard, with the settings of seeds 4 to 10 (10 rounds of 10). It ran from 03:04 to 03:44 UTC on 8 December (about 40 min; the rounds took 2356 s) on the `all` set of 877 cases. It stopped at round 9 of 10 under the early-stop rule (no locked-winter gain above 0.001 in 8 rounds; best locked 0.6211).

- Summary winner: `r05-x02-process`, training composite 0.6343. Seed 10 was 0.6406 and seed 9 was 0.6313. Training composites are not comparable with the held-out pooled scores below.
- Best per round rose from 0.6294 (round 1) to 0.6343 (round 4), then held.

Promotion checks of the seed-11 winner (`r05-x02-process`):

- Reduced fixed-winter check (`check-loso-train-facet-hours-r10-p10-s11-2026-12-08-reduced-3s`, 5 rounds of 6, winters 2020-21 to 2022-23): **PASS**, +0.081 (pooled 0.6305 against SNOWPACK 0.5496, 91 cases; 3 wins of 3). Per winter: +0.092, +0.096, +0.033.
- Queued next, by the cloud, under the same rule as seeds 4 to 10: the full-strength check (`check-loso-train-facet-hours-r10-p10-s11-2026-12-08-full-3s`, 10 rounds of 10, about 2 h) and a reduced random-winter check with draw seed 2736 (`check-loso-train-facet-hours-r10-p10-s11-2026-12-08-draw2736-3w`, ADR-166, about 1 h). Neither has run; no pass or fail is claimed for them here.

Two random-winter checks that finished on 8 December, on the winners of seeds 2 and 1. Both are reduced (5 rounds of 6) and both PASS:

- Seed-2 winner (`train-facet-hours-r10-p10-s2-2026-11-27`), draw seed 6548 (`check-loso-train-facet-hours-r10-p10-s2-2026-11-27-draw6548-3w`): **PASS**, +0.035 (pooled 0.5756 against SNOWPACK 0.5403, 62 cases; 3 wins of 3). Per winter: 1997-98 +0.077, 1998-99 +0.014, 2014-15 +0.037.
- Seed-1 winner (`train-facet-hours-r10-p10-s1-2026-11-27`), draw seed 9317 (`check-loso-train-facet-hours-r10-p10-s1-2026-11-27-draw9317-3w-b`, re-queued under the `-b` id): **PASS**, +0.036 (pooled 0.6120 against SNOWPACK 0.5765, 91 cases; 3 wins of 3). Per winter: 2001-02 +0.038, 2004-05 +0.061, 2014-15 +0.058.

The site is unchanged. Research and decision support only, not an avalanche forecast.
## Random-winter checks of the seed-7 and seed-8 winners (2026-12-07): draws 3307 and 6218

**PASS** for both under the rule in ADR-161 (pooled held-out composite beats SNOWPACK, and the evolved agent loses on at most floor(n/2) = 1 of 3 seasons), with 3 wins of 3 in each draw.

- Seed-7 winner, draw 3307 (2001-02, 2007-08, 2019-20): pooled 0.6422 vs SNOWPACK 0.5835 on 119 held-out cases, +0.059.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 2001-2002 | 34 | 0.6391 | 0.6058 | +0.0334 | win | `r05-x01-process` |
| 2007-2008 | 40 | 0.6567 | 0.6436 | +0.0131 | win | `r05-x01-process` |
| 2019-2020 | 45 | 0.6357 | 0.5255 | +0.1102 | win | `r03-m01-process` |

- Seed-8 winner, draw 6218 (2009-10, 2017-18, 2022-23): pooled 0.6245 vs SNOWPACK 0.5787 on 98 held-out cases, +0.046.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 2009-2010 | 40 | 0.6341 | 0.5664 | +0.0677 | win | `r05-x01-process` |
| 2017-2018 | 33 | 0.6123 | 0.5861 | +0.0262 | win | `r04-x01-process` |
| 2022-2023 | 25 | 0.6279 | 0.5946 | +0.0332 | win | `start-m02-process` |

Across the random draws so far, seed 7 now has two (6063 +0.072, 3307 +0.059) and seed 8 has two (3519 +0.059, 6218 +0.046), each next to its fixed-winter checks. The margins are smaller than seed 10's, and every draw is a reduced check (5 rounds of 6), so these results test the cheaper procedure, not the 10x10 training run itself. The site is unchanged. Research and decision support only, not an avalanche forecast.

Run on the owner's Mac through the Mac queue (ADR-148), entries `check-loso-train-facet-hours-r10-p10-s7-2026-12-02-draw3307-3w` (15:53 to 16:34 UTC on 7 December, about 41 min) and `check-loso-train-facet-hours-r10-p10-s8-2026-12-03-draw6218-3w` (16:34 to 17:15 UTC, about 41 min), under ADR-166: `snowagent lab check-loso --genome <winner> --engine auto --random-winters 3 --draw-seed <S> --rounds 5 --population 6 --source .`. Both draw seeds were new.

Queued next, by the cloud, under the random-winter step (ADR-166): a second reduced draw for the seed-4 winner (draw seed 5150) and for the seed-5 winner (draw seed 7703). Both seeds have one draw so far and passed their full promotion checks. The question of an 11th seed is with the owner and nothing is queued for it.

## Random-winter checks of the seed-4 and seed-5 winners (2026-12-08): draws 5150 and 7703

**PASS** for both under the rule in ADR-161 (pooled held-out composite beats SNOWPACK, and the evolved agent loses on at most floor(n/2) = 1 of 3 seasons), with 3 wins of 3 in each draw.

- Seed-4 winner (`train-facet-hours-r10-p10-s4-2026-11-29/10/1`), draw 5150 (1998-99, 2007-08, 2015-16): pooled 0.6381 vs SNOWPACK 0.5944 on 111 held-out cases, +0.044.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 1998-1999 | 28 | 0.6255 | 0.6068 | +0.0187 | win | `r03-m01-process` |
| 2007-2008 | 40 | 0.6496 | 0.6436 | +0.0060 | win | `r04-x01-process` |
| 2015-2016 | 43 | 0.6413 | 0.5522 | +0.0891 | win | `r04-x01-process` |

- Seed-5 winner (`train-facet-hours-r10-p10-s5-2026-11-30/10/1`), draw 7703 (1997-98, 2003-04, 2008-09): pooled 0.6525 vs SNOWPACK 0.6077 on 95 held-out cases, +0.045.

| Held-out season | Cases | Evolved | SNOWPACK | Difference | Outcome | Fold winner |
| --- | --- | --- | --- | --- | --- | --- |
| 1997-1998 | 19 | 0.6551 | 0.5829 | +0.0722 | win | `r05-m01-process` |
| 2003-2004 | 36 | 0.6804 | 0.6219 | +0.0585 | win | `r05-m01-process` |
| 2008-2009 | 40 | 0.6227 | 0.6006 | +0.0222 | win | `r05-m01-process` |

These are the second random-winter draw for each seed. Both are reduced checks (5 rounds of 6), so they test the cheaper procedure, not the 10x10 training run itself. The site is unchanged. Research and decision support only, not an avalanche forecast.

Run on the owner's Mac through the Mac queue (ADR-148), entries `check-loso-train-facet-hours-r10-p10-s4-2026-11-29-draw5150-3w` (23:52 UTC on 7 December to 00:55 UTC on 8 December, about 63 min) and `check-loso-train-facet-hours-r10-p10-s5-2026-11-30-draw7703-3w` (00:55 to 01:36 UTC on 8 December, about 41 min), under ADR-166: `snowagent lab check-loso --genome <winner> --engine auto --random-winters 3 --draw-seed <S> --rounds 5 --population 6 --source .`. Both draw seeds were new.

The question of an 11th seed is with the owner and nothing is queued for it.

## All-rules retrain, seeds 91 to 93, and reduced checks of seeds 91 and 92 (2026-12-09)

Three 10x10 runs of the all-December-rules configuration (20 free settings, pits hidden, `process_settle` family), each 10 rounds. Training composites are for these runs only and are not comparable with the facet-hours seeds above.

| Seed | Winner | Training composite | Monitor-season gap | Run time |
| --- | --- | --- | --- | --- |
| 91 | `r08-m02-process_settle` | 0.6429 | -0.074 | about 3 h 04 min |
| 92 | `r10-x02-process_settle` | 0.6427 | -0.063 | about 3 h 33 min |
| 93 | `r08-x01-process_settle` | 0.6407 | -0.073 | about 3 h 15 min |

The three winners agree within 0.002 and sit at or just above the seed-10 facet-hours winner (0.6406), so no seed is clearly ahead. Seed 92 logged two round flags (rounds 5 and 6), not yet investigated.

**Reduced promotion checks** (`check-loso`, 3 fixed winters, 5 rounds of 6, as for seeds 4 to 11):

- Seed 91 winner, `check-loso-train-allrules-main-s91-2026-12-08-reduced-3s`: **PASS**. Pooled 0.6591 against SNOWPACK 0.4334 on 50 held-out cases, +0.226; 3 wins of 3 (2020-21 +0.243, 2021-22 +0.218, 2022-23 +0.183). Finished 02:08 UTC on 9 December.
- Seed 92 winner, `check-loso-train-allrules-main-s92-2026-12-08-reduced-3s`: **PASS**. Pooled 0.6591 against SNOWPACK 0.4334 on 50 held-out cases, +0.226; 3 wins of 3 (+0.242, +0.217, +0.185). Finished 04:26 UTC on 9 December.

Two caveats before reading these margins as comparable with seeds 4 to 11. First, both checks have 50 held-out cases, against 91 for the seed-11 check, and SNOWPACK's pooled score is 0.43 here against 0.55 there; the all-rules training used `forecast_h72` cases only, so the check's case set should be confirmed before the margins are compared. Second, these are the reduced procedure, which tests the cheaper configuration, not the 10x10 training run itself. The seed-93 winner's reduced check is queued on the Mac. Neither result changes the site, which stays on the current main model (`config/site_main_model.json`).

**Seed 94** (wide starts, mutation strength 0.4) was stopped at round 6 of 10 on 8 December when it was cancelled. It has no winner. A fresh run with the same settings, `train-allrules-main-wide-s94-2026-12-09`, is queued after the owner's dashboard approval (snowpack-104-p13, 9 December). Seeds 95 and 96 are not yet queued.

Research and decision support only, not an avalanche forecast.

## All-rules seed 94 (wide starts), reduced check of seed 93, and seeds 95 and 96 queued (2026-12-09)

**Seed 94** is a fresh run from wider starts (`--mutation-strength 0.4`, the same settings as seeds 91 to 93 otherwise: 10 rounds of 12, 3 survivors, `forecast_h72` cases, pits hidden, 20 free settings). It ran on the Mac from 12:50 to 14:15 UTC on 9 December (`train-allrules-main-wide-s94-2026-12-09`, about 1 h 25 min, 85 min of rounds). Its winner is `r08-x01-process_settle` with a training composite of 0.6402, as the run's log names it at round 10. By composite alone, main-allrules (0.6405) was the best at rounds 1, 2, 6 and 9; at round 10, r08-x01 scored 0.5783 against main-allrules' 0.5771 on the locked 2023 to 2026 test. The seed-94 winner sits below the seed 91 to 93 winners (0.6407 to 0.6429). The monitor-season gap is -0.066, a warning signal only. The cache hit rate was 63%, with no engine runs. The events file (40 MB) was not published, as the guide allows.

**Reduced check of the seed-93 winner** (`check-loso-train-allrules-main-s93-2026-12-08-reduced-3s`, the same 3 fixed winters and 5 rounds of 6 as the seed 91 and 92 checks): **PASS**. Pooled 0.6501 against SNOWPACK 0.4334 on 50 held-out cases, +0.217; 3 wins of 3 (2020-21 +0.243, 2021-22 +0.217, 2022-23 +0.161). It finished 11:28 UTC on 9 December and was published at 12:33 UTC. The caveats above still apply: 50 held-out cases, not the 91 of the seed-11 check, and `forecast_h72` training cases only.

**Seeds 95 and 96** use the same settings as seed 94 (wide starts, mutation strength 0.4, seeds 95 and 96). The owner approved them on the dashboard (snowpack-104-p13, 9 December). Their earlier entries were cancelled on 8 December, when they went over the two-job cap. They are queued again under new ids, `train-allrules-main-wide-s95-2026-12-09` and `train-allrules-main-wide-s96-2026-12-09`, and run after the slots free up. The reduced check of the seed-94 winner is next in the queue and is not queued yet.

Research and decision support only, not an avalanche forecast.

## Wide-start seeds 94 to 96: reduced checks of seeds 95 and 96 (2026-12-11)

**Seed 95 winner, reduced fixed-winter check** (`check-loso-train-allrules-main-wide-s95-2026-12-09-reduced-3s`): PASS. Pooled 0.6597 against SNOWPACK 0.4334 on 50 held-out cases, +0.226; 3 wins of 3 (2020-21 +0.243, 2021-22 +0.218, 2022-23 +0.185). Finished 00:43 UTC on 11 December. Its training winner was `r10-x02-process_settle` (composite 0.6406).

**Seed 96 winner, reduced fixed-winter check** (`check-loso-train-allrules-main-wide-s96-2026-12-10-reduced-3s`): PASS. Pooled 0.6578 against SNOWPACK 0.4334, +0.224; 3 wins of 3 (2020-21 +0.243, 2021-22 +0.213, 2022-23 +0.185). Finished 02:55 UTC on 11 December. Its training winner was the starting genome `main-allrules` (composite 0.6405), so the wide starts gave no gain over the start.

**Reading these checks.** In the seed-95 check, the fold winner is `main-allrules`, the starting genome, in all three folds; in the seed-96 check it is `main-allrules` in two folds and `r05-x01-process_settle` in one. So these pooled figures mostly measure the start genome, not a new winner. That is why the seed-95 pooled score matches the seed-94 check (0.6597) to four decimals. The wide starts (mutation strength 0.4) did not produce a genome that beats the start: training composites for seeds 94 to 96 are 0.6402 to 0.6406, against 0.6405 for the start. Both checks use the reduced procedure, 50 held-out cases and `forecast_h72` training cases only, with the same caveats as seeds 91 to 93.

**Verdict.** No measured gain from the wide-start retrains, so the all-rules family stays at about 0.640 to 0.643 across seeds 91 to 96. Neither result changes the site, which stays on the current main model (`config/site_main_model.json`).

**Queued next (ADR-166, random winters):** reduced random-winter checks of the seed-91 winner (draw 4711) and the seed-92 winner (draw 6027), each with 3 drawn winters, 5 rounds of 6.

## Seed 94 (wide starts): reduced check of the winner (2026-12-10)

**Reduced check of the seed-94 winner** (`check-loso-train-allrules-main-wide-s94-2026-12-09-reduced-3s`, genome `train-allrules-main-wide-s94-2026-12-09/10/1`, the same 3 fixed winters and 5 rounds of 6 as the seed 91 to 93 checks): **PASS**. Pooled 0.6597 against SNOWPACK 0.4334 on 50 held-out cases, +0.226; 3 wins of 3 (2020-21 +0.243, 2021-22 +0.218, 2022-23 +0.185). It finished 22:31 UTC on 10 December and was published at 22:34 UTC. The caveats from the seed 91 and 92 checks still apply: 50 held-out cases, and the reduced procedure, which tests the cheaper configuration rather than the 10x10 training run itself. The seed-95 winner's reduced check is queued on the Mac (`check-loso-train-allrules-main-wide-s95-2026-12-09-reduced-3s`). Neither result changes the site, which stays on the current main model (`config/site_main_model.json`).

Research and decision support only, not an avalanche forecast.

## Random-winter checks of the all-rules seeds 91 and 92 winners (2026-12-11)

Both random-winter checks under ADR-166 **PASS** (the pooled held-out composite beats SNOWPACK, and the evolved agent loses on at most floor(n/2) of its 3 seasons), with 3 wins of 3 in each draw.

- Seed-91 winner (`train-allrules-main-s91-2026-12-08/10/1`), draw 4711 (2013-14, 2019-20, 2021-22): pooled 0.6553 vs SNOWPACK 0.4138 on 63 held-out cases, +0.242. Per season: 2013-14 +0.222, 2019-20 +0.280, 2021-22 +0.219. Fold winners: `start-m05-process_settle` in 2013-14 and 2019-20, `r03-x01-process_settle` in 2021-22.
- Seed-92 winner (`train-allrules-main-s92-2026-12-08/10/1`), draw 6027 (2004-05, 2014-15, 2018-19): pooled 0.6423 vs SNOWPACK 0.5030 on 46 held-out cases, +0.139. Per season: 2004-05 +0.106, 2014-15 +0.178, 2018-19 +0.186. Fold winners: `main-allrules` (the start genome) in 2004-05 and 2018-19, `r03-x01-process_settle` in 2014-15.

Caveats. Both are the reduced procedure (5 rounds of 6), so they test the cheaper check, not the 10x10 training run. In two of seed 92's three folds the winner is the start genome, so that draw mostly re-measures the start, as for seeds 95 and 96. Both draw seeds were new.

Run on the owner's Mac through the Mac queue (ADR-148), entries `check-loso-train-allrules-main-s91-2026-12-08-draw4711-3w` (07:56 to 09:58 UTC on 11 December, about 2 h) and `check-loso-train-allrules-main-s92-2026-12-08-draw6027-3w` (10:00 to 12:16 UTC, about 2 h 16 min), under ADR-166: `snowagent lab check-loso --genome <winner> --engine auto --random-winters 3 --draw-seed <S> --rounds 5 --population 6 --source .`.

Queued next, under ADR-166: a second reduced draw for the seed-91 winner (draw seed 6741) and a first reduced draw for the seed-93 winner (draw seed 7414). Both draw seeds are new.

Research and decision support only, not an avalanche forecast.

## Random-winter checks of the all-rules seeds 91 and 93 winners (2026-12-11)

Both random-winter checks under ADR-166 **PASS** (the pooled held-out composite beats SNOWPACK, and the evolved agent loses on at most floor(n/2) of its 3 seasons), with 3 wins of 3 in each draw.

- Seed-91 winner (`train-allrules-main-s91-2026-12-08/10/1`), draw 6741 (1999-2000, 2021-2022, 2022-2023): pooled 0.6368 vs SNOWPACK 0.4282 on 54 held-out cases, +0.209. Per season: 1999-2000 +0.194, 2021-2022 +0.219, 2022-2023 +0.184. Fold winners: `start-m06-process_settle` in 1999-2000 and 2022-2023, `r03-x01-process_settle` in 2021-2022.
- Seed-93 winner (`train-allrules-main-s93-2026-12-08/10/1`), draw 7414 (1998-1999, 2019-2020, 2022-2023): pooled 0.6509 vs SNOWPACK 0.4519 on 53 held-out cases, +0.199. Per season: 1998-1999 +0.088, 2019-2020 +0.280, 2022-2023 +0.162. Fold winners: `start-m08-process_settle` in 1998-1999 and 2019-2020, `r04-m01-process_settle` in 2022-2023.

Caveats. Both are the reduced procedure (5 rounds of 6), so they test the cheaper check, not the full 10-round, population-12 training run. Both draw seeds were new.

Run on the owner's Mac through the Mac queue (ADR-148), entries `check-loso-train-allrules-main-s91-2026-12-08-draw6741-3w` (15:54 to 18:02 UTC on 11 December, about 2 h 8 min) and `check-loso-train-allrules-main-s93-2026-12-08-draw7414-3w` (18:04 to 20:09 UTC, about 2 h 4 min), under ADR-166: `snowagent lab check-loso --genome <winner> --engine auto --random-winters 3 --draw-seed <S> --rounds 5 --population 6 --source .`.

Queued next, as the full-strength promotion checks of both winners: `check-loso-train-allrules-main-s91-2026-12-08-full-3s` and `check-loso-train-allrules-main-s93-2026-12-08-full-3s`, on the same three fixed winters (2020-2021, 2021-2022, 2022-2023) with `--rounds 10 --population 12`, the training run's own settings (about 2 h each). Neither has run; no pass or fail is claimed here. The site is unchanged.

Research and decision support only, not an avalanche forecast.

## Lab results: seed-91 full-strength check PASS, and the seed-111 early-season retrain (2026-12-12)
- **Seed-91 all-rules winner, full-strength promotion check** (`check-loso-train-allrules-main-s91-2026-12-08-full-3s`, checked agent `process_settle-bcdd20213e`, 10 rounds, population 12, the same three fixed winters): **PASS**. Pooled 0.6521 vs SNOWPACK 0.4334 on 50 held-out cases (+0.2187); 3 wins of 3: 2020-21 +0.2388 (0.7030 vs 0.4642), 2021-22 +0.2188 (0.6131 vs 0.3943), 2022-23 +0.1680 (0.6683 vs 0.5004). Fold winners `r08-m02-process_settle`, `r06-x02-process_settle`, `r06-x02-process_settle`.
- This is the top rung of the ladder for seed 91 (reduced, two random-winter draws, full). It finished 18:43 UTC on 12 December, about 19 hours after it started at 23:54 UTC on 11 December; the Mac was asleep or on battery for much of that time, and the run exited 0.
- Promotion is the owner's decision. Nothing here changes the site: `config/site_main_model.json` and the published SNOWPACK output are unchanged.
- **Seed-111 early-season retrain** (`train-early-main-s111-2026-12-12`, owner-approved 12 December on thread "Fix early-season base layers on the Mac", PR #207): from `config/lab_starts/site-main-ce78241e6f.json`, 10 rounds of 12, 3 survivors, `--early-focus 2`, `forecast_h72` cases, 468 cases, Jasper training area, pits hidden, 22 named genes. It ran 18:45 to 22:07 UTC on 12 December (about 3.4 hours) with 0 engine runs and a 22% cache hit rate. The events file (41 MB) was not published, as the guide allows.
- Winner `r07-m05-process_settle` (genome `e4777bb296`), training composite 0.6434. That is 0.0005 above the best all-rules winner so far (seeds 91 to 93, 0.6407 to 0.6429), which is inside the spread between seeds, so it is not a gain on its own. The monitor-season gap is -0.075, a warning signal only, as in earlier runs.
- **Not yet checked.** The winner has no promotion check. One is queued as the next step, the reduced three-winter check, once a heavy slot frees up.
- Mac queue at the time of writing: the seed-93 full-strength check and the seed-112 and seed-113 retrains are pending, which is the two-job cap plus one.

Research and decision support only, not an avalanche forecast.

**Full-strength check of the seed-93 all-rules winner** (`check-loso-train-allrules-main-s93-2026-12-08-full-3s`, 10 rounds of population 12, the same three fixed winters): **PASS**. Pooled 0.6534 against SNOWPACK 0.4334 on 50 held-out cases, +0.2200; 3 wins of 3 (2020-21 +0.240, 2021-22 +0.221, 2022-23 +0.162). The fold winners are `r08-m01-process_settle` in 2020-21 and 2021-22 and `r04-m01-process_settle` in 2022-23, so these figures measure evolved genomes, not the start. Finished 11:47 UTC on 13 December.

**Reduced check of the seed-111 early-season retrain winner** (`check-loso-train-early-main-s111-2026-12-12-reduced-3s`, genome `train-early-main-s111-2026-12-12/10/1`, 5 rounds of 6): **PASS** on the rule, with a caveat. Pooled 0.6589 against SNOWPACK 0.4334 on 50 held-out cases, +0.2255; 3 wins of 3 (2020-21 +0.258, 2021-22 +0.220, 2022-23 +0.184). In all three folds the winner is `basemerge-main`, the start genome (`config/lab_starts/site-main-ce78241e6f.json`), so the pooled margin measures the start genome and does not show that the seed-111 winner (`r07-m05-process_settle`, training composite 0.6434) generalises. The check is also the reduced procedure. Finished 13:42 UTC on 13 December. The seed-112 and seed-113 winners are queued for the same reduced check.

Training composites for the early-season retrains (all 10 rounds of 12, `forecast_h72` cases, Banff and Parker): seed 111 0.6434, seed 112 0.6435 (`r06-m01-process_settle`), seed 113 0.6451 (`r10-x01-process_settle`), against 0.6428 at round 1 for the start. Docs only: no model, score, site or config change.

## Reduced checks of the early-season winners, seeds 112 and 113 (2026-12-13)

Both reduced fixed-winter checks **PASS** on the rule (the pooled held-out composite beats SNOWPACK, and the evolved agent loses on no season), with 3 wins of 3 in each. The same caveat as seed 111 applies: **in every fold the winner is the start genome or a mutant of it, not the seed's own winner**, so these margins measure the start, not the retrained genome.

- **Seed-112 winner** (`train-early-main-s112-2026-12-12/10/1`, `r06-m01-process_settle`, training composite 0.6435), `check-loso-train-early-main-s112-2026-12-12-reduced-3s`: pooled 0.6589 vs SNOWPACK 0.4334 on 50 held-out cases (+0.2255); per season 2020-21 +0.258, 2021-22 +0.220, 2022-23 +0.184. Fold winner `basemerge-main` (the start genome) in all three folds. The per-season figures are the same as the seed-111 check, which is what a shared start genome produces. Finished 17:55 UTC on 13 December.
- **Seed-113 winner** (`train-early-main-s113-2026-12-12/10/1`, `r10-x01-process_settle`, training composite 0.6451), `check-loso-train-early-main-s113-2026-12-12-reduced-3s`: pooled 0.6524 vs SNOWPACK 0.4334 (+0.2190); per season 2020-21 +0.261, 2021-22 +0.215, 2022-23 +0.165. Fold winner `start-m05-process_settle`, a mutant of the start genome, in all three folds. Finished 20:07 UTC on 13 December.

Reading these. The start genome `config/lab_starts/site-main-ce78241e6f.json` scores about 0.640 on training and gives the +0.22 to +0.23 margin over SNOWPACK on these fixed winters. None of the three early-season retrains (seeds 111 to 113, training composites 0.6434 to 0.6451) has yet shown a winner that beats the start on held-out winters. Their training composites sit within the seed-to-seed spread of the all-rules family (0.6407 to 0.6429). So the early-season focus has not produced a measured gain.

Queued next, under ADR-166: one reduced random-winter draw each for the seed-113 winner (draw seed 8801) and the seed-112 winner (draw seed 9103), 3 drawn winters, 5 rounds of 6. Both draw seeds are new. The seed-111 random draw is not yet queued. The Nov-Dec slice judged in the owner's approval (PR #207) is not part of these checks.

Run on the owner's Mac through the Mac queue (ADR-148), entries `check-loso-train-early-main-s112-2026-12-12-reduced-3s` and `check-loso-train-early-main-s113-2026-12-12-reduced-3s`, with the same command settings as the seed-111 check. Neither result changes the site, which stays on the current main model (`config/site_main_model.json`). No promotion is claimed.

Research and decision support only, not an avalanche forecast.

## Random-winter check of the seed-112 early-season winner, draw 9103 (2026-12-14)

**Random-winter check** (`check-loso-train-early-main-s112-2026-12-12-draw9103-3w`, genome `train-early-main-s112-2026-12-12/10/1`, `--random-winters 3 --draw-seed 9103`, 5 rounds of 6; ADR-166): **PASS** on the rule. Pooled 0.6544 against SNOWPACK 0.4684 on 55 held-out cases, +0.1860; 3 wins of 3 (1998-99 +0.0985, 2009-10 +0.2082, 2013-14 +0.2276). In all three folds the winner is `basemerge-main`, the start genome, so the pooled margin measures the start genome and does not show that the seed-112 winner (`r06-m01-process_settle`) generalises. The SNOWPACK baseline here (0.4684) differs from the fixed-winter baseline (0.4334) because the drawn winters differ. Finished 02:06 UTC on 14 December, about 2 h 12 min after its start at 23:55 UTC on 13 December.

The seed-113 random-winter draw (8801) was running on the Mac after this one. The seed-111 draw (9409) is queued, approved on the dashboard under the ADR-166 early-season line.

Research and decision support only, not an avalanche forecast.

## Random-winter check of the seed-113 early-season winner, draw 8801 (2026-12-14)

**Random-winter check** (`check-loso-train-early-main-s113-2026-12-12-draw8801-3w`, genome `train-early-main-s113-2026-12-12/10/1`, `--random-winters 3 --draw-seed 8801`, 5 rounds of 6; ADR-166): **PASS** on the rule. Pooled 0.6505 against SNOWPACK 0.5019 on 47 held-out cases, +0.1486; 3 wins of 3 (1997-98 +0.1059, 2001-02 +0.0943, 2013-14 +0.2208). In all three folds the winner is `start-m05-process_settle`, a mutant of the start genome, so the pooled margin measures the start genome and does not show that the seed-113 winner (`r10-x01-process_settle`) generalises. The SNOWPACK baseline here (0.5019) differs from the fixed-winter baseline (0.4334) because the drawn winters differ. Finished 07:27 UTC on 14 December, about 5 h 13 min after its start at 02:13 UTC on 14 December.

With draws 9103 (seed 112) and 8801 (seed 113) both passing, the seed-111 draw (9409) is the last of the early-season random-winter checks and was running on the Mac at the time of this run.

Research and decision support only, not an avalanche forecast.

## Random-winter check of the seed-111 early-season winner, draw 9409 (2026-12-14)

**Random-winter check** (`check-loso-train-early-main-s111-2026-12-12-draw9409-3w`, genome `train-early-main-s111-2026-12-12/10/1`, `--random-winters 3 --draw-seed 9409`, 5 rounds of 6; ADR-166): **PASS** on the rule. Pooled 0.6814 against SNOWPACK 0.446 on 49 held-out cases, +0.2354; 3 wins of 3 (2016-17 +0.2212, 2018-19 +0.1983, 2020-21 +0.2580). In all three folds the winner is `basemerge-main`, the start genome, so the pooled margin measures the start genome and does not show that the seed-111 winner (`r07-m05-process_settle`) generalises. Finished 15:54 UTC on 14 December, about 2 h 25 min after its start at 13:29 UTC.

With this check, all three early-season winners (seeds 111, 112 and 113) have passed the reduced fixed-winter check and a random-winter draw. Each draw has the start-genome caveat above.

Research and decision support only, not an avalanche forecast.

## Random-winter check of the seed-1 10x10 winner, second draw 9317 (2026-12-14)

**Random-winter check** (`check-loso-train-facet-hours-r10-p10-s1-2026-12-14-draw9317-3w`, genome of the seed-1 10x10 facet-hours winner, `--random-winters 3 --draw-seed 9317`, 5 rounds of 6; ADR-166): **PASS** on the rule. Pooled 0.612 against SNOWPACK 0.5765 on 91 held-out cases, +0.0355; 3 wins of 3 (2001-02 +0.0384, 2004-05 +0.0614, 2014-15 +0.0578). The fold winner is the run's own winner `r04-x01-process` in all three folds, so this margin is the winner's own. It is a second independent draw (the first was 5813) and keeps the seed-1 result on a new set of winters, as the ADR-166 draw does for every check. The reduced procedure (5 rounds of 6) is a weaker test of the 10x10 run.

Research and decision support only, not an avalanche forecast.

## Queued 2026-12-14: full-strength promotion checks of the seed-111 and seed-112 early-season winners

The reduced checks of the seed-111 and seed-112 winners passed (start-genome caveat above). Under the family's documented next step, the full-strength checks (10 rounds of the training run's own settings, same three fixed winters) are queued on the Mac, entries `check-loso-train-early-main-s111-2026-12-12-full-3s` and `check-loso-train-early-main-s112-2026-12-12-full-3s`, with the same command settings as the earlier full checks. The seed-113 full check follows when a slot frees. No promotion is claimed.

Research and decision support only, not an avalanche forecast.

## Full-strength promotion check of the seed-111 early-season winner (2026-12-15)

**Full check** (`check-loso-train-early-main-s111-2026-12-12-full-3s`, genome `train-early-main-s111-2026-12-12/10/1`, `--engine auto`, seasons 2020-2021, 2021-2022 and 2022-2023, 10 rounds of 12; ADR-148): **PASS** on the rule. Pooled 0.6497 against SNOWPACK 0.4334 on 50 held-out cases, +0.2163; 3 wins of 3, 0 losses, 0 ties (2020-21 +0.2558 on 16 cases, 2021-22 +0.2067 on 20, 2022-23 +0.1732 on 14). The fold winners are agents the run produced (`r09-x02-process_settle` in two folds, `r10-x02-process_settle` in one), not the start genome, so the start-genome caveat that applied to the reduced and random-winter checks does not apply to these folds. Ran on the Mac from 23:59 UTC on 14 December to 17:14 UTC on 15 December.

Seed 113 full check is queued next under the same settings. No promotion is claimed here.

Research and decision support only, not an avalanche forecast.

## Full-strength promotion check of the seed-112 early-season winner (2026-12-16)

**Full check** (`check-loso-train-early-main-s112-2026-12-12-full-3s`, genome `train-early-main-s112-2026-12-12/10/1`, `--engine auto`, seasons 2020-2021, 2021-2022 and 2022-2023, 10 rounds of 12; ADR-148): **PASS** on the rule. Pooled 0.6589 against SNOWPACK 0.4334 on 50 held-out cases (+0.2255); 3 wins of 3, 0 losses, 0 ties (2020-21 +0.258 on 16 cases, 2021-22 +0.220 on 20, 2022-23 +0.184 on 14). The fold winner is `r03-x02-process_settle`, an agent the run produced, not the start genome, in all three folds, so the start-genome caveat that applied to the reduced and random-winter checks does not apply to these folds. Ran on the Mac from 17:22 UTC on 15 December to 01:23 UTC on 16 December, about 8 h (the estimate was about 6.4 h).

The seed-111 and seed-112 full checks now both pass with the run's own winners. The seed-113 full check is queued next under the same settings. No promotion is claimed here.

Research and decision support only, not an avalanche forecast.

## Full-strength promotion check of the seed-113 early-season winner (2026-12-16)

**Full check** (`check-loso-train-early-main-s113-2026-12-12-full-3s`, genome `train-early-main-s113-2026-12-12/10/1`, `--engine auto`, seasons 2020-2021, 2021-2022 and 2022-2023, 10 rounds of 12; ADR-148): **PASS** on the rule. Pooled 0.6526 against SNOWPACK 0.4334 on 50 held-out cases (+0.2192); 3 wins of 3, 0 losses, 0 ties (2020-21 +0.259 on 16 cases, fold winner `r08-m07-process_settle`; 2021-22 +0.218 on 20, fold winner `r08-m07-process_settle`; 2022-23 +0.156 on 14, fold winner `r10-x01-process_settle`). The folds use agents the run produced, not the start genome. Ran on the Mac from 01:26 UTC to 09:58 UTC on 16 December, about 8 h 30 min (the estimate was about 6.4 h for this check).

With seeds 111, 112 and 113 all passing their full-strength checks, the seed-114 retrain is queued on the Mac under the same settings, approved on the dashboard. No promotion is claimed here.

Research and decision support only, not an avalanche forecast.

## Promotion checks of the seed-114 early-season winner (2026-12-17)

**Reduced check** (`check-loso-train-early-main-s114-2026-12-16-reduced-3s`, genome `train-early-main-s114-2026-12-16/10/1`, `--engine auto`, seasons 2020-2021, 2021-2022 and 2022-2023, 5 rounds of 6; ADR-148): **PASS** on the rule. Pooled 0.6544 against SNOWPACK 0.4334 on 50 held-out cases (+0.2210); 3 wins of 3, 0 losses (2020-21 +0.254, fold winner `r04-x01-process_settle`; 2021-22 +0.213, `r04-x01-process_settle`; 2022-23 +0.183, `r04-x01-process_settle`). Finished 07:54 UTC on 17 December, about 45 minutes after its start at 07:10 UTC. This check tests the cheaper reduced procedure, so it is a weaker test of the training run.

**Full-strength check** (`check-loso-train-early-main-s114-2026-12-16-full-3s`, same genome and winters, 10 rounds of 12; ADR-148): **PASS** on the rule. Pooled 0.6594 against SNOWPACK 0.4334 on 50 held-out cases (+0.2260); 3 wins of 3, 0 losses (2020-21 +0.258, fold winner `r03-x02-process_settle`; 2021-22 +0.220, `r07-m01-process_settle`; 2022-23 +0.184, `r03-x02-process_settle`). Finished 07:07 UTC on 17 December, about 7 h 26 min after its start at 23:41 UTC on 16 December.

The folds use agents the run produced, not the start genome, which the seed-111 to 113 checks could not show. The seed-114 training run's own winner (`r03-x02-process_settle`, training composite 0.6428) sits at the start's round-1 composite, so the training run itself shows no measured gain over the start. No promotion is claimed here, and the site stays on the current main model (`config/site_main_model.json`).

Research and decision support only, not an avalanche forecast.

## Promotion check of the seed-115 early-season winner, and the seed-116 retrain (2026-12-18)

**Caveat (ADR-243, 19 December).** The checks in this and the next two sections ran before `check-loso` kept the locked winters out of fold training and scored the main model. Their folds may have trained on the locked winters 2023-26, and they did not state a result against the main model. Their PASS verdicts are therefore not a promotion case. They need re-running under the current rule before any claim.

**Seed-115 reduced check** (`check-loso-train-early-main-s115-2026-12-17-reduced-3s`, genome `train-early-main-s115-2026-12-17/10/1`, `--engine auto`, seasons 2020-2021, 2021-2022 and 2022-2023, 5 rounds of 6; ADR-148): **PASS** on the rule. Pooled 0.6555 against SNOWPACK 0.4334 on 50 held-out cases (+0.2221); 3 wins of 3, 0 losses (2020-21 +0.258 on 16 cases, fold winner `r05-x01-process_settle`; 2021-22 +0.210 on 20 cases, `r05-x01-process_settle`; 2022-23 +0.184 on 14 cases, `r05-x01-process_settle`). Started 23:59 UTC on 17 December and finished 01:50 UTC on 18 December, about 1 h 51 min. This check tests the cheaper reduced procedure, so it is a weaker test of the training run.

**Seed-116 early-season retrain** (`train-early-main-s116-2026-12-17`, 10 rounds of 12, 3 survivors, seed 116, same start genome and settings as seed 115): finished 05:12 UTC on 18 December, about 3 h 20 min after its start at 01:52 UTC. Its winner, `r05-x02-process_settle` (genome `63ad02705b`), has training composite 0.6449, against the round-1 start composite of 0.6428 (+0.0021). The winner was first found in round 9. Its reduced promotion check passed 3 of 3 (pooled 0.6586 against SNOWPACK 0.4334 on 50 held-out cases, +0.2252; finished 16:56 UTC on 18 December), and its full-strength check is queued on the Mac.

The seed-115 full-strength check is recorded in its own section, titled Full-strength promotion check of the seed-115 early-season winner.

## Reduced promotion check of the seed-116 early-season winner (2026-12-18)

**Seed-116 reduced check** (`check-loso-train-early-main-s116-2026-12-17-reduced-3s`, genome `train-early-main-s116-2026-12-17/10/1`, `--engine auto`, seasons 2020-2021, 2021-2022 and 2022-2023, 5 rounds of 6; ADR-148): **PASS** on the rule. Pooled 0.6586 against SNOWPACK 0.4334 on 50 held-out cases (+0.2252); 3 wins of 3, 0 losses (2020-21 +0.258 on 16 cases, fold winner `r04-m02-process_settle`; 2021-22 +0.220 on 20 cases, `basemerge-main`; 2022-23 +0.181 on 14 cases, `r04-m02-process_settle`). Ran 14:58 to 16:52 UTC on 18 December, about 2 h. This is the cheaper reduced procedure, so it is a weaker test of the training run. The published measure was not run: the R package `sarp.snowprofile.alignment` is not installed.

The full-strength check of this winner is queued on the Mac, and a random-winter draw (draw seed 7127, ADR-166) is queued behind it. No promotion is claimed here, and the site stays on the current main model (`config/site_main_model.json`).

## Full-strength promotion check of the seed-115 early-season winner (2026-12-18)

**Seed-115 full check** (`check-loso-train-early-main-s115-2026-12-17-full-3s`, genome `train-early-main-s115-2026-12-17/10/1`, `--engine auto`, seasons 2020-2021, 2021-2022 and 2022-2023, 10 rounds of 12; ADR-148): **PASS** on the rule. Pooled 0.6550 against SNOWPACK 0.4334 on 50 held-out cases (+0.2216); 3 wins of 3, 0 losses (2020-21 +0.258 on 16 cases, fold winner `r09-m01-process_settle`; 2021-22 +0.210 on 20 cases, `r06-x01-process_settle`; 2022-23 +0.185 on 14 cases, `r09-m01-process_settle`). Ran 07:55 to 14:56 UTC on 18 December, about 7 h. The reduced check (PASS, 3 of 3) came first, so this completes the same pattern as seeds 111 to 114. The published measure was not run: the R package `sarp.snowprofile.alignment` is not installed.

The seed-116 reduced check passed (see the seed-116 paragraph above), and its full-strength check is queued on the Mac. No promotion is claimed here, and the site stays on the current main model (`config/site_main_model.json`).

## Random-winter draw of the seed-116 winner, and the seed-117 retrain (2026-12-19)

**Seed-116 random-winter draw** (`check-loso-train-early-main-s116-2026-12-17-draw7127-3w`, genome `train-early-main-s116-2026-12-17/10/1`, `--engine auto`, `--random-winters 3 --draw-seed 7127`, 5 rounds of 6; ADR-148, ADR-166): **PASS** on the rule. Pooled 0.6352 against SNOWPACK 0.4510 on 57 held-out cases (+0.1842); 3 wins of 3, 0 losses (2001-02 +0.086 on 18 cases, fold winner `r04-m02-process_settle`; 2013-14 +0.214 on 19 cases, `r04-m02-process_settle`; 2021-22 +0.220 on 20 cases, `basemerge-main`). The reduced configuration makes this a weaker test of the training run. Ran 23:33 UTC on 18 December to 00:54 UTC on 19 December, about 1 h 20 min. The published measure was not run (the R package `sarp.snowprofile.alignment` is not installed).

**Seed-117 early-season retrain** (`train-early-main-s117-2026-12-18`, `--rounds 10 --population 12 --survivors 3 --seed 117`, start genome `config/lab_starts/site-main-ce78241e6f.json`, pits hidden): ran 00:58 to 04:15 UTC on 19 December, about 3 h 17 min. Winner `r03-x01-process_settle` (genome `train-early-main-s117-2026-12-18/10/1`), training composite 0.6447, level with seed 116 (0.6449). The leader was unchanged from round 3 onward. The run's `events.jsonl` (41 MB) was not published, as it is over the size limit. Its reduced promotion check is queued on the Mac. The full-strength check and a random-winter draw follow only if the reduced check passes (dashboard decision `snowpack-104-p20`).

## Reduced promotion checks of the seed-117 and seed-118 early-season winners (2026-12-20)

**Seed-117 reduced re-run under ADR-243** (`check-loso-train-early-main-s117-2026-12-18-reduced-3s-adr243`, genome `train-early-main-s117-2026-12-18/10/1`, 5 rounds of 6 on the same three fixed winters 2020-21, 2021-22 and 2022-23): **PASS** against SNOWPACK. Pooled 0.6595 against 0.4334 on 50 held-out cases (+0.2261); 3 wins of 3, 0 losses. Against today's main model (same rule, pooled 0.6589): **PASS**, pooled +0.0006, 1 win and 1 loss, a margin inside the fold-to-fold spread (sd 0.0013). Ran 07:55 to 08:18 UTC on 20 December.

**Seed-118 early-season winner** (`train-early-main-s118-2026-12-19`, same settings as seed 117, start genome `ce78241e6f`; winner `r10-m07-process_settle`, training composite 0.6454): its reduced check (`check-loso-train-early-main-s118-2026-12-19-reduced-3s`, same three winters, 5 rounds of 6) **PASSED against SNOWPACK**: pooled 0.6580 against 0.4334 (+0.2246), 3 wins of 3, 0 losses. Against today's main model: **FAIL**, pooled −0.0009, 0 wins and 1 loss (fold differences mean −0.0014, sd 0.0025). Ran 08:21 to 10:06 UTC on 20 December.

Both checks carry the ADR-243 caveats. The hardness fix in use was fitted on the held-out winters (2020-21, 2021-22 and 2022-23), and the start genomes' training history is not recorded. The fixed-winter checks are therefore not clean. A refit without the winters of the draw 5296 (2000-01, 2003-04, 2013-14) is approved (dashboard decision `snowpack-104-p22`) and its code is in review (PR #234, ADR-246); the clean check follows the merge.

No promotion is claimed. Against SNOWPACK both winners pass clearly, but against the main model they are level with it (seed 117 at +0.0006, seed 118 at −0.0009, both inside the spread), so neither is a measured gain over the main model, and the site stays on the current main model (`config/site_main_model.json`). Seeds 119 and 120 are queued on the Mac as the same family.

Docs only. No model, score, site or config change.

Research and decision support only, not an avalanche forecast.

## Clean check of the seed-118 early-season winner, on a hardness fix refitted without the held-out winters (2026-12-24)

The hardness fix behind the full checks of 19 and 20 December was fitted on the three fixed held-out winters (2020-21, 2021-22
and 2022-23), so those checks were not clean (ADR-245, ADR-246). Under the owner's approval (dashboard `snowpack-104-p27`), the
Mac refitted the fix without those winters (`hardfix-refit-clean-s118-s119-2026-12-24`: 22,994 layers from 1,076 cases, 94 s;
in-sample hardness error 0.708 to 0.435 on pits and 0.792 to 0.463 on hidden pits), then ran the seed-118 full-strength check
on it (`check-loso-train-early-main-s118-2026-12-19-full-3s-cleanfit`, same settings, 08:02 to 08:52 UTC on 24 December).

Same 50 held-out cases, pooled composite:

| Check | Evolved | SNOWPACK | Against SNOWPACK | Against the main model |
|---|---|---|---|---|
| Earlier full check, fix fitted on the held-out winners (19 to 20 Dec) | 0.6558 | 0.4334 | +0.2224, 3 wins 0 losses, PASS | -0.0031, 1 win 2 losses, FAIL |
| Clean full check, fix refitted without them (24 Dec) | 0.6504 | 0.4334 | +0.2170, 3 wins 0 losses, PASS | -0.0106, 0 wins 3 losses, FAIL |

The clean fix lowers the seed-118 winner's margin over the main model a little, and it still does not beat it in any winter.
The main model's own pooled composite also moved between the two runs (0.6589 to 0.6610), so the two runs are not perfectly like
for like; both are recorded as the check wrote them. The start-genome caveat in the check log still applies: the genomes it
started from have no recorded training history. No promotion is claimed and the site stays on `config/site_main_model.json`.

The seed-119 full-strength check on the same clean fix is queued on the Mac (`check-loso-train-early-main-s119-2026-12-20-full-3s-cleanfit`).

## Clean full-strength checks of the seed-117 and seed-120 early-season winners (2026-12-25)

Run on the owner's Mac through the Mac queue (ADR-148), on the clean hardness refit (`hardfix-refit-clean-s118-s119-2026-12-24`,
which leaves out the three fixed held-out winters), with the settings of the seed-118 and seed-119 clean checks (10 rounds of 12,
three fixed winters). Approved as `snowpack-104-p28`. The seed-117 check (`check-loso-train-early-main-s117-2026-12-18-full-3s-cleanfit`)
ran from 15:59 to 16:49 UTC and the seed-120 check (`check-loso-train-early-main-s120-2026-12-22-full-3s-cleanfit`) from 16:51 to
17:37 UTC on 25 December, about 50 and 47 minutes. Winners: seed 117 `r03-x01-process_settle` (genome
`train-early-main-s117-2026-12-18/10/1`, training composite 0.6447, in sample); seed 120 `r10-x01-process_settle` (genome
`train-early-main-s120-2026-12-22/10/1`, training composite 0.6453, in sample).

Same 50 held-out cases, pooled composite:

| Winner | Evolved | SNOWPACK | Against SNOWPACK | Against the main model |
|---|---|---|---|---|
| Seed 117 | 0.6547 | 0.4334 | +0.2213, 3 wins 0 losses, PASS | +0.0034, 2 wins 1 loss, PASS |
| Seed 120 | 0.6476 | 0.4334 | +0.2142, 3 wins 0 losses, PASS | -0.0037, 3 wins 0 losses, FAIL |

Both agents beat SNOWPACK on all three held-out winters. Against the main model, seed 117 passes the check's rule with a very
small pooled margin. Seed 120 fails it on the pooled margin, although it wins each winter. The main model was trained on these
winters, so that comparison is against an in-sample incumbent. The start-genome caveat in the check log still applies (those
genomes have no recorded training history). No promotion is claimed. The site stays on `config/site_main_model.json`, and no
model, score or site output changes.

## Clean full-strength check of the seed-119 early-season winner (2026-12-24)

Run on the owner's Mac through the Mac queue (ADR-148), entry `check-loso-train-early-main-s119-2026-12-20-full-3s-cleanfit`, on the
clean hardness refit (`hardfix-refit-clean-s118-s119-2026-12-24`, which leaves out the three fixed held-out winters), with the
settings of the seed-118 clean check (10 rounds of 12, three fixed winters). It ran from 15:55 to 17:34 UTC on 24 December
(about 1 h 40 min). The winner is `r06-x01-process_settle` (genome `train-early-main-s119-2026-12-20/10/1`); its training
composite was 0.6449, in sample.

Same 50 held-out cases, pooled composite:

| Check | Evolved | SNOWPACK | Against SNOWPACK | Against the main model |
|---|---|---|---|---|
| Full check, fix fitted on the held-out winners (24 Dec, 00:21 UTC) | not recorded here | 0.4334 | PASS | -0.2 as printed, 0 wins 3 losses, FAIL |
| Clean full check, fix refitted without them (24 Dec) | 0.6569 | 0.4334 | +0.2235, 3 wins 0 losses, PASS | +0.6 as printed, 2 wins 1 loss, PASS |

The check's rule is PASS when the evolved agent's pooled held-out composite beats SNOWPACK's on the same cases and it loses on at
most floor(n/2) of the n held-out seasons. Against SNOWPACK it wins all three winters: 2020-21 +0.2533, 2021-22 +0.2148 and
2022-23 +0.1923 (the per-fold margins the check printed). Against the main model,
the same rule passes with 2 wins and 1 loss. That margin is very small, and the main model was trained on these winters, so the
comparison is against an in-sample incumbent. The seed-118 clean check against the main model failed (0 wins, 3 losses), so the
early-season family still shows no clean, measured gain over the main model across seeds.

Caveats, as the check printed them: the start genomes it used (`basemerge-main` and `start-m01` to `start-m12`) have no recorded
training history, so if they trained on the held-out winters the folds start from agents that already saw them; and the hardness
fix is refitted without the three fixed winters, so this is a clean fix only for those winters. No promotion is claimed. The
site stays on `config/site_main_model.json`, and no model, score or site output changes.

## Clean draw-5296 check of the seed-117 winner, and seed 120 (2026-12-23)

**Hardness refit without the draw's winters** (`hardfix-refit-draw5296-2026-12-22`, approved as `snowpack-104-p22`, code in PR #234): finished 22 Dec 22:33 UTC. The fit leaves out 2000-01, 2003-04 and 2013-14. Hardness error on pits 0.701 to 0.424, in sample.

**Clean draw-5296 check** (`check-loso-train-early-main-s117-2026-12-18-draw5296-3w-hardfix`, genome `train-early-main-s117-2026-12-18/10/1`, 3 random winters with draw seed 5296, 5 rounds of 6, `--hardfix` on the refit): **PASS** against SNOWPACK. Pooled 0.6489 against 0.5019 (+0.147) on 58 held-out cases; 3 wins of 3, 0 losses. Against the main model the rule also passes (pooled 0.6480 against the evolved 0.6489, +0.0009; 1 win, 0 losses), but the main model was trained on these winters, so that comparison is not held-out. The draw now counts as clean against SNOWPACK. No promotion is claimed: the winner is level with the main model.

**Seed-120 early-season retrain** (`train-early-main-s120-2026-12-22`, same family and start as seed 118, 10 rounds of 12): finished 18:44 UTC on 23 Dec. Winner `r10-x01-process_settle`, training composite 0.6453 (in sample, 468 cases; not a held-out score). Its reduced check is queued (`check-loso-train-early-main-s120-2026-12-22-reduced-3s`).

**Seed-119 full check**: stopped by the runner at 21:46 UTC on 22 Dec, in its third winter, before the hardness refit started. Re-queued as `check-loso-train-early-main-s119-2026-12-20-full-3s-requeue`, with the first try's settings. It is not clean until re-run with the refit.

Docs only. No model, score, site or config change.

Research and decision support only, not an avalanche forecast.

## Full-strength check of the seed-118 winner and the seed-119 reduced check (2026-12-22)

**Seed-118 full-strength check** (`check-loso-train-early-main-s118-2026-12-19-full-3s`, genome `train-early-main-s118-2026-12-19/10/1`, `--engine auto` on the three fixed winters 2020-21, 2021-22 and 2022-23, 10 rounds of 12, 3 survivors; code `9cc5a9d6`): **PASS** against SNOWPACK. Pooled 0.6558 against 0.4334 on 50 held-out cases (+0.2224); 3 wins of 3, 0 losses. By winter: 2020-21 0.7220 against 0.4642 (+0.2578, fold winner `r07-m01-process_settle`); 2021-22 0.6028 against 0.3943 (+0.2085, `r10-m07-process_settle`); 2022-23 0.6849 against 0.5004 (+0.1845, `r09-x01-process_settle`). Against today's main model the same rule gives **FAIL**: pooled −0.3 as printed (one decimal), 1 win and 2 losses. Ran 23:54 UTC on 20 December to 22:37 UTC on 21 December, about 23 h, against an estimate of 2 to 8 h; the Mac's heartbeat was silent from 23:54 UTC on 20 December until 03:04 UTC on 22 December. The check's own note: the monitor season was in training data, a warning-only flag, and the start genomes' training history is not recorded.

**Seed-119 reduced check** (`check-loso-train-early-main-s119-2026-12-20-reduced-3s`, genome `train-early-main-s119-2026-12-20/10/1`, the same three winters, 5 rounds of 6; code `4e5b2482`): **PASS** against SNOWPACK. Pooled 0.6603 against 0.4334 on 50 held-out cases (+0.2269); 3 wins of 3, 0 losses. By winter: 2020-21 0.7209 against 0.4642 (+0.2567, `r04-x01-process_settle`); 2021-22 0.6141 against 0.3943 (+0.2198, `r03-x01-process_settle`); 2022-23 0.6962 against 0.5004 (+0.1958, `r04-x01-process_settle`). Against today's main model: **PASS**, pooled +0.1 as printed, 1 win and 1 loss. Training winner composite 0.6449, level with seeds 116 (0.6449), 117 (0.6447) and 118 (0.6454). Ran 22:43 UTC on 21 December to 03:02 UTC on 22 December, about 4 h 20 min, inside the 2 to 8 h estimate band for a reduced check.

Both checks carry the ADR-243 caveats: the hardness fix in use was fitted on the held-out winters, and the start genomes' training history is not recorded, so neither check is clean. The main model was also trained on these winters, so the comparison against it is against an in-sample incumbent. Read with the earlier checks, seed 118 fails against the main model both as a reduced and as a full check, while seed 119 passes its reduced check, so the early-season family shows no measured gain over the main model. The clean refit of the hardness fix without the draw-5296 winters is queued (`hardfix-refit-draw5296-2026-12-22`, dashboard decision `snowpack-104-p22`); the clean draw-5296 check follows it, and the seed-119 full-strength check is queued behind it (`check-loso-train-early-main-s119-2026-12-20-full-3s`).

No promotion is claimed. The site stays on the current main model (`config/site_main_model.json`). Docs only. No model, score, site or config change.

Research and decision support only, not an avalanche forecast.



## Clean reduced check of the seed-122 winner, and the seed-123 retrain (2026-12-26)

**Seed-122 clean reduced check** (`check-loso-train-early-main-s122-2026-12-25-clean-reduced-3s`, genome `train-early-main-s122-2026-12-25/10/1`, the three fixed winters 2020-21, 2021-22 and 2022-23, 5 rounds of 6, on the clean hardness refit `hardfix-refit-clean-s118-s119-2026-12-24`; code `93db5c10`): **PASS** against SNOWPACK. Pooled 0.65 against 0.4334 on 50 held-out cases, 3 wins and 0 losses. Against today's main model the same rule gives **FAIL**: pooled -0.1, 2 wins and 1 loss. Ran 23:56 UTC on 25 December to 00:30 UTC on 26 December, about 34 min, inside the 20 to 60 min estimate for a reduced check.

The check's own caveat applies: the start genomes it used have no recorded training history, so if they trained on the held-out winters the folds start from agents that already saw them. The main model was also trained on these winters. The seed-122 training winner's composite (0.6444) was in sample, so this is not a held-out score.

**Seed-123 early-season retrain** (`train-early-main-s123-2026-12-25`, same family and start as seeds 120 to 122, 10 rounds of 12, 3 survivors): finished 01:11 UTC on 26 December, about 40 min. Winner `r07-m07-process_settle`, training composite **0.6460**, in sample. Earlier seeds in the family scored 0.6428 (start), 0.6449 (116), 0.6447 (117), 0.6454 (118), 0.6449 (119), 0.6453 (120), 0.6444 (121) and 0.6444 (122), so seed 123 is the highest of the family on the training score, but the margin is small and the score is not held-out. Its clean reduced check (`check-loso-train-early-main-s123-2026-12-25-clean-reduced-3s`) is queued on the Mac under rule (b). Its `events.jsonl` (41 MB) was too big to publish; everything else is in `mac-results`.

Of the clean reduced checks read in this write-up, seeds 121 and 122 both pass against SNOWPACK (3 wins of 3) and both fail against the main model. No promotion is claimed. The site stays on `config/site_main_model.json`. Docs only. No model, score, site or config change.
## Clean reduced check of the seed-121 winner, and seed 122 (2026-12-25)

**Seed-121 clean reduced check** (`check-loso-train-early-main-s121-2026-12-25-clean-reduced-3s`, genome `train-early-main-s121-2026-12-25/10/1`, `--engine auto` on the three fixed winters 2020-21, 2021-22 and 2022-23, 5 rounds of 6, 3 survivors, `--hardfix` on the clean refit `hardfix-refit-clean-s118-s119-2026-12-24`; code `93db5c10`): **PASS** against SNOWPACK. Pooled 0.6482 against 0.4334 on 50 held-out cases (+0.2148); 3 wins of 3, 0 losses. By winter: 2020-21 0.7179 against 0.4642 (+0.2537, fold winner `r03-x01-process_settle`); 2021-22 0.6080 against 0.3943 (+0.2136, `r03-x01-process_settle`); 2022-23 0.6522 against 0.5004 (+0.1518, `r05-x01-process_settle`). Against today's main model the same rule gives **FAIL**: pooled -0.3, 1 win and 2 losses. Published measure (shown, not used for picking): evolved 55.7 against SNOWPACK 50.2 (+5.4, 90% range +2.4 to +8.2); against the main model 55.7 against 58.4 (-2.7, 90% range -5.1 to -0.5). Ran 18:08 to 18:23 UTC on 25 December, about 15 min.

The check's own caveats apply: it is a reduced run (5 rounds of 6, a weaker test of the training run), and the start genomes' training history is not recorded, so the folds may start from agents that saw the held-out winters. The main model was trained on these winters, so the comparison against it is against an in-sample incumbent. No promotion is claimed.

**Seed-122 early-season retrain** (`train-early-main-s122-2026-12-25`, same family and start as seeds 120 and 121, start genome `ce78241e6f`, 10 rounds of 12, 3 survivors, `forecast_h72`, pits hidden, Jasper training area; code `93db5c10`): finished 18:44 UTC on 25 December, about 20 min of training. Winner `r05-m04-process_settle`, training composite 0.6444 (in sample, 468 cases; not a held-out score). That is level with seeds 116 to 120 (0.6447 to 0.6454). The round-10 locked test on 2023-24, 2024-25 and 2025-26 (38 cases) gives 0.5846 for the winner. The run's monitor-season gap on 2022-23 is -0.0735; the run itself marks that as a warning only, because the monitor season is training data.

Queued on the Mac: the clean reduced check of the seed-122 winner (`check-loso-train-early-main-s122-2026-12-25-clean-reduced-3s`, rule b), and seed 123 of the same family (`train-early-main-s123-2026-12-25`, rule c).

Docs only. No model, score, site or config change.

Research and decision support only, not an avalanche forecast.

## Full-strength clean check of the seed-121 winner, and clean reduced check of the seed-123 winner (2026-12-26)

**Seed-121 full-strength clean check** (`check-loso-train-early-main-s121-2026-12-25-full-3s-cleanfit`, genome `train-early-main-s121-2026-12-25/10/1`, `--engine auto` on the three fixed winters 2020-21, 2021-22 and 2022-23, 10 rounds of 12, 3 survivors, `--hardfix` on the clean refit `hardfix-refit-clean-s118-s119-2026-12-24`; code `cb762808`; approved on the dashboard as snowpack-104-p29): **PASS** against SNOWPACK. Pooled 0.6499 against 0.4334 on 50 held-out cases (+0.2165); 3 wins of 3, 0 losses. By winter: 2020-21 0.7182 against 0.4642 (+0.2540, fold winner `r10-x02-process_settle`); 2021-22 0.6081 against 0.3943 (+0.2137, `r05-x01-process_settle`); 2022-23 0.6641 against 0.5004 (+0.1637, `r06-x01-process_settle`). Against today's main model the same rule gives **FAIL**: pooled -0.1, 1 win and 2 losses. Published measure (shown, not used for picking): evolved 55.4 against SNOWPACK 50.2 (+5.1 as the check prints it, 90% range +2.1 to +8.0); against the main model 55.4 against 58.4 (-3.0, 90% range -5.4 to -0.9). Ran 02:45 to 03:33 UTC on 26 December, about 48 min.

**Seed-123 clean reduced check** (`check-loso-train-early-main-s123-2026-12-25-clean-reduced-3s`, genome `train-early-main-s123-2026-12-25/10/1`, the same three winters, 5 rounds of 6, 3 survivors, `--hardfix` on the same clean refit; code `4fe869df`): **PASS** against SNOWPACK. Pooled 0.6538 against 0.4334 on 50 held-out cases (+0.2204); 3 wins of 3, 0 losses. By winter: 2020-21 0.7191 against 0.4642 (+0.2549); 2021-22 0.6073 against 0.3943 (+0.2129); 2022-23 0.6800 against 0.5004 (+0.1797). In each winter the fold winner was the given start genome `start-m11-process_settle`, not the seed-123 winner itself. Against today's main model the same rule gives **PASS**: pooled +0.2, 2 wins and 1 loss. Published measure (shown, not used for picking): evolved 55.7 against SNOWPACK 50.2 (+5.4); against the main model 55.7 against 58.4 (-2.7, 90% range -5.1 to -0.5). Training winner `r07-m07-process_settle`, training composite 0.6460 (in sample; the highest of this family so far, by a small margin). Ran 03:37 to 04:08 UTC on 26 December, about 31 min.

The checks' own caveats apply: the seed-123 check is reduced (5 rounds of 6, a weaker test of the training run); the start genomes' training history is not recorded, so the folds may start from agents that saw the held-out winters; and the hardness fix in use was refitted without the three fixed winters. The main model was trained on these winters, so the comparison against it is against an in-sample incumbent. The seed-121 result (FAIL against the main model) and the seed-123 result (PASS against it) disagree, so neither is read as a gain over the main model. No promotion is claimed. Seed 122's full-strength check is not queued.

Queued on the Mac: seed 124 of the same early-season family (`train-early-main-s124-2026-12-26`, rule c), same settings as seeds 120 to 123.

## Seed-124 early-season retrain (2026-12-26)

**Seed-124 early-season retrain** (`train-early-main-s124-2026-12-26`, same family and start as seeds 120 to 123, start genome `ce78241e6f`, 10 rounds of 12, 3 survivors, `forecast_h72`, pits hidden, Jasper training area; seed 124): finished 08:38 UTC on 26 December, about 40 min of training. Winner `r08-m05-process_settle`, training composite 0.6448 (in sample, 468 cases; not a held-out score). That is level with seed 122 (0.6444) and seed 123 (0.6460). The round-10 locked test on 2023-24, 2024-25 and 2025-26 (38 cases) gives 0.5778 for the winner. The run's monitor-season gap on 2022-23 is -0.0743; the run marks that as a warning only, because the monitor season is training data.

The seed-124 clean reduced check was queued on 27 December (see the section below); the full-strength clean checks of the seed-122 and seed-123 winners ran that night after the Mac's free space recovered.

Docs only. No model, score, site or config change.

Research and decision support only, not an avalanche forecast.


## Full-strength clean checks of the seed-122 and seed-123 winners, and the seed-124 and seed-125 queue (2026-12-27)

**Seed-122 full-strength clean check** (`check-loso-train-early-main-s122-2026-12-25-full-3s-cleanfit`, genome `train-early-main-s122-2026-12-25/10/1`, `--engine auto` on the three fixed winters 2020-21, 2021-22 and 2022-23, 10 rounds of 12, 3 survivors, `--hardfix` on the clean refit `hardfix-refit-clean-s118-s119-2026-12-24`; code `3ffdef7c`; approved by Ben in chat on 26 December): **PASS** against SNOWPACK. Pooled 0.6416 against 0.4334 on 50 held-out cases (+0.2082); 3 wins of 3, 0 losses. By winter: 2020-21 0.7182 against 0.4642 (+0.2540, 16 cases, fold winner `r08-x01-process_settle`); 2021-22 0.5983 against 0.3943 (+0.2040, 20 cases, `r07-x01-process_settle`); 2022-23 0.6477 against 0.5004 (+0.1473, 14 cases, `r08-m02-process_settle`). Against today's main model the same rule gives **FAIL**: pooled -1.0, 1 win and 2 losses. Published measure (shown, not used for picking): evolved 55.7 against SNOWPACK 50.2 (+5.5, 90% range +2.4 to +8.4); against the main model 55.7 against 58.4 (-2.7, 90% range -5.0 to -0.5). Ran 00:36 to 01:34 UTC on 27 December, about 54 min.

**Seed-123 full-strength clean check** (`check-loso-train-early-main-s123-2026-12-25-full-3s-cleanfit`, genome `train-early-main-s123-2026-12-25/10/1`, same settings and the same clean refit; code `3ffdef7c`): **PASS** against SNOWPACK. Pooled 0.6459 against 0.4334 on 50 held-out cases (+0.2125); 3 wins of 3, 0 losses. By winter: 2020-21 0.7185 against 0.4642 (+0.2543, 16 cases, fold winner `r10-x02-process_settle`); 2021-22 0.6035 against 0.3943 (+0.2091, 20 cases, `r10-x02-process_settle`); 2022-23 0.6529 against 0.5004 (+0.1525, 14 cases, `r07-x02-process_settle`). Against today's main model the same rule gives **FAIL**: pooled -0.5, 1 win and 2 losses. Published measure (shown, not used for picking): evolved 56.7 against SNOWPACK 50.2 (+6.5, 90% range +3.1 to +9.7); against the main model 58.4 (-1.7, 90% range -4.0 to +0.7). Ran 01:35 to 02:21 UTC on 27 December, about 46 min.

Read together with the clean reduced checks of seeds 121 and 122 and the seed-123 reduced check: all six clean checks of the seed-121 to seed-123 winners (reduced and full) pass against SNOWPACK, and only one of the six (the seed-123 reduced check) passes against the main model. The main model was trained on these winters, so that comparison is against an in-sample incumbent, and the start-genome caveat applies to every check here. No promotion is claimed. The site stays on `config/site_main_model.json`. Docs only. No model, score, site or config change.

**Seed-124 clean reduced check and seed-125 retrain** (queued on the Mac on 27 December): the seed-124 winner `r08-m05-process_settle` (training composite 0.6448, in sample) gets its clean reduced check under rule (b), `check-loso-train-early-main-s124-2026-12-26-clean-reduced-3s`, genome `train-early-main-s124-2026-12-26/10/1`, the three fixed winters, 5 rounds of 6, 3 survivors, `--hardfix` on the same clean refit. Seed 125 of the same early-season family (`train-early-main-s125-2026-12-27`, rule c) uses the same settings as seed 124, with `--seed 125`. Its full-strength check is put to Ben on the dashboard as `snowpack-104-p30` and is not queued until he answers.

Research and decision support only, not an avalanche forecast.

## Seed-125 full-strength check, and seeds 127 to 129 (2026-12-28)

**Seed-125 full-strength check** (`check-loso-train-early-main-s125-2026-12-27-full-3s-cleanfit`, approved on the dashboard as snowpack-104-p31, code `13153bc3`): 3 held-out winters, 50 cases. Against SNOWPACK: pooled 0.6421 against 0.4334 (+0.2087), 3 wins of 3, PASS. Components against SNOWPACK: snow depth 0.6167 against 0.3169, layer structure 0.5701 against 0.4250, critical layers 0.7175 against 0.4103, uncertainty 0.6870 against 0.5462, robustness 0.6263 against 0.4792; depth MAE 0.082 m against 0.23 m. Against the main model (in sample, pooled 0.6513): evolved pooled -0.0092, 2 wins and 1 loss, so it **FAILS the main-model rule**. Ran 04:03 to 04:49 UTC, about 46 min.

**Seeds 127, 128 and 129** (`--seed` 127 to 129, same settings as seeds 120 to 126: start genome `ce78241e6f`, Nov-Dec pits 3 times, Banff and Parker, pits hidden, 10 rounds of 12, 3 survivors, 468 cases):
- Seed 127 (`train-early-main-s127-2026-12-27`, code `bb6b03fb`): winner `r03-m07-process_settle` (genome `2b1d4469a5`), training composite 0.6452 (in sample). Ran 02:01 to 02:21 UTC, about 20 min. The gap monitor flagged round 4 (warning only; the monitor season is also training data).
- Seed 128 (`train-early-main-s128-2026-12-28`, code `13153bc3`): winner `r04-x02-process_settle` (genome `11e349ab3a`), training composite 0.6442 (in sample). Ran 05:05 to 05:25 UTC, about 20 min.
- Seed 129 (`train-early-main-s129-2026-12-28`, code `13153bc3`): winner `r05-x01-process_settle` (genome `1bdc2d69b7`), training composite 0.6440 (in sample). Ran 05:26 to 05:46 UTC, about 21 min.

**Seed-126 clean reduced check** (`check-loso-train-early-main-s126-2026-12-27-clean-reduced-3s`, rule b, code `bb6b03fb`, ran 01:45 to 02:01 UTC): PASS against SNOWPACK, 3 of 3, pooled 0.6527 against 0.4334 (+0.2193). Against the main model (in sample, pooled 0.6513): pooled +0.0014, 2 wins and 1 loss, PASS on the rule. Reported on 27 December; recorded here for completeness.

**Clean reduced checks of those winners** (rule b; 3 winters, 5 rounds, population 6, clean hardness refit; code `13153bc3`):

| Seed | Pooled against SNOWPACK (0.4334) | Wins against SNOWPACK | Pooled against main (0.6513, in sample) | Ran (UTC) |
|---|---|---|---|---|
| 127 | 0.6538 (+0.2204) | 3 of 3, PASS | +0.0025, 2 wins and 1 loss, PASS | 04:49 to 05:05 |
| 128 | 0.6538 (+0.2204) | 3 of 3, PASS | +0.0025, 2 wins and 1 loss, PASS | 05:47 to 06:03 |
| 129 | 0.6536 (+0.2202) | 3 of 3, PASS | +0.0023, 2 wins and 1 loss, PASS | 06:03 to 06:18 |

The margin over the main model is about 0.002 on 50 cases against an in-sample main-model score: level with the main model, not better. The seed-127 and seed-128 checks report identical pooled and component scores to four decimals although their winners have different genomes; not explained yet, to verify before either is relied on.

Seeds 130 and 131 of the early-season family are queued (rule c). The full-strength check of the seed-129 winner is put to the owner as a dashboard question (snowpack-104-p32), not queued. Seed-127 to 129 checks against the main model are therefore a tie on this evidence, and the seed-125 full-strength result above is the stronger test so far.

## Seed-126 retrain and facet-hours winter test, seed 3 (2026-12-27)

**Seed-126 early-season retrain** (`train-early-main-s126-2026-12-27`, `--seed 126`, start genome `ce78241e6f`, pits hidden, Jasper training area; code `da22401e`): 10 rounds of 12, 3 survivors, 468 cases. Winner `r07-x02-process_settle` (genome `bd6da35b47`), training composite 0.6459 (in sample). Round-10 locked test on 2023-24 to 2025-26 (38 cases): 0.5854; the next two were 0.5853 and 0.5829. Ran 15:54 to 16:11 UTC, about 17 min. Its clean reduced check is queued as `check-loso-train-early-main-s126-2026-12-27-clean-reduced-3s` (rule b), genome `train-early-main-s126-2026-12-27/10/1`.

**Facet-hours quick winter test, seed 3** (`winter-test-process-facet-hours-quick-s3`, `--initial process-facet-hours --seed 3`; code `da22401e`): 25 held-out winters, 877 cases, each fold trained without its winters (6 rounds, population 10, 2 survivors). Pooled held-out composite: evolved 0.6295, SNOWPACK 0.6161 (+0.0134), untrained start 0.5990. Evolved beats SNOWPACK in 12 winters and loses in 13. The rule allows at most floor(25/2) = 12 losses, so the check **FAILS by one winter**. Published measure (shown, not used for picking): evolved 59.1 against SNOWPACK 58.7 (+0.4, 90% range -0.2 to +1.0). Seeds 0, 1 and 2 passed with pooled edges of +1.2, +1.8 and +1.9. Training added +3.0 over the held-out pits, helping in 24 winters and hurting in 1. Caveats: the start genome's training history is not recorded (if it trained on held-out winters, the folds start from agents that already saw them), and the main model was not scored (`--main-model none`), so this says nothing about beating it. Ran 16:15 to 17:13 UTC, about 58 min.

Seed 127 of the early-season family is queued (`train-early-main-s127-2026-12-27`, rule c), with the same settings as seed 126.


## Full-strength check of the seed-124 winner, clean reduced check of the seed-125 winner, and the seed-126 queue (2026-12-27)

**Seed-124 full-strength clean check** (`check-loso-train-early-main-s124-2026-12-26-full-3s-cleanfit`, genome `train-early-main-s124-2026-12-26/10/1`, `--engine auto` on the three fixed winters 2020-21, 2021-22 and 2022-23, 10 rounds of 12, 3 survivors, `--hardfix` on the clean refit `hardfix-refit-clean-s118-s119-2026-12-24`; code `da22401e`; approved by Ben on the dashboard on 27 December): **PASS** against SNOWPACK. Pooled 0.6530 against 0.4334 on 50 held-out cases (+0.2196); 3 wins of 3, 0 losses. By winter: 2020-21 0.7137 against 0.4642 (+0.2495, 16 cases, fold winner `r06-x01-process_settle`); 2021-22 0.6089 against 0.3943 (+0.2145, 20 cases, `r10-x02-process_settle`); 2022-23 0.6856 against 0.5004 (+0.1852, 14 cases, `r08-x02-process_settle`). Against today's main model the same rule gives **PASS**: pooled +0.2, 2 wins and 1 loss. Published measure (shown, not used for picking): evolved 56.9 against SNOWPACK 50.2 (+6.7, 90% range +3.6 to +9.8); against the main model 56.9 against 58.4 (-1.4, 90% range -3.8 to +0.7). Ran 14:10 to 14:57 UTC on 27 December, about 47 min.

**Seed-125 early-season retrain** (`train-early-main-s125-2026-12-27`, same family and start as seeds 120 to 124, `--seed 125`, pits hidden, Jasper training area): winner `r06-m05-process_settle`, training composite 0.6437 (in sample, not a held-out score).

**Seed-125 clean reduced check** (`check-loso-train-early-main-s125-2026-12-27-clean-reduced-3s`, genome `train-early-main-s125-2026-12-27/10/1`, same three fixed winters, 5 rounds of 6, 3 survivors, same clean refit; code `da22401e`): **PASS** against SNOWPACK. Pooled 0.6538 against 0.4334 (+0.2204); 3 wins of 3, 0 losses. By winter: 2020-21 0.7188 against 0.4642 (+0.2546, fold winner `r02-x01-process_settle`); 2021-22 0.6081 against 0.3943 (+0.2137, `r02-x01-process_settle`); 2022-23 0.6802 against 0.5004 (+0.1798, `r02-x01-process_settle`). Against today's main model: **PASS**, pooled +0.2, 2 wins and 1 loss. Published measure (shown, not used for picking): evolved 55.6 against SNOWPACK 50.2 (+5.3, 90% range +2.3 to +8.2); against the main model 55.6 against 58.4 (-2.8, 90% range -5.1 to -0.6). This is the reduced procedure, a weaker test of the training run. Ran 14:57 to 15:12 UTC on 27 December, about 15 min.

Read together with the seed-120 to seed-124 checks already recorded: every clean check of this family so far passes against SNOWPACK, and the main-model comparison is against an in-sample incumbent, so the start-genome caveat applies to every check here. No promotion is claimed. The site stays on `config/site_main_model.json`.

**Queued on the Mac:** seed 126 of the same early-season family (`train-early-main-s126-2026-12-27`, rule c, same settings as seed 125; its clean reduced check goes in once its winner is known) and seed 3 of the facet-hours quick winter test (`winter-test-process-facet-hours-quick-s3`, rule c, to check the facet-hours edge holds beyond seeds 1 and 2). The seed-125 full-strength check has not been queued; it is put to Ben on the dashboard.

Docs only. No model, score, site or config change.

Research and decision support only, not an avalanche forecast.
