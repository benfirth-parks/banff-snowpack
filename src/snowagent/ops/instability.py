"""Our own instability measure, read each morning at the regional map's steep high spots (ADR-883, experimental).

Three parts, one reading a day for the region, as fixed on past winters (scripts/instability_measure/):

- **persistent** and **deep slab**: plain weather plus our number for the weakest buried layer, learned from Swiss pits. The
  numbers are those locked for the July 2027 test (``config/instability_measure_2026-12-25.json``, ADR-882) and are only read here.
- **storm**: plain weather alone. Two tries at adding the storm snow itself did not beat it, and the page says so.

What is shown is a rank: where the day falls among the days of ten past winters, and how often the public bulletin rated the
problem "possible to likely" or higher on past days of that rank (``config/instability_tab.json``, scripts/instability_measure/tab.py).

The spots run once more with the settings of the past-winter check (slower faceting on open slopes, no later changes), so the
number means what it meant there. The weather differs: forecasts here, the ERA5 record there. Forecast wind has a longer tail, so it
is first put on the record's scale (``past_wind``). A weather input outside the range of
the ten winters is held at the edge of that range, and the day is marked.

``spot_day`` repeats scripts/instability_measure/columns.py and features.py; a unit test holds the two together.
Decision support only, not an avalanche forecast."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np

LOCKED = Path("config/instability_measure_2026-12-25.json")
TAB = Path("config/instability_tab.json")
FILE = "instability.json"
VERSION = "instability-1"
LABEL = ("Unproven experiment, not an avalanche forecast or a danger rating. Our own instability numbers from the main snowpack "
         "model and forecast weather at steep spots at or above 2,200 m. Checked against past public bulletins only.")
PARTS = ("storm", "persistent", "deep")
MONTHS = (11, 12, 1, 2, 3, 4)
MIN_HS_M, MIN_SPOTS, MIN_SHARE = 0.2, 20, 0.5  # as in the past-winter check: 20 cm of snow; half of the spots
CLASSES = ("PP", "DF", "RG", "FC", "DH", "SH", "MF", "IF", "MFcr")
WEAK, MELT = (3, 4, 5), 6  # positions in CLASSES
BAND_M = {"persistent": (0.15, 1.0), "deep": (0.6, 2.5)}
# learned signs, in the order of the locked numbers: direction, low and high end of the turning point, ramp width
SIGNS = {"slab_rho": (1, 140, 300, 60), "step_above": (1, -0.5, 1.7, 1.0), "step_below": (1, 0.0, 2.0, 1.0), "hard": (-1, 1.5, 4.5, 1.0),
         "ratio": (1, 0.2, 1.2, 0.4), "rc": (-1, 0.2, 1.0, 0.3), "dh": (1, 0.49, 0.51, 1.0), "crust_below": (1, 0.49, 0.51, 1.0),
         "sk": (-1, 0.4, 2.0, 0.5)}
WEATHER = ("hs", "h24", "h72", "w24", "w72", "w168", "vmax24", "drift72_3", "ta24", "dta", "tmax24", "sw24")
GRAIN = {3: "FC", 4: "DH", 5: "SH"}


def check_genes(spot: dict) -> dict:
    """The model settings of the past-winter check at this spot (columns.py: ``combined_v3``)."""
    slow = {"col_facet_gradient_k_m": 11.979326428550275 * 2.5}
    return (slow if float(spot.get("tree_share", 1.0)) < 0.5 else {}) | {"col_albedo_refresh_mm": 5.0}


def past_wind(vw: np.ndarray, tab: dict) -> np.ndarray:
    """Forecast wind on the scale of the past-winter record: matched percentiles, and the last ratio beyond them."""
    a, b = np.array([0.0, *tab["wind"]["forecast"]]), np.array([0.0, *tab["wind"]["past"]])
    vw = np.asarray(vw, dtype=float)
    return np.where(vw > a[-1], vw * b[-1] / a[-1], np.interp(vw, a, b))


def elements(col, g: dict) -> dict[str, np.ndarray]:
    """The column's elements, surface first, with hardness, strength, skier index and crack length."""
    from snowagent.lab.agents import column as colmod
    from snowagent.lab.agents.common import hardness_from_density
    from snowagent.lab.services import instability as ins
    from snowagent.lab.services.column_stability import shear_strength, sk38

    i = np.arange(len(col) - 1, -1, -1)
    dz, rho = np.asarray(col.dz)[i].astype(float), np.asarray(col.rho)[i].astype(float)
    cl = [col.cls[k] for k in i]
    age, temp = np.asarray(col.age)[i].astype(float), np.asarray(col.T)[i].astype(float)
    hard = np.clip([1.0 if k == "SH" else hardness_from_density(r) + (g["col_hard_facet_offset"] if k in ("FC", "DH") else 0.0)
                    for k, r in zip(cl, rho, strict=True)], 1.0, 6.0)
    hard = np.where(np.array(cl) == "MFcr", np.maximum(hard, colmod.CRUST_MIN_HARD), hard)
    top = np.concatenate([[0.0], np.cumsum(dz)[:-1]])
    load = np.concatenate([[0.0], np.cumsum(rho * dz)[:-1]])
    sig = (np.cumsum(rho * dz) - 0.5 * rho * dz) * 9.81 / 1000 * np.cos(np.radians(38)) ** 2
    hs = float(dz.sum())
    tau = np.array([shear_strength(k, float(r), float(s), age_d=float(q) / 24, depth_m=float(d), hs_m=hs, thick_m=float(z),
                                   temp_c=float(t))[0] for k, r, s, q, d, z, t in zip(cl, rho, sig, age, top, dz, temp, strict=True)])
    gs, _ = ins.estimate_grains([ins.CARVER_KEY.get(k) for k in cl], age, None)
    return {"top": top, "dz": dz, "rho": rho, "hard": hard, "load": load, "age": age, "tau": tau,
            "cls": np.array([CLASSES.index(k) for k in cl]), "sk": np.array(sk38(dz, rho, cl, age_h=age, temp_c=temp), float),
            "rc": ins.rc_flat(dz, rho, np.asarray(gs, float), tau), "wet": np.asarray(col.wet_h)[i].astype(float)}


