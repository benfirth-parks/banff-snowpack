# Second-opinion retrain (so-pits-d7561), draw 7561

Run on the Mac by hand, held-out recipe as for ideas 15-18: one fold that holds out
2015-16, 2019-20 and 2020-21; start fix `inputs/hardfix-start.json` (fit without those
winters); config `config/lab-heldout-so.yaml`. Training cases: 405, none from 2026-27 or
the locked winters (leakage check clean). 12 rounds, 6 workers.

Started 2026-12-22 12:57:48Z, finished 15:31:15Z (wall 9206 s, about 12 min a round
after the first).

## Winner
`r07-m01-process_settle`, genome `dd9419dd1b` (full hash in `winner-genome.json`).
Training composite 0.6451 over 588 scored cases.

## Curve (best training composite per round; gap on 2022-23)
| Round | Best | Composite | Gap |
|---|---|---|---|
| 1 | start-m08 | 0.6172 | -0.076 |
| 2 | r02-x02 | 0.6176 | -0.077 |
| 3-4 | r03-x02 | 0.6177 | -0.075 |
| 5 | r05-m06 | 0.6372 | -0.038 |
| 6 | r06-x02 | 0.6386 | -0.043 |
| 7-12 | r07-m01 | 0.6451 | -0.045 to -0.042 |

No gain after round 7.

## Built-in check (63 held-out h72 cases, this run's config)
Winner 0.6564; SNOWPACK 0.5307; main model 0.6847 (in-sample) -> beats SNOWPACK by
0.126, 0.028 behind the main model. These numbers come from the second-opinion config,
so they are not on the same scale as the check numbers of ideas 15-18 and agree.

Not scored with `compete` here (scoring is done in another thread).
