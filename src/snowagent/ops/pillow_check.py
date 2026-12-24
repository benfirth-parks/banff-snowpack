"""Daily check of the main model's snow load against a snow pillow (ADR-498).

A snow pillow weighs all the snow lying on it, so it tests what the depth sensors of the forecast check (ADR-223)
cannot: the water held in the snowpack, its average density, and the load each storm adds. It says nothing about single
layers. Plots with a ``swe_check`` station are checked; today that is Goat's Eye, against the Sunshine Village pillow
about 2 km away. The main model never reads the pillow, but its snow depth there follows the depth sensor beside the
pillow, so depth is no independent check at that plot, while water and density are.

Each build compares, for the live season:

- the main model's water, depth and density at 00 UTC of each day with the pillow's, and the latest hour both have,
  against the gap past winters usually showed (``USUAL_GAP_PCT``);
- the water each day added in the model and on the pillow, leaving out a day on which the model restarted from a pit;
- the precipitation of the kept 3-day forecasts (``archive/main_forecast_check``) with the pillow's gain that day.

Days with a mean air temperature above freezing are left out of the gains: rain and melt drain through a pillow. The
files under ``archive/pillow_check/<season>/`` are rewritten at each build. Nothing is tuned on them: 2026-27 is the
blind-test winter.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from snowagent.ops.forecast_check import (
    LEADS,
    SENSOR_WINDOW_H,
    SITE_NAMES,
    _key,
    _t,
    load_kept,
    station_temperature,
)

BASE = Path("archive/pillow_check")
MIN_WATER_MM = 30.0  # a thinner pack than this (either side of 30 cm of snow too) is not compared in percent
MIN_DEPTH_CM = 30.0
LOAD_DAY_MM = 5.0  # a day the pillow gained this much or more is a "loading day"
STALE_H = 24  # a pillow silent for longer than this is reported as not reading
MIN_TA_HOURS = 18
WEEK_H = 168
# Model minus pillow water in percent, 5th to 95th percentile of the days of each month: main model 7ab692eacb on
# weather alone, Goat's Eye, seven open winters 2015-16 to 2022-23 without 2018-19, whose pillow zero drifted
# (lab/analysis/snow-pillow-2026-12-22). Only months with enough snow in every winter.
USUAL_GAP_PCT = {11: (-7, 12), 12: (-12, 6), 1: (-15, 0), 2: (-16, -2), 3: (-17, -6), 4: (-14, -3), 5: (-23, 18)}


# ---------------------------------------------------------------------------------------------------- readings
def pillow_water_mm(stations: list[str], load) -> tuple[str | None, pd.Series]:
    """The first of ``stations`` with QC-ok pillow readings, and those readings (mm) by hour, UTC."""
    for st in stations:
        d = load(st)
        if d is None or d.empty or "swe_mm" not in d:
            continue
        ok = d[d["swe_mm_qc"] == "ok"] if "swe_mm_qc" in d else d
        idx = pd.DatetimeIndex(ok["time_utc"]).round("h")
        idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
        s = pd.Series(ok["swe_mm"].to_numpy(dtype=float), index=idx)
        s = s[~s.index.duplicated()].dropna().sort_index()
        if not s.empty:
            return st, s
    return None, pd.Series(dtype=float)


def reading_at(s: pd.Series, t: pd.Timestamp) -> float | None:
    """Median reading within ``SENSOR_WINDOW_H`` of ``t``; ``None`` without one."""
    if s.empty:
        return None
    w = s[t - pd.Timedelta(hours=SENSOR_WINDOW_H):t + pd.Timedelta(hours=SENSOR_WINDOW_H)]
    return None if w.empty else float(w.median())


def _cold_day(ta: pd.Series, t0: pd.Timestamp, t1: pd.Timestamp) -> bool | None:
    """Whether the hours after ``t0`` up to ``t1`` average at or below freezing; ``None`` with too few readings."""
    if ta.empty:
        return None
    w = ta[(ta.index > t0) & (ta.index <= t1)]
    return bool(w.mean() <= 0.0) if len(w) >= MIN_TA_HOURS else None


# ---------------------------------------------------------------------------------------------------- comparing
def compare(p: dict, pillow: pd.Series, depth_cm: pd.Series) -> dict | None:
    """One model profile (``t``, ``hs`` cm, ``swe`` mm) beside the pillow and the depth sensor at its hour."""
    t = _t(p["t"])
    w = reading_at(pillow, t)
    if w is None or p.get("swe") is None or p.get("hs") is None:
        return None
    d = reading_at(depth_cm, t)
    row = {"t": p["t"], "model_mm": round(float(p["swe"]), 1), "pillow_mm": round(w, 1), "model_cm": p["hs"],
           "sensor_cm": None if d is None else round(d, 1)}
    if w >= MIN_WATER_MM and p["hs"] >= MIN_DEPTH_CM and d is not None and d >= MIN_DEPTH_CM:
        gap = 100.0 * (p["swe"] / w - 1.0)
        row |= {"gap_pct": round(gap, 1), "model_kg_m3": round(100.0 * p["swe"] / p["hs"]),
                "pillow_kg_m3": round(100.0 * w / d)}
        usual = USUAL_GAP_PCT.get(t.month)
        if usual:
            row["against_usual"] = "heavier" if gap > usual[1] else "lighter" if gap < usual[0] else "usual"
    return row


def model_gains(nowcast: dict[str, dict], restarts: list[pd.Timestamp], pillow: pd.Series, ta: pd.Series
                ) -> dict[str, dict]:
    """Water added in the 24 h up to each 00 UTC, in the model and on the pillow, by the hour key of the day's end."""
    out = {}
    for key, p in nowcast.items():
        t = _t(key)
        t0 = t - pd.Timedelta(days=1)
        before = nowcast.get(_key(t0))
        if t.hour != 0 or before is None or p.get("swe") is None or before.get("swe") is None:
            continue
        w0, w1 = reading_at(pillow, t0), reading_at(pillow, t)
        if w0 is None or w1 is None or _cold_day(ta, t0, t) is not True:
            continue
        if any(t0 - pd.Timedelta(hours=1) <= r <= t for r in restarts):  # a pit replaces the water, no snowfall
            continue
        out[key] = {"model_gain_mm": round(float(p["swe"] - before["swe"]), 1), "pillow_gain_mm": round(w1 - w0, 1)}
    return out


