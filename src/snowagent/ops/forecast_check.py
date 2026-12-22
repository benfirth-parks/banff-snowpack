"""Daily check of the main model's 72 h forecasts against the plots' station sensors (ADR-223).

The main model's forecasts (``<season>_main_forecasts.json``, ADR-222) are recomputed whenever its genome or code
changes, so the site only ever shows the latest version of each one. This check keeps each issue as it was first
seen, in ``archive/main_forecast_check/<season>/issued/<plot>.jsonl`` (one line per issue, never rewritten), and
scores every kept issue whose hours have passed against the sensors:

- snow depth change from the issue time to +24, +48 and +72 h, against the plot's snow depth sensor (``hs_check``),
  with "no change" (persistence) as the reference a forecast has to beat;
- new snow per forecast day (the depth rise in hours 0-24, 24-48, 48-72) on days the sensor rose 5 cm or more;
- air temperature per forecast day against the plot's first temperature station (``ta``), moved to the plot
  elevation with 6.5 K/km.

An issue first seen more than a day after its issue time (the season's backlog on the first run, a gap filled later)
is marked ``computed_after_issue`` and reported apart from the forecasts kept as issued. The scores
(``scores.jsonl``), a summary (``summary.json``) and a plain-words report (``report.md``) are rewritten from the kept
issues and the sensors at each run. Nothing is tuned on them: 2026-27 is the blind-test winter.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

BASE = Path("archive/main_forecast_check")
LEADS = (24, 48, 72)
LAPSE_K_PER_M = -0.0065  # station temperature moved to the plot elevation
SENSOR_WINDOW_H = 2  # sensor depth at a time: median of the QC-ok readings within +-2 h (the sensor is noisy)
STORM_CM = 5.0  # a forecast day with a sensor rise of this much or more is a "snow day"
BARE_CM = 2.0  # a depth score needs snow on the ground, on the sensor or in the model
MIN_TA_HOURS = 18  # a forecast day's temperature is scored when the station has this many of its 24 hours
RECENT_DAYS = 7
SITE_NAMES = {"goats_eye": "Goat's Eye", "simpson": "Simpson", "bow_summit": "Bow Summit",
              "parker_ridge": "Parker Ridge", "tak_falls": "Tak Falls"}


def _t(key: str) -> pd.Timestamp:
    return pd.Timestamp(key + ":00", tz="UTC")


def _key(t: pd.Timestamp) -> str:
    return t.strftime("%Y-%m-%dT%H")


# ---------------------------------------------------------------------------------------------------- keep as seen
def kept_path(season: str, plot: str, base: Path = BASE) -> Path:
    return Path(base) / season / "issued" / f"{plot}.jsonl"


def load_kept(season: str, plot: str, base: Path = BASE) -> dict[str, dict]:
    f = kept_path(season, plot, base)
    if not f.exists():
        return {}
    out = {}
    for line in f.read_text().splitlines():
        if line.strip():
            r = json.loads(line)
            out.setdefault(r["issue"], r)  # the first line of an issue wins
    return out


def nowcast_depth(main: dict | None) -> dict[str, float]:
    """The main model's nowcast depth (cm) by hour key, from ``<season>_main.json``."""
    run = (main or {}).get("main", main or {})  # the file holds the run under "main"
    return {p["t"]: p["hs"] for p in run.get("nowcast", []) if p.get("hs") is not None}


def compact_issue(rec: dict, model: dict, source: str, hs0: float | None, now: pd.Timestamp) -> dict:
    """What the check keeps of one forecast issue: model depth at the issue and every 6 h after, hourly forecast
    temperature and precipitation, and what made it."""
    issue = _t(rec["issue"])
    return {"issue": rec["issue"], "first_seen_utc": now.isoformat(timespec="seconds"),
            "computed_after_issue": bool(now - issue > pd.Timedelta(days=1)),
            "genome_hash": model.get("genome_hash"), "code_version": model.get("code_version"),
            "model_id": model.get("id"), "forecast_source": source, "weather": rec.get("weather"),
            "forcing_hash": rec.get("forcing_hash"), "restart_pit": rec.get("restart_pit"),
            "hs0_cm": hs0, "hs_cm": {p["t"]: p.get("hs") for p in rec.get("P", [])},
            "ta_c": (rec.get("wx") or {}).get("ta", []), "psum_mm": (rec.get("wx") or {}).get("psum", [])}


