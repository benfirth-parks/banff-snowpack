"""Deep slab avalanche flags (ADR-251): the Conlan and Jamieson (2017) decision support tool for dry persistent deep
slab avalanches, filled in from the main model's layers and the plot's weather.

Reference: Conlan, M. and Jamieson, B. (2017). A decision support tool for dry persistent deep slab avalanches for
the transitional snow climate of western Canada. Cold Regions Science and Technology 144, 16-27. Background:
Conlan and Jamieson (2016), Journal of Glaciology 62(232), 243-255 and 256-269.

The published tool is 11 yes/no questions in three groups (snowpack, weather, avalanche observations). Each "yes"
adds the paper's points; the sum reads 0-5 natural deep slab avalanches unlikely, 6-7 possible, 8 or more likely.
This module answers the questions it can from model output and leaves the others open (``None``) for the forecaster:

- answered from the main model's layers: a persistent weak layer buried at least 80 cm, softer than the layer under
  it by a hand-hardness step, and a pencil-hard crust directly under it;
- answered from the plot's hourly weather: snow loading, rain, rapid warming, rapid cooling, the first night without
  a freeze, and the first sun after a dry storm;
- left open: a sudden fracture or high propagation in a field test, and deep slab avalanches seen in the region in
  the last four days. Neither can be known from a model column.

Nothing here invents a layer or a property: the snowpack answers are read from the layers the model already
publishes. The model has no grain size, so the paper's size limits (facets 2 mm, hoar 4 mm) are not applied and the
answer says so. Research page only, decision support only: not an avalanche forecast or a danger rating.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

LABEL = ("Research and decision support only. Not an avalanche forecast or danger rating. Flags of Conlan and "
         "Jamieson (2017) read from model layers at one flat study plot and its weather; check them in the field.")
VERSION = "deep-slab-1"
REFERENCE = ("Conlan, M. and Jamieson, B. (2017). A decision support tool for dry persistent deep slab avalanches "
             "for the transitional snow climate of western Canada. Cold Regions Science and Technology 144, 16-27.")

PERSISTENT = ("FC", "DH", "SH")
MIN_DEPTH_CM = 80.0  # the paper's "buried at least 80 cm" (approximate; the authors suggest scaling to local depth)
SOFTER = "below"  # the layer is compared with the layer under it (the paper); "above" or "either" are study options
STEP = 1.0  # hand-hardness steps (F 1 ... K 5) the weak layer is softer than the layer under it
CRUST_HARD = 4.0  # pencil
SNOW_CM = (15.0, 38.0, 68.0)  # 24 h, 3 day, 7 day snowfall at weather stations (the paper's Table 3 and 4)
CM_PER_MM = 1.0  # new snow height per mm of water (100 kg m-3)
RAIN_MM = 13.0
WARM_24H, WARM_3D, WARM_MAX = 8.0, 13.0, -2.0
COOL_12H = 14.0
SUN_CLEAR, SUN_DULL = 0.7, 0.5  # share of the season's clear-sky noon sun: a sunny day, a storm day
POSSIBLE, LIKELY = 6, 8
TRIGGER_NOTE = 3  # snowpack points from which the paper notes triggered avalanches are possible

# (key, group, points, the question in plain words)
QUESTIONS = (
    ("weak_layer", "snowpack", 2, "Persistent weak layer (facets, depth hoar or surface hoar) buried 80 cm or more"),
    ("softer", "snowpack", 2, "That layer is at least one hardness step softer than the layer under it"),
    ("sudden", "snowpack", 3, "Field test: sudden fracture or high propagation on that layer"),
    ("crust_bed", "snowpack", 2, "Melt-freeze crust, pencil-hard or harder, directly under that layer"),
    ("loading", "weather", 2, "Snowfall of 15 cm in 24 h, 38 cm in 3 days or 68 cm in 7 days"),
    ("rain", "weather", 3, "Rain of 13 mm or more in 24 h"),
    ("warming", "weather", 2, "Daily high up 8 C in 24 h or 13 C in 3 days, reaching -2 C or warmer"),
    ("cooling", "weather", 1, "Air temperature down 14 C or more within 12 h"),
    ("no_freeze", "weather", 1, "First night without a freeze"),
    ("sun", "weather", 2, "First sunny day after a storm"),
    ("avalanches", "observations", 3, "Deep slab avalanches seen in the region in the last 4 days"),
)
POINTS = {k: p for k, _g, p, _q in QUESTIONS}
OPEN = ("sudden", "avalanches")  # the forecaster's to answer


# --------------------------------------------------------------------------------------------- snowpack
@dataclass
class WeakLayer:
    grain: str
    depth_cm: float  # snow above its top
    thick_cm: float
    hard: float | None
    below_grain: str | None
    below_hard: float | None
    softer: bool
    crust_bed: bool

    @property
    def points(self) -> int:
        return POINTS["weak_layer"] + POINTS["softer"] * self.softer + POINTS["crust_bed"] * self.crust_bed


def _is_crust(grain: str, flags: int) -> bool:
    return bool(flags & 1) or grain.startswith(("MFcr", "IF"))


def weak_layers(rows: list[list], min_depth_cm: float = MIN_DEPTH_CM, softer: str = SOFTER,
                step: float = STEP) -> list[WeakLayer]:
    """The deep persistent weak layers in a site profile (rows surface first: top cm, bottom cm, grain, hardness
    index, density, temp, water %, flags; heights above ground). Rows of one persistent grain form that touch are one
    layer: its hardness is its softest row and the layer under it is the first row of another kind."""
    if not rows:
        return []
    hs = float(rows[0][0])
    out: list[WeakLayer] = []
    i = 0
    while i < len(rows):
        g = str(rows[i][2] or "")[:2]
        if g not in PERSISTENT:
            i += 1
            continue
        j = i
        while j + 1 < len(rows) and str(rows[j + 1][2] or "")[:2] in PERSISTENT:
            j += 1
        depth = hs - float(rows[i][0])
        if depth >= min_depth_cm:
            hards = [float(r[3]) for r in rows[i:j + 1] if r[3] is not None]
            hard = min(hards) if hards else None
            below = rows[j + 1] if j + 1 < len(rows) else None  # None: the layer sits on the ground
            b_grain = None if below is None else str(below[2] or "")
            b_hard = None if below is None or below[3] is None else float(below[3])
            above = rows[i - 1] if i > 0 else None
            a_hard = None if above is None or above[3] is None else float(above[3])
            s_below = hard is not None and b_hard is not None and b_hard - hard >= step - 1e-9
            s_above = hard is not None and a_hard is not None and a_hard - hard >= step - 1e-9
            is_softer = {"below": s_below, "above": s_above, "either": s_below or s_above}[softer]
            crust = below is not None and _is_crust(b_grain, int(below[7] or 0)) and (b_hard or 0.0) >= CRUST_HARD
            thick_kind = max(rows[i:j + 1], key=lambda r: float(r[0]) - float(r[1]))
            out.append(WeakLayer(str(thick_kind[2])[:2], round(depth, 1), round(float(rows[i][0]) - float(rows[j][1]), 1),
                                 hard, b_grain, b_hard, is_softer, crust))
        i = j + 1
    return out


def snowpack_answers(rows: list[list], min_depth_cm: float = MIN_DEPTH_CM, softer: str = SOFTER,
                     step: float = STEP) -> tuple[dict, WeakLayer | None]:
    """The snowpack questions for the deep weak layer with the most points (the shallowest of equals, the one
    loading and warming reach first)."""
    layers = weak_layers(rows, min_depth_cm, softer, step)
    if not layers:
        return {"weak_layer": False, "softer": False, "crust_bed": False, "sudden": None}, None
    best = max(layers, key=lambda w: (w.points, -w.depth_cm))
    return {"weak_layer": True, "softer": best.softer, "crust_bed": best.crust_bed, "sudden": None}, best


# --------------------------------------------------------------------------------------------- weather
def _snow_share(ta: np.ndarray, mid_c: float, width_k: float) -> np.ndarray:
    """Solid share of precipitation, the main model's own split (``agents.common.snow_fraction``)."""
    return np.clip((mid_c + width_k / 2 - ta) / max(width_k, 1e-6), 0.0, 1.0)


