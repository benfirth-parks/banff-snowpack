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
``[thickness cm, grain, P(unstable)]`` bottom to top (null at the surface element), and the most unstable layer
below the top 2 cm (``pmax``: [P, depth cm]).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

CONFIG = Path("config/region_live.yaml")
SPOTS = Path("config/region_named_columns.json")
LABEL = ("Not yet checked. Research preview of the main snowpack model at named spots in Banff, Yoho and Kootenay "
         "from GFS forecast weather. Decision support only, not an avalanche forecast.")
FORMAT = "region-live-1"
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


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) * 111.2, (a[1] - b[1]) * 111.2 * math.cos(math.radians(a[0])))


def spot_boost(spot: dict, cfg: dict) -> float:
    """Total snowfall factor on GFS precipitation at the spot (before the model's own Bow factor is divided out)."""
    st = spot["station"]
    ratio_st = st if st in cfg["gfs_ratio"] else min(
        cfg["gfs_ratio"], key=lambda k: _km(cfg["station_location"][st], cfg["station_location"][k]))
    up = max(float(spot["elev_m"]) - float(cfg["station_elevation_m"][st]), 0.0)
    return (float(cfg["station_boost"][st]) * float(cfg["gfs_ratio"][ratio_st])
            + float(cfg["boost_per_100m_above_station"]) * up / 100.0)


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


# ------------------------------------------------------------------------------------------------------- build
def _forecast_hourly(run: pd.Timestamp, point: str, gfs_dir: Path):
    from snowagent.forecast.gfs_point import gfs_hourly
    from snowagent.weather.sources import gfs_run_path

    f = gfs_run_path(run, gfs_dir)
    if not f.exists():
        return None, float("nan")
    return gfs_hourly(pd.read_csv(f), point)


def _layers(col, g: dict) -> tuple[list, list | None]:
    from snowagent.lab.services.instability import column_punstable

    lay = [[round(float(col.dz[k]) * 100, 1), col.cls[k]] for k in range(len(col))]
    if not lay:
        return lay, None
    pv = column_punstable(col, g)[::-1]  # surface first -> bottom first
    for k in range(len(lay)):
        v = float(pv[k])
        lay[k].append(None if k == len(lay) - 1 or not np.isfinite(v) else round(v, 2))
    dz = np.asarray(col.dz, dtype=float)
    top = np.cumsum(dz[::-1])[::-1] - dz  # depth below the surface to each element's top
    ok = [k for k in range(len(lay)) if top[k] >= 0.02 and lay[k][2] is not None]
    if not ok:
        return lay, None
    kk = max(ok, key=lambda k: lay[k][2])
    return lay, [lay[kk][2], round(float(top[kk] + dz[kk] / 2) * 100, 1)]


def run_spot(spot: dict, y: int, now: pd.Timestamp, cfg: dict) -> dict:
    """The main model at one spot for season ``y`` up to ``now`` and the newest forecast."""
    from snowagent.baseline.assemble import assemble
    from snowagent.contracts import TerrainUnit
    from snowagent.lab.agents.column import Forcing, run_hours
    from snowagent.ops.main_model import load_main, model_parts
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
    from snowagent.web.build import season_start

    model = load_main()
    genome = model.checked_genome()
    g, new_ext, _ = model_parts(genome)
    g.update(spot_genes(spot, cfg))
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
    fc_h = int(cfg["forecast_hours"])
    fcg, fce = _forecast_hourly(newest, spot["id"], gfs_dir)
    fc_end = end
    if fcg is not None:
        fcg = fcg[(fcg.index > end) & (fcg.index <= end + pd.Timedelta(hours=fc_h))].dropna()
        if len(fcg):
            fsm = build_unit_forcing(fcg, lat, lon, fce, unit, ForcingConfig()).smet
            smet = pd.concat([smet, fsm[fsm.index > end]])
            fc_end = smet.index[-1]
    smet = smet.dropna(subset=["TA", "RH", "ISWR"])
    boost = spot_boost(spot, cfg)
    bow = float(g.get("col_precip_mult_bow", 1.0))  # the model's own factor at the stand-in plot code
    idx = smet.index
    lw = smet["ILWR"].ffill().bfill().to_numpy(dtype=float)
    wx = Forcing(t=((idx - idx[0]) / pd.Timedelta(hours=1)).to_numpy(dtype=float),
                 ta=smet["TA"].to_numpy(dtype=float) - 273.15, rh=smet["RH"].to_numpy(dtype=float),
                 vw=smet["VW"].to_numpy(dtype=float), sw=smet["ISWR"].to_numpy(dtype=float), lw=lw,
                 psum=np.nan_to_num(smet["PSUM"].to_numpy(dtype=float)).clip(min=0.0) * boost / bow,
                 measured=np.ones(len(idx), dtype=bool), hs=None,
                 dw=smet["DW"].to_numpy(dtype=float) if "DW" in smet else None)
    weekly = set(pd.date_range(pd.Timestamp(f"{y}-11-01 18:00", tz="UTC"), end, freq="7D"))
    want = weekly | {end, fc_end} | {end + pd.Timedelta(hours=h) for h in (24, 48, 72) if h <= fc_h}
    hs = np.full(len(idx), np.nan)
    profiles, pmax, forecast = {}, {}, {}
    for col, _notes, i in run_hours(wx, None, g, new_ext(), "VIRT", float(wx.t[-1])):
        if i < 0:
            continue
        hs[i] = col.hs
        t = idx[i]
        if t in want:
            lay, pm = _layers(col, g)
            if t <= end:
                key = t.strftime("%Y-%m-%d") if t != end else t.strftime("%Y-%m-%dT%H")
                profiles[key] = lay
                if pm:
                    pmax[key] = pm
            else:
                forecast[f"+{int((t - end) / pd.Timedelta(hours=1))}h"] = {"t": t.strftime("%Y-%m-%dT%H"),
                                                                           "hs_cm": round(col.hs * 100, 1),
                                                                           "layers": lay, "pmax": pm}
    d = pd.Series(hs, index=idx)
    daily = d[:end].resample("D").mean()
    fh = hashlib.sha256()
    for a in (wx.ta, wx.rh, wx.vw, wx.sw, wx.lw, wx.psum):
        fh.update(np.ascontiguousarray(np.round(a, 6)).tobytes())
    rec = {k: spot.get(k) for k in ("id", "name", "kind", "park", "role", "lat", "lon", "elev_m", "aspect", "steep",
                                    "station")}
    return rec | {"winter": f"{y}-{str(y + 1)[2:]}", "boost": round(boost, 3), "slow_facets": "col_facet_gradient_k_m"
                  in spot_genes(spot, cfg), "nowcast_end": end.strftime("%Y-%m-%dT%H"),
                  "forecast_issue": newest.strftime("%Y-%m-%dT%H"), "forecast_end": fc_end.strftime("%Y-%m-%dT%H"),
                  "hs_cm_daily": {str(k.date()): round(float(v) * 100, 1) for k, v in daily.dropna().items()},
                  "profiles": profiles, "pmax": pmax, "forecast": forecast, "forcing_hash": fh.hexdigest()[:16]}


