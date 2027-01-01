"""Daily run of the main snowpack model at the named regional spots for the live season (ADR-201).

Research preview for the region page, not yet checked against pits. Each day:

1. ``fetch_region_gfs``: GFS 0.25 deg at every spot (config/region_named_columns.json) for each 00 UTC run of the
   live season that is missing (leads 0-24 h every 3 h; the newest run to ``forecast_hours``). The extracts stay in
   ``gfs_dir`` (data/interim, not archived): the public AWS archive keeps every run, so a fresh container re-extracts
   them (about 5 s per lead for all spots).
2. ``build_region_live``: at each spot the season so far from the GFS day-1 composite (leads 1-24 h of each run, an
   earlier run's longer leads where one is missing; ADR-033), moved to the spot's height, then the newest run's
   forecast to ``forecast_hours``. The forcing is tilted onto the spot's slope with its horizon (its stored 30 m
   terrain unit), and the main model runs from the season start with the region settings of config/region_live.yaml.
   Nothing is written back: every day reruns the season from the start (Principle 4).

Output (``out_dir``): ``index.json`` (spots, settings, traceability) and ``spots.json.gz`` with, per spot, the daily
snow depth, a profile every 7 days and at the last nowcast hour, the forecast profiles at +24/+48/+72 h, each layer
``[thickness cm, grain, SK38-CCL]`` bottom to top (ADR-1001; null for the top element and where the ski sinks in), and
the weakest layer (``ccl``: [lowest SK38-CCL, depth cm of its top]; under 1 = a skier could initiate an avalanche).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import math
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

log = logging.getLogger(__name__)
CONFIG = Path("config/region_live.yaml")
SPOTS = Path("config/region_named_columns.json")
LABEL = ("This winter's forecast run, not checked (the set-up was checked once on three held-back winters). Research "
         "preview of the main snowpack model at named spots in Banff, Yoho and Kootenay "
         "from HRDPS and RDPS forecast weather. Each day the forecast snowfall is re-matched half-way to the six "
         "station sensors so far this winter (Big Bend's scaled 1.3x to the Parker Ridge plot's depth); spots can still run short or deep for a day or two after "
         "a storm, most of all near Bosworth. Decision support only, not an avalanche forecast.")
FORMAT = "region-live-1"
DEEP_SLAB_FILE = "deep_slab.json"  # the regional deep slab reading for the deep slab page (ADR-255)
ARCHIVE = Path("archive/region_live")  # write-once daily records, one folder per season (ADR-262, ADR-263, ADR-470)
NOWCAST_LEADS = list(range(0, 25, 3))


def settings(path: Path = CONFIG) -> dict:
    return yaml.safe_load(Path(path).read_text())


def spots(path: Path = SPOTS) -> list[dict]:
    return json.loads(Path(path).read_text())


def check_spots(cfg: dict | None = None) -> list[dict]:
    """The snow-depth stations as extra flat, sheltered spots run with the same settings, so each day's model depth
    can be set beside the station's own sensor (a running check, not a tuning input)."""
    from snowagent.terrain.units import site_unit

    cfg = cfg or settings()
    out = []
    for st, (lat, lon) in cfg["station_location"].items():
        z = float(cfg["station_elevation_m"][st])
        u = site_unit(f"station-{st}", "region", "flat-open-v1", lat, lon, z)
        out.append({"id": f"station-{st}", "name": st.replace("_", " "), "kind": "station", "park": None,
                    "lat": lat, "lon": lon, "elev_m": z, "station": st, "tree_share": 1.0, "aspect": None,
                    "steep": None, "unit": json.loads(u.model_dump_json())})
    return out


def station_depth(st: str, start: pd.Timestamp, end: pd.Timestamp) -> dict[str, float]:
    """Daily mean measured snow depth (cm) of a station from the site's FTS360 files, {} without readings."""
    from snowagent.baseline.snow_depth import observed_snow_depth

    try:
        hs = observed_snow_depth([st])
    except Exception:  # noqa: BLE001 - no station files in this checkout
        return {}
    if hs.empty:
        return {}
    d = hs[(hs.index >= start) & (hs.index <= end)].resample("D").mean().dropna()
    return {str(k.date()): round(float(v) * 100, 1) for k, v in d.items()}


def depth_scale(st: str, cfg: dict) -> float:
    """Factor from a station's depth sensor to the depth the spots are matched to (ADR-289): Big Bend's sensor
    stands where the snow is about 1.3 times shallower than at the Parker Ridge plot 3 km away (the main model's
    ``sensor_scale_park``, ADR-181), so its readings are scaled before the check and the daily re-match."""
    return float((cfg.get("station_depth_scale") or {}).get(st, 1.0))


def scaled_depth(obs: dict[str, float], st: str, cfg: dict) -> dict[str, float]:
    f = depth_scale(st, cfg)
    return obs if f == 1.0 else {k: round(v * f, 1) for k, v in obs.items()}


def live_spot(spot: dict, cfg: dict) -> dict:
    """The spot as the daily run uses it (ADR-289): a spot whose ``live_station`` is configured takes that station's
    snowfall boost, distance and wetness for this winter's run. The north-end spots near Parker Ridge are matched to
    the Big Bend sensor 1-9 km away rather than to Bow Summit 67-73 km away; the past-winter map keeps Bow Summit
    (no Big Bend record before 2019)."""
    ls = spot.get("live_station")
    if not ls or ls not in cfg["station_boost"]:
        return spot
    return spot | {"station": ls, "station_km": spot.get("live_station_km", spot.get("station_km")),
                   "wetness": spot.get("live_wetness", 1.0), "station_elev_m": cfg["station_elevation_m"][ls]}


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) * 111.2, (a[1] - b[1]) * 111.2 * math.cos(math.radians(a[0])))