def forecast_gains(kept: dict[str, dict], pillow: pd.Series, ta: pd.Series) -> list[dict]:
    """Forecast precipitation of each day of each kept issue beside what the pillow gained that day."""
    rows = []
    for key, r in sorted(kept.items()):
        mm = r.get("psum_mm") or []
        for lead in LEADS:
            t1 = _t(key) + pd.Timedelta(hours=lead)
            t0 = t1 - pd.Timedelta(days=1)
            day = mm[lead - 24:lead]
            w0, w1 = reading_at(pillow, t0), reading_at(pillow, t1)
            if len(day) < 24 or None in day or w0 is None or w1 is None or _cold_day(ta, t0, t1) is not True:
                continue
            rows.append({"issue": key, "lead_h": lead, "as_issued": not r.get("computed_after_issue"),
                         "forecast_mm": round(float(sum(day)), 1), "pillow_gain_mm": round(w1 - w0, 1)})
    return rows


def summarize_gains(rows: list[dict], what: str) -> dict:
    """Totals over the loading days, the days ``what`` itself called, and the mean error over all days."""
    loading = [r for r in rows if r["pillow_gain_mm"] >= LOAD_DAY_MM]
    called = [r for r in rows if r[what] >= LOAD_DAY_MM]  # ADR-311: days picked on the pillow always look short
    out = {"days": len(rows), "loading_days": len(loading),
           "loading_mm": round(sum(r[what] for r in loading), 1),
           "loading_pillow_mm": round(sum(r["pillow_gain_mm"] for r in loading), 1),
           "called_days": len(called), "called_mm": round(sum(r[what] for r in called), 1),
           "called_pillow_mm": round(sum(max(r["pillow_gain_mm"], 0.0) for r in called), 1)}
    if rows:
        out["mae_mm"] = round(sum(abs(r[what] - r["pillow_gain_mm"]) for r in rows) / len(rows), 1)
    return out