def weather_answers(ta: np.ndarray, psum: np.ndarray, sw: np.ndarray, i: int, rain_snow_mid_c: float = 1.0,
                    rain_snow_width_k: float = 2.0, clear_sw: float | None = None) -> tuple[dict, dict]:
    """The weather questions at hour index ``i`` of hourly air temperature (C), precipitation (mm) and incoming
    shortwave (W m-2), from the hours up to and including ``i`` only. ``clear_sw``: the clear-sky noon sun for the
    date (default: the largest value of the 30 days before). Returns the answers and the numbers behind them. A
    question without enough hours behind it is answered ``None``."""
    ta, psum, sw = (np.asarray(a, dtype=float) for a in (ta, psum, sw))

    def win(a, h0, h1):  # hours (i-h0, i-h1], h0 > h1 >= 0
        lo, hi = i - h0 + 1, i - h1 + 1
        return a[lo:hi] if lo >= 0 else None

    share = _snow_share(ta, rain_snow_mid_c, rain_snow_width_k)
    snow_cm = np.nan_to_num(psum) * share * CM_PER_MM
    rain_mm = np.nan_to_num(psum) * (1.0 - share)
    ans: dict = {}
    num: dict = {}
    s = [None if win(snow_cm, h, 0) is None else float(win(snow_cm, h, 0).sum()) for h in (24, 72, 168)]
    num["snow_cm_24h"], num["snow_cm_3d"], num["snow_cm_7d"] = (None if v is None else round(v, 1) for v in s)
    ans["loading"] = None if s[0] is None else any(v is not None and v >= lim for v, lim in zip(s, SNOW_CM, strict=False))
    r24 = win(rain_mm, 24, 0)
    num["rain_mm_24h"] = None if r24 is None else round(float(r24.sum()), 1)
    ans["rain"] = None if r24 is None else bool(r24.sum() >= RAIN_MM)
    t0, t1, t3 = win(ta, 24, 0), win(ta, 48, 24), win(ta, 96, 72)
    if t0 is None or t1 is None or not np.isfinite(t0).any() or not np.isfinite(t1).any():
        ans["warming"] = ans["cooling"] = ans["no_freeze"] = None
    else:
        mx0, mx1 = float(np.nanmax(t0)), float(np.nanmax(t1))
        rise24 = mx0 - mx1
        rise3d = None if t3 is None or not np.isfinite(t3).any() else mx0 - float(np.nanmax(t3))
        num["tmax_c"], num["tmax_rise_24h"] = round(mx0, 1), round(rise24, 1)
        num["tmax_rise_3d"] = None if rise3d is None else round(rise3d, 1)
        ans["warming"] = bool(mx0 >= WARM_MAX and (rise24 >= WARM_24H or (rise3d is not None and rise3d >= WARM_3D)))
        t36 = win(ta, 36, 0)
        t36 = t0 if t36 is None else t36
        drop = 0.0
        for k in range(len(t36)):  # largest fall within 12 h, ending in the last 24 h
            if k >= len(t36) - 24:
                prev = t36[max(k - 12, 0):k + 1]
                if np.isfinite(prev).any() and np.isfinite(t36[k]):
                    drop = max(drop, float(np.nanmax(prev) - t36[k]))
        num["drop_c_12h"] = round(drop, 1)
        ans["cooling"] = bool(drop >= COOL_12H)
        mn0, mn1 = float(np.nanmin(t0)), float(np.nanmin(t1))
        num["tmin_c"] = round(mn0, 1)
        ans["no_freeze"] = bool(mn0 > 0.0 and mn1 <= 0.0)
    # first sunny day after a storm: yesterday-to-now sunny, the two days before dull with snowfall
    d0, d1, d2, d30 = win(sw, 24, 0), win(sw, 48, 24), win(sw, 72, 48), win(sw, 24 * 30, 0)
    if d0 is None or d2 is None:
        ans["sun"] = None
    else:
        ref = clear_sw if clear_sw is not None else float(np.nanmax(d30 if d30 is not None else sw[:i + 1]))
        ratio = [float(np.nanmax(d)) / ref if ref > 0 else 0.0 for d in (d0, d1, d2)]
        storm = float(win(snow_cm, 72, 24).sum())
        num["sun_share"], num["storm_cm_before"] = round(ratio[0], 2), round(storm, 1)
        ans["sun"] = bool(ratio[0] >= SUN_CLEAR and max(ratio[1], ratio[2]) < SUN_CLEAR and min(ratio[1], ratio[2]) < SUN_DULL
                          and storm >= SNOW_CM[0] / 2 and float(win(rain_mm, 72, 0).sum()) < 1.0)
    return ans, num