def spot_boost(spot: dict, cfg: dict, source: str = "gfs") -> float:
    """Total snowfall factor on ``source`` ("gfs" or "rdps") precipitation at the spot (before the model's own Bow
    factor is divided out). ``wetness`` (spot file, ADR-209): how much wetter than its station the spot is by CaSR's
    winter precipitation relative to ERA5's, 1 to 1.5; scales the station's boost."""
    st = spot["station"]
    ratios = cfg[f"{source}_ratio"]
    ratio_st = st if st in ratios else min(
        ratios, key=lambda k: _km(cfg["station_location"][st], cfg["station_location"][k]))
    up = max(float(spot["elev_m"]) - float(cfg["station_elevation_m"][st]), 0.0)
    r = float(ratios[ratio_st])
    b = float(cfg["station_boost"][st]) * float(spot.get("wetness", 1.0)) * r
    v = cfg.get("valley") or {}  # ADR-210: less snowfall on valley floors near a station (an ERA5-boost amount)
    if v and float(spot.get("station_km", 0.0)) <= float(v["max_station_km"]):
        cut = float(v["per_100m"]) * max(float(v["below_m"]) - float(spot["elev_m"]), 0.0) / 100.0
        b = max(b - cut * r, float(v["min_boost"]) * r)
    return b + float(cfg["boost_per_100m_above_station"]) * up / 100.0


def spot_genes(spot: dict, cfg: dict) -> dict:
    g = dict(cfg.get("genes") or {})
    if float(spot.get("tree_share", 1.0)) < float(cfg["open_slope_tree_share"]):
        g |= cfg["open_slope_genes"]
    return g


# ------------------------------------------------------------------------------------------------------- fetch
def _runs(season_start: pd.Timestamp, now: pd.Timestamp) -> list[pd.Timestamp]:
    last = now.floor("D") if now.hour >= 5 else now.floor("D") - pd.Timedelta(days=1)  # 00 UTC complete ~04:30
    return list(pd.date_range(season_start.floor("D") - pd.Timedelta(days=1), last, freq="D"))


def fetch_region_gfs(season_start: pd.Timestamp, now: pd.Timestamp | None = None, cfg: dict | None = None,
                     workers: int = 4, extract=None) -> dict:
    """Extract the missing GFS runs of the live season at the spots; returns the runs added and those that failed
    (retried at the next fetch)."""
    from snowagent.ingest.gfs_archive import run_complete, write_run

    if extract is None:
        from snowagent.ingest.gfs_archive import extract_run as extract
    cfg = cfg or settings()
    now = now or pd.Timestamp.now(tz="UTC")
    out = Path(cfg["gfs_dir"])
    pts = {s["id"]: (float(s["lat"]), float(s["lon"])) for s in spots() + check_spots(cfg)}
    runs = _runs(season_start, now)
    fc = int(cfg["forecast_hours"])
    jobs = []
    for i, run in enumerate(runs):
        max_lead = fc if i >= len(runs) - 3 else 24  # the newest runs serve the forecast (and fallbacks)
        if not run_complete(out / f"gfs_{run:%Y%m%d%H}.csv", pts, max_lead):
            jobs.append((run, list(range(0, max_lead + 1, 3))))

    def one(job):
        run, leads = job
        from snowagent.ops.update import _retrying_gfs_reads

        try:
            with _retrying_gfs_reads():
                rows, prov = extract(run.to_pydatetime(), leads, pts)
            write_run(rows, prov, out, run.to_pydatetime())
            return f"{run:%Y-%m-%d}", None
        except Exception as exc:  # noqa: BLE001 - retried at the next fetch
            return f"{run:%Y-%m-%d}", f"{type(exc).__name__}: {str(exc)[:120]}"

    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, jobs))
    failed = [f"{d}: {e}" for d, e in res if e]
    return {"runs_added": [d for d, e in res if not e], "failed": failed, "spots": len(pts),
            "warnings": [{"level": "info", "source": "region:gfs", "message": f"Region GFS run {f}; retried at the "
                          "next fetch"} for f in failed]}


def _restore_weather(source: str, runs: list, out: Path, cfg: dict) -> tuple[list[str], list[str]]:
    """ADR-514: copy kept runs back where an extract is missing (older runs are gone from the Datamart)."""
    from snowagent.ops import region_weather as rw

    done, errors = [], []
    if not cfg.get("weather_archive"):
        return done, errors
    for run in runs:
        try:
            if rw.restore(source, run, out, Path(cfg["weather_archive"])):
                done.append(f"{run:%Y-%m-%d}")
        except Exception as exc:  # noqa: BLE001 - that run is fetched again, or left to the coarser source
            errors.append(f"{run:%Y-%m-%d} not restored: {type(exc).__name__}: {str(exc)[:120]}")
    return done, errors


def _keep_weather(source: str, needed: dict, out: Path, pts: dict, cfg: dict, complete) -> tuple[list[str], list[str]]:
    """ADR-514: keep every extract that reaches the lead asked of it (``needed``: run -> hours), once."""
    from snowagent.ops import region_weather as rw

    done, errors = [], []
    if not cfg.get("weather_archive"):
        return done, errors
    for run, max_lead in needed.items():
        path = out / f"{source}_{run:%Y%m%d%H}.csv"
        try:
            if complete(path, pts, max_lead) and rw.keep(source, run, out, Path(cfg["weather_archive"])):
                done.append(f"{run:%Y-%m-%d}")
        except Exception as exc:  # noqa: BLE001 - a warning; the map does not depend on the copy
            errors.append(f"{run:%Y-%m-%d} not kept: {type(exc).__name__}: {str(exc)[:120]}")
    return done, errors


def _weather_warnings(source: str, errors: list[str]) -> list[dict]:
    return [{"level": "warning", "source": f"region:{source}", "message": f"Region {source.upper()} weather {e}"}
            for e in errors]


