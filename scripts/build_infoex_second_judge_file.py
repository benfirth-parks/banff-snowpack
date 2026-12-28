"""Public file for ``snowagent-infoex second-judge`` (ADR-960): what the locked instability measure says on each day of one winter.
usage: python scripts/build_infoex_second_judge_file.py CODE_DIR FEATURES_NPZ FROZEN_JSON PAST_NPZ OUT_JSON [--winter 2026]

CODE_DIR: scripts/instability_measure of the locked commit de31e2a; FEATURES_NPZ: that code's features of the winter (docs/lab/instability_spring_2027.md,
step 2); FROZEN_JSON: config/instability_measure_2026-12-25.json, only read; PAST_NPZ: the same features of 2012-22, for the wrong-winter control.
Public weather and model snow only: no InfoEx record is read or needed. Decision support research only, not an avalanche forecast."""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

FIRST, LAST_MONTH = (11, 1), 4  # 1 November to 30 April, as in the bulletin test


def numbers(f, S, M, LAYER, genes):
    """(first year of the winter, days since 15 September, inputs per day). Days on which under half the spots are there are left out, as in evolve.load."""
    z = np.load(f)
    spot, L = z["S"], z["L"]
    days, day = np.unique(spot[:, :2].astype(int), axis=0, return_inverse=True)
    day = day.ravel()
    if L.shape[1] == len(LAYER) - 1:  # the stored 2012-22 files lack the skier index, under 1% of the weight
        k = [c[0] for c in M.BURIED].index("sk")
        L = np.column_stack([L, np.full(len(L), 6.0, "f4")])
        genes = [[0.0 if i == k else v for i, v in enumerate(g)] for g in genes]
    inp = S.inputs({"S": spot, "L": L, "day": day, "lab": pd.DataFrame({"d": days[:, 1]})}, genes)
    ok = np.bincount(day) >= 0.5 * len(z["spots"])
    return days[ok, 0], days[ok, 1], {k: v[ok] for k, v in inp.items()}


def main():
    code, features, frozen, past, out = sys.argv[1:6]
    winter = int(sys.argv[sys.argv.index("--winter") + 1]) if "--winter" in sys.argv else 2026
    sys.path.insert(0, code)
    import measure as M
    import spring as S
    from features import LAYER

    F = json.loads(Path(frozen).read_text())
    w, d, inp = numbers(features, S, M, LAYER, F["genes"])
    pw, pd_, pin = numbers(past, S, M, LAYER, F["genes"])
    if pw.max() > 2021:
        raise SystemExit("The past winters may not go beyond 2021-22.")
    date = [dt.date(int(a), 9, 15) + dt.timedelta(days=int(b)) for a, b in zip(w, d, strict=True)]
    use = np.array([a == winter and ((x.month, x.day) >= FIRST or x.month <= LAST_MONTH) for a, x in zip(w, date, strict=True)])
    if use.sum() < 170:
        raise SystemExit(f"Only {use.sum()} days of the winter are there: it needs November to April.")

    def read(part, kind, X):
        return np.mean([S.read(m, X) for m in F["models"][part][kind]], 0).round(7).tolist()

    wx, parts = inp["wx"][use], {}
    for p in S.PARTS:
        def ours(n, p=p):
            return read(p, "combined", np.column_stack([wx, n]))
        parts[p] = {"weather": read(p, "weather", wx), "ours": ours(inp[p][use]),
                    "wrong": [ours(np.interp(d[use], pd_[pw == u], pin[p][pw == u])) for u in np.unique(pw) if u != winter]}
    Path(out).write_text(json.dumps({"format": 1, "season": f"{winter}-{winter + 1}", "measure": F["fixed"],
                                     "days": [str(x) for x, k in zip(date, use, strict=True) if k], "parts": parts}))
    print(use.sum(), "days,", len(parts["persistent"]["wrong"]), "other winters,", Path(out).stat().st_size // 1000, "kB")


if __name__ == "__main__":
    main()
