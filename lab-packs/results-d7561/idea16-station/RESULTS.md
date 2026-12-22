# Idea 16: station winters only, 18 rounds (check tm-station-d7561), Mac 2026-12-22

Held-out recipe, draw 7561 (2015-16, 2019-20, 2020-21 held out in one fold), plain start, 65 genes, 12 agents x 18 rounds,
3 survivors, seed 21, forecast_h72 with pits hidden, Parker as training area, locked winters and 2026-27 out.
Banff training only on station-weather cases (85 cases, 2016-17 to 2022-23) plus Parker (2001-14, 2021-23).
Leakage: held-out case set 945/945 pass; plan seasons exclude the 3 drawn and locked winters.

Run: 03:41-05:18 UTC, wall 5843 s; round 1 6 min, later rounds ~5 min each (6 workers).
Best training composite by round: .560 .565 .592 .592 .603 .603 .601 .601 .601 .601 .601 .605 .606 .606 .606 .606 .608 .610
Winner: r18-x01-process_settle, genome hash e8e36a5738 (winner-genome.json).
Check's own result: 63 held-out h72 cases, winner 0.622 vs SNOWPACK 0.439 (win), main 0.666 in-sample (-0.044).

## Scores (winner with inputs/hardfix-start.json; baselines with the site fix; Herla not run, no R on the Mac)
| area | mode | cases | winner | main* | SNOWPACK | best SNOWPACK |
|---|---|---|---|---|---|---|
| banff | with last pit | 117 | 0.660 | 0.681 | 0.532 | 0.597 |
| parker | with last pit | 20 | 0.709 | 0.754 | 0.615 | 0.643 |
| banff | weather only | 117 | 0.623 | 0.668 | 0.433 | 0.491 |
| parker | weather only | 20 | 0.590 | 0.691 | 0.547 | 0.495 |

*main model trained on these winters (in-sample). Cases: Banff = loso_2015-2016+2019-2020+2020-2021 holdout (63 h72 + 54 next_pit);
Parker = parker-heldout-ids.txt (11 h72 + 9 next_pit). Files: scores-<area>-<mode>.parquet, predictions-<area>-<mode>.tar.gz
(per-case prediction json from lab compete). Baseline files in ../baselines/.