def fetch_region_rdps(season_start: pd.Timestamp, now: pd.Timestamp | None = None, cfg: dict | None = None,
                      workers: int = 2, extract=None) -> dict:
    """Extract the missing RDPS runs (ADR-205) at the spots: leads 0-24 h every 3 h for each 00 UTC run still on the
    Datamart (about 7 weeks), the newest three to ``forecast_hours``. A run no longer published is skipped (the
    season start before the oldest kept run falls back to GFS); a run not yet complete is retried next time."""
    from snowagent.ops import rdps

    extract = extract or rdps.extract_run
    cfg = cfg or settings()
    now = now or pd.Timestamp.now(tz="UTC")
    out = Path(cfg["rdps_dir"])
    pts = {s["id"]: (float(s["lat"]), float(s["lon"])) for s in spots() + check_spots(cfg)}
    season = _runs(season_start, now)
    restored, errors = _restore_weather("rdps", season, out, cfg)
    runs = [r for r in season if r >= now.floor("D") - pd.Timedelta(days=50)]
    fc = int(cfg["forecast_hours"])
    jobs = []
    for i, run in enumerate(runs):
        max_lead = fc if i >= len(runs) - 3 else 24
        if not rdps.run_complete(rdps.run_path(run, out), pts, max_lead):
            jobs.append((run, list(range(0, max_lead + 1, 3))))

    def one(job):
        run, leads = job
        try:
            rows, prov = extract(run.to_pydatetime(), leads, pts)
            if not prov:
                return f"{run:%Y-%m-%d}", "not published"
            rdps.write_run(rows, prov, out, run.to_pydatetime())
            return f"{run:%Y-%m-%d}", None
        except Exception as exc:  # noqa: BLE001 - retried at the next fetch
            return f"{run:%Y-%m-%d}", f"{type(exc).__name__}: {str(exc)[:120]}"

    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, jobs))
    failed = [f"{d}: {e}" for d, e in res if e and e != "not published"]
    needed = {r: fc if r in runs[-3:] else 24 for r in season}
    kept, keep_errors = _keep_weather("rdps", needed, out, pts, cfg, rdps.run_complete)
    return {"runs_added": [d for d, e in res if not e], "failed": failed, "spots": len(pts),
            "not_published": [d for d, e in res if e == "not published"], "kept": kept, "restored": restored,
            "warnings": [{"level": "info", "source": "region:rdps", "message": f"Region RDPS run {f}; retried at "
                          "the next fetch"} for f in failed] + _weather_warnings("rdps", errors + keep_errors)}


def fetch_region_hrdps(season_start: pd.Timestamp, now: pd.Timestamp | None = None, cfg: dict | None = None,
                       workers: int = 2, extract=None) -> dict:
    """HRDPS 2.5 km at the spots (ADR-221), for the day-1 nowcast: leads 0-24 h every 3 h for each 00 UTC run still
    on the Datamart (about 7 weeks). Same files and layout as RDPS; a run not yet complete is retried next time."""
    from snowagent.ops import hrdps

    def default_extract(run, leads, points):
        return hrdps.extract_run(run, points, max(leads), hrdps.WORKERS, leads=leads)

    extract = extract or default_extract
    cfg = cfg or settings()
    if not cfg.get("hrdps_dir"):
        return {"runs_added": [], "failed": [], "warnings": []}
    now = now or pd.Timestamp.now(tz="UTC")
    out = Path(cfg["hrdps_dir"])
    pts = {s["id"]: (float(s["lat"]), float(s["lon"])) for s in spots() + check_spots(cfg)}
    season = _runs(season_start, now)
    restored, errors = _restore_weather("hrdps", season, out, cfg)
    runs = [r for r in season if r >= now.floor("D") - pd.Timedelta(days=50)]
    leads = list(range(0, 25, 3))
    jobs = [r for r in runs if not hrdps.run_complete(out / f"hrdps_{r:%Y%m%d%H}.csv", pts, 24)]

    def one(run):
        try:
            rows, prov = extract(run.to_pydatetime(), leads, pts)
            if not prov or not rows:
                return f"{run:%Y-%m-%d}", "not published"
            hrdps.write_run(rows, prov, out, run.to_pydatetime(), prefix="hrdps")
            return f"{run:%Y-%m-%d}", None
        except Exception as exc:  # noqa: BLE001 - retried at the next fetch
            return f"{run:%Y-%m-%d}", f"{type(exc).__name__}: {str(exc)[:120]}"

    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, jobs))
    failed = [f"{d}: {e}" for d, e in res if e and e != "not published"]
    kept, keep_errors = _keep_weather("hrdps", dict.fromkeys(season, 24), out, pts, cfg, hrdps.run_complete)
    weather = _weather_warnings("hrdps", errors + keep_errors)
    return {"runs_added": [d for d, e in res if not e], "failed": failed, "spots": len(pts),
            "not_published": [d for d, e in res if e == "not published"], "kept": kept, "restored": restored,
            "warnings": weather + [{"level": "info", "source": "region:hrdps", "message": f"Region HRDPS run {f}; "
                                    "retried at the next fetch"} for f in failed]}


def _rdps_runs(rdps_dir: Path, prefix: str = "rdps") -> list[tuple[pd.Timestamp, Path]]:
    n = len(prefix) + 1
    return [(pd.Timestamp(datetime.strptime(f.stem[n:], "%Y%m%d%H"), tz="UTC"), f)
            for f in sorted(Path(rdps_dir).glob(f"{prefix}_*.csv"))]


def _rdps_hourly(f: Path, point: str):
    from snowagent.ops.rdps import rdps_hourly

    try:
        return rdps_hourly(pd.read_csv(f), point)
    except (KeyError, IndexError, ValueError):
        return None, float("nan")


def _rdps_nowcast(rdps_dir: Path, point: str, lat: float, lon: float, unit, start, end,
                  prefix: str = "rdps") -> pd.DataFrame | None:
    """RDPS (or HRDPS, ``prefix``) day-1 composite at the spot (hours 1-24 of each run; a missing day stays empty
    for the coarser source to fill), moved to the spot's height and slope."""
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing

    parts, elev = [], None
    for run, f in _rdps_runs(rdps_dir, prefix):
        h, e = _rdps_hourly(f, point)
        if h is None:
            continue
        h = h[(h.index > run) & (h.index <= run + pd.Timedelta(hours=24))].dropna()
        if len(h):
            parts.append(h)
            elev = e
    if not parts:
        return None
    hh = pd.concat(parts)
    hh = hh[~hh.index.duplicated(keep="last")]
    hh = hh[(hh.index >= start) & (hh.index <= end)]
    if hh.empty:
        return None
    return build_unit_forcing(hh, lat, lon, elev, unit, ForcingConfig()).smet


