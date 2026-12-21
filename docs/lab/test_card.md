# Test card: fill in before scoring (ADR-270)

Copy this into the experiment's report folder as `test-card.md` and fill it in **before** any score is computed.
Don't edit it afterwards. If something has to change, add a dated line under "Changes after start" and say why.
When the experiment ends, add a row to `docs/lab/experiments.md`, win or lose.

```
Experiment:            <short name>            Date written (UTC): <yyyy-mm-dd hh:mm>
Question:              <one sentence: what should get better, and why we think so>
Change:                <genes / switches / rule, with values tried; main model genome id it starts from>
Control:               <today's main model, genome id; plus any baseline, e.g. best standard SNOWPACK>

Winters used to pick:  <open practice winters, or the random draws below>
Random draws:          <three seeds, fixed now>  -> winters held out in each
Kept out:              2026-27 (blind, always). Locked check winters 2023-26: <not used / one look at the end only>
Sites and modes:       <Banff / Parker; weather-only / from a pit>

Main measure:          <our score, cases, open winters>   Also shown: <published measure, per winter, by month>
Pass mark:             <e.g. ahead of main by >= 0.3 on open winters, AND held-out gain in >= 2 of 3 draws,
                        AND no site/mode worse by more than 0.5>
Fails if:              <e.g. any draw picks main; Parker loses where Banff gains>
Regressions to check:  <months, sites, pack depths, false weak layers vs found>

Changes after start:   <dated lines only>
```

Rules of thumb:
- A result that passes only on a measure, subset or pass mark picked after seeing the scores is "for interest", not
  a pass.
- Don't diagnose on the locked winters. If a locked look is planned, it is one look at the very end, written here
  first.
- Never use 2026-27 pits to choose between versions (owner, 2026-12-11).
