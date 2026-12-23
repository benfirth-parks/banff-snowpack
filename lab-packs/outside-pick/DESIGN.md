# Pick the winner on winters none of the versions trained on: design and test card

Research and decision support only, not an avalanche forecast.

Eighth list, item 9. Written 23 Dec 2026, 17:45 UTC (10:45 AM Edmonton). **Version 2, 20:00 UTC (1:00 PM Edmonton), still before any training or scoring for this test.** Changes in version 2: 20 trainings instead of 10, because the model code is now much faster; the corrected lab wind; today's rules in the starting model. The pass marks are the same. Once the first training starts, this file may only gain dated lines at the bottom.

## The question

Training the same recipe twice with a different random start gives models that differ by several points. Today, when several runs are made, the one with the best score on its own training winters is kept. This test asks two things:

1. **Does choosing among several runs on kept-out winters give a better model than a single run?**
2. **Is that choice better than choosing on the training score?**

## What we already know (stored scores, no new runs)

Three rebuilds of one recipe exist with the same three winters hidden (set C, seeds 21, 22, 23). Banff, weather only, our score, averaged by pit (52 pits):

| Run | Training score | Hidden winters | 2013-14 | 2016-17 | 2018-19 |
|---|---|---|---|---|---|
| Seed 21 | 62.0 | 63.1 | 65.0 | 61.5 | 62.5 |
| Seed 22 | 60.0 | 58.7 | 60.2 | 56.4 | 59.7 |
| Seed 23 | 58.7 | 60.9 | 63.3 | 56.8 | 62.8 |

- **Luck has a typical size of about 2 points** (one standard deviation between runs, after taking out pit scatter). This rests on three runs, so it is rough.
- **The lucky run is lucky in every winter.** No sign that a run is good in one winter and poor in the next. That is what makes choosing on other winters possible.
- **Rehearsal:** choose on two of the three winters, test on the third. Seed 21 is chosen every time and scores 2.2 above the average run. **The training score also chooses seed 21 every time**, so this says nothing about which way of choosing is better. The training score did put the other two in the wrong order.
- **Runs that start from the finished site model barely differ.** The 12 December retrain (seeds 111 to 113) ended within 0.2 points of each other on past winters at Banff, weather only. There is almost nothing to choose between there. This method can only pay off for training from scratch, or from a much less finished model.

## The runs

- **20 trainings:** seeds 41 to 50 in each of two blocks. All winters of a block are hidden from all ten runs of that block.

| Block | Hidden groups (from the winter rotation) | Banff pits hidden |
|---|---|---|
| 1 | B (2009-10, 2017-18, 2021-22), D (2001-02, 2003-04, 2008-09, 2011-12, 2022-23), F (1998-99, 2007-08, 2010-11, 2014-15) | 220 |
| 2 | C (2013-14, 2016-17, 2018-19), E (1999-00, 2000-01, 2006-07, 2012-13), G (1997-98, 2002-03, 2004-05, 2005-06) | about 185 |

- **Each group takes a turn as the test.** The run with the best score on the block's other two groups is chosen, then scored on the third. The winters that choose never score the choice. This gives six tests on about 405 pits.
- **The method tested is still "train five, keep one".** With ten runs a block there are 252 different sets of five. The result is the average over all of them, so one lucky or unlucky five does not decide the test. This is worked out exactly, not by drawing sets.
- **Group A (2015-16, 2019-20, 2020-21) is not used.** It has judged more than ten versions. It stays in training.
- **Never used anywhere:** locked winters 2023-26 and this winter's pits.
- **Recipe:** plain start, 65 settings free, 12 rounds of 12 versions, 3 kept each round, weather-only 3-day forecasts, Parker pits in training, pit second-opinion rule off in training, hardness correction refitted for each run without the block's winters. The code and lab weather are main once the plot-level wind change (293) is in, the same for all 20 runs. The starting model has the site's current on/off choices for the rules changed on 23 December: wind packing, surface hoar growth and fast faceting on wet snow off (they stay free to come back), and the hardness step under facet layers kept.
- **Hiding this much costs little at Banff:** the pit-value study found that past about 40 pits, more pits for choosing settings add nothing measurable there. These models are for testing the method and are not candidates for the site.

## How the choice is made (fixed)