# ------------------------------------------------------------------------------------------------------- build
def _forecast_hourly(run: pd.Timestamp, point: str, gfs_dir: Path):
    from snowagent.forecast.gfs_point import gfs_hourly
    from snowagent.weather.sources import gfs_run_path

    f = gfs_run_path(run, gfs_dir)
    if not f.exists():
        return None, float("nan")
    return gfs_hourly(pd.read_csv(f), point)


def _layers(col) -> tuple[list, list | None]:
    """The column's layers bottom first, [cm, grain, SK38-CCL or None] (ADR-1001), and the lowest value with the depth
    (cm) of its layer's top."""
    from snowagent.lab.services.sk38_ccl import column_sk38_ccl, weakest

    lay: list[list] = [[round(float(col.dz[k]) * 100, 1), col.cls[k]] for k in range(len(col))]
    if not lay:
        return lay, None
    v = column_sk38_ccl(col)  # surface first
    for k, x in enumerate(v[::-1]):
        lay[k].append(None if not np.isfinite(x) else round(float(x), 2))
    low = weakest(v, np.asarray(col.dz, dtype=float)[::-1])
    return lay, None if low is None else [round(low[0], 2), round(low[1] * 100, 1)]


SURFACE_FROM = "10-01"  # ADR-341: day surfaces are tracked from 1 October of the season


def day_surfaces(col, t: pd.Timestamp, d0: pd.Timestamp) -> list[float | None]:
    """ADR-341: how far below the snow surface at ``t`` each past day's surface now lies (cm), one value per UTC day
    from ``d0`` to the day before ``t``'s. A day's surface is the top of the snow that was there at the end of that
    day: the depth of the first element, from the surface down, whose snow is older than that (each element's age,
    mass-weighted when elements merge). Days before the first snow lie on the ground (the whole snow depth); None
    when there is no snow at ``t``. It lets the page find a dated layer (such as surface hoar people reported)
    in any spot's profile without the model keeping it."""
    n = int((t.normalize() - d0) / pd.Timedelta(days=1))
    if n <= 0:
        return []
    if not len(col):
        return [None] * n
    dz = np.asarray(col.dz, dtype=float)[::-1] * 100.0  # surface first
    born = (t - pd.to_timedelta(np.asarray(col.age, dtype=float)[::-1], unit="h"))  # when each element's snow fell
    above = np.concatenate([[0.0], np.cumsum(dz)])
    out = []
    for k in range(n):
        end_k = d0 + pd.Timedelta(days=k + 1)
        j = next((i for i in range(len(dz)) if born[i] <= end_k), len(dz))
        out.append(round(float(above[j]), 1))
    return out


@dataclass(frozen=True)
class SpotWeather:
    """The season's hourly weather on a spot's slope, before any snowfall factor (``spot_weather``)."""

    smet: pd.DataFrame
    src: pd.Series  # each hour's source: "hrdps", "rdps" or "gfs"
    end: pd.Timestamp  # the last nowcast hour
    fc_end: pd.Timestamp  # the last forecast hour
    issue: pd.Timestamp  # the forecast's run
    fc_src: str


def spot_weather(spot: dict, y: int, now: pd.Timestamp, cfg: dict) -> SpotWeather:
    """The spot's weather for season ``y`` up to ``now`` and the newest forecast. It does not depend on the snowfall
    factors, so the station check reads it once for all of them (``anchor_hrdps``)."""
    from snowagent.baseline.assemble import assemble
    from snowagent.contracts import TerrainUnit
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
    from snowagent.web.build import season_start

    gfs_dir = Path(cfg["gfs_dir"])
    lat, lon, elev = float(spot["lat"]), float(spot["lon"]), float(spot["elev_m"])
    start = season_start(y)
    runs = sorted(gfs_dir.glob("gfs_*.csv"))
    if not runs:
        raise FileNotFoundError(f"no region GFS runs in {gfs_dir}")
    newest = pd.Timestamp(datetime.strptime(runs[-1].stem[4:], "%Y%m%d%H"), tz="UTC")
    end = min(now.floor("h"), newest + pd.Timedelta(hours=24))
    p = {"lat": lat, "lon": lon, "elevation_m": elev, "gfs_point": spot["id"]}
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
        yaml.safe_dump({"plots": {"spot": p}, "station_elevation_m": {}}, fh)
        cfg_path = Path(fh.name)
    try:
        pf = assemble("spot", str(start - pd.Timedelta(hours=6)), str(end), cfg_path=cfg_path,
                      era5_only={"method": "constant", "ta_offset_k": 0.0, "psum_ratio": 1.0},
                      reanalysis="gfs_day1", gfs_fallback_days=2, gfs_dir=gfs_dir)
    finally:
        cfg_path.unlink()
    complete = pf.data.notna().all(axis=1)
    if not complete.all():  # stop at the first hour with no run to take it from
        end = complete[~complete].index[0] - pd.Timedelta(hours=1)
        pf.data = pf.data[:end]
    unit = TerrainUnit(**spot["unit"])
    smet = build_unit_forcing(pf.data, lat, lon, elev, unit, ForcingConfig()).smet
    smet = smet[(smet.index >= start) & (smet.index <= end)]
    src = pd.Series("gfs", index=smet.index)
    rdps_dir = Path(cfg["rdps_dir"]) if cfg.get("rdps_dir") else None
    if rdps_dir is not None:  # RDPS where it has the hour (ADR-205), GFS before the oldest RDPS run kept
        rs = _rdps_nowcast(rdps_dir, spot["id"], lat, lon, unit, start, end)
        if rs is not None:
            rs = rs.dropna(subset=["TA", "RH", "ISWR", "PSUM"]).reindex(columns=smet.columns)
            rs = rs[rs.index.isin(smet.index)]
            smet.loc[rs.index] = rs
            src.loc[rs.index] = "rdps"
    hrdps_dir = Path(cfg["hrdps_dir"]) if cfg.get("hrdps_dir") else None
    if hrdps_dir is not None:  # HRDPS 2.5 km where it has the hour (ADR-221), RDPS / GFS elsewhere
        hs_ = _rdps_nowcast(hrdps_dir, spot["id"], lat, lon, unit, start, end, prefix="hrdps")
        if hs_ is not None:
            hs_ = hs_.dropna(subset=["TA", "RH", "ISWR", "PSUM"]).reindex(columns=smet.columns)
            hs_ = hs_[hs_.index.isin(smet.index)]
            smet.loc[hs_.index] = hs_
            src.loc[hs_.index] = "hrdps"
    fc_h = int(cfg["forecast_hours"])
    fcg, fce = _forecast_hourly(newest, spot["id"], gfs_dir)
    issue, fc_src = newest, "gfs"
    if rdps_dir is not None:
        rr = _rdps_runs(rdps_dir)
        if rr and rr[-1][0] >= newest:  # the newest RDPS run, when it is at least as new as GFS
            fr, fe = _rdps_hourly(rr[-1][1], spot["id"])
            if fr is not None and len(fr.dropna()):
                fcg, fce, issue, fc_src = fr, fe, rr[-1][0], "rdps"
    fc_end = end
    if fcg is not None:
        fcg = fcg[(fcg.index > end) & (fcg.index <= end + pd.Timedelta(hours=fc_h))].dropna()
        if len(fcg):
            fsm = build_unit_forcing(fcg, lat, lon, fce, unit, ForcingConfig()).smet
            fsm = fsm[fsm.index > end]
            smet = pd.concat([smet, fsm])
            src = pd.concat([src, pd.Series(fc_src, index=fsm.index)])
            fc_end = smet.index[-1]
    smet = smet.dropna(subset=["TA", "RH", "ISWR"])
    return SpotWeather(smet, src.reindex(smet.index), end, fc_end, issue, fc_src)


