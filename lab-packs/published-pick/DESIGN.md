# Keep the training with the best published score: design and pass marks

Research and decision support only, not an avalanche forecast. Written 24 Dec 2026, before any run of this test. After the first run starts, only dated lines may be added at the bottom.

## The question

When we train the same recipe several times, today we keep the run with the best training score (our own score). Would keeping the run with the best **published** score, measured on winters none of the runs trained on, give a better model?

## What the 20 finished trainings already say

They gave the idea, so they can't also prove it. Re-read here with the marks below (rehearsal-old-runs.txt):

| Published-score pick against | An average run | Today's way |
|---|---|---|
| Published, Banff, weather only | +1.6 | +1.5 |
| Published, Banff, from a pit | +0.2 | -0.3 |
| Our score, Banff, weather only | +0.3 | -0.1 |
| Our score, Banff, from a pit | -0.1 | -0.7 |
| Our score, Parker, weather only | +0.7 | -2.1 |
| Our score, Parker, from a pit | +0.0 | -1.5 |

They would meet marks 1 and 2 and miss 3 and 4. So a pass needs the gain to be real and the losses to have been chance.

## The new runs

- 20 new trainings from scratch on the Mac: seeds 51 to 60 in two blocks. Same recipe, code (main c4c79ec), lab weather and leak check as the first 20.
- The same six groups of past winters, paired differently, so every training list is new: block 3 hides B, E, G; block 4 hides C, D, F. Group A, the locked winters 2023-26 and this winter are never used.
- Each group takes a turn as the test. The run is chosen on the block's other two groups. "Train five, keep one", worked out over every set of five from ten.

## Pass marks (all four needed; new runs only)

| # | Mark | Needed |
|---|---|---|
| 1 | Published, Banff, weather only, against the average run | At least +1.0, 90% range above zero, both blocks ahead |
| 2 | The same, against today's way | At least +0.5, neither block behind |
| 3 | Banff against today's way: published from a pit, our score in both modes | None worse than -0.5 |
| 4 | Parker against today's way: both scores, both modes | None worse than -1.0 |

- **All four met:** from-scratch rebuilds keep the run with the best published score on kept-out winters. This changes how we train, not the site, and gives no merge ask by itself.
- **1 and 2 met, 3 or 4 not:** the gain is real on that one measure but is paid for elsewhere. Not adopted.
- **1 or 2 not met:** no real gain shown. Not adopted, line closed.
- Choosing on half our score and half published is shown beside it, and can't pass.

## What to expect

If the new runs vary exactly as the first 20 did, marks 1 and 2 are met about 9 times in 10, mark 3 about 1 in 3, mark 4 about 1 in 5, and all four about 1 in 12. So the test is good at showing whether the gain is real, and a full pass is unlikely unless the earlier losses were chance.

## Limits

- The winters and pits are the ones that gave the idea; only the trainings are new. This is a second look at groups B to G.
- Parker has 99 pits here, so mark 4 is noisy. Ranges cover winters, not the luck of these particular 20 runs.

## Files

blocks.json; scripts/judge_pub.py (choosing and marks); mac/ (what runs on the Mac); rehearsal-old-runs.txt.

## Log