def keep_new_issues(plot: str, season: str, web_data: Path, now: pd.Timestamp, base: Path = BASE) -> int:
    """Append the issues of the plot's main forecasts file not kept yet; returns how many were added."""
    ff = Path(web_data) / plot / f"{season}_main_forecasts.json"
    if not ff.exists():
        return 0
    fc = json.loads(ff.read_text())
    mf = Path(web_data) / plot / f"{season}_main.json"
    nc = nowcast_depth(json.loads(mf.read_text()) if mf.exists() else None)
    kept = load_kept(season, plot, base)
    new = [compact_issue(r, fc.get("model", {}), fc.get("forecast_source"), nc.get(r["issue"]), now)
           for r in sorted(fc.get("issues", []), key=lambda r: r["issue"]) if r["issue"] not in kept]
    if new:
        f = kept_path(season, plot, base)
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a") as fh:
            for r in new:
                fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    return len(new)


# ---------------------------------------------------------------------------------------------------- sensors
def sensor_depth_cm(obs: pd.Series, t: pd.Timestamp) -> float | None:
    """Median sensor depth (cm) within ``SENSOR_WINDOW_H`` of ``t``; ``None`` without a reading there."""
    if obs is None or obs.empty:
        return None
    w = obs[(obs.index >= t - pd.Timedelta(hours=SENSOR_WINDOW_H)) & (obs.index <= t + pd.Timedelta(hours=SENSOR_WINDOW_H))]
    return None if w.empty else round(float(np.median(w.to_numpy())) * 100, 1)


def station_temperature(cfg: dict, plot: str, load) -> pd.Series:
    """Hourly QC-ok air temperature (deg C) of the plot's first ``ta`` station with readings, at the plot
    elevation, or as measured where the plot's forcing uses it so (``stations_as_measured``, ADR-353)."""
    p = cfg["plots"][plot]
    elev = cfg.get("station_elevation_m", {})
    for st in p.get("ta", []):
        d = load(st)
        if d is None or d.empty or "ta_k" not in d:
            continue
        ok = d[d["ta_k_qc"] == "ok"] if "ta_k_qc" in d else d
        if ok.empty:
            continue
        idx = pd.DatetimeIndex(ok["time_utc"]).round("h")
        idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
        s = pd.Series(ok["ta_k"].to_numpy(dtype=float) - 273.15, index=idx)
        s = s[~s.index.duplicated()].dropna().sort_index()
        dz = (0.0 if cfg.get("stations_as_measured")
              else float(p["elevation_m"]) - float(elev.get(st, p["elevation_m"])))
        return s + LAPSE_K_PER_M * dz
    return pd.Series(dtype=float)


# ---------------------------------------------------------------------------------------------------- scoring
def score_issue(plot: str, r: dict, obs: pd.Series, ta: pd.Series, now: pd.Timestamp) -> list[dict]:
    """One row per forecast day (lead 24/48/72 h) whose end has passed: depth change to that lead, new snow that
    day, temperature that day."""
    issue = _t(r["issue"])
    s0 = sensor_depth_cm(obs, issue)
    hs0 = r.get("hs0_cm")
    rows = []
    for k, lead in enumerate(LEADS):
        t = issue + pd.Timedelta(hours=lead)
        if t + pd.Timedelta(hours=SENSOR_WINDOW_H) > now:
            break
        t_prev = issue + pd.Timedelta(hours=lead - 24)
        m = r["hs_cm"].get(_key(t))
        m_prev = hs0 if lead == 24 else r["hs_cm"].get(_key(t_prev))
        s = sensor_depth_cm(obs, t)
        s_prev = s0 if lead == 24 else sensor_depth_cm(obs, t_prev)
        row = {"plot": plot, "issue": r["issue"], "lead_h": lead, "as_issued": not r.get("computed_after_issue"),
               "genome_hash": r.get("genome_hash"), "forecast_source": r.get("forecast_source")}
        if None not in (hs0, m, s0, s) and max(hs0, m, s0, s) >= BARE_CM:  # bare ground on both: nothing to score
            row |= {"model_change_cm": round(m - hs0, 1), "sensor_change_cm": round(s - s0, 1)}
        if None not in (m, m_prev, s, s_prev) and max(m, m_prev, s, s_prev) >= BARE_CM:
            row |= {"model_day_new_cm": round(max(m - m_prev, 0.0), 1), "sensor_day_rise_cm": round(s - s_prev, 1)}
        fta = np.asarray(r.get("ta_c", [])[24 * k:24 * (k + 1)], dtype=float)
        if len(fta) == 24 and not ta.empty:
            hours = pd.date_range(t_prev + pd.Timedelta(hours=1), t, freq="h")
            st = ta.reindex(hours).to_numpy(dtype=float)
            ok = np.isfinite(st) & np.isfinite(fta)
            if ok.sum() >= MIN_TA_HOURS:
                d = fta[ok] - st[ok]
                row |= {"ta_mae_c": round(float(np.abs(d).mean()), 2), "ta_bias_c": round(float(d.mean()), 2),
                        "ta_hours": int(ok.sum())}
        rows.append(row)
    return rows