def run_spot(spot: dict, y: int, now: pd.Timestamp, cfg: dict, weather: SpotWeather | None = None) -> dict:
    """The main model at one spot for season ``y`` up to ``now`` and the newest forecast. ``weather``: the spot's
    ``spot_weather`` when the caller has it already."""
    from snowagent.lab.agents import fastcol
    from snowagent.lab.agents.column import Forcing
    from snowagent.ops.main_model import load_main, model_parts

    model = load_main()
    genome = model.checked_genome()
    g, new_ext, _ = model_parts(genome)
    g.update(spot_genes(spot, cfg))
    w = weather or spot_weather(spot, y, now, cfg)
    smet, src, end, fc_end, issue, fc_src = w.smet, w.src, w.end, w.fc_end, w.issue, w.fc_src
    elev, fc_h = float(spot["elev_m"]), int(cfg["forecast_hours"])
    boosts = {s: spot_boost(spot, cfg, s) for s in ("gfs", "rdps", "hrdps") if f"{s}_ratio" in cfg}
    mult = src.map(boosts).to_numpy(dtype=float)
    boost = boosts["gfs"]
    bow = float(g.get("col_precip_mult_bow", 1.0))  # the model's own factor at the stand-in plot code
    idx = smet.index
    lw = smet["ILWR"].ffill().bfill().to_numpy(dtype=float)
    wx = Forcing(t=((idx - idx[0]) / pd.Timedelta(hours=1)).to_numpy(dtype=float),
                 ta=smet["TA"].to_numpy(dtype=float) - 273.15, rh=smet["RH"].to_numpy(dtype=float),
                 vw=smet["VW"].to_numpy(dtype=float), sw=smet["ISWR"].to_numpy(dtype=float), lw=lw,
                 psum=np.nan_to_num(smet["PSUM"].to_numpy(dtype=float)).clip(min=0.0) * mult / bow,
                 measured=np.ones(len(idx), dtype=bool), hs=None,
                 dw=smet["DW"].to_numpy(dtype=float) if "DW" in smet else None)
    weekly = set(pd.date_range(pd.Timestamp(f"{y}-11-01 18:00", tz="UTC"), end, freq="7D"))
    want = weekly | {end, fc_end} | {end + pd.Timedelta(hours=h) for h in (24, 48, 72) if h <= fc_h}
    profiles, ccl, forecast, surfaces = {}, {}, {}, {}
    d0 = pd.Timestamp(f"{y}-{SURFACE_FROM}", tz="UTC")
    from snowagent.ops.main_model import site_rows
    from snowagent.web import deep_slab  # deep slab flags at the steep high spots (ADR-255, experimental)

    slab = {"days": {}, "forecast": {}} if deep_slab.region_spot(spot) else None
    from snowagent.web import sk38_series  # SK38-CCL by day and layer for its research page (ADR-1025)

    sk_from, sk_days = pd.Timestamp(f"{y}-11-01", tz="UTC"), {}
    read = [i for i, t in enumerate(idx) if t in want or (t.hour == sk38_series.DAY_HOUR and (slab is not None or t >= sk_from))]
    hs, cols = fastcol.run_at(wx, None, g, new_ext, "VIRT", float(wx.t[-1]), read)  # ADR-750: compiled, same numbers
    for col, i in cols:
        t = idx[i]
        if slab is not None and t.hour == 18:
            v = deep_slab.region_day(site_rows(col, g, None), col.hs * 100.0, wx, i, g) if len(col) else None
            if v:
                slab["days" if t <= end else "forecast"][t.strftime("%Y-%m-%d")] = v
        if t.hour == sk38_series.DAY_HOUR and t >= sk_from and len(col):
            dk = t.strftime("%Y-%m-%d")
            sk_days[dk] = sk38_series.day(dk, col.hs * 100, sk38_series.column_layers(col), t > end)
        if t in want:
            lay, low = _layers(col)
            if t <= end:
                key = t.strftime("%Y-%m-%d") if t != end else t.strftime("%Y-%m-%dT%H")
                profiles[key] = lay
                surfaces[key] = day_surfaces(col, t, d0)
                if low:
                    ccl[key] = low
            else:
                forecast[f"+{int((t - end) / pd.Timedelta(hours=1))}h"] = {"t": t.strftime("%Y-%m-%dT%H"),
                                                                           "hs_cm": round(col.hs * 100, 1),
                                                                           "layers": lay, "ccl": low}
    inst = None  # our own instability measure (ADR-883, experimental): once more with the past-winter check's settings
    if deep_slab.region_spot(spot):
        from snowagent.ops import instability

        try:
            g3, ext3, _ = model_parts(genome)
            g3.update(instability.check_genes(spot))
            locked = json.loads(instability.LOCKED.read_text())
            wx3 = replace(wx, vw=instability.past_wind(wx.vw, json.loads(instability.TAB.read_text())))
            days = [i for i, t in enumerate(idx) if t.hour == 18 and t.month in instability.MONTHS]
            inst = {"days": {}, "forecast": {}}
            for col, i in fastcol.run_at(wx3, None, g3, ext3, "VIRT", float(wx.t[-1]), days)[1] if days else []:
                v = instability.read_spot(col, g3, wx3, i, locked)
                if v:
                    inst["days" if idx[i] <= end else "forecast"][idx[i].strftime("%Y-%m-%d")] = v
        except Exception as e:  # noqa: BLE001 - a display extra: the spot still publishes without it
            inst = None
            log.warning("%s: no instability reading (%s: %s)", spot["id"], type(e).__name__, e)
    d = pd.Series(hs, index=idx)
    daily = d[:end].resample("D").mean()
    from snowagent.web import ps_signal  # persistent-slab signal, treeline and alpine (ADR-206, experimental)

    unsure, nk = None, end.strftime("%Y-%m-%dT%H")
    if nk in profiles:  # ADR-743: where ten runs on slightly different weather draw other layers, for "now" only
        from snowagent.web import map_copies

        def fresh():
            g2, ext2, _ = model_parts(genome)
            g2.update(spot_genes(spot, cfg))
            return g2, ext2()

        try:
            d_ = map_copies.spot(wx, fresh, f"{spot['id']}-{y}", "VIRT", float(wx.t[idx.get_loc(end)]),
                                 profiles[nk])
            unsure = d_ and {"t": nk, "d": d_}
        except Exception as e:  # noqa: BLE001 - a display extra: the spot still publishes without it
            log.warning("%s: no weather runs (%s: %s)", spot["id"], type(e).__name__, e)

    ps = {}
    if ps_signal.applies(elev):
        hsd = {str(k.date()): float(v) * 100 for k, v in d.resample("D").mean().dropna().items()}
        nk = end.strftime("%Y-%m-%dT%H")
        if nk in profiles:
            ps[nk] = ps_signal.signal(profiles[nk], hsd, end.strftime("%Y-%m-%d"))
        for fv in forecast.values():
            fv["ps"] = ps_signal.signal(fv["layers"], hsd, fv["t"][:10])
    fh = hashlib.sha256()
    for a in (wx.ta, wx.rh, wx.vw, wx.sw, wx.lw, wx.psum):
        fh.update(np.ascontiguousarray(np.round(a, 6)).tobytes())
    rec = {k: spot.get(k) for k in ("id", "name", "kind", "park", "role", "lat", "lon", "elev_m", "aspect", "steep",
                                    "station")}
    nrd = int((src[:end] == "rdps").sum())
    nhr = int((src[:end] == "hrdps").sum())
    return rec | {"winter": f"{y}-{str(y + 1)[2:]}", "boost": round(boost, 3),
                  "boost_by_source": {k: round(v, 3) for k, v in boosts.items()},
                  "weather_hours": {"hrdps": nhr, "rdps": nrd, "gfs": int((~src[:end].isin(["rdps", "hrdps"])).sum())},
                  "forecast_source": fc_src.upper(), "slow_facets": "col_facet_gradient_k_m"
                  in spot_genes(spot, cfg), "nowcast_end": end.strftime("%Y-%m-%dT%H"),
                  "forecast_issue": issue.strftime("%Y-%m-%dT%H"), "forecast_end": fc_end.strftime("%Y-%m-%dT%H"),
                  "hs_cm_daily": {str(k.date()): round(float(v) * 100, 1) for k, v in daily.dropna().items()},
                  "profiles": profiles, "ccl": ccl, "surfaces_from": d0.strftime("%Y-%m-%d"), "surfaces": surfaces,
                  "ps_signal": ps, "forecast": forecast, "forcing_hash": fh.hexdigest()[:16],
                  "deep_slab": slab, "instability": inst, "unsure": unsure,
                  "sk38_days": [sk_days[k] for k in sorted(sk_days)]}