def structure(genes: list[list[float]], signs: list[str], row: dict[str, float]) -> float:
    """How weak one buried layer looks, 0 to 1: the mean of the learned versions."""
    out, n = [], len(signs)
    for g in genes:
        s = 0.0
        for j, k in enumerate(signs):
            d, lo, hi, w = SIGNS[k]
            s += g[j] * min(max(0.5 + d * (row[k] - (lo + (hi - lo) * g[n + j])) / (2 * w), 0.0), 1.0)
        out.append(s / (sum(g[:n]) + 1e-6))
    return float(np.mean(out))


def weak_layers(e: dict[str, np.ndarray]) -> list[dict]:
    """Every buried weak piece (facets, depth hoar, surface hoar; at most 15 cm thick) read at its weakest element."""
    ratio = (e["load"] + 0.5 * e["dz"] * e["rho"]) * 9.81 / 1000 * 0.62 / np.maximum(e["tau"], 0.05)
    top, out = e["top"], []
    weak = np.isin(e["cls"], WEAK) & (top >= 0.1)
    edge = np.flatnonzero(np.diff(np.concatenate([[0], weak.astype(int), [0]])))
    for a0, a1 in zip(edge[::2], edge[1::2], strict=True):
        tp = top[a0:a1]
        for c0 in np.arange(tp[0], tp[-1] + 1e-6, 0.15):
            k = a0 + np.flatnonzero((tp >= c0) & (tp < c0 + 0.15))
            if not len(k):
                continue
            j = k[np.argmax(ratio[k])]
            if top[j] > 2.5 or e["wet"][j] >= 1:
                continue
            ab, be = (top < top[j]) & (top >= top[j] - 0.3), (top > top[j]) & (top <= top[j] + 0.1)
            sh = np.average(e["hard"][ab], weights=e["dz"][ab])
            bh = np.average(e["hard"][be], weights=e["dz"][be]) if be.any() else 5.0
            out.append({"depth": float(top[j]), "grain": GRAIN[int(e["cls"][j])], "slab_rho": e["load"][j] / max(top[j], 0.01),
                        "step_above": sh - e["hard"][j], "step_below": bh - e["hard"][j], "hard": e["hard"][j], "ratio": ratio[j],
                        "rc": e["rc"][j] if np.isfinite(e["rc"][j]) else 2.0, "dh": float(e["cls"][j] == 4),
                        "crust_below": float((e["cls"][be] >= MELT).any()), "sk": e["sk"][j]})
    return out


def spot_day(e: dict[str, np.ndarray], wx, i: int, locked: dict) -> dict:
    """One spot at forcing hour ``i``: the weather inputs, and per part the weakest layer [score, depth cm, grain] or None."""
    n = i + 1
    ta, vw, sw = (np.asarray(v[max(n - 168, 0):n], dtype=float) for v in (wx.ta, wx.vw, wx.sw))
    snow = np.asarray(wx.psum[max(n - 168, 0):n], dtype=float) * np.clip((2.0 - ta) / 2.0, 0, 1)
    new = lambda h: float(e["dz"][(e["age"] <= h) & (e["cls"] <= 2)].sum())  # noqa: E731
    x = {"hs": float(e["dz"].sum()), "h24": new(24), "h72": new(72), "w24": snow[-24:].sum(), "w72": snow[-72:].sum(),
         "w168": snow.sum(), "vmax24": vw[-24:].max(), "drift72_3": (np.clip(vw[-72:] - 3.0, 0, None) ** 2).sum(),
         "ta24": ta[-24:].mean(), "dta": ta[-24:].mean() - (ta[-96:-24].mean() if len(ta) > 24 else ta[-24:].mean()),
         "tmax24": ta[-24:].max(), "sw24": np.nan_to_num(sw[-24:]).mean()}
    out = {"x": [round(float(x[k]), 4) for k in WEATHER]}
    rows = weak_layers(e)
    for p, (lo, hi) in BAND_M.items():
        got = [(structure(locked["genes"], locked["signs"], r), r) for r in rows if lo <= r["depth"] <= hi]
        best = max(got, key=lambda v: v[0], default=None)
        out[p] = best and [round(best[0], 4), round(best[1]["depth"] * 100), best[1]["grain"]]
    return out


