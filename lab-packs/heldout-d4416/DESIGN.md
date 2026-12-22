# Fresh hidden winters: baseline retrain (draw 4416), written before any training

Research and decision support only, not an avalanche forecast.

**Why:** the hidden winters of draw 7561 (2015-16, 2019-20, 2020-21) have now judged more than 10 versions. Any winner picked on them needs a recheck on winters that have judged nothing.

**Hidden winters (set C):** 2013-14, 2016-17 and 2018-19. See draw.json, fixed at 16:24 UTC on 22 Dec, before any training.
- They are disjoint from draw 7561, from draw 8823 (2009-10, 2017-18, 2021-22) and from the learned-physics thread's set (2001-02, 2003-04, 2008-09, 2011-12, 2022-23).
- Draw 8823 already has a baseline from the same recipe (21-22 Dec). It becomes **set B**: its winner is rescored here in all settings, so winners can be rechecked on six fresh winters (B + C).

**Recipe:** today's rebuild recipe, unchanged from the 21 Dec checks.
- Plain column start, with 65 settings free.
- Hardness fix refitted without the hidden winters.
- Weather-only 3-day forecasts, with Parker pits in training.
- 12 rounds of 12 versions, 3 survivors, seed 21.
- Locked winters 2023-26 and this winter are kept out.
- The pit second-opinion rule is off in training. The baseline is scored with the rule off and on.

**Scoring** (after the winner's hardness fix is refitted without the hidden winters):
- Every Banff and Parker forecast in the hidden winters.
- From the last pit and weather-only.
- On our score and the published (Herla) measure.
- Against the main model, plain SNOWPACK, best SNOWPACK and copy-the-last-pit.

**Pass marks, fixed now**
1. *Baseline sanity:* the baseline must beat best SNOWPACK on Banff weather-only on our score, with the 90% range above zero. If it doesn't, the set is not a usable yardstick and I say so.
2. *For any later winner rechecked on set B + C* (trained with the same winters hidden, same rounds and seed). It passes only if all of these hold against this baseline, forecast by forecast:
   - **Banff, our score:** ahead in both modes, with the 90% range above zero in at least one.
   - **Banff, published measure:** not behind (the 90% range not wholly below zero) in either mode.
   - **Parker:** not more than 2 points behind in either mode.
   - **Winters:** ahead of the baseline in at least 4 of the 6 hidden winters on Banff weather-only.

   A winner that passes on 7561 but fails here is not adopted.
3. Each candidate gets one look at these winters. Once 10 versions have been judged on a set, it is retired like 7561.
