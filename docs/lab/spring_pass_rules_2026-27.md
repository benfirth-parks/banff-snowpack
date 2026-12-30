# Spring 2027 pass rules: every check planned on the 2026-27 pits

Written 23 December 2026 (04:30 UTC), before the season's results are in. Research and decision support only, not
an avalanche forecast.

This is the one place that lists every check waiting for this winter's pits. For each it says which versions are
compared, which scores are official, what counts as a pass, and what a pass or a fail leads to. Nothing here was
scored to write it, and no 2026-27 pit or score file was opened.

## In short

- **Five checks can decide something.** They are the official blind result, the Parker Ridge spring switch, the
  regional deep slab reading, Tak Falls' snowfall setting, and the one look at the retrained model.
- **Everything else is "beside" or "for interest".** It is reported, but it cannot change the model on the strength
  of this winter's pits.
- **Official scores are the ones saved at the time**, wherever such scores exist. Re-scores with later weather are
  shown beside them, never instead.
- **Nothing is scored before 1 July 2027**, apart from the daily blind scoring that already runs by itself.
- **Three pass marks are new in this file**: Tak Falls snowfall (check 4), the Tak Falls plot setup (B6) and the
  retrain's one look (check 5). The other marks were already on record and are copied here unchanged.

## What had already been seen when this was written

A pass rule is only worth something if it was written before the answer was known. So, plainly:

- Two plot pits had been dug and scored: Bow Summit on 9 December and Goat's Eye on 11 December. On those two the
  frozen model was behind standard SNOWPACK on average. The official pass mark (ADR-271, 21 December) was written
  after those two scores were known, and it was not written in the frozen model's favour. Both pits count in the
  official result.
- On 13 December a study of false crusts at the base reported how some candidate fixes would have changed those two
  forecasts. Nothing was adopted from it.
- The regional map has been compared with this winter's 12 pits from the Drive folder, once as a midwinter report
  and once to check the open-slope facet fix (ADR-402). The map is not part of any deciding check below.
- No Simpson, Parker Ridge or Tak Falls pit from this winter had been scored.

## Rules that apply to every check

1. **Scores as issued.** Where a forecast was saved on the day it was made, the saved score is the official one.
   That covers the blind test (`archive/blind_test/2026-2027/scores.jsonl`) and the deep slab readings
   (`archive/region_live/2026-2027/deep_slab/`).
2. **Checks that have to be rerun.** A check of a setting that was never live (Parker switch, Tak Falls snowfall,
   the for-interest list, the retrain look) can't use saved scores. Its official result is the first complete run
   of its script on the closed pit set, with lab cases built under the usual time rules (each forecast sees only
   weather available at its issue time). A rerun is allowed only for a proven fault, and then both results are
   reported with the reason.
3. **Season close first.** Ben names the date. `snowagent lab spring close --season 2026-2027` fingerprints every
   pit, and the transcription audit (ADR-162) runs. No check below runs before the close, and `spring verify` must
   show the pit set unchanged when each one runs.
4. **Not before 1 July 2027.** Late pits and late filing would otherwise move the result.
5. **One look each.** Each check runs once, on versions and values named in this file. No other value is tried on
   these pits.
6. **Both measures.** Our own score (the mean per-forecast score, out of 100) decides, with the published research
   measure (Herla similarity) as a guard. A pit the published measure cannot read is left out of its average. A
   forecast that failed to run counts as 0. The "64 against 68" style numbers on the site's blind test panel add a
   bonus for running without errors and are not the official figures.
7. **Too few pits means no verdict.** Each check has a minimum number of pits. Below it the result is
   "inconclusive", whatever the sign, and nothing changes.
8. **Any change to the site still needs Ben's "merge".** A pass earns a merge ask, not a merge.
9. **Changes to this file** are allowed only before the season close, as dated lines at the bottom, with the
   reason, and never after looking at a score the change would affect.

## A. Checks that can decide something

### 1. Official blind result (the main one)