def _hs_at(args) -> list[tuple[str, float, dict]]:
    """A station's check spot at each HRDPS factor of the grid: (station, factor, daily depth)."""
    spot, y, now_iso, cfg, grid = args
    st, now, out = spot["station"], pd.Timestamp(now_iso), []
    try:
        w = spot_weather(spot, y, now, cfg)
    except Exception:  # noqa: BLE001 - as below, at every factor
        return [(st, f, {}) for f in grid]
    for f in grid:
        c = json.loads(json.dumps(cfg))
        c["hrdps_ratio"][st] = f
        try:
            out.append((st, f, run_spot(spot, y, now, c, w)["hs_cm_daily"]))
        except Exception:  # noqa: BLE001 - a failed trial run counts as no fit at that factor
            out.append((st, f, {}))
    return out


def anchor_hrdps(y: int, now: pd.Timestamp, cfg: dict, workers: int = 4, obs_fn=None) -> dict:
    """ADR-242: each station's HRDPS snowfall factor re-matched to its own depth sensor every day.

    The station check spot runs at each factor of ``hrdps_anchor.grid``; ``fit`` is the factor with the smallest mean
    depth difference from the sensor over ``from`` (month-day) to the day before ``now``. The factor used is
    ``weight x fit + (1 - weight) x prior``: half-way back to the old-winter station boost alone (prior 1.0), because
    a full refit chases each station's last storms (walk-forward this winter: 4.2 cm next-week error half-way vs 5.1
    full refit and 5.9 fixed; training winters 2015-23: Parks pits away from the plots unchanged, plot pits 2.7 cm
    and held-out stations 4.0 cm closer). Fewer than ``min_days`` sensor days: the configured ``hrdps_ratio`` stays.
    Returns {station: {"fit", "used", "days", "configured"}}."""
    a = cfg.get("hrdps_anchor") or {}
    if not a or not cfg.get("hrdps_dir") or not _rdps_runs(Path(cfg["hrdps_dir"]), "hrdps"):
        return {}  # no HRDPS runs on disk: nothing to re-match
    obs_fn = obs_fn or station_depth
    lo, hi, step = (float(v) for v in a["grid"])
    grid = [round(float(v), 3) for v in np.arange(lo, hi + step / 2, step)]
    first = pd.Timestamp(f"{y}-{a['from']}", tz="UTC")
    last = (now - pd.Timedelta(days=1)).normalize()
    sp = check_spots(cfg)
    with ProcessPoolExecutor(workers) as ex:
        runs = [r for part in ex.map(_hs_at, [(s, y, now.isoformat(), cfg, grid) for s in sp]) for r in part]
    out = {}
    for s in sp:
        st = s["station"]
        obs = {k: v for k, v in scaled_depth(obs_fn(st, first, last + pd.Timedelta(hours=23)), st, cfg).items()
               if first.strftime("%Y-%m-%d") <= k <= last.strftime("%Y-%m-%d")}
        errs = {}
        for st_, f, hs in runs:
            d = [k for k in obs if k in hs] if st_ == st else []
            if len(d) >= int(a["min_days"]):
                errs[f] = float(np.mean([abs(hs[k] - obs[k]) for k in d]))
        conf = float(cfg["hrdps_ratio"][st])
        if not errs:
            out[st] = {"fit": None, "used": conf, "days": len(obs), "configured": conf}
            continue
        fit = min(errs, key=errs.get)
        used = round(float(a["weight"]) * fit + (1 - float(a["weight"])) * float(a["prior"]), 3)
        out[st] = {"fit": fit, "used": used, "days": len(obs), "configured": conf}
    return out


