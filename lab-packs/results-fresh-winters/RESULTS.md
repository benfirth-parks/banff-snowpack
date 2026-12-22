# Fresh hidden winters: baseline retrain (draw 4416) and the draw-8823 rescore

Research and decision support only, not an avalanche forecast.

Run on the Mac on 22 Dec 2026, in the test copy ~/banff-snowpack-honest at origin/main 197a7a83, with its own data root. Design and
pass marks: `lab-packs/heldout-d4416/DESIGN.md` on claude/project-thread-bbv72s.

## Setup and changes from the hand-over
- **Held-out config:** the draw-8823 `lab-heldout.yaml` (17 settings free), laid over main's current `config/lab.yaml`. Main
  added 6 settings after b51fc106 (`col_cond_fc_mult`, `col_cond_dh_mult`, `proc_pit_second*`), all fixed at their defaults,
  which are off. The copy used is in `logs/lab-heldout-on-197a7a83.yaml`.
- **Hardness table:** rebuilt rather than reused, because main changed weather reading and the training loop after b51fc106.
  The rebuild took 205 s and has 28,238 layers.
- **Start fix** (`genomes/hardfix-d4416.json`): fitted without 2013-14, 2016-17 and 2018-19. None of its seasons is a locked
  winter or 2026-27.
  - Its recorded genome id is 9f1b26e508, which is the plain start under the held-out gene list.
  - Under the original gene list the same file gets cc5603e2f4, which I checked. The id is only a label; nothing checks it.
- **Leakage:** the case set passed 945 of 945. Training used 416 Banff cases and 202 Parker cases (109 three-day forecasts and
  93 next-pit cases). None were from 2013-14, 2016-17, 2018-19, 2023-26 or 2026-27.

## Training (check heldout-recipe-d4416, 12 rounds, seed 21, pit second-opinion rule off)

Started 16:34 UTC, with round 1 running from 16:42. Finished at 18:56 UTC (wall time 8525 s, about 11 minutes a round).

| Round | Best | Training score | Gap on 2022-23 |
|---|---|---|---|
| 1-2 | start-m08 | 0.5825 | -0.056 / -0.051 |
| 3 | r03-x02 | 0.5830 | -0.052 |
| 4 | r04-m03 | 0.5982 | -0.013 |
| 5 | r05-m04 | 0.6075 | -0.054 |
| 6 | r06-x02 | 0.6080 | -0.070 |
| 7-8 | r07-m01 | 0.6195 | -0.058 / -0.063 |
| 9-12 | r09-x02 | 0.6195 | -0.046 |

- **Winner:** r09-x02-process_settle, genome 5278b45402 (`genomes/winner-d4416.json`).
- **Winner's fix:** refitted without the 3 hidden winters (`genomes/hardfix-d4416-winner.json`, id 8d173f74fd under the held-out
  gene list).
- **Built-in check** (52 h72 cases):
  - Our score: winner 0.641, SNOWPACK 0.451, main model 0.665. The main model has trained on these winters.
  - Published measure, x100: winner 58.1, SNOWPACK 47.6, main model 58.1.

## Scoring
- **Set C:** every Banff (96) and Parker (1) forecast case in 2013-14, 2016-17 and 2018-19.
- **Set B:** every Banff (110) and Parker (8) forecast case in 2009-10, 2017-18 and 2021-22.
- **Modes:** from the last pit ("pits") and weather only ("hide").
- **Measures:** our score ("composite") and the published measure (Herla et al. 2021; "herla", 0-1), through r/dtw_similarity.R.
- **Baselines** run with the site fix and main's configs:
  - main = config/site_main_model.json, which has the second-opinion rule on;
  - SNOWPACK = snowpack-default;
  - best SNOWPACK = snowpack-era5-fix;
  - copy the last pit = persistence, pit mode only.
- **Winners** run under the held-out configs with their winner fix. The set B winner is the draw-8823 winner r12-x01 with
  hardfix-d8823-winner.json.
- **Rule on:** the winner with main's second-opinion settings (rgdfmf, 0.5, 0, keep on), pit mode only.

### Means
| Set | Area | Mode | Measure | Winner | Winner, rule on | Main | SNOWPACK | Best SNOWPACK | Last pit |
|---|---|---|---|---|---|---|---|---|---|
| C | Banff | pits | ours | 0.656 | 0.663 | 0.676 | 0.554 | 0.612 | 0.479 |
| C | Banff | pits | Herla | 0.594 | 0.601 | 0.600 | 0.571 | 0.596 | 0.248 |
| C | Banff | hide | ours | 0.635 | | 0.662 | 0.448 | 0.505 | |
| C | Banff | hide | Herla | 0.583 | | 0.592 | 0.488 | 0.509 | |
| B | Banff | pits | ours | 0.621 | 0.627 | 0.662 | 0.544 | 0.593 | 0.433 |
| B | Banff | pits | Herla | 0.556 | 0.565 | 0.599 | 0.539 | 0.555 | 0.233 |
| B | Banff | hide | ours | 0.582 | | 0.631 | 0.413 | 0.493 | |
| B | Banff | hide | Herla | 0.507 | | 0.542 | 0.486 | 0.508 | |
| B | Parker | pits | ours | 0.569 | 0.579 | 0.610 | 0.505 | 0.556 | 0.431 |
| B | Parker | hide | ours | 0.606 | | 0.613 | 0.426 | 0.503 | |
| C | Parker | both | ours | 0.697 | 0.697 | 0.612 | 0.684 | 0.664 | 0 |