| | |
|---|---|
| Question | Does the model frozen on 3 December beat standard SNOWPACK on a winter nobody tuned on? |
| Versions | Frozen main model (`process_settle-991196ba50`, with the hardness fit it was frozen with) against the blind test's standard SNOWPACK, as stored since October |
| Pits | Bow Summit, Goat's Eye and Simpson plot pits dug after the freeze. Both forecast kinds count (next pit, and 72 hours) |
| Official scores | As issued, from the blind store. The re-score with real reanalysis weather is shown beside it |
| Minimum | 15 forecasts. Fewer is inconclusive |
| Pass | Ahead by 2.0 points or more on our score, more than half the forecasts won, and no more than 1.0 behind on the published measure |
| Fail | Behind by 2.0 or more on our score, or behind by 3.0 or more on the published measure with more than half lost |
| Otherwise | Tie. Keep the model and read nothing into it |
| A pass means | The claim "beats standard SNOWPACK on an untouched winter" can be made, on the research page and in the paper |
| A fail means | That claim is withdrawn from the page and the paper, and the retrain (check 5) is judged against SNOWPACK as well as the old model |
| Tool | `snowagent lab spring blind-final`, which refuses to run before 1 July and writes its result once |
| On record | ADR-261, ADR-271, ADR-291 |

Tak Falls became a live plot on 23 December, after the freeze. If the blind store holds Tak Falls forecasts they
are shown beside the result and do not count in it. That reading is new in this file.

### 2. Parker Ridge spring switch

| | |
|---|---|
| Question | In spring, starting from a pit, should Parker Ridge show standard SNOWPACK instead of the main model? |
| Versions | Best standard SNOWPACK (`1fdd0e82`) and the SNOWPACK-tuned agent Adriana (`754f6808`), each against the main model |
| Pits | Parker Ridge pits dug 1 March to 30 June 2027 |
| Official scores | One run of `snowagent lab parker-switch-check`, which refuses to run twice |
| Minimum | 5 spring pits. Fewer fails for want of pits and the switch stays off |
| Pass | Ahead of the main model on our score and on the published measure, and better in at least half the forecasts. If both pass, best standard SNOWPACK is used |
| A pass means | A merge ask to turn the switch on for Parker Ridge springs |
| A fail means | The switch stays off. Pooling with 2027-28 pits would be a new decision for Ben |
| On record | ADR-239 |

### 3. Regional deep slab reading

| | |
|---|---|
| Question | Does the daily regional deep slab number rank the days the bulletin called deep persistent slabs "likely" or higher? |
| Official scores | Each day's reading as saved that day, against this winter's Banff-Yoho-Kootenay bulletins. Scored once, with the 1 July batch |
| Measure | The share of spots at 6 or more points (the measure it was built on) |
| Holds up | Ranking of 0.70 or more |
| Fails | Under 0.60. Between the two is "not proven" |
| A pass means | The number keeps its place on the deep slab page, and its percentages can be refitted with this winter added |
| A fail means | The page says it did not hold up on a new winter, and the number is shown as words only or removed, on Ben's choice |
| On record | ADR-263. This check uses bulletins, not pits |

### 4. Tak Falls snowfall setting (pass mark new in this file)

Background: on past winters, raising Tak Falls' snowfall from 0.956 to 1.30 times the weather data scored better,
but the required rain gauge check failed, so it was not adopted. This winter's Tak Falls pits are the outside
check.

| | |
|---|---|
| Question | Is the main model better at Tak Falls with snowfall at 1.30 than at today's 0.956? |
| Versions | The site's main model as it stands at the season close, run twice, differing only in that one number. No other value is tried |
| Pits | Tak Falls plot pits dug this winter |
| Official scores | One rerun (rule 2), from a pit and on weather alone, both measures |
| Minimum | 5 pits. Fewer is inconclusive |
| Pass, all four needed | (a) On weather alone, ahead by 2.0 or more on our score with more than half the forecasts better. (b) On weather alone, no more than 1.0 behind on the published measure. (c) From a pit, no more than 0.5 behind on either measure. (d) The model's snow depth on the pit days is closer to the pits' measured depth, on average, than with 0.956 |
| Why (d) | It replaces the gauge check with something measured at the plot. A higher score with a worse depth would mean the setting is covering for another fault, such as snow settling too fast |
| A pass means | A merge ask to set Tak Falls' snowfall to 1.30 on the site. The value is not carried to any other plot |
| A fail or tie means | It stays at 0.956 and the question is closed. 1.40 and other values are not tried on these pits |
| On record | The check itself: ADR-382 follow-up and the after-season plan. The pass mark: here |