def _one(args):
    spot, y, now_iso, cfg = args
    try:
        return run_spot(spot, y, pd.Timestamp(now_iso), cfg)
    except Exception as exc:  # noqa: BLE001 - one spot failing does not stop the others
        return {"id": spot["id"], "error": f"{type(exc).__name__}: {str(exc)[:160]}"}


def build_region_live(y: int, now: pd.Timestamp | None = None, cfg: dict | None = None, workers: int = 4,
                      only: list[str] | None = None) -> dict:
    """Run every spot and write ``index.json`` and ``spots.json.gz`` to the configured ``out_dir``."""
    from snowagent.ops.main_model import code_version, load_main

    cfg = cfg or settings()
    now = now or pd.Timestamp.now(tz="UTC")
    sp = [s for s in spots() + check_spots(cfg) if only is None or s["id"] in only]
    with ProcessPoolExecutor(workers) as ex:
        recs = list(ex.map(_one, [(s, y, now.isoformat(), cfg) for s in sp]))
    ok = [r for r in recs if "error" not in r]
    bad = [r for r in recs if "error" in r]
    checks = []
    for r in ok:
        if r.get("kind") != "station":
            continue
        y0 = pd.Timestamp(f"{y}-09-15", tz="UTC")
        r["hs_obs_cm_daily"] = station_depth(r["station"], y0, now)
        both = [(r["hs_cm_daily"][k], v) for k, v in r["hs_obs_cm_daily"].items() if k in r["hs_cm_daily"]]
        last = sorted(set(r["hs_cm_daily"]) & set(r["hs_obs_cm_daily"]))[-1:] or [None]
        checks.append({"station": r["station"], "days": len(both),
                       "mean_diff_cm": round(float(np.mean([m - o for m, o in both])), 1) if both else None,
                       "mean_abs_diff_cm": round(float(np.mean([abs(m - o) for m, o in both])), 1) if both else None,
                       "last_day": last[0], "last_model_cm": r["hs_cm_daily"].get(last[0]) if last[0] else None,
                       "last_station_cm": r["hs_obs_cm_daily"].get(last[0]) if last[0] else None})
    out = Path(cfg["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    (out / "spots.json.gz").write_bytes(gzip.compress(json.dumps(ok, separators=(",", ":")).encode(), mtime=0))
    model = load_main()
    index = {"format": FORMAT, "label": LABEL, "season": f"{y}-{y + 1}",
             "built_utc": datetime.now(UTC).isoformat(timespec="seconds"),
             "model": {"name": model.name, "genome_hash": model.checked_genome().genome_hash,
                       "code_version": code_version()},
             "settings": {k: cfg[k] for k in ("station_boost", "gfs_ratio", "boost_per_100m_above_station",
                                              "open_slope_tree_share", "open_slope_genes", "genes",
                                              "forecast_hours")},
             "weather": "GFS 0.25 deg (AWS open data): day-1 composite for the season so far, newest run ahead",
             "station_check": checks, "spots": len(ok), "failed": [{"id": r["id"], "error": r["error"]} for r in bad],
             "nowcast_end": max((r["nowcast_end"] for r in ok), default=None),
             "forecast_issue": max((r["forecast_issue"] for r in ok), default=None)}
    (out / "index.json").write_text(json.dumps(index, indent=1))
    return {"spots": len(ok), "failed": index["failed"], "out": str(out), "station_check": checks,
            "warnings": [{"level": "warning", "source": f"region:{r['id']}", "message": f"Region spot {r['id']} "
                          f"not run: {r['error']}"} for r in bad]}
