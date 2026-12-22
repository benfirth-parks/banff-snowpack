# Idea 17: 5x drift penalty, 0.002 -> 0.01 (check tm-drift-d7561), Mac 2026-12-22

Held-out recipe, draw 7561 (2015-16, 2019-20, 2020-21 held out in one fold), plain start, 65 genes, 12 agents x 12 rounds,
3 survivors, seed 21, forecast_h72 with pits hidden, Parker as training area, locked winters and 2026-27 out; no patches
beyond drift_penalty=0.01. Leakage: 405 training cases; plan seasons exclude the 3 drawn and locked winters.

Run: 09:13-11:04 UTC, wall 6609 s; round 1 30 s (cache), later rounds 8-10 min.
Composite of the round's top agent: .549 .566 .566 .566 .566 .566 .566 .566 .566 .566 .566 .566 (stalled after round 5)
Winner: r05-x02-process_settle, genome hash b8bb04047f (winner-genome.json).
Check's own result: 63 held-out h72 cases, winner 0.583 vs SNOWPACK 0.439 (win), main 0.666 in-sample (-0.084).

## Scores (winner with inputs/hardfix-start.json; baselines with the site fix; Herla not run, no R on the Mac)
| area | mode | cases | winner | main* | SNOWPACK | best SNOWPACK |
|---|---|---|---|---|---|---|
| banff | with last pit | 117 | 0.600 | 0.681 | 0.532 | 0.597 |
| parker | with last pit | 20 | 0.661 | 0.754 | 0.615 | 0.643 |
| banff | weather only | 117 | 0.586 | 0.668 | 0.433 | 0.491 |
| parker | weather only | 20 | 0.546 | 0.691 | 0.547 | 0.495 |

*main model trained on these winters (in-sample). Cases and files as in ../idea16-station/RESULTS.md; baselines in ../baselines/.