### 5. The retrained model's one look (pass mark new in this file)

Background: after the official result, the main recipe is retrained on every winter up to 2025-26, with this winter
still held out. This winter's pits then test that retrained model once. Only afterwards does this winter join
training (step two).

| | |
|---|---|
| Question | Does the retrained model beat what we have now, on a winter neither was trained on? |
| Versions | The step-one winner (picked by random winter draws only) against two comparisons: the frozen 3 December model, and the site's main model as it stands at the season close. Best standard SNOWPACK and "copy the last pit" are shown beside |
| Pits | Bow Summit, Goat's Eye and Simpson, lab cases built with this winter's reanalysis weather |
| Official scores | One rerun (rule 2), written on a test card first with these marks copied in |
| Minimum | 15 forecasts from a pit. Fewer is a hint only |
| Pass, against both comparisons | From a pit: ahead by 1.0 or more on our score with more than half the differing forecasts better, and no more than 1.0 behind on the published measure. On weather alone: no more than 1.0 behind on our score |
| Fail | Behind either comparison by 1.0 or more on our score from a pit, or by 2.0 or more on the published measure |
| Otherwise | Tie |
| A pass means | The promotion check runs, then step two (same recipe, this winter added, nothing re-picked), then a merge ask |
| A fail or tie means | The site's main model stays. Step two still runs so the training data grows, but its result does not go on the site this year. Next winter's blind test judges the model as it is |
| Why 1.0, not 2.0 | The two models are close relatives, so their scores move together and a smaller gap is meaningful. Against SNOWPACK the gap has to be larger because the models differ far more forecast to forecast |
| On record | The check itself: ADR-291 and the after-season plan. The pass mark and the second comparison: here |

## B. Shown beside the official result (decide nothing)

These are reported in the same spring write-up. None has a pass mark and none can change the model.

| # | What | Scores used | Note |
|---|---|---|---|
| B1 | Blind result re-scored with real reanalysis weather | Re-score | Explains how much the stand-in weather cost. Needs Ben's go before the blind cases are rebuilt (already agreed as a step, ADR-234) |
| B2 | Standard SNOWPACK with sensors and the new-snow check, frozen 25 October | As issued | Beside check 1 |
| B3 | Hesh Bucco, frozen 21 October | As issued | Beside check 1 |
| B4 | SnowpackBC outside forecasts (station and gridded) | As issued | ADR-112 |
| B5 | Standard SNOWPACK on 2.5 km forecast weather | As issued | ADR-116 |
| B6 | Tak Falls plot setup: main model against best standard SNOWPACK at Tak Falls | One rerun, both measures, at least 5 pits | First clean check of the as-measured temperature setup (ADR-353). **Reading written now:** if the main model is 3.0 or more behind on the published measure with more than half the forecasts lost, the Tak Falls page is labelled "not yet shown to beat SNOWPACK here" and the setup is reopened on past winters. Any other outcome changes nothing |
| B7 | The site's main model as it ran each day, against the frozen 3 December model | As issued where saved | Shows what December's later changes did. It decides nothing, because those changes were not frozen |
| B8 | Regional map against this winter's pits and public reports | The map's saved daily profiles | ADR-262. Weekly, check only |
| B9 | Other Parks pits this winter, and the map's saved daily numbers, if those two list items are built | As saved | Check only, never training |
| B10 | Site extras fitted on past winters: per-layer confidence, hardness range, "what changed since the last pit", map reliability, chance of a big snow day | As shown on the site | Report how often each was right this winter. Refit only after this winter joins training |
| B11 | Any model frozen with the two freezes still unused | As issued, on pits dug after its freeze | Beside check 1, never official |