def check_plot(run: dict, kept: dict[str, dict], station: str | None, pillow: pd.Series, depth_cm: pd.Series,
               ta: pd.Series, now: pd.Timestamp) -> tuple[dict, list[dict], list[dict]]:
    """Summary, daily rows and forecast rows of one plot from its main model run and the kept forecast issues."""
    pillow, depth_cm = (x if x.empty else x[x.index <= now] for x in (pillow, depth_cm))
    if run.get("nowcast") and not pillow.empty:
        pillow = pillow[pillow.index >= _t(run["nowcast"][0]["t"]) - pd.Timedelta(hours=SENSOR_WINDOW_H)]
    out: dict = {"station": station, "run_id": run.get("run_id"), "genome_hash": run.get("genome_hash"),
                 "forcing_hash": run.get("forcing_hash"), "profile_ids": (run.get("restarts") or {}).get("profile_ids", []),
                 "last_reading_utc": None, "reading": False}
    if pillow.empty:
        return out, [], []
    out |= {"last_reading_utc": _key(pillow.index[-1]),
            "reading": bool(now - pillow.index[-1] <= pd.Timedelta(hours=STALE_H))}
    nowcast = {p["t"]: p for p in run.get("nowcast", []) if _t(p["t"]) <= now}
    restarts = [pd.Timestamp(r["t"], tz="UTC") for r in (run.get("restarts") or {}).get("pits", [])]
    gains = model_gains(nowcast, restarts, pillow, ta)
    compared = [c for c in (compare(nowcast[k], pillow, depth_cm) for k in sorted(nowcast)) if c]
    daily = [c | gains.get(c["t"], {}) for c in compared if c["t"].endswith("T00")]
    forecasts = forecast_gains(kept, pillow, ta)
    if compared:
        latest = compared[-1]
        out["latest"] = latest
        week = next((c for c in compared if c["t"] == _key(_t(latest["t"]) - pd.Timedelta(hours=WEEK_H))), None)
        if week:
            t0, t1 = _t(week["t"]), _t(latest["t"])
            out["week"] = {"model_mm": round(latest["model_mm"] - week["model_mm"], 1),
                           "pillow_mm": round(latest["pillow_mm"] - week["pillow_mm"], 1),
                           "restarted": any(t0 - pd.Timedelta(hours=1) <= r <= t1 for r in restarts)}
    out["model_gains"] = summarize_gains([d for d in daily if "model_gain_mm" in d], "model_gain_mm")
    for part, issued in (("as_issued", True), ("backfilled", False)):
        out[part] = {f"{lead}h": summarize_gains([r for r in forecasts if r["as_issued"] is issued and r["lead_h"] == lead],
                                                 "forecast_mm") for lead in LEADS}
    return out, daily, forecasts


def check_pillows(y: int, web_data: Path, now: pd.Timestamp | None = None, base: Path | None = None,
                  forecast_base: Path | None = None, loader=None) -> dict:
    """Check every plot with a pillow for season ``y``; writes ``daily.jsonl``, ``forecasts.jsonl``, ``summary.json``
    and ``report.md`` under ``base/<season>``. ``loader``: ``plot -> (cfg, load_station)``."""
    from snowagent.baseline.snow_depth import observed_snow_depth
    from snowagent.lab.agents.snowpack import despike_hs
    from snowagent.ops import forecast_check
    from snowagent.web.build import SITES, _plot_cfg, station_loader

    now = now or pd.Timestamp.now(tz="UTC")
    base = BASE if base is None else base
    forecast_base = forecast_check.BASE if forecast_base is None else forecast_base
    season = f"{y}-{y + 1}"
    plots, daily, forecasts, warnings = {}, [], [], []
    for plot in SITES:
        try:
            cfg, load = loader(plot) if loader else (lambda c: (c, station_loader(c)))(_plot_cfg(plot))
            p = cfg["plots"][plot]
            f = Path(web_data) / plot / f"{season}_main.json"
            if not p.get("swe_check") or not f.exists():
                continue
            station, pillow = pillow_water_mm(p["swe_check"], load)
            depth = observed_snow_depth(p.get("hs_check", []), load)
            if not depth.empty:  # as the forecast check (ADR-311)
                depth = despike_hs(depth, seed_m=float(depth.iloc[:24].median()))
            s, d, fc = check_plot(json.loads(f.read_text()).get("main") or {}, load_kept(season, plot, forecast_base),
                                  station or p["swe_check"][0], pillow, depth * 100.0,
                                  station_temperature(cfg, plot, load), now)
            plots[plot] = s
            daily += [{"plot": plot} | r for r in d]
            forecasts += [{"plot": plot} | r for r in fc]
        except Exception as exc:  # noqa: BLE001 - one plot never stops the check
            warnings.append({"level": "info", "source": f"pillow_check:{plot}",
                             "message": f"snow pillow check skipped at {SITES.get(plot, plot)}: "
                                        f"{type(exc).__name__}: {str(exc)[:200]}"})
    if not plots:
        return {"season": season, "days": 0, "summary_line": None, "report": None, "warnings": warnings}
    out_dir = Path(base) / season
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, rows in (("daily", daily), ("forecasts", forecasts)):
        (out_dir / f"{name}.jsonl").write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))
    summary = {"generated_utc": now.isoformat(timespec="seconds"), "season": season, "plots": plots}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))
    (out_dir / "report.md").write_text(report(summary))
    return {"season": season, "days": len(daily), "summary_line": summary_line(summary),
            "report": str(out_dir / "report.md"), "warnings": warnings}


