# Wind slab number: one test on the 2026-27 bulletins (rules fixed 2026-12-27)
_Decision support research only, not an avalanche forecast._

Separate from the persistent and deep test (`instability_spring_2027.md`): its own numbers, its own result. Neither changes the other.

**What is fixed.** Two regressions per answer key: plain weather, and plain weather plus five numbers about blown snow, all from ERA5: strongest wind in 24 h, drift in
24 h and 72 h (squared wind above 3 m/s), snow moved in 24 h, and snow moved lately. Moved snow comes from a store of loose snow, filled by snowfall, emptied by drift below 0 C,
fading over 3 days (moved snow over 1.5). Fitted once on winters 2012-13 to 2021-22. Numbers: `config/instability_wind_slab_2026-12-27.json` (sha256 starts a2a6ee8b6c4a9acb).
Code: `scripts/instability_measure/wind_slab.py`. No 2023-26 or 2026-27 bulletin was read to make it. No later change to numbers, inputs or word lists.

**Why it needs untouched days.** In past winters it gained 0.019 over plain weather, but it was the control in the ridge wind test and was picked after scoring.

**How to score, once.** Use the same `labels.csv` and `f.npz` as steps 1 and 2 of `instability_spring_2027.md`, then
`wind_slab.py score f.npz labels.csv config/instability_wind_slab_2026-12-27.json`. A rerun counts only for a proven fault, and both results are reported.

**Score.** Chance that a "yes" day for wind slab ranks above a "no" day within the winter, averaged over key A (listed at "possible to likely" or higher) and key B (seen in the
next bulletin). Range: whole weeks redrawn 2,000 times. A key with no yes days drops out.

**Pass marks.**
- **Holds:** the gain over plain weather is 0.02 or more, and its 90% range is above zero.
- **Fails:** no gain, or worse. The number is then closed in this form.
- **Unclear:** anything between. It stays an experiment and waits for the next winter.
A result here says nothing about the whole storm part, which these numbers did not improve. Nothing goes on the site without the owner's yes.

**How much one winter can tell.** Each past winter was hidden and judged by these rules: gain of 0.02 or more in 5 of 10, "holds" in 2, "fails" in 3. "Unclear" is the likeliest answer.

**Only if the owner agrees to an earlier look at 2023-24 to 2025-26.** Same marks on the mean gain of the three winters, weeks redrawn inside each winter, scored once. Three past winters hidden
together gave "holds" in 25 of 120 sets, "fails" in 3, "unclear" in 92. The July test would still run, unchanged.
