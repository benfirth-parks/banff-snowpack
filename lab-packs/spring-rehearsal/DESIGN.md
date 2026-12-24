# Spring retrain rehearsal on the Mac: design and pass marks

Research and decision support only, not an avalanche forecast.

Written 24 Dec 2026, 03:30 UTC (8:30 PM Edmonton, 23 Dec), before any training or scoring for this test. After the first
training starts this file may only gain dated lines at the bottom.

## Question

If we retrain today's main model now, with everything that passed this winter, does it beat today's main model on winters
hidden from the retraining, by more than luck?

"Everything that passed" is already in today's main model or the lab weather: three rules dropped (change 274), the
hardness step under facet layers (288) and plot-level wind (293). The retrain lets the other settings re-adjust around them.

## Runs

- **Six trainings:** three random starts (seeds 71, 72, 73) in each of two blocks of hidden winters.
- **Hidden winters:** the two blocks of the outside-pick test, 22 winters in all. Block 1 hides 11 and block 2 the other
  11, at Banff and Parker. The three winters of group A stay in training in both.
- **Never used:** the locked winters 2023-26 and this winter's pits. Every run stops if a hidden, locked or current-winter
  pit is in its training list.
- **Start:** today's main model, as the spring plan does. It stays in the contest in round 1.
- **Recipe:** 12 rounds of 12 versions, 3 kept, weather-only 3-day forecasts, Parker pits in training, corrected lab wind.
- **Free settings:** 62. The usual 65, less three that only act when a run starts from a pit. Weather-only training cannot
  learn those, so they stay at the main model's values.
- **Hardness correction:** refitted for each model without the block's hidden winters, for the main model too.

## How it is judged

Same pits, same hidden winters, retrained model minus today's main model. The three starts are averaged; none is dropped or
picked. Pits are the unit. The 90% range redraws whole winters and random starts.

| # | Mark | Needed |
|---|---|---|
| 1 | Banff, our score, weather only | At least +1.0, 90% range above zero, both blocks ahead |
| 2 | Banff, our score from a pit, and published both ways | None below -0.5 |
| 3 | Parker, our score, both ways | Not below -1.0 |

All three met is a pass. Anything else is no pass, and today's main model stays.

**If it passes:** train on all open winters with three starts, then ask Ben for one look at the locked winters. A merge is
asked for only if that also holds. **If not:** no merge ask.

Spring check 5 (change 275) is also worked out on these results, as a rehearsal of the reading only. It decides nothing.

## Limits known now

- Today's main model was itself trained on all these winters. Both sides carry that, so the *difference* is a fair test of
  the retraining, but the scores themselves flatter both.
- If the main model gained from having seen the hidden winters, retraining without them could lose some of that. This leans
  slightly against the retrain. The 21 Dec check found no measurable benefit from having seen a winter.
- The real spring retrain also gets new pits (2023-26, later 2026-27). This rehearsal cannot show what those add.
- Earlier retrains from the finished model moved it very little, so a tie is the likely result.
- These hidden winters have been looked at before; this adds one look.

## Cost

About 20 minutes a training, so about 2 to 2.5 Mac hours alone, longer because another test shares the Mac tonight.

## Log
- 24 Dec 2026, 03:34 UTC: training started on the Mac, no score opened. Count corrected: 23 hidden winters, 12 in block 1 and 11 in block 2 (the list in blocks.json never changed; the text above says 22). Leak check of run 1-71: 248 Banff and 102 Parker training cases, 0 from hidden, locked or current winters. Results are pushed to branch claude/project-thread-zbvrxc.
- 24 Dec 2026, 05:05 UTC: all six finished, every leak check at zero, scores opened once, together. Mark 1 not met: no pass. See report.md. 2002-03 has no Banff scores, so Banff is judged on 22 winters.