# ---------------------------------------------------------------------------------------------------- words
def _latest_words(c: dict) -> str:
    s = f"model {c['model_mm']:.0f} mm of water, pillow {c['pillow_mm']:.0f} mm"
    if "gap_pct" not in c:
        return s + " (too little snow to compare in percent)"
    g = round(c["gap_pct"])
    s += " (the same)" if g == 0 else f" (model {abs(g)}% {'heavier' if g > 0 else 'lighter'})"
    s += f"; average density {c['model_kg_m3']} against {c['pillow_kg_m3']} kg/m3"
    if c.get("against_usual"):
        s += ("; within the usual gap for the month" if c["against_usual"] == "usual"
              else f"; {c['against_usual'].upper()} than the usual gap for the month")
    return s


def _gain_words(c: dict, who: str, what: str) -> str:
    if not c["days"]:
        return f"- {who}: nothing scored yet."
    s = f"- {who}: {c['days']} days, off by {c['mae_mm']:.1f} mm a day on average."
    if c["loading_days"]:
        s += (f" Loading days (pillow up {LOAD_DAY_MM:.0f} mm or more): {c['loading_days']}, pillow "
              f"{c['loading_pillow_mm']:.0f} mm, {what} {c['loading_mm']:.0f} mm.")
    if c["called_days"]:
        s += (f" Days the {what} itself gave {LOAD_DAY_MM:.0f} mm or more: {c['called_days']}, {what} "
              f"{c['called_mm']:.0f} mm, pillow {c['called_pillow_mm']:.0f} mm.")
    return s


def report(summary: dict) -> str:
    lines = [f"# Main model snow load vs the snow pillow, {summary['season']}", "",
             f"Updated {summary['generated_utc']}. Decision support only, not an avalanche forecast.", "",
             "A snow pillow weighs all the snow on it: total water, average density and the load a storm adds, never "
             "single layers. The model does not read the pillow. At Goat's Eye its depth follows the depth sensor beside "
             "the pillow, so only water and density are independent checks. One spot, about 2 km from the plot. "
             "\"Usual gap\" is the 5-95% range of days in seven past winters, model on weather alone; the model ran "
             "7% light from December to April, so a small shortfall in midwinter is normal. Days above freezing are "
             "left out of the daily gains, since rain and melt drain through the pillow.", ""]
    for plot, s in summary["plots"].items():
        lines += [f"## {SITE_NAMES.get(plot, plot)}", ""]
        if not s["reading"]:
            lines += [f"**The pillow is not reading.** Last usable reading: {s['last_reading_utc'] or 'none this season'}.", ""]
        if "latest" not in s:
            continue
        lines.append(f"- {s['latest']['t']} UTC: {_latest_words(s['latest'])}.")
        if s.get("week"):
            w = s["week"]
            lines.append(f"- Water added in the 7 days before: model {w['model_mm']:.0f} mm, pillow {w['pillow_mm']:.0f} mm"
                         + (" (the model restarted from a pit in between)" if w["restarted"] else "") + ".")
        lines += ["", "Water added per day (00 to 00 UTC):", "",
                  _gain_words(s["model_gains"], "Model on measured weather", "model")]
        for part, words in (("as_issued", "kept as issued"), ("backfilled", "recomputed later")):
            for i, lead in enumerate(LEADS):
                c = s[part][f"{lead}h"]
                if c["days"]:
                    lines.append(_gain_words(c, f"Forecast day {i + 1}, {words}", "forecast"))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def summary_line(summary: dict) -> str:
    """One plain line for the daily report."""
    parts = []
    for plot, s in summary["plots"].items():
        name = SITE_NAMES.get(plot, plot)
        if not s["reading"] or "latest" not in s:
            parts.append(f"{name}: the pillow is not reading (last usable reading "
                         f"{s['last_reading_utc'] or 'none this season'})")
            continue
        line = f"{name}: {_latest_words(s['latest'])}"
        w = s.get("week")
        if w and not w["restarted"]:
            line += f"; last 7 days model {w['model_mm']:+.0f} mm, pillow {w['pillow_mm']:+.0f} mm"
        c = s["as_issued"]["24h"]
        if c["loading_days"]:
            line += (f"; day-1 forecasts gave {c['loading_mm']:.0f} of {c['loading_pillow_mm']:.0f} mm on "
                     f"{c['loading_days']} loading days")
        parts.append(line)
    return "Snow load against the snow pillow, " + ". ".join(parts) + "."
