# Instability study scripts (ADR-192)

What is left of the research scripts behind ADR-192 and ADR-193, run from the repository root with the lab's
`.venv`. Outputs went to the project folder, not the repository.

- `avcan_fetch.py`, `avcan_parse.py`: Avalanche Canada archived bulletins (2012-13 to 2022-23) to one row per area and day.
- `daily.py`: Carver's daily 18 UTC columns as the site runs them (`--plots`).
- `named_layers.py`: the weak layers each bulletin names by burial date (with grain words and depths) (ADR-193).

Note: the archive's 2022-23 winter repeats one November bulletin all season; it is left out of every bulletin check.

The scripts that trained and scored the forest models were removed with the Swiss instability model (ADR-1001); they are
in the git history before that change.
