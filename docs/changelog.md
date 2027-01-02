# Changelog

## 2026-12-31 lab: wide-start seed 94 full-strength clean check passes against SNOWPACK, fails against the main model
- Seed 94 (`check-loso-train-allrules-main-wide-s94-2026-12-09-full-3s-clean`): full-strength check on the clean hardness refit (`hardfix-refit-clean-s118-s119-2026-12-24`, which leaves out the three held-out winters), 10 rounds, population 12, three held-out winters. Pooled 0.657 vs SNOWPACK 0.525, wins 3, losses 0. PASS against SNOWPACK. Against today's main model: pooled -1.7, wins 0, losses 3. FAIL. About 40 min on the Mac.
- The reduced clean check of the same winner (0.662 vs 0.525) gave the same picture, so the full run confirms it.
- Caveat: the starting genomes' training history is not recorded, so the folds may start from agents that saw these winters. Not a promotion. Docs only; no model, score, site or config change.

## 2027-01-02 what-if card: a rebuild that cannot reproduce the forecast keeps the what-if already made from it (ADR-1030)
- On 1 January the evening build could not rebuild the Goat's Eye what-if, deleted its file, and the publish then refused to go out (the deployed site had the file, the build did not). Cause: Goat's Eye has six filled temperature hours on 1 October, filled with a constant offset that is a mean over every station hour so far, so each new station hour changes the weather record of an already-issued forecast in the last digits.
- Now, when the newest forecast's weather cannot be reproduced but the what-if file on hand was made from that same stored forecast (same issue, forcing hash, model and what-if version), the file is kept untouched and listed as before. Anything else still loses its file, as before. The fill offset itself is unchanged.
- No model behaviour, score or site content changed, so verification numbers are unchanged. Test in `tests/unit/test_what_if.py`.

## 2027-01-02 map page: the skier reading is worded as research, with no cut-off (ADR-1027 addendum)
- The regional map no longer says "under 1, a skier could initiate an avalanche" for SK38-CCL. The dot legend, the layer bars beside a spot's profile, the spot forecast table and the "weak guide" note now say it is a research reading: lower means it would be easier for a skier to initiate an avalanche on that layer in the model, and on past winters it sorted the days no better than the weather record alone.
- The red dashed line at 1 beside the profile is gone, and the layer bars take the map's colour scale instead of red below 1 and green above. The forecast table's column is now "Weakest layer (SK38-CCL)". The alpine and treeline charts keep their own stated steps. No number, model or data file changed. Decision support only, not an avalanche forecast.

## 2027-01-02 map page: wording of the alpine note
- The note "Alpine spots are the least certain" on the regional map page now reads "There are no pits above treeline to check against", without the aside in brackets. Words only; nothing else changed.

## 2027-01-02 pit files: last 108 chart pits read by eye, four blank grain types filled in the CAAML files only (ADR-1029)
- The 108 chart pits nobody had read by eye were read against their sheets, 896 layers and 132 test results: no wrong value. Every chart pit has now been read by eye.
- Four layers on three pits whose symbol had been left blank get their grain type in the CAAML files (depth hoar twice as a second type and once at a base, one sun crust), listed in `observations/caaml_corrections.json`.
- The typed-in pit records, training and scoring are unchanged; no model behaviour changed, so verification numbers are unchanged.

## 2027-01-02 map page: treeline persistent slab chart, research (ADR-1028)
- A second folded section on the regional map page: the alpine chart's twin for the treeline band. Likelihood against size, one dot a day since mid November, from the share of treeline start zones where SK38-CCL is under 1.3 (under 5% unlikely, 5 to 27% possible, 27 to 60% likely, 60% and over very likely). On ten past winters the forecasters rated persistent slabs likely or higher on 2%, 3%, 14% and 30% of days in those steps.
- Both charts now say that snowfall history and the date sort those days about as well, so the reading is not shown to add to the weather record; the treeline chart says its size is a weak guide. No model or score changed. Research and decision support, not an avalanche forecast or danger rating.

## 2027-01-02 map page: 2.5 km hexagon layer, research preview (ADR-1027)
- Under "This winter" the regional map has a new tick under "More map options", "2.5 km hexagons (research)", off until ticked. Each hexagon is coloured by the skier reading (SK38-CCL) of the weakest layer at its typical avalanche start zone, for alpine, treeline, below-treeline or all start zones; hover or tap for the range across its start zones, the layer's depth and the snow depth. First file: 1 January 2027, all 3,342 start zones run on 2.5 km forecast weather, none failed.
- It shows no hazard class and draws no cut-off. The note under the map says the reading sorted past days no better than the weather record alone and has not been compared with any pit or bulletin this winter. No model, score or other site data changed. Decision support only, not an avalanche forecast.

## 2027-01-01 pit files: grain types left blank by the chart reading, filled in the CAAML files only (ADR-1026)
- An outside check of 50 chart pits found no wrong value. It did find grain symbols the first reading had left blank. Those, and the same two symbols on 11 other pits, are now filled in the CAAML files (16 layers), with three second grain sizes added to layer notes. Listed in `observations/caaml_corrections.json`.
- The pit records behind training and scoring are unchanged, so no score or model output changes.

## 2027-01-01 Skier reading tab: past winters at the study plots (ADR-1025 addendum)
- The Season menu on the Skier reading tab now goes back to 1996-97 at the Banff plots (Parker Ridge from 2001-02, Takakkaw Falls from 2000-01): the SK38-CCL reading for every day and layer of each finished winter (129 plot-winters, to 2025-26), replayed once with today's main model. Station weather where there was a station, reanalysis before. A replay to look at, not a forecast made at the time; nothing was scored. Research and decision support only, not an avalanche forecast.
- Checked: the five 2025-26 replays match the site's own published run of that winter (same weather record, snow depth equal every day). Winters on reanalysis stop where the stored reanalysis stops (end of March or April in some years, as on the Profiles page).

## 2027-01-01 instability pages: the skier reading (SK38-CCL) through the season and by layer (ADR-1025)
- A new "Skier reading" tab under Instability. Pick a study plot or a named place from the regional map and see the whole season as a picture, one column a day, each layer coloured by its SK38-CCL reading (or by snow type); the lowest reading each day as a line; and any one day as a profile with a bar per layer. The map's place panel links to it.
- The number itself is unchanged and is still research: the page draws no cut-off and says the reading is not yet shown to beat the weather record. No model, score or site data file changed. Decision support only, not an avalanche forecast.

## 2027-01-01 research: audit of the SK38-CCL accuracy work; weather comparison added (ADR-1022 addendum)
- An independent re-run from the raw files gave the same numbers. The test record now also shows what the tests left out: snowfall history and the date alone sort the forecasters' "likely" persistent-slab days at 0.82, the same as SK38-CCL across start zones, and do better as a yes-or-no rule (0.57 against 0.44). The heading no longer says "it works". Words only: no model, score or reading changed. Research and decision support, not an avalanche forecast.

## 2027-01-01 map page: alpine persistent slab chart, research (ADR-1024)
- A new folded section on the regional map page: likelihood against size for the alpine, one dot a day since mid November, from the share of alpine start zones where SK38-CCL is under 1.0. Coloured by likelihood step in the danger scale's colours. The daily update adds a day each morning. Research and decision support, not an avalanche forecast or danger rating.

## 2027-01-01 research: how accurate SK38-CCL is, and first cut-offs of our own (ADR-1022)
- Test record page: a new part under "Start zones". SK38-CCL cannot tell a touchy layer from a stubborn one at a single pit, but across 669 start zones over ten winters it sorts the forecasters' "likely" persistent-slab days at 0.82 (snowfall 0.70, time of winter 0.67). First cut-offs of our own: alpine, under 1.0 in at least 7% of start zones.
- Tried and not kept: a grain size grown in the model, fed into SK38-CCL or used beside it. No model, score or reading changed. Research only, decision support, not an avalanche forecast.

