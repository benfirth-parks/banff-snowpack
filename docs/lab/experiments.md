# Experiment log (ADR-270)

Every model experiment since 1 Dec 2026, adopted or not, one row each. Add your row when an experiment ends, and
fill in a test card (`docs/lab/test_card.md`) before it starts. Older experiments are in `docs/decisions.md` and
`docs/changelog.md`.

How to read it:
- **Open** = the practice winters. **Draws** = three random sets of practice winters, fixed before scoring, held out
  in turn. **Locked** = the 2023-24 to 2025-26 check winters. These have been looked at more than 35 times, so they
  are a strict check, not an untouched test. **Blind** = 2026-27, never tuned on.
- **Ours** = the lab score. **Published** = the Herla similarity measure (R package `sarp.snowprofile`), shown but
  never used to pick.
- Reports are under `lab/analysis/` in the project folder.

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
| 2026-12-21 | 260 | Warmer snow surface | Open | Loses | No | snow-temps-2026-12-21 |

| 2026-12-22 | 311 | Forecast snowfall shortfall: plot snowfall gene / per-plot factor / lagged runs on forecast water | Past winters 2021-26, leave-one-winter-out | Gene and factor ~0.5 % better in 4/5 (below pass mark); lagged worse | No | forecast-snowfall-2026-12-22 |
| 2026-12-22 | 277 | Heat flow by grain type: facets and depth hoar conduct less | Open, draws | Best +0.16 Banff, -0.32 Parker; all draws keep main | No | grain-conductivity-2026-12-22 |
| 2026-12-22 | 278 | Start pit as a noisy reading: weather-only run as second opinion on grain type | Open, draws, locked | Banff +0.57 ours / +0.71 published; Parker +0.09 / +0.47; locked up on both | Switch off by default; site is the owner's call | pit-noisy-reading-2026-12-22 |
| 2026-12-22 | 352 | Chance of a big snow day from the GEFS ensemble (31 members) | Past winters 2021-26, leave-one-winter-out, Brier skill against depth sensors | 15 cm in a day 0.19 / 0.17 / 0.11 on days 1-3, passes; 30 cm in 3 days fails (3 of 5 winters); ensemble ties one GFS run (0.160 vs 0.165) | Built for the Today page; the owner decides | storm-chance-2026-12-22 |
| 2026-12-22 | 371 | Goat's Eye humidity while Lookout is stuck: Simpson Lower or a ridge station (Whymper) instead of the GFS fill | Against sensors at four plot-height stations (picked 2021-23, re-measured 2023-26); 24 + 31 open Goat's Eye cases | Simpson Lower's hourly error 8-14 points vs 17-26 for the fill; main model level (+0.0 / -0.2), SNOWPACK +1.6 / +0.1; ridge station fails the pre-written tie-break on the main model, though SNOWPACK prefers it (+2.4 / +3.3) | Input fix; the owner decides | goat-humidity-2026-12-22 |
