# Test card: fresh trainings with today's passing pieces fixed on, 24 Dec 2026, before any training here

Research and decision support only, not an avalanche forecast. The locked winters (2023-26) and this winter's pits (2026-27, blind
test) are never loaded, trained on or scored.

## The question
The eight ADR-680 rules and the Hedstrom new-snow density each passed when switched into models that were already trained. Do they
still help at the Banff plots (Bow Summit, Goat's Eye, Simpson, Tak Falls where it has pits) when the other settings are trained
with them on, on winters the training never saw?

## The two sides (same code, weather, corrected pits, recipe, 65 free settings, 60 rounds of 12, 3 kept)
- **P, pieces on.** Plain start plus the eight rules at the site's values and `proc_sw_newsnow = hedstrom`, all held fixed.
- **W, without.** Plain start: exactly the long retrain's side W.
- Not in either side: the April pair (failed in the model bank), free new-snow density, the surface-temperature fix.
- The steady grain blend works on the finished forecast, so it is not part of training. It is applied afterwards, to both sides.

## Trainings
Blocks 1 and 2 (hidden winters: groups B, D, F and C, E, G), random starts 41 to 46: 12 per side. W-41 to 43 are the six finished
long-retrain trainings; 18 are new (P 41-46, W 44-46). **None is picked, dropped or replaced.** Verdict only when all are done.

## Pass marks (P minus W, mean over the 12 pairs, hidden winters, before any drawing polish or blend)
| Line | Needed |
|---|---|
| Banff, weather only, our score | +0.7 or more |
| Banff, from a pit, our score | not below 0.0 |
| Banff, published score, weather only and from a pit | each not below 0.0 |
| Parker Ridge, our score, weather only and from a pit (guard) | each not below -1.0 |

All must hold. +0.7 is about half of what the two pieces gave in the model bank (+1.69 weather-only); training is noisier than
switching. 90% ranges redraw winters and starts. Also shown, deciding nothing: each Banff plot; both sides with the grain blend on;
both sides with Banff's version picked by the published score (every round's versions are kept on the Mac for this).

## What it leads to
- Pass: the pieces go into the blind-freeze candidate with fresh trainings behind them. The freeze stays Ben's call.
- Fail: the candidate rests on the switched-in result only, and the report says so.
- Against the long retrain's bundle side B (starts 41-43 only, same state of polish): the candidate recipe is the one with the
  higher mean of the four Banff numbers (ours and published, weather only and from a pit). A gap under 0.5 is called a tie; then P,
  because it has fewer free settings.

## Limits known before starting
- The pieces were designed on these open winters and groups B to G have been looked at many times: only this winter's pits are fresh.
- W-41 to 43 were trained and scored before this card. Their scores were not opened by the author. One training log line of the
  bundle side (B-1-41: 0.603 on its hidden Banff cases) was seen while reading the timings; no W score was.
- 12 pairs: two from-scratch trainings differ by about 1.35 (ours) and 3.3 (published) in one hidden group.

## Dated line, 25 Dec 2026, about 14:20 UTC: all 18 trainings done, no score opened yet
Another test (24 Dec) found that from-a-pit gains are overstated when the site's pit second-opinion rule (ADR-278) is off. It is off in
all 24 winners here and in the long retrain's six bundle winners: it was off in the recipe. So every winner is scored again from a pit
with the rule at the site's values (`proc_pit_second` rgdfmf, frac 0.5, prob 0, keep on), nothing else changed: same genomes, same
hardness fixes, no retraining. Weather-only runs have no pit, so the rule cannot change them; they are not run again.
- **The from-a-pit lines are decided with the rule on, on both sides.** The as-trained reading is shown beside it. If the two
  readings give different answers on any line, the report says so.
- The comparison with the long retrain's bundle side also uses the rule on.
- The pass marks above are unchanged.

## Result, 25 Dec 2026: FAILS, on one line of six marks
All 18 trainings finished; 12 pairs; none dropped. P minus W, hidden winters, 90% range in brackets. Full table: `result.txt`.

| Line | Needed | Got |
|---|---|---|
| Banff, weather only, our score | +0.7 | +1.24 [+0.42..+2.07] pass, 11 of 12 pairs |
| Banff, from a pit, our score, rule on | 0.0 | +0.43 [-0.43..+1.24] pass |
| Banff, published, weather only | 0.0 | +0.81 [-0.16..+1.85] pass |
| Banff, published, from a pit, rule on | 0.0 | **-0.17 [-0.59..+0.25] fail**, 4 of 12 pairs up |
| Parker, our score, weather only | -1.0 | +0.62 [-0.25..+1.56] pass |
| Parker, our score, from a pit, rule on | -1.0 | -0.25 [-0.99..+0.56] pass |

- The miss is small and its range spans zero, but the card says all must hold. With the rule off every line gives the same answer
  (published from a pit -0.19).
- By the card, the freeze candidate therefore rests on the switched-in result, not on this one.
- Against the long retrain's bundle side (starts 41-43, rule on): the mean of the four Banff numbers is P +1.01 over B, so P is the
  better recipe of the two (0.5 was a tie).
- Not compared here: the site's current main model.
- Not run: both sides with the grain blend on, and with Banff's version picked by the published score ("shown, deciding nothing").
- Slips found while scoring: the first print of the table had our score on a 0-1 scale (it showed the +0.7 line failing); the units
  were fixed, no mark or method changed. The six bundle models had to be rescored in their own folder because their config allows four
  extra settings.