## C. For interest only (the ideas "waiting for spring pits")

These are past ideas that tied or lost on past winters and were parked with a note to look again this spring. The
21 December outside audit counted about ten and warned that with that many, one or two will look like winners by
luck. So:

- They run **once, together, in one batch**, with the values below and no others.
- They are reported **in one table**, with the number of pits and the count of ideas tried printed above it.
- **None can change the model on this winter's pits alone.** The most one can earn is a fresh test: if it is 3.0 or
  more ahead on both measures with at least 5 pits, it gets a new test card on past winters with newly drawn hidden
  winters, and if it passes that, a place in the 2027-28 blind test.
- An idea not on this list, or a value not on this list, needs a dated line at the bottom of this file before the
  season close. After the close the list is shut.

| # | Idea | Fixed version | Pits | On record |
|---|---|---|---|---|
| C1 | Less heat from warm, calm air | Damping 5 (`col_turb_stable_b` = 5) | Parker Ridge, spring | ADR-233 |
| C2 | That plus tree shelter from wind | Damping 5 with wind at 0.3 (`turb_wind_park` = 0.3) | Parker Ridge, spring | ADR-238 |
| C3 | Wet facets turn to melt forms more slowly | `col_wet_mf_fc_mult` = 10 | Parker Ridge, spring | ADR-233 |
| C4 | Meltwater stops at frozen crusts | Full stop (`col_crust_barrier` on) | Parker Ridge and Banff plots, spring | ADR-229 |
| C5 | Softer version of C4 | Half of the stopped water runs off (`col_crust_drain_frac` = 0.5) | Parker Ridge and Banff plots, spring | ADR-230 |
| C6 | Melt forms keep their form in a warm pack | `col_mf_facet_mult` = 4 while the pack is -4 °C or warmer | All plots, March to June | ADR-236 |
| C7 | Small buried hoar from a pit stays hoar when deep | `proc_pitsh_keep_deep_m` = 0.6 | All plots, from a pit | ADR-266 |
| C8 | The pit "second opinion" rule, now on the site | Site model with it (`7ab692eacb`) against without it (`ce78241e6f`) | All plots, from a pit | ADR-267 |

