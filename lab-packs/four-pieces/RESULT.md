# Result, 26 Dec 2026 (against test-card.md; full output in result.txt)

Research and decision support only, not an avalanche forecast. All 12 trainings finished, 60 rounds each, none dropped; no forecast failed.
Points out of 100 on hidden winters, 12 pairs. Published = the Herla score.

| Test | Ours, weather only | Ours, from a pit | Published, weather only | Published, from a pit | Verdict |
|---|---|---|---|---|---|
| 1. Four pieces from the start minus none, Banff | +2.09 | +1.53 | +2.02 | +1.40 | **pass** (Parker ours +1.19, +1.54) |
| 2. From the start minus switched on afterwards, Banff | -0.12 | -0.14 | -0.56 | -0.14 | **tie** (mean -0.24) |
| 3. Published pick minus training-score pick, Banff | +0.01 | -0.11 | +0.12 (needed +0.5) | -0.36 | **fail** |

- By the card: the pieces hold up, but switching them on afterwards is as good. The frozen entry's way of building stands.
- Switched on afterwards minus none (the difference of tests 1 and 2): about +2.2, +1.7, +2.6, +1.5.
- The leak named on the card could only have helped the from-the-start side, which did not win, so it does not change test 2. It does flatter
  test 1 a little for Q; the switched-on arm has no such training leak and gains as much.
- The 90% ranges in test 2 all include zero. Block 1 leaned against from-the-start, block 2 slightly for it.
- These winters are well used and the pieces were designed on them. Only this winter's pits are a fresh test.
- Nothing changes on the site or in the frozen entry.

# 60 rounds against 12, 26 Dec 2026 (against rounds-card.md; full output in result-rounds.txt)

Same 12 trainings, their leader after round 60 against after round 12, hidden winters. **Pass**, narrowly on the deciding line.

| | Ours, weather only | Ours, from a pit | Published, weather only | Published, from a pit |
|---|---|---|---|---|
| Banff, 60 minus 12 | +0.57 (needed +0.5) | +0.79 | +1.04 | +0.50 |
| Banff, 60 minus 30 (shown only) | +0.13 | +0.40 | +0.22 | +0.19 |

- Parker ours +0.56 weather only, +1.06 from a pit. Training score rose 0.91.
- The gain is mostly in block 1 (+0.97 against +0.17 weather only in block 2). 8 of 12 trainings gained weather only.
- 60 rounds stays the recipe. Most of the weather-only gain is in by round 30. Nothing changes on the site or in the frozen entry.

# Trained on corrected past sky heat and sun, 26 Dec 2026 (against heat-card.md; full output in result-heat.txt)

12 four-piece trainings on corrected weather (H) against the 12 on ERA5 as it is (Q), hidden winters. **Fail.** Three of the six marks missed.

| H minus Q | Ours, weather only | Ours, from a pit | Published, weather only | Published, from a pit |
|---|---|---|---|---|
| Banff | +0.11 (needed +0.5) | -0.10 | -0.51 (needed 0.0) | -0.18 (needed 0.0) |
| Parker | -0.30 | -0.27 | -0.57 (shown only) | +0.29 (shown only) |

- All these ranges include zero, so this reads as no clear difference, not as proven harm. Training score 65.02 against 65.18.
- Correcting the weather without retraining (SH minus Q) cost -1.26 on published weather only at Banff, all 12 down. Training on it won back
  +0.75 of that, but that range includes zero.
- By the card the lead is closed for this recipe. Nothing changes on the site or in the frozen entry.

## Names set, 26/27 December: search only the 22 settings the network can't fix (P) or all 65 (N), new drawing on

**Result: TIE. The lead is closed for this recipe.** Card: `names-card.md`, written before any score. Numbers: `result-names.txt`.
12 trainings on the Mac (blocks 1 and 2, starts 44-46), pooled with the cloud's 12 (starts 41-43): 12 pairs, P minus N, points out of 100.

| | Mac's six | All 12 (deciding) | Needed |
|---|---|---|---|
| Mean of the four Banff numbers | +0.27 [-0.11, +0.67] | +0.11 [-0.28, +0.46] | +0.5, range above 0 |
| Banff ours, weather only | +0.25 | +0.31 (9 of 12 up) | +0.5 |
| Banff ours, from a pit | +0.01 | +0.12 | -0.3 |
| Banff published, weather only | +0.72 | -0.04 | -0.3 |
| Banff published, from a pit | +0.13 | +0.03 | -0.3 |
| Parker ours, weather only / from a pit | +0.98 / +0.37 | +0.46 / +0.28 | -1.0 |

- The cloud's published weather-only drop (-0.80) did not repeat: the Mac's six gave +0.72. Neither is evidence of a real effect.
- The search finds as good a model with 22 free settings as with 65. It is not shown to be better.
- 0 forecast errors. Nothing changes on the site or in the frozen entry.
