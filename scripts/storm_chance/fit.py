"""Write config/storm_chance.json: per plot and forecast day the precipitation mark and logistic fit on all five past
winters, chosen exactly as in the held-out check (verify.py).
    python scripts/storm_chance/fit.py GEFS_RUNS_DIR DAYS_CSV"""

import json
import sys
from pathlib import Path

import pandas as pd
from verify import E1, PLOTS, W_DAY, build_cases, fit_logistic, gefs_table, logit

cases = build_cases(pd.read_csv(sys.argv[2]), gefs_table(Path(sys.argv[1])))
plots = {}
for p in PLOTS:
    plots[p] = []
    for d in (1, 2, 3):
        t = cases[f"day{d}"]
        t = t[t["plot"] == p]
        (b, _), w = min(((fit_logistic(logit(t[f"f{w}"]), t.y), w) for w in W_DAY), key=lambda r: r[0][1])
        plots[p].append(
            {"mm": w, "a": round(float(b[0]), 4), "b": round(float(b[1]), 4), "usual": round(float(t.y.mean()), 4)}
        )
Path("config/storm_chance.json").write_text(
    json.dumps(
        {
            "about": "ADR-345: chance = logistic(a + b*logit((runs over mm + 0.5)/(runs + 1))), one entry per forecast day; "
            "written by scripts/storm_chance/fit.py",
            "event_cm": E1,
            "months": [11, 12, 1, 2, 3, 4],
            "fitted_on": "November-April 2021-22 to 2025-26",
            "plots": plots,
        },
        indent=1,
    )
    + "\n"
)