- **Outside choice:** highest average on Banff pits in the two choosing groups, weather only, our score, after the hardness correction. Nothing else enters.
- **Training choice (today's way):** highest final training score among the same five runs.
- **Average run:** the average of all runs in the block. This is what one run gives you with ordinary luck.

## Test card

Banff, weather only, our score, unless stated. Pits are the unit. Ranges come from redrawing whole winters and choosing again.

| # | Mark | Needed |
|---|---|---|
| 1 | Outside choice against the average run | At least +1.0, 90% range above zero, and ahead in both blocks |
| 2 | Published measure (weather only and from a pit) and our score from a pit, against the average run | None worse than -0.5 |
| 3 | Parker, our score, both modes, against the average run | Not more than 1 point behind |
| 4 | Outside choice against the training choice | At least +0.5, and not behind in either block |

**What each result means, fixed now:**

- **1, 2, 3 and 4 all met:** from-scratch rebuilds train five runs and choose on kept-out winters.
- **1, 2 and 3 met, 4 not:** training several runs pays, but keep choosing on the training score. It needs no winters held back. If the training choice itself is not at least +1.0 above the average run with its range above zero, that is said plainly and nothing is adopted.
- **1, 2 or 3 not met:** no gain shown. The method is dropped.

A pass changes how we train, not the site. It gives no merge ask by itself.

## How sure the test can be

From 200 made-up tests per line, using the measured pit scatter (6.5 points) and ten runs a block:

| If the truth is | Mark 1 met | Mark 4 met |
|---|---|---|
| Runs do not really differ | 0% | 8% |
| Runs differ by 1 point (typical), training score half-tracks quality | 53% | 32% |
| Runs differ by 2 points, training score says nothing | 100% | 98% |
| Runs differ by 2 points, training score half-tracks quality | 100% | 74% |
| Runs differ by 2 points, training score tracks quality closely | 100% | 28% |

- **Question 1 gets a clear answer** if luck is as large as set C suggests. The expected gain is about 2.3 points over one ordinary run.
- **Question 2 is harder.** Both ways choose among the same five runs and often agree. Missing mark 4 means "not shown to be better", not "worse". The 8% false-pass chance is accepted because both ways choose from the same runs, so a wrong switch costs little.
- With five runs a block, as in version 1, mark 4 would be met about 50% of the time in the half-tracking case instead of 74%.

## Limits

- The rules inside the model were designed with all these winters in view. That lifts all runs alike, so it should not affect which one is chosen.
- There are only two blocks of ten runs. The ranges cover pits and winters, not the luck of having drawn these particular runs. The "both blocks" condition is the guard for that.
- This is one look at groups B to G. It counts as one on their tally.

## Fit with the final retrain

That retrain is likely to be skipped or moved to spring (its own thread, with Ben). This test does not depend on it. If it runs, its last step can stay as it is: its runs start from the finished site model and end almost identical, so there is little to choose between.

## Before run 1

1. The faster model code (291) is merged. Its bit-for-bit matching check has not been run on the Mac yet, so that comes first. If it fails, nothing trains.
2. The plot-level wind change (293) is merged, and the lab weather and cases are rebuilt with it in a separate copy, so no other run is disturbed.
3. **Leak check before round 1 of every run:** the run stops if any hidden, locked or current-winter pit is in its Banff or Parker training list. Group G's first rebuild was spoiled because Banff has no 2002-03 pits, so Parker's 2002-03 pits were not barred. Here every hidden winter is barred at Parker by name.
4. Ben approves the Mac runs.

## Cost

Not timed yet. The compiled code scored 12 versions about 19 times faster in the cloud, but a full training has not been timed, and the refits and scoring around it gain less. **My estimate is 15 to 30 minutes a run, so 5 to 10 Mac hours for all 20.** Run 1 is timed first, on its own; only its time is looked at. The chain is unattended and can resume, and no score is opened until all 20 are done.

## Files

- blocks.json: the split, seeds and run order.
- scripts/judge.py: the choosing and scoring, written before any run. It runs the rehearsal and the made-up tests above.
- mac/: what runs on the Mac (prepare.py, train.py, chain.sh, table.py). Not yet tried on real data; run 1 is its first real test.
- set-c-rehearsal.txt, power.txt: their output.
