# Idea 15: survivors picked by their worst plot (check tm-plot-d7561), Mac 2026-12-22

Held-out recipe, draw 7561 (2015-16, 2019-20, 2020-21 held out in one fold), plain start, 65 genes, 12 agents x 12 rounds,
3 survivors, seed 21, forecast_h72 with pits hidden, Parker as training area, locked winters and 2026-27 out.
Selection score shifted down by (pooled mean - worst plot mean, plots with >= 5 cases). 405 Banff training cases + Parker.
Leakage: plan seasons exclude the 3 drawn and locked winters; Parker excludes 2019-21 and 2023-25; no 2026-27 cases.

Run: 05:19-07:17 UTC, wall 7106 s; rounds 8-11 min each (6 workers, sharing the Mac with scoring at times).
Composite of the round's top agent (ranked by worst-plot score, so it can fall): .585 .574 .574 .574 .584 .584 .584 .588 .583 .583 .583 .583
Winner: r09-x02-process_settle, genome hash 0990066e60 (winner-genome.json).
Check's own result: 63 held-out h72 cases, winner 0.599 vs SNOWPACK 0.439 (win), main 0.666 in-sample (-0.068).

## Scores (winner with inputs/hardfix-start.json; baselines with the site fix; Herla not run, no R on the Mac)
| area | mode | cases | winner | main* | SNOWPACK | best SNOWPACK |
|---|---|---|---|---|---|---|
| banff | with last pit | 117 | 0.633 | 0.681 | 0.532 | 0.597 |
| parker | with last pit | 20 | 0.680 | 0.754 | 0.615 | 0.643 |
| banff | weather only | 117 | 0.605 | 0.668 | 0.433 | 0.491 |
| parker | weather only | 20 | 0.640 | 0.691 | 0.547 | 0.495 |

*main model trained on these winters (in-sample). Cases and files as in ../idea16-station/RESULTS.md; baselines in ../baselines/.
