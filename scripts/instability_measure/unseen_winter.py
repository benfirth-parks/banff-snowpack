"""Does the daily-layer lead hold on one unseen winter? (test-card-6-winter-2022-23.md) Reads the frozen numbers, never fits them.
usage: python unseen_winter.py FEATURES_NPZ LABELS_CSV FROZEN_JSON WINTER    (the features must also hold winters 2012-13 to 2021-22)

Moves the part of our number that weather and date do not explain to other days of the winter. Decision support research only."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import evolve as E  # noqa: E402
import measure as M  # noqa: E402
import spring as S  # noqa: E402

E.load()
D, frozen, w = E.D, json.loads(Path(sys.argv[3]).read_text()), int(sys.argv[4])
inp, win = S.inputs(D, frozen["genes"]), D["winter"]
te, old = np.flatnonzero(win == w), win <= 2021
day = D["lab"]["d"].to_numpy()[te]
A = np.column_stack([np.ones(len(win)), inp["wx"]])
for part in S.PARTS:
    ours, models = inp[part], frozen["models"][part]["combined"]
    fit = (A @ np.linalg.lstsq(A[old], ours[old], rcond=None)[0])[te]
    rest, span = ours[te] - fit, day[-1] - day[0] + 1

    def score(o, part=part, models=models):
        v = sum(S.read(m, np.column_stack([inp["wx"][te], o])) for m in models)
        return float(np.nanmean([M.auc(v[k[te]], y[te][k[te]]) for y, k in D["keys"][part]]))

    own = score(ours[te])
    moved = np.array([score(fit + np.interp(day[0] + (day - day[0] + s) % span, day, rest)) for s in range(21, span - 20, 7)])
    loss = own - moved.mean()
    print(part, {"own days": round(own, 3), "moved": round(float(moved.mean()), 3), "loss": round(float(loss), 3), "moves beaten": f"{(own > moved).sum()} of {len(moved)}"},
          "supports" if loss >= 0.015 else "against" if loss <= 0 else "unclear")
