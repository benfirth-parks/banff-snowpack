# Instability measure: one test on the 2026-27 bulletins (rules fixed 2026-12-25)
_Decision support research only, not an avalanche forecast._

**What is fixed.** Two regressions per part (persistent, deep) and answer key: plain weather, and plain weather plus our buried-layer
number learned from Swiss pits (ADR-881). Fitted once on winters 2012-13 to 2021-22. Numbers: `config/instability_measure_2026-12-25.json`
(sha256 starts a6e6222d36293c2d). No 2026-27 bulletin or snow column was read to make it. No later change to numbers, signs or word lists.

**Question.** Does the snowpack number add anything to weather on days nobody has looked at?

**How to score, once.** After the bulletins end (30 April 2027) and ERA5 for September to April is in `data/interim/era5`. Use the code of the
branch commit that adds this file, not a later site model, since a changed snow model gives different columns.
1. Save the 2026-27 Banff, Yoho and Kootenay bulletins in the archive format of the earlier winters; `labels.py ARCHIVE labels.csv`.
2. `columns.py cols --years 2026-2026 --repeat 0`, then `features.py cols f.npz --repeat 0`.
3. `spring.py score f.npz labels.csv config/instability_measure_2026-12-25.json`.
A rerun counts only for a proven fault, and both results are reported.

**Score.** Chance that a "yes" day ranks above a "no" day within the winter, averaged over key A (listed at "possible to likely" or higher)
and key B (seen in the next bulletin). Range: whole weeks redrawn 2,000 times. A key with no yes days drops out.

**Pass marks, for each part on its own.**
- **Holds:** weather plus ours beats weather by 0.02 or more, and the 90% range of the gain is above zero.
- **Fails:** no gain, or worse. The part is then closed in this form.
- **Unclear:** anything between. It stays an experiment and waits for the next winter.
Only a part that holds can be shown without the word "experiment", and then only with the owner's yes.

**How much one winter can tell.** Each past winter was hidden and judged by these rules. Persistent: gain of 0.02 or more in 7 of 10,
"holds" in 2, "fails" in 2. Deep: 6 of 10, "holds" in 3, "fails" in 3. So the likeliest answer is "unclear", even if the gain is real.

**Also reported, deciding nothing.** Our number alone, the skier index, the Swiss number, the round-one storm part, deep slab size, and
the 48 held-back spots.

## Dated notes (nothing above is changed)
- 2026-12-26: the owner asked for a site tab that shows these numbers from forecast weather, labelled unproven (ADR-883). The test stays as written,
  on ERA5 and the frozen code. If the bulletin writers read the tab, the bulletins could lean toward it; say so beside the result, with the date the tab went live.
- 2026-12-26: the tab went live at 14:05 UTC. Bulletins issued before then were written without it.
- 2026-12-27: the same locked numbers were scored once on 2023-24 to 2025-26 (ADR-930): persistent holds, deep fails. This test is unchanged.
- 2026-12-27: persistent was also scored once on 2022-23 (ADR-930): gain +0.040, unclear. The site tab now lists these results. This test is unchanged.
- 2026-12-27: persistent was scored once on eight Jasper winters (ADR-941): it fails, -0.010. This test, on Banff's bulletins, is unchanged.
