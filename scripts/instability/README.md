# Instability study scripts (ADR-192)

Research scripts behind the research page's instability section, run from the repository root with the lab's
`.venv`. Outputs went to the project folder, not the repository.

- `avcan_fetch.py`, `avcan_parse.py`: Avalanche Canada archived bulletins (2012-13 to 2022-23) to one row per area and day.
- `analyze_sp.py`: the Swiss model on standard SNOWPACK against pit tests; fits `grain_table.json`.
- `avalanche_cases.py`: instability at the lab's case dates against the bulletins.
- `extract.py`: Carver's elements with features at every open-winter pit-test case (`--data-root data/lab_jasper` for Parker).
- `daily.py`: Carver's daily 18 UTC columns as the site runs them (`--plots`).
- `train.py`: Rockies layer models, one winter held out, scored with the stability check's scorer.
- `daily_eval.py`: those models on the daily columns against the bulletins, plus a day model.
- `combined.py`: one layer model trained on pits and bulletin days together.
- `named_layers.py`: the weak layers each bulletin names by burial date (with grain words and depths) (ADR-193).
- `named_eval.py`: does each number flag the named layer in Carver's daily column; Rockies retrained on pits and named layers.

Note: the archive's 2022-23 winter repeats one November bulletin all season; it is left out of every bulletin check.
