# Pieces retrain results, 25 Dec 2026

Research and decision support only, not an avalanche forecast. Not for merging to main.
Test card, verdict and scripts: `lab-packs/pieces-retrain/` (failed on one of six marks).

- `runs/<side>-<block>-<start>/`: the 18 trained models (`winner.json`), their hardness fixes, logs. P = pieces on, W = without.
- `runs/TABLE-*.parquet`: scores per forecast as trained (pit second-opinion rule off). Our score is stored 0-1, `herla` is the published score 0-1.
- `rescore/`: from-a-pit scores with the rule on, for these 18, the long retrain's W starts 41-43 and its six bundle models. To rebuild
  those models set `proc_pit_second` rgdfmf, `proc_pit_second_frac` 0.5, `proc_pit_second_prob` 0, `proc_pit_second_keep` on.
- The other 12 models are on `claude/long-retrain-results`. Layer tables with observed pit hardness are left out.