# --------------------------------------------------------------------------------------------- the sum
def band(total: int) -> str:
    return "likely" if total >= LIKELY else "possible" if total >= POSSIBLE else "unlikely"


def assess(rows: list[list], ta, psum, sw, i: int, *, sudden: bool | None = None, avalanches: bool | None = None,
           min_depth_cm: float = MIN_DEPTH_CM, **weather_kw) -> dict:
    """The tool for one day: every question's answer (True, False or None = not answered), the points, the sum of
    the answered questions and its band. ``sudden`` and ``avalanches`` are the forecaster's answers when given.
    ``sum_max`` is the sum were every open question answered yes, so the reader sees what a field answer could
    change."""
    snow, layer = snowpack_answers(rows, min_depth_cm)
    wx, numbers = weather_answers(ta, psum, sw, i, **weather_kw)
    ans = snow | wx | {"avalanches": avalanches}
    if sudden is not None:
        ans["sudden"] = bool(sudden) and layer is not None
    if layer is None:
        ans["sudden"] = False if sudden is None else ans["sudden"]  # no layer: no test on it
    pts = {k: POINTS[k] if ans.get(k) else 0 for k in POINTS}
    groups = {g: sum(pts[k] for k, gg, _p, _q in QUESTIONS if gg == g) for g in ("snowpack", "weather", "observations")}
    total = sum(pts.values())
    open_pts = sum(POINTS[k] for k in POINTS if ans.get(k) is None)
    return {"answers": {k: ans.get(k) for k in POINTS}, "points": pts, "groups": groups, "sum": total,
            "sum_max": total + open_pts, "band": band(total), "band_max": band(total + open_pts),
            "triggered_possible": groups["snowpack"] >= TRIGGER_NOTE,
            "layer": None if layer is None else {"grain": layer.grain, "depth_cm": layer.depth_cm,
                                                 "thick_cm": layer.thick_cm, "hard": layer.hard,
                                                 "below_grain": layer.below_grain, "below_hard": layer.below_hard},
            "numbers": numbers, "grain_size_checked": False}