Each idea is compared with the site's main model as it stands at the season close, both measures, from a pit and
on weather alone. The Parker Ridge switch (the audit's items 6 and 7) is check 2 above, with its own rule.

## Order of the looks

The order matters because each step may only use pits that no later-judged model has learned from.

**Now until the season ends**

1. Daily blind scoring carries on by itself and only adds rows. Nobody uses those rows to choose between versions.
2. Midwinter reports may describe how the model is doing. They may not compare candidate fixes on this winter's
   pits.
3. This winter's reanalysis weather is fetched monthly. It is weather only.

**After the last pit (May or June)**

4. Ben names the season close. Pits are fingerprinted and the transcription audit runs.
5. The for-interest list (C) is shut.

**On or after 1 July 2027, in this order**

6. Check 1, the official blind result, with B2 to B5 beside it. Reported to Ben as pass, tie, fail or inconclusive
   before anything else is scored.
7. Checks 2, 3 and 4 and B6. Each is fixed in advance, so their order among themselves does not matter.
8. Lab cases for this winter are built with reanalysis weather, the leak checks run, and B1 and B7 are reported.
9. The for-interest batch (C), once.
10. Baselines on this winter (today's main model, best standard SNOWPACK, copy the last pit).
11. Step-one retrain with this winter held out, then check 5, its one look.
12. Promotion check, only if check 5 passed.
13. Step two: this winter joins training. From this point no further look at 2026-27 can count as a test.
14. Before mid-October 2027: pass marks for 2027-28 are written, then the models are frozen for the new blind test.

## What may not happen

- No training, tuning or picking on a 2026-27 pit before step 13 (Ben, 11 December 2026).
- No second run of a check because the first was disappointing.
- No new measure, subset or pass mark chosen after seeing a result. Anything found that way is "for interest".
- No claim on the research page or in the paper that uses a B or C result as proof.
- No re-score replacing an as-issued score.

## What is new here and what was already on record

| Item | Status |
|---|---|
| Check 1 pass mark, as-issued scoring, one official result | Already on record (ADR-261, ADR-271) |
| Check 2 | Already on record (ADR-239) |
| Check 3 | Already on record (ADR-263) |
| Two-step retrain and its order | Already chosen by Ben (22 December; ADR-291) |
| Check 4 pass mark | **New here** |
| Check 5 pass mark, and the second comparison against the site model at the close | **New here** |
| B6 reading for the Tak Falls setup | **New here** |
| Tak Falls forecasts left out of check 1 | **New here** (a reading of "Banff plots at the freeze") |
| For-interest batch rules and the fixed versions in C | **New here**, following the audit's suggestion |
| Rule 2 (what is official when a check must be rerun) | **New here** |
| What a pass or a fail leads to in checks 1 and 3 | **New here** |

## Changes after writing

(dated lines only)

- 2026-12-23: B9 (other Parks pits) is now a weekly check. Rules in
  `lab/analysis/other-parks-pits-2026-27/test-card.md`: pits not dug at a study plot, against the regional map as
  published before the pit was dug, first result kept, no conclusion under 10 pits. It still decides nothing. Reason:
  the list item was built. The three pits so far had already been seen in the daily region check.
- 2026-12-23 17:05 UTC. B8 and B9: the regional map's official record is the first run of each UTC day kept in
  `archive/region_live/2026-2027/issued/` (ADR-470, PR 283), complete from 7 December 2026. Earlier days and any later
  rerun are shown beside it, never instead. Reason: that archive did not exist when this file was written; no score
  was looked at to make this change.
- 2026-12-24 05:05 UTC. New check beside the others, on Ben's card of 24 December: a season outlook saved unseen on
  1 February 2027 (snow depth range and weak-base chance to 15 April), scored once on the full pits of 22 February to
  15 April at the four older plots. Rules and marks in
  `lab/analysis/season-outlook-2026-12-24/feb-2027/test-card.md`. It cannot change the model or any other check; a pass
  earns one question to Ben about showing the outlook next winter. Reason: the 1 February start met its marks on past
  winters but was not the deciding start date. No 2026-27 pit or score was read to write it.
- 2026-12-25. B11: one of the two unused freezes was used today, 15:19:42 UTC: `process_settle-eca70207d4`, the main model of 24 December with
  Hedstrom new-snow density, the grain blend and the new layer drawing (ADR-801). As issued, on Bow Summit, Goat's Eye and Simpson pits dug
  after that time, beside check 1, never official. No 2026-27 pit or score was read to choose it. One freeze is left.
- 2026-12-29. The site's main model draws its layers in a new way from the day ADR-960 is merged (`3972524578`; until then `4a58533d4e`): names
  and edges chosen together, the simulated snow unchanged. What that does here: **Check 1** is not touched; its two versions are frozen. **Checks 4
  and 5, B6 and C1 to C7** compare with, or run on, "the site's main model at the season close", which now has the new drawing on both sides of
  checks 4, B6 (our side) and C; in check 5 the retrained model is drawn the same way, so that the two differ in training only. No mark moves.
  **Check 2** reads the main model with the new drawing. **B7** has this date as one more change in the live model. **C9** (its line is in the
  project-folder copy) keeps its question by comparing with the model before the switch, `4a58533d4e`, and the 25 December entry. **Check 3** and
  the July instability test are not touched: the regional spots keep the old drawing, and the instability numbers read the snow before it is drawn.
  Reason: the owner's yes to the new drawing. No 2026-27 score was used to choose it.
- 2026-12-29, second line. From the day ADR-961 is merged the site's main model (`dab696a510`; until then `3972524578`) draws fewer thin crusts from a pit at the Banff plots. As in the line above: **B7** has one
  more change in the live model, **checks 4 and 5, B6 and C1 to C7** use the model at the close with this rule on both sides, **check 1, check 3, C9** and the July test are not touched. No mark moves. No 2026-27
  score was used to choose it.
