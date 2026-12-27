# The danger rating two days ahead: one test on the 2026-27 ratings (rules fixed 2026-12-27)
_Research only. Not a danger rating and not an avalanche forecast._

Owner's yes, 27 December 2026 20:03 UTC: "Yes, lock it for July". ADR-990.

**What is fixed.** The small model WL: about 40 numbers that describe the winter's weather so far, the last rating, and a two-day American (GFS) forecast. Learned once on winters 2012-13 to 2021-22 (`scripts/hazard_two_day/two_day.py`,
`config/hazard_two_day_2026-12-27.json`, training table by its fingerprint in that file, kept in the project folder). Alarm lines and forecast scaling are fixed in the same file. No 2026-27 rating was read to make it. No later change.

**Question.** Known at 11 am today, does it give the public rating for the day after tomorrow better than the simple rule LS (last rating + new snow over 1, 3 and 7 days, same forecast)?

**How to score, once, in July 2027.** Not before the bulletins end (30 April 2027) and final ERA5 for September to April is in.
1. Install the package versions in the json. `two_day.py check` must give the locked chances.
2. Save the 2026-27 Banff, Yoho and Kootenay bulletins in the archive format (`scripts/instability_measure/fetch_bulletins.py`, whose guard against 2026-27 is lifted only then). The July slab and wind slab tests use the same file.
   If the layout changed, only the reading of dates and fields may be adapted, checked on dates and counts, never on scores.
3. Fetch the GFS runs of 00 UTC, 31 October 2026 to 30 April 2027, leads 0 to 72 h, at simpson_lower, bow_summit and sunshine_village_ab_env (`snowagent ingest gfs`; the repository holds them only to 23 November).
4. `two_day.py score TABLE JSON BULLETINS ERA5_DIR GFS_DIR 2026 result.json`.
A rerun counts only for a proven fault, and both results are reported. Under 90 days: no verdict.

**Marks (alpine and treeline together).**
- **Holds:** at least 5% less error than LS (ranked probability score), 90% range above zero (whole weeks redrawn 2,000 times), **and** at least 3 points more of the rises caught at the locked alarm lines.
- **Fails:** no less error than LS, or fewer rises caught.
- **Unclear:** anything between.

**What one winter can tell.** By these marks the ten past winters, each hidden from the model, gave 7 holds, 2 unclear, 1 fail. Nine of them used imitation forecasts (measured weather plus errors GFS really made), and those winters are where the idea was found,
so the true chance is lower. On 2022-26, with real forecasts and already scored in an earlier form, the gain was 11% and 8 points.

**Shown beside, deciding nothing.** Below treeline; the plain last rating; exact ratings; and above all **the bulletin's own two-day outlook**, which in 2012-22 was exactly right 68% of the time (this model 64%), caught 50% of rises (57%) and had 71% of its alarms
right (56%). A "holds" means better than a simple rule, not better than the forecasters.

**After it.** Whatever the result, nothing goes on the site without the owner's yes.
