# Idea 18: stability term in the selection score (check tm-stab-d7561), Mac 2026-12-22

Held-out recipe, draw 7561 (2015-16, 2019-20, 2020-21 held out in one fold), plain start, 65 genes, 12 agents x 12 rounds,
3 survivors, seed 21, forecast_h72 with pits hidden, Parker as training area, locked winters and 2026-27 out.
Selection score + 0.25 x share of pit compression-test breaks at the model's weakest layer (four-sign hit).
"stability: 789 cases with a pit test break" (both areas, every season incl. held-out/locked; none 2026-27); 373 of them
are training cases, the only ones that feed selection. Leakage: plan seasons exclude the 3 drawn and locked winters.

Run: 07:18-09:13 UTC, wall 6873 s; round 1 2 min (cache), later rounds 10-11 min (cache read-back for the stability term).
Composite of the round's top agent: .585 .585 .585 .601 .601 .601 .603 .603 .600 .600 .600 .600
Winner: r10-x01-process_settle, genome hash 4a829b326c (winner-genome.json).
Check's own result: 63 held-out h72 cases, winner 0.589 vs SNOWPACK 0.439 (win), main 0.666 in-sample (-0.077).

## Scores (winner with inputs/hardfix-start.json; baselines with the site fix; Herla not run, no R on the Mac)
| area | mode | cases | winner | main* | SNOWPACK | best SNOWPACK |
|---|---|---|---|---|---|---|
| banff | with last pit | 117 | 0.628 | 0.681 | 0.532 | 0.597 |
| parker | with last pit | 20 | 0.678 | 0.754 | 0.615 | 0.643 |
| banff | weather only | 117 | 0.585 | 0.668 | 0.433 | 0.491 |
| parker | weather only | 20 | 0.621 | 0.691 | 0.547 | 0.495 |

*main model trained on these winters (in-sample). Cases and files as in ../idea16-station/RESULTS.md; baselines in ../baselines/.
