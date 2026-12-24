# Test card: one long retrain with the near-misses (tenth list item 1), 24 Dec 2026 ~14:00 UTC, before any training or score

Research and decision support only, not an avalanche forecast. Written before any training was started or any score computed.
The locked winters (2023-26) and this winter's pits are never loaded, trained on or scored.

## The question
Does a model trained from the plain start for 60 rounds with the bundle below beat one trained the same way without it, on
winters neither saw?

## The two sides (everything else identical: code, weather, pits, recipe, random starts)
- **W, without.** The outside-pick recipe (23 Dec): plain start, its 65 settings free, Parker pits in training, weather-only
  training cases. 60 rounds of 12 versions, 3 kept per round.
- **B, bundle.** The same, plus:
  - the **eight shelved rules switched on and held FIXED** at their tested values (ADR-680: depth hoar by age, slow depth
    hoar, at most 8 layers late or deep at Banff, melt grains resist faceting in a warm pack, deep old snow settles faster
    from a pit, less trust in facets on rounded snow, crusts near the ground break down sooner, ground 0.5 C colder from
    1 February). The shelved retrain showed they lose 0.8 when their numbers are free in training and gain 0.9 when on at
    these values, so they are not free here;
  - the **April pair** (ADR-605) starting at its best tried values (old snow albedo 0.84 on station hours; warm upper pack
    at -5 C: faceting x0.25, rounding x10) with those 4 numbers free; damping of warm-air heat stays off (it lost 1.9);
  - **new-snow density** free (its 3 numbers: density at -10 C and calm, per degree, per m/s of wind), starting from today's
    line. Storm snow is 20 to 28% too heavy in today's model;
  - 72 settings free in all. The surface-temperature fix (ADR-620) stays OFF on both sides (it tied).
- Hardness fix refitted for each winner on its own training winters only, as in every earlier retrain.
- **Pits: the corrected set (PR 308, ADR-775), rebuilt once and copied, so both sides use the same pits.**

## Winters and starts
The two outside-pick blocks (block 1 hides groups B, D, F; block 2 hides C, E, G), every hidden winter barred at Banff and
Parker in training. Random starts 41, 42 and 43 in both blocks, both sides: 12 trainings. Result = average over all six
trainings of a side; **no training is picked or dropped**. Same start number = a pair. Verdict read only when all 12 trainings
and the polish are done.

## Drawing polish (both sides, same method)
After training, each winner gets the 4-minute drawing-only search (drawing-retune tool, 18 drawing settings, physics fixed),
**on that winner's own training winters only**. The deciding reading is the polished one; the unpolished reading is shown
beside it.

## Pass marks (B minus W, mean over the six pairs, hidden winters, our score unless named)
| Line | Needed |
|---|---|
| Banff, weather only | **+1.0 or more** |
| Banff, from a pit | not below -0.3 |
| Parker Ridge, weather only and from a pit | each not below -1.0 |
| Published measure at Banff, weather only and from a pit | each not below 0.0 (not worse) |

All lines must hold. Ranges (90%) are shown by redrawing winter groups and starts; the winter group is the unit. The second
mark (past-experiments report) is shown beside and decides nothing. The storm-snow yardstick (top 40 cm density in storm
snow) is reported beside, for reading only.

## Additions allowed before the Mac runs start
Any near-miss that PASSES in the model-bank thread (tenth list item 4) before the first training starts may join side B,
fixed at its tested value, with a dated line below. Nothing is added after the first training starts.

## What a pass leads to
Not a merge. A pass makes B the candidate for the fourth blind-test freeze (item 5, Ben's card, he is told which before
freezing), and for a site version trained the same way. A fail closes the bundle for this winter; it goes to the spring
retrain plan as it stands.

## Known limits, before starting
- The eight rules and the April pair were designed on these open winters, so B is somewhat flattered even on hidden winters.
- Groups B to G have been looked at several times before (outside pick, shelved retrain, drawing retune).
- Six pairs: luck on the published measure is about 1.6-1.8 points per training, so its guard is read with its range.

## Dated lines
- 24 Dec ~14:05 UTC, before any training: the model-bank thread's near-miss results are about 5 hours away, so nothing is added to side B. Waiting would leave the Mac idle; the bundle is as listed above.