def read_spot(col, g: dict, wx, i: int, locked: dict) -> dict | None:
    return spot_day(elements(col, g), wx, i, locked) if len(col) and col.hs >= MIN_HS_M else None


def _prob(m: dict, x: np.ndarray) -> float:
    return float(1 / (1 + np.exp(-(((x - m["mean"]) / m["sd"]) @ np.array(m["coef"]) + m["b"]))))


def region_row(day: str, got: list[dict], locked: dict, tab: dict, forecast: bool, spots: int) -> dict:
    """The region's reading for one day from its spots' readings."""
    row = {"t": day, "n": len(got), "forecast": forecast}
    if len(got) < max(MIN_SPOTS, MIN_SHARE * spots):
        return row | {"parts": None}
    y, mo, dd = map(int, day.split("-"))
    d = (date(y, mo, dd) - date(y - (mo < 9), 9, 15)).days
    raw = np.mean([s["x"] for s in got], axis=0)
    x = np.clip(raw, tab["low"], tab["high"])
    held = [k for k, a, b in zip(WEATHER, raw, x, strict=True) if abs(a - b) > 1e-9]
    base = np.concatenate([x, [d, (d - 135.0) ** 2 / 1000]])
    parts = {}
    for p in PARTS:
        if p == "storm":
            v, size = sum(_prob(m, base) for m in tab["storm"]), None
        else:
            ours = float(np.mean([s[p][0] if s[p] else 0.0 for s in got]))
            v = sum(_prob(m, np.append(base, ours)) for m in locked["models"][p]["combined"])
            depth = float(np.mean([s[p][1] / 100 if s[p] else 0.0 for s in got]))
            size = np.array([ours, depth, x[2], x[5], x[0]])
        q = tab["parts"][p]
        rank = float(np.interp(v, q["quantiles"], np.linspace(0, 100, len(q["quantiles"]))))
        r = {"rank": round(rank), "step": int(np.searchsorted(tab["steps"], rank, side="right"))}
        if q.get("size"):
            z = q["size"]
            r["size"] = round(float(np.clip(z["b"] + ((size - z["mean"]) / z["sd"]) @ np.array(z["coef"]), 1, 4)), 1)
        if p != "storm":
            r |= {"layer": round(ours, 3), "with_layer": sum(s[p] is not None for s in got)}
        parts[p] = r
    return row | {"held": held, "snow_72h_cm": round(raw[2] * 100, 1), "parts": parts}


def summary(recs: list[dict], run: dict, locked: dict | None = None, tab: dict | None = None) -> dict:
    """The page's file, from the spot records' ``instability`` readings ({"days": {date: reading}, "forecast": {...}})."""
    locked, tab = locked or json.loads(LOCKED.read_text()), tab or json.loads(TAB.read_text())
    recs = [r for r in recs if r.get("instability") is not None]
    rows, seen = [], set()
    for part, fc in (("days", False), ("forecast", True)):
        for day in sorted({d for r in recs for d in r["instability"].get(part, {})} - seen):
            seen.add(day)
            got = [v for r in recs if (v := r["instability"][part].get(day))]
            rows.append(region_row(day, got, locked, tab, fc, len(recs)))
    latest = next((r["t"] for r in reversed(rows) if not r["forecast"] and r["parts"]), None)
    spots = []
    for r in recs if latest else []:
        v = r["instability"]["days"].get(latest)
        if v:
            spots.append({k: r.get(k) for k in ("id", "name", "park", "aspect")} | {
                "elev_m": round(float(r.get("elev_m") or 0)), "hs": round(v["x"][0] * 100), "persistent": v["persistent"],
                "deep": v["deep"]})
    spots.sort(key=lambda s: -max(s[p][0] if s[p] else 0.0 for p in BAND_M))
    return {"label": LABEL, "tool": VERSION, "fixed": locked["fixed"], "spots_counted": len(recs), "min_spots": MIN_SPOTS, "run": run,
            "steps": tab["steps"], "check": {p: {k: v for k, v in tab["parts"][p].items() if k not in ("quantiles", "size")}
                                             for p in PARTS},
            "days": rows, "latest": latest, "spots": spots}