def _one(args):
    spot, y, now_iso, cfg = args
    try:
        return run_spot(spot, y, pd.Timestamp(now_iso), cfg)
    except Exception as exc:  # noqa: BLE001 - one spot failing does not stop the others
        return {"id": spot["id"], "error": f"{type(exc).__name__}: {str(exc)[:160]}"}


def archive_deep_slab(slab: dict, archive: Path = ARCHIVE, extra: dict | None = None,
                      kind: str = "deep_slab") -> Path | None:
    """ADR-263: keep the day's regional deep slab reading exactly as issued, so it can be scored once against this
    winter's bulletins in spring. One file per nowcast day (``<archive>/<season>/deep_slab/<day>.json``); the first
    reading of a day is kept and never rewritten. ``extra``: more of the run record to keep beside it (the weather
    sources and settings). ``kind``: the folder (the instability tab's readings are kept the same way, ADR-883). Returns
    the file written, or None (no reading, or already kept)."""
    day, season = slab.get("latest"), (slab.get("run") or {}).get("season")
    if not day or not season:
        return None
    dest = Path(archive) / str(season) / kind / f"{day}.json"
    if dest.exists():
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps({"archived_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
                               **(extra or {}), **slab},
                              separators=(",", ":")))
    tmp.replace(dest)
    return dest


