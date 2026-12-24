# Test card: the shelved rules together, first switched on, then retrained (24 Dec 2026, 04:20 UTC, before any score)

Research and decision support only, not an avalanche forecast. Ninth list, item 6. Written before any score was computed.
Locked winters (2023-26) and this winter's pits are never loaded.

## What is tested
- **The eight shelved rules**, at the settings named in the past-experiments report, none retuned: depth hoar by age in the
  lowest 20 cm; slow depth hoar (weather-only); at most 8 layers in April or deep snow (Banff only); melt grains keep
  their form in a warm pack; deep old snow settles faster (pit snow); less trust in facets on rounded snow
  (weather-only); crusts near the ground break down sooner; ground 0.5 C colder from 1 February.
- **The physics fix**: surface temperature solved together with the snow, and water kept when a slice vanishes.
- **The April pair** (brighter old snow; facets round back in a warm upper pack), station weather only.

## Stage 1: switched on in the seven stored rebuilds, no retraining
Every open winter is scored by a rebuild that never saw it. Same lab weather for every version (today's).
Fourteen versions: none, each rule alone, all eight, physics fix, April pair, all eight + pair, all eight + physics.
Hardness fix as stored with each rebuild. Pit second opinion on, as on the site.
**Named beforehand: ALL EIGHT. Everything else is for reading only and cannot be promoted from here.**

| Mark | Needed |
|---|---|
| Usual mark (decides) | mean of the four scores +0.3 or more, none below -0.5, ahead in more than half of the Banff winters weather-only |
| Second mark (shown beside) | weighted gain at least +0.1 and twice its winter error, no site clearly worse than -0.3 |
| Published measure (guard) | Banff not below -0.3 in either mode |

**Going on to a retrain with the rules** needs less than passing: Banff weather-only ahead by +0.2 or more on our score, and the
mean of the four scores above zero. If not, the rules are not retrained and that is the answer for them.

## Stage 2: retrain, from scratch, several random starts
The recipe and the two winter blocks of the 23 Dec "outside pick" test (block 1 hides groups B, D, F; block 2 hides C, E, G; 12
rounds of 12, weather-only, Parker pits in training). Its 20 stored trainings are the "without" side, if one of them
reproduces here exactly; otherwise the "without" side is trained again here.
- **Physics fix on against off** is run whatever stage 1 says: every setting was trained with the bug in.
- **The eight rules** are added as a further side only if stage 1 lets them through: switched on at the start, and their
  numbers free to move or switch off in training.
- **The April pair** is not retrained unless "all eight + pair" beats "all eight" by +0.3 at Banff weather-only in stage 1.
- Same random starts on every side, at least 4 per block. The result is the average over all starts; no start is
  picked. A verdict is read only when every training of both sides is finished.

| Mark (with against without, hidden winters, mean over starts) | Needed |
|---|---|
| Usual mark (decides) | mean of the four scores +0.3 or more, none below -0.5, ahead in both blocks at Banff weather-only |
| 90% range at Banff weather-only (winters and starts redrawn) | above zero |
| Published measure | Banff not below -0.5 in either mode |
| Second mark | shown beside |

A pass in stage 2 is a reason to retrain the site's model with that side, not a merge by itself.

## Known limits, before starting
- The rules were designed on these same open winters. The rebuilds' settings never saw them, but the choice of rules did, so
  stage 1 flatters them somewhat.
- Groups B to G have been looked at before by the outside-pick test. This is one more look.

## Dated lines
- 24 Dec about 04:40 UTC, after the stage 1 scores on our measure: all eight reached +0.94 (Banff weather-only +1.33), so the rules go to
  stage 2. "All eight + pair" was +0.03 over all eight at Banff weather-only, so the April pair is not retrained.
- Added now, for reading only: the eight switched on in today's site model on all open winters. That model was tuned on those
  winters, so it decides nothing.
- 24 Dec about 04:45 UTC, before any stage 2 training: rounds stay at 12, because the 20 stored "without" trainings have 12. Another
  thread found today that 60 rounds score 0.9 higher than 12 on our score and that luck on the published measure stays near 1.6
  points. So the published guard is read with its range, and a passing side would be retrained longer before going near the site.
- 24 Dec about 05:15 UTC, before any stage 2 training: the trainings run on the Mac, with the same data as the stored 20. Six random
  starts per side and block (41 to 46), compared with the stored "without" trainings of the same six starts, provided the first
  stored training comes out identical with today's code. If it does not, the "without" side is trained again for all six.
- 24 Dec 06:20 UTC, with no stage 2 score seen: a second reading is added beside the deciding one. Another thread found that finished
  models gain about 1 point just from the site model's layer-drawing settings, so unevenly tuned drawing can blur a comparison. All
  winners of all three sides are also scored with those same site drawing settings (one fixed set, nothing searched). The marks above
  are still decided on the winners as trained; if the two readings disagree, the report says so. The late-season joining rule is itself
  a drawing rule, and stays as each winner has it.
