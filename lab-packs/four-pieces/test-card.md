# Test card: fresh trainings with all four pieces on from the start, 25 Dec 2026 (Banff time), before any training here

Research and decision support only, not an avalanche forecast. The locked winters (2023-26) and this winter's pits (2026-27, blind test) are
never loaded, trained on or scored. The site model and the frozen blind-test entry do not change.

## The question
The fourth blind-test entry has Hedstrom new-snow density, the eight ADR-680 rules, the steady grain blend and the layer cuts. The blend and
the cuts were only ever switched on in models already trained. Is a model better when it is trained with all four on from round 1?

## Arms (all scored with one code version, main 4fe869df; the pit second-opinion rule on, at the site's values, in every arm)
- **Q**: 12 new trainings. The pieces retrain recipe (plain start, same 65 free settings, 60 rounds of 12, 3 kept) with all four pieces fixed on.
- **WS**: the 12 finished plain trainings (W) of the same blocks and starts, with all four pieces switched on afterwards.
- **W0**: the same 12 as trained, no pieces. **PS**: the 12 finished P trainings (Hedstrom and the rules trained in), blend and cuts switched on.
- Blocks 1 and 2 (hidden winters: groups B, D, F and C, E, G), starts 41 to 46. None is dropped or replaced. Verdict only when all are done.
- Each arm's hardness fix is refitted on its own drawing, without the hidden winters, so Q and WS differ only in how they were trained.

## Keeping hidden winters out
- Layer cuts: the usual-thickness table is refitted for each block without its hidden winters, and used in training and scoring.
- Grain blend: every past forecast is read only by the 3 of 21 networks that had that forecast's own winter left out.
- **A leak that stays:** in training, those 3 networks had seen pits of the block's hidden winters (each network left out one group, not three).
  They pass on nothing but grain corrections on training winters, so the effect on 65 settings should be very small, but it can only
  help Q and not WS. New networks would be needed to remove it. A pass by a small margin has to be read with this in mind.

## Pass marks (mean over 12 pairs, hidden winters)
**1. The recipe: Q minus W0.** All must hold.
| Line | Needed |
|---|---|
| Banff, our score, weather only | +1.0 |
| Banff, our score, from a pit | +0.5 |
| Banff, published score, weather only and from a pit | each +0.5 |
| Parker Ridge, our score, weather only and from a pit (guard) | each not below -1.0 |

**2. From the start against switched on: Q minus WS.** Mean of the four Banff numbers (both scores, both modes) at least +0.5, and none of the
four below -0.5. A mean between -0.5 and +0.5 is a tie: training from the start is then not worth its night.

**3. The Banff published pick, among the six Q trainings of a block.** For each hidden group in turn, the training with the best published Banff
weather-only score on the block's other two groups is taken, against the one with the best training score. Averaged over every five of the six.
Parker keeps the snowfall setting (`snow_mult_park`) of the training picked by training score. Needed: published Banff weather only +0.5, no other Banff
number below -0.5, Parker our score not below -0.5 in either mode.

90% ranges redraw winters and starts. Also shown, deciding nothing: each Banff plot, Q minus PS, Parker's published score.

## What it leads to
- 1 and 2 both pass: "train with everything on" becomes the recipe proposed for the next full training. Ben decides; nothing changes by itself.
- 1 passes, 2 does not: the pieces hold up, but switching them on afterwards is as good. The frozen entry's way of building stands.
- 1 fails: said plainly, and the frozen entry has one more result against it.

## Known before starting
- The P, W and B results of 25 December are known to the author, and the switched-on gains reported by others. No Q, WS, W0 or PS score of this
  test has been seen.
- These winters have been looked at many times, and the pieces were designed on them. Only this winter's pits are fresh.
- With the layer cuts on, the four free joining settings do nothing (`hardness_merge_tol`, `col_facet_max_m`, `col_melt_merge_m`,
  `col_base_merge_frac`), so Q really searches 61 settings.
- Two from-scratch trainings differ by about 1.35 (ours) and 3.3 (published) in one hidden group.