SCORE_COLUMNS = ("model_change_cm", "sensor_change_cm", "model_day_new_cm", "sensor_day_rise_cm", "ta_mae_c",
                 "ta_bias_c")


def summarize(df: pd.DataFrame) -> dict:
    """Mean errors of a set of scored forecast days."""
    out: dict = {}
    df = df.reindex(columns=list(df.columns) + [c for c in SCORE_COLUMNS if c not in df.columns])
    for lead in LEADS:
        d = df[df.lead_h == lead]
        c = d.dropna(subset=["model_change_cm", "sensor_change_cm"])
        e = c.model_change_cm - c.sensor_change_cm
        cell = {"n": int(len(c))}
        if len(c):
            cell |= {"depth_mae_cm": round(float(e.abs().mean()), 2), "depth_bias_cm": round(float(e.mean()), 2),
                     "no_change_mae_cm": round(float(c.sensor_change_cm.abs().mean()), 2)}
        sd = d.dropna(subset=["sensor_day_rise_cm", "model_day_new_cm"])
        storms = sd[sd.sensor_day_rise_cm >= STORM_CM]
        cell |= {"snow_days": int(len(storms)), "snow_days_sensor_cm": round(float(storms.sensor_day_rise_cm.sum()), 1),
                 "snow_days_model_cm": round(float(storms.model_day_new_cm.sum()), 1)}
        if len(storms):
            cell["snow_days_caught"] = int((storms.model_day_new_cm >= 0.5 * storms.sensor_day_rise_cm).sum())
        called = sd[sd.model_day_new_cm >= STORM_CM]  # ADR-311: the fair direction, days chosen on the forecast
        cell |= {"called_days": int(len(called)), "called_days_model_cm": round(float(called.model_day_new_cm.sum()), 1),
                 "called_days_sensor_cm": round(float(called.sensor_day_rise_cm.clip(lower=0.0).sum()), 1)}
        dry = sd[sd.sensor_day_rise_cm < 1.0]
        if len(dry):
            cell |= {"dry_days": int(len(dry)), "dry_days_false_snow": int((dry.model_day_new_cm >= STORM_CM).sum())}
        t = d.dropna(subset=["ta_mae_c"])
        if len(t):
            cell |= {"ta_days": int(len(t)), "ta_mae_c": round(float(t.ta_mae_c.mean()), 2),
                     "ta_bias_c": round(float(t.ta_bias_c.mean()), 2)}
        out[f"{lead}h"] = cell
    return out


