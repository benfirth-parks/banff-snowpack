"""Where slightly different weather changes the regional map's layers (ADR-743).

The map draws one snowpack per spot from one set of weather. The daily run steps the same column ten more times on the
weather drifts of ADR-580 (``weather_copies.perturbed``) and saves, for the profile the map shows as "now", how many
of the ten draw another layer type at each of 50 evenly spaced shares of the depth. At past Parks pits, snow the runs
disagreed on matched the pit far less often than snow they agreed on, beyond the past-pit table (ADR-440), and spots with
more disagreement matched worse. The page moves the table's chance by the fit made here. The runs only rate the
drawn profile: no layer changes and no other run is shown.

Only the current profile has copies. Forecast steps, earlier weeks and past winters keep the table alone.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

import numpy as np
import pandas as pd

from snowagent.obs.region_check import _class_at, model_rows
from snowagent.web import map_reliability as mr
from snowagent.web.weather_copies import N_COPIES, P_MAX, P_MIN, _irls, _logit, perturbed

log = logging.getLogger(__name__)
VERSION = "map-copies-1"
DECISION = "ADR-743"
LIVE_FILE = "unsure.json"  # beside the live map's spots
DIGITS = "0123456789a"  # one character per height, ground up: how many of the ten runs differ
NO_TYPE = "-"
AGREE_MAX, DISAGREE_MIN = 1, 3  # of the ten runs, as tested


def _types(layers: list) -> list[str | None]:
    rows = model_rows([(a[0], a[1], None) for a in layers if a[0] > 0])
    if not rows:
        return [None] * mr.N_HEIGHTS
    top = rows[-1]["top"]
    return [_class_at(rows, (i + 0.5) / mr.N_HEIGHTS * top) for i in range(mr.N_HEIGHTS)]


def differ(shown: list, copies: list[list]) -> str:
    """How many ``copies`` draw another layer type than ``shown`` at each height (layers ``[thickness, grain, ...]``
    bottom to top). A copy with no snow differs everywhere."""
    own, others = _types(shown), [_types(c) for c in copies]
    return "".join(NO_TYPE if t is None else DIGITS[sum(o[i] != t for o in others)] for i, t in enumerate(own))


def spot(wx, model: Callable[[], tuple[dict, object]], key: str, plot: str, horizon_h: float, shown: list) -> str | None:
    """``differ`` for one spot's column on the forcing ``wx`` at ``horizon_h``, or None when it cannot be made. ``model``
    gives a fresh copy of the spot's settings and its column extension for each run (the daily run's own). Uses the
    compiled column (ADR-545) only: in Python ten more runs per spot would take too long for a daily run. The plain
    weather is run too, and must give the shown profile."""
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import fastcol

    runs = []
    for m in range(N_COPIES + 1):
        g, ext = model()
        if not fastcol.handles(ext):
            return None
        done = fastcol.run(cm.begin_run(perturbed(wx, m, key), None, g, ext, plot), g, ext, horizon_h)
        if done is None:
            return None
        col = done[0]
        runs.append([[round(float(col.dz[k]) * 100, 1), col.cls[k]] for k in range(len(col))])
    if runs[0] != [[a[0], a[1]] for a in shown]:
        log.warning("%s: the compiled run is not the shown profile; no weather runs for this spot", key)
        return None
    return differ(shown, runs[1:])


def live_file(found: dict[str, dict], run: dict) -> dict:
    """The live map's file: per spot id the time ``t`` of the profile and ``d`` (``differ``)."""
    return {"version": VERSION, "decision": DECISION, "copies": N_COPIES, "run_id": run["run_id"],
            "label": "Research and decision support only, not an avalanche forecast. How many of ten runs on slightly "
                     "different weather draw another layer type; the map's layers are unchanged.",
            "spots": {k: v for k, v in found.items() if v}}


# --------------------------------------------------------------------------------------------- fit


def _x(table: np.ndarray, dis: np.ndarray) -> np.ndarray:
    return np.column_stack([np.ones(len(dis)), _logit(table), dis])


def _held_table(s: pd.DataFrame) -> np.ndarray:
    """Each slice's chance from the past-pit table of the other winters."""
    out = pd.Series(np.nan, index=s.index)
    for w in s["winter"].unique():
        te = s["winter"] == w
        out[te] = mr.predict(s[~te], s[te])
    return out.to_numpy()


def coef(s: pd.DataFrame) -> np.ndarray:
    """Logistic fit of the outcome on the table's chance and the share of runs that differ; every pit counts the same.
    ``s``: slices (``id``, ``winter``, ``pg``, ``band``, ``hit``, ``dis``)."""
    w = (1 / s.groupby("id")["id"].transform("size")).to_numpy(float)
    return _irls(_x(_held_table(s), s["dis"].to_numpy(float)), w * s["hit"].to_numpy(float), w)


def _apply(b: np.ndarray, table, dis) -> np.ndarray:
    return 1 / (1 + np.exp(-_x(np.asarray(table, float), np.asarray(dis, float)) @ b))


def judged(s: pd.DataFrame) -> pd.DataFrame:
    """The slices with the chance each winter gets from the table (``table``) and fit (``said``) of the others."""
    parts = []
    for w, te in s.groupby("winter"):
        tr = s[s["winter"] != w].reset_index(drop=True)
        t = np.asarray(mr.predict(tr, te))
        parts.append(te.assign(table=t, said=_apply(coef(tr), t, te["dis"])))
    return pd.concat(parts)


def held_out(h: pd.DataFrame) -> dict:
    """The errors and shares of ``judged`` slices."""
    h = h.copy()
    h["e_table"], h["e_said"] = (h["table"] - h["hit"]) ** 2, (h["said"] - h["hit"]) ** 2
    pit = h.groupby(["winter", "id"])[["hit", "dis", "table", "said", "e_table", "e_said"]].mean()
    per = pit.groupby(level="winter").mean()
    pit["third"] = pd.qcut(pit["dis"].rank(method="first"), 3, labels=["least", "middle", "most"])
    w = 1 / h.groupby("id")["id"].transform("size")
    lo, hi = h["dis"] <= AGREE_MAX / N_COPIES + 1e-9, h["dis"] >= DISAGREE_MIN / N_COPIES - 1e-9
    right = {k: round(float((h["hit"] * w)[m].sum() / w[m].sum()), 3) for k, m in (("agree", lo), ("disagree", hi))}
    return {"error_table": round(float(pit["e_table"].mean()), 4), "error_with_runs": round(float(pit["e_said"].mean()), 4),
            "winters_better": int((per["e_said"] < per["e_table"]).sum()), "winters": len(per), "right": right,
            "snow_share_disagree": round(float(w[hi].sum() / w.sum()), 3),
            "spots": {str(k): round(float(v), 3) for k, v in pit.groupby("third", observed=True)["hit"].mean().items()}}


def expected_match(tab: dict, layers: list, digits: str, b: list[float]) -> float | None:
    """The chance over a whole profile with the runs counted in; the page's ``MapReliability.expected`` does the same."""
    t = _types(layers)
    if len(digits) != mr.N_HEIGHTS or any(x is None for x in t):
        return None
    p = [np.clip(tab[f"{x}|{mr.band(1 - (i + 0.5) / mr.N_HEIGHTS)}"]["p"], P_MIN, P_MAX) for i, x in enumerate(t)]
    return float(_apply(np.asarray(b), p, [DIGITS.index(c) / N_COPIES for c in digits]).mean())
