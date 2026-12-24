# Experiment log (ADR-270)

Every model experiment, adopted or not, one row each. This is the project's single experiment record: check it before
proposing a test, so nothing is tested twice, and add your row when an experiment ends, win or lose. Fill in a test
card (`docs/lab/test_card.md`) before it starts. The first table runs from 1 Dec 2026; the second covers 2 Oct to
1 Dec 2026 and was filled in afterwards from `docs/decisions.md`, `docs/changelog.md` and the dated reports, so its
rows are shorter and none had a test card.

How to read it:
- **Open** = the practice winters. **Draws** = three random sets of practice winters, fixed before scoring, held out
  in turn. **Held-out draw 7561** = the rebuild recipe of 21 Dec: the model is rebuilt from a plain start with
  2015-16, 2019-20 and 2020-21 kept out together. Those three winters have now judged more than ten comparisons, so
  treat a narrow win on them with care. **Locked** = the 2023-24 to 2025-26 check winters. These have been looked at
  more than 35 times, so they are a strict check, not an untouched test. **Blind** = 2026-27, never tuned on.
- **Ours** = the lab score. **Published** = the Herla similarity measure (R package `sarp.snowprofile`), shown but
  never used to pick.
- Two numbers split by a slash are "from a pit / weather-only" unless the row says otherwise.
- Reports are under `lab/analysis/` in the project folder.
- An ADR number followed by a word in brackets was used by more than one unmerged branch; the word says which.

How to add a row (so each experiment can be reported in full later):
- Add the row on your branch as part of the experiment's last commit. One row per question, not per variant.
- If the branch will not be merged (most losing tests), also save a note at
  `lab/analysis/experiment-log-inbox/<date>-<short-name>.md` in the project folder with the same row and these
  lines: branch and commit, model version it started from, winters and cases used, the pass mark written before
  scoring, the numbers on both measures, compute time, and the report folder. Rows in the inbox are copied here in
  the next log update.
- Say "tie" when the change is inside chance (under about half a point on the open winters, about 2 points on three
  held-out winters). Do not leave a failed or unfinished test out: write "not run", "stopped" or "running".

## From 1 December 2026

