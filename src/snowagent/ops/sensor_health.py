"""The daily sensor check (ADR-521): is any sensor the site's plots read stuck, jumping, silent or reading off?

Station staleness (``ops.update.staleness_warnings``) only sees a station that stops reporting. A sensor can also keep
reporting and be wrong: Lookout's humidity read exactly 100% for months, Bow Summit's depth sensor reads 2.21 m (its
own mounting height) for a day when it loses its echo. This check reads the QC'd station records the build already
has, looks only at hours up to ``now``, and returns findings in plain words. It changes no data and no forcing:
station QC (``ingest.fts360``) alone decides which hours the models use. One finding per sensor, the first of:

- ``silent``: the station reports, but this channel had no usable-range value in the last ``SILENT_H`` hours.
- ``stuck``: exactly the same reading for longer than weather allows (``STUCK_H``). Humidity near 100% can hold for
  days in cloud, so there the other stations must have dried out meanwhile (or ``STUCK_RH_MIN_H`` h must pass).
- ``jump`` (snow depth): the 12 h median rose more than ``JUMP_M`` above the three days before (or fell to bare
  ground), no other depth sensor moved with it, and the reading has not come back.
- ``jump_over``: such a jump stood at some hour of the last day, but is over.
- ``own_height`` (snow depth, ADR-740): the sensor lost its echo and reports its own mounting height, one fixed number
  that stands apart from the snow below it, on a deep pack where that is less than a ``jump``.
- ``gauge_stuck`` / ``gauge_runaway``: the gauge rules of station QC (ADR-113, ADR-240, ADR-182) in the last week.
- ``too_wet`` (humidity): in the cold hours of the last ``WET_DAYS`` days it reads clearly more than the most that air
  that cold can hold over snow (ice saturation), so it reads too high whatever the other stations say.
- ``offset`` (temperature): over ``OFFSET_DAYS`` days the difference to the other stations is far from what
  it was at the same time of year in earlier winters. It finds a change; a drift of several years becomes the normal.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from snowagent.ingest.fts360 import STUCK_RH_MIN_H, flat_hours, runaway_gauge_hours, stuck_gauge_hours

CHECK_MONTHS = (10, 11, 12, 1, 2, 3, 4, 5)  # tested on these; in summer grass and bare ground fool the depth sensors
STALE_H = 24  # a station further behind is reported by the staleness check instead
SILENT_H = 48
STUCK_H = {"ta_k": 24, "rh_frac": 36, "hs_m": 96}  # longest believable runs on record: 13 h, 24 h (below 98%), 64 h
STUCK_HS_MIN_M = 0.05  # a flat reading near zero is bare ground
RH_FULL = 0.98
STUCK_FULL_RH_H = 72
RH_DRY_OTHERS, RH_DRY_H = 0.80, 24  # the other stations' median under 80% for a day in total during the run
JUMP_M = 0.50
JUMP_LOOKBACK_D = 30
JUMP_SHARED = 0.4  # another depth sensor moving this share of the jump the same way: snowfall, not a fault
BARE_M = 0.05
OWN_TOL_M, OWN_MIN_N = 0.002, 6  # the 30-day top read this often in the last 24 h, to within this much
OWN_BAND_M, OWN_NEAR_SHARE = 0.10, 0.2  # readings this close below it: at most one for every five at the top
OWN_MIN_M = 0.5
HS_ALIVE_M = (-0.5, 6.0)  # bare ground reads a little below zero: QC calls that bad, but the sensor is answering
GAUGE_RECENT_D = 7
OFFSET_DAYS, OFFSET_MIN_DAYS = 21, 14
OFFSET_LIMIT_K = 3.0
OFFSET_YEARS, OFFSET_MIN_YEARS, OFFSET_MIN_STATIONS = 5, 3, 3
OFFSET_RECENT_D = 5  # and these last days must still show at least half of the limit, the same way

WET_DAYS, WET_COLD_K, WET_MIN_H = 30, 263.15, 48
WET_LIMIT = 0.08  # a quarter of the cold hours at least this far above ice saturation; sound sensors reach 0.06

SENSORS = {"ta": "ta_k", "rh": "rh_frac", "hs_check": "hs_m", "psum": "psum_1h_mm"}  # config key -> column
LABEL = {"ta_k": "temperature sensor", "rh_frac": "humidity sensor", "hs_m": "snow depth sensor",
         "psum_1h_mm": "precipitation gauge"}
HEAD = {"silent": "not answering", "stuck": "stuck", "jump": "jumped", "jump_over": "jumped for a while",
        "own_height": "lost its echo",
        "gauge_stuck": "stuck",
        "gauge_runaway": "running away", "too_wet": "reads too wet", "offset": "reads off"}
SLOW = ("too_wet", "offset")  # weeks-long conditions
NOTES = (*SLOW, "jump_over")  # a note, not a warning


def series(d: pd.DataFrame, col: str, now: pd.Timestamp, days: float | None = None,
           qc: tuple[str, ...] = ("ok", "suspect")) -> pd.Series:
    """``col`` on the hourly UTC index up to ``now`` (the last ``days``), values whose QC flag is not in ``qc`` as
    missing; empty when the station has no such channel."""
    if d.empty or col not in d:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    t = pd.DatetimeIndex(d["time_utc"])
    keep = t <= now if days is None else (t <= now) & (t > now - pd.Timedelta(days=days))
    return pd.Series(d[col].where(d[col + "_qc"].isin(qc)).to_numpy()[keep], index=t[keep])


def silent(d: pd.DataFrame, col: str, now: pd.Timestamp) -> dict | None:
    """The channel's last value is more than ``SILENT_H`` behind the station's own last record."""
    t = pd.DatetimeIndex(d["time_utc"])
    t = t[t <= now]
    v = series(d, col, now, 400, qc=("ok", "suspect", "bad") if col == "hs_m" else ("ok", "suspect"))
    v = v[v.between(*HS_ALIVE_M)] if col == "hs_m" else v.dropna()
    if v.empty or t[-1] - v.index[-1] < pd.Timedelta(hours=SILENT_H):
        return None  # a channel without a value for over a year is not a news item
    return {"kind": "silent", "since": v.index[-1], "text": "no usable reading, although the station is reporting"}


def _run_start(v: pd.Series, min_h: int) -> pd.Timestamp | None:
    """Start of the flat run of at least ``min_h`` hours that the last value belongs to."""
    v = v.dropna()
    if v.empty or not flat_hours(v, min_h).iloc[-1]:
        return None
    differs = v.index[(v != v.iloc[-1]).to_numpy()]
    same = v if differs.empty else v[v.index > differs[-1]]
    return same.index[0]


def stuck(v: pd.Series, col: str, others: pd.DataFrame) -> dict | None:
    """``v`` and ``others`` (the other stations' same channel): the last days, on the hourly index."""
    if v.dropna().empty:
        return None
    last = v.dropna().iloc[-1]
    full = col == "rh_frac" and last >= RH_FULL
    if col == "hs_m" and last < STUCK_HS_MIN_M:
        return None
    start = _run_start(v, STUCK_FULL_RH_H if full else STUCK_H[col])
    if start is None:
        return None
    hours = (v.dropna().index[-1] - start) / pd.Timedelta(hours=1) + 1
    if full and hours < STUCK_RH_MIN_H:
        dry = others[others.index >= start].median(axis=1) < RH_DRY_OTHERS
        if dry.sum() < RH_DRY_H:
            return None
    shown = {"ta_k": f"{last - 273.15:.1f} °C", "rh_frac": f"{last * 100:.0f}%", "hs_m": f"{last * 100:.0f} cm"}[col]
    return {"kind": "stuck", "since": start, "text": f"exactly {shown} every hour"}


def jump(v: pd.Series, others: pd.DataFrame) -> dict | None:
    """The latest unexplained step of a snow-depth series that still stands: rise above ``JUMP_M`` or fall to bare
    ground within half a day, not shared by another depth sensor and not back within half of it since."""
    def step(s: pd.Series) -> tuple[pd.Series, pd.Series]:
        s = s.dropna()
        med = s.rolling("12h", min_periods=6).median()
        before = s.rolling("72h", min_periods=12).median()
        before.index = before.index + pd.Timedelta(hours=12)
        return med, before.reindex(med.index, method="ffill", tolerance=pd.Timedelta(hours=24))

    med, before = step(v)
    if med.dropna().empty:
        return None
    rise = med - before
    moved = (rise > JUMP_M) | ((rise < -JUMP_M) & (med < BARE_M))
    if not moved.any():
        return None
    shared = pd.Series(False, index=med.index)
    for k in others:
        o_med, o_before = step(others[k])
        o = (o_med - o_before).reindex(med.index, method="ffill", tolerance=pd.Timedelta(hours=6))
        o = pd.concat([o.rolling("24h").agg(how).where(rise > 0) if how == "max" else
                       o.rolling("24h").agg(how).where(rise <= 0) for how in ("max", "min")], axis=1).sum(axis=1)
        shared |= (o * rise.apply(lambda x: 1 if x > 0 else -1)) > JUMP_SHARED * rise.abs()
    now_level = med.dropna().iloc[-1]
    for t in moved.index[moved & ~shared]:  # oldest first: the step that began what still stands
        if abs(now_level - before[t]) > JUMP_M / 2 and abs(now_level - before[t]) > abs(rise[t]) / 2 \
                and (now_level - before[t]) * rise[t] > 0 and (med[t:].dropna() - before[t]).abs().min() > JUMP_M / 2:
            return {"kind": "jump", "since": t, "text": f"jumped from {before[t] * 100:.0f} to {now_level * 100:.0f} cm "
                                                        "and no other depth sensor shows it"}
    day = moved & ~shared & (moved.index > med.index[-1] - pd.Timedelta(hours=24))
    if day.any():  # stood at some hour since yesterday's check, and is over
        t = rise.abs().where(day).idxmax()
        return {"kind": "jump_over", "since": moved.index[day][0],
                "text": f"went from {before[t] * 100:.0f} to {med[t] * 100:.0f} cm and came back, and no other depth "
                        "sensor shows it"}
    return None


def own_height(v: pd.Series) -> dict | None:
    """The highest reading of the last days, repeated in the last 24 h and standing apart from the readings below it:
    the sensor's own height, not snow. New snow climbs through the depths below its top and then settles."""
    v = v.dropna()
    if v.empty:
        return None
    top = v.max()
    at_top = v >= top - OWN_TOL_M
    day = v.index[at_top & (v.index > v.index[-1] - pd.Timedelta(hours=24))]
    near = (~at_top & (v > top - OWN_BAND_M)).sum()
    if top < OWN_MIN_M or len(day) < OWN_MIN_N or near > OWN_NEAR_SHARE * at_top.sum():
        return None
    return {"kind": "own_height", "since": day[0],
            "text": f"read exactly {top * 100:.0f} cm {len(day)} times in the last day, well above its other readings, "
                    "which is probably its own height above the ground"}


def gauge(d: pd.DataFrame, now: pd.Timestamp) -> dict | None:
    """Station QC's stuck and runaway gauge rules on the record up to ``now``, hours of the last week."""
    t = pd.DatetimeIndex(d["time_utc"])
    w = d[(t <= now) & (t > now - pd.Timedelta(days=60))].reset_index(drop=True)
    if "psum_1h_mm" not in w or w.empty:
        return None
    base = w.copy()
    plausible = base["psum_1h_mm"].between(-0.5, 25) & (base["psum_1h_mm_qc"] != "missing")
    base.loc[plausible, "psum_1h_mm_qc"] = "ok"  # QC saw the whole record; decided again on the hours up to now
    recent = pd.DatetimeIndex(w["time_utc"]) > now - pd.Timedelta(days=GAUGE_RECENT_D)
    for kind, flags, text in (
            ("gauge_stuck", stuck_gauge_hours(base.set_index("time_utc")).to_numpy(),
             "added nothing while the snow got deeper"),
            ("gauge_runaway", runaway_gauge_hours(base).to_numpy(),
             "keeps adding precipitation while the snow does not get deeper")):
        if (flags & recent).any():
            i = len(flags) - 1 - flags[::-1].argmax()  # the last flagged hour, then back to its run's first
            first = i
            hours = pd.DatetimeIndex(w["time_utc"])
            for j in range(i, -1, -1):
                if flags[j]:
                    if hours[first] - hours[j] > pd.Timedelta(days=3):
                        break
                    first = j
            return {"kind": kind, "since": hours[first], "text": text}
    return None


def too_wet(rh: pd.Series, ta: pd.Series) -> dict | None:
    """Humidity (relative to water, as the sensors report it) above ice saturation in the hours colder than
    ``WET_COLD_K``: snow and frost take up what is above it, so at -15 °C a sound sensor tops out near 86%."""
    c = (ta - 273.15).where(ta < WET_COLD_K).reindex(rh.index)
    limit = np.exp(22.46 * c / (272.62 + c) - 17.62 * c / (243.12 + c))  # ice over water saturation pressure (Magnus)
    excess = (rh - limit).dropna()
    if len(excess) < WET_MIN_H or excess.quantile(0.75) <= WET_LIMIT:
        return None
    return {"kind": "too_wet", "since": excess.index[0],
            "text": f"in cold weather it often shows {excess.quantile(0.75) * 100:.0f} points or more above the "
                    f"most moisture air that cold can hold (last {WET_DAYS} days)"}


def daily_means(frames: dict[str, pd.DataFrame], col: str, now: pd.Timestamp) -> pd.DataFrame:
    """Station x day means (UTC days with at least 18 QC-ok hours) up to ``now``."""
    out = {}
    for k, d in frames.items():
        v = series(d, col, now, qc=("ok",))
        if v.notna().any():
            g = v.resample("D")
            out[k] = g.mean().where(g.count() >= 18)
    return pd.DataFrame(out).asfreq("D") if out else pd.DataFrame()


def offsets(means: pd.DataFrame, station: str) -> pd.DataFrame:
    """Per day (``window``, and ``recent`` over the last ``OFFSET_RECENT_D`` days): how far the station's ``OFFSET_DAYS``-day median difference to the other stations is from the same
    days of up to ``OFFSET_YEARS`` earlier years (median over years, then over stations). Each day uses only the days
    before it. Valleys and ridges differ by season (inversions), so the year, not the season before, is the yardstick."""
    diff = means.drop(columns=station).rsub(means[station], axis=0)
    w = diff.rolling(OFFSET_DAYS, min_periods=OFFSET_MIN_DAYS).median()
    past = [w.shift(365 * y) for y in range(1, OFFSET_YEARS + 1)]
    n = sum(p.notna().astype(int) for p in past)
    normal = pd.concat(past, keys=range(len(past))).groupby(level=1).median().where(n >= OFFSET_MIN_YEARS)
    out = {}
    for name, x in (("window", w), ("recent", diff.rolling(OFFSET_RECENT_D, min_periods=2).median())):
        r = x - normal
        out[name] = r.median(axis=1).where(r.notna().sum(axis=1) >= OFFSET_MIN_STATIONS)
    return pd.DataFrame(out)


def offset(means: pd.DataFrame, station: str, now: pd.Timestamp) -> dict | None:
    if station not in means:
        return None
    r = offsets(means, station)
    r = r[r.index > now - pd.Timedelta(days=3)].dropna()
    if r.empty:
        return None
    x, last = r["window"].iloc[-1], r["recent"].iloc[-1]
    if abs(x) <= OFFSET_LIMIT_K or last * x <= 0 or abs(last) < OFFSET_LIMIT_K / 2:
        return None
    size = f"{abs(x):.0f} °C {'warmer' if x > 0 else 'colder'}"
    return {"kind": "offset", "since": r.index[-1] - pd.Timedelta(days=OFFSET_DAYS - 1),
            "text": f"about {size} than usual for the time of year, compared with the other stations"}


def check(frames: dict[str, pd.DataFrame], sensors: list[tuple[str, str]], now: pd.Timestamp) -> list[dict]:
    """Findings for ``sensors`` (station, column) at ``now``. ``frames``: every station's QC'd record (``load_station``);
    those not in ``sensors`` only serve as the others to compare with."""
    out = []
    means = daily_means(frames, "ta_k", now) if any(col == "ta_k" for _, col in sensors) else pd.DataFrame()
    recent: dict[str, pd.DataFrame] = {}
    for station, col in sensors:
        d = frames.get(station)
        if d is None or d.empty or col not in d:
            continue
        t = pd.DatetimeIndex(d["time_utc"])
        t = t[t <= now]
        if t.empty or now - t[-1] > pd.Timedelta(hours=STALE_H):
            continue
        if col == "psum_1h_mm":
            f = silent(d, "pc_cum_mm" if "pc_cum_mm" in d else col, now) or gauge(d, now)
        else:
            if col not in recent:
                recent[col] = pd.DataFrame({k: series(x, col, now, JUMP_LOOKBACK_D) for k, x in frames.items()
                                            if col in x})
            others = recent[col].drop(columns=station)
            v = series(d, col, now, JUMP_LOOKBACK_D)
            f = silent(d, col, now) or stuck(v, col, others)
            if f and f["kind"] == "stuck":  # how long it has really read this, beyond the days compared
                f["since"] = _run_start(series(d, col, now, 400), STUCK_H[col])
            if f is None:
                f = jump(v, others) or own_height(v) if col == "hs_m" else offset(means, station, now) if col == "ta_k" else \
                    too_wet(v, series(d, "ta_k", now, WET_DAYS))
        if f:
            out.append({"station": station, "column": col, **f})
    return out


def plot_sensors(plots: dict) -> list[tuple[str, str]]:
    """(station, column) of every sensor a site plot reads (``SENSORS`` keys of its recipe), in config order."""
    out: list[tuple[str, str]] = []
    for p in plots.values():
        for var, col in SENSORS.items():
            out += [(st, col) for st in p.get(var) or [] if (st, col) not in out]
    return out


def finding_warning(f: dict, frames: dict[str, pd.DataFrame], plots: dict, now: pd.Timestamp) -> dict:
    """One finding as a status.json warning: what is wrong, since when, which plots read the sensor, and whether
    station QC already sets it aside. ``warning`` when a plot's first-choice sensor has a sudden fault that QC lets
    through, else ``info``."""
    from snowagent.ops.update import ROLES, STATION_NAMES, warning
    from snowagent.web.build import SITES

    station, col = f["station"], f["column"]
    var = next(k for k, c in SENSORS.items() if c == col)
    first, backup = [], []
    for plot, p in plots.items():
        srcs = p.get(var) or []
        if station in srcs:
            (first if srcs[0] == station else backup).append(SITES.get(plot, plot).split(" - ")[-1])
    used_by = [f"Supplies {ROLES[var]} at {' and '.join(first)}."] if first else []
    used_by += [f"Backs up {ROLES[var]} at {' and '.join(backup)}."] if backup else []
    qc = frames[station].loc[pd.DatetimeIndex(frames[station]["time_utc"]) > now - pd.Timedelta(hours=24)]
    aside = not (qc[col + "_qc"] == "ok").any()
    name = STATION_NAMES.get(station, station)
    span = "" if f["kind"] in SLOW else f" since {f['since']:%Y-%m-%d}"
    text = " ".join([f"{name} {LABEL[col]} {HEAD[f['kind']]}: {f['text']}{span}.", *used_by,
                     *(["Its readings are already left out."] if aside else [])])
    level = "warning" if first and not aside and f["kind"] not in NOTES else "info"
    return warning(level, f"sensor:{station}:{col}", text, station_id=station, kind=f["kind"],
                   since_utc=f["since"].isoformat())


def check_sensors(now: pd.Timestamp | None = None) -> dict:
    """The build step: load the stations the daily update collects, check the sensors the site's plots read, and
    return ``warnings`` (status.json layout), the count ``checked`` and ``summary_line`` for the daily report."""
    import yaml

    from snowagent.ingest.fts360 import load_station
    from snowagent.ops.update import plot_stations
    from snowagent.web.build import NEW_SITE_PLOTS, SITES, _cfg, _plot_cfg, station_loader

    now = now or pd.Timestamp.now(tz="UTC")
    if now.month not in CHECK_MONTHS:
        return {"checked": 0, "warnings": [], "summary_line": "Sensor check: off from June to September."}
    plots = {k: p for k, p in _cfg()["plots"].items() if k in SITES}
    with open("config/external_sources.yaml") as fh:
        loaders = dict.fromkeys(yaml.safe_load(fh)["fts360"]["stations"], load_station)
    loaders.update({k: loaders.get(k, load_station) for k in plot_stations(plots)})
    for plot in (pl for pl in NEW_SITE_PLOTS if pl in plots):  # their stations have tables of their own
        loaders.update({k: station_loader(_plot_cfg(plot)) for k in plot_stations({plot: plots[plot]})})
    frames = {k: d for k, d in ((k, load(k)) for k, load in loaders.items()) if not d.empty}
    sensors = plot_sensors(plots)
    warnings = [finding_warning(f, frames, plots, now) for f in check(frames, sensors, now)]
    line = f"Sensor check: {len(sensors)} sensors, " + (
        f"{len(warnings)} to look at: " + " ".join(w["message"] for w in warnings) if warnings else "nothing to report.")
    return {"checked": len(sensors), "warnings": warnings, "summary_line": line}
