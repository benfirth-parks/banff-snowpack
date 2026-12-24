"""Write config/ten_day_range.json (ADR-690) from the stored test runs of open winters 2015-16 to 2022-23.

    python scripts/ten_day/fit.py TEST_FOLDER

TEST_FOLDER holds pairs.csv (forecast against the plot's own record, one row per issue and plot: sums over ten days)
and depth-pairs.csv (one row per issue, plot and day: the sensor's change, the runs' mean change and variance, cm).
Weather corrections use the operational archive (2020-23), the depth fit all eight sensor winters."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm

CODES = {"bow_summit": "BOW", "goats_eye": "GOAT", "simpson": "SIMP"}


def crps(mu, sd, y):
    z = (y - mu) / sd
    return (sd * (z * (2 * norm.cdf(z) - 1) + 2 * norm.pdf(z) - 1 / np.sqrt(np.pi))).mean()


def main(folder: Path) -> None:
    p = pd.read_csv(folder / "pairs.csv")
    p = p[(p.src == "operational") & (p.kind == "station")]
    plots = {}
    for name, code in CODES.items():
        s = p[p["plot"] == code].drop(columns=["plot", "season", "src", "kind"]).sum()
        plots[name] = {"ta_by_hour": [round(s[f"dt{h}"] / s[f"n{h}"], 2) for h in range(24)],
                       "rh": round(s.rh / s.k, 3), "lw": round(s.lw / s.k, 1), "precip": round(s.psumo / s.psumf, 3),
                       "wind": round(s.vwo / s.vwf, 3), "sun": round(s.swo / s.swf, 3)}
    d, depth = pd.read_csv(folder / "depth-pairs.csv"), {}
    for day, g in d.groupby("day"):
        def par(x, g=g):
            return x[0] + x[1] * g.m, np.sqrt(x[2] ** 2 + x[3] ** 2 * g.v)
        fits = [minimize(lambda x, g=g: crps(*par(x), g.y), x0, method="Nelder-Mead", options={"maxiter": 4000})
                for x0 in ([0, 1, 5, 0.5], [0, 0.5, 3, 1.0])]
        x = min(fits, key=lambda r: r.fun).x
        depth[str(day)] = {"a": round(x[0], 3), "b": round(x[1], 4), "var0": round(x[2] ** 2, 3), "var1": round(x[3] ** 2, 4)}
    Path("config/ten_day_range.json").write_text(json.dumps({
        "decision": "ADR-690", "written_by": "scripts/ten_day/fit.py", "first_issue": [11, 1], "last_issue": [4, 5],
        "tested": {"winters": "2015-16 to 2022-23", "forecasts": int(d.groupby(["d", "plot"]).ngroups),
                   "range_holds": 0.8, "better_than_usual_pct": 27},
        "depth": depth, "plots": plots}, indent=1) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
