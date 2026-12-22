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


def _persistent(row: list) -> str | None:
    """The row's persistent grain class, or None. A layer flagged bit 4 (drawn as rounding facets on the weather-only
    run's second opinion, ADR-278) is not a weak layer."""
    g = str(row[2] or "")[:2]
    if g not in PERSISTENT or (len(row) > 7 and int(row[7] or 0) & 4):
        return None
    return g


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
        g = _persistent(rows[i])
        if g is None:
            i += 1
            continue
        j = i
        while j + 1 < len(rows) and _persistent(rows[j + 1]) is not None:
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
    problem (``table``: {"sums": [...], "share": [...]}, counted over all ten check winters, so in-sample; ADR-251,
    ADR-271). None without a table."""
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


# ------------------------------------------------------------------------------- regional start zones (ADR-255)
REGION_MIN_ELEV_M = 2200.0  # the steep spots at and above this height, as in the past-winter check (ADR-254)
REGION_MIN_DEPTH_CM = 30.0  # a spot counts on a day once it holds this much snow
REGION_MIN_SPOTS = 20  # fewer spots with snow: no regional reading that day
REGION_AT = POSSIBLE  # a spot "shows the pattern" at the paper's "possible" sum
# The measured ladder (ADR-254: 96 steep spots, winters 2012-13 to 2021-22, 1,754 days): the share of days on which
# the regional bulletin rated a deep persistent slab problem "likely" or higher, by the share of spots at 6+ points.
# "chance" is that share over all ten winters, the same winters the check was made on (in-sample). "half_lo"/"half_hi"
# are the lowest and highest share in the two halves taken alone (2012-17, 2017-22): the honest spread (ADR-261,
# second audit). Fitted on 2012-17, the top step said 49% and the 2017-22 winters showed 26%; the page shows the range.
REGION_LADDER = (
    {"key": "none", "text": "no spot", "lo": 0.0, "hi": 0.0, "chance": 0.01, "half_lo": 0.0, "half_hi": 0.024,
     "days": 200},
    {"key": "few", "text": "under 1 spot in 10", "lo": 0.0, "hi": 0.1, "chance": 0.031, "half_lo": 0.021,
     "half_hi": 0.041, "days": 858},
    {"key": "some", "text": "1 to 3 spots in 10", "lo": 0.1, "hi": 0.3, "chance": 0.133, "half_lo": 0.101,
     "half_hi": 0.160, "days": 496},
    {"key": "many", "text": "3 spots in 10 or more", "lo": 0.3, "hi": 1.0, "chance": 0.365, "half_lo": 0.255,
     "half_hi": 0.489, "days": 200},
)
REGION_BASE = 0.096  # the bulletin's "likely" days over all of those days
REGION_LABEL = ("Experimental decision support, not an avalanche forecast. The share of steep regional spots at or above "
                f"{int(REGION_MIN_ELEV_M)} m where the main model and forecast weather give {REGION_AT} or more of the "
                "paper's points. Checked against past bulletins only; no avalanche records, no field tests.")


def region_spot(spot: dict) -> bool:
    """Whether a regional spot is one of the steep high start-zone spots the regional reading counts."""
    return spot.get("steep") == "steep" and float(spot.get("elev_m") or 0.0) >= REGION_MIN_ELEV_M \
        and spot.get("kind") != "station"


def region_step(share: float) -> int:
    """The ladder step (index into ``REGION_LADDER``) for a share of spots at ``REGION_AT`` or more points."""
    if share <= 0:
        return 0
    return 1 if share < 0.1 else 2 if share < 0.3 else 3


def region_day(rows: list[list], hs_cm: float, wx, i: int, g: dict) -> dict | None:
    """The tool at one regional spot at forcing hour ``i``: its sum, the answers in ``KEYS`` order and the deep weak
    layer. ``rows``: the site's display layers of the column, read as the regional check read them (no hardness fix:
    that fix is fitted at the plots). None under ``REGION_MIN_DEPTH_CM`` of snow."""
    if not rows or hs_cm < REGION_MIN_DEPTH_CM:
        return None
    a = assess(rows, wx.ta, wx.psum, wx.sw, i, rain_snow_mid_c=float(g.get("col_rain_snow_mid_c", 1.0)),
               rain_snow_width_k=float(g.get("col_rain_snow_width_k", 2.0)))
    return {"sum": int(a["sum"]), "a": [None if a["answers"][k] is None else int(bool(a["answers"][k])) for k in KEYS],
            "layer": a["layer"], "hs": round(float(hs_cm), 1)}


def _region_row(day: str, spots_: list[dict], forecast: bool) -> dict:
    sums = [s["sum"] for s in spots_]
    n = len(sums)
    row = {"t": day, "n": n, "forecast": forecast}
    if n < REGION_MIN_SPOTS:
        return row | {"share": None, "step": None}
    share = sum(v >= REGION_AT for v in sums) / n
    return row | {"share": round(share, 3), "at": sum(v >= REGION_AT for v in sums), "step": region_step(share),
                  "mean_sum": round(sum(sums) / n, 2), "max_sum": max(sums),
                  "flags": {k: round(sum(1 for s in spots_ if s["a"][j]) / n, 3) for j, k in enumerate(KEYS)
                            if k not in OPEN}}


def region_summary(recs: list[dict], run: dict) -> dict:
    """One regional reading a day from the spot records of the daily regional run (each with ``deep_slab``:
    {"days": {date: reading}, "forecast": {date: reading}}): the share of spots at ``REGION_AT`` or more points, its
    ladder step and the measured chance at that step. ``run``: the regional run's traceability."""
    recs = [r for r in recs if r.get("deep_slab") is not None]
    rows = []
    for part, fc in (("days", False), ("forecast", True)):
        for day in sorted({d for r in recs for d in r["deep_slab"].get(part, {})}):
            if fc and any(x["t"] == day for x in rows):
                continue  # a day some spots already have from the season so far
            got = [r["deep_slab"][part][day] for r in recs if r["deep_slab"].get(part, {}).get(day)]
            rows.append(_region_row(day, got, fc))
    latest = next((x for x in reversed(rows) if not x["forecast"] and x["share"] is not None), None)
    spots_ = []
    if latest:
        for r in recs:
            v = r["deep_slab"]["days"].get(latest["t"])
            if v:
                spots_.append({"id": r.get("id"), "name": r.get("name"), "park": r.get("park"), "aspect": r.get("aspect"),
                               "elev_m": round(float(r.get("elev_m") or 0.0)), "sum": v["sum"], "a": v["a"],
                               "layer": v["layer"], "hs": v["hs"]})
        spots_.sort(key=lambda s: (-s["sum"], s["name"] or ""))
    return {"label": REGION_LABEL, "tool": VERSION, "keys": list(KEYS), "at": REGION_AT,
            "min_elev_m": REGION_MIN_ELEV_M, "min_depth_cm": REGION_MIN_DEPTH_CM, "min_spots": REGION_MIN_SPOTS,
            "ladder": [dict(x) for x in REGION_LADDER], "base": REGION_BASE, "spots_counted": len(recs),
            "run": run, "days": rows, "latest": latest["t"] if latest else None, "spots": spots_}