Set C has 1 Parker case (PARK_20140207, which has no earlier pit that winter, so both modes are the same), so it can't be
read. The Parker Herla means are in `scores/` and `paired.csv`.

### Paired differences, Banff (mean, 90% bootstrap range, 4000 resamples, seed 21)
| Set | Mode | Measure | Winner vs best SNOWPACK | Winner vs main | Rule on vs best SNOWPACK | Rule on vs main |
|---|---|---|---|---|---|---|
| C | hide | ours | +0.130 (+0.107, +0.154) | -0.027 (-0.045, -0.011) | | |
| C | hide | Herla | +0.073 (+0.051, +0.098) | -0.009 (-0.025, +0.007) | | |
| C | pits | ours | +0.044 (+0.023, +0.066) | -0.020 (-0.039, -0.002) | +0.050 (+0.030, +0.071) | -0.013 (-0.031, +0.004) |
| C | pits | Herla | -0.002 (-0.017, +0.013) | -0.006 (-0.015, +0.004) | +0.006 (-0.009, +0.020) | +0.002 (-0.007, +0.011) |
| B | hide | ours | +0.090 (+0.070, +0.110) | -0.048 (-0.066, -0.031) | | |
| B | hide | Herla | -0.002 (-0.019, +0.016) | -0.035 (-0.050, -0.020) | | |
| B | pits | ours | +0.028 (+0.010, +0.047) | -0.041 (-0.058, -0.025) | +0.034 (+0.017, +0.053) | -0.035 (-0.051, -0.018) |
| B | pits | Herla | +0.001 (-0.014, +0.015) | -0.044 (-0.057, -0.030) | +0.010 (-0.003, +0.025) | -0.034 (-0.047, -0.022) |

Parker, set B (8 cases), our score:
- weather only: winner vs best SNOWPACK +0.104 (+0.026, +0.178); vs main -0.007 (-0.040, +0.023);
- from the last pit: vs best SNOWPACK +0.014 (-0.058, +0.096); vs main -0.041 (-0.065, -0.017).

All rows are in `scores/paired.csv`.

### Per winter, Banff, our score (Herla in `scores/per-winter-herla.csv`)
| Set | Mode | Winter | Winner | Rule on | Main | SNOWPACK | Best SNOWPACK | Last pit |
|---|---|---|---|---|---|---|---|---|
| C | hide | 2013-14 | 0.644 | | 0.679 | 0.474 | 0.500 | |
| C | hide | 2016-17 | 0.629 | | 0.638 | 0.409 | 0.487 | |
| C | hide | 2018-19 | 0.630 | | 0.670 | 0.463 | 0.534 | |
| C | pits | 2013-14 | 0.671 | 0.674 | 0.673 | 0.582 | 0.643 | 0.567 |
| C | pits | 2016-17 | 0.677 | 0.681 | 0.698 | 0.524 | 0.575 | 0.467 |
| C | pits | 2018-19 | 0.610 | 0.624 | 0.653 | 0.553 | 0.617 | 0.376 |
| B | hide | 2009-10 | 0.612 | | 0.646 | 0.436 | 0.493 | |
| B | hide | 2017-18 | 0.628 | | 0.655 | 0.431 | 0.542 | |
| B | hide | 2021-22 | 0.510 | | 0.591 | 0.371 | 0.448 | |
| B | pits | 2009-10 | 0.620 | 0.630 | 0.678 | 0.561 | 0.582 | 0.426 |
| B | pits | 2017-18 | 0.648 | 0.655 | 0.646 | 0.577 | 0.621 | 0.393 |
| B | pits | 2021-22 | 0.598 | 0.600 | 0.659 | 0.497 | 0.579 | 0.475 |

## Pass mark 1 (baseline sanity, set C)
The baseline beats best SNOWPACK on Banff weather-only on our score by +0.130, with a 90% range of +0.107 to +0.154, so the
range is above zero. **Passed: set C is a usable yardstick.**

## Notes
- The main model trained on all of these winters, so its row is in-sample.
- Both winners are behind the main model on our score in every Banff setting. They are level with it on the published measure
  on set C, and behind it on set B.
- The second-opinion rule adds +0.005 to +0.010 on our score from the last pit in both sets.
- Copy-the-last-pit has a few "insufficient_data" cases (no earlier pit), scored 0 as compete scores them.

## Files
- `genomes/`: winners, rule-on copies, start and winner fixes.
- `scores/`: the per-run score parquets, scores-all.parquet with both measures, paired.csv and the per-winter csvs.
- `logs/`: the training, refit and scoring logs and scripts.
