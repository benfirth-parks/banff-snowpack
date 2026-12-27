# Test card: four-piece trainings with the past sky heat and sun put right, 26 Dec 2026, before any training or score here

Research and decision support only, not an avalanche forecast. The locked winters (2023-26) and this winter's pits are never loaded.

ERA5 gives the past snow too little heat from the sky and too much sun (measured at Marmot Creek and Peyto, 26 Dec). Correcting it in finished
models lost 0.5 to 0.7. Does it pay when the model is trained with it?

- **H**: 12 trainings, the four-piece recipe unchanged (60 rounds, starts 41 to 46, both winter blocks), but on every past hour sky heat +20.9 W/m2 and
  sun x0.84. These are the measured amounts, nothing is fitted. Forecast hours are untouched. Hardness fix refitted on H's own drawing.
- **Q**: the 12 finished four-piece trainings on ERA5 as it is. Not retrained. **SH**: Q read with the corrected weather, no retraining (shown only).
- The grain-blend networks still get ERA5 as it is, because they were trained on it. The hidden-winter rules of test-card.md apply unchanged.
- **How this differs from the cloud test of the same day** (cold-snow-retrain): that one also charges training for invented crusts, on the recipe without
  the four pieces, six pairs. This one changes the weather alone, with the four pieces, 12 pairs. It is the clean test of the weather by itself.

**Pass, H minus Q, mean of 12 pairs, all must hold:** Banff ours weather only +0.5; Banff ours from a pit not below -0.3; Banff published, each mode, not
below 0.0; Parker ours, each mode, not below -1.0.
- Pass: the correction is proposed for the next full training, with a forecast-side check first, because forecast hours use another weather source.
- Fail: the lead is closed for this recipe. Nothing changes on the site or in the frozen entry either way.
- Shown only: H minus SH (what training wins back), each plot, Parker published, grain and crust counts if asked for.
- Known before: every Q score; earlier warm retrains lost or split (22 Dec -0.7 to -4.5; 25 Dec ours +0.8, published -3.2). My guess: 1 in 6 to pass.
- These winters have judged many ideas. Only this winter's pits are fresh.