def chance(total: int, table: dict | None) -> float | None:
    """The locally measured share of days at this sum on which the regional bulletin listed a deep persistent slab
    problem (``table``: {"sums": [...], "share": [...]} from the held-out check, ADR-251). None without a table."""
    if not table:
        return None
    sums, share = table["sums"], table["share"]
    return float(np.interp(total, sums, share))


# --------------------------------------------------------------------------------------------- site files
KEYS = tuple(POINTS)
CHANCE_FILE = Path(__file__).with_name("deep_slab_chance.json")


def season_days(nowcast: list[dict], wx, times, g: dict) -> list[dict]:
    """The tool on each 18 UTC profile of a main-model season run (``nowcast``: its profiles; ``wx``: the run's hourly
    forcing on ``times``), as the page's compact day rows: date, snow depth, the answers in ``KEYS`` order (1, 0 or
    None), the deep weak layer read and the weather numbers."""
    pos = {t.strftime("%Y-%m-%dT%H"): i for i, t in enumerate(times)}
    days = []
    for p in nowcast:
        if not p["t"].endswith("T18") or not p.get("L") or p["t"] not in pos:
            continue
        a = assess(p["L"], wx.ta, wx.psum, wx.sw, pos[p["t"]], rain_snow_mid_c=float(g.get("col_rain_snow_mid_c", 1.0)),
                   rain_snow_width_k=float(g.get("col_rain_snow_width_k", 2.0)))
        days.append({"t": p["t"][:10], "hs": p["hs"],
                     "a": [None if a["answers"][k] is None else int(bool(a["answers"][k])) for k in KEYS],
                     "layer": a["layer"], "n": a["numbers"]})
    return days


def write_season(out: Path, plot: str, season: str, run: dict, days: list[dict]) -> str:
    """One plot and season's page file, with the run's traceability (run id, model, weather hash, pits used)."""
    out.mkdir(parents=True, exist_ok=True)
    name = f"{plot}_{season}.json"
    (out / name).write_text(json.dumps(
        {"plot": plot, "season": season, "run_id": run.get("run_id"), "genome_hash": run.get("genome_hash"),
         "forcing_hash": run.get("forcing_hash"), "engine": run.get("engine"),
         "profile_ids": (run.get("restarts") or {}).get("profile_ids", []), "tool": VERSION, "keys": list(KEYS),
         "days": days}, separators=(",", ":")))
    return name


def write_index(out: Path, site_names: dict[str, str]) -> dict:
    """``index.json`` for the page from the season files present in ``out``: the paper's questions and points, the
    bands, the measured chance table and the label."""
    files: dict[str, dict[str, str]] = {}
    for f in sorted(out.glob("*_*-*.json")):
        plot, season = f.stem.rsplit("_", 1)
        files.setdefault(plot, {})[season] = f.name
    index = {"label": LABEL, "version": VERSION, "reference": REFERENCE,
             "sites": {p: site_names.get(p, p) for p in files}, "files": files,
             "questions": [{"key": k, "group": g, "points": p, "text": q, "open": k in OPEN} for k, g, p, q in QUESTIONS],
             "bands": {"possible": POSSIBLE, "likely": LIKELY, "trigger_note": TRIGGER_NOTE},
             "chance": json.loads(CHANCE_FILE.read_text())}
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.json").write_text(json.dumps(index, indent=1))
    return index