def check_main_forecasts(y: int, web_data: Path, now: pd.Timestamp | None = None, base: Path | None = None,
                         loader=None) -> dict:
    """Keep the new issues of every plot and rescore all kept issues of season ``y``; writes ``scores.jsonl``,
    ``summary.json`` and ``report.md`` under ``base/<season>``. ``loader``: ``plot -> (cfg, load_station)``."""
    from snowagent.baseline.snow_depth import observed_snow_depth
    from snowagent.lab.agents.snowpack import despike_hs
    from snowagent.web.build import SITES, _plot_cfg, station_loader

    now = now or pd.Timestamp.now(tz="UTC")
    base = BASE if base is None else base
    season = f"{y}-{y + 1}"
    added, rows, warnings = {}, [], []
    for plot in SITES:
        try:
            added[plot] = keep_new_issues(plot, season, web_data, now, base)
            kept = load_kept(season, plot, base)
            if not kept:
                continue
            cfg, load = loader(plot) if loader else (lambda c: (c, station_loader(c)))(_plot_cfg(plot))
            obs = observed_snow_depth(cfg["plots"][plot].get("hs_check", []), load)
            if not obs.empty:  # ADR-311: spikes pass the stations' QC (Bow read 2.2 m for a day in 2022-23)
                obs = despike_hs(obs, seed_m=float(obs.iloc[:24].median()))
            ta = station_temperature(cfg, plot, load)
            for r in kept.values():
                rows += score_issue(plot, r, obs, ta, now)
        except Exception as exc:  # noqa: BLE001 - one plot never stops the check
            warnings.append({"level": "info", "source": f"main_forecast_check:{plot}",
                             "message": f"forecast check skipped at {SITES.get(plot, plot)}: "
                                        f"{type(exc).__name__}: {str(exc)[:200]}"})
    out_dir = Path(base) / season
    if not (out_dir / "issued").exists():  # no main forecasts kept yet (no main model, or not a live season)
        return {"season": season, "added": added, "scored_days": 0, "summary_line": None, "report": None,
                "warnings": warnings}
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "scores.jsonl").open("w") as fh:
        for r in sorted(rows, key=lambda r: (r["plot"], r["issue"], r["lead_h"])):
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    df = pd.DataFrame(rows)
    summary = {"generated_utc": now.isoformat(timespec="seconds"), "season": season, "added": added}
    if len(df):
        recent = df[pd.to_datetime(df.issue + ":00", utc=True) >= now - pd.Timedelta(days=RECENT_DAYS + 3)]
        summary |= {
            "as_issued": summarize(df[df.as_issued]),
            "as_issued_by_plot": {p: summarize(d) for p, d in df[df.as_issued].groupby("plot")},
            "backfilled": summarize(df[~df.as_issued]),
            "backfilled_by_plot": {p: summarize(d) for p, d in df[~df.as_issued].groupby("plot")},
            "recent_issues": summarize(recent),
            "issues": {"as_issued": int(df[df.as_issued].issue.nunique()),
                       "backfilled": int(df[~df.as_issued].issue.nunique())}}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))
    (out_dir / "report.md").write_text(report(summary))
    return {"season": season, "added": added, "scored_days": len(rows), "summary_line": summary_line(summary),
            "report": str(out_dir / "report.md"), "warnings": warnings}


# ---------------------------------------------------------------------------------------------------- words
def _cell_words(c: dict, what: str) -> str:
    if not c or not c.get("n"):
        return f"- {what}: nothing scored yet."
    bits = [f"- {what}: {c['n']} checks (one per forecast and plot). Snow depth change off by {c['depth_mae_cm']:.1f} cm on average "
            f"(\"no change\" would be off by {c['no_change_mae_cm']:.1f} cm)"]
    if c.get("depth_bias_cm") is not None and abs(c["depth_bias_cm"]) >= 0.5:
        bits.append(f", {'too much' if c['depth_bias_cm'] > 0 else 'too little'} snow by "
                    f"{abs(c['depth_bias_cm']):.1f} cm on average")
    bits.append(".")
    if c.get("snow_days"):
        bits.append(f" Snow days (sensor up {STORM_CM:.0f} cm or more that day): {c['snow_days']}, sensor "
                    f"{c['snow_days_sensor_cm']:.0f} cm, forecast {c['snow_days_model_cm']:.0f} cm; "
                    f"{c.get('snow_days_caught', 0)} of {c['snow_days']} got at least half.")
    if c.get("called_days"):
        bits.append(f" Days the forecast called {STORM_CM:.0f} cm or more: {c['called_days']}, forecast "
                    f"{c['called_days_model_cm']:.0f} cm, sensor {c['called_days_sensor_cm']:.0f} cm.")
    if c.get("dry_days"):
        bits.append(f" Dry days with a false {STORM_CM:.0f} cm+ snowfall: {c['dry_days_false_snow']} of "
                    f"{c['dry_days']}.")
    if c.get("ta_days"):
        bits.append(f" Temperature off by {c['ta_mae_c']:.1f} °C on average "
                    f"({'warm' if c['ta_bias_c'] > 0 else 'cold'} by {abs(c['ta_bias_c']):.1f} °C).")
    return "".join(bits)


