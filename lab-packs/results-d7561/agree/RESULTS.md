# Agreed-pits retrain: disagreeing pits count 0.25 in selection (check agree-d7561), Mac 2026-12-22

Held-out recipe, draw 7561 (2015-16, 2019-20, 2020-21 held out in one fold), plain start, 65 genes, 12 agents x 12 rounds,
3 survivors, seed 21, forecast_h72 with pits hidden, Parker as training area, locked winters and 2026-27 out.
Training cases whose pit disagrees with the previous pit (bottom third of copy-the-last-pit scores, agree-weights.csv)
count 0.25 when survivors are chosen (parent-side patch). Leakage: 405 training cases; plan seasons exclude the 3 drawn
and locked winters; Parker excludes 2019-21 and 2023-25; no 2026-27 cases.

Run: 11:04-12:56 UTC, wall 6665 s; round 1 45 s (cache), later rounds 7-11 min.
Composite of the round's top agent: .585 .585 .585 .602 .602 .602 .608 .611 .611 .612 .612 .616
Winner: r12-m04-process_settle, genome hash f8b384730d (winner-genome.json).
Check's own result: 63 held-out h72 cases, winner 0.625 vs SNOWPACK 0.439 (win), main 0.666 in-sample (-0.041).

## Scores (winner with inputs/hardfix-start.json; baselines with the site fix; Herla not run, no R on the Mac at the time)
| area | mode | cases | winner | main* | SNOWPACK | best SNOWPACK |
|---|---|---|---|---|---|---|
| banff | with last pit | 117 | 0.649 | 0.681 | 0.532 | 0.597 |
| parker | with last pit | 20 | 0.689 | 0.754 | 0.615 | 0.643 |
| banff | weather only | 117 | 0.625 | 0.668 | 0.433 | 0.491 |
| parker | weather only | 20 | 0.638 | 0.691 | 0.547 | 0.495 |

*main model trained on these winters (in-sample). Cases and files as in ../idea16-station/RESULTS.md; baselines in ../baselines/.
