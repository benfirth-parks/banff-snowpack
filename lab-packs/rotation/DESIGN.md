# Testing the model on every past winter: design and cost (written before any training)

Research and decision support only, not an avalanche forecast.

22 Dec 2026. Third list, item 2: "Rotate the hidden winters so every past winter gets tested, enough to detect a 1-point gain."

## The idea

Rebuild the model several times. Each time a different group of winters is hidden from training, and the rebuilt model is scored only on the winters it never saw. Once every open winter has been hidden once, we have about 870 Banff forecasts that were each made by a model that never saw that winter. A new idea is then judged by repeating the rebuilds with the idea switched on and comparing forecast by forecast.

"Open winters" are the 26 winters from 1997-98 to 2022-23. The locked winters 2023-26 and this winter's pits are never used here.

## The folds (draw.json, fixed 22 Dec before any training on D to G)

| Fold | Hidden winters | Banff pits / forecasts | Parker pits / forecasts | Baseline |
|---|---|---|---|---|
| A (draw 7561) | 2015-16, 2019-20, 2020-21 | 63 / 117 | 11 / 20 | done; has judged 10+ versions |
| B (draw 8823) | 2009-10, 2017-18, 2021-22 | 59 / 110 | 5 / 8 | done |
| C (draw 4416) | 2013-14, 2016-17, 2018-19 | 52 / 96 | 1 / 1 | done |
| D (draw 7493) | 2001-02, 2003-04, 2008-09, 2011-12, 2022-23 | 96 / 181 | 39 / 73 | to train; has judged 1 version |
| E (draw 6967) | 1999-00, 2000-01, 2006-07, 2012-13 | 83 / about 155 | 19 / about 35 | to train |
| F (draw 6967) | 1998-99, 2007-08, 2010-11, 2014-15 | 65 / about 120 | 11 / about 20 | to train |
| G (draw 6967) | 1997-98, 2002-03, 2004-05, 2005-06 | 50 / about 93 | 24 / about 45 | to train |
| **All** | 26 winters | **468 / about 870** | **110 / about 200** | 3 of 7 done |

- A pit gives two forecasts (3 days ahead and "next pit"). They share the same pit, so they are not two independent tests.
- D keeps the five winters the learned-physics test already used as its hidden set, so no winter is hidden twice.
- E, F and G split the 12 winters never hidden before, by a random draw (number 6967). They are all older winters run on ERA5 weather. The newer station winters are all in A to D.
- Hiding four or five winters at once costs the baseline little: the pit-value study found Banff scores flat once training has more than about 40 pits.

## Recipe (unchanged from the three baselines already made)

Plain column start, 65 settings free, hardness fix refitted without the hidden winters, weather-only 3-day forecasts, Parker pits in training, 12 rounds of 12 versions, 3 survivors, seed 21, pit second-opinion rule off in training. Scored from the last pit and weather-only, on our score and the published (Herla) measure, against the main model, plain SNOWPACK, best SNOWPACK and copy-the-last-pit.

## What size of gain it can detect (Banff, our score, weather-only)

"Detect" means an 80% chance that the 90% range sits clear of zero.

Measured on the stored fresh-winter scores (sets B + C, 206 forecasts on 111 pits):
- Two separately trained models differ by about 10.7 points per forecast (scatter), more than the 7.9 between near-copies inside one training run that the pit-value estimate used.
- The two forecasts for one pit move together (correlation 0.6 to 0.8), so the honest count is pits, not forecasts. This widens the range by about 1.2 times.
- Winters also move together a little (range another 1.05 to 1.5 times wider; only 6 winters, so this is rough).

| Test set | Pits / forecasts | Smallest gain that shows: a small change to one model | ...a separately retrained model |
|---|---|---|---|
| B + C (today's yardstick) | 111 / 206 | about 1.7 | about 2.2 |
| A + B + C | 174 / 323 | about 1.3 | about 1.8 |
| Full rotation, 7 folds | 468 / about 870 | about 0.8 | about 1.1 |
| Parker, full rotation | 110 / about 200 | about 1.7 | about 2.3 |

If winters move together as much as the rough estimate suggests, the full-rotation figures become about 1.0 and 1.4.

**Not yet measured: training luck.** Two rebuilds of the same recipe with a different random seed will not score the same. Every comparison of retrained models so far has used one seed per side, so we do not know how much of a 1 to 2 point difference is luck. The rotation averages this luck over 7 rebuilds, but it has to be measured once: two more rebuilds of fold C with seeds 22 and 23.

## Cost

- **Baselines still to train:** 4 (D, E, F, G).
  - On the Mac: about 2 h 20 min training plus about 50 min scoring each, so about 12 to 13 h in all.
  - In the cloud: about 6 to 9.5 h training each plus scoring, one at a time.
- **Training luck:** 2 rebuilds of fold C, about 5 h on the Mac (winner scored only).
- **Each later idea, judged on the full rotation:** 7 rebuilds, about 16 h of Mac training plus about 2 h scoring. To keep that affordable, ideas are judged in two stages: first on B + C (2 rebuilds, about 5 h), and only an idea that is ahead there goes on to the other folds.

## Rules, fixed now

1. One look per idea per fold. An idea picked because it won on a fold is not scored on that fold again; fold A is left out of the verdict for anything that was picked on it.
2. A fold is retired as a picker after 10 ideas, as A was.
3. Full-rotation pass mark for an idea against the baseline, forecast by forecast, pits as the unit: Banff ahead on our score in both modes with the 90% range above zero in at least one; published measure not behind; Parker not more than 1 point behind; ahead in at least 15 of the 25 Banff winters weather-only.
4. Baseline sanity on each new fold: the baseline must beat best SNOWPACK on Banff weather-only with the range above zero, or the fold is reported as not usable.
5. First result of the rotation itself: a table of all 26 winters, each scored by a model that never saw it, against both SNOWPACKs and copy-the-last-pit.
