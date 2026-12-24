"""Past winters' snow depth and ground-layer hardness by calendar day, for "how unusual is today" (ADR-747).

usage: python scripts/build_past_winters.py [--out web/research-data/past_winters.json] [--workers 4]

For every plot and every finished winter with station measurements (``web.build.STATION_SEASONS``), 1 November to
30 April: the plot's snow depth sensor (daily median of the despiked QC-ok readings, then a 3-day median) and the
hardness of the bottom fifth of the main model's profile (median of the 48 h to 18 UTC; the site's own run, restarted
from each pit). Winters
known only from reanalysis are left out: the model's packs there are too thin, so today would look too deep.
A sensor value that never changes for 60 readings is dropped, and the model's hardness from there to the end of that
winter, because the model follows the sensor. The live winter is never in the table.

Needs the station files and the ERA5 cache (``snowagent lab prepare``) and the observed profiles. About 4 minutes. Run it
again once a year when a winter is finished, and whenever ``config/site_main_model.json`` changes: the page leaves the
hardness line out while the table's model is not the one shown.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FIRST, LAST = (11, 1), (4, 30)
STUCK_READINGS = 60
STATIONS = {"goats_eye": "Sunshine Village", "simpson": "Simpson Lower", "bow_summit": "Bow Summit",
            "parker_ridge": "Big Bend", "tak_falls": "Bosworth Lower"}


def winter_days(y: int) -> pd.DatetimeIndex:
    """1 November to 30 April of the winter ``y``-``y+1`` (UTC), 29 February left out: always 181 days."""
    d = pd.date_range(f"{y}-{FIRST[0]:02d}-{FIRST[1]:02d}", f"{y + 1}-{LAST[0]:02d}-{LAST[1]:02d}", freq="D", tz="UTC")
    return d[~((d.month == 2) & (d.day == 29))]


def base_hardness(rows: list[list]) -> float | None:
    """Thickness-weighted hand hardness index (1 fist to 6 ice) of the bottom fifth of a site profile
    ([top_cm, bottom_cm, grain, hardness, ...]); None when under 60% of it has a hardness. ``web/unusual.js`` does the
    same for today's profile."""
    rows = [r for r in rows if r[0] > r[1]]
    if not rows:
        return None
    b = 0.2 * max(r[0] for r in rows)
    w = [(min(r[0], b) - r[1], r[3]) for r in rows if r[1] < b and r[3] is not None]
    thick = sum(a for a, _ in w)
    return sum(a * h for a, h in w) / thick if thick > 0.6 * b else None


def ground_hardness(nowcast: list[dict], pit_times: list[str], at: str) -> float | None:
    """Median ``base_hardness`` of the profiles of the 48 h up to ``at`` (time keys), not reaching back past the last
    pit: one redrawn layer boundary should not flip the call from one day to the next."""
    t1 = pd.Timestamp(at + ":00")
    last = max((pd.Timestamp(p) for p in pit_times if pd.Timestamp(p) <= t1), default=pd.Timestamp(0))
    t0 = max(t1 - pd.Timedelta(hours=48), last)
    v = [base_hardness(p["L"]) for p in nowcast if t0 <= pd.Timestamp(p["t"] + ":00") <= t1]
    v = [x for x in v if x is not None]
    return float(np.median(v)) if v else None


def drop_stuck(hs: pd.Series, n: int = STUCK_READINGS) -> tuple[pd.Series, list[pd.Timestamp]]:
    """``hs`` (m, hourly) without runs of ``n`` or more equal readings of 5 cm or more, and when those runs start."""
    v = hs.round(3)
    run = (v.diff() != 0).cumsum()
    stuck = (run.map(run.value_counts()) >= n) & (v >= 0.05)
    return hs[~stuck], list(hs[stuck].groupby(run[stuck]).apply(lambda s: s.index[0]))


def daily_depth(hs: pd.Series, days: pd.DatetimeIndex) -> pd.Series:
    """Daily median depth (cm) on ``days``, smoothed by a centred 3-day median so one bad day can't stand out."""
    if hs.empty:
        return pd.Series(np.nan, index=days)
    d = hs.resample("D").median().rolling(3, center=True, min_periods=1).median().mul(100)
    counts = hs.resample("D").count()
    return d.where(counts >= 6).reindex(days)


def one_winter(job: tuple[str, int]) -> tuple[str, int, list, list]:
    from snowagent.baseline.snow_depth import observed_snow_depth
    from snowagent.lab.agents.snowpack import despike_hs
    from snowagent.ops import main_model as mm
    from snowagent.web.build import _plot_cfg, station_loader

    plot, y = job
    days = winter_days(y)
    cfg = _plot_cfg(plot)
    hs = observed_snow_depth(cfg["plots"][plot].get("hs_check", []), station_loader(cfg))
    hs = hs[(hs.index >= days[0]) & (hs.index < days[-1] + pd.Timedelta(days=1))]
    hs, stuck = drop_stuck(hs)
    # the despiking expects a bare start; here the series starts in winter, so it starts from the first days' depth
    depth = daily_depth(despike_hs(hs, seed_m=float(hs.iloc[:48].median())) if len(hs) else hs, days)
    run = mm.run_main_season(plot, y, mm.load_main())
    pits = [p["t"] for p in run["restarts"]["pits"]]
    by_day: dict[str, list[dict]] = {}
    for p in run["nowcast"]:
        by_day.setdefault(p["t"][:10], []).append(p)
    hard = []
    for d in days:
        near = [p for k in range(3) for p in by_day.get(f"{d - pd.Timedelta(days=k):%Y-%m-%d}", [])]
        hard.append(None if stuck and d >= stuck[0].floor("D") else ground_hardness(near, pits, f"{d:%Y-%m-%d}T18"))
    return plot, y, [None if pd.isna(v) else round(float(v)) for v in depth], [
        None if v is None else round(v, 2) for v in hard]


def main() -> None:
    from snowagent.ops import main_model as mm
    from snowagent.web.build import STATION_SEASONS

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ROOT / "web" / "research-data" / "past_winters.json")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    now = pd.Timestamp.now(tz="UTC")
    done = now.year - (1 if now.month >= 7 else 2)  # the last winter that has ended (its season ends 30 June)
    jobs = [(p, y) for p, ys in STATION_SEASONS.items() for y in ys if y <= done]
    plots: dict[str, dict] = {p: {"station": STATIONS[p], "winters": {}} for p in STATION_SEASONS}
    with ProcessPoolExecutor(a.workers) as ex:
        for plot, y, depth, hard in ex.map(one_winter, jobs):
            plots[plot]["winters"][f"{y}-{(y + 1) % 100:02d}"] = {"depth_cm": depth, "base_hardness": hard}
    doc = {"schema": "past-winters/1", "adr": "ADR-747", "built_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "model": mm.load_main().checked_genome().agent_id, "first_day": f"{FIRST[0]:02d}-{FIRST[1]:02d}",
           "days": len(winter_days(2020)), "plots": plots}
    a.out.write_text(json.dumps(doc, separators=(",", ":")) + "\n")
    print(a.out, a.out.stat().st_size, {p: len(v["winters"]) for p, v in plots.items()})


if __name__ == "__main__":
    main()