def report(summary: dict) -> str:
    lines = [f"# Main model 3-day forecasts vs station sensors, {summary['season']}", "",
             f"Updated {summary['generated_utc']}. Decision support only, not an avalanche forecast.", "",
             "Each day's forecast is kept as first seen, then checked against the plot's snow depth sensor and "
             "temperature station once its hours have passed. \"Day 1\" is the first 24 hours after the forecast "
             "starts (00 UTC, 6 pm the evening before in Banff), \"day 3\" the 48-72 hours. Depth change is "
             "counted from the forecast start, so a day-3 error includes days 1 and 2. The morning update makes each "
             "forecast about 13 hours after its start, so on the site part of day 1 has already happened; the "
             "check still scores the whole day. A snow day caught means the forecast gave at least half of what "
             "the sensor measured that day. Days picked because the sensor rose always look short for any forecast "
             "(the forecast is low on storms it under-calls or misses), so the days the forecast itself called are "
             "shown too: there forecast and sensor should match (ADR-311).", ""]
    if "issues" not in summary:
        lines.append("Nothing scored yet.")
        return "\n".join(lines) + "\n"
    n = summary["issues"]
    for part, title, note in (
            ("as_issued", "Forecasts kept as issued", f"{n['as_issued']} forecasts, each checked as it was on the "
                                                      "day it was made."),
            ("backfilled", "Earlier forecasts, recomputed", f"{n['backfilled']} forecasts made after the fact for "
                                                            "the weeks before this check started (same model and "
                                                            "forecast weather, so a fair guide, but not issued live).")):
        lines += [f"## {title}", "", note, ""]
        for i, lead in enumerate(LEADS):
            lines.append(_cell_words(summary[part].get(f"{lead}h", {}), f"Day {i + 1}"))
        lines.append("")
        for plot, s in summary.get(f"{part}_by_plot", {}).items():
            c = s.get("24h", {})
            if c.get("n"):
                lines.append(f"- {SITE_NAMES.get(plot, plot)}, day 1: depth off {c['depth_mae_cm']:.1f} cm "
                             f"(no change {c['no_change_mae_cm']:.1f})"
                             + (f", temperature off {c['ta_mae_c']:.1f} °C" if c.get("ta_days") else "") + ".")
        lines.append("")
    lines += [f"## Forecasts started in the last {RECENT_DAYS + 3} days (both kinds)", ""]
    for i, lead in enumerate(LEADS):
        lines.append(_cell_words(summary["recent_issues"].get(f"{lead}h", {}), f"Day {i + 1}"))
    return "\n".join(lines) + "\n"


def summary_line(summary: dict) -> str:
    """One plain line for the daily report."""
    if "issues" not in summary:
        return "Main model 3-day forecasts: nothing scored yet."
    part = "as_issued" if summary["as_issued"].get("24h", {}).get("n") else "backfilled"
    c1, c3 = summary[part].get("24h", {}), summary[part].get("72h", {})
    words = "kept as issued" if part == "as_issued" else "recomputed for the weeks before the check"
    s = (f"Main model 3-day forecasts ({c1.get('n', 0)} day-1 checks, {words}): day 1 snow depth change off by "
         f"{c1.get('depth_mae_cm', float('nan')):.1f} cm on average vs {c1.get('no_change_mae_cm', float('nan')):.1f} "
         "cm for \"no change\"")
    if c3.get("n"):
        s += f", day 3 off by {c3['depth_mae_cm']:.1f} vs {c3['no_change_mae_cm']:.1f} cm"
    if c1.get("ta_days"):
        s += f"; day 1 temperature off by {c1['ta_mae_c']:.1f} °C"
    if c1.get("snow_days"):
        s += (f"; snow days: forecast {c1['snow_days_model_cm']:.0f} of {c1['snow_days_sensor_cm']:.0f} cm "
              "measured on day 1")
    return s + "."