## 2026-12-31 site: plainer words for SK38-CCL
- Under 1 now reads "a skier could initiate an avalanche" on the map, the full test record, the stability check and the start-zone picture (owner's wording). Words only: no number, model or data change.

## 2026-12-31 pits: audit fixes to the CAAML files (ADR-1021)
- CAAML files from SnowPro originals now carry the real place name (194 pits had the program's title), air temperature, foot and ski penetration, sky, precipitation, wind, aspect, slope, surface grains, second grain size and wetness, and 33 old rutschblock results in their own element. Dates taken from or settled by a file name say so.
- Old grain codes 5b, 5c and 4b get the right subtype in the pit records (46 entries, 33 pits). The main grain type, scores, models and training do not change.
- Seven SnowPro 2.1 pits of 1998 and 1999 were stored upside down (entered as depths from the surface) and are now turned the right way. None is at a study plot or in the lab cases.
- Nine misread hardness values in seven chart pits are corrected, and one repeated pit is left out, in the CAAML files only (`observations/caaml_corrections.json`). The pit records behind training and scoring are unchanged.
- One test the chart reading missed (2016-02-25 Bow Summit, CT23 SP at 92 cm) is added to its CAAML file the same way (owner's card).

## 2026-12-31 lab and site: hazard by start zone, first test, on the research page
- The area is split into 683 hexagons (2.5 km), ten forecast regions and 3,342 start zones. The main model ran at 669 start zones for ten past winters.
- Snowpack added to a full weather line sorts considerable-or-higher days at 0.808 against 0.794 (+0.014, 90% range +0.005 to +0.023, 8 of 10 winters). It fails on rises in danger (0.569 against 0.646 for 3-day snow) and reads too high on quiet days. Not on the regional map.
- New section "Instability and hazard by start zone" on the research page. Page only; no model, score or config change.

## 2026-12-31 site and lab: SK38-CCL replaces the Swiss instability model (ADR-1001)
- New `lab/services/sk38_ccl.py`, from the published equations, on our own models' layers. The regional map, the stability check and the issued region forecasts use it; the punstable forest, its files and its scripts are removed.
- Tested on past winters: finds the broken layer at 44.6% of 698 pits against 33.5% for punstable, but 57.4% for SK38 and 55.1% for depth alone. Sorts touchy days about as well as 3-day snow (0.675 against 0.693). The research page says so.
- Region files: `pmax` becomes `ccl`, and low now means unstable. Snowpack predictions and scores do not change.

## 2026-12-31 site: cleanup step 5, the Map page, and page guards (ADR-1015)
- The map comes first with three controls (winter, colour, time). Picking a spot opens its profile, winter and forecast beside the map, or under it on a phone; pinch zooms and a near tap picks the closest spot. Filters, tables, checks and caveats fold, uncut.
- The five older model settings and "Compare model settings" leave the site; the region files go from 77 to 15 MB. A copy is in the project folder and in git history. The map reads the shared grain colours.
- Tests now fail when a page shows too many words, shows internal codes, or carries a second colour table. No model, data or score changes.

## 2026-12-31 site: cleanup step 4b, the Research pages (ADR-1014)
- Research is one short page: how good the model is, this winter's blind test (drawn from the daily file), the newest updates and the newest model change. Every test, table and chart moves uncut to "Full test record" (`test-record.html`); old links forward there. "How it works" is one plain explanation, with the detail folded. A test keeps the headline scores the same on all three. Display only: no model, data or score changes.

## 2026-12-31 site: cleanup step 4a, the Instability pages (ADR-1013)
- Instability, Weak layers and Deep slab show the readings and charts first; test tables, reading help and "How much to trust this" fold, uncut. The map shows "Big Bend" and no internal numbers in its menus. Display only: no model, data or score changes.

## 2026-12-31 site: cleanup step 3, the Profiles page (ADR-1012)
- One comparison at the top: the chosen model, the pit, and a second model if you pick one under "Compare with". The rest is in four tabs: Layers, Season, Weather, Reports and scores. The profile, pit and season drawings that appeared twice appear once. Old links still open the right place. Display only: no model, data or score changes.

## 2026-12-31 site: cleanup step 2, shared look and a shorter Today page (ADR-1011)
- Today: one card per plot with the depth, the profile on a height scale shared by all plots, the layer to watch first, the depth in 3 days, and thin or deep for the date. Everything else that was there is one tap away. Input problems show at the top.
- One table of grain colours and names and one small profile drawing in `web/common.js`; lighter page colours; repeated page styles kept once. Display only: no model, data or score changes.

## 2026-12-31 site: cleanup step 1 (ADR-1010)
- Menu of five items that fits a phone; Weak layers and Deep slab are tabs of Instability. The weak layer tracker uses the profile colours. Dates read "30 Dec 2026". "How it works" gives the same scores as the research page. Display only: no model, data or score changes.

## 2026-12-31 pits: every pit as a CAAML snow profile file (ADR-1020)
- `snowagent obs caaml` writes the observed pit records as CAAML v6 files, one a pit, for niViz and other snow profile software. 1,233 pits: 1,224 files; 9 left out (no date or no layers recorded), listed in `manifest.csv`. All 1,224 are valid against the published v6 schema and read back as the same layers.
- The CAAML v6 reader now also takes the snow depth, densities and layer hardness from the places the schema gives them, and a date without a time as a date. No v6 pit file is in the pit set, so no pit, score, model or site output changes.

## 2026-12-31 site: profile colours as on the AWSOME dashboards (ADR-1000)
- Every profile (Today, Profiles, Regional map, one-page summary, blind judging, lab app, figures) uses the grain colours of Horton et al. (2020), with a thin outline so the pale ones show on white. New snow and graupel share a colour. Drawing only: no model, data or score changes.

## 2026-12-31 lab: wide-start seeds 94 and 95 pass against SNOWPACK under ADR-243, both fail against the main model
- Seed 94 (`check-loso-train-allrules-main-wide-s94-2026-12-09-reduced-3s-adr243`): reduced check, 3 held-out winters. Pooled 0.667 vs SNOWPACK 0.525, wins 3, losses 0. PASS against SNOWPACK. Against today's main model: pooled -0.9, wins 0, losses 3. FAIL. About 15 min.
- Seed 95 (`check-loso-train-allrules-main-wide-s95-2026-12-09-reduced-3s-adr243`): pooled 0.661 vs SNOWPACK 0.525, wins 3, losses 0. PASS against SNOWPACK. Against the main model: pooled -1.5, wins 0, losses 3. FAIL. About 16 min.
- Both carry the ADR-243 caveats: the hardness fix in use was fitted on the three held-out winters, and the training history of the starting genomes is not recorded. Clean re-checks on the hardness refit that leaves those winters out (`hardfix-refit-clean-s118-s119-2026-12-24`) are queued on the Mac. No promotion. Docs only; no model, score, site or config change.

## 2026-12-31 lab: independent audit of the main model dab696a510; two tests, neither adopted
- The reported gain of the new drawing (ADR-960, with ADR-961) was recomputed from the raw files with separate scripts. With networks that never saw the winter: Banff +0.97 / +0.53 (weather only / from a pit), Parker Ridge +0.27 / +0.75. It holds at Banff; Parker is inside chance.
- Third test, same day: networks trained on with missed facets weighted 1.5 to 3 times (fails: mostly adds false facet layers).
- Tests: facets kept from the column (fails), wider depth ranges (fails its card, but shows the ranges are too narrow). See `docs/lab/audit_2026-12-31.md`.
- `lab rebuild-scores` takes the stored ERA5 copy before `lab prepare`, so it works where the public mirror is blocked. No model, score, site or config change.

## 2026-12-29 site: fewer false crusts in spring (ADR-961)
- From a pit at the Banff plots, a thin crust is drawn only where the simulated snow holds enough of one (`col_crust_price_m` 0.005). False April crusts 1.63 to 0.61 a profile, real ones found 1.20 to 1.11 of 1.81.
- Banff from a pit: ours +0.08, published +0.02. Weather-only runs, Parker Ridge, the regional map and the frozen blind-test entries do not change. New main model id dab696a510.

## 2026-12-29 lab: facet-hours quick winter tests, seeds 4 to 6 all pass the rule; seed 6 is +1.9 a winter over SNOWPACK
- Seed 4 (`winter-test-process-facet-hours-quick-s4`): 25 held-out winters. Better than SNOWPACK in 17, worse in 8 (the rule allows 12), +1.6 a winter on average (90% range +0.4 to +2.8). PASS. About 49 min.
- Seed 5 (`winter-test-process-facet-hours-quick-s5`): better in 18, worse in 7, +1.5 a winter (+0.5 to +2.5). PASS. About 41 min, plus 3 min to prepare the cases.
- Seed 6 (`winter-test-process-facet-hours-quick-s6`, queued on Ben's dashboard approval, ran 13:35 to 20:41 UTC on 29 December): on the 25 unseen winters the trained agents scored 64.1, standard SNOWPACK 61.8 and the untrained model 60.2. Better in 19 winters, worse in 6, +1.9 a winter (90% range +0.9 to +3.0). PASS. About 38 min of computing.
- Across the seven quick seeds (0 to 6), the average edge over SNOWPACK is between +1.0 and +1.9 a winter. Seed 3 is the only one that fails the rule (see the entry above).
- These are winter tests, not promotion checks, so no promotion is claimed. Docs only. No model, score, site or config change; `config/site_main_model.json` is unchanged.

## 2026-12-29 site: the main model draws its layers in a new way (ADR-960)
- Layer names and edges are chosen together, with a small network's say in the names. Same simulated snow, fewer layers. Known weakness: more false crusts at the Banff plots from a pit, mostly in April.
- Past forecasts, weather only / from a pit: Banff +0.90 / +0.49 (published +1.13 / +1.79), Parker Ridge +0.21 / +0.81 (published +1.62 / +1.29). Simpson about level (-0.12 / +0.23).
- The regional map, the instability numbers and the frozen blind-test entries do not change. The previous model is in `config/site_main_model_previous.json`.

## 2026-12-29 lab: the Mac queue waits while the vault is open (ADR-952)
- Every check first asks macOS whether an encrypted disk image is open. If so, the queue stops its running job, starts and publishes nothing, and carries on by itself after the vault is closed.
- Tried on the Mac with a made-up encrypted vault: a running test job stopped, and resumed once it was closed. No model, score, site or config change.

## 2026-12-29 lab: the Mac queue's disk report is private (ADR-951)
- The report no longer looks at the home folder, `~/Library`, other apps' folders or open files, and is no longer published. It covers a fixed list of the lab's own folders and stays on the Mac.
- The queue refuses to publish anything but job results and its heartbeat, because `mac-results` is public.
- No model, score, site or config change.

## 2026-12-29 deps: pypdf 6.21.4 to 7.2.0 (security)
- Clears the high Dependabot alert (crafted CMap entries can use excessive memory). `pyproject.toml` now asks for `pypdf>=7.2,<8`; the pin in `config/rebuild_requirements.txt` moves with it.
- pypdf only reads pit PDF headers (`src/snowagent/obs/inventory.py`). On 281 pit PDFs, 277 give identical first-page text and 4 differ by one space. No model, score, site or config change; verification numbers are unchanged.

## 2026-12-28 lab: seed-125 full-strength check PASSES against SNOWPACK (3 of 3) but FAILS against the main model (2 of 3, pooled -0.009); clean reduced checks of the seed-127, 128 and 129 winners PASS against SNOWPACK and level with the main model (pooled +0.002); seed-127, 128 and 129 retrains finished
- Seed-125 full-strength check (`check-loso-train-early-main-s125-2026-12-27-full-3s-cleanfit`, approved by Ben on the dashboard as snowpack-104-p31, 27 December): PASS against SNOWPACK, pooled 0.6421 against 0.4334 (+0.2087), 3 wins of 3. Against the main model (`config/site_main_model.json`, in sample, pooled 0.6513): pooled -0.0092, 2 wins and 1 loss, so it FAILS the main-model rule. About 46 min. No promotion is claimed.
- Seed-127 retrain (`train-early-main-s127-2026-12-27`): winner `r03-m07-process_settle` (genome `2b1d4469a5`), training composite 0.6452 (in sample). About 20 min.
- Seed-128 retrain (`train-early-main-s128-2026-12-28`): winner `r04-x02-process_settle` (genome `11e349ab3a`), training composite 0.6442 (in sample). About 20 min.
- Seed-129 retrain (`train-early-main-s129-2026-12-28`): winner `r05-x01-process_settle` (genome `1bdc2d69b7`), training composite 0.6440 (in sample). About 21 min.
- Clean reduced check of the seed-126 winner (`check-loso-train-early-main-s126-2026-12-27-clean-reduced-3s`, rule b, ran 01:45 to 02:01 UTC, code `bb6b03fb`): PASS against SNOWPACK, 3 wins of 3, pooled 0.6527 against 0.4334 (+0.2193); against the main model (in sample, pooled 0.6513) pooled +0.0014, 2 wins and 1 loss, PASS on the rule. Reported on 27 December; recorded here.
- Clean reduced checks of the seed-127, 128 and 129 winners (rule b): each PASS against SNOWPACK, 3 wins of 3, pooled 0.6538, 0.6538 and 0.6536 against 0.4334. Against the main model: pooled +0.0025, +0.0025 and +0.0023, 2 wins and 1 loss each, PASS on the rule. The margin is about 0.002 on 50 cases against an in-sample main-model score, so read it as level with the main model, not better.
- The seed-127 and seed-128 checks report identical pooled and component scores to four decimals although their winners have different genomes. Not explained yet; verify before relying on either.
- Queued on the Mac: seeds 130 and 131 of the early-season family (rule c). The full-strength check of the seed-129 winner is a dashboard question (snowpack-104-p32), not queued.
- Docs only. No model, score, site or config change; `config/site_main_model.json` is unchanged.

## 2026-12-28 lab: the Mac queue can run the model bank's trainings (ADR-950)
- New command `snowagent lab bank-train` and queue kind `bank-train`: one training of the bank's fixed recipe (`config/model_bank/`), chosen by block of hidden winters and seed. It refuses a plan that trains on a kept-out winter and a computer whose start score is not the bank's, and scores no hidden winter.
- Checked in the cloud against a finished bank model (block 1, seed 101): all 12 rounds' models and scores, the winner and its hardness fix come out identical. Not yet run on the Mac itself; the start-score check covers a difference there.
- `scripts/fit_hardness_fix.py` builds its table in case order, so the same cases always give the same fit (it used to vary in the last digits with the workers' timing).
- `scripts/fit_hardness_fix.py table` takes `--exclude-season`, so those winters' pits are not read at all.
- No model, score or site change; `config/lab.yaml` and `config/site_main_model.json` are unchanged.

## 2026-12-27 lab: seed-126 early-season retrain (winner 0.6459, in sample); facet-hours winter test seed 3 FAILS its rule by one winter (pooled edge over SNOWPACK +0.013, but it loses on 13 of 25)
- Seed-126 retrain (`train-early-main-s126-2026-12-27`, same settings as seeds 120 to 125, `--seed 126`): winner `r07-x02-process_settle`, training composite 0.6459 (in sample, not a held-out score); round-10 locked test on 2023-24 to 2025-26 (38 cases) 0.5854. Finished 16:11 UTC, about 17 min.
- Facet-hours quick winter test, seed 3 (`winter-test-process-facet-hours-quick-s3`): 25 held-out winters, 877 cases. Evolved pooled 0.6295 against SNOWPACK 0.6161 (+0.0134), but evolved loses on 13 of 25 winters, one more than the 12 the rule allows, so the check FAILS. Seeds 0, 1 and 2 passed (+1.2, +1.8, +1.9). Caveats: the start genome's training history is not recorded, and the main model was not scored, so this says nothing about the main model. About 58 min.
- No promotion is claimed. Queued on the Mac: the clean reduced check of the seed-126 winner (rule b) and seed 127 of the early-season family (rule c). Docs only. No model, score, site or config change; `config/site_main_model.json` is unchanged.

## 2026-12-27 lab: full-strength clean check of the seed-124 winner (PASS against SNOWPACK, PASS against the main model on 2 wins of 3); clean reduced check of the seed-125 winner (PASS against SNOWPACK, PASS against the main model); seed-125 retrain finished
- Seed-124 full-strength check (`check-loso-train-early-main-s124-2026-12-26-full-3s-cleanfit`, approved by Ben on the dashboard, 27 December) on the clean hardness refit: PASS against SNOWPACK (pooled 0.6530 against 0.4334, 3 wins of 3); PASS against today's main model on the check's rule (pooled +0.2, 2 wins, 1 loss). About 47 min.
- Seed-125 early-season retrain (`train-early-main-s125-2026-12-27`): winner `r06-m05-process_settle`, training composite 0.6437 (in sample).
- Seed-125 clean reduced check (`check-loso-train-early-main-s125-2026-12-27-clean-reduced-3s`) on the same refit: PASS against SNOWPACK (pooled 0.6538 against 0.4334, 3 wins of 3); PASS against today's main model (pooled +0.2, 2 wins, 1 loss). Reduced run (5 rounds, population 6), about 15 min; the start-genome and in-sample caveats apply.
- No promotion is claimed. Queued on the Mac: seed 126 of the same early-season family (rule c) and seed 3 of the facet-hours quick winter test. Docs only. No model, score, site or config change; `config/site_main_model.json` is unchanged.

## 2026-12-27 lab: full-strength clean checks of the seed-122 and seed-123 winners (both PASS against SNOWPACK, both FAIL against the main model); seed-124 clean reduced check and seed-125 retrain queued
- Seed-122 full-strength check (`check-loso-train-early-main-s122-2026-12-25-full-3s-cleanfit`, approved by Ben in chat on 26 December) on the clean hardness refit: PASS against SNOWPACK (pooled 0.6416 against 0.4334, 3 wins of 3); FAIL against today's main model (pooled -1.0, 1 win, 2 losses).
- Seed-123 full-strength check (`check-loso-train-early-main-s123-2026-12-25-full-3s-cleanfit`, same approval) on the same refit: PASS against SNOWPACK (pooled 0.6459 against 0.4334, 3 wins of 3); FAIL against today's main model (pooled -0.5, 1 win, 2 losses).
- Both checks carry the start-genome caveat and the in-sample caveat for the main model. No promotion is claimed.
- Queued on the Mac: the clean reduced check of the seed-124 winner (rule b) and seed 125 of the same early-season family (rule c). Docs only. No model, score, site or config change; `config/site_main_model.json` is unchanged.

## 2026-12-26 lab: full-strength clean check of the seed-121 winner (PASS against SNOWPACK, FAIL against the main model); clean reduced check of the seed-123 winner (PASS against both)
- Seed-121 full-strength check (`check-loso-train-early-main-s121-2026-12-25-full-3s-cleanfit`, approved as dashboard decision snowpack-104-p29) on the clean hardness refit: PASS against SNOWPACK (pooled 0.6499 against 0.4334, 3 wins of 3); FAIL against today's main model (pooled -0.1, 1 win, 2 losses).
- Seed-123 early-season retrain's clean reduced check (`check-loso-train-early-main-s123-2026-12-25-clean-reduced-3s`) on the same refit: PASS against SNOWPACK (pooled 0.6538 against 0.4334, 3 wins of 3); PASS against today's main model (pooled +0.2, 2 wins, 1 loss). Reduced run; its in-sample incumbent caveats apply.
- Both checks carry the start-genome caveat and the in-sample caveat for the main model. No promotion is claimed. Seed 122's full-strength check is not queued.
- Docs only. No model, score, site or config change; `config/site_main_model.json` is unchanged.

## 2026-12-26 lab: clean reduced check of the seed-122 winner, and the seed-123 retrain (docs only)
- Seed-122 clean reduced check (`check-loso-train-early-main-s122-2026-12-25-clean-reduced-3s`, on the clean hardness refit): PASS against SNOWPACK, pooled 0.65 against 0.4334 on 50 held-out cases, 3 wins and 0 losses; FAIL against the main model (pooled -0.1, 2 wins, 1 loss).
- Seed-123 early-season retrain (`train-early-main-s123-2026-12-25`): winner `r07-m07-process_settle`, training composite 0.6460 (in sample). Its clean reduced check is queued.
- Docs only. No model, score, site or config change.

## 2026-12-26 lab: layers named and cut in one search (ADR-900, off)
- New option `proc_grain_blend: v1-cuts`: the grain network's shares are weighed while the layers are cut, not after. Off everywhere; site, frozen entries and stored models unchanged.
- 95 stored models on hidden winters, over the fourth freeze's recipe: Banff +0.70 on weather alone, +0.84 from a pit; the published measure agrees. The site model itself: about level.
- Trained in from the start (six 60-round trainings): +0.47 at Banff over the frozen recipe, mark +0.5, fails narrowly; a tie with switching it on afterwards.

## 2026-12-26 forecast: an AI weather model as the backup for day 3 snowfall (ADR-890)
- When the nine-model average is missing for the day (Open-Meteo refuses the request on some days), day 3 snowfall at Bow
  Summit, Goat's Eye and Simpson now comes from NOAA's two GraphCast runs averaged, not from GFS alone.
- 2,426 past forecasts through the main model, each winter held out: day 3 miss 2.66 -> 2.46 cm (-7.6 %, range -11.0 to
  -4.2, 5 of 5 winters), false snowfalls 43 -> 19. No day of 15 cm or more is called (GFS called 5 of 58).
- Days with the nine-model average, Parker Ridge, Tak Falls, days 1 and 2 and standard SNOWPACK are unchanged.

## 2026-12-25 lab: clean reduced check of the seed-121 winner (PASS against SNOWPACK, FAIL against the main model); seed-122 retrain
- Seed-121 reduced check (`check-loso-train-early-main-s121-2026-12-25-clean-reduced-3s`) on the clean hardness refit: PASS against SNOWPACK (pooled 0.6482 against 0.4334, 3 wins of 3); FAIL against today's main model (pooled -0.3, 1 win, 2 losses).
- Seed-122 early-season retrain finished 25 Dec (winner `r05-m04-process_settle`, training composite 0.6444, in sample). Its clean reduced check and seed 123 are queued on the Mac.
- Docs only. No model, score, site or config change; `config/site_main_model.json` is unchanged.

## 2026-12-25 clean full-strength checks of the seed-117 and seed-120 early-season winners (docs and lab only, no model change)
- Both full checks were run again on the clean hardness refit (`hardfix-refit-clean-s118-s119-2026-12-24`, which leaves out the three fixed held-out winters; ADR-246). Against SNOWPACK both PASS, each winning all three winters: seed 117 pooled 0.6547 against 0.4334 (+0.2213), seed 120 pooled 0.6476 (+0.2142).
- Against the main model: seed 117 PASS on the check's rule (pooled +0.0034, 2 wins 1 loss); seed 120 FAIL (pooled -0.0037, although it won all three winters). The main model trained on these winters, so that comparison is against an in-sample incumbent.
- No promotion is claimed. The start-genome caveat in the check logs still applies. No model, site or score change.

## 2026-12-25 InfoEx local tools: dates for unnamed weak layers, and a test of the stored models (ADR-795)
- The tools now give layers with a blank name their date, from the layer's ID or the days it was in use. `check` counts them.
- `snowagent-infoex bank` compares how about 100 stored models rank on the records and on hidden pits. The answer stays in the vault.
- Built and tested on invented files only. No model, score, site or forecast change.

## 2026-12-25 InfoEx local tools: training with the records, on the owner's computer only (ADR-791)
- `snowagent-infoex train` trains the snowpack model on the pits and the vault's weak layers and snow depths. `train-export` copies out the
  model settings and nothing else. No model on the site has changed.

## 2026-12-24 InfoEx local tools read InfoEx's own download (ADR-785)
- InfoEx gives one file with several tables stacked in it. The tools now read that layout, drop records repeated across files,
  and list place names in the vault (`snowagent-infoex locations`) for the owner to match to plots. `check` reports every file
  it cannot read, not only the first, and how much of each key column it understood.
- Column names came from the owner; built and tested on invented files only. No model, score, site or forecast change.
- `check` no longer stops when one file holds both avalanche problem tables. It also counts how the layer and stability-test
  columns are filled in, without showing any cell.
- Where the weak layer table has no dated layer names in a winter, the names used in the other tables stand in.
- A blank avalanche trigger is no longer taken for a natural release when the column is missing from another winter's file.

## 2026-12-25 blind test: the fourth 2026-27 freeze, and the code it needs (ADR-801, switches off)
- Frozen: today's main model with Hedstrom new-snow density, the steady grain blend and the layer cuts (`process_settle-eca70207d4`).
  It is scored on Banff plot pits dug after the freeze, beside the 3 December entry. It decides nothing by itself.
- `proc_grain_blend` (off): the tested network blend as a gene, in numpy, with its 21 networks in `config/grain_blend_v1.npz`.
- The blind test scores an entry with the layer thickness odds it was frozen with, as it does the hardness fix.
- Off everywhere else: no site, map or forecast change.

## 2026-12-25 lab: drawn layers as one best set of cuts (ADR-790, switch off)
- `col_layer_cuts` weighs every set of layer cuts at once, priced by how thick real pit layers usually are, in place of the six joining rules.
- 95 stored models on winters hidden from them, ours, Banff weather-only / from a pit / Parker: +0.69 / +0.45 / +0.59 / +1.01; published +0.58 / +0.27 /
  +1.04 / +0.54. Best cuts alone (+0.08 mean) and thickness odds alone (+0.12) fail. On the site model alone about level.
- Off by default: no site, map or forecast change. Report: best-layer-cuts-2026-12-25.

## 2026-12-25 Profiles page: fix for an undated reported surface hoar layer; reading of "fracture on surface hoar"
- The Tak Falls profile stopped loading: a reported layer seen on the surface, with no burial date yet, was under new snow,
  and the page tried to print the missing date. Such a layer is now labelled by the day it was seen ("SH seen 22 Dec").
  The one-page plot sheet says the same instead of "undated".
- The sighting behind it ("Strong planar fracture at 40cm on surface hoar layer") was read as hoar on the surface. Words that
  say something broke or slid on surface hoar now mean buried, at the depth given (report reader `min-read-2`). This changes
  the reported layers from the next build. No model, score or forecast change.

## 2026-12-25 the nine weather models are fetched in the evening (ADR-845)
- `snowagent update fetch-models` makes only the two Open-Meteo requests, for a run at 00:05 UTC when the service's daily limit
  starts again; the 13 UTC run was refused on its first two days. `from_hour_utc` in the two configs sets the earliest hour
  (6 brings the old rule back). The forecasts used are about 12 hours older. Tests in `tests/unit/test_model_runs.py`.

## 2026-12-24 InfoEx local tools: the vault's own disk image is recognised as encrypted
- `vault create` makes an encrypted disk image, but the check asked macOS only about the volume inside it, which it reports
  as not encrypted, so every real vault was refused. The check now also asks about the disk image (macOS's list of open
  images, the image's own header, then `hdiutil isencrypted`, which gave no answer for an open vault). A plain image, or no
  answer from macOS, is still refused. Tested on imitated macOS answers. No model, score, site or forecast change.

## 2026-12-25 our own instability measure, first round (ADR-880, research only)
- New separate tool in `scripts/instability_measure/`: storm, persistent and deep slab parts from published signs, evolved with
  each winter hidden in turn and judged on public bulletins. All three parts miss their pass marks against plain weather.
  Not shown anywhere; no model, score, site or forecast change. Decision support research, not an avalanche forecast.

## 2026-12-25 instability measure, round two: learned from Swiss pits (ADR-881, research only)
- The buried-layer parts now learn from open Swiss block-test pits. They still miss their marks alone; added to plain weather they
  help a little, which needs a test on unseen days. Not shown anywhere; no model, score, site or forecast change.

## 2026-12-25 instability measure fixed for one spring test (ADR-882, research only)
- Weather plus our buried-layer number, with its rules, pass marks and scorer, fixed before any 2026-27 bulletin is read. Not shown
  anywhere; no model, score, site or forecast change.

## 2026-12-27 the locked persistent slab number fails on Jasper's bulletins (ADR-941)
- Scored once on eight winters: 0.572 against 0.581 for weather alone. The instability tab says the gain is for Banff only (page text only).

## 2026-12-27 stronger weak-layer slab version tried and stopped (ADR-940, research only)
- No room over the locked form on 14 used winters (+0.004, needed +0.010). The July 2027 entry is unchanged.

## 2026-12-27 instability tab lists the tests on unseen winters (ADR-930)
- Page text and one table only (`web/instability.html`): persistent slab and deep slab against weather alone, 2022-23 to 2025-26. The unproven label stays; no number shown for today changes.
- Winter 2022-23 scored once: persistent +0.040, unclear on its own; its daily weak layers matter (0.054).

## 2026-12-27 locked instability measure scored on 2023-24 to 2025-26 (ADR-930, research only)
- Persistent slab holds against plain weather (+0.042); deep slab fails (-0.005). A follow-up on used winters finds the daily weak layers do help persistent slab (a lead).
  No model, score, site or forecast change; the July 2027 test stands.

## 2026-12-26 instability tab, unproven; storm part stays plain weather (ADR-883, experimental)
- New page `instability.html` and a daily file `research-data/region/live/instability.json`: storm, persistent and deep slab ranks for the
  steep high spots against ten past winters, with how often the bulletin listed the problem on such days. Labelled unproven.
- The storm part's second try does not beat plain weather (0.695 against 0.694), so the page shows weather for storm and says so.
- The snowpack model, its scores, the map and the locked spring test are unchanged.

## 2026-12-24 InfoEx local tools: fatality-related records left out (ADR-780)
- The owner lists dates (and a place if he wants) in the vault's `settings.yaml`. Those records are dropped from every table
  before any check, and those days leave the avalanche comparison. Nothing is scored until the list is filled in.
- Built and tested on invented files only. No model, score, site or forecast change.

## 2026-12-24 clean hardness-fix check of the seed-119 winner (docs and lab only, no model change)
- The seed-119 full check was run again on the clean hardness refit (`hardfix-refit-clean-s118-s119-2026-12-24`, which leaves out
  the three fixed held-out winters; ADR-246). Against SNOWPACK: pooled 0.6569 against 0.4334, 3 wins 0 losses (PASS). Against
  the main model: 2 wins 1 loss, PASS on the check's rule, with a very small pooled margin (in-sample incumbent). The earlier
  unclean full check had 0 wins 3 losses against the main model.
- No promotion is claimed. The start-genome caveat in the check log still applies. No model, site or score change.

## 2026-12-24 clean hardness-fix check of the seed-118 winner (docs and lab only, no model change)
- The hardness fix was refitted without the three fixed held-out winters (ADR-246), and the seed-118 full check was run again on
  it. It was not clean before. Against SNOWPACK: pooled 0.6504 against 0.4334, 3 wins 0 losses (PASS). Against the main model:
  -0.0106, 0 wins 3 losses (FAIL). The earlier unclean check had -0.0031 against the main model.
- Seed-119 clean full check queued on the Mac (approved, dashboard `snowpack-104-p27`). No model, site or score change.

## 2026-12-23 lab: clean draw-5296 check of the seed-117 winner; seed-120 retrain
- The hardness fix refit without draw 5296's winters (`hardfix-refit-draw5296-2026-12-22`) feeds the clean draw check of the seed-117 winner: **PASS** against SNOWPACK (pooled +0.147, 3 wins of 3 on 58 held-out cases). Level with the main model (+0.0009; that comparison is in-sample for the main model).
- Seed-120 early-season retrain finished; its reduced promotion check is queued. Seed-119 full check re-queued after the runner stopped it.
- Lab records only. No model, score, site or config change, so verification numbers are unchanged.

## 2026-12-24 main model: eight small rules switched on together (ADR-680)
- The site's main snowpack at the plots now ages facets near the ground into depth hoar, grows depth hoar slowly under weaker
  gradients, draws at most 8 layers in April or deep snow (not at Parker Ridge), keeps melt grains longer in a warm snowpack,
  settles deep old snow faster after a pit, trusts facets on rounded snow less, breaks down crusts near the ground sooner and
  has a ground 0.5 K colder from 1 February. Each had gained too little to pass alone. No retrain.
- Verification: rebuilt models on hidden winters +0.94 on our score and +1.06 on the published one (mean of four); one look at the
  locked winters +1.14 and +1.14. Banff from a pit is level there. New main model id 4a58533d4e (was 1cbb9e3acc).
- The regional map keeps the model without the eight rules (`config/region_live.yaml`).
- Fixed: the site's run did not pass the day of the year to the column model, so date-based rules could not act there.
- Also tested: training from scratch with the rules (-0.84) or with a surface-temperature fix (+0.20). Neither is kept.

## 2026-12-24 the daily sensor check sees depth sensors that read their own height (ADR-740)
- `ops.sensor_health.own_height`: a depth sensor that loses its echo reports its mounting height; the check now also sees
  it on a deep pack, where the step is under the 50 cm of a jump. Reports only: no data, forcing, model or score changes.
- Replay, October to May 2016 to 2026: 13 spells missed until now (Bosworth Lower 6, Bow Summit 4, Big Bend 2, Simpson 1),
  no false one. Tests in `tests/unit/test_sensor_health.py`.

## 2026-12-24 "What if 30 cm of new snow fell?" on the Profiles page (ADR-695)
- The main model's newest forecast run again with 30 cm of new snow in its first day, beside the forecast as it stands, after 1, 2 or 3 days, with what changes in plain words and how far past winters say to trust it.
- New daily step `what_if` (`src/snowagent/ops/what_if.py`) writes `<season>_main_whatif.json` per plot, listed in
  `sites.json` as `main_whatif` (a new optional key). It takes about 15 s per plot in December. A plot that fails loses
  its card, never the update. Display only: no model, forecast, score or existing file changes.
- Page: `web/what-if.js`, `web/research-data/what_if.json`. Tests in `tests/unit/test_what_if.py`.

## 2026-12-24 season outlook test, and a hidden outlook for 1 February 2027 (docs only)
- `docs/lab/experiments.md`: the season outlook (a past date's snowpack run on through other winters' weather) misses
  its marks from a 24 December start; nothing is shown on the site.
- `docs/lab/spring_pass_rules_2026-27.md`: dated line for one hidden outlook saved on 1 February 2027 and scored once
  after the season. No model, setting or score changes.

## 2026-12-24 Stop reaches a lab job whose step is just starting
- `lab/services/jobs.py`: a Stop that arrived just before a step's process existed was missed by that step, which then
  ran to its end. The runner now ends it. Found by a CI failure of the job test; new test covers it.

## 2026-12-24 the regional map shows where it is unsure (ADR-743)
- The daily run steps every spot of the regional map ten more times on slightly different weather and saves how many of
  the ten draw another layer type (`research-data/region/live/unsure.json`). For the current snowpack, the page folds that
  into the number beside each layer and the "How sure the layers are" colour. At past Parks pits the map was right on 82% of
  the snow where the runs agreed and 48% where three or more differed. The page warns that high ground reads too sure.
- Display only: the map's layers, the main model and all verification numbers are unchanged.
- New: `src/snowagent/web/map_copies.py`, `scripts/build_map_copies_fit.py`, `web/research-data/region/weather_copies.json`.
  Tests in `tests/unit/test_map_copies.py`.

## 2026-12-24 Today page: how unusual today is against past winters (ADR-747)
- Each plot card says whether the snow is thin, deep or usual for the date against the same date in past winters with
  station measurements, with one tick per winter, and when the model's ground layer is unusually soft or hard.
  `web/unusual.js`, `web/research-data/past_winters.json`, `scripts/build_past_winters.py`. Display only: no model or score
  changes. Checked against 111 past Banff pits first; the share of weak grains and of crusts failed and is not shown.
  Tests in `tests/unit/test_web_unusual.py`.

## 2026-12-24 pit reading errors fixed (ADR-775)
- SnowPro files entered from the surface down (`LayerDown=1`) are read the right way up: Parker Ridge 2007-04-19 was
  upside down and 2009-03-05 had lost all its layers. Grain sizes such as ".5" are 0.5 mm, not 5 mm.
- Grain types filled in for Simpson 2019-01-02, and graupel, rime and noted sun-crust symbols read on open-winter charts.
  No record from the check winters or this winter changes.
- Rebuild the pits with `snowagent obs profiles`, then `snowagent lab import` and `lab build-cases`.
- Main model rescored on every open-winter case built from the corrected pits (2,160 forecasts, cases unchanged): Banff
  weather-only 64.66 -> 64.74, from a pit 66.94 -> 67.03; Parker Ridge 65.46 -> 65.50 and 67.80 -> 67.75. No model change.

## 2026-12-24 the regional map builds on the compiled column model, with identical numbers (ADR-750)
- `fastcol.run_at` reads a compiled run on the way: the depth every hour and the column at chosen hours. The daily
  regional build (`ops/region_live.py`) and the past-winters columns (`scripts/region_terrain/carver_at_point.py`) use
  it; Python still runs by itself whenever the compiled copy cannot be vouched for.
- The daily station check reads each station's weather once for its 17 snowfall factors instead of 17 times.
- 24 December's build: 289 s before, 160 s now (4-core cloud), the spot file identical byte for byte. Past winters: 48 columns
  46 s before, 11 s now, every file identical. No rule, setting, schedule or published number changes; verification
  numbers are unchanged. Tests in `tests/unit/test_fastcol.py` and `tests/unit/test_region_live.py`.

## 2026-12-24 the column model's physics tested against known answers (ADR-620)
- `tests/unit/test_lab_known_answers.py`: heat conduction, a cooling surface, melt, settling and water entering cold
  snow against textbook answers. One bug on record: the surface temperature lags behind a thin top element.
- Two lab switches, off by default: `col_surface_joint` (surface solved with the snow below) and `col_tidy_keep` (a
  vanishing element hands over its water), in the Python and compiled versions. They tie on open winters without a
  retrain, so the main model, its numbers and the site are unchanged. `max_genes` 108 -> 110.

## 2026-12-24 April's melt and facet errors fixed together, tested, not adopted (ADR-605)
- Six fixed genes, off by default (`proc_st_albedo_old`, `proc_st_turb_b`, `proc_st_warm_c`, `proc_st_warm_scope`,
  `proc_st_facet_mult`, `proc_st_round_mult`), in the reference code and the compiled copy; `Forcing.station` marks hours
  whose air temperature is a plot station's. `max_genes` 114. Lab only: the main model, the site and the regional map
  are unchanged (320 of 320 Banff tests identical), so verification numbers are unchanged.
- Nested pick on open station winters +0.24 at Banff weather-only (-0.46 to +0.98) against a mark of +0.5: fails.

## 2026-12-23 a page where forecasters judge profiles blind (ADR-590)
- `web/judge.html`: a real past pit beside three unlabelled predictions of it (main model, best standard SNOWPACK, the
  previous pit carried forward) in random order; the pick goes to the Netlify form `blind-judge`. Built by
  `scripts/build_blind_judge.py`, tallied by `scripts/tally_blind_judge.py`. Display and data collection only: no model,
  setting or score changes. Tests in `tests/unit/test_web_judge.py`.

## 2026-12-24 ten-day range of snow depth on the Today page (ADR-690)
- The Today cards of Bow Summit, Goat's Eye and Simpson show an 8-in-10 snow depth range for days 3, 5, 7 and 10 and the
  most typical day-ten profile, from 11 GEFS ensemble runs through the main model. On eight past winters the range error was
  27% smaller than the usual change's, and the range held 80% of the readings.
- New: `ops/ten_day.py`, `ingest.gefs.extract_ten_day`, `config/ten_day_range.json`, `scripts/ten_day/fit.py`,
  `web/ten-day.js`; daily archive `archive/forecasts/gefs_ten_day`. Tests in `tests/unit/test_ten_day.py`.
- The model, its profiles, 3-day forecasts and verification numbers are unchanged.
- Same day: refitted to the main model with the eight rules of ADR-680 (still 27% better than the usual change), the runs now
  carry the date the calendar rules need, and the dates and small profile fit narrow cards.

## 2026-12-24 the 3-day forecast on nine weather models, on the Today page (ADR-611)
- The daily fetch keeps nine models' weather at the five plots (`ops/model_runs.py`, `config/model_runs.json`); the build
  runs the main model's newest forecast on each, and `web/nine-models.js` shows the nine depths, their range and how often
  past depths fell outside it. Display only: the forecast itself, its layers and all scores are unchanged.
- Tested and not adopted (ADR-610): the nine models' average temperature in the forecast. Closer to the thermometers on day
  3, but the forecast depth and layers are no better. Tests in `tests/unit/test_model_runs.py` and
  `tests/unit/test_web_nine_models.py`.

## 2026-12-23 the confidence bar uses ten runs on slightly different weather (ADR-580)
- The daily run steps the main model ten more times per plot for the live season, each on weather that drifts by
  about the size of the known input errors, and saves how many of the ten draw another kind of grain in each shown
  layer (`<season>_main_spread.json`, listed in `sites.json` as `main_spread`). The Profiles page folds that into the
  layer confidence bar and the hover text. On past winters, layers the ten disagreed on matched the next pit about
  half the time, against more than 8 in 10 where they agreed; it held on six hidden winters.
- Display only: the shown profile is still the one run on the weather as measured, and its layers, scores and
  verification numbers are unchanged. The daily update takes up to about 90 seconds longer per plot.
- New: `src/snowagent/web/weather_copies.py`, `web/weather-copies.js`, `scripts/build_weather_copies_fit.py`,
  `web/research-data/weather_copies.json`. Tests in `tests/unit/test_weather_copies.py`.

## 2026-12-24 raw files to scores in one command (ADR-760)
- `bash scripts/rebuild_scores.sh` rebuilds the test cases from the raw files, scores the main model on the open winters
  and compares every score with the stored ones; it succeeds only when all are exactly the same. Guide:
  `docs/lab/rebuild.md`. New: `src/snowagent/lab/services/rebuild.py`, `config/rebuild_reference.*`,
  `config/rebuild_requirements.txt`. Tests in `tests/unit/test_lab_rebuild.py`.
- No model, setting or score changes, so verification numbers are unchanged.

## 2026-12-23 Profiles page marks new weak layers "less certain" (ADR-566)
- A weak layer of the main model that has appeared inside the snowpack in the last 3 days gets a dashed box, the words
  "new, less certain", a hover line and a note. Display only: `web/new-weak.js`, no model or data change.
- Checked on past pits (open winters, three Banff plots): such layers were in the pit 66% of the time from weather alone
  and 58% from a pit, against 92% and 93% for other weak layers. Verification numbers of the model are unchanged.

## 2026-12-23 a daily check for stuck, jumping, silent or drifting sensors (ADR-521)
- `update build` checks the 26 sensors the site's plots read, October to May, and lists faults in the site's data notes
  and in the daily report (`sensor_health.summary_line`). It changes no data, forcing, model or score.
- Replayed over the mornings of eleven winters (2016 to December 2026): catches Lookout's stuck humidity in 4 days, Bow
  Summit's 2.21 m depth readings (20 of 25 spells) and both runaway gauges. New finding: Bow Summit's humidity has read too wet
  since autumn 2021. Tests in `tests/unit/test_sensor_health.py`.

## 2026-12-23 the lab's column model runs about 90 times faster, with identical numbers (ADR-545)
- `lab/agents/fastcol.c`, `fastcol.py`: the hourly loop compiled with the computer's own C compiler on first use. The
  Python code stays the reference and runs by itself whenever a rule differs from the compiled copy, another model
  family runs, or there is no compiler.
- Case files load about twice as fast; the tougher bars read only the day of weather they use; the second opinion builds
  its weather once per case.
- `scripts/check_fastcol.py`: bit-for-bit check against Python on built cases. Tests in `tests/unit/test_fastcol.py`.
- No rule, setting or score changes: the main model (genome 7152a43151) reproduces its stored scores exactly on all 1,080 open cases,
  weather-only and from a pit. Verification numbers are unchanged. Cached training predictions are made once more.

## 2026-12-23 the day in plain sentences on the Today page (ADR-522)
- Each plot's card on the Today page now says in a few plain sentences what the pack is made of from the top down, the weak
  layer to watch first, what changed since the last pit, and when to trust the model less. It replaces the two short lines
  on the weak layer and the last pit.
- Written by fixed rules (`web/plain-summary.js`) from files the site already publishes: no new daily step, and the model
  and its verification numbers are unchanged. Tests in `tests/unit/test_web_plain_summary.py`.

## 2026-12-23 plot-level wind in the lab at Goat's Eye and Simpson (ADR-410)
- Past winters now take the reanalysis wind at these two plots instead of ridge-top stations, as the live site does.
  New optional `wind_from` date per station in `config/lab.yaml`; the 2026-27 blind-test weather is unchanged.
- Rerun `snowagent lab import` and `snowagent lab build-cases` in every lab data root. Older lab scores at these plots are not
  comparable with new ones.
- Verification, Banff check winters, main model minus the re-picked best SNOWPACK: published +0.4 from a pit and +1.5
  weather-only (were +1.1 and +3.8), both within chance; our score +3.0 and +10.0 (were +5.4 and +12.7).

## 2026-12-23 mixed layers on the profiles page (ADR-504)
- Profiles page: a layer that is part-way between two grain types shows its second type as a narrow strip, in the hover
  text and in the table, "FC (RG)". Pits show the second type their observer wrote (`g2` in the pit record). The main
  model's comes in new flag bits of its layer rows (8 rounds, 16 facets, 32 depth hoar, 64 fragments).
- Match with past pits, second types included, open winters: weather-only Banff +2.1, Parker Ridge +2.2; from a pit +0.8
  and +0.4 (the last within chance). First types, weak-layer flags and both scores are unchanged by construction.
- Lab: `col_mixed_draw` (second type in a forecast's `grain_form`), `col_pit_mix_fac` and `col_pit_mix_dhp` (a start pit's
  second type as a head start), all off. `max_genes` 105 -> 108. Tests in `test_lab_mixed_start.py`,
  `test_web_mixed_layers.py`.

## 2026-12-23 research page: scores before and after each main model change (ADR-530)
- New table below "Latest updates": all 20 changes to the site's main model since 22 November, with our score and the
  published measure before and after, on past and check winters, from a pit and weather-only. A day that records a new main
  model shows the same table. Data in `web/research-data/model_changes.json`.
- Only numbers already measured; gaps say "not measured". A pull request that changes the main model must add its entry
  (unit test and `scripts/research_updates.py check`). No model, score or daily step changed.

## 2026-12-23 daily check of the snow load against the Sunshine snow pillow (ADR-498)
- `update build` step `pillow_check`: the main model's water and density at Goat's Eye beside the Sunshine Village pillow,
  the load each day added, and the kept 3-day forecasts' precipitation, with one plain line for the daily report
  (`archive/pillow_check/<season>/report.md`). It says when the gap is outside what past winters showed.
- Check only: no change to the model, the site or any score. Tests in `tests/unit/test_pillow_check.py`.

## Lab results: seed-118 full-strength check and seed-119 reduced check, both PASS against SNOWPACK — 2026-12-22 (ADR-148)
- Seed-118 full-strength check (10 rounds of 12, three fixed winters): pooled 0.6558 vs SNOWPACK 0.4334 (+0.2224),
  3 wins of 3; against the main model FAIL (pooled −0.3 as printed, 1 win, 2 losses). Seed-119 reduced check: pooled
  0.6603 vs 0.4334 (+0.2269), 3 of 3; against the main model PASS (+0.1 as printed, 1 win, 1 loss). Both carry the
  ADR-243 caveat (hardness fix fitted on the held-out winters). No promotion. Details in `docs/lab/training.md`. Docs only.

## 2026-12-23 when to trust a profile less, on the profiles page (ADR-458)
- Profiles page: a note above the main model's profile when the model's own snow is deep (150 cm or more) or warm or
  wet (mean above -3 C, or any wet layer, in snow 60 cm or deeper). It gives how such profiles scored against the next
  pit in past winters (`web/trust-less.js`, `research-data/trust_less.json`, `scripts/build_trust_less.py`).
- Eight conditions were tested against a pass mark written first; these two passed. On winters the model never saw,
  flagged Banff profiles scored 7.7 points lower from weather alone and 6.0 lower from a pit.
- Parker Ridge is flagged for warm or wet snow only; deep snow did not lower its scores.
- Display only: the model and its verification numbers are unchanged. Tests in `tests/unit/test_web_trust_less.py`.

## 2026-12-23 the regional map's raw weather is kept as issued (ADR-514)
- `update fetch` copies every complete RDPS and HRDPS run at the map's spots once to `archive/forecasts/region/`
  and puts kept runs back when the extract is missing, so a fresh container no longer loses days the Datamart has
  dropped (about 7 weeks kept).
- Backfilled from the daily update's extracts: RDPS 18 Oct - 23 Dec 2026, HRDPS 22 Oct - 23 Dec, no missing days
  (8 MB). Runs before 20 December mostly hold the first 24 h only.
- The model and its verification numbers are unchanged. GFS is not copied: the public AWS archive keeps every run.

## 2026-12-23 main model: the hardness step under facets is kept (ADR-506)
- The learned hardness fix flattened the step between a facet or depth hoar layer and the layer under it. Where the model
  drew at least one step, both layers now move half-way to bring it back (`proc_hardfix_step: split`). Hardness only.
- Verification on hidden open winters with rebuilt models (206 Banff tests): the score that asks for a weak layer drawn weaker
  than its slab +9.6 from a pit and +4.0 weather-only (90% ranges above zero). Our score -0.02 and -0.02, published measure
  +0.05 and -0.08: no measurable change. False weak layers on the strict count 0.11 to 0.23 and 0.12 to 0.28 per test.
- Main model id 1cbb9e3acc (was 7152a43151). No retrain, no locked-winter look.

## 2026-12-23 day 3 of the main model's forecast takes its snowfall from nine weather models (ADR-405)
- `scripts/forecast_blend/`: fetch of nine models' past forecasts (Open-Meteo Previous Runs), leave-one-winter-out
  scoring against the depth sensors, and `stage2.py`, which reruns past forecasts through the main model with the
  water swapped. A nine-model average passes for hours 48-72 (miss 3.08 -> 2.82 cm, false 5 cm calls 25 -> 11, each
  of three winters held out) and fails for hours 24-48 against HRDPS.
- `ops/model_blend.py`, `config/forecast_blend.json`: `update fetch` stores the nine models' hourly precipitation at
  Bow Summit, Goat's Eye and Simpson once a day; `ops.main_model.main_forecasts` uses their scaled average for hours
  48-72. Without the day's file the forecast keeps GFS water. The page names the source on each forecast.
- The snowpack model, its nowcast and the standard SNOWPACK forecasts are unchanged, so pit verification numbers
  are unchanged. Forecast verification: the numbers above; the daily forecast check keeps scoring day 3.

## 2026-12-23 when each layer formed, and why, on the profiles page (ADR-466)
- Profiles page: a list under the main model's profile gives each layer's burial date and the weather behind its grains
  (`web/layer-dates.js`). Dates are only as exact as past pits allow: a day before the winter's first pit, a range for snow
  already there at the last pit, none for snow newer than it.
- Checked on 139 layers dated by observers in 80 past pits: half within 1.5, 8 and 11 days in those three cases.
- Display only: the model and its verification numbers are unchanged. Tests in `tests/unit/test_web_layer_dates.py`.

## 2026-12-23 a one-page plot summary to print (ADR-490)
- New page `web/plot-sheet.html`: one Letter or A4 page per study plot with the main model's latest profile, the tracked
  weak layers, what changed since the last pit (with the past hit rates), reported surface hoar, the last pit's test
  breaks and room for field notes. Linked from the Today cards and the Profiles page.
- Display only, from files the site already publishes: no new daily step, and the model and its verification numbers are
  unchanged. Tests in `tests/unit/test_web_plot_sheet.py`.

## 2026-12-23 two tougher bars beside every score (ADR-456)
- Competitions, promotion checks and winter tests also compare each agent with the usual pit of other winters and with a
  real pit from the same plot up to two weeks earlier, in the terminal and in the lab app. `snowagent lab bars` adds
  them, with the published measure, to an older competition.
- Research page: "Every score beside its bars", on winters hidden from the rebuilt models, and two rows for the
  earlier pit in "How large is the lead?".
- Reporting only: no score, pass rule or model behaviour changed.

## 2026-12-23 spring 2027 pass rules written down in one place (ADR-452)
- New `docs/lab/spring_pass_rules_2026-27.md`: every check planned on the 2026-27 pits, with the versions compared,
  which scores are official (as issued where saved), the pass mark, what a pass or fail leads to, and the order of
  the looks. Existing marks (ADR-239, 261, 263, 271) are copied unchanged.
- New marks, written before any score: Tak Falls snowfall 1.30 against 0.956, the retrained model's one look at
  2026-27, a reading for the Tak Falls plot setup, and fixed versions for the ideas parked "for spring pits", which
  stay for interest only.
- Docs only: no code, model, score or site change. No 2026-27 pit or score file was read to write it.

## 2026-12-23 main model: three rules that no longer help are switched off (ADR-450)
- Each of the 27 rules of the site's main model was switched off in turn and scored on past open winters (Banff and
  Parker Ridge, on weather alone and from a pit). 24 still help.
- Off on the site's model from now: wind packing of surface snow (`proc_sw_wind`), the surface hoar growth rule
  (`proc_sw_hoar`, growth falls back to the column model's own rule) and fast faceting of dry snow on wet snow
  (`proc_sw_wet`). The code of all three stays; the previous model is in `config/site_main_model_previous.json`.
- Verification, all three off against the model before, open winters: Banff weather-only +0.34 on our score
  (95% range +0.19 to +0.49) and +0.08 on the published measure; Banff from a pit +0.13 and +0.01; Parker Ridge
  unchanged in every case. Main model id 7152a43151 (was 7ab692eacb). No retrain, no locked-winter look.

## 2026-12-23 what to check when you dig, on the profiles and front pages (ADR-474)
- Profiles page: a card names up to three layers of the main model's profile most likely to be another kind of snow in the
  pit, with how often past pits had something else there, and the crusts or buried hoar the model tends to leave out. The
  front page gives the layers in one line per plot (`web/what-to-check.js`, `research-data/what_to_check.json`,
  `src/snowagent/web/what_to_check.py`, `scripts/build_what_to_check.py`). It follows the day's profile; no new daily step.
- On past open winters, each counted from the others, named layers were wrong 49% of the time at Banff on weather alone and
  40% from a pit, the other layers 12% and 11%. Parker Ridge 53% and 39%, against 10% and 11%.
- Display only: the model and its verification numbers are unchanged. Tests in `tests/unit/test_web_what_to_check.py`.

## 2026-12-23 the regional map's daily numbers are kept as issued (ADR-470)
- Each daily build keeps the whole regional run as it was issued: per spot the current layers, depth and instability and
  the forecasts to 72 hours, with the run's settings (`archive/region_live/<season>/issued/`, write-once).
- The 19 runs published from 7 to 22 December were recovered from the published site and added.
- The region check compares pits and reports with what the map showed that day, depth included, instead of with today's
  rerun where a kept day exists.
- The model, the map and their numbers are unchanged. Tests in `tests/unit/test_region_live.py` and `test_region_check.py`.

## 2026-12-23 where the last pit's tests broke, on the profiles page (ADR-444)
- Profiles page: the stability test breaks of the last pit with a test are marked on the main model's profile (dotted
  line and cross), carried down as snow buries them, with a card that always gives the past repeat rate
  (`web/pit-breaks.js`). Marks stop after 30 days. Every plot, Tak Falls included.
- The rate shown is 45% within 10 cm at the next pit, against 31% by chance, measured for the mark as drawn. The 54%
  against 29% found on 22 December compared a wider tolerance with a narrower chance.
- Display only: the model and its verification numbers are unchanged. Tests in `tests/unit/test_web_pit_breaks.py`.

## 2026-12-23 reported surface hoar beside the model's facets (ADR-482)
- Weak layer page: reported surface hoar and the model's own facets, depth hoar and surface hoar are drawn side by side
  on one depth axis for the chosen day, and the table names the model layer at each reported depth (`web/weak-beside.js`).
- The page gives the share of the snow the model's weak layers fill, and says a match is not proof the model found the hoar.
- Display only: the model and its verification numbers are unchanged. Tests in `tests/unit/test_web_weak_beside.py`.

## 2026-12-23 weak layer page: a pit restart no longer reads as a storm (ADR-438)
- Fix: after the model restarted from a pit, the weak layer page counted the pit's extra or missing water as new snow. In the
  three days after 18 restarts the new snow was 44 mm off on average, now 9 mm. 15 false storm slab hints go, 6 missed ones
  appear, and the "loading" status follows.
- Layers and burial dates are carried across a restart by the rule of ADR-437, so some layer names change. The dates
  are not shown to be more accurate against observers' own dates (mixed at 18 layers).
- Display only: the model and its verification numbers are unchanged. Tests in `tests/unit/test_weak_layers.py`.

## 2026-12-23 how reliable the regional map's layers are (ADR-440)
- Regional map: each layer in a spot's profile shows how often past Parks pits agreed with that kind of layer; new colour
  "How sure the layers are", a "Past pit checks" switch with every past pit's result, and a table by height
  (`web/region-reliability.js`, `web/research-data/region/reliability.json`, `scripts/build_map_reliability.py`).
- Corrected the page's note on facets, which still described the open-slope rule removed by ADR-402.
- Display only: the model, the map's layers and their verification numbers are unchanged. Tests in
  `tests/unit/test_map_reliability.py`.

## 2026-12-23 reported surface hoar on the profiles page (ADR-437)
- Profiles page: surface hoar people reported near the plot is drawn on the main model's profile as dashed lines, by
  burial date and depth, with a card listing the reports (`web/reported-hoar.js`). Covers Tak Falls once it is live.
- Fix: reported layers kept the wrong place after the model restarted from a pit (8.0 cm off on average at 24 past
  layers, now 4.6 cm). A lone public depth without a snow depth no longer gets a date of its own, and pit layers
  keep the date their observer wrote. The weak layer page uses the same file.
- Display only: the model and its verification numbers are unchanged. Tests in `tests/unit/test_reported_hoar.py` and
  `tests/unit/test_web_reported_hoar.py`.

## 2026-12-23 regional map, past winters: open slopes facet like forest spots (ADR-402)
- New map setting `combined_v5` (default): `combined_v4` with its 418 open-slope spots rerun without the 2.5x faceting
  slow-down (10,032 runs on the Mac, `region_columns.py run --variant combined_v5 --open-only`). The other 244 spots
  and every older setting are byte-identical. At the changed spots the share of the 1 March pack that is facets rises from 24% to 69%
  on average and crusts fall from 2.1 to 0.5 a profile.
- The instability and persistent-slab colours for the new setting use constants fitted on older settings and are not
  rechecked. Map data grows from 55 to 77 MB. Main model and plots unchanged.

## 2026-12-23 what changed since the last pit (ADR-420), and a fix for the profiles page
- Fix: the profiles page stopped loading for a main model run started from a pit when it drew second-opinion rounding
  facets (Bow Summit and Goat's Eye since the 22 December update). `unlikelyCount` in `web/app.js`; test added.
- New card "Since the last pit" on the profiles page and one line on each Today card: snow depth, hardening, facets in new
  snow and the pit's weak layers, each with how often it held at past pits (`web/since-pit.js`,
  `web/research-data/since_pit.json`, `scripts/build_since_pit.py`).
- Display only: the model and its verification numbers are unchanged. Tests in `tests/unit/test_web_since_pit.py`.

## 2026-12-23 research page: claims brought in line with the evidence
- `web/research.html`: new table "How large is the lead?" with both measures, against the best SNOWPACK and a simple
  guess, and with the ridge-wind fault marked. Softened or corrected: "keep only what wins", level with a second
  observer, false weak layers, the value of a start pit, the pit ceiling, "blind" instability numbers, the deep slab
  0.81, the regional map against a simple guess, and how the locked winters are used.
- `web/research.js`: the 9 December milestone uses the measured scores (64.5 against 56.1, lead +8.4) instead of an
  estimate against an older SNOWPACK figure (+9.2).
- `web/deep-slab.html`: the regional share is marked as picked on past winters.
- Wording and reported numbers only: no model behaviour or verification run changed.

## 2026-12-22 regional map: open slopes facet like forest spots (ADR-402)
- `config/region_live.yaml`: `open_slope_genes` is empty, so the live regional map no longer slows faceting 2.5x on
  open slopes. At 183 past Parks pits the map's layer-type match rises from 65.7% to 72.6% (better in 8 of 8 winters),
  false crusts fall from 121 to 74; this winter's 12 pits, checked once: 68% to 82%.
- `scripts/region_terrain/rule_fix_pits.py`, `rule_fix_report.py`: the test (grain and crust settings at the pits,
  leave-one-winter-out choice). Crust-only settings did not pass and are not adopted.
- The main model and the plots are unchanged, so their verification numbers are unchanged. The past-winters view of
  the map still shows runs made with the old rule.

## 2026-12-22 spring retrain tools and dress rehearsal (ADR-291)
- `snowagent lab spring close / verify / blind-final`: fingerprint a winter's pits once, check nothing moved, and give
  the blind winter's one official ADR-271 verdict (refused before 1 July after the winter; written once).
- The stability check, the named-layer check and `scripts/fit_hardness_fix.py` no longer pick "the newest three
  winters" or "2023-24 and later" by date: they read the training loop's named locked winters and blind winter, so
  adding 2026-27 in spring cannot quietly shift them.
- `SNOWAGENT_REHEARSAL_BLIND` lets a dress rehearsal play a past winter as the blind one; it can only keep more
  winters out, never fewer. `scripts/spring_rehearsal.sh` and `scripts/spring_tools.py` run the spring steps on it.
- No model behaviour changed, so verification numbers are unchanged.

## 2026-12-22 Tak Falls is a live plot (ADR-353)
- Fifth study plot on the site: Tak Falls (Yoho), from `config/site_tak_falls.yaml`, with Bosworth Lower's temperature
  and humidity as measured (`stations_as_measured`, new switch in `baseline.assemble`; no other plot sets it).
- The daily fetch adds GFS and HRDPS at the plot (`archive/forecasts/tak_falls/`), backfilled for this season. Public
  reports are searched near the plot too. The upload form lists it. Tests in `tests/unit/test_site_tak_falls.py`.
- Fix: a stuck summer reading no longer silences a snow depth sensor for the next winter (`snow_depth_plan`; Bosworth
  Lower, June 2026). Seasons that already used their sensor are unchanged.
- ADR-307 corrected: Bosworth Lower's record starts in November 2015, not May 2021. No model or Banff change.

## 2026-12-22 reported surface hoar on the regional map (ADR-341)
- The daily regional run saves, with each nowcast profile, how deep every past day's snow surface lies now
  (`surfaces`), and writes `reported_hoar.json`: the surface hoar layers people reported this winter (MIN, pits,
  MIN profile photos), dated at the nearest spot, grouped across the region and found in every spot's snowpack.
- Region page, "This winter": colour by a reported layer's depth now, crosses where it was reported, a dotted line
  in the spot profiles and a table of layers and reports. Display only: the model, its layers and verification
  numbers are unchanged. Tests in `tests/unit/test_region_hoar.py`, `tests/unit/test_region_live.py`.

## 2026-12-22 experiment log brought up to date
- `docs/lab/experiments.md` now covers 2 October to 22 December 2026: 40 rows filled in afterwards for October and
  November, and 27 rows for 20 to 22 December tests that lived only on unmerged branches or in report folders
  (failed, stopped and still-running tests included). It says how to add a row when a branch will not be merged
  (a note in `lab/analysis/experiment-log-inbox/` in the project folder). Records only: no model, score, site or
  config change, so verification numbers are unchanged.

## 2026-12-22 chance of a big snow day on the Today page (ADR-352)
- New: calibrated chance of 15 cm or more in a day for the next three days at Bow Summit, Goat's Eye and Simpson, from
  31 GEFS runs (`ingest/gefs.py`, `ops/storm_chance.py`, `config/storm_chance.json`). Held-out skill 0.19 / 0.17 / 0.11
  on days 1 / 2 / 3; the ensemble ties with one GFS run. The 3-day 30 cm chance failed its check and is not shown.
- Model behaviour and its verification numbers are unchanged. Tests in `tests/unit/test_storm_chance.py`.

## 2026-12-22 research page: "Latest updates", written each day (ADR-340)
- New section near the top of the research notes page, read from `web/research-data/updates.json` (in the deploy
  list): one entry a day with what changed in the main model and on the site, every lab test of the day and how it
  came out (failed ideas included), the main model's name, settings fingerprint and changed settings, and the day's
  scores. The newest three days are open, older ones folded; tests that are not marked important are folded too.
- The daily update writes the entry (docs/operations.md step 4c) with `scripts/research_updates.py`
  (`src/snowagent/web/research_updates.py`) in an academic register, with published sources cited in the text and
  listed in full under each day; the script refuses internal identifiers and fills in the main model.
  First entry: 22 December (the pit second-opinion main model, the 21-22 December merges and lab results).
- Page and data only: model behaviour and verification numbers unchanged. Tests in
  `tests/unit/test_research_updates.py`.

## 2026-12-22 Goat's Eye humidity while Lookout is stuck (ADR-371)
- From 15 September 2026, Goat's Eye takes humidity from Simpson Lower, then Stanley Lower, moved to plot height, when
  Lookout has no good reading; the GFS day-1 fill is the last resort. At other plot-height sensors Simpson Lower's
  hourly error is 8-14 points, against 17-26 for the GFS fill. The lab import follows the same recipe, so this
  winter's lab cases stop using the stuck 100%. New recipe key `rh_from`; past winters are unchanged, so no past
  verification number moves. Tests in `tests/unit/test_goat_humidity.py`.

## 2026-12-22 groups of similar snowpacks on the regional map (ADR-365, field check not passed)
- `snowagent.web.region_groups`: the daily live map build writes `live/groups.json`, 3 to 6 groups of named slopes
  whose modelled profiles look alike (layer types by height 70%, snow depth 30%; idea from Horton et al. 2025), for
  now and each forecast step. `web/region.js` offers them under "Colour by" in the "This winter" view with a short
  table (summary, depth range, typical spot); the default view is unchanged and the page works without the file.
- Check on 193 past field pits (91 same-week pairs, 2014-15 to 2022-23): pits near same-group spots are not
  measurably more alike than others (gap +0.033, p = 0.70), so the view is labelled a summary of the model only.
  Tests in `tests/unit/test_region_groups.py`. No model, score or verification change.

## 2026-12-22 Tak Falls new-site test (ADR-307)
- Tak Falls (Yoho) test labs `config/lab_tak.yaml` and `config/lab_tak_asis.yaml` (area keys `tak`, `tak_asis`, site
  code `TAK`): about 130 never-seen pits, Bosworth weather, ERA5 precipitation, nothing fitted to the site. Scored
  once: the main model beats best standard SNOWPACK on our score in every setup. On the published measure it ties with
  pits (first setup, Bosworth moved to plot height) or wins by +2.1 (Bosworth as measured). Tests in
  `tests/unit/test_tak_falls.py`. No model, site or Banff verification change.

## 2026-12-22 likely hardness range for each layer (ADR-360)
- Profiles page, main model only: a thin line across each layer from one hand hardness step softer to one step harder,
  with the range in the hover text and the layer table, and how often past pits fell inside it (91% overall, 82% for
  melt forms and ice). Also fixes the notes and table under the simulated profile printing over each other on wide
  screens. `layer_confidence.json` gains a `hardness` entry; its other entries are unchanged. Model and
  verification numbers unchanged. Tests in `tests/unit/test_layer_confidence.py`.

## 2026-12-22 heat flow by grain type (ADR-277, tested, not adopted)
- New fixed lab genes `col_cond_fc_mult` and `col_cond_dh_mult` (default 1 = no change) let facets and depth hoar
  conduct heat less well than other snow of their density. On open past winters the best version is within 0.2 of
  the main model at Banff and behind at Parker Ridge; every random draw keeps the main model. Genes stay off, so
  model behaviour and verification numbers are unchanged. Tests in `tests/unit/test_lab_grain_conductivity.py`.

## 2026-12-22 — Second opinion from the weather-only run for from-a-pit forecasts (ADR-278)
- Lab switch, off by default: a pit-run layer of fragments, rounds or melt forms that the same model on weather alone
  has faceted is drawn as rounding facets, at its own presence and not as a weak layer. Fixed genes
  `proc_pit_second`, `_frac`, `_prob`, `_keep`; `max_genes` 104.
- Main model with it on, open winters from a pit: our score Banff +0.57, Parker +0.09; published measure Banff
  +0.71, Parker +0.47. Locked winters (one look): up on both measures in both areas. Weak-layer counts unchanged.
- Site (takes effect when merged): the main model's file carries the rule (genome 7ab692eacb; ce78241e6f kept in
  `site_main_model_previous.json`). Under a pit, such layers show as rounding facets; the weak layer tracker and the
  deep slab check do not count them as weak layers. Weather-only runs, depths, hardness and the regional map are
  unchanged. Verification: the lab numbers above are the from-a-pit numbers of the new site genome.

## 2026-12-22 forecast snowfall shortfall diagnosis and forecast-check spike filter (ADR-311)
- Daily forecast check: depth-sensor spikes that pass station QC are dropped before scoring, and the report adds the
  days the forecast itself called 5 cm+ next to what the sensor got. Model and verification numbers unchanged.
- Past-winter test of three forecast-water fixes (plot snowfall gene, per-plot factor, lagged runs): none passed,
  not adopted. Scripts in `scripts/forecast_snowfall/`. Test in `tests/unit/test_forecast_check.py`.

## 2026-12-22 regional map reaches Parker Ridge (ADR-289)
- 128 new map columns between Saskatchewan Crossing and Parker Ridge (zone "North end"), 24 past winters, from a
  taller north terrain box so their horizons are whole; the map build reads both columns files. The daily regional
  run adds Big Bend as a station (sensor x1.3, ADR-181) and the 12 Parker Ridge, Hilda Peak and Saskatchewan Glacier
  spots are re-matched to it each day instead of Bow Summit. Parker plot pits 2019-23: 9.7 vs 11.0 cm typical
  depth miss. Main model unchanged. Tests in `tests/unit/test_region_live.py` and `tests/unit/test_region_map.py`.

## 2026-12-22 region check labels MIN pit pictures read by eye (ADR-299 addendum)
- `obs region-check` labels each MIN pit picture "machine-read" (SnowPilot chart reader) or "read by eye" (other
  pit pictures, transcribed by hand). Model and verification numbers unchanged. Test in
  `tests/unit/test_region_check.py`.

## 2026-12-22 SnowPilot profile photos in MIN reports read into layers (ADR-299)
- New `snowagent obs min-profiles`: finds MIN reports whose photos are SnowPilot profile charts, reads each chart into
  layers (heights, hardness, grain form and size, moisture, tests) and keeps the result in
  `observations/min_profiles/<season>/`. `obs region-check` now reads them first and compares them with the regional
  map like pits, labelled as machine-read MIN photos. Check data only. Needs the free `tesseract` command. Model and
  verification numbers unchanged. Tests in `tests/unit/test_snowpilot_chart.py` and `tests/unit/test_min_profiles.py`.

## 2026-12-22 layer confidence on the profiles page (ADR-288)
- The main model's profile shows how sure it is of each layer: a grey bar beside each layer, hover text and a table
  column with the share of past pits that showed each kind of grain at that depth (counted on 26 open winters, checked
  on held-out and, once, locked winters). Weak-layer flags add how often pits had faceted grains and a clear weak layer
  near such a layer. Model and verification numbers unchanged. Tests in `tests/unit/test_layer_confidence.py`.

## 2026-12-21 InfoEx local-only verification tools (ADR-280)
- New separate command `snowagent-infoex` for checking the model against InfoEx records on the owner's own computer:
  encrypted vault (macOS disk image), refuses to run under an AI agent, outside a terminal, in the repository or a
  cloud folder; reads only listed fields; results stay in the vault and are not shown unless asked; shareable
  aggregate summary off until the owner allows it. Guide in `docs/infoex-local.md`.
- `scripts/build_infoex_model_files.py`: the main model's weak layer tracker and deep slab files for past winters,
  on public weather alone, for the checks to compare against.
- Built and tested on invented sample files only (`tests/unit/test_infoex.py`). No model or site change, so
  verification numbers are unchanged.

## 2026-12-21 reported surface hoar on the weak layer tracker (ADR-276)
- The weak layer tracker page gains "Surface hoar people reported": surface hoar from MIN reports within 15 km and
  the plot's pits, placed in the main model's snowpack, named by burial date and followed day by day (table and
  dotted lines on the chart). Built by the daily update with the tracker files. Model and verification numbers
  unchanged. Tests in `tests/unit/test_reported_hoar.py`.

## 2026-12-21 flat-lined humidity QC (ADR-272)
- Station QC marks humidity suspect when it reads exactly the same value for 14 days or more; those hours take the
  weather fill. Catches the Lookout sensor stuck at 100% since March 2026 (Goat's Eye humidity). New unit test. Site
  model behaviour changes only at Goat's Eye (humidity from the fill); verification numbers to be updated after the
  next lab import.

## 2026-12-21 daily regional deep slab reading kept as issued (ADR-263)
- The daily regional run keeps that day's deep slab reading in `archive/region_live/<season>/deep_slab/<day>.json`,
  written once and never rewritten, for a single scoring against this winter's bulletins in spring.

## 2026-12-21 second outside audit fixes (ADR-261)
- Deep slab page: the regional ladder shows the range between the two halves of the past-winter check instead of one
  in-sample percentage; trust text says the summary was picked after the results and gives a fair weather figure.
- Research page: wording corrected on test winters, random-winter checks, "not memorised", the second observer,
  the honest recipe test and the regional deep slab number; adds the copy-the-last-pit baseline and the one official
  spring result.
- New test: the frozen 2026-27 blind-test model must reproduce its freeze-time scores on a fixed synthetic lab.

## 2026-12-21 — regional map check against this winter's pits and MIN (ADR-262)
- New lab command `snowagent obs region-check`: keeps a daily snapshot of the regional map's profiles, scans the MIN
  feed near the map's spots, and sets each 2026-27 pit transcription and MIN report beside its nearest spot (distance,
  height, aspect). Check only, off the site; no model behaviour changed, so verification numbers are unchanged.
- `ingest.min.update` takes an optional set of points (default: the plots, as before).

## 2026-12-21 research notes: the genome as one picture (ADR-189)
- `web/research.html` "The main model's settings": the colour strip is replaced by a genome map, one panel per process
  (snowfall, settling, facets, near-surface facets, depth hoar, crusts and melt, surface hoar, new snow and wind,
  reporting). Switches are drawn as on/off switches (or a row of dots when they pick one of a few ways), dials as
  gauges across their allowed range with the standard value ticked. A dot marks genes moved from the standard value;
  genes idle behind an off switch are faded. Tap or hover shows what a gene does and its exact value. The full list
  stays underneath, folded.
- `docs/lab/genome_labels.json` gains a short name and a picture panel per gene; `web/research-genome.js` rebuilt.
  Page-only change: no model, data or score change.

## 2026-12-20 site overhaul follow-up (ADR-256)
- Deep slab page: the regional ladder table and run line no longer push the page sideways on a phone; the regional label drops a decision number.

## Site overhaul step 3: research notes brought to 20 December — 2026-12-20 (ADR-256)
- `web/research.html`: opens on "Where things stand, 20 December" with the model against a second observer part by
  part; new "What we tested this week" (published yardstick, Parker Ridge loss, 19 Dec system check, ranked misses,
  facet hardness); measured ceiling (about 67) in "How we test"; new "The main model's 3-day forecasts" section;
  blind test re-scored with this winter's reanalysis; path to 70 rewritten as the outcome of the 13 Dec list;
  regional deep slab result. Changes table gains 13-20 Dec rows (`web/research.js`). Long tables and older
  instability checks fold into summaries.
- Phones: no page is wider than the screen any more (long menu choices wrap, genome strip, regional map columns and
  station table, deep slab run details).

## Site overhaul step 2: Today front page, simpler profile viewer, How it works page — 2026-12-20 (ADR-256)
- `web/index.html` is now "Today": one card per study plot (snow depth, 7-day change, the main model's depth in
  3 days on the forecast, the top buried weak layer from the tracker, last plot pit, a small layer column), built by
  `web/today.js` from files the site already publishes. No data file changes.
- The profile viewer moves to `web/profiles.html`, controls first (pinned on wide screens). The "Weather input" menu
  is shown as two choices, Model and View (now, forecast day 1-3); test versions sit under "Other model versions".
  `#mode` stays the record of the choice, so `?mode=` links and the app's logic are unchanged.
- The method text moves to `web/how-it-works.html`. Old links still land: front-page links with a plot, season, time
  or model go to `profiles.html`, and `#agent-lab`, `#modules`, `#about` go to "How it works".
- Menu: Today, Profiles, Weak layers (tracker and deep slab flags as tabs), Regional map, Research. Regional map:
  spot filters folded under one summary line.
- Tests: menu pages and current markers, old-link redirects, weak-layer tabs; deploy list gains the new files.

## Site overhaul step 1: quick fixes — 2026-12-20 (ADR-256)
- Every page: an "Updated" stamp in the top menu from `data/status.json` (new shared `web/site.js`, deployed); on phones
  the menu is one row that scrolls sideways instead of wrapping.
- Profiles page: season menu says "+ forecasts" (not "+ GFS", which has been HRDPS first since 19 Nov), status line says
  "latest forecast run" and "1 pit"/"N pits"; stale "status as of 22 Nov" and "13 Dec" labels removed; the main-model
  summary adds the published-yardstick lead over the best SNOWPACK and the Parker Ridge loss.
- Regional map: the two data warnings fold into one "How far to trust this map" box; the live label drops its internal
  decision number. Weak layer tracker: plain column names; it and the deep slab page drop their back links.
- Research notes: summary tiles and status brought to 20 December.
- Page text only; no data file, model or score changes. Test added (update stamp on every page).

## Daily regional deep slab number on the deep slab page — 2026-12-20 (ADR-255)
- The daily regional run (`region_live`) answers the deep slab questions at its steep named spots at or above 2,200 m
  and writes `web/research-data/region/live/deep_slab.json`: per day the share of spots at 6+ points, the ladder step
  and the measured chance from ADR-254, with the run's ids. `deep-slab.html` shows it first ("Regional start zones").
  `spots.json.gz` and the map are unchanged. No number fitted on this winter. Tests added.

## Deep slab flags at regional start-zone spots — 2026-12-20 (ADR-254)
- `scripts/deep_slab/region_daily.py`, `region_eval.py`: the flags at 96 steep spots above 2,200 m, ten winters. The
  share of spots at 6+ points ranks bulletin "deep slab likely" days at 0.81 against 0.56 for plain weather (0.80
  and 0.83 on the two halves). Study only; no site or model change.

## Deep slab flags on the research site (experimental) — 2026-12-20 (ADR-253)
- `deep-slab.html` in the site menu and the research notes; the daily main-model run writes its day files
  (`web/research-data/deep_slab/`), so this winter follows each morning's update. `*_main.json` unchanged. Tests added.

## Research preview: deep slab flags (Conlan and Jamieson 2017) — 2026-12-20 (ADR-251)
- `snowagent.web.deep_slab`: the paper's 11-question checklist; nine questions answered from the main model's layers
  and the plot's hourly weather, two left for the forecaster. Sum, the paper's bands and a measured chance from ten
  winters of bulletins. `scripts/deep_slab/` (daily runs, held-out check), `scripts/build_deep_slab.py`,
  `web/deep-slab.html` (not linked or deployed yet). Tests added.
- Verification (bulletins 2012-13 to 2021-22, one winter held out): rank skill 0.65 against 0.61 for plain weather,
  not shown to beat it; sum never reached "likely" without the field questions. No model or score change.
- ADR-252: looser "softer" and depth rules, picked on 2012-17 and tested on 2017-22, did not hold up (0.59 against
  0.62); the paper's rules stay. `scripts/deep_slab/refine.py`.

## Lab results: seed-117 ADR-243 reduced re-run and seed-118 reduced check, both PASS against SNOWPACK — 2026-12-20 (ADR-148)
- Seed-117 reduced re-run under ADR-243: pooled 0.6595 vs SNOWPACK 0.4334 (+0.2261), 3 wins of 3; against the main model
  +0.0006 (PASS, inside the spread). Seed-118 reduced check: pooled 0.6580 vs 0.4334 (+0.2246), 3 of 3; against the main
  model −0.0009 (FAIL). Both carry the ADR-243 caveat (hardness fix fitted on the held-out winters). No promotion.
  Details in `docs/lab/training.md`. Docs only.

## Mac queue kind `hardness-fit`: refit the hardness fix without named winters — 2026-12-20 (ADR-246)
- New `snowagent lab hardness-fit --fit-id ID --exclude-season S ...`, and the Mac queue kind `hardness-fit`, which
  runs it on the Mac (owner's choice B on snowpack-104-p23). It builds the training table once, fits without the named
  winters and publishes `hardness_fix.json` for `check-loso --hardfix` (ADR-245). Tests added. No model, score or
  site change.

## `check-loso --hardfix FILE` — 2026-12-19 (ADR-245)
- A check can now use a hardness fix refitted without its held-out winters from a Mac queue entry (which cannot set
  `SNOWAGENT_HARDFIX`). Tests added. No model or score change.

## Fix: Parker Ridge training pits no longer leak held-out, locked or blind winters into check folds — 2026-12-19 (ADR-244)
- Audit finding: `check-loso` folds of training runs with `--train-area` (seed 111 onward) trained on the area's pits
  from the held-out winter and the locked winters 2023-25; only the Banff cases were held out. The area's 2026-27 cases
  were not barred either. Area cases of the blind winter, the run's excluded winters and the case set's held-out
  winters are now left out and listed in the plan. Tests added. No model or score change; past check verdicts of those
  runs were optimistic and need re-checking.

## Fix: the main model file loads as a check's second bar — 2026-12-19 (ADR-243)
- `check-loso`'s default `--main-model config/site_main_model.json` stopped every check at the start: that file holds
  the genome under `genome`. Genome files of that shape now load. Test added. No model or score change.

## Lab results: seed-115 early-season reduced check PASS; seed-116 retrain finished — 2026-12-18 (ADR-148)
- Caveat (ADR-243, 19 Dec): the PASS verdicts in this entry and in the next two came from checks that trained their folds on the locked winters 2023-26 and did not score the main model. They are not a promotion case; the honest rule is `check-loso` as of ADR-243, and these runs need re-checking under it before any claim.
- Seed-115 early-season winner (`train-early-main-s115-2026-12-17`, genome `train-early-main-s115-2026-12-17/10/1`). Reduced check (5 rounds of 6, 3 fixed winters): PASS, pooled 0.6555 vs SNOWPACK 0.4334 (+0.2221), 3 wins of 3, 0 losses. The fold winner is the run-produced agent `r05-x01-process_settle` in all three folds, not the start genome.
- Seed-116 early-season retrain (`train-early-main-s116-2026-12-17`, 10 rounds of 12, same settings as seed 115): finished, winner `r05-x02-process_settle` at training composite 0.6449 (round-1 start 0.6428). Its reduced check (5 rounds of 6, same winters) passed: pooled 0.6586 vs SNOWPACK 0.4334 (+0.2252), 3 wins of 3, 0 losses. Its full-strength check passed (see the entry below).

## Promotion checks made honest: locked winters out, main model scored, caveats stated — 2026-12-19 (ADR-243)
- Audit finding: all 46 recent promotion checks (27 Nov to 18 Dec, about 142 Mac hours) trained their folds on the locked winters
  2023-26, and none scored the main model, so every one passed against plain SNOWPACK without saying anything about
  beating the main model. No fold winner was adopted, so the site model is unaffected.
- `check-loso` now keeps the locked winters out of fold training (`--include-locked` to resume an older check),
  scores today's main model by default and prints the same rule against it (`passed_vs_main`), and lists caveats
  (hardness fix fitted on the held-out winters, start genome history not recorded).
- Training runs and checks drop the 2026-27 blind winter and later; the locked winters are named and cannot move
  quietly when a season is added.
- No model, score, site or data contract change; verification numbers unchanged.

## Regional map: this winter's snowfall re-matched to the stations every day — 2026-12-19 (ADR-242)
- The daily regional spots now refit each station's HRDPS snowfall factor to its depth sensor every run and use it
  half-way. Judged on the week after each fit, station depth error 5.9 -> 4.2 cm (11.1 -> 5.2 cm since 9 Dec). Old
  winters (ERA5 analogue): away pits unchanged, plot pits -2.7 cm, held-out stations -4.0 cm.
- Region page and this winter's label: the "runs short after storms" note is replaced by a note on the daily re-match.
- Main model, plots, blind test and past-winter map unchanged. `anchor_test.py` gains the `anchor_station_half` variant.

## Stuck-gauge check catches a gauge that stops after a storm — 2026-12-19 (ADR-240)
- Bow Summit's precipitation gauge has read 266.1 mm since 11 Dec; the 18 Dec storm (depth sensors +14 to +16 cm) went in as 0 mm because the ADR-113 check compared start and end of a run that began on a settling pack.
- `ingest.fts360.stuck_gauge_hours` also measures the rise from the run's lowest depth, with a snow-pillow veto. On 2020-26 records it adds Bow 15-19 Dec 2026 and Bow 25 Dec 2025-7 Jan 2026; nothing at Sunshine.
- Site forcing only; lab weather and scores unchanged. Not on the site yet.

## Lab results: seed-116 draw 7127 PASS and seed-117 retrain — 2026-12-19 (ADR-148)
- Seed-116 early-season winner (`train-early-main-s116-2026-12-17`, genome `/10/1`), random-winter draw (`--random-winters 3 --draw-seed 7127`, ADR-166; 3 of 25 winters): PASS, pooled 0.6352 vs SNOWPACK 0.4510 (+0.1842) on 57 held-out cases, 3 wins of 3, 0 losses. Reduced configuration (5 rounds of 6), so a weaker test than the full-strength check.
- Seed-117 early-season retrain (`train-early-main-s117-2026-12-18`, same settings as seeds 111 to 116): winner `r03-x01-process_settle` (genome `/10/1`), training composite 0.6447, level with seed 116 (0.6449). Flat from round 3. Its reduced promotion check is queued on the Mac.
- Docs only: no model, score, site or config change. No promotion claimed.

## Lab results: seed-116 early-season full-strength check PASS — 2026-12-18 (ADR-148)
- Seed-116 early-season winner (`train-early-main-s116-2026-12-17`, genome `/10/1`), full-strength promotion check (10 rounds of 12, 3 fixed winters): PASS, pooled 0.6565 vs SNOWPACK 0.4334 (+0.2231), 3 wins of 3, 0 losses. Fold winners are run-produced agents (`r06-x01-process_settle` in 2020-21; `r09-x02-process_settle` in 2021-22 and 2022-23), not the start genome.
- Its reduced check passed earlier (PASS, pooled 0.6586); its random-winter draw (seed 7127) is queued on the Mac.
- Seed-117 early-season retrain queued on the Mac under the same settings (approved on the dashboard).
- Docs only: no model, score, site or config change. No promotion claimed.

## Lab results: seed-116 early-season reduced check PASS — 2026-12-18 (ADR-148)
- Seed-116 early-season winner (`train-early-main-s116-2026-12-17`, genome `train-early-main-s116-2026-12-17/10/1`, training composite 0.6449). Reduced check (5 rounds of 6, same three fixed winters 2020-21, 2021-22, 2022-23): PASS, pooled 0.6586 vs SNOWPACK 0.4334 (+0.2252), 3 wins of 3, 0 losses. Fold winners: `r04-m02-process_settle` (2020-21, 0.7223 vs 0.4642), `basemerge-main` (2021-22, 0.6142 vs 0.3943), `r04-m02-process_settle` (2022-23, 0.6815 vs 0.5004).
- Ran 14:58 to 16:52 UTC on 18 December (about 2 h) on the Mac. Its published measure was not run (the R package `sarp.snowprofile.alignment` is not installed).
- Queued on the Mac: the full-strength check of this winner, and a random-winter draw (`--random-winters 3 --draw-seed 7127`, ADR-166).

## Lab results: seed-115 early-season full-strength check PASS — 2026-12-18 (ADR-148)
- Seed-115 early-season winner (`train-early-main-s115-2026-12-17`, genome `train-early-main-s115-2026-12-17/10/1`). Full-strength check (10 rounds of 12, same three fixed winters 2020-21, 2021-22, 2022-23): PASS, pooled 0.6550 vs SNOWPACK 0.4334 (+0.2216 on 50 held-out cases), 3 wins of 3, 0 losses. Fold winners: `r09-m01-process_settle` (2020-21, 0.7223 vs 0.4642), `r06-x01-process_settle` (2021-22, 0.6042 vs 0.3943), `r09-m01-process_settle` (2022-23, 0.6852 vs 0.5004).
- Ran 07:55 to 14:56 UTC on 18 December (about 7 h) on the Mac. Its published measure was not run (the R package `sarp.snowprofile.alignment` is not installed).
- Docs only: no model, score, site or config change. No promotion claimed.

## Parker SNOWPACK switch, off by default — 2026-12-17 (ADR-239)
- `config/parker_snowpack_switch.json` (off): at Parker Ridge, runs that start from a pit could use the best standard SNOWPACK (or Adriana Kensington) instead of the main model. Both pinned as of today.
- `snowagent lab parker-switch-check`: the one check on the 2026-27 Parker spring pits (1 March to 30 June), after the spring closes; pass rule fixed now. `--rehearsal <open winter>` tries the plumbing.
- No model, score, site or data contract change; verification numbers unchanged.

## Lab results: seed-114 early-season winner checks PASS (reduced and full) — 2026-12-17 (ADR-148)
- Seed-114 early-season winner (`train-early-main-s114-2026-12-16`, genome `/10/1`). Reduced check (5 rounds of 6, 3 fixed winters): PASS, pooled 0.6544 vs SNOWPACK 0.4334 (+0.2210), 3 wins of 3, 0 losses. Full-strength check (10 rounds of 12, same winters): PASS, pooled 0.6594 vs SNOWPACK 0.4334 (+0.2260), 3 wins of 3, 0 losses.
- Fold winners are run-produced agents in both checks (`r04-x01-process_settle` in every fold for the reduced check; `r03-x02-process_settle` in 2020-21 and 2022-23 and `r07-m01-process_settle` in 2021-22 for the full check), not the start genome. Recorded in `docs/lab/training.md`.
- Docs only: no model, score, site or config change. No promotion claimed.

## Published similarity beside our score in checks — 2026-12-16 (ADR-237)
- Promotion checks and winter-by-winter tests now also score held-out forecasts on the published profile similarity (Herla et al. 2021) and print it under the rule: per agent, and evolved minus SNOWPACK / main model with a 90% range. Shown for comparison only; the pass/fail rule and picking are unchanged. Skipped with a stated reason when R or the package is missing.
- No model, score or data contract change; verification numbers unchanged.

## Lab results: seed-113 early-season full-strength check PASS — 2026-12-16 (ADR-148)
- Seed-113 early-season winner, full-strength promotion check (10 rounds of 12, 3 fixed winters): PASS, pooled 0.6526 vs SNOWPACK 0.4334 (+0.2192), 3 wins of 3, 0 losses. Fold winners are run-produced agents (`r08-m07-process_settle` in 2020-21 and 2021-22, `r10-x01-process_settle` in 2022-23). Recorded in `docs/lab/training.md`.
- Seeds 111 to 113 now all pass their full-strength checks. Seed-114 retrain queued on the Mac under the same settings (approved on the dashboard).
- Docs only: no model, score, site or config change.

## Lab results: seed-112 early-season full-strength check PASS — 2026-12-16 (ADR-148)
- Seed-112 early-season winner, full-strength promotion check (10 rounds of 12, 3 fixed winters): PASS, pooled 0.6589 vs SNOWPACK 0.4334 (+0.2255), 3 wins of 3, 0 losses. Fold winner is the run's own `r03-x02-process_settle` in all three folds. Recorded in `docs/lab/training.md`.
- Seed-113 full-strength check queued on the Mac next, under the same settings.
- Docs only: no model, score, site or config change.

## Unreleased — 2026-12-14
- ADR-232 site fixes from the outside audit: Go to observation shows the scored profile and its scores; failed loads keep the plot shown; weak layer tracker rebuilt daily; Parker/status text updated; previous-model file, regional provenance fields, README banner. No model or score change.

## 0.1.0 — 2026-09-30
- Pinned native SNOWPACK build (b324cbd) + upstream MST96 example check.
- Typed contracts (terrain unit, weather meta, checkpoint, layer/profile, forecast request/result).
- DEM/land-cover/boundary ingest with CRS/units/no-data validation; slope, aspect, horizons, sky view,
  exposure proxy; configurable terrain units.
- Weather adapter with explicit units/UTC, availability times, gap QC and leakage guards.
- Terrain-conditioned forcing with single-owner corrections (engine `PERP_TO_SLOPE=TRUE`).
- Write-once, hash-verified checkpoints; history replay from explicit snow-free start; advance with actuals.
- Forecast branching, seeded scenario ensemble, what-if branches, per-unit/member/lead profiles,
  map-ready GeoJSON/CSV, mass budget, point/profile query, plots.
- Synthetic demo fixture; 67 tests (unit + real-engine integration).
- Verification numbers: none against real data yet (synthetic only).

## 0.2.0 — 2026-09-30
- `snowagent obs inventory`: Propagation Labs header parser (icon glyphs, unit mix, missing spaces),
  per-profile QC flags, duplicate and device-GPS detection, study-plot consensus locations.
- Uploads 2023-24, 2024-25, 2025-26: 136 profile files (64 study-plot, 64 test, 8 unclassified);
  38 with parseable header text, 34 with HS, 0 with machine-readable layers.
- Filename-date parser for all naming conventions seen (ambiguous/invalid dates flagged, never guessed);
  folder-layout classifier for the differing season structures; whitespace-tolerant header labels.
- Derived Goat's Eye and Bow Summit study-plot locations recorded (flagged as derived).

## 0.3.0 — in progress
- Observed-profile builder (`observed_profiles.jsonl`): height above ground, hardness index, pit-bottom trim,
  de-duplication (content hash, identical layers, same-pit heuristic), location QC against site medians,
  printed-UTM conversion.
- Exact structured parsers: SnowPro 2.1 / 3.x / Plus XML (1997-2014) and CAAML v5 (niViz, 2018-19).
- Image transcriptions (`observations/transcriptions/`, schema `transcription-1`, IACS 2009 / OGRS symbols,
  unreviewed) with validator and guide.
- Wave 2 complete: 480 transcriptions (466 profiles, 14 non-profiles), all valid; blind re-read QA (36 pairs)
  and image-vs-exact QA (25 pairs) in ADR-017. Observed set: 1,059 unique observations, 732 usable at the five
  study plots (Bow Summit 257, Goat's Eye 218, Tak Falls 128, Vermilion 89, Simpson 40), 1996-97 to 2025-26.
- Fixes: transparent PNGs rendered on white; one vertical conversion for layers/temperatures/tests (ADR-018);
  locale-dependent SnowPro dates; agreement metric now covers depth-only charts.
- No model behaviour change; no verification numbers (no real weather forcing yet).
- First real-data baseline (2021-22 to 2025-26, three plots): FTS360 stations + ERA5, SNOWPACK flat-plot
  columns; numbers in docs/verification/baseline_2021_2026.md. Stability scheme MO_SCHLOEGL_MULTI_OFFSET
  (ADR-022); gauge and snow-depth QC (ADR-023).

## 0.3.1 — 2026-10-01
- GFS ingest re-extracts a run whose CSV lacks requested points or leads (an early 3-point test extract of
  2023-01-15 caused the single hindcast IndexError); the archive sync replaces such a copy with the full one.
- Hindcast skips (with a reason) a GFS run that lacks the plot's point instead of erroring.
- Hindcast caches each completed pit-lead (artifacts/hindcast/runs/results) so restarts resume.
- Retry-path engine test pins MO_MICHLMAYR, the scheme under which its abort fixture is reproducible (ADR-022).

## 0.4.0 — 2026-10-01
- `snowagent era5-transfer`: per-plot ERA5 temperature offset and precipitation catch ratio from the 2021-26
  station seasons (config/era5_transfer.yaml, ADR-025).
- `snowagent baseline --era5-only` (ERA5 with those constants), season ranges (`--seasons 1996-2020`) and
  `--workers` (process pool); snow depth also scored against GHCN-Daily records (`hs_check_ghcnd`).

## 0.5.0 — 2026-10-01
- User-confirmed plot locations (ADR-026); Goat's Eye moved 467 m, elevation 2190 m (DEM; headers disagree).
- ERA5-only transfer: phase method (monthly wet/dry temperature offsets, cold/warm precipitation ratios) adopted
  over the constant method by leave-one-season-out (`snowagent era5-transfer-loso`); 1996-2026 rerun.
- CaSR v3.2 ingest (`snowagent ingest casr`, ADR-028); tested against ERA5 by LOSO and not adopted (worse 7/7).
- Observation-noise checks (`baseline/obs_noise.py`, ADR-027): pit-vs-pit scores, test-failure support,
  chance-level coverage; signed hardness difference in compare_profiles.
- DTW similarity via r/dtw_similarity.R (sarp.snowprofile.alignment 2.0.2 from the CRAN archive, ADR-029).
- Verification numbers updated (docs/verification/baseline_2021_2026.md).

## 0.6.0 — in progress
- Direction (ADR-058): evolving a forecast agent that predicts observed snowpack structure is the primary purpose; CLAUDE.md product goal updated; SNOWPACK is the incumbent agent.
- `snowagent ingest byk`: the user's 2014-2020 logger-database exports archived in archive/byk_export and converted
  per station (ADR-030); `fts360.load_station` joins them with the FTS360 API records under the same QC, and the
  baseline, calibration and snow-depth checks use it.
- Snow pillow SWE (FTS360 `SW`, AB Env stations) parsed as `swe_mm`; readings implausible for the measured snow
  depth (bulk density outside 50-650 kg/m3 where HS > 0.3 m) flagged suspect (Sunshine pillow dead 2021-24).
  `snowagent baseline` scores modelled SWE against `swe_check` stations (Goat's Eye: Sunshine pillow).
- Station-driven baseline for 2015-19 from the logger exports (fully measured: 2016-17, 2017-18); verification
  numbers added.
- Hardness diagnosis (`baseline/hardness_diag.py`): density vs hardness pairing, offline port of the engine's three
  hand-hardness relations, LOSO choice; engine now runs HARDNESS_PARAMETERIZATION = BELLAIRE (ADR-031).
- Phase 2 on real terrain (ADR-032/033): `snowagent prepare-domain` (Copernicus DEM window + ESA WorldCover land
  cover + boundary, study plots as site units), `snowagent case-inputs` (history/recent/forecast series with real
  availability; GFS day-1 composite fill), `snowagent phase2-report` (distinctness, leakage audit + refusal probes,
  withheld pit). Goat's Eye 6 km domain, GFS 2026-03-23 00 UTC: acceptance met (docs/verification/phase2_*).
- `baseline/run.plot_unit` now shares `terrain.units.site_unit`; GFS point per plot in config/plot_forcing.yaml.
- Visitor Safety dashboard history (Power BI) ingested as a third station archive (`snowagent ingest fts-dashboard`,
  ADR-034): measured plot weather now covers 2016-17 .. 2025-26 at all three plots (gap Nov 2018 - May 2021 closed).
- Engine template: optional daily restart states (`EngineSettings.snow_days_between/first_backup`; defaults unchanged).
- Site tool (`web/`, `snowagent web-build`, ADR-035): pick a plot, date and time, and weather input (measured, or
  GFS forecast at lead up to 24/48/72 h); simulated profile beside the observed pit with scores, the hourly weather
  that drove the simulation, and the season's snow depth; every profile shows its run id, engine version and
  configuration/forcing hashes. Deployed to banff-snowpack.netlify.app (behind the Netlify team login).
- Per-station logger tables (Bow Summit from Dec 2014, Simpson Lower/Upper from Jan 2015, Sunshine from Aug 2015)
  merged into `snowagent ingest byk` (ADR-036): Bow Summit humidity measured 2015-21; Goat's Eye and Simpson
  2015-16 become measured-weather seasons. Logger aliases (Temp/TA, HS/SD) coalesced to one name per variable.
- Phase 2 acceptance at the other two plots, same code: Simpson 6 km domain with GFS 2026-03-08 and Bow Summit 6 km
  with GFS 2026-03-02. Distinct profiles at all 25 / 43 simulated units, leakage audit and refusal probes pass,
  withheld pits: HS 8 / 1 cm from the forecast (docs/verification/phase2_simpson_*, phase2_bow_summit_*). The
  overview figure now labels the site unit by plot.
- Verification: station-driven vs ERA5-only baselines rerun for 2015-16 .. 2025-26 with the complete station archive
  (docs/verification/baseline_2021_2026.md, last section): measured weather removes the ERA5 depth deficit at Bow
  Summit and Simpson in both periods; Goat's Eye station runs stay too deep (+16 cm at the pits).
- Daily update (ADR-037, runbook docs/operations.md): `snowagent update bootstrap|fetch|build`. Live 2026-27 season
  on measured weather to the latest hour (GFS day-1 fill until ERA5 is published; previous-run fallback for a
  missing run), daily GFS forecasts stored once as issued (`archive/live_forecasts`).
- Avalanche Canada MIN reports near the plots: `snowagent ingest min` (raw JSON per version in `archive/min`,
  backfilled from Oct 2016), shown on the site within 15 km and 3 days of the selected time.
- Profile drop-in: upload form on the site (Netlify Forms), `snowagent obs inbox` files uploads unchanged into
  `profiles/`; PDFs/photos join the transcription queue, CAAML v5 is read exactly. Data-status panel on the site.
- Forcing notes name the fill source actually used (ERA5, CaSR or GFS day-1) instead of always "ERA5".

- Observation steering (ADR-038, docs/verification/observation_steering.md): study-plot pits update the simulated
  snow depth from the next 00 UTC on (weight 1, chosen leave-one-season-out; next-pit depth error 15.3 -> 7.4 cm in
  11/11 seasons). Re-initialising the layering from a pit tested (grain agreement 0.564 vs 0.494) but not adopted.
  Site: measured-weather profiles are pit-steered, the free run stays selectable and on the season chart.
  `calibrate.loso(pit_weight=)` blends pit depth into the precipitation-factor target.
- Precipitation factor at Goat's Eye 0.9 (ADR-038): 11-season leave-one-season-out with pit-weighted target; held-out
  sensor depth MAE 16.3 -> 13.0 cm, pit depth error 18.0 -> 10.1 cm. Bow Summit and Simpson keep 1.15.
- Pit updates restart the layering from each pit (ADR-039): next-pit grain agreement 0.49 -> 0.58, hardness and
  layer boundaries better in 9-11 of 11 seasons; depth error 6.8 -> 8.8 cm. Hardness -> density from the pits' own
  1847 measured layers. `steer.run_experiment2(variant=)`; raw rows artifacts/steer/exp3_variants.csv.
- Site: simulated and observed profile charts render at the same size with aligned axes (shared row heights, common width).
- GFS correction test (ADR-040): constant per-plot temperature/precipitation corrections improve held-out forcing but not forecast snow depth in most seasons (7/15); not adopted. GFS stays raw.
- Sunshine Village webcams (ADR-041): daily capture of the snow stake and Trappers & Standish cameras (Windy Webcams), stale feeds skipped; stake readings recorded as checks.
- Storm-only GFS precipitation correction (quantile mapping, ADR-042) tested leave-one-season-out: storm totals 51% -> 72% of measured but overall error worse in most seasons; not adopted.
- Packaging: declare the ingest dependencies the code already imports (requests, fsspec, h5py, eccodes, rasterio, pbixray), so a fresh `pip install -e .[dev]` can run `snowagent update bootstrap`.
- Daily update hardening (ADR-043): an FTS360 reply with fewer data rows than the month's existing raw or archived file (e.g. an empty or header-only 200 reply) no longer replaces it; the event is a warning in the `update fetch` output (new top-level `warnings` list).
- `update fetch` ERA5: months not yet on the mirror are told apart from errors (listed with the exception text), overdue months and extracted months with missing flux hours are warnings (ADR-043). The 5-day ERA5 latency of the Phase 2 cases is kept and the mirror's ~3 months recorded beside it; no model behaviour change.
- GFS in the daily update (ADR-043): runs of the 21-day retry window that are incomplete in the archive (fewer points or leads) are re-extracted like missing ones; older gaps are reported as permanently missing/incomplete. A live season cut at a GFS gap is now a warning (gap, cut time, unused hours) in the build output, the forcing notes and `web/data/status.json` (new `warnings` list).
- Stale inputs flagged in code (ADR-043): `update build` writes station and GFS staleness (a plot station > 24 h behind, a GFS run > 48 h old) to `status.json` `warnings` with each station's role and what replaces it, shown as a banner on the site; Simpson Upper added to the data status. Lookout is marked seasonal (`seasonal_stations`, off June-October): its summer outage is an info note, not a fault. Runbook steps 4 and 6 use the warnings.
- Daily update failures contained (ADR-044): each source of `update fetch` and each part of `update build` runs in its own error boundary; a failure (an FTS360 401/403, a MIN listing error, a failed GFS archive sync, a plot whose season fails) is listed in `failed_steps` and as an `error` warning, and the other steps still run. The build always writes `sites.json` and `status.json`, with the failures shown on the site.
- `update fetch` and `update build` exit with code 2 when any step failed (after printing the whole result), 0 otherwise (ADR-044).
- Run log (ADR-044): every `update fetch` and `update build` appends one line (time, command, ok, exit code, failed steps, key counts, warnings per level) to `archive/ops/runs.jsonl`, committed with the raw files.
- Update lock (ADR-044): `update fetch` and `update build` hold `data/update.lock` (pid, host, command, start time); a second run while it is held does nothing and exits 3; a lock older than 3 h or whose process has died is taken over with a warning.
- Site: a banner says when the daily update was missed (`status.json` older than 36 h, new `stale_after_h.update`), above the data warnings (ADR-044).
- Step errors in the update output, run log and `status.json` never carry the FTS360 credential (`FTS360_TOKEN` masked; ADR-044).
- Runbook step 5 (ADR-045): the raw files and the run log are committed and pushed before the site is deployed; no deploy when the push failed, so the site never shows issued forecasts that git does not have.
- `snowagent update check-deploy` (ADR-045): before a deploy, checks that every data file in `web/data/sites.json` exists and is valid JSON, no site or season of the deployed site (`--reference`, a downloaded `sites.json`) is missing, `status.json` is at most 6 h old and no update run holds the lock; exits 2 with the problems listed. Runbook step 5 deploys only on exit 0.
- `snowagent update restore-web` (ADR-045): in a fresh container, restores `web/data` from the deployed site (its `sites.json`, every data file listed there and `status.json`) when `web/data/sites.json` is missing; each file must parse as JSON, local files are kept unless `--force`, `sites.json` is written last and only when nothing failed (a rerun resumes). Runbook section 0 uses it; it and ADR-035 now say that `update build` regenerates only the live season.
- ADR-046 (open): no durable off-site copy of `web/data`, the ERA5 cache or engine states exists; the options (GitHub release asset, a data branch, external storage) are recorded for the owner to choose, with `update restore-web` from the deployed site as the interim fallback.
- `update fetch` FTS360 (ADR-047): requests from the start of the previous calendar month on every day and refreshes that month in `archive/fts360` at every run; before, from the 2nd of a month only the current month was requested and refreshed, so a missed or failed run on the 1st lost the previous month's last hours.
- `update fetch` FTS360 (ADR-047): a failed request that `fetch_station` records itself (a 5xx after its retries, a connection dropped on every attempt, any other non-2xx reply) is now a warning, and a station none of whose requests was answered is a failed step (exit 2); before, both were only in the station's `errors` and the run exited 0. Lookout's failed requests in its off months are an `info` entry, never a failure.
- `update fetch` FTS360: only a refused credential (401/403, new `CredentialRefused`) skips the remaining stations; a file-system `PermissionError` is now that station's failure alone (ADR-047).
- `update check-deploy` (ADR-047): refuses without `--reference` (the deployed `sites.json`), since the local checks alone passed a site folder holding only the live season; `--no-reference` is for a first deploy only. Runbook step 5.2: no deploy on a day the deployed index cannot be downloaded.
- `update restore-web --force` (ADR-047) removes the local `sites.json` first, so after a partial forced restore the index stays missing and a rerun without `--force` resumes (before, it found the build's index and restored nothing).
- Update lock (ADR-047): taking over a stale lock is serialised by an `flock` on `data/update.lock.guard`, so two runs that find the same stale lock can no longer both hold it.
- `archive/ops/runs.jsonl` merges by union (`.gitattributes`), so a rebase of the routine's push over another branch's run-log lines no longer stops on a conflict (ADR-047).
- Project brief: the daily update's publish order (commit and push, `update check-deploy`, then deploy; `update restore-web` in a fresh container) and the ADR range (to ADR-047) brought up to date.
- Profile drop-in (ADR-048): CAAML v5 is recognised by content, so a profile saved as `.xml` (receipt `filed_exact`) is now read by `obs profiles` like a `.caaml`; before, it was filed and never read. Other XML (CAAML v6, unknown) is kept unchanged and listed in the `obs profiles` output (`structured_not_read`, `not_read` with file, format and reason) instead of being skipped silently. The inbox and the reader share one detector (`obs.caaml.xml_kind`). Observed set unchanged (no `.xml` files in `profiles/` yet).
- Transcribed pits (ADR-049): a printed date that differs from the filename date is flagged (`printed_date_<d>_differs_from_filename_<d>`, as the structured path already did), and a printed site/location name that clearly names another place than the folder's study plot is flagged with the name as printed (`printed_site_name_not_folder_plot:` / `printed_site_name_is_other_plot:`; plot names from `config/observations.yaml`, new `printed_site_names` list). Transcribed records also carry `site_name_as_written`. On current data 33 date flags (22 at study plots) and 4 site flags (Avanet's place label "Brewster Rock, Alberta" at the Goat's Eye plot is in `printed_site_names`, like "Bow Pass, Alberta"); nothing else in the observed set changes.
- `exclude_flagged_pits_from_steering_and_scoring` in `config/observations.yaml` (ADR-050), default `false` (today's behaviour). When `true`, pits with `location_qc` entries or printed date/site flags neither steer the site runs (`learn.steer.update_pits`, now the selection `steered_run` uses) nor count in scoring (`baseline.evaluate.observed_at_plot`); the season files and `snowagent baseline` list them as `pits_excluded`. No output changes with the default.
- Owner's ruling (2026-10-03): `exclude_flagged_pits_from_steering_and_scoring` set to `true` (ADR-050). The 39 flagged study-plot pits no longer steer the site runs or count in scoring; 22 of them came out of 19 season files (21 that steered a run plus one scored-only location-flagged pit, Bow Summit 2015-16); the 11 seasons 2015-16 to 2025-26 were rebuilt and deployed on 2026-10-04 (0 build errors). Re-verification on the remaining pits (136 next-pit pairs instead of 156, docs/verification/observation_steering.md): pit re-initialisation still beats the depth update on grain agreement 0.483 -> 0.568 (10/11 seasons), hardness MAE 0.913 -> 0.771 (9/11) and boundary F1 0.222 -> 0.277 (10/11), depth error 7.0 -> 9.0 cm; precipitation-factor LOSO unchanged (Goat's Eye 0.9, Simpson 1.15, Bow Summit 1.15). No model setting changes.
- `snowagent obs flagged-pits` (ADR-051): review table (CSV and Markdown, default `artifacts/pit_review/`) of every study-plot pit with `location_qc` entries or printed date/site flags: printed vs filename date, printed site name, location_qc, whether it steers a site run (same selection as the site build; actual updates read from the built season files when present), duplicates, transcription confidence, source file. On 2026-10-03: 39 pits (date 22, site 4, location 16), 21 of them steer a site run.
- Observed set (ADR-052): a file the inbox named after its upload date (no form date, no date in the original name; receipt flag `observation_date_unknown_upload_date_used_for_filing`) is flagged `filename_date_is_upload_date`, and that date is no longer compared with the printed or file date, so an upload made after the dig day no longer gets a false `printed_date_` (review list) or `file_date_` conflict. `build_observed` reads `observations/inbox/received.jsonl` for this. Observed set unchanged (no receipts yet).
- The site build and `snowagent baseline` take their pits and the `pits_excluded` record from one helper (`baseline.evaluate.plot_pits`, ADR-050), now tested with the switch on and off. No output changes.
- Calibration (`baseline.calibrate`) lists the pits `exclude_flagged_pits_from_steering_and_scoring` leaves out as `pits_excluded` in each grid row, like the site build and `snowagent baseline`; the config comment now names the outputs that list them (ADR-050). No output changes with the default.
- Daily `update build`: each profile file under `profiles/` that the observed set keeps but does not read (CAAML other than v5, unknown XML) is listed in status.json as an `info` entry (source `observed:not_read`, file and reason), also when committed straight into `profiles/` rather than through the inbox (ADR-048). None today.
- Season rollover (ADR-054): the season in progress switches at the configured season start (`season_start` in `config/plot_forcing.yaml`, 15 September; `web.build.season_start`), not on 1 September. From 1 July to 14 September `update build` completes the season that just ended instead of failing on a season whose forcing has not begun, and the GFS fetch window and gap check use the same date.
- Site build (ADR-054): `build_season`, `build_all`, `write_index` and the as-issued store take the build time `now` (default: the wall clock) for the forcing cut-off, the live block, the current-season test and a stored forecast's `produced_utc` / `computed_after_issue`; `update build` passes its own, so these paths run on fixtures.
- `update fetch` ERA5 (ADR-054): a season's months are requested from September to the month of now and never past that season's June; the previous season's months are requested as well while any is missing from the cache (result `era5_previous`, counted with the current season's months in the run log).
- `update build` (ADR-054): a previous season whose site file still has mode `live` is rebuilt once from the full forcing when every ERA5 month of it (September-June) is cached, in its own step `season_final:<plot>`; it leaves live mode, keeps the forecasts stored as issued and gets the forcing note `completed on <date> from the full forcing`. The result's `finished_seasons` lists each such season (rebuilt or the months still missing) and `status.json` carries one `info` note per season. On 2026-10-04 the three 2025-26 files wait for ERA5 2026-06.
- As-issued forecasts (ADR-054): a season whose `archive/live_forecasts` store exists shows the stored forecasts whatever its mode, one issue per day, and computes only the issues without one (stored once, flagged `computed_after_issue`); before, a rebuild of a past live season recomputed every Nov-Apr forecast and dropped the stored ones of the other months.
- Review of the season lifecycle (ADR-054): `write_public` reads the config once instead of once per MIN report (the rollover check added ~12 s to every daily build); a season's measured/ERA5 mode and its forecasts no longer depend on when `web.build` was imported; `update build` stamps `status.json` with its build time; the fetch's check for the previous season's missing ERA5 months is inside its step boundary. A MIN report observed 1-14 September is now filed with the previous season (none of the archived reports near the plots is, so no file changes).
- Phase 0 gate (ADR-053): scipy declared (pandas needs it for the Spearman correlations of the Phase 2 acceptance checks; a fresh install failed `test_phase2_acceptance_checks_pass_on_a_clean_run`); `scripts/build_snowpack.sh` exits 0 after a successful build (the engine's `-v` exits 1, so the script checks that the binary reports its version instead); GitHub Actions CI (`.github/workflows/ci.yml`: ruff and the unit tests, then the real-engine integration suite with the pinned build restored from the Actions cache, or built and saved to it, `snowagent doctor` first so a missing engine fails rather than skips); `scripts/setup_env.sh`, the idempotent fresh-container setup (`--data` restores the working data) that runbook section 0 and the README quickstart call, meant as the cloud environment's setup command. The line branch is `main` (the owner's choice), named in the workflow and the project brief. No model behaviour change.
- Snowpack Agent Lab, milestone 1 (ADR-055 to ADR-057): a local research module (`src/snowagent/lab/`, `snowagent lab
  init|import|coverage`, Streamlit app `lab_app/`) for benchmarking snowpack-prediction agents at Bow Summit, Goat's
  Eye and Simpson, SNOWPACK the incumbent. `config/lab.yaml` (sites by plot, coordinates read from
  `config/plot_forcing.yaml`; scoring weights; empty season splits with overlap blocked; 15 Sep season key). New
  data contracts (canonical weather, snow profile in depth from surface, observation, case manifest with a visible
  case type that cannot hold hidden truth or future records, prediction with ordered p10/p50/p90, bounded agent
  genome, run manifest). The import converts the observed profiles of the three plots (heights above ground to
  metres below the surface, raw fields kept, grain form -> critical class, layers of concern by class or observer
  tag) and the plots' QC'd station records (first QC-ok station per hour and variable, source and flag kept, never
  filled) to Parquet under `data/lab/`, with a write-once run manifest in a SQLite registry. On the data of
  2026-10-04: 552 profiles (536 unique usable: BOW 262, GOAT 224, SIMP 50), 4,703 layers (3,053 of concern),
  893 stability tests, 304,123 weather hours (BOW 103,717, GOAT 97,623, SIMP 102,783). Optional `lab` extra
  (streamlit, plotly, pyarrow, scikit-learn); the daily run imports none of them. Docs: `docs/lab/local_setup.md`,
  `docs/lab/data_dictionary.md`. No model behaviour change; no verification numbers change.
- Snowpack Agent Lab, milestone 2 (ADR-059, `docs/lab/benchmark_protocol.md`): benchmark cases. `snowagent lab
  build-cases|build-case|cases|check-leakage|case-truth` build one case per usable pit at the three plots:
  `forecast_h72` (as_of = pit - 72 h, the latest archived GFS run available then, else measured weather as a labelled
  `measured_standin`) and `next_pit` (as_of = availability of the previous pit, measured weather as a perfect
  forecast). Split modes in `config/lab.yaml`: `all` (default, owner 2026-10-05: every season 2015-16 to 2025-26 is
  training), `split` (development / validation / sealed test, provisional) and `loso` (one held-out season).
  Availability assumed and recorded per manifest: pits + 24 h (provisional), station hours + 1 h, ERA5 + 120 h, GFS
  + 5 h. Visible packages are anonymous (owner: agents must not memorise the pits): no ids, dated case ids, observer
  data or calendar dates, times relative to as_of plus day of year. Every case passes ten leakage checks before it
  is written (a planted future record or target pit fails the build); sealed truth only with `--unseal` and a typed
  phrase. Exclusions (duplicates, the ADR-050 review list, seasons outside the mode, no anchor) are reported with
  reasons. Lab import fills station gaps from the plot's ERA5 cell (flagged `filled`). Streamlit page **Benchmark
  Cases**. On the data of 2026-10-05: 340 cases (forecast_h72 186: 72 archived GFS, 114 stand-in; next_pit 154), all
  passing the leakage checks. No model behaviour change; no verification numbers change.
- Snowpack Agent Lab, milestone 3 (ADR-060 to ADR-065, `docs/lab/agents_and_scoring.md`): agents, scoring and
  competitions. Forecast cases now start when the earliest archived GFS run whose leads reach the pit is available
  (ADR-060; horizons 50-65 h, no forecast ending before its pit; case counts unchanged). Agent genome: a family and
  its allow-listed genes in `config/lab.yaml`, stable hash, seeded mutation and block crossover (ADR-061). Five agent
  families from the visible case only: persistence, weather rules, analogue (cases of other seasons only), the
  SNOWPACK incumbent (run from the visible package with the adopted settings and pit restarts; site runs reused only
  when they used nothing unavailable at as-of, which none does today) and a hybrid (ADR-062/063). Scoring: snow
  depth, layer structure, critical layers, uncertainty, robustness, frozen weights; truth read only for the scoring
  splits, never sealed (ADR-064). `snowagent lab compete` (parallel, resumable, run manifest with genome and case-set
  hashes) and `lab leaderboard`, the held-out gap hook, Streamlit page **Leaderboard** (ADR-065). First competition
  on the 340 cases: SNOWPACK 0.509, hybrid 0.500, analogue 0.489, persistence 0.407, weather rule 0.324 (composite;
  SNOWPACK depth MAE 0.10 m). Research benchmark only: no change to the site model or its verification numbers.
- Snowpack Agent Lab, milestone 4 (ADR-066 to ADR-069, `docs/lab/training.md`): local training. `snowagent lab
  train` (rounds, population, survivors, mutation strength, crossover share, seed, plots, case types, workers,
  run id, resume, initial genomes): round 1 scores the initial population on every training case of the split mode
  (default `all`, the 340 cases), each later round keeps the top two unchanged and fills the population with
  mutations and crossovers of them (unique genome hashes, duplicates re-drawn), ranked by the frozen composite with
  deterministic tie-breaks; deterministic per seed, resumable after a kill, every round committed atomically to the
  run registry. Prediction, score and engine-profile cache by genome, case and code/config context, so survivors and
  the SNOWPACK incumbent are never re-run and SNOWPACK runs once per case; a time estimate (and a warning when
  SNOWPACK dominates the cost) before the start. Per-round train-vs-held-out gap of the top two on a monitor season
  (2025-26), flagged after three widening rounds, documented as a warning signal only. `snowagent lab check-loso`
  (promotion check: the whole training re-run per held-out season, fold winners vs SNOWPACK on the held-out cases,
  pass rule of ADR-068), `snowagent lab lineage`, Streamlit page **Training** (runs training as a detached process).
  `config/lab.yaml` gains a `training` section (outside the config hash). First run (`--rounds 10 --population 10
  --seed 0`, 33 min): best composite 0.5089 -> 0.5198, winner a SNOWPACK-family agent with wider depth intervals and
  more confident layer presence (calibration of the SNOWPACK output; the simulated snowpack is unchanged); gap
  flagged in rounds 4-7. Promotion check (`check-loso`, full configuration): PASS, evolved 0.5187 vs SNOWPACK 0.5089 pooled over 340
  held-out cases, 10 of 11 seasons won (lost 2021-22). Research benchmark only: no change to the site model or its verification
  numbers.
- Snowpack Agent Lab, milestone 5 (ADR-070 to ADR-073, `docs/lab/training.md`, `docs/lab/agents_and_scoring.md`):
  SNOWPACK settings as genes. The SNOWPACK family and the hybrid's engine member carry a `snowpack_physics` block (16
  genes, genome schema `lab-genome-3`; milestone-4 genomes load and upgrade at defaults): new-snow density
  (HN_DENSITY, its parameterisation or fixed value), settlement (VISCOSITY_MODEL DEFAULT/KOJIMA), ROUGHNESS_LENGTH,
  surface hoar (HOAR_THRESH_TA/RH/VW, HOAR_DENSITY_BURIED, HOAR_MIN_SIZE_BURIED), and as forcing genes the
  precipitation factor per plot, the PSUM_PH rain-snow ramp and a measured-wind multiplier. Every key verified in the
  installed SNOWPACK source and on a real case; differences recorded (THRESH_RAIN unused with PSUM_PH,
  WIND_SCALING_FACTOR drift only, no snow conductivity key, CALIBRATION viscosity and NIED metamorphism excluded).
  Allow-listed keys and ranges only; default genes reproduce the milestone-3/4 incumbent exactly (tested; checked on
  real cases). Engine profiles cached by case and normalised physics; restart states shared within a plot and season
  under keys that hash every input, so no restart carries data a case cannot see (tested); `lab train
  --screen-cases K` and `--family-slots` (both off by default) and the same options on the Training page. Training
  run `--rounds 6 --population 8 --screen-cases 30` (2.5 h): best composite 0.5198 (M4 winner) -> 0.5399, winner
  with PAHAUT new-snow density, a warmer rain-snow ramp, lower roughness and lighter buried hoar; depth MAE 0.102 ->
  0.092 m, layer structure 0.513 -> 0.533, critical layers 0.301 -> 0.339 (incumbent 0.5089). Reduced promotion
  check (`check-loso --rounds 2`, weaker than the run): PASS, 0.5260 vs 0.5089 pooled over 340 held-out cases, 11 of
  11 seasons won. Research benchmark only: no change to the site model or its verification numbers.
- Snowpack Agent Lab, scoring version 2 (ADR-074): `snow_depth` = exp(-|p50 - observed| / 0.15 m), the coverage bonus
  dropped on the owner's decision (it had no width cost and evolution widened the ranges); `depth_covered` stays a
  diagnostic; weights and every other component unchanged. Scores leave the training cache's prediction and engine
  keys (scoring identity per entry, re-scored from stored predictions); `snowagent lab rescore` re-scores a stored
  competition. Re-scored without agent runs: incumbent 0.5089 -> 0.5022, M4 winner 0.5198 -> 0.5020 (its gain was
  the bonus), M5 winner 0.5399 -> 0.5216 (its physics gain remains); a fresh round 1 reproduces these exactly.
  Research benchmark only: no change to the site model or its verification numbers.
- Fresh clone to full training on a Mac (ADR-075, `docs/lab/run_locally.md`): `snowagent lab prepare` (bootstrap,
  observed profiles, the lab's ERA5 months from the existing mirror; resumable), `scripts/setup_env.sh`,
  `scripts/build_snowpack.sh` portable to macOS (bin/lib layout instead of upstream's app bundle, `~/.local/snowpack`
  default found without SNOWPACK_BIN). Walked on a scratch clone: cases identical to the published ones; smoke
  training and a two-season check-loso run under the `spawn` process start.
- Lab app: the Leaderboard and Training pages open on the most informative run (current scoring version, finished,
  most cases, most rounds) instead of the newest, which was often a smoke test; the Home page states the assumed
  availability delays from `config/lab.yaml` instead of an outdated note; the changed-genes table no longer logs an
  Arrow conversion warning for categorical genes.
- Lab docs: `run_locally.md` section 0 now installs Homebrew and puts it on PATH before any `brew` step (a new Mac has
  no `brew`); the setup scripts' error messages and the troubleshooting list point there. `setup_env.sh` prefers
  `python3.13`/`python3.12`/`python3.11` over a bare `python3` (Apple's 3.9) and rebuilds a `.venv` left by an older
  Python.
- Snowpack Agent Lab, older pits (ADR-076, owner 2026-10-05: "yes, with those pits"): the pits of 1997-98 to
  2014-15, dug before the plot stations, are training cases on ERA5 weather. One switch,
  `splits.include_reanalysis_seasons` (on), adds `splits.reanalysis_seasons` to the lab's seasons; `lab import`
  extends the hourly tables back with ERA5 (flagged `filled`); every case manifest records `weather_source`
  (`station`, `mixed`, `era5_only`) and the station share of its temperature and precipitation (builder version 4);
  leaderboards, `lab compete --weather-source`, `lab train`/`check-loso --weather-sources` and the Leaderboard page
  filter and split by it; `lab prepare` fetches September to each older season's last pit (129 more months). The
  leakage rules are unchanged (ERA5 visible 120 h after its hour). Built with two older seasons (2006-07, 2011-12)
  plus 2014-15: 445 cases, all passing the leakage checks; the 340 earlier cases are unchanged (297 `station`,
  43 `mixed`). Expected with every older season: about 945 cases. Model behaviour unchanged; verification
  (incumbent SNOWPACK agent, nothing tuned): depth MAE 0.116 m, bias -0.051 m on 97 ERA5-only cases against
  0.114 m, -0.026 m on 97 station cases; the same station cases rebuilt on ERA5 only: 0.131 m, -0.083 m (Goat's Eye
  -0.137 m), layer scores not worse.
- Lab app in the browser (ADR-077, `docs/lab/web_interface.md`): `snowagent lab app` starts the web interface from
  any directory (local only by default; `--host 0.0.0.0` for the home network, no login). Every step of the loop
  runs from the browser as a background job that outlives the app, with live state, log tail, Refresh, Stop,
  Resume and refusal of a duplicate: Home "Set up data" (`lab prepare`, `init`, `import`, with a time estimate),
  case builds, Leaderboard "Run a competition" and re-score, Training start/stop/resume, lineage of any agent, and
  the promotion check (estimate first, then start; resume by check id); new Jobs page. `lab train --resume` now
  clears an earlier stop request (it used to stop again at once). Research benchmark only: no change to the site
  model or its verification numbers.
- Lab Arena (ADR-078): runs write a live event feed (`events.jsonl`; results and training cache keys unchanged,
  tested with and without it) and the new Arena page shows competitions and training as they happen and replays
  finished ones: agent race against the SNOWPACK incumbent, heat strip of agents by cases, duel of the latest case
  (observed pit, leader, incumbent) and the training family tree with the best-per-round and gap charts. Runs from
  before the feed are replayed from their files.
- ERA5 download: each remote read is retried four times (10 to 80 s apart) after a transient network failure (a
  range response cut off part-way, a timeout); a month not yet on the mirror is still not retried. `lab prepare` in
  the Mac guide uses 4 workers instead of 6.
- `lab prepare` first copies the extracted ERA5 months from the bundle branch `claude/lab-era5-box` (ADR-079; one
  download of about 0.2 GB, `--no-bundle` to skip), then reads only the months it lacks from the mirror.
- Lab app: the Workers fields default to the Mac's performance cores (all but one core elsewhere, at most 8) instead
  of 4, and the terminal line under Start training shows the chosen settings.
- Lab training: a stop request now cancels the cases not yet started and waits only for the ones running (at most
  one case per worker); it used to finish the whole round or screen first, which could take hours. The pool helper
  lives in the training package, so prediction cache keys are unchanged.
- Lab on `main` (2026-10-06): the Phase 0 gate (#4, ADR-053) and the season lifecycle (#5, ADR-054) merged into the lab. `scripts/setup_env.sh` is one script for both: it picks Python 3.11+ (an argument or `PYTHON` wins), rebuilds a .venv made with an older Python, installs the dev and lab extras (`--no-lab`: dev only), builds the SNOWPACK engine when none is found, runs `snowagent doctor`, and with `--data` restores the working data. `scripts/build_snowpack.sh` keeps the macOS install layout and exits non-zero unless the installed engine reports its version.
- Lab cache (ADR-080): the daily update (`ops/`) is outside the code hash, so routine changes there no longer make a resumed training run recompute its engine profiles; a test fails if a hashed module imports it (`web/` stays in: `learn.steer` reads it). One-time cost: the first run after this change recomputes engine profiles once. No model behaviour change.
- `transcribe_cli prepare` creates its `--work` folder when it is missing; a fresh folder with nothing to render crashed the daily run's transcription step (FileNotFoundError, 2026-10-06). No output changes.
- Lab app (ADR-081): grouped page menu (Overview; Evolve agents: Training, Arena; Results; Data; Background: Jobs). Overview shows what is ready (pits, weather, SNOWPACK engine, cases), the running training with its finish time, and the best agent so far. Training opens on the running run; its run panel updates itself every 5 seconds and holds state, round, best score, time left, Stop and Resume; one run at a time, with Stop offered beside Start. Presets Overnight (20 rounds, population 10, screen 30), Quick check and Custom, other options under Advanced. Agent card: changed genes in plain words. Competitions pick 20, 100 or all cases. No model behaviour change.
- Lab reports (ADR-082): Results › Reports writes a plain-language report of a training run (is the evolved agent better, on which winters and plots, is it memorising, what it changed, how long the run and its last round took and what a night of training covers, what to do next) and offers it as a download (HTML that opens in a browser or Word and prints to PDF, or Markdown), with an optional technical appendix. No model behaviour change.
- Lab training (ADR-083): locked test winters. A new run keeps its 3 most recent winters (2023-24 to 2025-26) out of training, selection and the analogue library; after each round the leaders are scored on them, shown on the Training page beside standard SNOWPACK and leading the run's report. `--locked-seasons N` (0 = off); resumes keep the split; promotion-check folds unchanged. Existing runs and cached predictions are unaffected. No model behaviour change.
- Site (ADR-084): up to 3 evolved agents can be shown on the public site as experimental "Weather input" choices beside standard SNOWPACK (still the default), with a not-validated banner, a dashed depth line and their own pit scores and traceability. The lab app's Training page sends or removes them (the `site-agents` branch, the Mac's GitHub sign-in); the daily update validates and runs them weather-only. Agents get stable TV-show names in the leaderboard, agent card and on the site. Site model behaviour unchanged.
- Lab (ADR-086): blind live test. Training › "Blind test on this winter" freezes an agent before the winter's pits are dug (genome, code version and scoring version recorded on GitHub, permanent, at most 5 a winter); only pits dug after the freeze will count. Scoring follows in a later change. No model behaviour change.
- Lab scoring version 3 (ADR-088): the critical-layer score counts a weak layer as forecast when its probability is at least 0.5 and no longer rewards confidence on its own (the uncertainty score's Brier part judges confidence). Runs started under version 2 keep it when resumed; new runs, competitions and promotion checks use version 3. Scores of the two versions do not compare. Verification numbers: critical-layer scores of new runs are not comparable with earlier runs; standard SNOWPACK's version-3 numbers come with the next competition.
- Lab training (ADR-087): new runs choose survivors that are good everywhere: the composite less half the agent's unevenness across winters and plots (measured against standard SNOWPACK). Training › Advanced "Choose survivors by" (or `--selection`); the leaderboard shows each agent's unevenness. Scores unchanged; runs started earlier resume as before.
- Lab training (ADR-089): new runs take a small penalty off the selection score for drifting from the family's standard settings (0.002 per setting moved across its whole allowed range; Training › Advanced, `--drift-penalty`, 0 = off), so a change has to earn its place. Leaderboard column `drift`. Runs started earlier resume unchanged. No model behaviour change.
- Lab training (ADR-085): a new run can start from an earlier run's best agents (Training › Advanced, or `lab train --seed-from RUN --seed-top N`). If those agents had already trained on the winters the new run locks, the Training page and the report say its locked-winter result is not a clean test. No model behaviour change.
- Blind test scoring (ADR-090): the daily update scores the frozen agents of the live winter on each pit dug after their freeze, beside standard SNOWPACK, with the lab's cases and the scoring of the day they were frozen. Scores are kept append-only in `archive/blind_test/`; the Training page shows each frozen agent's results. Needs the lab extra in the daily environment (skipped with a note otherwise). No model behaviour change.
- Lab reports (ADR-091): a "Weak layers by kind" section shows, for surface hoar, facets, depth hoar and crusts, how many the pits had, the share each agent found and its false alarms, on the training and locked winters. Older runs get it from their cached predictions. Scores unchanged; no model behaviour change.
- Lab genes (ADR-092): 12 weak-layer genes for the SNOWPACK and hybrid agents: air temperature per plot, night-sky heat, ground temperature, atmospheric stability, vapour transport between layers, surface hoar on the surface, and three faceting settings (gradient for full speed, faceting speed, extra faceting next to crusts) through a small SNOWPACK patch that `scripts/build_snowpack.sh` applies. Rebuild the engine once; training refuses an unpatched engine. Default genes reproduce standard SNOWPACK byte for byte (checked on a real season), so verification numbers are unchanged. Genome schema 4; earlier agents load unchanged.
- Lab scoring version 4 (ADR-093): a weak layer counts only with a slab above, a harder bed below (or the ground) and a hand-hardness change of more than one step at its top or bottom (Pencil to 4F counts, Pencil to 1F does not), in the pit and in the forecast; crusts are bed surfaces, no longer weak layers in the critical-layer score. Runs keep their version; new runs, competitions and promotion checks use 4. Verification numbers: version-4 critical-layer scores are not comparable with earlier ones.
- Lab training (ADR-094): a new run stops on its own once its best locked-winter score has not improved for 8 rounds in a row, and finishes with the rounds done (Training › Advanced, or `--stop-when-flat N`, 0 = off; needs locked winters). The report says when a run stopped early. Runs started earlier resume unchanged. No model behaviour change.
- Lab group check (ADR-095): Reports › "The agents as a group" (or `snowagent lab group-check`) pools a varied group of agents (standard SNOWPACK, the hybrid agent, the best agents of training runs that never saw the test winters, and standard SNOWPACK with nudged snowfall and air temperature) into one consensus profile per pit on a run's locked test winters, scores it like an agent, and reports in plain words whether the group beats one agent, whether the agents' disagreement marks the pits where they are wrong, and whether weak layers most of them forecast are really in the pits. Reuses saved predictions; no cached prediction is invalidated. No model behaviour change; verification numbers unchanged.
- Lab genes (ADR-096): two depth hoar settings for the SNOWPACK and hybrid agents, through a second small SNOWPACK patch: how fast faceted grains grow, and the grain size from which faceted snow counts as depth hoar (1.5 mm in SNOWPACK). Wider allowed ranges for surface roughness (0.0001-0.02 m) and faceting next to crusts (0.25-8), where the third run's winner sat at the edge. Rebuild the engine once; training refuses an engine without the patch. Default settings give identical profiles (checked on the upstream example), so verification numbers are unchanged; new runs recompute their SNOWPACK predictions once. Genome schema 5; earlier agents load unchanged.
- Lab promotion check (ADR-097): a check refuses held-out winters that the agents a run started from (Start from an earlier run's agents) had already trained on, since every fold would start from them; the Training page and the training report say so and point to the earlier run. The report's suggested check population leaves room for family slots (8 for 3 survivors, was 6, which failed). A promotion check (or resume) of a run started before the depth hoar settings no longer crashes in its second round. No model behaviour change.
- Lab app: the Training page's site and blind-test sections no longer fail with "couldn't find remote ref refs/heads/site-agents" when another branch's name ends in site-agents (here `claude/site-agents`); the check for the agents' branch now matches its exact name. No model behaviour change.
- Lab app (ADR-098): Results › Reports is now two pages. **Training reports** lists real training runs only (no promotion check folds), each named by date, rounds, state and best agent, and writes the report as soon as a run is picked. **Group check** leads with the newest check's answers as four cards and the forecaster advice, keeps a running check's log updating itself, and puts starting a new check in one box. No model behaviour change.
- Lab app: the Training page's promotion check list opens on the newest check (it sorted by name, so a partial "...-reduced-3s" check hid a later full one). No model behaviour change.
- Lab scoring version 5 (ADR-099): the weak-layer score judges the structure (slab, harder bed, hardness change of more than one step) on the pit only. A forecast surface hoar, facet or depth hoar layer at the right depth is a hit on a pit weak layer with the structure, is ignored on one without it, and is a false alarm only where the pit has no such snow nearby; facets and depth hoar count as one family. The Brier part of the uncertainty score uses three events (surface hoar, faceted snow, crust) judged the same way. The weak-layer breakdown keeps false alarms per kind. Runs keep their version; new runs, competitions and promotion checks use 5; stored competitions can be re-scored (Leaderboard › Re-score). No prediction changes and no cached prediction is invalidated. Verification numbers (945 cases, standard SNOWPACK rerun 2026-10-22): weak layers 35.2 -> 56.8, overall 52.3 -> 58.2; depth hoar found 38 -> 218 of 244. Version-5 scores do not compare with version 4.
- Lab: snowfall from the plot's snow depth sensor (ADR-100). New SNOWPACK and hybrid gene `sp_snowfall_source` (genome schema lab-genome-6; older agents upgrade with `precipitation`, so they run as before): with `snow_depth` the engine is driven by the plot's snow depth sensor until 00 UTC before the forecast starts, then by precipitation. New standard model `snowpack-snow-depth` (standard SNOWPACK with that one change) in the Leaderboard's competition form and `lab compete --agents`. The forcing file carries HS only when given, so default runs are unchanged byte for byte. Verification numbers (327 cases with a sensor, 2015-16 to 2025-26, scoring version 5, standard SNOWPACK rerun 2026-10-22): overall 56.2 -> 57.5, snow depth error 10.3 -> 8.3 cm, weak layers 51.3 -> 52.2; better in all 11 winters (one tied), 25 of 30 plot-winters; locked winters 2023-26 (68 cases) 56.0 -> 57.3. Cases before 2015 have no sensor and are unchanged.
- Site agents: an agent with snowfall from the snow depth sensor now runs on the site as in the lab (ADR-101): driven by the plot's measured snow depth to 00 UTC of the last reading's day, then precipitation; too few readings or an older season fall back to precipitation, recorded in the output. Before, it silently ran on precipitation. Check (Goat's Eye 2024-25): daily depth error against the sensor 24.0 -> 7.7 cm. Other agents and standard SNOWPACK are unchanged.
- Site: the site's SNOWPACK now takes its snowfall from the plot's snow depth sensor (ADR-102, owner's choice): driven by the measured depth to 00 UTC of the last reading's day, then precipitation; pit updates and forecasts as before. The previous standard (snowfall from precipitation) stays on the page as a weather input and a dashed depth line. Verification numbers (owner's competition, 945 cases, scoring version 5): 58.6 vs 58.1 overall; 340 cases from 2015 on 56.8 vs 55.2, 9 of 11 winters better, locked winters 56.9 vs 55.7, depth error 8.3 vs 10.2 cm. Site check, Goat's Eye 2024-25 pits: depth error 6.6 vs 10.1 cm, grain agreement 0.67 vs 0.61.
- Daily update: each GFS archive read is retried up to four times on an error answer. On 2026-10-08 the S3 archive returned a 404 error page for about one read in thirty, which lost the whole day's run. The retry lives in `ops/update.py` so the lab's prediction code hash is unchanged. No model behaviour change.
- Lab app: a competition can include training runs' agents (Leaderboard › Run a competition › Trained agents: the top two of each run's last round, by name; `lab compete --agents <training run>/<round>/<rank>`), run as they ran in training. The Leaderboard shows each agent's name and has a Winters filter, so a trained agent can be judged on its run's locked winters, for example against SNOWPACK with snow depth sensors. No model behaviour change; the lab's prediction code hash is unchanged.
- Lab: weak layers in new snow (ADR-103). New SNOWPACK output gene `sp_new_weak_factor` (genome schema lab-genome-7; older agents upgrade with 1, so they run as before): it multiplies the presence probability of facets, depth hoar and surface hoar that SNOWPACK forms in snow that fell since the last pit (above 0.9 x that pit's depth). Below probability 0.5 such a layer stays in the profile but no longer counts as a forecast weak layer. New standard model `snowpack-new-snow-check` (SNOWPACK with snow depth sensors, factor 0.4, probability 0.28) in the Leaderboard's competition form and `lab compete --agents`. Verification numbers (945 cases, scoring version 5, against `snowpack-snow-depth`): overall 58.3 -> 60.8, weak layers 57.0 -> 65.9, depth and layering unchanged; better in 26 of 28 winters and 57 of 66 plot-winters; locked winters 2023-26 57.3 -> 59.3; 785 fewer false weak layers, 28 fewer real ones found. The rule was found on these cases, so the owner's run and this winter's pits are the clean test.
- Site: the new-snow check (ADR-104, owner's choice after his 945-pit check, 60.9 vs 58.6). On the main forecast (nowcast and GFS forecasts), facets, depth hoar and surface hoar the model forms in snow since the last pit (above 0.9 x that pit's depth) are drawn faded with a dashed outline and marked unlikely in the tooltip, table and summary line; they are not removed. Display only, in the page: the site data, stored forecasts, pit scores and the lab's prediction code hash are unchanged and no rebuild is needed. Not applied to the comparison inputs or experimental agents. Verification numbers unchanged (the site's scores do not use the flag).
- Lab app (ADR-105): the blind test can freeze a standard model as well as a training run's agent (Training › Blind test on this winter › Or a standard model), so a change found on the lab's own pits, such as the new-snow check, gets a clean test on this winter's pits. The daily update scores it like any frozen agent. No model behaviour change; the lab's prediction code hash is unchanged.

- Lab: snowfall fix (ADR-106). New SNOWPACK physics gene `sp_era5_precip` (genome schema lab-genome-8; older agents upgrade with `gauge_factor`, so they run as before). With `era5_factor`, hours whose precipitation comes from ERA5 take the plot's own `era5_psum_factor` (config/plot_forcing.yaml) instead of its gauge's factor: until now Goat's Eye's winters before 2015-16, which have no gauge record, had their ERA5 snowfall cut by the Sunshine gauge's 0.9; their factor is now 1.3 (Bow Summit and Simpson unchanged). New standard model "SNOWPACK with sensors, new-snow check and snowfall fix" (`snowpack-era5-fix`). 945 cases: 60.96 -> 61.92 against the new-snow check, snow depth error 9.5 -> 8.8 cm (Goat's Eye before 2015-16 11.3 -> 9.0 cm), better in 22 of 28 winters. The blind test now recognises a model frozen before a genome schema change as the same agent.
- Site: the Snowpack Translator at `/pit/` (`web/pit/index.html`, one static page, no build). A forecaster photographs a pit wall with a ruler in frame, taps the snow surface, two ruler marks and the pit bottom; layer boundaries come from changes in brightness and texture down the wall (pixels only, no model or LLM), and hardness from the observer's hand test. Exports CAAML 6.0.3 (not yet read by the daily update, which parses CAAML v5), a chart and the photo. It installs to a phone's home screen and works with no signal (web app manifest and a service worker that caches the page; the draft and photo are kept on the phone). Linked from the upload card. The deploy check now requires `pit/index.html`, `pit/sw.js` and `pit/manifest.webmanifest`. No model behaviour change; the lab's prediction code hash is unchanged.
- Daily update (ADR-107): new command `snowagent update publish`. It checks a copy of `web/` against the deployed site as `update check-deploy` does and, only when the check passes, pushes the copy as one commit to the `site` branch, which Netlify deploys. The unattended daily update no longer needs the owner to type "deploy". Hidden files such as `.netlify/` are left out. docs/operations.md step 5 and the run time (07:05 Mountain time) are updated. No model behaviour change; the lab's prediction code hash is unchanged.
- Site: the Snowpack Translator moved to its own repository and site (benfirth-parks/snowpack-translator, https://snowpack-translator.netlify.app, owner 2026-11-14), which publishes on every merge; its only link to this app is the profiles it sends to the observation upload. `web/pit/` is now a "moved" page (both `index.html` and `voice.html`): it forwards to the new address and carries the spoken pits saved on the phone in the link (after `#`, never sent to a server). Its service worker (`pit-moved`) replaces the old offline copy with that page. `web/pit/js/` and `tests/unit/test_pit_voice.py` moved with the Translator; the deploy check requires only the four moved-page files. The upload card links to the new address. No model behaviour change; the lab's prediction code hash is unchanged.
- Site: Parks access check (`web/netlify/edge-functions/parks-access.js`, the same file every Parks app carries, master copy in the app-portal repo). Visitors Netlify places outside Canada get a bare "Not found"; `/data/*` and `/api/*` stay open so other apps and servers can still read them. The shared Parks password from the portal's sign-in is switched centrally on the portal and starts in report mode. It reaches the site with the next `snowagent update publish`. No model behaviour change; the lab's prediction code hash is unchanged.
- Site: the Parks pass now lasts 365 days instead of 30 (owner, 2026-10-31). Same file as the app-portal master. No model behaviour change.
- New sites (ADR-108, owner's ask 2026-11-02): groundwork for Parker Ridge (Jasper) and Fidelity (Rogers Pass), before their pits arrive. `snowagent ingest fts360 --section fts360_new_sites [--offline]` (Big Bend and Tangle Ridge from FTS360, 2018-11 and 2020-03 on), `snowagent ingest avcan-weather [--offline]` (Fidelity and Round Hill from the Avalanche Canada weather API, 2023-05 on), `snowagent ingest era5 --region north_west` (a separate ERA5 box and folder), `snowagent baseline --plot-config config/new_sites.yaml`. Jasper temperatures that lost their minus sign in the feed (2021-11-21 to 2023-06-12) are left out and listed. New code is in `snowagent.newsites`, outside the lab's prediction code hash: the Banff code and engine-files hashes are unchanged, so no cached prediction is invalidated; the daily update, the site and the lab do not read the new sites. No model behaviour change for Banff. Verification numbers (new sites, uncorrected, snow depth against each plot's sensor): Parker Ridge eight winters mean daily depth error 11.8 cm (5.8 to 25.5 cm), Fidelity three winters 12.7 cm, peaks within 3 cm at Fidelity.
- Site: the Snowpack Translator takes a spoken observation (ADR-109; `web/pit/voice.html`, `web/pit/js/`). The observer talks or types ("layer 100 to 83 fist plus rounds 0.5", "temperature 90 minus 3.6", "compression test 21 sudden planar at 30", "sky broken, wind light south west") and a fixed word list builds a manual snow profile from the words: no model or LLM, and words it does not know come back marked "not understood". The phone layout follows the owner's Snowpit Recorder reference screens: Info, Profile and Sat text tabs, sheets for a layer, a test result and a temperature, heights from the ground with hardness bars from the right (depths and bars from the left are a switch away), undo and redo. Exports: a two-page Letter PDF in the Snow Scope and Propagation Labs style (hardness bars, grain form and size, temperature line, test call-outs, the maximum yellow-flag count after Jamieson and Schweizer 2005), a PNG, and CAAML 6.0.3 (not yet read by the daily update). The Sat text tab packs the weather and conditions into observation shorthand, counts 160-character texts and opens Messages with the text in place; the phone sends it, by satellite where there is no signal (iPhone 14 or later, iOS 18 or later). Speech-to-text is the phone's own: the keyboard microphone, which works offline; live listening is used only where the browser has it. Everything stays on the phone and is cached for no signal (service worker `pit-v2`, which also stops storing every page as the photo page). The photo page gains Download PDF with the same sheet. The deploy check requires the new files. Tests: `tests/unit/test_pit_voice.py`, run in node. Labelled decision support, not an avalanche forecast. No model behaviour change; the lab's prediction code hash is unchanged.
- Site: the Snowpack Translator's photo page shows Photo, Voice and Sat text tabs, so both new features are one tap from its first screen. Its service worker (`pit-v3`) stores plain copies of the pages: Netlify answers `voice.html` and `index.html` with a redirect to the short address, and a redirected copy cannot answer a page load, so on a phone that installed the app and then lost signal the pages failed to open (checked against a local server that redirects the same way, before and after). No model behaviour change; the lab's prediction code hash is unchanged.
- Observations (ADR-110): CAAML v6 snow profiles are read exactly (`obs.caaml.parse_caaml_v6`), as CAAML v5 already was: the Snowpack Translator's exports, which it now sends from its own site (benfirth-parks/snowpack-translator) to the observation upload, and Snow Scope's. The inbox files them as `filed_exact` instead of `filed_not_read`. No CAAML v6 file is in `profiles/` yet, so the observed set and the verification numbers are unchanged. `obs/` is part of the lab's prediction code hash, so the hash changes and cached lab predictions are recomputed on their next run; no prediction changes.
- Observations (ADR-111): profile times dated on or after 2026-11-01 are read as Alberta Time (UTC-6), earlier ones as MST (UTC-7) as before (`obs.localtime`; owner, 2026-11-15). No 2026-27 profile yet, so no change to the observed set or verification numbers.
- Blind test (ADR-112, owner 2026-11-18): SnowpackBC (snowpackbc.com), an outside SNOWPACK forecast run with the AWSOME framework, is saved once a day by `update fetch` (station runs at Bow Summit, Lookout and Fidelity, and grid points next to Bow Summit, Goat's Eye and Simpson; stored unchanged in `archive/snowpackbc/`) and scored by `update build` against this winter's pits beside standard SNOWPACK, as issued: only a forecast saved by a case's start counts. Results on the lab app's Training page under the frozen agents. Not on the public site and not one of the five freezes. New module `ops/snowpackbc.py`, outside the lab's prediction code hash, so the hash is unchanged. No model behaviour change.
- QC (ADR-113): a weighing gauge whose reading does not change for 48 h or more while its own snow depth sensor gains 10 cm or more is flagged suspect, and those hours take the reanalysis (GFS day-1 in the live season) times the gauge's catch ratio. The Bow Summit gauge has read exactly 200.0 mm since its autumn service (2026-10-22 19 UTC) while 18 cm of snow fell, so the precipitation-only model ("Previous standard") had no snow there this winter. Across all gauge records (Bow 2016 on, Sunshine 2015 on) only this run is flagged, so past winters and the lab's cases are unchanged; the main forecast (snowfall from the depth sensor, ADR-102) is unchanged. Both files are in the lab's prediction code hash, so cached lab predictions are recomputed on their next run.
- Site (ADR-114, owner 2026-11-18): a season timeline card, "Layers through the season": every simulated profile of the season side by side (time across, height up, colour by grain form), on the same time axis as the snow depth chart, with each observed pit drawn as an outlined strip of its own layers. It follows the weather input (main forecast, without pit updates, previous standard, or an experimental agent); on the main forecast unlikely weak layers from the new-snow check are faded. Hover shows the layer; a click opens that profile or pit. Drawn in the page from the data it already loads: no rebuild, no data change. Tests: `tests/unit/test_web_timeline.py`, run in node. No model behaviour change; the lab's prediction code hash is unchanged.
- Lab (ADR-115, owner 2026-11-18): forecaster feedback, step 2 of 3. `snowagent lab feedback fetch` copies forecasters' notes from the weather explorer's new feedback box (weather-explorer PR #91) into a private, git-ignored folder; `feedback distil` asks Claude to propose rules from them (names pseudonymised); `feedback rules` and `feedback decide <id> approve|reject` let the owner review them. A rule can only scale a weak layer's or crust's presence probability by 0.5 to 1.5, and only after its newest supporting note. No agent applies rules yet; `lab/feedback/` is outside the prediction code hash, so it is unchanged. Tests: `tests/unit/test_feedback.py`. No model behaviour change.
- HRDPS forecast weather (ADR-116, owner 2026-11-18). Archive: `update fetch` extracts each 00 UTC HRDPS 2.5 km run (leads 0-48 h, hourly) at the GFS archive's points from the MSC Datamart while it still holds them (45 days) into `archive/forecasts/hrdps/`, with the URL and sha256 of every file read; older gaps are reported. This winter's runs from 2026-09-28 are archived. Option: `forecast_source: hrdps` (site, `config/plot_forcing.yaml`) and `benchmark.forecast_h72.forecast_source: hrdps` (lab) give 72 h forecasts HRDPS for 48 h, then the same issue time's GFS run; GFS alone when an HRDPS run is missing. Both default to GFS, so the site and the lab are unchanged until the owner switches. Blind test: the frozen agents keep GFS; standard SNOWPACK on HRDPS is scored beside them on the same 72 h cases (`standard_hrdps`, `blind_test.json` `hrdps`, lab app Training page). Station check, winters 2023-26: temperature error -0.7 to -1.8 K for HRDPS against -2.0 to -3.8 K for GFS; Sunshine precipitation 62-78 % of the gauge against 56-59 %. The lab's prediction code hash and config hash change, so cached lab predictions are recomputed once; no prediction changes with the defaults. Verification numbers unchanged.
- Lab (ADR-117, owner 2026-11-18): the Jasper test set. `config/lab_jasper.yaml` is a second lab for the plots outside Banff (Parker Ridge now, Bald Hills next; site codes PARK and BALD), run in its own data root (`--data-root data/lab_jasper`) so its pits never enter the Banff training cases. It takes the genome allow-list, the scoring and the case rules from config/lab.yaml (new `extends:` key), so a model is judged the same way in both places. Its import reads the converted Jasper station tables and moves temperature and humidity from Big Bend (115 m above the plot) and Tangle Ridge (1000 m above) to the plot's height, as the baseline run does; Banff's values stay as measured. How to run it: docs/lab/jasper_test_set.md. `lab/schemas/`, `lab/ingest/` and `lab/settings.py` are in the lab's prediction code hash, so cached predictions are recomputed on their next run; Banff's config hash, cases and predictions are unchanged. Verification numbers unchanged (no Jasper pit scored yet).
- Lab (ADR-117, owner's choice 2026-11-18 "Score only, never train"): Parker Ridge in every training round. 93 exact SnowPro pits of the Parker Ridge study plot (2001-02 to 2013-14, from the owner's Jasper archive) are filed under `profiles/<season>/Parker Ridge/`, and the Jasper lab runs those winters on ERA5 alone (reanalysis seasons). `lab train --area-check jasper`, the Training page's new checkbox, scores each round's tested agents (the same as on the locked winters) on the Parker Ridge cases after selection; they never train, choose or stop anything. The Training page shows a "Parker Ridge (Jasper) check" chart against standard SNOWPACK and the training report a "Somewhere it has never been" section. The Jasper weather reaches a Mac through the bundle branch `claude/lab-jasper-data`: the Training page's "Set up Parker Ridge check" button (`snowagent lab prepare-area jasper`, then init, import and build-cases with config/lab_jasper.yaml) restores it, builds the Jasper lab's own pit file and its cases. File names that put the year first ("psp05feb12" = 2005-02-12) are now read that way when the season folder says so; no Banff pit's date changes. `obs/filenames.py` is in the lab's prediction code hash, which this PR changes anyway; Banff's cases and predictions are unchanged. Verification numbers for Banff unchanged.
- Observations and lab (ADR-117 update, 2026-11-18): the 37 Parker Ridge study plot charts of 2019-20 to 2024-25 from the owner's Jasper archive are transcribed (`observations/transcriptions/<season>/*_parker_ridge_*.json`, sources under `profiles/<season>/Parker Ridge/`, plus one annotated photo kept as a non-profile record). The inventory takes `.svg` files (niViz saved one chart that way) and the page renderer draws them in headless Chromium. "PSP" is listed as a printed name of the Parker plot, so "201216 PSP" is not flagged. Three new pits are on the owner's review list and left out, as every flagged pit is. The Jasper lab now has 227 Parker Ridge cases (was 165), 62 of them in the station winters on Big Bend's weather; press "Set up Parker Ridge check" again on the Mac to build them. `obs/inventory.py` and `obs/transcription.py` are in the lab's prediction code hash, so cached predictions are recomputed on their next run; Banff's cases and predictions are unchanged. Verification numbers (Parker Ridge, scoring v5, nothing tuned to Jasper): 62 station-winter cases standard SNOWPACK 0.632 (depth error 10.3 cm), new-snow check 0.629, snow-depth model 0.610 (depth error 13.4 cm: the only sensor is Big Bend's, 2.9 km from the plot); all 227 cases standard 0.561, new-snow check 0.573. Banff unchanged.
- Site (ADR-116, owner 2026-11-18): the site's 72 h forecasts switch to HRDPS (48 h of HRDPS 2.5 km, then GFS; GFS alone when an HRDPS run is missing) from the next daily issue; `forecast_source: hrdps` in `config/plot_forcing.yaml`. Issued forecasts are unchanged. Check on this autumn's forecasts (321 matched): snow depth error at 24/48/72 h 2.2/2.7/3.2 cm on GFS, 2.1/2.7/3.3 cm on HRDPS. The lab keeps GFS cases; its engine-files hash changes, so cached lab predictions are recomputed once.
- Lab (ADR-118, owner 2026-11-18): the column model, a layered snowpack model of the lab's own with no SNOWPACK in it, as a new opt-in agent family `column` (`lab/agents/column.py`, 42 genes under `col_*` in `config/lab.yaml`, textbook defaults). It starts from the latest pit, takes snowfall from the plot's snow depth sensor and then from precipitation (the same forcing builder as the SNOWPACK agent), and computes a surface energy balance, heat conduction, water percolation and refreezing (crusts), settlement (Crocus viscosity), faceting and depth hoar from a day-averaged temperature gradient, and surface hoar. Training: preset "Column model, no SNOWPACK" or `lab train --initial column`; a starting set smaller than the survivors is filled with seeded mutants; with locked winters, round 1 also scores the best standard SNOWPACK there as the bar (`locked_reference`). The default population and family slots stay the five earlier families, so earlier runs and their resumes are unchanged; existing agents' predictions are unchanged (the prediction code hash changes, so cached lab predictions are recomputed on their next run). Verification numbers (cloud, 945 pits, untuned defaults against `snowpack-era5-fix`): composite 0.598 vs 0.616; snow depth 0.612 vs 0.627 (mean error 9.4 vs 8.8 cm, bias -1.8 vs -1.1 cm); layering 0.556 vs 0.544; weak layers 0.601 vs 0.663; better on 416 pits, worse on 494; about 0.3 s a case, no engine runs. The defaults' settlement and faceting rules were corrected after a first full pass (bugs: too-fast settlement, instantaneous near-surface gradients, surface hoar every clear night), so the locked winters are not a clean test of the defaults themselves; they remain a clean test of what evolution adds.
- Lab app (ADR-119, owner 2026-11-18): easier to use, five changes he chose together. (1) The top of every page shows what is running in plain words (the step, or a training run's round, time left and finish time), with a progress bar, and what ended lately until hidden; pages update themselves and the Refresh buttons are gone. (2) The Overview opens with "What to do next". (3) The Training page is now five pages, Start a run, Watch the run, Run results, Blind test and site and Promotion check; Watch the run says first whether the run is going now or when it ended, so an old run is never read as the current one, and the run chosen on one page is the one the next opens on. (4) The app looks for a newer version on GitHub and offers "Update and restart" (waits while anything runs; `git pull --ff-only`, reinstall or engine rebuild only when the new version needs them, then `snowagent lab app` starts the app again by itself); after a `git pull` in Terminal it offers "Restart the app". The Overview can build or rebuild the SNOWPACK engine. `lab app --no-update-check` turns the check off; the app now runs one version of the code until restarted (`--server.fileWatcherType none`). (5) Plain words: job ids, paths and commands are under "Technical details", the decision-support label shows once per page, a blind-test freeze needs a tick first. Names (`lab/services/labels.py`, display only): evolutions Tuned SNOWPACK (SNOWPACK with evolved settings), Column model, Column + site traits (not built yet), each of which a person can rename for themselves on the Overview (kept in `names.json` in the lab's data folder, which git ignores, so a personal name never reaches the repository; owner 2026-11-19); competitions Banff (Leaderboard), Jasper (Parker Ridge check), Lake Louise, Yoho and Kootenay (live blind test), Mount Revelstoke and Glacier (not in the app yet). Checked in a real browser on a practice copy: update, restart and reconnect from three pages. No change to scoring, training, cases, stored files or command lines; verification numbers unchanged.
- Lab (ADR-120, owner 2026-11-19): three more genome structures on the column model, each an opt-in agent family with its own training preset: `process` (the column model plus eight named processes with on/off switch genes and strengths), `story` (grain forms from a weighted sum of each layer's fading history; the genes are the weights) and `recipe` (weather recipes on the latest pit with no heat physics). The column model gained extension hooks and is itself unchanged (identical results; tested against `process` with every switch off). Genes under `proc_*`, `sty_*`, `rcp_*` and `plot_snowfall` in `config/lab.yaml`; 11 new unit tests. Check on the 877 training-winter cases at default settings, no training (locked winters and Parker Ridge not scored): column 0.599, process 0.587, recipe 0.579, story 0.567. The new defaults start behind; recipe and story forecast surface hoar about 2.6 times as often as the column model (finding 68 and 71 of 125 observed layers against 54, with about 450 false ones against 126). No verification numbers of the site change: lab agents are benchmark entries only. In the app each is an evolution of its own with a plain name (Process switches, Layer life stories, Weather recipes; `lab/services/labels.py`, ADR-119), which a person can rename for themselves on the Overview.
- Observations (ADR-121, owner 2026-11-19): observer names and e-mail addresses removed from the transcription notes (`[name removed]`); no measured value or score changes. `transcribe_cli validate` now strips observer labels and e-mail addresses before validating (`scrub` cleans a folder), validation flags `observer_text_in:<field>`, inbox and inventory notes are stripped, and a test guards every committed transcription. Raw files in `profiles/` unchanged.
- Lab (ADR-122, owner 2026-11-19): the site scorecard, a fourth opt-in genome structure. `config/site_traits.yaml` holds the four plots' fixed traits, dated before any training: the owner's site sheet (final 2026-11-19 00:57 UTC) and terrain numbers from a 30 m elevation map (terrain position, aspect, shelter from eight wind directions; scripts and their results in `scripts/site_terrain/`). Agent family `scorecard` (39 genes, no per-plot gene): three site indices and eighteen shared weights set six dials on the column model, plus three genes for shelter from each hour's wind direction. All weights start at 0, so the default is exactly the column model (identical on 147 training-winter cases). Its test is Parker Ridge, not the Banff winters. In the app it is the evolution "Column + site traits" (kind of run "Column + site traits, no SNOWPACK"). The column forcing now carries wind direction, and `ColumnExt.weather` lets a family change the wind and precipitation a plot gets. New sources in README section 6 (MRDEM-30 as model input; canopy height map and Sentinel-2 as checks only). 3 new unit tests. No verification numbers change.
- Lab (ADR-123, owner 2026-11-19): trimmed genomes. `snowagent lab sensitivity <family>` moves each gene of a family on its own (halfway to each bound) on a stratified sample of the training winters, never the locked winters, and ranks the genes by how far the score moves. `genome.trimmed` in `config/lab.yaml` holds the twelve most sensitive genes of each of the five structures on the lab's own model (the scorecard: two site genes and ten others), and `lab train --trim` evolves only those; the other genes are fixed at their starting values, not removed. Screen of 2026-11-19 on 150 training-winter cases: column 42 genes to 12, process 45 to 12, recipe 39 to 12, story 31 to 12, scorecard 39 to 12 (ten column settings and two site weights, both on surface hoar). The surface hoar growth rate is the most sensitive gene by far; no default was changed. New kinds of run "..., trimmed" beside the full ones, with the same budget; a trimmed run's plan records its lists and its label says "trimmed". Table of every gene: `docs/lab/gene_sensitivity_2026-11-19.md`. A run without `--trim` is unchanged. Also removes a duplicated ADR-120 line from this changelog. 9 new unit tests. No verification numbers change.
- Lab (ADR-124, owner 2026-11-19): what the pit reset is worth, and switches to test other resets. `lab compete` takes `--pit-reset` (layers, the adopted reset; depth; layers_model_mass; off), `--sensor-trust` (where the snow depth sensor drives the snowfall, reset to a depth between the sensor's and the pit's) and `--learn-precip-cm` (learn the winter's snowfall error from its pits). The defaults are the adopted run: its plans, restart-segment keys, engine-profile keys and site-run reuse are unchanged, and a test never shares a stored result with it. Cloud runs of the standard model on all 945 Banff and 227 Parker Ridge cases: the reset is worth +7.9 points of 100 on the training winters, +7.9 on the locked winters and +15.7 at Parker Ridge (the column model's starting pit +4.1, +3.0, +13.2). No switch beat the adopted reset on the training winters. Two ideas tried outside the lab gained there and were not confirmed (the pit's hand hardness carried forward: nothing on the locked winters; the pit's temperature readings: +0.1, nothing at Parker Ridge), so nothing is adopted; sensor trust and snowfall learning help at Parker Ridge only, which is the owner's call. Numbers and method: docs/lab/pit_reset.md. 12 new unit tests. `lab/agents/` and `lab/competition/` are in the lab's prediction code hash, so cached predictions are recomputed once on their next run. No model behaviour change; verification numbers unchanged.
- Lab (ADR-125, owner 2026-11-19): the winter-by-winter test, `snowagent lab winter-test` and the app page Competitions and checks › Winter-by-winter test. It tests a kind of training on winters it never saw: the winters outside the three locked ones are dealt out into 5 groups (every group has old and recent winters), the training is repeated with one group held out (by default the column model, 6 rounds of 10 agents), and each held-out winter is scored for the trained agent, the same model untrained and the best standard SNOWPACK. The result gives every winter's scores, the average difference with its spread, lowest, highest and 90% range, the winters better and worse, and what was memorised (what training added on the winters it saw less what it added on the unseen ones), in sentences on the page and from the command, with the computing time. The locked winters stay out of every part of it and Parker Ridge stays its own check. A fold's case set may hold out a group of winters (`loso_<w1>+<w2>`; the manifest's `holdout_season` then holds the group). Time estimates count only the families a run's children can have (a column-only run no longer shows a range up to SNOWPACK's cost), the round-1 fill and the bar's SNOWPACK runs, and use the computer's own case-build time. The bar at the top of the app shows a running test or promotion check as one line with its part and the time left. Cloud smoke test (one plot, 9 winters in 2 folds, 2 rounds of 4 agents): 11 minutes from an empty cache, the same numbers twice. Estimated for the full data: 5.7 h on 4 cloud cores for the default, about 3 h on the Mac with 8 workers (not measured there). 12 new unit tests. It tests full runs: the trimmed runs of ADR-123 are not covered yet. No verification numbers change. `lab/settings.py` and `lab/benchmark/` are in the lab's prediction code hash, so cached predictions are recomputed once on their next run (same results); no stored case changes.
- Lab (ADR-126, 2026-11-19): time estimates rest on the computer's own measured speeds. The owner's first winter test on the Mac was estimated at 3 h 18 min and took 53 min, because the Mac had never timed a column-model agent and the estimate silently used a built-in guess of 0.5 s an agent a case (the Mac needs 0.06 to 0.10 s). Before an estimate of a minute or more relies on a family the computer has never timed, or timed only by runs much smaller than the one to estimate, the family is now timed there (`training/calibrate.py`: 8 agents a case on a sample of the run's training cases, a throwaway cache, never the locked winters; about 10 seconds), and an estimate names what it still guesses (`guessed`, a line in the log, a sentence on the page). Nothing is timed beside a training run that is going in another process (it would measure a busy computer): the estimate says so and is measured when asked again after the run. The built-in numbers of the column model and its structures are measured ones now (0.07 to 0.15 s). An engine profile counts as cached only when the engine index shows one made by this code and engine (the index notes a stamp beside the key): after an update an estimate could take SNOWPACK runs for done that were still to come (for a winter test on the Mac, the bar's runs, 5 to 15 min). The held-out scoring's times feed the running means, `--engine none` counts no engine run, and a check counts an incumbent profile once over its folds. Kinds of winter test, with times from the Mac: Quick about 1 hour (was 3), Full training overnight 5 to 7 hours (5 groups, 30 rounds of 20 agents, the budget of a full column-model run; replaces Overnight, 12 rounds of 12, which takes an hour and a half), Every winter on its own 4 to 5 hours (was 16). 9 new unit tests. No prediction, score or case changes and no cache is invalidated (the change is outside the prediction-code hash). No verification numbers change.
- Lab (ADR-126 addendum, 2026-11-19): the time left of a running training round, and so of a winter test or promotion check, takes the pace of the step its counter belongs to. A round that screens new physics on a few cases first counted those cases and then its full scoring from 0 against the time since the round began, so right after a screen the first ten cases of the full scoring stood for the whole round and the bar could show tens of hours for some minutes (likely why the owner's promotion check showed 33 h 26 min an hour and a half in). A round now notes when its current step began (`step_started_at` in the run's status), and the share done leaves the screen's counter out. 2 new test cases in existing tests. No prediction, score or case changes; no verification numbers change.
- Lab (ADR-127, owner 2026-11-19): the stability check, `snowagent lab stability-check` and the app page Competitions and checks › Stability check. For every pit with a stability test that broke at a known depth (448 of 663 study-plot pits have one; locked winters left out), it runs each chosen agent's SNOWPACK again, reads SK38, critical crack length and RTA at the valid time, adds the lemons count of the model's layers, and reports how often each number's weakest layer sits within 10 cm of a layer that broke, against chance, and what share of broken layers and of the rest of the column each flags. Compression test results the SnowPro 3.x files keep only in their raw text are read there. Nothing in the competition, the agents or the cached forecasts changes (outside the prediction-code hash). No verification numbers change.
- Lab (ADR-128, owner 2026-11-19): a fixed on/off switch for the column model, `col_old_facets` (off by default): with it on, the last pit's facets and depth hoar keep the observer's hardness and do not round back to rounded grains in dry snow. Found while looking into the three winters the column model lost in the owner's first winter-by-winter test: its losses sit in forecasts that start from a pit more than four weeks old (-9.5 points against SNOWPACK there, +0.5 within two weeks), where it hardened and rounded soft basal facets. On training winters only, the switch added +0.38 points on the 22 winters other than the three (better in 18) on the untrained model and +0.37 to +0.72 on the trained winners of three winter-test groups (13 of 15 unseen winters better); the locked winters were not read. New: genes may be `fixed` (never mutated, crossed, screened or counted as drift; left out of the genome hash at their default, so every existing genome keeps its id), and the standard model `column-old-facets` starts a run with the switch on. 5 new unit tests. No existing agent's predictions change; the training cache's prediction context changes as with any code change. Winter test with the switch on and off (cloud, Quick, training winters): untrained model +0.4 points with it on (21 of 25 winters better), trained winners -0.3 (13 of 25 better, within training's randomness); it stays off by default (ADR-128).
- Lab app (ADR-127 fix, 2026-11-19): the Stability check page's agent list offers the top agents of the training runs themselves, leaves out promotion-check folds (which had pushed the main runs off the list), skips agents with no SNOWPACK, and offers each agent once. No model behaviour change.
- Lab app (ADR-119 fix, 2026-11-19): **Update and restart** no longer uses `git pull`. On the owner's Mac it stopped twice with "Cannot fast-forward to multiple branches", which `git pull` gives when FETCH_HEAD holds more than one branch to merge (a duplicated `remote.origin.fetch` or `branch.<name>.merge` setting, or a background check fetching at the same moment). The update's first step is now `python -m snowagent.lab.services.update fast-forward <root> <branch>`: it fetches the branch into `origin/<branch>` with an explicit refspec (tried up to 4 times), then runs `git merge --ff-only origin/<branch>`, so neither FETCH_HEAD nor the copy's own git settings matter. 1 new test. No model behaviour change.
- Lab (ADR-129, owner 2026-11-19): the score's weights move toward what the forecasts are for: snow depth 0.10 (was 0.20), layering 0.35 (0.30), weak layers 0.30 (0.25), confidence 0.15 and robustness 0.10 unchanged (`config/lab.yaml`; the components and scoring version 5 are unchanged). New runs, competitions, checks, the blind-test summary and the Jasper lab use them. A training run now keeps the weights it started with when resumed (it used to refuse), so a run going while this merges finishes as it began; the training report reads the run's own weights. Re-scored from the stored per-case scores (no model run): no verdict flips (promotion check 56.7 vs 56.3 -> 55.7 vs 55.0, still a pass; winter test 62.2 vs 62.1 -> 62.0 vs 61.6; full check of the third run's winner still fails), but the 2026-11-19 run's own selection rule would keep standard SNOWPACK on top under the new weights, in the run and in all three promotion-check folds. Cheat test: the real forecast's margin over the best of the four fake forecasts grows from 9.8 to 11.6 points. 1 new unit test. Verification numbers: every composite changes by the reweighting (table in ADR-129); no forecast changes.
- Lab (ADR-130, owner 2026-11-19): training in a cloud computer. `scripts/cloud_train.sh` runs `lab train` and saves the run's folder and its cache to a lasting folder after every round, restoring and resuming on a new computer; `scripts/cloud_queue.sh` runs the five no-SNOWPACK structures, full then trimmed, with one budget (15 rounds of 20) and the Parker Ridge check. No change to training, scoring or cases.
- Lab (ADR-131, 2026-11-20): training keeps one challenger among the survivors. When the round's best (often standard SNOWPACK, which pays no unevenness or drift penalty against itself) leads, and the other survivor would be an agent that does not beat it on the composite while some other agent does, that slot goes to the best-ranked agent that beats it. The owner's 2026-11-20 run spent rounds 5 to 9 breeding from standard SNOWPACK and a near-copy of it this way. The best, the scores, the locked-winter test and promotion are unchanged; older plans resume as they were. 2 new unit tests. No model behaviour change outside the choice of survivors.
- Lab (ADR-132, 2026-11-20): the challenger survivor slot now keeps the agent with the highest training average whenever the ranking left it out and it beats the round's best. ADR-131 switched itself off when a near-copy of standard SNOWPACK led it by a hair (0.5798 vs 0.5792 in the owner's 2026-11-20 13:30 run), so agents 2 points ahead were dropped for 8 rounds. The best, scores, locked-winter test and promotion are unchanged; runs that recorded ADR-131 resume with it. 1 new unit test. No model behaviour change outside the choice of survivors.
- Lab app (ADR-133, owner 2026-11-21): new page Evolutions (training) › How agents change. For any training run, live or finished, it shows what the run may change, the score weights it ranks with next to today's, how far each round's best agent has moved from the standard settings (total and per setting as a heat map), one setting across every agent of every round, and one agent's full settings with its family tree. The round being tested appears before it is scored. Runs trained in the cloud can be added from their `.tar.gz`. Every setting of the lab's own model families has a plain name (also on the Run results card). 7 new tests. Display only; no model behaviour change and no verification numbers change.
- Lab (ADR-135, 2026-11-22): `lab train --focus F` aims survivor selection at next-pit forecasts, spring pits and crusts (each such case weighs 1 + F per kind; plus a small reward for crusts found), where the process switches winner trails the best standard SNOWPACK. Off by default; older plans unchanged; scores and reports unchanged. 3 new unit tests.
- Lab (ADR-134, 2026-11-21): a training run with SNOWPACK agents starts from the best standard SNOWPACK (`snowpack-era5-fix`: sensors, new-snow check, snowfall fix) and is measured against it. It joins round 1 beside plain SNOWPACK. The drift penalty and the evenness yardstick count from it, and the Watch the run page, the training report, the Parker Ridge summary and the promotion check's bar compare with it (`lab train --standard`; `none` keeps plain SNOWPACK; older plans unchanged). Why: the drift penalty counted the best standard's three fixes as a 0.55-point handicap, and the top agents never found its new-snow check. Cloud check on 2026-11-21 (current weights, 6 agents, same code): the two top agents scored *below* the best standard on the winters they trained on (Adriana Kensington 60.8, the seed-6 winner 60.8, best standard 61.5). With the new-snow check added and nothing else changed, they reach 62.6 and 62.7 (+1.2, 90% range +0.8 to +1.6, 20-21 of 25 winters better), with facet and depth hoar false alarms 856 -> 502 and found 85% -> 83%. On unseen pits: locked winters +0.3 and +0.4 against the best standard (68 pits, inside chance; false alarms 72 -> 39), Parker Ridge +1.2 and +1.1 (227 pits, 90% range +0.2 to +2.2 and +0.1 to +2.1; false alarms 252 -> 186). 4 new unit tests, 6 updated. No forecast or score changes; new runs choose survivors differently.
- Site (ADR-137, owner 2026-11-22): Carver Daniels, the evolved lab process-switches model (no SNOWPACK), is the site's main simulated snowpack. The page opens on its layers at every plot, with a banner saying it is an evolved lab model (research and decision support, not an avalanche forecast); standard SNOWPACK's inputs stay in the Weather input menu, each labelled as SNOWPACK, and its forecasts are the only forecasts for now. The model is named in `config/site_main_model.json`, so a better evolved genome can replace it without code changes. `update build` runs the live season (new module `ops/main_model.py`, about 11 s a plot); `snowagent update main-model --season Y` backfills past seasons. `lab.agents.column.simulate` now runs through `run_hours` (the same hourly loop, split so the site can read the column every 6 h); lab predictions are identical (checked on every synthetic case with Carver's genome), but the file is in the lab's prediction code hash, so cached lab predictions are recomputed once. `sites.json` lists each season's main-model file (`main`) and no longer reads `_agents.json`/`_main.json` side files as seasons. 7 new unit tests. Verification: standard SNOWPACK numbers unchanged; the main model's pit scores are in its files.
- Lab (ADR-136, owner 2026-11-22): a new opt-in model kind "Process switches + melt" (`process_melt`): process switches whose melt, refreeze and water settings (albedo, turbulent and longwave exchange, ground temperature, conductivity, water held, the refrozen share that makes a crust) evolve too, aimed at spring and crust misses. At the default settings it predicts exactly as process switches, and a process agent such as Carver Daniels seeds it unchanged. `lab train --period spring|warm|spring_or_warm` (Training page: "Pits to train and test on") trains and tests on spring pits (March to June) and/or pits after a warm spell (6 hours at or above 0 degC in the 3 days before), locked winters and the Parker Ridge check included. The Training page also offers the ADR-135 weak-spot weight. 10 new unit tests. No existing model, score or run changes.
- Fix (2026-11-22): site and blind-test names may be up to 64 characters and contain commas, so the standard model "SNOWPACK with sensors, new-snow check and snowfall fix" (ADR-106 name) can be frozen and sent again. Three `test_site_agents.py` tests had been failing on main since that name was added; the daily update had held its sync with main because of them. No model behaviour change.
- Site (ADR-139, owner 2026-11-22): **Parker Ridge** (Jasper, 2010 m) is the site's fourth plot, with its pits, standard SNOWPACK, the main model and the experimental agents. Its recipe stays in `config/new_sites.yaml` (Big Bend station 2.9 km away, the north-west ERA5 box, no correction factors; plot_forcing.yaml and the lab's Banff inputs are unchanged): station weather from 2018-19, ERA5 alone and uncorrected for the 2001-02 to 2013-14 winters of the SnowPro pits, forecasts (GFS, HRDPS) from the 2026-27 season at the point `parker_ridge_plot`. The daily fetch adds a `new_sites` step (Big Bend and Tangle Ridge from FTS360, archived and converted; GFS and HRDPS into `archive/forecasts/new_sites/`, GFS retried over the whole live season; ERA5 months of the north-west box) and `update bootstrap` restores that box from the Jasper data branch. New on the page: **Side by side**, the main model, the best evolved SNOWPACK agent (standard SNOWPACK where none ran) and the observed pit at the same height scale, and every simulated model's layers through the season; the brief and "How this works" describe the current models and Parker Ridge. Bobby Bada Bing (the evolved SNOWPACK agent that passed the promotion check, ADR-084 route) was added to the site-agents branch on the owner's choice. 5 new unit tests, 7 updated for the fourth plot. Verification at Parker Ridge (standard SNOWPACK, uncorrected): see ADR-139. `web/build.py` and `baseline/assemble.py` changed, so cached lab predictions are recomputed once.

- Lab (ADR-140, owner 2026-11-22): named-layer check, `snowagent lab named-layers --run <competition>` (and `--table` for every named layer as CSV) and the app page Competitions and checks › Named-layer check. Where the observer named a layer by the day it formed ("Nov 5 crust"), does each agent of a finished competition forecast a layer of that kind there, against chance, split by kind, by part of the winter, by training and locked winters and by whether the layer formed after the last pit the agent saw? Read-only: no score, selection or prediction changes. First trial on all 945 cases: Carver Daniels and snowpack-era5-fix tied above chance (+23 and +24 points). 25 new unit tests.
- Fix (ADR-139, 2026-11-22): the daily fetch now files the north-west ERA5 box's unpublished months as not yet available, like the Banff box, instead of a daily "extraction failed" warning (the worker process hid the 404 behind its traceback). 1 new unit test. No model behaviour change.
- Lab (ADR-141, owner 2026-11-22): process switches can gate crusts on the warm spell (`proc_sw_crustgate`, fixed, off): a refreeze makes a crust only after a spell with enough rain, enough hours above 0 °C or a run of strong-sun days, learned on training winters (1 mm, 24 h, 2 days). Carver with the gate: new crusts between pits 10 right / 12 extra vs 4 / 19 on training winters; locked and Parker a tie on the composite. Not adopted for the site; existing genomes unchanged. 6 new tests.
- Lab (ADR-138, owner 2026-11-22): `lab train --train-area jasper` trains on Parker Ridge pits beside the run's own plots (their locked winters join the locked test), and a plot left out with `--plots` keeps its own genes at their starting values, so an agent can be trained on Bow Summit, Goat's Eye and Parker Ridge and then tested on Simpson, which it never saw. No change to the score, the defaults or any existing run.
- Lab (ADR-142, owner 2026-11-22): the process switches (and process_melt) carry the column model's old-facets switch (`col_old_facets`, ADR-128; fixed, off), and the standard model `process-old-facets` starts a run with it on. Every saved process genome keeps its id and predictions. Study behind it: the named-layer check's facet "chance" is high because the pits are faceted in about two thirds of the column; on a depth-slice check Carver places facets as well as snowpack-era5-fix but forecasts fewer, mostly in the snow since the last pit. Carver with the switch: +0.42 points on training winters (21 of 25 better), +0.1 on the locked winters and +0.35 at Parker Ridge against Carver; a retraining with the switch on found nothing clearly better. Not yet the site model (owner's call). 4 new unit tests.
- Site (ADR-142, ADR-143, owner 2026-11-23): the main simulated snowpack is Carver Daniels with old facets kept and facets by hours (`config/site_main_model.json`, genome `b7caa2e918`); the name on the site stays Carver Daniels. Past seasons change only when their main run is made again (`snowagent update main-model --season <season>`).
- Lab (ADR-143, owner 2026-11-23): process switches can count faceting by the hours above the faceting gradient (`proc_sw_duration`, fixed, off; `proc_facet_excess_cap`), and the standard model `process-facet-hours` starts a run with it. Carver with old facets kept and facets by hours (120 h, kinetics off): against snowpack-era5-fix +2.75 points on training winters, +3.32 on the locked winters, +1.99 at Parker Ridge (Carver: +1.15, +1.88, +0.05). Existing genomes unchanged. 4 new unit tests.
- Lab (ADR-144, owner 2026-11-23): the stability check runs on models without SNOWPACK (Carver Daniels, the site's main model, as agent `main`; column, process switches and the other own models). They are checked on their own forecast's layers with the four-sign count (persistent grains, soft, hardness jump, depth), which SNOWPACK agents now get too; the report and page open with one like-for-like table. Older checks can be re-scored from the page without running SNOWPACK again. No prediction or score changes. 4 new unit tests.
- Lab (ADR-145, 2026-11-23): the stability check cuts every model layer into 1 cm slices before scoring, so a thick layer counts only where it is near a break and models with coarse layers (Carver) compare fairly with SNOWPACK. First result, four-sign count on 590 pits: Carver 40% hits at 33% chance, SNOWPACK 45% (SK38 57%). SNOWPACK's numbers moved by at most 1 point. 1 new unit test.
- Site (ADR-146, owner 2026-11-23): times on the page are Alberta Time (AT, UTC-6) from 1 November 2026 and MST (UTC-7) before, as for the profile exports (ADR-111), instead of MST throughout. The Time menu offers the outputs' local hours on the selected day (00, 06, 12, 18 AT; 05, 11, 17, 23 MST before the switch). Data files unchanged. 6 new unit tests (node).
- Lab (ADR-147, 2026-11-23): the stability check computes SK38 for the lab's own column models (column, process switches, Carver Daniels) from their own model layers with SNOWPACK's published formula, and adds "depth alone", SK38 of a column without layers, for every model (SNOWPACK from its element densities). `--agent` also takes a genome JSON file. Carver's SK38 pick hits 55.8% vs snowpack-era5-fix 56.1% (chance 33%, depth alone 52%); its four-sign gap (40% vs 45%) is how the site merges layers (SNOWPACK merged the same way scores 40%). Near-surface faceting raised the pick to 56.7% but cost 1.7 points of the main score: not adopted. Check version `lab-stability-check-4`; 3 new tests. Forecasts and verification numbers unchanged.
- Lab (ADR-148, owner 2026-11-23): the Mac queue. The cloud queues heavy lab jobs on the `mac-queue` branch, and `snowagent lab mac-queue tick` (launchd every 30 minutes, `scripts/mac_runner/install.sh`) runs them on the owner's Mac one at a time, with nice 10, performance cores minus two and mains power only. It resumes cut jobs and publishes each job's small outputs to `mac-results`. Guide: `docs/lab/mac_queue.md`.
- Lab (ADR-149, owner 2026-11-23): Bald Hills (Jasper) test site with its own weather (Maligne station, ERA5 box; `config/lab_bald.yaml`, `config/lab_bald_era5p.yaml` with ERA5 precipitation; area keys `bald`, `bald_era5p`), 19 transcribed study-plot pits (15 scored, 26 cases), and a converter for the Maligne logger's 2024 column renames. Result: Carver Daniels is level with snowpack-era5-fix at a plot it never saw (-0.2 with ERA5 snowfall, -3.3 with the gauge, both inside chance); a training run seeded from Carver without Bald Hills gained nothing clear there and lost on the Banff locked winters, so nothing is adopted. 3 new unit tests. No prediction or score changes.
- Lab (ADR-150, owner 2026-11-23): a **Mac queue** page in the lab app (Background) showing running, waiting and ended queue jobs, with a Check-the-queue-now button. The Mac runner reports an empty queue at once (`idle` in `heartbeat.json`), so the cloud can message the owner and refill it.
- Lab (ADR-151, owner 2026-11-23): Mac queue jobs start and resume on battery as well as on mains power; the owner manages the power. 1 test changed. No prediction or score changes.
- Lab results (2026-11-23): reduced 3-winter promotion check of the 2026-11-23 SNOWPACK training winner, run on the owner's Mac (Mac queue): the winner was standard SNOWPACK `snowpack-era5-fix` itself, every fold's winner was the incumbent, 3 ties, pooled 0.6328 vs 0.6328 on 64 held-out cases: FAIL. Written up in `docs/lab/training.md`. No model behaviour, score or site change.
- Lab results (2026-11-23): Quick winter-by-winter tests (ADR-125, seed 0, 877 pits, locked winters kept out) on the owner's Mac of training from `process-facet-hours` (Carver Daniels' base) and from plain `process`: on unseen winters 63.2 vs SNOWPACK 61.6 (+1.2 a winter, 13 of 25 better) and 61.4 vs 61.6 (-0.7 a winter, 11 of 25 better); training gain +3.3 and +2.6 a winter, no sign of memorising. Written up in `docs/lab/training.md`. No model behaviour, score or site change.
- Lab (ADR-152, owner 2026-11-24): published weather options for the process switches, fixed and off: rain or snow
  from temperature and humidity (`proc_sw_phase`, Jennings and Molotch 2019; `proc_phase_shift_k` leans to snow) and
  wind-dependent snow gauge catch (`proc_sw_catch`, Kochendorfer et al. 2017). Carver with snow leaning 1 K warmer:
  training -0.01, locked +0.74, Parker +0.34, Bald Hills +0.43 (gauge) / +0.37 (ERA5) against Carver, about 8 %
  fewer false crusts; the published band unchanged and the gauge catch did not help. Night-sky check: Carver's snow
  is 4-5 degC too cold near the surface, but adding sky heat lowers the score. Existing genomes unchanged. 7 new unit
  tests.
- Lab results (2026-11-24): seeds 1 and 2 of the Quick winter-by-winter test of training from `process-facet-hours` (ADR-125, 877 pits, locked winters kept out) on the owner's Mac: on unseen winters +1.8 and +1.9 points a winter against SNOWPACK (16 and 18 of 25 winters better, 90% ranges clear of zero); with seed 0 (+1.2) the three seeds average +1.6. Training gain +3.9 and +4.0 a winter, helped in all 25 winters, no sign of memorising. Written up in `docs/lab/training.md`. No model behaviour, score or site change.
- ADR-153 (2026-11-24): published new-snow density formulas as a fixed process-switch option `proc_sw_newsnow`
  (Hedstrom and Pomeroy 1998; Pahaut 1976), off by default. Carver's too-dense top snow comes mostly from older
  near-surface snow settling, not from the new snow. Hedstrom: better weak-layer pick (SK38 +2.0 training, +5.3
  locked), overall score +0.4 training, +0.5 Parker, +2.5 Bald Hills gauge, but -0.4 on the locked winters; not put
  on the site. Existing genomes unchanged. 4 new unit tests.
- Lab (ADR-154, owner 2026-11-24): depth hoar only at the base of the snowpack, a fixed switch (off by default) for the column model, process switches and process_melt (`col_dh_base`: facets turn into depth hoar only in the lowest half of the snow depth and within 0.5 m of the ground) and for SNOWPACK's output (`sp_dh_base`: SNOWPACK's depth hoar above that base is reported as facets). New standard models `process-dh-base` and `snowpack-era5-fix-dh-base`; genome size guard 64 -> 72. Pits: 99.5 % of 563 depth hoar layers start in that base. snowpack-era5-fix with the rule: +0.27 points per pit on training winters, +0.35 locked, +0.36 Parker Ridge (false depth hoar 91 -> 49 on training), Bald Hills -0.07 / -0.52 (26 pits, inside chance); Carver Daniels unchanged (+0.00 / +0.02 / -0.02). Site (owner's choice): the main model Carver Daniels runs with the rule on (genome process-dbf18bab4b) and the site's SNOWPACK profiles show depth hoar above the base as facets. 12 new unit tests, 3 updated. No saved lab agent's predictions change.
- Lab (ADR-156, owner 2026-11-24): process switches can keep melt forms from faceting (`proc_sw_meltkeep`, fixed, off: `brake`, `crust`, `both`). The rain-crust drop after facets by hours (55% -> 45% named rain crusts) was one pit whose pencil-hard melt layer turned to facets; `crust` (a hard, dry pit melt form starts as a crust) wins it back with the main score unchanged (training 0.00, locked +0.05, Parker -0.01, Bald Hills 0.00). With the crust gate and lean-to-snow also on: training -0.04, locked +0.56, Parker +0.74, Bald Hills -0.10 / +0.35 against Carver; more crusts found and more false ones. Existing genomes unchanged; site model unchanged. 4 new unit tests.
- Site (ADR-156, owner 2026-11-24): the main simulated snowpack Carver Daniels now also keeps hard melt layers of the last pit as crusts, gates crusts on the warm spell (ADR-141) and uses the lean-to-snow rain/snow split (ADR-152) (`config/site_main_model.json`, genome `f010e90861`, same name). Against snowpack-era5-fix: +2.6 training, +3.9 locked, +2.8 Parker Ridge (was +2.7, +3.3, +2.0). Past seasons change when their main run is made again.
- Lab (ADR-157, owner 2026-11-24): known-answer test of training. `snowagent lab known-answer` copies the lab's cases with every withheld pit replaced by a known agent's prediction plus observer noise; `snowagent lab known-answer-read` compares a run's winner with the true settings gene by gene. With Carver Daniels as the answer, training closed 92-97 % of the score gap (truth 85.1, winner 84.9 on training winters; 84.8 vs 83.8 locked) but recovered only 5 of 18 effective settings with a fresh seed; seed 0 looked better (9 of 18) because Carver's own training used the same random stream. 6 new unit tests. No model behaviour, score or site change.
- Lab (ADR-158, owner 2026-11-24): Mac queue disk guard. Jobs use `outputs/mac_queue/tmp` as their temporary folder, cleared after every job; nothing starts below 50 GB free; a running job (workers too) is stopped below 20 GB and resumed when there is room; the training cache is cleared past 30 GB or when the disk is low; the runner ticks every 5 minutes. Guide: `docs/lab/mac_queue.md`.
- Lab (ADR-159, owner 2026-11-24): Mac queue disk report. A fall of 5 GB or more between ticks, or a disk below 50 GB, writes a report of the biggest folders, temporary folders, swap and deleted-but-open files, published to `disk/` on `mac-results`. ADR-158's account of the cause is corrected: the disk was full before the training, which ran no SNOWPACK.
- Lab (ADR-160, owner 2026-11-24): the Mac queue's clean-up no longer holds up a tick: sizes from `du` with a time limit, the cache measured every 6 hours, and folders cleared by renaming them aside and deleting them in the background.
- Lab (ADR-161, owner 2026-11-24): `snowagent lab train --genes` evolves only a named list of genes. Three seeds on 10 of Carver's genes agreed on more Bow Summit snowfall, slower depth hoar and a weaker crust effect on the snow above; that candidate scores +0.2 (training), +0.2 (locked), +0.5 (Parker) per pit against the site Carver, all inside chance; not adopted. 1 new unit test. No model behaviour, score or site change.
- Lab results (2026-11-25): reduced 3-winter promotion check (5 rounds of 7) of Adriana Kensington, the 2026-11-19 SNOWPACK training winner, on the owner's Mac (Mac queue): every fold's winner was plain SNOWPACK, 3 ties, pooled 0.5496 vs 0.5496 on 91 held-out cases: FAIL; five rounds do not repeat the 17-round search, so the reduced check cannot test her. Written up in `docs/lab/training.md`. No model behaviour, score or site change.
- Lab results (2026-11-25/26, owner's Mac): thorough winter-by-winter test of training from `process-facet-hours` (every winter held out, seed 0): pooled 0.6277 vs SNOWPACK 0.6161, +0.6 a winter (90% range -0.5 to +1.8), 12 wins / 12 losses / 1 tie: pass at the limit. 10x10 training run from `process-facet-hours`: winner `r10-x01-process`, composite 0.6418, locked 0.6278. Its stability check beside Carver Daniels: level (SK38 56% both, layering skill +2.8 vs +3.0 pts). Written up in `docs/lab/training.md`. No model behaviour or verification number changes.
- Lab results (2026-11-26/27, owner's Mac): reduced 3-winter promotion check (5 rounds of 6) of the 10x10 facet-hours winner `r10-x01-process`: 3 wins, pooled 0.6189 vs plain SNOWPACK 0.5496 on 91 held-out cases (+0.069; 2022-2023 only +0.008): PASS, the first passing check in the lab; it tests the reduced procedure against plain SNOWPACK, not against Carver Daniels. Plain-process Quick winter tests, seeds 1 and 2: -0.4 and +0.2 a winter vs SNOWPACK (seed 0 -0.7), all fail the check's rule; facets-by-hours stays the better start. Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-27, owner's Mac): 10x10 runs from `process-facet-hours` with seeds 1 and 2 (winners `r10-x01-process` 0.6415 / locked 0.6176 and `r08-x01-process` 0.6412 / 0.6144; seed 0 0.6418 / 0.6278) and their reduced 3-winter promotion checks: both PASS with 3 wins, pooled 0.6299 and 0.6245 vs plain SNOWPACK 0.5496 on 91 held-out cases, repeating seed 0's PASS. All three seeds turn off the surface and wind switches; other genes disagree. Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-27, owner's Mac): stability check of the 10x10 facet-hours seed-1 and seed-2 winners: SK38 weakest-spot hits 56% and 57% vs 53% depth alone (+3.7 and +4.0 pts layering skill; seed 0 +2.8, Carver Daniels +3.0), four-sign count 39% and 40%; level with seed 0 and Carver. Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-27, owner's Mac): full-strength 3-winter promotion check (the run's own 10 rounds of 10) of the 10x10 facet-hours seed-0 winner `r10-x01-process`: 3 wins, pooled 0.6206 vs plain SNOWPACK 0.5496 on 91 held-out cases (+0.071; reduced check +0.069; 2022-2023 only +0.005): PASS, repeating the reduced result. Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-27, owner's Mac): 10x10 run from `process-facet-hours` with seed 3: winner `r08-x02-process`, training composite 0.6338 and locked winters 0.6006, below seeds 0-2 (0.6412-0.6418 / 0.6144-0.6278); it started 1 point lower and stalled from round 8. All four seeds turn the surface switch off and three of four put faceting hours at 24 h; seed 3 keeps wind and kinetics on and depth hoar hours still disagree (252-572 h), so nothing new is adopted (ADR-161). Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-27, owner's Mac): full-strength 3-winter promotion checks (the runs' own 10 rounds of 10) of the 10x10 facet-hours seed-1 and seed-2 winners: both PASS with 3 wins, pooled 0.6319 and 0.6474 vs plain SNOWPACK 0.5496 on 91 held-out cases (+0.082 and +0.098; reduced checks +0.080 and +0.075; seed 0 full +0.071). All three seeds now pass at full strength; seed 2 also edges SNOWPACK on robustness (0.688 vs 0.678). Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-28, owner's Mac): Carver Daniels retrained from the site genome on the corrected pits (ADR-162/163; seed 31, 15 x 20, stopped after round 11): winner `r11-x04-process` 0.6433 vs the start's 0.6403 on training, 0.6341 vs 0.6332 on the locked winters and 0.6045 vs 0.6036 at Parker Ridge: level with Carver. No promotion check (each fold would restart from Carver, who saw every held-out winter). Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-29, owner's Mac): reduced 3-winter promotion check (5 rounds of 6) of the 10x10 facet-hours seed-3 winner: 3 wins, pooled 0.6085 vs plain SNOWPACK 0.5496 on 91 held-out cases (+0.059, smallest so far; 2022-2023 only +0.004): PASS, so all four seeds pass. First random-draw check (ADR-166, draw 4127: 2007-08, 2017-18, 2021-22) of the seed-2 winner: 3 wins, pooled 0.6309 vs 0.5803 on 110 cases (+0.051 vs +0.075 on the fixed winters; 2007-08 only +0.012): PASS. Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-29, owner's Mac): random-draw reduced promotion check (ADR-166, draw 5813: 2005-06, 2008-09, 2014-15) of the 10x10 facet-hours seed-1 winner: 3 wins, pooled 0.5998 vs plain SNOWPACK 0.5660 on 89 cases (+0.034, against +0.080 on the fixed 2020-23 winters; robustness 0.567 vs 0.615): PASS. Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-30, owner's Mac): random-draw reduced promotion check (ADR-166, draw 2690: 2007-08, 2010-11, 2012-13) of the 10x10 facet-hours seed-0 winner: 3 wins, pooled 0.6240 vs plain SNOWPACK 0.6062 on 116 held-out cases (+0.018, the smallest random-draw margin so far): PASS. Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-30, owner's Mac): 10x10 run from `process-facet-hours` with seed 4 (approved on the dashboard): winner `r10-m05-process`, training composite 0.6430 (seed 0 0.6418), locked winters 0.6050 (seeds 0 to 3: 0.6278, 0.6176, 0.6144, 0.6006). Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-30, owner's Mac): random-draw reduced promotion check (ADR-166, draw 7318: 2005-06, 2015-16, 2020-21) of the 10x10 facet-hours seed-4 winner: 3 wins, pooled 0.6513 vs plain SNOWPACK 0.5719 on 106 held-out cases (+0.079): PASS. Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.
- Lab results (2026-11-30, owner's Mac): random-draw reduced promotion check (ADR-166, draw 4480: 2008-09, 2013-14, 2022-23) of the 10x10 facet-hours seed-3 winner: 3 wins, pooled 0.6103 vs plain SNOWPACK 0.5983 on 101 held-out cases (+0.012, the smallest margin so far): PASS. Written up in `docs/lab/training.md`. No model behaviour, score, site or verification number change.

## Pit conversion audit — 2026-11-26 (ADR-162)
- SnowPro 2.1 hardness read as a 0-based index (0 = F); SnowPro Plus "TopDown" files reordered, their temperature and
  test depths converted; a SnowPro 3 file's time kept when only the file name gives the date. Tests added.
- Verification numbers not re-run: these change truth for 25 lab pits (hardness) and 58 pit times; scores move
  slightly when cases are next rebuilt.
- Lab (ADR-163, owner 2026-11-26): a bare 1990 SnowPro code "9" layer counts as a crust of unknown form (171 layers,
  112 lab pits). Tests added. Scores move when profiles are re-imported and cases re-scored; not re-run here.

## MIN reports beside the main model — 2026-11-26 (ADR-164)
- Ingest: MIN moved to a new feed for 2026-27 (the old one stopped receiving reports); the daily fetch reads it,
  parses the new trip-report format and adds Parker Ridge. The first run scans the whole live season.
- Lab check (owner: off the site, not for the morning meeting): `snowagent obs min-check` reads each nearby report
  into snowpack statements by fixed word rules (`obs.min_layers`) and says whether Carver Daniels' profile at the
  plot agrees; writes `data/lab/min_checks/<season>.json` and `.md`. The site lists each report once, otherwise as before.
- 6 new unit tests. No model behaviour or verification number changes.

## Pit files out of the public repository — 2026-11-27 (ADR-165)
- `profiles/` (original pit files, which print observer names) is no longer tracked; the code reads the same path.
  Its files live in a private store of tar archives in the project's private folder and on the owner's Mac.
- `snowagent obs pits-restore` fills `profiles/` from the store or the clone's git history; `snowagent obs pits-save`
  stores new pit files; `scripts/setup_env.sh --data` restores. The lab app, the Mac queue and every `snowagent`
  command keep the Mac's files after the update that removes them from git.
- 7 new unit tests (one fails if a pit file is tracked again). No model behaviour or verification number changes.

## Random held-out winters for promotion checks — 2026-11-27 (ADR-166)
- Lab: `snowagent lab check-loso --random-winters N [--draw-seed S]` holds out N winters drawn at random, a new
  draw each check; the locked test winters, anything later and winters the run's starting agents saw are never
  drawn. The draw is recorded in the check's plan and result and a resume repeats it.
- App: the Promotion check page draws at random by default (3 winters), shows the drawn winters before the estimate,
  and its results say how the winters were picked. The training report's next step asks for a random draw.
- 5 new unit tests and an updated app test. No model behaviour or verification number changes.

## Hard refrozen melt layers stay crusts — 2026-11-27 (ADR-167)
- `proc_sw_meltkeep: refreeze` (process family, fixed, off): a dry melt form below 0 degC that is pencil hard or
  harder by density becomes a melt-freeze crust whatever the crust gate says, so a refrozen melt layer can no longer
  facet into knife-hard facets in a thin pack. Composite vs the site's Carver: training -0.03, locked -0.38, Parker
  -0.07 (tie); a few more real crusts found, fewer K-hard facets.
- Site (owner, 2026-11-27): Carver Daniels runs with it on (genome `2ac9d1ec3b`, same name). Past seasons change
  when their main run is made again.

## Mac queue: real system temp folder and recovery without a restart — 2026-11-28 (ADR-168)
- The tick captures the real system temporary folder before it sets `TMPDIR` for jobs; the disk report and the
  `sp_*` sweep now look there instead of at the jobs' own folder twice.
- The disk report adds `/private/var/folders/*/*/{T,C,0}`, the biggest `~/Library` folders (Application
  Support/Claude included), the 20 biggest open files and snowagent/SNOWPACK/MeteoIO processes outside the current job.
- A fall of 5 GB or more between ticks with no job running stops orphaned snowagent/SNOWPACK process groups (SIGTERM;
  never the runner or a running job) and removes `sp_*` folders older than two hours from the system temp folder.
- 8 new unit tests. No model behaviour or verification number changes.

## Process switches + settling — 2026-11-29 (ADR-169)
- New opt-in agent family `process_settle`: process switches whose settling (compaction) settings evolve too
  (`col_viscosity_mult`, `col_destructive_mult`, `col_max_density_kg_m3`). The site Carver widens to it unchanged.
- `WIDER_FAMILIES` (process -> process_melt, process_settle); training preset "Process switches + settling".
- 4 new unit tests (`tests/unit/test_lab_settle.py`). No site or verification number changes.
- Result (3 seeds): snow 1.24x stiffer agreed; full score training +0.24, locked -0.19, Parker -0.03 vs Carver: not adopted.

## Parker Ridge ERA5 snowfall factor — 2026-11-30 (ADR-170)
- Lab: plots outside Banff take their precipitation factors from `config/new_sites.yaml` (before, always 1.0);
  that file is now part of the engine settings hash.
- Parker Ridge `era5_psum_factor` 1.0 -> 1.3, from the Big Bend gauge against ERA5 (2018-26), not from the pits.
- Verification (227 Parker cases, full score): site Carver 60.2 -> 61.3; snowpack-era5-fix 58.3 -> 58.7. Banff
  unchanged. 1 new unit test.

## Small pit surface hoar starts as facets — 2026-11-30 (ADR-171)
- `proc_sw_pitsh: facets` (process family, fixed, off) with `proc_pitsh_min_mm` (6 mm): surface hoar the observer
  drew in the start pit with grains under 6 mm starts as facets. Carver's surface hoar alarms were mostly this hoar,
  which the next pit seldom showed.
- Verification vs the site's Carver (per case): Banff training +0.81 (+0.43..+1.13), Parker +0.45, locked -0.04
  (tie); false weak-layer alarms at Banff 612 -> 532. No site change. 3 new unit tests.
- Random-winter check (draw 1171, 3 winters, reduced): with the switch 0.6434 vs without 0.6356 vs plain SNOWPACK
  0.5509 (both PASS). `check-loso` accepts a genome file again (measured against plain SNOWPACK).
- Site (owner, 2026-11-30): Carver Daniels runs with it on (genome `1cde34ca4b`, same name). Past seasons change
  when their main run is made again.

## Parker Ridge's own snowfall gene — 2026-11-30 (ADR-172)
- `snow_mult_park` (area gene: moves only on runs that train on Parker and name it in `--genes`). Parker no
  longer borrows Bow Summit's snowfall gene. Saved genomes keep their ids.
- Verification: Banff unchanged (945 cases); site Carver at Parker 61.38 -> 61.31 (Bow's 1.01 no longer applies).
  4 new unit tests.

## Lab results: Carver seed-31 promotion check, seed-5 training run — 2026-12-01 (ADR-161, ADR-148)
- Carver-pitfix seed-31 winner (`r11-x04-process`), reduced promotion check on 2020-21, 2021-22, 2022-23: PASS, pooled
  0.6413 vs plain SNOWPACK 0.5496 (+0.092, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Fifth seed of the 10x10 facet-hours run: winner `r09-x01-process`, training composite 0.6377. Its reduced check is queued.
- No model behaviour, site or data change; docs only.

## Lab results: 10x10 seed 6 and the seed-31 full-check re-queue — 2026-12-01 (ADR-161, ADR-148)
- Sixth seed of the 10x10 facet-hours run: winner `r09-x02-process`, training composite 0.6386 (fifth of seven seeds). Recorded in `docs/lab/training.md`.
- Carver-pitfix seed-31 full check failed at fold 2 when the Mac's checkout changed under the running job. Its winner genome validates on `main`, so no schema change; re-queued with the same settings.
- No model behaviour, site or data change; docs only.

## Lab results: seed-5 full promotion check PASS; seed-6 reduced check queued — 2026-12-02 (ADR-161, ADR-148)
- Seed-5 10x10 winner, full-strength check (10 rounds of 10, 3 fixed winters): PASS, pooled 0.6163 vs plain SNOWPACK
  0.5496 (+0.067, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Seed-6 winner (`r09-x02-process`) reduced check queued on the Mac (the same settings as seeds 0 to 5).
- No model behaviour, site or data change; docs only.

## Pits-hidden mode — 2026-11-30 (ADR-173)
- `--hide-pits` on `lab compete`, `lab train` and `lab check-loso`: every agent sees the cases without their visible
  pits (forecasts for terrain with no pit). Off by default; plans and keys unchanged.
- Verification (training winters, 877 Banff cases, site Carver): 64.6 with pits, 60.0 with pits hidden. 1 new unit
  test.
- Training (2026-12-01): best pits-hidden Carver (seed 72) +1.78 training, +1.07 locked, +1.22 Parker without pits;
  ties with pits. Random-winter check in pits-hidden mode PASS (0.5782 vs SNOWPACK 0.4412; +2.32 vs the starting
  Carver on held-out cases). Fixed: check-loso/resume keep the run's pits-hidden mode; pits-hidden predictions of
  every family cached apart. 2 more unit tests. No site change.
- Extra tests 2026-12-01: second random-winter check (draw 3030: 2009-10, 2018-19, 2021-22) PASS (0.6014 vs
  SNOWPACK 0.419; +0.14 vs the starting Carver). Parker Ridge pits hidden: s72 +1.33 vs Carver over 17 non-locked winters.

## Site main model: pits-hidden Carver — 2026-12-02 (ADR-174)
- `config/site_main_model.json` now holds the pits-hidden Carver (nopit-carver-s72, process_settle 8cd5c6f3b1),
  still named Carver Daniels; the previous genome is kept in `config/site_main_model_previous.json` for a one-file
  revert. Verification (pits hidden, vs the previous Carver): locked +1.07, Parker +1.33, random-winter checks +2.32
  and +0.14; with pits a tie. Tests follow the new genome.

## Learned hardness fix on the main model — 2026-12-02 (ADR-177)
- `snowagent.lab.agents.hardness_fix` and the switch `proc_sw_hardfix` (process families, fixed, off by default;
  genome ids unchanged): boosted trees fitted on training-winter pits replace each layer's hardness (nothing else).
  Fit with `scripts/fit_hardness_fix.py` into `config/hardness_fix.json` (locked winters never read).
- Site: Carver Daniels now has the fix on (genome dec4af5e83). Verification, fix on vs off, locked winters: with pits
  Banff +0.31, Parker +0.35; pits hidden Banff +0.58, Parker +0.48. Random-winter draw 4572: +0.21/+0.46 with pits,
  +0.83/+0.31 pits hidden. 7 new unit tests.

## Lab results: seed-6 random-winter check PASS; eighth seed run — 2026-12-03 (ADR-161, ADR-166, ADR-148)
- Seed-6 10x10 winner (`r09-x02-process`), random-winter check on three drawn winters (draw 9021, 1998-99, 2001-02, 2012-13): PASS, pooled 0.6343 vs SNOWPACK 0.5946 (+0.040, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Eighth seed of the 10x10 facet-hours run: summary winner `r10-x01-process`, training composite 0.6382, inside the 0.637 to 0.643 band of seeds 4 to 8. Its reduced random-winter check (draw 3519) is queued on the Mac.
- No model behaviour, site or data change; docs only.

## Lab results: seed-6 full promotion check PASS; seed-7 reduced check PASS; seed 8 and seed-6 random-winter check queued — 2026-12-03 (ADR-161, ADR-166, ADR-148)
- Seed-6 10x10 winner (`r09-x02-process`), full-strength check on the three fixed winters: PASS, pooled 0.6354 vs SNOWPACK 0.5496 (+0.086, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Seed-7 10x10 winner (`r10-x01-process`), reduced check on the same winters: PASS, pooled 0.6242 vs SNOWPACK 0.5496 (+0.075, 3 wins of 3).
- Queued on the Mac: the eighth seed of the 10x10 facet-hours run, and a reduced random-winter check of the seed-6 winner (draw seed 9021).
- No model behaviour, site or data change; docs only.

## Lab results: seed-4 full promotion check PASS; 10x10 seed 7; seed 7 check and seed 8 queued — 2026-12-02 (ADR-161, ADR-148)
- Seed-4 10x10 winner (`r10-m05-process`), full-strength check on the three fixed winters: PASS, pooled 0.6266 vs SNOWPACK 0.5496 (+0.077, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Seventh seed of the 10x10 facet-hours run: summary winner `r10-x01-process`, training composite 0.6373 (seventh of eight seeds). Its reduced check and an eighth seed are queued on the Mac.
- No model behaviour, site or data change; docs only.

## Site main model: Parker Ridge snowfall 1.3 — 2026-12-03 (ADR-178)
- `snow_mult_park` 1.0 -> 1.3 in `config/site_main_model.json` (Banff unchanged); hardness fix refitted on the new
  genome. Verification at Parker: random-winter draws +2.1 to +2.8 with pits and +4.8 to +7.8 pits hidden; locked
  +0.81 / +1.91. Three tests follow the new genome.

## Column model: facet settling rule, off by default — 2026-12-03 (ADR-179)
- Two fixed `col_settlement` genes (`col_facet_visc_mult`, `col_facet_visc_cold`) stiffen FC/DH elements; at their
  defaults nothing changes and genome ids stay the same.
- Grid of 24 on the main genome (hardness fix off), open winters: weather-only every stronger version loses (facets x2.5
  Banff -0.73, Parker -2.01); with pits it gains (x2.5 +0.55 Banff, +0.68 Parker). Random-winter draws 7311/2468/5903
  picked a near-neutral version, held-out mixed; no locked check. No site change.

## Column model: pit-snow settling and Parker sensor scale, off by default — 2026-12-03 (ADR-180, ADR-181)
- ADR-180: `col_pit_visc_mult`, `col_pit_destructive_mult`, `col_facet_visc_scope` (pit) act only on start-pit snow;
  weather-only runs unchanged (checked). Best (2.5 / 1.5 / 0.2, scope pit) vs main model with pits: open Banff +0.55,
  Parker +1.05; locked +0.27 / +1.29; Banff depth error -4.5 -> 0.0 cm. `max_genes` 72 -> 80.
- ADR-181: `sensor_scale_park` scales Big Bend's snow depth reading (0.76 of the plot's depth). 1.3: weather-only
  Parker Big Bend winters +7.2; locked +4.4 (2023-24 +6.5, 2024-25 -3.6, a winter with suspect gauge data).
- No site change.

## Data QC: runaway weighing gauge — 2026-12-03 (ADR-182)
- `load_station` flags gauge catch bad in 72 h windows of > 75 mm while the station's snow depth rises < 5 cm in
  sub-zero air. Flags Sunshine 26 Mar-8 Apr 2024 (337 mm) and Big Bend 16 Oct-2 Nov 2024 (~678 mm) only.
- Verification (main model, cases rebuilt): open winters unchanged; locked Banff +0.28 with pits / +0.25 weather only
  (2 forecasts); locked Parker -0.48 with pits / +1.34 weather only (2024-25 depth error +133 -> +1 cm).

## Site: pit-snow settling on the main model — 2026-12-03 (ADR-183)
- config/site_main_model.json switches on the ADR-180 pit-snow settings (facets 2.5 pit only, pit snow 1.5 stiffer,
  pit new-snow breakdown 0.2); genome de4f448f89. Hardness fix refitted on it.
- Verification (pits shown): open Banff +0.55, Parker +1.05; locked +0.33 / +1.28; weather-only unchanged.

## Lab: Parker sensor scale scope and sensor switch — 2026-12-04 (ADR-184)
- Fixed Parker genes `sensor_scale_scope` (all | nopit) and `sensor_use_park` (on | off), neutral by default.
- Verification (Parker, vs main model): scale 1.3 with scope nopit gives weather-only open +1.35 (Big Bend winters
  +7.2, depth error -26 -> 0 cm), locked +4.41; pits shown unchanged except 4 first-of-season cases. No site change.

## Site: Parker Big Bend sensor scale on the main model — 2026-12-04 (ADR-185)
- config/site_main_model.json sets `sensor_scale_park` 1.3 with `sensor_scale_scope` nopit; genome 0a7d51d8d3.
  Hardness fix refitted on it.
- Verification: Parker weather-only open +1.37, locked +4.34 (depth error -13.0 -> +2.4 cm locked); Parker pits
  shown +0.12 / -0.04; Banff within ±0.03.

## Lab results: seed-8 reduced promotion check PASS — 2026-12-04 (ADR-161, ADR-166, ADR-148)
- Seed-8 10x10 winner (`r10-x01-process`, training composite 0.6382), reduced check on the three fixed winters 2020-21 to 2022-23: PASS, pooled 0.6348 vs SNOWPACK 0.5496 (+0.085, 3 wins of 3). Recorded in `docs/lab/training.md`.
- No model, site, scoring or data change.

## Lab results: seed-10 full-strength PASS and reduced PASS — 2026-12-06 (ADR-161, ADR-148)
- Seed-10 10x10 winner (`r10-m03-process`, training composite 0.6406), full-strength check (10 rounds of 10) on the fixed winters 2020-21 to 2022-23: PASS, pooled 0.6347 vs SNOWPACK 0.5496 (+0.085, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Seed-10 winner, reduced check (5 rounds of 6) on the same winters: PASS, pooled 0.6288 vs SNOWPACK 0.5496 (+0.079, 3 wins of 3). Recorded in `docs/lab/training.md`.
- No model behaviour change; verification numbers unchanged. A seed 11 is not queued; the question is with the owner.

## Lab results: seed-5 reduced random-winter check (draw 8842) PASS — 2026-12-04 (ADR-161, ADR-166, ADR-148)
- Seed-5 10x10 winner, reduced random-winter check on draw 8842 (2001-02, 2009-10, 2013-14): PASS, pooled 0.6383 vs SNOWPACK 0.5847 (+0.054, 3 wins of 3). Recorded in `docs/lab/training.md`.
- No model, site, scoring or data change.

## Lab results: seed-7 reduced random-winter check (draw 6063) PASS — 2026-12-04 (ADR-161, ADR-166, ADR-148)
- Seed-7 10x10 winner (`r10-x01-process`, training composite 0.6373), reduced random-winter check on draw 6063 (2012-13, 2016-17, 2020-21): PASS, pooled 0.6307 vs SNOWPACK 0.5587 (+0.072, 3 wins of 3). Recorded in `docs/lab/training.md`.
- No model, site, scoring or data change.

## Lab results: seed-8 full-strength promotion check PASS — 2026-12-04 (ADR-161, ADR-148)
- Seed-8 10x10 winner (`r10-x01-process`, training composite 0.6382), full-strength check (10 rounds of 10) on the three fixed winters 2020-21 to 2022-23: PASS, pooled 0.6336 vs SNOWPACK 0.5496 (+0.084, 3 wins of 3). Recorded in `docs/lab/training.md`.
- No model, site, scoring or data change.

## Lab: weak-layer rules for the process column — 2026-12-05 (ADR-188)
- New fixed genes, off by default: `col_facet_persist` (facets the model made do not round back in dry snow), `col_slow_facet_frac` / `_mult` / `_where` (slow faceting under a moderate gradient). `max_genes` 80 -> 96.
- Verification: with both on (lower half), weather-only per case vs the main model: Banff +0.43 open, +0.40 locked; Parker +0.42 open, +0.06 locked; with pits within ±0.11. No site change.

## Lab results: seed-7 full-strength PASS, seed-9 training and reduced check — 2026-12-05 (ADR-161, ADR-148)
- Seed-7 10x10 winner (`r10-x01-process`, training composite 0.6373), full-strength check (10 rounds of 10) on the three fixed winters 2020-21 to 2022-23: PASS, pooled 0.6325 vs SNOWPACK 0.5496 (+0.083, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Seed 9 of the 10x10 facet-hours run: training composite 0.6313 (`r07-x01-process`), below seed 3 and the seed 4 to 8 band. Reduced promotion check of its winner: PASS, pooled 0.6291 vs SNOWPACK 0.5496 (+0.080, 3 wins of 3). Recorded in `docs/lab/training.md`.
- No model, site, scoring or data change.

## Site: research notes page — 2026-12-05 (ADR-189)
- New `web/research.html`: summary, how models are tested (cut-offs, locked winters, random-winter checks, blind test,
  known-answer test, pit-against-pit ceiling), progress graphs since October, score weights and where points are lost,
  the main model's genome (generated from `config/site_main_model.json`), changes tried, an instability placeholder,
  the blind test and limits. Linked from the main page, whose stale "about level with SNOWPACK" lines are updated.
- `scripts/build_research_genome.py` + `docs/lab/genome_labels.json` -> `web/research-genome.js`.
- No model, scoring or data-file change.

## Model: April rules on the site's main model — 2026-12-05 (ADR-190)
- New fixed genes (off by default, ids unchanged): `proc_boost_pack_tmax_c` (crust and wet-layer faceting boosts
  off in a warm snowpack) and `col_melt_merge_m` (thin melt layers reported as one melt zone).
- Site main model sets -5 degC and 4 cm; hardness fix refitted. Site genome vs today: open winters +0.19 to +0.27 in all four tests; locked weather-only +0.68 Banff, +0.79 Parker; locked with pits -0.10 Banff, -0.64 Parker.

## Lab + research page: layer instability study — 2026-12-05 (ADR-192)
- `lab/services/instability.py`: the Mayer et al. (2022) instability forest (published trees, numpy walk), its
  features, a grain table for models without grains, and Carver's read-out. Lab stability check v5 scores `punstable`.
- `scripts/instability/`: Avalanche Canada bulletin archive tools, the Rockies retrain and the bulletin checks.
- Research page: instability section filled in. No site profile or data file changes.
- Verification (open winters, blind by winter): pit breaks: SK38 55%, Rockies 56-57%, Swiss on Carver 33%, chance 33%.
  Size 2+ slab days: weather only 0.58, Swiss 0.60, Rockies 0.62.

## Site: facet rules on the main model — 2026-12-05 (ADR-191)
- The site's main model (Carver Daniels) switches on the ADR-188 rules (facets persist; slow faceting in the lower half) with the hardness fix refitted. Weather-only open winters: Banff +0.43, Parker +0.42 per forecast; with pits within ±0.1.

## Research page: bulletins' named weak layers; 2022-23 archive dropped — 2026-12-05 (ADR-193)
- `scripts/instability/named_layers.py`, `named_eval.py`: named layers from the bulletins, checked in Carver's daily columns.
- Research page: new named-layer table. Bulletin-day numbers corrected without the broken 2022-23 archive winter.
- Verification: named layer found by SK38 49%, Rockies 50%, depth alone 48%, Swiss 34%, chance 21%.

## Research page: weak layer tracker preview — 2026-12-05 (ADR-194)
- `snowagent.web.weak_layers` + `scripts/build_weak_layers.py`: the main model's weak layers named by burial date and followed day by day, with load, slab, status and problem-type hints.
- `web/weak-layers.html` / `weak-layers.js`, linked from the research page's instability section; snapshot data in `web/research-data/weak_layers/`.
- No model behaviour change; verification numbers unchanged.
- Check on 2012-13 to 2021-22 bulletins and pits (ADR-194): storm slab and wet hints useful; persistent hints and layer names not yet; the page says so.
- Held-out test (2012-17 pick, 2017-22 test): crusts now followed and named on their own; persistent and deep persistent hints removed (no rule held up).

## Lab results: seed-9 full-strength PASS and draw-1357 random-winter PASS — 2026-12-05 (ADR-161, ADR-166, ADR-148)
- Seed-9 10x10 winner (`r07-x01-process`, training composite 0.6313), full-strength check (10 rounds of 10) on the three fixed winters 2020-21 to 2022-23: PASS, pooled 0.6385 vs SNOWPACK 0.5496 (+0.089, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Seed-9 winner, reduced random-winter check on draw 1357 (2004-05, 2011-12, 2022-23): PASS, pooled 0.6576 vs SNOWPACK 0.6026 (+0.055, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Queued on the Mac: seed 10 of the 10x10 facet-hours run, and a random-winter check of the seed-9 winner with draw seed 2468. No site or model behaviour change; verification numbers unchanged.

## Lab: crusts break down into facets under a strong gradient — 2026-12-05 (ADR-195)
- New fixed process genes `proc_crust_facet_mult` (off by default) and `proc_crust_facet_where`: a crust that has
  spent long enough under a strong gradient becomes facets. No site change.
- Verification (combined main model, setting 5): open winters weather-only Banff +0.28, Parker +0.18, with pits
  +0.02/+0.06; locked weather-only +0.54 / +0.95, with pits +0.18 / +0.13. Banff false crusts 1,150 -> 434.

## Site: crust breakdown on the main model — 2026-12-05 (ADR-196)
- The site's main model (Carver Daniels) switches on the ADR-195 rule at setting 5, hardness fix refitted. Weather-only open winters: Banff +0.28, Parker +0.18 per forecast; with pits +0.03 / +0.06. Research page genome data rebuilt.

## Research page: regional snowpack map, not yet checked — 2026-12-06 (ADR-197)
- New page web/region.html: 384 sample spots across Banff, Yoho and Kootenay on a shaded-relief map, coloured by a
  season number (15 March depth, deepest snow, crusts, facet share, melt-out), filters by zone, height, aspect and
  steepness, an aspect-height rose and a zone table; a click shows the spot's terrain, its winter (daily depth, usual
  range, profiles to scale, other model settings) and its profiles. Data from `scripts/build_region_map.py`.
- No model change; verification numbers unchanged. Labelled not yet checked.

## Research page: named places on the regional map — 2026-12-06 (ADR-198)
- 150 named slopes: start zones at 17 Parks Canada highway closure areas and four slopes at each of 29 rated ski
  trips in Banff, Yoho and Kootenay, from public data; highways drawn on the map; a named-places table and a layer
  switch. Model runs at the named spots come from the region work. No model change.

## Research page: model runs at the named places — 2026-12-06 (ADR-198)
- The region work's combined-setting runs at the 150 named slopes (runs 013128d, columns b88ea4e) fill the named
  layer; melt-out by aspect flagged as not reliable yet. No model change.

## Lab results: seed-9 draw-2468 random-winter PASS; seed 10 of the 10x10 run finished — 2026-12-06 (ADR-161, ADR-166, ADR-148)
- Seed-9 10x10 winner (`r07-x01-process`), reduced random-winter check on draw 2468 (2003-04, 2011-12, 2022-23): PASS, pooled 0.6551 vs SNOWPACK 0.5999 (+0.055, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Seed 10 of the 10x10 facet-hours run finished on the Mac: winner `r10-m03-process`, training composite 0.6406 (seed-9 winner 0.6313). A training result, not a promotion test; no check has run yet.
- Queued on the Mac: reduced and full-strength promotion checks of the seed-10 winner. No site or model behaviour change; verification numbers unchanged.

## Lab: weather-only thin-layer and faceted-base rules — 2026-12-06 (ADR-199)
- New fixed genes on the process column (off by default, weather-only runs): `col_thin_merge_m` (+ `_keep`, `_scope`,
  `_frac`) draws thin layers into a neighbour; `col_base_merge_frac` draws touching facet/depth hoar layers in the
  lowest share of the pack as one layer.
- Verification (weather-only, open winters): base 15% Banff +0.42, Parker +0.37; locked once Banff +0.28, Parker +1.86.

## Site: faceted base as one layer on the main model — 2026-12-06 (ADR-200)
- The site's main model (Carver Daniels) sets `col_base_merge_frac` 0.15, hardness fix refitted. Weather-only open
  winters: Banff +0.45, Parker +0.35 per forecast; with pits +0.04 / -0.02. Research page genome data rebuilt.

## Region terrain layers for extending Carver — 2026-12-05
- `scripts/region_terrain/`: elevation, slope, aspect, position, wind shelter, horizon, sky view, winter/spring sun and
  ground cover for Banff, Yoho, Kootenay and Parker Ridge (30 m / 90 m). Exploratory; no model or site change.
- Verification: plot sun hours match the 2026-11-18 study within 0.5 h; 4% of the region is like the four plots.

## Regional spots this winter, daily (ADR-201, ADR-202) — 2026-12-06
- `snowagent.ops.region_live`: GFS at the 150 named regional spots in the daily fetch (interim only), and a daily
  main-model run per spot for the live season with a 72 h forecast and P(unstable) per layer, written to
  web/research-data/region/live/ (git-ignored). Settings in config/region_live.yaml; spots' forest share and station
  heights filled in config/region_named_columns.json. Not yet checked.
- Column model gene `col_albedo_refresh_mm` (default 0, unchanged behaviour); the region runs use 5 mm.
- Exploratory region scripts (scripts/region_terrain/): melt-out against Sentinel-2 at 384 spots, field-pit checks of
  the combined rule, punstable in region profiles (`--pu`), variant `combined_v2`.

## Research page: instability and heat map on the regional map — 2026-12-06 (ADR-203)
- Page and build ready for punstable per layer from the region runs (colour by instability with a week slider,
  instability bars beside profiles) and a heat map toggle for any colour-by choice. The instability view appears
  once the runs carry instability. No model change; not yet checked.
- "This winter" on the regional map: today's modelled snowpack and the forecast at the named places and snow stations,
  from the daily run's live files when present, with the station model-against-sensor table. Not yet checked.
- Regional map default is now the melt-fix setting (combined_v2, ADR-202) with instability; plain combined kept to
  compare. Melt-out on steep slopes about 10 days earlier; sunny-shady gap 11 -> 14 days. Not yet checked.

## Regional spots: RDPS weather — 2026-12-06 (ADR-205)
- The daily run at the named regional spots takes ECCC RDPS (10 km) for the season so far and the forecast; GFS
  fills the days before the oldest RDPS run kept on the Datamart and any missing day. Interim RDPS snowfall factor
  from RDPS vs GFS (no observations). Not yet checked.

## Regional map: persistent-slab signal, experimental — 2026-12-06 (ADR-206)
- New colour-by on the regional map for treeline and alpine spots: a persistent-slab signal from buried weak layers,
  the slab above them and buried dry spells. Follows past bulletins' persistent-slab days better than the instability
  number (0.64 vs 0.52 held out by winter) but not confirmed by high field pits (0.52); labelled experimental.

## Research page: skier index beside the instability graph — 2026-12-07
- New part of the research page's Instability section: the skier index and the instability graph (Swiss number)
  compared on the same layers at 376 open-winter pits (6 December check): the skier index finds the layer that broke
  58% of the time, the graph 30%, depth alone 54%, a random pick 33%; locked winters once 40/16/32/31. Chart by plot,
  table and a plain-words guide. Page only: no model, data or weather explorer change.

## Regional map: checked once on the locked winters — 2026-12-07 (ADR-208)
- One check of the regional set-up on 2023-24..2025-26 (field pits, snow stations, satellite melt-out): it beat the
  simpler set-ups on depth, facets and melt-out; the map label is now "Checked once on held-back winters".
  Instability and the persistent-slab signal did not hold up and stay experimental.

## Regional snowfall at wetter spots (2026-12-07): ghcn_check.py, precip_clim.py, region_rules.py, rule_pits.py, rule_stations.py, parker_pits.py
ADR-209. GHCN-Daily snow depth at 10 sites in the region (data/raw/ghcn_region), CaSR/ERA5 winter-precipitation
climatology (precip_clim.npz), candidate rules in one place (region_rules.setup). New variant `combined_v3` (station
boost x CaSR wetness, 1-1.5, + height above station) is the map default and the daily spot runs' rule (`wetness`
in config/region_named_columns.json). Away-pit depth error 25.6 -> 20.4 cm on training winters held out by winter.

## Seed-10 winner's random-winter checks (2026-12-07): draws 5731 and 8610
Reduced random-winter checks (ADR-166) of the seed-10 10x10 winner: draw 5731 PASS, pooled 0.6524 vs SNOWPACK 0.6148
(+0.038, 3 wins of 3); draw 8610 PASS, pooled 0.6533 vs 0.5608 (+0.093, 3 wins of 3). Recorded in `docs/lab/training.md`.

## Regional valley floors (2026-12-07): region_rules.valley_cut, variant combined_v4
ADR-210. 0.20 boost off per 100 m below 1800 m within 40 km of a station; GHCN valley-floor depth held out by site
34.9 -> 13.4 cm; pits unchanged; S2 melt-out at 46 changed columns 13.7 -> 12.2 days. `REGION_VALLEY_ONLY=1` runs
only the columns it changes.

## Random-winter checks of the seed-10 and seed-6 winners (2026-12-07): draws 4417 and 2903
Reduced random-winter checks (ADR-166): seed-10 winner draw 4417 PASS, pooled 0.6395 vs SNOWPACK 0.5626 (+0.077, 3 wins of 3); seed-6 winner draw 2903 PASS, pooled 0.6490 vs 0.5992 (+0.050, 3 wins of 3). Recorded in `docs/lab/training.md`.

## 2026-12-08 — Seed 11 and random-winter checks (docs only)
Lab docs: seed-11 10x10 training run (winner `r05-x02-process`, training composite 0.6343) and its reduced fixed-winter check (PASS, +0.081); random-winter draws 6548 (seed 2, PASS, +0.035) and 9317 (seed 1, PASS, +0.036). Full-strength check and draw 2736 for seed 11 queued on the Mac. Recorded in `docs/lab/training.md`. No model, score or site change.

## Random-winter checks of the seed-7 and seed-8 winners (2026-12-07): draws 3307 and 6218
Reduced random-winter checks (ADR-166): seed-7 winner draw 3307 PASS, pooled 0.6422 vs SNOWPACK 0.5835 (+0.059, 3 wins of 3); seed-8 winner draw 6218 PASS, pooled 0.6245 vs 0.5787 (+0.046, 3 wins of 3). Recorded in `docs/lab/training.md`.

## Random-winter checks of the seed-4 and seed-5 winners (2026-12-08): draws 5150 and 7703
Reduced random-winter checks (ADR-166): seed-4 winner draw 5150 PASS, pooled 0.6381 vs SNOWPACK 0.5944 (+0.044, 3 wins of 3); seed-5 winner draw 7703 PASS, pooled 0.6525 vs 0.6077 (+0.045, 3 wins of 3). Recorded in `docs/lab/training.md`.

## Site top menu (2026-12-08)
Every page of the snowpack site (profiles, research notes, regional map, weak layer tracker) now opens with the same
top menu linking all four, with the current page underlined. On phones the links sit under the site name and wrap
onto a second line if needed. No data or model change.

## All-rules seeds 91 to 93 and reduced checks of seeds 91 and 92 (2026-12-09)
Lab docs: three all-rules 10x10 runs (winners 0.6407 to 0.6429, training composite) and reduced promotion checks of seeds 91 and 92 (both PASS, pooled +0.226 against SNOWPACK on 50 held-out cases). Recorded in `docs/lab/training.md`, with the case-set caveat noted there. No model, score or site change.

## Reduced check of the seed-94 wide-start winner PASS (2026-12-10)
Lab docs: reduced promotion check of the seed-94 winner PASS (pooled +0.226 against SNOWPACK on 50 held-out cases, 3 wins of 3). Recorded in `docs/lab/training.md`. No model, score or site change.

## All-rules seed 94 (wide starts) and reduced check of seed 93 (2026-12-09)
Lab docs: seed 94 from wider starts gave winner `r08-x01-process_settle` (training composite 0.6402, below the seed 91 to 93 winners); reduced promotion check of the seed-93 winner PASS (pooled +0.217 against SNOWPACK on 50 held-out cases, 3 wins of 3). Seeds 95 and 96 queued on the Mac under new ids. Recorded in `docs/lab/training.md`. No model, score or site change.

## Main model learns the fragments rule and the facet split (2026-12-09)
ADR-217: the site's main snowpack (still named Carver Daniels) now turns new-snow fragments into facets a little
sooner (young facets less sure as weak layers) and draws long facet runs as layers of at most 20 cm, learned in a
cloud retrain with the other settings; hardness fix refitted. Open winters vs the previous main model: Banff +0.07
weather-only / +0.08 from a pit, Parker +1.11 / +1.67; locked winters +0.39 / +0.64 Banff, +0.79 / 0.00 Parker;
reduced random-winter check PASS. Lab genes ADR-214 (facet split) and ADR-216 (fragments), off by default.

## Blind test keeps each entry's frozen hardness fix (2026-12-09)
ADR-218: the blind test scores an entry frozen with the hardness fix using the fit saved at its freeze
(`config/blind_test_hardfix/`), not the current refit. First 2026-27 pit (Bow Summit, 2026-12-09): frozen main model 62.8 (63.5 under the current fit), standard SNOWPACK 61.3. No model behaviour change.

## Regional map: "runs short after storms" note; snowfall fixes tried, none adopted (2026-12-10)
Region page and this winter's spot label now say the spots run short of snow after storms (6-23 cm below the
station sensors on 9 December). Lab-only scripts `scripts/region_terrain/anchor_test.py` and `storm_anchor_test.py`
tried tying snowfall to the station sensors (whole-winter and storm-by-storm) on training winters, and a steeper
height term: none beat the current rule away from the stations. Refitting this winter's RDPS snowfall cut to the
station sensors changes it only by 0.85-1.2 and doesn't help the 8-9 December storm (5-9 Dec error 8.9 vs 8.1 cm
when fitted to 4 Dec), so the cut stays. `carver_at_point.run_point` gains optional `psum_scale`, `hs_obs` and
`trace`. No model behaviour change.

## Regional spots: lighter new snow in cold storms (2026-12-10)
ADR-220: this winter's daily regional spots make new snow with the Hedstrom and Pomeroy (1998) density (temperature
only). Training winters: station depth 14.7 -> 13.9 cm, away pits depth -0.4 cm and grain +1.1 points, plots
depth -0.9 cm and grain -0.4 points. Main model, blind test and past-winter map unchanged.

## Regional spots: storm snowfall from HRDPS 2.5 km (2026-12-10)
ADR-221: this winter's daily regional spots take their day-1 weather from HRDPS where it has the hour, then RDPS, then
GFS (new fetch step `region:hrdps`). Station check spots: depth error on 5-9 Dec 4.5 cm with the factor fitted to 4 Dec,
against 7.1 cm with RDPS as configured. The main model, site plots and blind test are unchanged.

## 2026-12-11 — lab results (docs only)
- Recorded the reduced promotion checks of the wide-start all-rules seeds 95 (PASS, +0.226) and 96 (PASS, +0.224) in `docs/lab/training.md`. Both checks mostly re-measure the starting genome; no winner beat the start. No model, score or site change.

## Main model 3-day forecasts on the site (2026-12-11)
ADR-222: the daily build runs the main model's own 72 h forecasts at every plot in the live season (HRDPS 2.5 km for
48 h, then GFS), written to `<season>_main_forecasts.json` and shown under Weather input as "main model forecast" with
three leads. Test on 207 issues this winter: day-1 storm snow 91 of 184 cm with HRDPS vs 64 with GFS (storm error
5.7 -> 4.6 cm); days 2-3 level. New lab script `scripts/main_forecast_test.py`. First build about 4 min for the four
plots, then about 1 min (unchanged issues reused).

## Random-winter checks of all-rules seeds 91 and 92 (2026-12-11)
ADR-166 draws: the seed-91 winner PASSes (+0.242 on 63 held-out cases, 3 wins of 3) and the seed-92 winner PASSes (+0.139 on 46, 3 wins of 3). Both are reduced checks (5 rounds of 6). In two of seed 92's three folds the winner is the start genome, so that margin mostly re-measures the start. Docs only: no model, score, site or config change.

## Lab results: random-winter checks of the all-rules seeds 91 and 93 PASS — 2026-12-11 (ADR-161, ADR-166, ADR-148)
- Seed-91 all-rules winner, random-winter check, draw 6741 (1999-2000, 2021-2022, 2022-2023): PASS, pooled 0.6368 vs SNOWPACK 0.4282 (+0.209, 3 wins of 3). Recorded in `docs/lab/training.md`.
- Seed-93 all-rules winner, random-winter check, draw 7414 (1998-1999, 2019-2020, 2022-2023): PASS, pooled 0.6509 vs SNOWPACK 0.4519 (+0.199, 3 wins of 3).
- Both are the reduced procedure (5 rounds of 6). Queued on the Mac: full-strength promotion checks of both winners (10 rounds, population 12, same three fixed winters).
- Docs only: no model, score, site or config change.

## Daily check of the main model's 3-day forecasts (2026-12-12)
ADR-223: `update build` keeps each main-model forecast as first seen in `archive/main_forecast_check/` and scores
it against the plot sensors once its hours pass (depth change vs "no change", snow days, temperature); report in
`archive/main_forecast_check/<season>/report.md`, one line in the daily report. This winter's backlog (348 forecasts,
recomputed): day 1 depth error 1.7 cm vs 2.0 for "no change", snow days 115 of 233 cm forecast, temperature 2.6 deg C
off (too cold). No model, site or score change.

## Early-season focus option for training (2026-12-12)
ADR-224: `snowagent lab train --early-focus W` makes pits dug in November and December weigh 1 + W when survivors
are chosen (off by default; scores, reports and locked winters unchanged). For the owner-approved retrain of the main
model aimed at the base-of-pack miss in this winter's first pits. Start genome `config/lab_starts/site-main-ce78241e6f.json`.
No model, score, site or config change.

## Lab results: seed-91 full-strength check PASS, seed-111 early-season retrain finished — 2026-12-12
- Seed-91 all-rules winner, full-strength promotion check (10 rounds, population 12, three fixed winters): PASS, pooled 0.6521 vs SNOWPACK 0.4334 (+0.2187), 3 wins of 3. Recorded in `docs/lab/training.md`.
- Seed-111 early-season retrain finished: winner `r07-m05-process_settle`, training composite 0.6434, not yet promotion-checked.
- Docs only: no model, score, site or config change.

## Research page: 13 December status, first blind pits, path to 70 — 2026-12-13
- `web/research.html`: summary tiles updated (lead about +9, main model about 64.5 on locked winters from a pit, 2 blind pits), a status note, the first two 2026-27 blind-test pits (frozen model 62.8 / 58.0, standard SNOWPACK 61.3 / 68.4), and a "path to 70" section in Limits.
- `web/research.js`: 9 Dec milestone (estimate: the 8 Dec model's measured locked score plus the 9 Dec change's locked gain); changes table brought up to 13 Dec; progress chart range extended.
- Page text only: no model, score, config or data change.

## Lab results: seed-93 full-strength check PASS, seed-111 reduced check PASS (start-genome caveat) — 2026-12-13 (ADR-148, ADR-166)
- Seed-93 all-rules winner, full-strength promotion check (10 rounds, population 12, three fixed winters): PASS, pooled 0.6534 vs SNOWPACK 0.4334 (+0.2200), 3 wins of 3. Recorded in `docs/lab/training.md`.
- Seed-111 early-season retrain winner, reduced check (5 rounds of 6): PASS, pooled 0.6589 vs SNOWPACK 0.4334 (+0.2255), 3 wins of 3. The fold winner is the start genome `basemerge-main` in all three folds, so the margin does not validate the seed-111 winner itself. Recorded in `docs/lab/training.md`.
- Seeds 112 and 113 early-season winners queued on the Mac for the reduced check.
- Docs only: no model, score, site or config change.

## Lab results: seed-112 and seed-113 early-season reduced checks PASS (start-genome caveat) — 2026-12-13 (ADR-148, ADR-166)
- Seed-112 early-season winner, reduced check (5 rounds of 6): PASS, pooled 0.6589 vs SNOWPACK 0.4334 (+0.2255), 3 wins of 3. Fold winner is the start genome `basemerge-main` in all three folds. Recorded in `docs/lab/training.md`.
- Seed-113 early-season winner, reduced check (5 rounds of 6): PASS, pooled 0.6524 vs SNOWPACK 0.4334 (+0.2190), 3 wins of 3. Fold winner is `start-m05-process_settle`, a start-genome mutant, in all three folds. Recorded in `docs/lab/training.md`.
- Random-winter reduced draws queued for the seed-113 winner (draw 8801) and the seed-112 winner (draw 9103).
- Docs only: no model, score, site or config change.

## Lab results: seed-113 early-season random-winter check PASS (start-genome caveat) — 2026-12-14 (ADR-148, ADR-166)
- Seed-113 early-season winner, random-winter check (draw 8801, 3 winters, 5 rounds of 6): PASS, pooled 0.6505 vs SNOWPACK 0.5019 (+0.1486), 3 wins of 3. Fold winner is the start-genome mutant `start-m05-process_settle` in all three folds. Recorded in `docs/lab/training.md`.
- Seed-111 random-winter check (draw 9409) is the last early-season draw, running on the Mac.
- Docs only: no model, score, site or config change.

## Lab results: seed-111 early-season full-strength check PASS — 2026-12-15 (ADR-148, ADR-166)
- Seed-111 early-season winner, full-strength check (10 rounds of 12, same three fixed winters): PASS, pooled 0.6497 vs SNOWPACK 0.4334 (+0.2163), 3 wins of 3, 0 losses. Recorded in `docs/lab/training.md`.
- Seed-113 full check queued on the Mac under the same settings.
- Docs only: no model, score, site or config change.

## Lab results: seed-111 and seed-1 random-winter checks PASS; seed-111 and seed-112 full checks queued — 2026-12-14 (ADR-148, ADR-166)
- Seed-111 early-season winner, random-winter check (draw 9409, 3 winters, 5 rounds of 6): PASS, pooled 0.6814 vs SNOWPACK 0.446 (+0.2354), 3 wins of 3. Fold winner is the start genome `basemerge-main` in all three folds. Recorded in `docs/lab/training.md`.
- Seed-1 10x10 facet-hours winner, second random-winter check (draw 9317, 3 winters, 5 rounds of 6): PASS, pooled 0.612 vs SNOWPACK 0.5765 (+0.0355) on 91 held-out cases, 3 wins of 3. Fold winner is the run's own `r04-x01-process` in all three folds.
- Full-strength checks of the seed-111 and seed-112 early-season winners queued on the Mac.
- Docs only: no model, score, site or config change.

## Lab results: seed-112 early-season random-winter check PASS (start-genome caveat) — 2026-12-14 (ADR-148, ADR-166)
- Seed-112 early-season winner, random-winter check (draw 9103, 3 winters, 5 rounds of 6): PASS, pooled 0.6544 vs SNOWPACK 0.4684 (+0.1860), 3 wins of 3. Fold winner is the start genome `basemerge-main` in all three folds. Recorded in `docs/lab/training.md`.
- Seed-111 random-winter check (draw 9409) queued on the Mac under the approved early-season line.
- Docs only: no model, score, site or config change.

## 2026-12-13 — outside-audit fixes (ADR-227)
- Observer-name filter no longer keeps a name that sits next to a unit word; Netlify ids out of the public docs.
- CI runs the lab tests (installs `.[dev,lab]`), lists skips, and parses the site scripts.
- `lab check-loso --main-model` scores today's main model as a second bar; the locked-winter auto-stop is off by
  default. No model behaviour changed, so verification numbers are unchanged.

## 2026-12-21 — experiment log and test card (ADR-270)
- About thirty decisions written only on unmerged lab branches are now in `docs/decisions.md`. Six clashing numbers
  are renumbered as ADR-264 to ADR-269, and ADR-231 is written from its report.
- `docs/lab/experiments.md`: one row per model experiment since 1 Dec, with the result and whether it was adopted.
- `docs/lab/test_card.md`: question, winters, draws and pass mark, written before scoring.
- Docs only: no model, score, site or config change.

## 2026-12-21 — Antigravity code-audit fixes (ADR-271)
- Locked test winters are named only after the blind winter is dropped, in every check tool, and the sensitivity
  screen no longer touches the blind winter. This was latent: it would have mattered once this winter's cases joined
  the main lab.
- Blind test: frozen entries are cached under their frozen hardness-fix file's hash.
- Leak checks: pandas-3-safe string scan, orphan layer keys, forecast hours with no availability time.
- Forecast and regional run records hash all their inputs; the deep slab single-plot percentage is labelled as
  in-sample; the spring blind pass mark is written down.
- No model behaviour changed, so verification numbers are unchanged.

## Lab results: seed-124 early-season retrain — 2026-12-26 (ADR-148, ADR-166)
- Seed-124 early-season retrain (same family and start as seeds 120 to 123): winner `r08-m05-process_settle`, training composite 0.6448 (in sample, 468 cases). Recorded in `docs/lab/training.md`.
- Its clean reduced check waits for a free place on the Mac. The full-strength clean checks of seeds 122 and 123 are queued but have not started (the Mac has 48.2 GB free and needs 50 GB).
- Docs only: no model, score, site or config change.
