# Test card (ADR-270), written before any training or score

```
Experiment:            Train for Banff without Parker's pits                  Date written (UTC): 2026-12-22 21:05
Question:              Does the model come out better at the Banff plots, on winters it never saw, when Parker Ridge's
                       pits take no part in its training? (Third list of 20, item 10.)
Why:                   pit-value-2026-12-22: choosing among saved versions with Parker pits alone gave a model 1.5 to 3
                       points worse at Banff. That was choosing, not a retrain. This is the retrain.
Change:                The fresh-hidden-winters recipe (DESIGN.md, 22 Dec) unchanged: plain start, 12 rounds of 12,
                       3 survivors, seed 21, weather-only 3-day forecasts, second opinion off in training. Differences:
                       1. No training area: Parker's pits do not score any version during training.
                       2. Parker's own two settings (snow_mult_park, sensor_scale_park) stay at their start values,
                          since nothing would judge them (ADR-172). So 63 settings are free, not 65.
                       3. The hardness fix (start and winner) is fitted on Banff pits only, so Parker's pits are out
                          of everything the model learns from.
Control:               The same recipe with Parker: Mac runs winner-d4416 (set C) and winner-d8823 (set B), rescored
                       beside the new winner on the same machine. Also shown: main model, best standard SNOWPACK.

Hidden winters:        Two trainings, one per set, each with its set hidden together:
                         set C = 2013-14, 2016-17, 2018-19 (draw 4416);  set B = 2009-10, 2017-18, 2021-22 (draw 8823).
Not used:              Draw 7561 judges nothing here (ordinary training data). 2026-27 blind, locked 2023-26: untouched.
Sites and modes:       Banff plots, from a pit and weather-only. One look per set (look 2 on each; Tak Falls was 1).

Main measure:          Our score, forecast by forecast against the control. Also the published (Herla) measure.
Pass mark:             DESIGN.md's Banff marks, on sets B + C together. All of:
                       - Banff, our score: ahead in both modes, 90% range above zero in at least one;
                       - Banff, published: 90% range not wholly below zero in either mode;
                       - ahead in at least 4 of the 6 hidden winters on Banff weather-only.
                       DESIGN.md's Parker guard (not more than 2 behind) is NOT applied: this model is not meant to
                       serve Parker, and its Parker settings were never trained. Parker (9 forecasts) is shown only.
Fails if:              Any one mark fails. Then Parker's pits stay in the training as now.
Shown, not judged:     - Parker, both modes.
                       - The new winner with the usual hardness fix (Banff + Parker pits), to see how much of any
                         difference is the fix and how much the training.
                       - Training-score path by round, both runs.
What a pass means:     That Parker's pits cost Banff in training. The site would then need separate Banff and Parker
                       settings, which is Ben's choice; a single rebuild trails today's main model by 2 to 5 points, so
                       a pass is a reason to leave Parker out of the next full Banff retrain, not a new site model.
What a tie means:      Parker's pits neither help nor hurt Banff; keep one model for both (simpler).
Known limits:          One seed per set. With about 245 Banff forecasts in the six winters a real gain under about
                       1.3 points cannot be told from luck. Without Parker each round scores about a third fewer
                       cases, so this run sees the same number of versions on fewer pits.
```