| Date | ADR | Question | How judged | Result | Adopted? | Report |
|---|---|---|---|---|---|---|
| 2026-12-02 | 175, 176 | Correct ERA5's cold bias (temperature, snowfall, wind) at the plots | Open + two retrains | Ties or loses against the main model | No | local-weather-2026-12-02 |
| 2026-12-02 | 177 | Hardness fix on the weather-only model | Draws | Passed | **Yes** (site) | hardness-on-main-2026-12-02 |
| 2026-12-03 | 178 | Parker snowfall factor 1.3 | Draws | Passed | **Yes** (site) | parker-hide-retrain-2026-12-02 |
| 2026-12-03 | 179, 180 | Facets and warm snow settle more slowly | Open, draws | Tie | No | facet-settling-2026-12-03 |
| 2026-12-05 | 188, 190 | Weak-layer rules: facets persist, slow faceting; April melt rules | Open, draws | Passed | **Yes** (site) | weak-layer-rules-2026-12-05, april-melt-2026-12-05 |
| 2026-12-05 | 195 | Crusts turn to facets under a strong gradient | Open, draws, locked | Passed | **Yes** (site) | crust-breakdown-2026-12-05 |
| 2026-12-06 | 199 | Thin-layer and faceted-base merge in weather-only output | Open, draws | Passed | **Yes** (site) | layer-placement-2026-12-06 |
| 2026-12-06 | 202 | Albedo needs N mm of new snow to refresh (main model) | Open | Worse everywhere | No | albedo-refresh-site-2026-12-06 |
| 2026-12-06 | 204 | Weather-only weak-layer confidence | Open, locked | Small open gain, locked tie | No | false-facets-2026-12-06 |
| 2026-12-06 | 207 | Old stations' daily depth as a stand-in sensor | Open | +3.2 where it applies; lab only | Lab only | standin-depth-2026-12-06 |
| 2026-12-08 | 211 | Faster faceting just after burial | Open | Fixes bulletin lag, pits worse | No | bury-facets-2026-12-08 |
| 2026-12-08 | 212 | Slow, thicker basal depth hoar | Open, draws | Tie | No | basal-dh-2026-12-08 |
| 2026-12-08 | 213 | Deep-pack faceting; warm facets round back | Open | Loses at Parker | No | false-weak-layers-2026-12-08 |
| 2026-12-08 | 215 | CaSR instead of ERA5 at the plots | Open | Loses everywhere | No | casr-plots-2026-12-08 |
| 2026-12-08 | 216 | New-snow fragments turn to facets sooner | Open, draws | Gain, folded into the 9 Dec retrain | **Yes** (via 217) | fragments-to-facets-2026-12-08 |
| 2026-12-09 | 217 | Retrain with fragments rule and 20 cm facet split | Draws, locked | Passed; site model since 9 Dec | **Yes** (site) | retrain-fragments-split-2026-12-09 |
| 2026-12-09 | none | November: ERA5 warming, warm-ground melt | Open | All fail | No | november-2026-12-09 |
| 2026-12-10 | 219 | Gentler basal merge after the first Bow pit | Open, draws | All tie or lose; rule stays | No | basal-merge-retest-2026-12-10 |
| 2026-12-12 | 224 | Retrain with Nov-Dec pits weighted 3x (Mac seeds 111-117) | Draws, checks | Tie | No | early-focus-retrain-2026-12-12 |
| 2026-12-12 | 225 | Goat's Eye sensor depth scale | Open, draws | Every scale above 1 loses | No | goats-eye-depth-scale-2026-12-12 |
| 2026-12-12 | 226 | Storm-snow boost for 3-day forecasts | Leave-one-winter-out on forecasts | No rule beats raw | No | storm-boost-2026-12-12 |
| 2026-12-13 | 228 | Hardness-fix guard (crusts, contrast); situational depth ranges | Open, draws | Loses or no held-out gain | No | audit-response-2026-12-13 |
| 2026-12-13 | 229 | Parker 2023-24 facet misses: canopy shade, crust water barrier | Open | Neither adopted | No | parker-facet-misses-2026-12-13 |
| 2026-12-14 | 230 | Softer crust water barrier | Open | All tie | No | crust-barrier-2026-12-14 |
| 2026-12-14 | 231 | Full snowfall on steep slopes (regional map) | Leave-one-winter-out on Parks pits | Tie | No | region-slope-snowfall-2026-12-14 |
| 2026-12-14 | 233 | Parker warm-spell melt: stable damping, water holding, slow wet facets | Open, draws | Parker gains, Banff loses; tie | No | parker-melt-energy-2026-12-14 |
| 2026-12-14 | 264 | SNOWPACK gets Parker's snowfall and sensor scale (fair comparison) | Tool | For comparisons only | Tool | adriana-recheck-2026-12-17 |
| 2026-12-15 | 265 | ERA5 temperature quantile map (cold hours) | Open | Ties or loses; weather-correction line closed | No | era5-cold-hours-2026-12-15 |
| 2026-12-15 | 235 | Facet to depth hoar by grain size and depth | Open, draws | +0.2 open, held-out mixed | No | facet-dh-rules-2026-12-15 |
| 2026-12-15 | 236 | Melt-layer and ice rules | Open, locked | Open +0.24, locked Banff loses | No | melt-ice-rules-2026-12-15 |
| 2026-12-17 | 238 | Parker gap on the published measure: tree shelter, warm-spell genes | Open, draws, locked | No open winner | No | parker-gap-published-2026-12-17 |
| 2026-12-17 | 266 | Small-hoar rule off or gentler | Open, draws | All lose; rule stays | No | small-hoar-rule-2026-12-17 |
| 2026-12-17 | 239 | Parker spring switch to SNOWPACK | Pre-written check on 2026-27 Parker spring pits | Waits for spring | Off | parker-switch-2026-12-17 |
| 2026-12-19 | 241 | Depth sensor bare-ground offset | Mac test | Tie | No | sensor-offset-2026-12-19 |
| 2026-12-19 | 267 | Second opinion from the weather-only run; near-surface faceting | Open, draws, locked, published | Wins ours, ties published | No | rule-rewrite-2026-12-19 |
| 2026-12-20 | none | Honest recipe test (whole tuning step, 3 drawn winters out) | Held-out folds, Mac | 63.7 vs SNOWPACK 45.5; about 1 point lost to overfitting | Measure | honest-recipe-test-2026-12-19 |
| 2026-12-20 | 250 | Keep the hardness step under facets | Open, draws, published | Tie or loss | No | facet-hardness-step-2026-12-20 |
| 2026-12-20 | 252 | Looser deep slab "softer" and depth rules | Picked 2012-17, tested 2017-22 | Fails on test winters | No | deep-slab-2026-12-20 |
| 2026-12-20 | 268 | April/November warm-pack facet release | Open, draws | Tie; November never fires | No | april-nov-hoar-2026-12-20 |
| 2026-12-20 | 269 | Surface hoar builds up over a night | Open, draws | 12 false per real; loses 2-13 points | No | april-nov-hoar-2026-12-20 |
| 2026-12-20 | 257 | Each facet layer gets its own confidence | Open, draws, locked | Mixed (locked Banff -1.25) | No | facet-confidence-2026-12-20 |
| 2026-12-20 | 258 | Cap the number of layers; thin merge retest | Open, draws, locked | Held-out loses in all 3 draws | No | layer-cap-2026-12-20 |
| 2026-12-20 | 259 | Facets at the wrong depth: cold faceting, band reaching up | Open, draws | Every version loses | No | facet-wrong-depth-2026-12-20 |
| 2026-12-20 | 273 | Surface hoar grown from weather, on reanalysis wind at the plots; survival size 3/4/6 mm | Open | Loses 1.7 to 11.7 at Banff weather-only; about 30 false layers per real one | No | buried-hoar-2026-12-21 |
| 2026-12-21 | 260 | Warmer snow surface | Open | Loses | No | snow-temps-2026-12-21 |
| 2026-12-21 | 274, 275 | Surface hoar added from field reports; buried hoar ages into facets | Open | All lose (Banff weather-only -0.1 to -2.7); 10-16 found against 105-310 false | No (kept as a patch only) | buried-hoar-2026-12-21 |
| 2026-12-21 | none | Whole recipe rebuilt from a plain start with 2015-16, 2019-20, 2020-21 held out together (draw 7561, cloud) | Held-out winters, ours and published | Rebuilt vs best SNOWPACK +5.8 / +14.1 ours, -0.2 / +3.1 published (pit / weather-only); main's lead the same on shared winters | Measure | held-out-recipe-2026-12-21 |
| 2026-12-21 | none | Second rebuild on the Mac (draw 8823: 2009-10, 2017-18, 2021-22) | Held-out winters, ours only | Rebuilt vs best SNOWPACK +9 weather-only; vs main -4.7 | Measure | held-out-recipe-mac-2026-12-21 |
| 2026-12-21 | none | Copy-the-last-pit baseline and the published measure on open winters | Open, published | Main +3.1 over copy-last-pit at Banff and Parker (published); best SNOWPACK +0.8 / -1.9 | Measure | published-open-and-persistence-2026-12-21 |
| 2026-12-21 | none | Simpler model: only 12 settings free (rebuild recipe, draw 7561) | Held-out winters | Trails the 65-setting rebuild by 1.8 / 2.9 ours, 0.9 / 1.3 published | No | lean-model-2026-12-21 |
| 2026-12-22 | 311 | Forecast snowfall shortfall: plot snowfall gene / per-plot factor / lagged runs on forecast water | Past winters 2021-26, leave-one-winter-out | Gene and factor ~0.5 % better in 4/5 (below pass mark); lagged worse | No | forecast-snowfall-2026-12-22 |
| 2026-12-22 | 277 | Heat flow by grain type: facets and depth hoar conduct less | Open, draws | Best +0.16 Banff, -0.32 Parker; all draws keep main | No | grain-conductivity-2026-12-22 |
| 2026-12-22 | 278 | Start pit as a noisy reading: weather-only run as second opinion on grain type | Open, draws, locked | Banff +0.57 ours / +0.71 published; Parker +0.09 / +0.47; locked up on both | **Yes** (site, PR 256) | pit-noisy-reading-2026-12-22 |
| 2026-12-22 | 278 | Retrain with the pit second-opinion rule on, training from pits (held-out draw 7561) | Held-out draw | vs rule switched on: ours +0.47 from a pit, published -1.47; rule alone on the unseen-winter model +0.55 ours / +1.15 published | No (retrain); rule confirmed | second-opinion-retrain-2026-12-22 |
| 2026-12-22 | none | Train on pits the previous pit agrees with: least-agreeing third counts 0.25 (held-out draw 7561) | Held-out draw | Tie: Banff weather-only +0.05, from a pit -0.47 | No | agreed-pits-2026-12-22 |
| 2026-12-22 | none | Longer retrain of the 12 key settings | Gate: only if the 12-setting model held up | Not run (gate failed) | No | long-lean-2026-12-22 |
| 2026-12-22 | none | Hardness fix (ADR-177) retested with a refit on three new draws | Draws | Holds: +0.64 weather-only, +0.32 from a pit; published neutral | Stays | hardness-retest-2026-12-22 |
| 2026-12-22 | 281 (pit-start) | Pit-start settling recheck; pit density and fragment head start | Open, draws (pit mode) | Fix holds (off: -0.37 Banff, -0.96 Parker); nothing beats it | No | pit-start-recheck-2026-12-22 |
| 2026-12-22 | none | Past MIN reports as a test set | Open winters, skill above luck | Tie between models; weak judge (reports never say what is absent) | Not used for picking | min-test-set-2026-12-22 |
| 2026-12-22 | none | Averaging trained models: seed winners, top 7 of the rebuild, mix with SNOWPACK | Open, draws, held-out | Tie (within 0.1 to 0.2); cross-family vote loses 0.4 to 2 | No | ensemble-trained-2026-12-22 |
| 2026-12-22 | 330 | Weather inputs: 25% CaSR snowfall blend, Big Bend sunlight, wind and humidity matched to stations | Open, draws | Blend and wind lose; sunlight and humidity tie | No | weather-inputs-2026-12-22 |
| 2026-12-22 | 297 | Snow physics: wind new-snow density, deeper wind packing, faceting by grain size, ponding at density jumps, night cooling, ground by month | Open, draws | All tie or lose | No | snow-physics-ideas-2026-12-22 |
| 2026-12-22 | 304 | Observer-style layer merging; burial-weighted and slab-pair weak-layer scoring; hardness ranges | Open, draws, published | Merge ties (loses on published); score variants agree with published no better | No | layers-scoring-2026-12-22 |
| 2026-12-22 | 277 (plot settings) | Per-plot versions of five key settings | Held-out draw 7561 | Banff -0.7 / -0.4 ours, published tie; Parker mixed | No | plot-settings-2026-12-22 |
| 2026-12-22 | 281 (season) | Settings by time of season (early, mid, spring), 26 settings free | Held-out draw 7561 | Loses (58.9 vs 62.5 ours on the check fold); second, narrower run under way | No so far | season-genes-2026-12-22 |
| 2026-12-22 | none | Smarter search (CMA-ES) on the 12 key settings | Held-out draw 7561 | +2.5 over plain evolution on 12 settings; ties the 65-setting rebuild; -2.0 / -4.4 vs main | No (method kept for later) | cma-search-2026-12-22 |
| 2026-12-22 | none | Training methods: worst-plot selection, station winters only, stronger pull to textbook values, stability-test term | Held-out draw 7561 | Station-only ties with a fifth of the cases; the other three lose 2 to 5 ours | No | training-methods-2026-12-22 |
| 2026-12-22 | 290 | Retrain with Parker pits weighted 3x in selection | Held-out draw 7561 | Loses (Banff -1.4 / -1.9, Parker -3.1 / -2.4 ours) | No | parker-weight-2026-12-22 |
| 2026-12-22 | 293 | Extra cost per false weak layer in training selection | Held-out draw 7561, test card | A third fewer false layers; ours +1.2, published -0.5 / -0.9 at Banff; fails card | No | false-alarm-penalty-2026-12-22 |
| 2026-12-22 | 336 | Weather-only depth: Goat's Eye reanalysis snowfall, slower base settling, sensor pull-down | Open, draws | Base settling loses; others tie | No | weather-only-depth-2026-12-22 |
| 2026-12-22 | none | Regional map north end (Big Bend as a station) and valley cut beyond 40 km | Training winters: sensors, old station depths, Parks pits | North: pit-scaled passes but small; valley: mixed | No | region-north-valley-2026-12-22 |
| 2026-12-22 | 307 | New plot site: Takakkaw Falls, scored once | All Tak pits, ours and published | Setup decided first: ours +4.7 / +10.2, published tie / +2.3; as-measured variant (chosen after) better | Test record only | tak-falls-test-2026-12-22 |
| 2026-12-22 | 281 (published) | Retrain picking on half our score, half the published measure | Held-out draw 7561 | Running at the time of writing | Open | train-published-2026-12-22 |
| 2026-12-22 | 260 | Joint retrain with warm-surface settings free, then forced on | Held-out draw 7561 | Free run: training rejects the warmth (stopped round 5); forced run under way | Open | warm-retrain-2026-12-22 |
| 2026-12-22 | none | Parks pits within 6 km of a plot as extra training (17 pits) | Held-out draw 7561 | Running at the time of writing | Open | parks-pits-2026-12-22 |
| 2026-12-22 | 293 + 281 | False-layer cost combined with published-measure picking | Held-out draw 7561, test card | Running at the time of writing | Open | fa-plus-published-2026-12-22 |
| 2026-12-22 | 352 | Chance of a big snow day from the GEFS ensemble (31 members) | Past winters 2021-26, leave-one-winter-out, Brier skill against depth sensors | 15 cm in a day 0.19 / 0.17 / 0.11 on days 1-3, passes; 30 cm in 3 days fails (3 of 5 winters); ensemble ties one GFS run (0.160 vs 0.165) | Built for the Today page; the owner decides | storm-chance-2026-12-22 |
| 2026-12-22 | 365 | Regional map: do groups of similar modelled snowpacks match field pits? (Horton 2025) | 91 same-week pit pairs, open winters 2014-23, shuffle test, pass mark set first | Gap +0.033 (-0.029..+0.113), p = 0.70; not shown | Display only, labelled model-only; owner's call | region-groups-2026-12-22 |
| 2026-12-22 | 371 | Goat's Eye humidity while Lookout is stuck: Simpson Lower or a ridge station (Whymper) instead of the GFS fill | Against sensors at four plot-height stations (picked 2021-23, re-measured 2023-26); 24 + 31 open Goat's Eye cases | Simpson Lower's hourly error 8-14 points vs 17-26 for the fill; main model level (+0.0 / -0.2), SNOWPACK +1.6 / +0.1; ridge station fails the pre-written tie-break on the main model, though SNOWPACK prefers it (+2.4 / +3.3) | Input fix; the owner decides | goat-humidity-2026-12-22 |
| 2026-12-22 | 402 | Regional map: rounded grains where pits show facets, and extra crusts (open-slope faceting slow-down 2.5x/2/1.5/off; four crust settings) | Leave-one-winter-out on 183 Parks pits 2015-23, test card; 2026-27 pits checked once | No slow-down: layer-type match 65.7% to 72.6% (8 of 8 winters), false crusts 121 to 74, real 99 to 90; this winter 68% to 82%; crust-only settings fail | Map only, on merge | map-grain-crust-rules-2026-12-22 |
| 2026-12-23 | 440 | How reliable are the regional map's layers, and does it depend on the place? | 154 Parks field pits 2015-23, each winter left out in turn; squared error of the stated chance | By layer type and third of the pack 0.1765 vs 0.1997 for one number (8 of 8 winters; away from plots +0.011, 90% -0.004 to +0.022). Height, tree cover, aspect, season: no gain | **Yes** (display only) | map-layer-reliability-2026-12-23 |
| 2026-12-22 to 12-23 | 450 | Each of the main model's 27 rules switched off in turn | Open, draws, published measure | 24 still help. Wind packing, hoar growth rule and dry-on-wet faceting do not: all three off Banff weather-only +0.34 ours / +0.08 published, Parker unchanged | **Yes** (site, owner) | rule-switch-off-2026-12-22 |
| 2026-12-23 | 405 | Forecast snowfall from a blend of weather models (GEFS ensemble; nine models from the Open-Meteo archive; six blends) | Depth sensors, leave-one-winter-out: 2021-26 for GEFS, Jan 2024-Apr 2026 for the nine models; then 1,308 forecasts through the main model; test card | GEFS average 1-3 % lower miss, fails. Nine-model average on day 3: miss 3.08 -> 2.82 cm (-8 %, 3 of 3 winters), false alarms 25 -> 11, passes. On day 2 it fails (less snow-day snow than HRDPS) | **Yes** (site, day 3 of the main model's forecast only) | forecast-blend-2026-12-22 |
| 2026-12-23 | 545 | Can the column model run compiled with identical answers? (engineering, no rule change) | Bit for bit against Python on all open cases, 90 random genomes, and the stored scores of today's main model; test card first | 2,083 of 2,083 main-model runs and 639 of 639 random runs identical; stored scores reproduced exactly; simulation about 90 times faster, a 12-genome scoring run 334 -> 17 s | Pull request | fast-column-2026-12-23 |
| 2026-12-23 | 506 | Weak layers under a slab as an extra measure; hardness versions of ADR-250/228 judged on it | Open winters (8 versions), then split once on hidden sets B and C with rebuilt models | Split, hidden Banff: strict slab score +9.6 from a pit / +4.0 weather-only; ours -0.02 / -0.02; published +0.05 / -0.08 | **Yes** (site, owner) | slab-weak-layers-2026-12-23, slab-strict-hardness-2026-12-23 |
| 2026-12-23 | 458 | Say when to trust a profile less: do simple conditions seen in the model's own profile (deep snow, April, November, warm or wet snow, thin snow, many weak layers, many layers, much new snow since the pit) predict a worse match with the next pit? | Stored scores only, test card first; held-out rebuilds on folds A-D (504 Banff, 100 Parker tests, 14 winters) and the main model on all open winters; whole winters resampled | Deep snow (1.5 m or more) and warm or wet snow (mean above -3 C or any wet layer) pass: flagged Banff profiles score 7.7 lower weather-only (3.7 to 11.6) and 6.0 lower from a pit (2.9 to 8.8), published measure lower too; the other six fail. April fails only on too few held-out tests. Parker: deep snow does not lower scores, warm or wet does on few tests | **Yes** (a note on the profiles page; no model change) | trust-less-2026-12-23 |
| 2026-12-23 | none | Do 10 runs of the main model on slightly different weather disagree where the profile is wrong against the next pit? (display only, model unchanged) | Open winters, leave-one-winter-out, against the site confidence table (ADR-288); one recheck on hidden sets B and C with rebuilt models | Yes: right 85 % where copies agree vs 49 % where they differ (21 % of the snow), Banff weather-only; Brier +3.3 % (2.3 to 4.4), Parker +5.0 %, from a pit +3.3 % / +6.6 %; hidden winters +3.7 % (1.9 to 5.5), 5 of 6 winters. Much of it is distance to a layer boundary (that alone +3.4 %; copies add +1.1 % Banff, +2.4 % Parker). Picking the best copy by one pit does not carry to the next (-0.1) | Not built; owner's call | weather-disagreement-2026-12-23 |

## 2 October to 1 December 2026 (filled in afterwards)

| Date | ADR | Question | How judged | Result | Adopted? | Report |
|---|---|---|---|---|---|---|
| 2026-10-02 | 040, 042 | Forecast snowfall corrections (constant per plot; storm-only quantile map) | Leave-one-season-out | No gain | No | docs/decisions.md |
| 2026-10-05 to 10-23 | 066, 070, 092, 096 | Evolve SNOWPACK's settings (six runs: physics, weak-layer and depth hoar settings) | Locked winters each round; full 28-winter leave-one-winter-out check | Training +2 to +4, locked at most +2; full check 52.1 vs 52.2 | No | second-training-run-2026-10-08.md, learnings-so-far-2026-10-25.md |
| 2026-10-09 to 10-22 | 074, 088, 093, 099 | Scoring rules that fake forecasts could game (wide depth ranges, high confidence, no weak layers) | Fake-forecast tests | Fixed in scoring versions 2 to 5 | **Yes** (scoring) | sharp-hardness-changes-2026-10-22.md |
| 2026-10-20 | 095 | Group check: pool several agents | Locked winters | Pool no better (50.0 vs 49.5); disagreement flags worse forecasts | No (kept as a warning sign) | learnings-so-far-2026-10-25.md |
| 2026-10-24 | 100, 102 | Snowfall from the plot's snow depth sensor | 11 sensor winters, 340 pits | 56.8 vs 55.2; depth error 10.2 to 8.3 cm; better in 9 of 11 winters | **Yes** (site, best standard SNOWPACK) | snow-depth-driven-2026-10-24.md |
| 2026-10-25 | 103, 104 | Weak layers drawn in snow since the last pit marked unlikely | All 945 Banff pits | 60.9 vs 58.6 | **Yes** (site) | new-snow-check-2026-10-25.md |
| 2026-10-25 | 106 | Reanalysis snowfall takes the plot's own factor (old Goat's Eye winters) | All 945 Banff pits | 61.9 vs 60.9; 22 of 28 winters better | **Yes** (best standard SNOWPACK) | snowfall-fix-2026-10-25.md |
| 2026-10-25 to 10-26 | none | Warmer sky, coarser layer merge, old-snow rule, gap filling before 2015, forecast-gap fill | Competitions | None beyond chance | No | learnings-so-far-2026-12-08-detailed.md |
| 2026-11-18 | 118 | A column model of our own, no SNOWPACK, untuned | All Banff pits | 59.8 vs best SNOWPACK 61.6 | Start of the line | docs/changelog.md |
| 2026-11-19 | 120, 122 | Five model structures (column, process switches, recipes, stories, site scorecard), 15 rounds each | Locked winters, Parker | Process switches best (61.0 locked, +4.4 over plain SNOWPACK); story below SNOWPACK | Process switches carried on | cloud-runs |
| 2026-11-19 | 125 | Winter-by-winter test of the column model | Leave-one-winter-out | 62.2 vs SNOWPACK 62.1; same gain on unseen as seen winters | Measure | winter-test, bad-winters-2026-11-19 |
| 2026-11-19 | 123 | Trimmed genomes from a sensitivity screen | Locked winters, Parker | No better than full runs | No | docs/lab/gene_sensitivity_2026-11-19.md |
| 2026-11-19 | 124 | Other ways to reset the model at a pit | Competitions | Existing reset stays | No | pit-reset-2026-11-19 |
| 2026-11-19 | 127 | SNOWPACK stability index against pit test breaks | Pits with tests | SK38 picks the broken layer in 58% vs 34% by chance; check only | Check only | docs/changelog.md |
| 2026-11-19 | 129 | Score weights moved toward layering and weak layers | Owner decision | Weights 10/35/30/15/10 from this date | **Yes** (scoring) | docs/decisions.md |
| 2026-11-19 to 11-27 | 134 | Last SNOWPACK tuning: two named tuned agents, spot test, runs started from best SNOWPACK | Reduced promotion checks, spot test | +0.4 to +0.8 over best SNOWPACK, inside chance; tuning closed 22 Nov | No | spot-test-2026-11-21, standard-start-2026-11-21 |
| 2026-11-20 to 11-22 | 137 | Process switches retrained under the new weights; promotion check; site main model | Locked winters; leave-one-winter-out with retraining | Locked 61.4 vs best SNOWPACK 58.8; check 61.5 vs plain 54.9 | **Yes** (site main model, owner exception) | process-vs-best-std-2026-11-21 |
| 2026-11-22 | 138 | Simpson held out of training | Simpson pits | 52.7 vs best SNOWPACK 50.9; 53.5 when trained with Simpson | Measure | simpson-holdout-2026-11-22 |
| 2026-11-22 | 136 | Spring-focused retrain | Locked winters | No gain | No | docs/changelog.md |
| 2026-11-22 | 141 | Crust study, sun-crust switch, learned crust gate | Training, locked | More spring crusts found, score tie (locked -0.24) | No | crust-study, crust-gate |
| 2026-11-22 to 11-23 | 142, 128 | Facets from the last pit keep their hardness and form | Training, locked | +0.42 training, +0.14 locked | **Yes** (folded into 143) | facet-placement |
| 2026-11-23 | 143 | Facets in new snow by hours above the gradient | Training, locked, Parker | +2.75 training, +3.32 locked, +1.99 Parker | **Yes** (site) | new-snow-facets-2026-11-23 |
| 2026-11-23 | 144, 145, 147 | Stability check for our own model; SK38 on its layers | Pits with tests | 55.8% vs 56.1%, a tie; most of the hit rate is depth | Check only | docs/changelog.md |
| 2026-11-23 | 149 | Bald Hills, a new site with its own weather | 15 pits | Level with best SNOWPACK (-3.3 gauge snowfall, -0.2 reanalysis) | Measure | bald-hills |
| 2026-11-24 | 152 | Rain or snow by humidity; wind-dependent gauge catch | Training, locked | Humidity split +0.3 to +0.7; gauge catch -1.9 locked; retrain found nothing | No | weather-fixes-2026-11-24 |
| 2026-11-24 | 153 | Published new-snow density | Training, locked | +0.38 training, -0.44 locked | No | new-snow-density-2026-11-24 |
| 2026-11-24 | 154 | Depth hoar only at the base | 934 pits; locked | SNOWPACK false depth hoar 91 to 49, +0.35 locked; retrain no gain | **Yes** (site) | docs/changelog.md |
| 2026-11-24 | 156 | Melt forms resist faceting | Training, locked | No gain | No | rain-crusts-2026-11-24 |
| 2026-11-24 | 157, 161 | Known-answer test of training; three-seed run on 10 key settings | Fake pits from a known model | Closes 92% of the gap on training, 84% on locked; seed-agreed changes inside chance | Measure | known-answer-2026-11-24, keygenes-3seeds-2026-11-25 |
| 2026-11-26 | 162, 163 | Pit file conversion audit; bare code 9 counts as a crust | File audit | Three fixes; all scores on corrected pits from 27 Nov; retrain no gain | **Yes** (data) | pit-conversion-audit-2026-11-26 |
| 2026-11-27 | 166 | Promotion checks hold out randomly drawn winters | Owner decision | Method from this date | **Yes** (method) | docs/decisions.md |
| 2026-11-27 | 167 | Hard refrozen melt layers stay crusts | Training, locked | Score tie (locked -0.38); far fewer knife-hard facets | **Yes** (site, on realism) | hard-facets-crusts-2026-11-27 |
| 2026-11-29 to 11-30 | 169 | Settling speed as trained settings (three seeds) | Training, locked | Depth better (-3.7 to -2.6 cm), full score no gain | No | carver-depth, carver-settling |
| 2026-11-30 | 170 | Parker Ridge reanalysis snowfall factor 1.3 | Parker pits, Big Bend gauge | 60.2 to 61.3 at Parker | **Yes** (site) | parker-snowfall-2026-11-29 |
| 2026-11-30 | 171 | Small surface hoar (under 6 mm) from the last pit starts as facets | Training, random held-out winters | +0.81 training, +0.78 held-out | **Yes** (site) | docs/changelog.md |
| 2026-11-30 | none | Learned corrections on model output: hardness, weak layers, grain types | Random winters, locked | Hardness holds (+0.25 locked); weak-layer and grain corrections lose 0.5 to 1.7 on locked | Hardness only (see 177) | docs/changelog.md |
| 2026-11-30 | none | Loss breakdown and pit-against-pit ceiling | Pit pairs | Ceiling about 61 a few days apart, 70 to 75 realistic best | Measure | carver-ceiling-2026-11-30 |
| 2026-11-30 to 12-01 | 172 | Parker pits in training; Parker's own snowfall setting (six runs) | Locked winters | Tie or loss (to -1.3); setting kept available | No | parker-retrain-2026-11-30, parker-gene-retrain-2026-12-01 |
| 2026-11-30 to 12-01 | 186 | An AI model rewrites the rules, scored on training winters (39 tries) | Training, one locked look | One keeper (+0.59 training) fails locked (-1.8) | No | docs/decisions.md |
| 2026-11-30 to 12-02 | 173, 174 | Train for weather-only forecasts (pits hidden) | Random winters, locked, Parker | +1.1 weather-only locked, +1.2 Parker, tie from a pit | **Yes** (site) | docs/changelog.md |
| 2026-12-23 | 474 | What to check when you dig: can the layers most likely wrong be named in advance? | Stored profiles of main 7ab692eacb against past pits, test card first; 870 Banff and 201 Parker pits, each winter counted from the others | Pass: named three wrong 18.0 points more often than the rest at Banff (both run types), +9 over the three thinnest; with a 25% cut added afterwards, 49% / 40% against 12% / 11%. Hardly better than the ADR-288 bars (+2.0 / +0.3) | Yes (site note, no model change), PR 281 | what-to-check-2026-12-23 |
| 2026-12-23 | 504 | Mixed layers: draw a second grain type; use a start pit's second type as a head start | Open, leave-one-winter-out and three draws, test card; separate mixed grain match, as both scores read only the first type | Drawing passes: weather-only Banff +2.1, Parker +2.0; from a pit +0.8 / +0.4 (Parker not clear). Head start fails: Banff 0.0 ours, held-out -0.23 / -0.12 / 0.00 | Drawing on the site (display only); head start no | mixed-layers-2026-12-23 |
| 2026-12-23 | 410 | Lab wind at Goat's Eye and Simpson: ridge stations or plot-level reanalysis wind; best SNOWPACK re-picked under it | Five standard SNOWPACK set-ups on 287 open cases (2014-23), margin 0.5 set beforehand; then one look at the locked winters, both measures | `snowpack-era5-fix-dh-base` wins by 0.53. Locked Banff, model minus best SNOWPACK: published +0.4 (-2.4 to +3.2) from a pit, +1.5 (-2.3 to +5.2) weather-only; ours +3.0, +10.0. Parker published -7.8, 0.0 | **Yes** (lab weather) | docs/decisions.md |
| 2026-12-24 | none | Surprise alert: warn when depth, snow weight or a pit moves outside the model's usual miss | Open winters 2015-23, test card first; main 1cbb9e3acc with the depth sensor hidden, limits from the other winters; made-up drifts and stored scores; second card checked once at Parker | Fails. Quiet (1.2 alerts a winter) and finds 82% of 2 cm a day drifts by day 21, but a plain comparison between sensors finds 83%; only 4 forecasts fell under an alert; after a surprising pit the next forecast from a pit is -4.5 (-8.1 to -1.0) three days ahead, -0.1 pit to pit (needed -5). Model and sensors together: 93% where found, 52% at Parker | No | surprise-alert-2026-12-24 |
| 2026-12-24 | 695 | Do what-ifs (30 cm of new snow; 3 C warmer) match what followed real storms and warm spells? | Open winters, main model unchanged: 136 sensor storms at five plots; 12 pits after storms; 185 pits after warm spells; test card first | Storm: 72 h depth miss 2.8 cm vs 8.6 with no settling; +8.6 / +10.9 over no storm (few pits). Warmer: -0.3 / -0.4 against 3 C colder, fails | **Yes** for snow (display only); warmer left out | what-if-2026-12-24 |
| 2026-12-24 | none | Season outlook: run a past date's snowpack on through every other open winter's weather; is the range closer to later pits than the usual pit picture? | Seven rotation rebuilds, each winter hidden from its model; test card first; 24 Dec start decides, winters resampled | Fails: depth range +16% (-1.0..+6.3 cm), weak base stays soft +11% (-0.002..+0.054), profile +8.4 ours but -3.8 published; Parker no gain. 1 Feb start depth +31% (+0.5..+10.1 cm) meets the depth marks = lead only | No (not on site) | season-outlook-2026-12-24 |
| 2026-12-24 | 747 | How unusual is today: is a rank among past winters on the same date right in the pits? | Open measured winters 2015-23, test card first; 111-118 Banff pits, each against the other winters | Sensor depth 97% of unusual calls on the right side, correlation 0.89: pass. Model ground-layer hardness 81% (70-91), 0.63: narrow pass. Weak-grain share 69%, 0.37 and crust share 75%, 0.47: fail | Depth and ground-layer hardness on the Today page (display only) | how-unusual-2026-12-24 |
| 2026-12-24 | none | Banff and Parker each run their best version: Banff takes the published-score choice, Parker keeps today's choice's snowfall setting (tenth list 3) | 40 stored Mac trainings rescored on corrected pits (PR 308) after a fresh rebuild, 154 Parker swap runs; test card first; each group judged with a choice made on the others, every five of ten | Passes: Banff published weather-only +2.30 (+1.40..+2.93), ours -0.01 / -0.21 from a pit; Parker ours -0.40 / -0.35 (limit -0.5; -2.19 / -1.00 without the swap). Gain at Bow, Goat's Eye and Simpson, published only. Third look at groups B-G. Changes how rebuilds pick, no site change. Report lab/analysis/split-areas-2026-12-24 (project files) |