def build_region_live(y: int, now: pd.Timestamp | None = None, cfg: dict | None = None, workers: int = 4,
                      only: list[str] | None = None) -> dict:
    """Run every spot and write ``index.json`` and ``spots.json.gz`` to the configured ``out_dir``."""
    from snowagent.ops import region_issued
    from snowagent.ops.main_model import code_version, load_main

    cfg = cfg or settings()
    now = now or pd.Timestamp.now(tz="UTC")
    cfg_hash = hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()
    anchor = anchor_hrdps(y, now, cfg, workers)
    if anchor:  # ADR-242: today's station-matched HRDPS factors replace the configured ones for this run only
        cfg = json.loads(json.dumps(cfg))
        cfg["hrdps_ratio"] = {**cfg["hrdps_ratio"], **{k: v["used"] for k, v in anchor.items()}}
    sp = [s for s in [live_spot(x, cfg) for x in spots()] + check_spots(cfg) if only is None or s["id"] in only]
    with ProcessPoolExecutor(workers) as ex:
        recs = list(ex.map(_one, [(s, y, now.isoformat(), cfg) for s in sp]))
    ok = [r for r in recs if "error" not in r]
    bad = [r for r in recs if "error" in r]
    checks = []
    for r in ok:
        if r.get("kind") != "station":
            continue
        y0 = pd.Timestamp(f"{y}-09-15", tz="UTC")
        r["hs_obs_cm_daily"] = scaled_depth(station_depth(r["station"], y0, now), r["station"], cfg)
        if depth_scale(r["station"], cfg) != 1.0:
            r["hs_obs_scale"] = depth_scale(r["station"], cfg)
        both = [(r["hs_cm_daily"][k], v) for k, v in r["hs_obs_cm_daily"].items() if k in r["hs_cm_daily"]]
        last = sorted(set(r["hs_cm_daily"]) & set(r["hs_obs_cm_daily"]))[-1:] or [None]
        checks.append({"station": r["station"], "days": len(both), "sensor_scale": depth_scale(r["station"], cfg),
                       "mean_diff_cm": round(float(np.mean([m - o for m, o in both])), 1) if both else None,
                       "mean_abs_diff_cm": round(float(np.mean([abs(m - o) for m, o in both])), 1) if both else None,
                       "last_day": last[0], "last_model_cm": r["hs_cm_daily"].get(last[0]) if last[0] else None,
                       "last_station_cm": r["hs_obs_cm_daily"].get(last[0]) if last[0] else None})
    out = Path(cfg["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    slabs = [{k: r.get(k) for k in ("id", "name", "park", "aspect", "elev_m", "deep_slab")} for r in ok]
    insts = [{k: r.get(k) for k in ("id", "name", "park", "aspect", "elev_m")} | {"instability": r.pop("instability", None)}
             for r in ok]
    for r in ok:  # the day-by-day flags go in their own small file, not in the map's spot file
        r.pop("deep_slab", None)
    unsure = {r["id"]: r.pop("unsure", None) for r in ok}  # ADR-743: also its own small file
    sk38_days = {r["id"]: r.pop("sk38_days", None) for r in ok}  # ADR-1025: one small file per spot, read on demand
    (out / "spots.json.gz").write_bytes(gzip.compress(json.dumps(ok, separators=(",", ":")).encode(), mtime=0))
    model = load_main()
    genome = model.checked_genome().genome_hash
    forcing = hashlib.sha256()  # the forecast runs on disk the spots could draw on (ADR-232)
    for key in ("gfs_dir", "rdps_dir", "hrdps_dir"):
        if cfg.get(key) and Path(cfg[key]).is_dir():
            for f in sorted(x for x in Path(cfg[key]).rglob("*") if x.is_file()):  # ADR-271: contents, not sizes
                forcing.update(f"{key}/{f.relative_to(cfg[key])}/".encode())
                with f.open("rb") as fh:
                    for block in iter(lambda fh=fh: fh.read(1 << 20), b""):
                        forcing.update(block)
    built = datetime.now(UTC)
    index = {"format": FORMAT, "label": LABEL, "season": f"{y}-{y + 1}",
             "built_utc": built.isoformat(timespec="seconds"),
             "run_id": f"region-live-{y}-{genome[:10]}-{cfg_hash[:8]}-{built:%Y%m%dT%H%M}",
             "config_sha256": cfg_hash, "forcing_hash": forcing.hexdigest()[:16], "engine": "lab column model (no SNOWPACK)",
             "model": {"name": model.name, "genome_hash": genome, "code_version": code_version()},
             "settings": {k: cfg.get(k) for k in ("station_boost", "gfs_ratio", "rdps_ratio", "hrdps_ratio",
                                              "boost_per_100m_above_station", "station_depth_scale",
                                              "open_slope_tree_share", "open_slope_genes", "genes",
                                              "forecast_hours")} | {"hrdps_anchor": anchor},
             "weather": ("ECCC HRDPS 2.5 km (MSC Datamart): day-1 composite for the season so far (ADR-221); RDPS 10 km "
                         "where HRDPS is missing and for the newest run ahead; GFS 0.25 deg (AWS open data) before the "
                         "oldest run kept and as the fallback"),
             "station_check": checks, "spots": len(ok), "failed": [{"id": r["id"], "error": r["error"]} for r in bad],
             "nowcast_end": max((r["nowcast_end"] for r in ok), default=None),
             "forecast_issue": max((r["forecast_issue"] for r in ok), default=None)}
    (out / "index.json").write_text(json.dumps(index, indent=1))
    from snowagent.web import deep_slab, map_copies, region_groups

    (out / map_copies.LIVE_FILE).write_text(json.dumps(map_copies.live_file(unsure, index), separators=(",", ":")))
    groups = region_groups.live_groups(ok)  # ADR-365: spots whose profiles look alike, for the map's group view
    groups["run_id"] = index["run_id"]
    (out / region_groups.LIVE_FILE).write_text(json.dumps(groups, separators=(",", ":")))

    run = {k: index[k] for k in ("run_id", "built_utc", "config_sha256", "forcing_hash", "engine", "model", "season",
                                 "nowcast_end", "forecast_issue")}
    try:  # a display extra: the map still publishes without it
        from snowagent.web import sk38_series

        sk38_series.write_map(out / "sk38", ok, sk38_days, run)
    except Exception as e:  # noqa: BLE001
        log.warning("no SK38-CCL season files (%s: %s)", type(e).__name__, e)
    slab = deep_slab.region_summary(slabs, run)
    (out / DEEP_SLAB_FILE).write_text(json.dumps(slab, separators=(",", ":")))
    from snowagent.ops import instability

    try:
        inst = instability.summary(insts, run)
        (out / instability.FILE).write_text(json.dumps(inst, separators=(",", ":")))
        archive_deep_slab(inst, Path(cfg.get("archive_dir", ARCHIVE)), {"weather": index["weather"]}, "instability")
        inst_info = {"latest": inst["latest"], "spots": inst["spots_counted"]}
    except Exception as e:  # noqa: BLE001 - an experiment: the map still publishes without it
        (out / instability.FILE).unlink(missing_ok=True)
        inst_info = {"error": f"{type(e).__name__}: {e}"}
    from snowagent.obs import region_check as rc
    from snowagent.web import region_hoar  # reported surface hoar found in each spot's snowpack (ADR-341)

    try:
        hoar = region_hoar.write(ok, index["season"], out, run, Path(cfg.get("min_dir", rc.MIN_DIR)),
                                 Path(cfg.get("transcriptions_dir", rc.TRANSCRIPTIONS)),
                                 Path(cfg.get("min_profiles_dir", rc.MIN_PROFILES)))
    except Exception as e:  # noqa: BLE001 - a display extra: the map still publishes without it
        hoar = {"error": f"{type(e).__name__}: {e}"}
    kept = archive_deep_slab(slab, Path(cfg.get("archive_dir", ARCHIVE)),
                             {"weather": index["weather"], "settings": index["settings"]})
    issued, issued_error = None, None
    if only is None:  # ADR-470: keep the full run as issued (a partial run is a test, not an issue)
        try:
            issued = region_issued.keep(index, ok, Path(cfg.get("archive_dir", ARCHIVE)))
        except Exception as e:  # noqa: BLE001 - the map still publishes; the warning says the day was not kept
            issued_error = f"{type(e).__name__}: {e}"
    return {"deep_slab": {"spots": slab["spots_counted"], "latest": slab["latest"], "archived": kept and str(kept),
                          "share": next((d["share"] for d in slab["days"] if d["t"] == slab["latest"]), None)},
            "unsure_spots": sum(v is not None for v in unsure.values()),
            "spots": len(ok), "failed": index["failed"], "out": str(out), "station_check": checks,
            "reported_hoar": hoar, "instability": inst_info,
            "issued": issued and str(issued),
            "warnings": [{"level": "warning", "source": f"region:{r['id']}", "message": f"Region spot {r['id']} "
                          f"not run: {r['error']}"} for r in bad]
            + ([{"level": "warning", "source": "region:issued", "message": "The map's numbers as issued were not "
                 f"kept: {issued_error}"}] if issued_error else [])
            + ([{"level": "info", "source": "region:instability", "message": "Instability tab's file not written: "
                 f"{inst_info['error']}"}] if "error" in inst_info else [])
            + ([{"level": "info", "source": "region:reported_hoar", "message": "Reported surface hoar file not "
                 f"written: {hoar['error']}"}] if "error" in hoar else [])}
