"""Lab data services: initialise the data directory, import the project's data, coverage and loaders.

The import reads the observed-profile set and the QC'd station records of a checkout (``source_root``, read only),
writes the canonical tables under the lab's data root, records a run manifest in the registry and checks that no
input file changed while it ran.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import yaml

from snowagent.lab.ingest.era5 import era5_files, era5_site_series, source_label
from snowagent.lab.ingest.profiles import import_profiles
from snowagent.lab.ingest.weather import FTS_RAW, site_weather, station_files, station_loader, validate_frame
from snowagent.lab.schemas.observation import Observation
from snowagent.lab.schemas.profile import SnowLayer, SnowProfile
from snowagent.lab.schemas.run import RunKind, RunManifest
from snowagent.lab.settings import LabConfig, season_bounds, season_keys
from snowagent.lab.storage.paths import LabPaths
from snowagent.lab.storage.provenance import data_hash, git_commit, input_files, new_run_id, software_version
from snowagent.lab.storage.registry import RunRegistry
from snowagent.lab.storage.tables import read_table, write_table

OBSERVED_PROFILES = Path("data/interim/obs/observed_profiles.jsonl")
READ_ONLY_INPUTS = ("data/raw", "data/interim", "archive", "profiles", "observations")
PROFILE_JSON = ("review_reasons", "flags", "validation_warnings", "temperatures", "raw")
LAYER_JSON = ("concern_basis", "uncertain_fields", "raw")


class LabImportError(RuntimeError):
    """The import cannot run (missing input, output inside an input) or an input changed while it ran."""


# --------------------------------------------------------------------------------------------- init


def init_lab(paths: LabPaths) -> dict:
    for d in paths.directories():
        d.mkdir(parents=True, exist_ok=True)
    RunRegistry(paths.registry).init()
    return {"data_root": str(paths.root), "registry": str(paths.registry),
            "directories": [str(d) for d in paths.directories()]}


def _check_output_location(paths: LabPaths, source_root: Path) -> None:
    root = paths.root.resolve()
    for name in READ_ONLY_INPUTS:
        protected = (Path(source_root) / name).resolve()
        if root == protected or root.is_relative_to(protected):
            raise LabImportError(f"data root {root} is inside the read-only input {protected}; choose another")


# --------------------------------------------------------------------------------------------- frames


def profiles_frame(profiles: list[SnowProfile], season_start: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Profiles and layers as flat tables (lists and dicts as ``<name>_json`` text columns)."""
    prows, lrows = [], []
    for p in profiles:
        d = p.model_dump(mode="json", exclude={"layers"})
        for k in PROFILE_JSON:
            d[f"{k}_json"] = json.dumps(d.pop(k), default=str)
        d["n_layers"] = len(p.layers)
        d["n_layers_of_concern"] = sum(ly.is_layer_of_concern for ly in p.layers)
        d["unique_usable"] = p.usable and p.duplicate_of is None
        prows.append(d)
        for ly in p.layers:
            ld = ly.model_dump(mode="json")
            for k in LAYER_JSON:
                ld[f"{k}_json"] = json.dumps(ld.pop(k), default=str)
            lrows.append(ld)
    pdf, ldf = pd.DataFrame(prows), pd.DataFrame(lrows)
    if len(pdf):
        for c in ("observed_at", "source_recorded_at"):
            pdf[c] = pd.to_datetime(pdf[c], utc=True)
        pdf.insert(4, "season", season_keys(pdf["observed_at"], season_start))
    return pdf, ldf


def observations_frame(observations: list[Observation]) -> pd.DataFrame:
    rows = []
    for o in observations:
        d = o.model_dump(mode="json")
        d["payload_json"] = json.dumps(d.pop("payload"), default=str)
        rows.append(d)
    df = pd.DataFrame(rows)
    if len(df):
        for c in ("observed_at", "source_recorded_at"):
            df[c] = pd.to_datetime(df[c], utc=True)
    return df


def _clean(v):
    if v is None or v is pd.NaT:
        return None
    if isinstance(v, float) and v != v:
        return None
    return v


def profile_from_rows(prow: dict, layer_rows: list[dict]) -> SnowProfile:
    """Rebuild a ``SnowProfile`` from its stored rows (validates the stored form)."""
    p = {k: _clean(v) for k, v in prow.items()
         if k not in {"season", "n_layers", "n_layers_of_concern", "unique_usable"} and not k.endswith("_json")}
    for k in PROFILE_JSON:
        p[k] = json.loads(prow[f"{k}_json"])
    layers = []
    for r in sorted(layer_rows, key=lambda r: (r["top_depth_m"], r["bottom_depth_m"])):
        ld = {k: _clean(v) for k, v in r.items() if not k.endswith("_json")}
        for k in LAYER_JSON:
            ld[k] = json.loads(r[f"{k}_json"])
        layers.append(SnowLayer(**ld))
    return SnowProfile(**p, layers=layers)


# --------------------------------------------------------------------------------------------- import


def _plot_config(config: LabConfig) -> dict:
    return yaml.safe_load(Path(config.plot_forcing_config).read_text())


def _plots(config: LabConfig) -> dict:
    return _plot_config(config)["plots"]


def station_setup(config: LabConfig) -> tuple[str, dict[str, float] | None]:
    """Where the plots' station files are and, for a plot file that asks for it, the station heights to move
    temperature and humidity to the plot (ADR-117). Banff's config/plot_forcing.yaml names neither: the FTS360 API
    files, values as measured. The Jasper test set's config/new_sites.yaml names its converted station tables
    (``station_dir``) and sets ``lab_move_to_plot_height``."""
    pf = _plot_config(config)
    heights = {k: float(v) for k, v in pf["station_elevation_m"].items()} if pf.get("lab_move_to_plot_height") else None
    return str(pf.get("station_dir") or FTS_RAW), heights


def era5_start(config: LabConfig, efiles: list[Path]) -> pd.Timestamp | None:
    """First hour of the weather table when ERA5 fills the reanalysis seasons before the plot stations (ADR-076):
    the first reanalysis season's start, or the first ERA5 month in the cache if that is later (no rows for years
    the cache does not reach). None with the switch off, without ERA5 files, or when the cache starts after the
    last reanalysis season (the table then starts at the stations' first hour, as before)."""
    s = config.splits
    old = sorted(s.reanalysis_seasons) if s.include_reanalysis_seasons else []
    months = sorted(f.stem[len("era5_box_"):] for f in efiles if f.stem[len("era5_box_"):].isdigit())
    if not old or not months:
        return None
    first = pd.Timestamp(f"{months[0][:4]}-{months[0][4:]}-01", tz="UTC")
    start = max(season_bounds(old[0], config.season_start)[0], first)
    return start if start < season_bounds(old[-1], config.season_start)[1] else None


def import_data(source_root: Path, paths: LabPaths, config: LabConfig, what: tuple[str, ...] = ("profiles", "weather"),
                profiles_file: Path | None = None) -> dict:
    """Import from a checkout (read only) into ``paths``; returns the report (also the run manifest's counts)."""
    t0 = time.time()
    created = datetime.now(UTC)
    source_root = Path(source_root)
    _check_output_location(paths, source_root)
    init_lab(paths)
    run_id = new_run_id("import", created, str(paths.root))
    warnings: list[str] = []
    report: dict = {"run_id": run_id, "data_root": str(paths.root), "source_root": str(source_root), "sites": {}}
    for code in config.sites:
        report["sites"][code.value] = {}
    inputs: list[Path] = []
    wfiles: list[Path] = []
    pfile = Path(profiles_file) if profiles_file else source_root / OBSERVED_PROFILES
    plots = _plots(config)
    station_dir, heights = station_setup(config)
    stations = {k for s in config.sites.values() for k in s.wind_stations}
    for s in config.sites.values():
        stations |= {k for key in ("ta", "rh", "psum", "hs_check", "swe_check") for k in plots[s.plot_id].get(key, [])}
    if "profiles" in what:
        if pfile.exists():
            inputs.append(pfile)
        else:
            raise LabImportError(f"observed profiles not found at {pfile}; build them with `snowagent obs profiles`")
    if "weather" in what:
        wfiles = station_files(source_root, stations, station_dir)
        if not wfiles:
            warnings.append(f"no station files under {source_root}/data (restore them with "
                            "`snowagent update bootstrap` in that checkout); weather not imported")
        inputs += wfiles
        era5_dir = source_root / config.weather.era5_dir
        efiles = era5_files(era5_dir) if config.weather.era5_backfill else []
        if config.weather.era5_backfill and wfiles and not efiles:
            warnings.append(f"ERA5 backfill configured but no ERA5 cache at {era5_dir}; station values only")
        if efiles and wfiles:
            inputs += efiles  # monthly files and the surface-height file (era5_box_z.npz)
    before = input_files(inputs, source_root)
    profile_ids: list[str] = []
    outputs: list[str] = []

    if "profiles" in what:
        records = [json.loads(line) for line in pfile.read_text().splitlines() if line.strip()]
        profiles, observations, prep = import_profiles(records, config, run_id)
        pdf, ldf = profiles_frame(profiles, config.season_start)
        odf = observations_frame(observations)
        outputs += [str(write_table(pdf, paths.profiles)), str(write_table(ldf, paths.layers)),
                    str(write_table(odf, paths.observations))]
        profile_ids = [p.profile_id for p in profiles]
        report["profiles_source_records"] = len(records)
        report["profiles_skipped"] = prep["skipped"]
        if prep["skipped_ids"]:
            report["profiles_skipped_ids"] = prep["skipped_ids"]
        for code in config.sites:
            ps = [p for p in profiles if p.site_code == code]
            report["sites"][code.value] |= {
                "profiles": len(ps), "profiles_unique_usable": sum(p.usable and p.duplicate_of is None for p in ps),
                "profiles_duplicates": sum(p.duplicate_of is not None for p in ps),
                "profiles_on_review_list": sum(bool(p.review_reasons) for p in ps),
                "profiles_with_warnings": sum(bool(p.validation_warnings) for p in ps),
                "layers": sum(len(p.layers) for p in ps),
                "layers_of_concern": sum(ly.is_layer_of_concern for p in ps for ly in p.layers),
                "stability_tests": sum(o.site_code == code for o in observations)}

    if "weather" in what and wfiles:
        load = station_loader(source_root, station_dir)
        frames = []
        first_season_start = era5_start(config, efiles)
        for code, site in config.sites.items():
            fill = None
            if efiles:
                def fill(idx, site=site):
                    series, elev = era5_site_series(site.latitude, site.longitude, idx, era5_dir)
                    series = _gfs_overlay(series, elev, plots[site.plot_id], idx)  # scratch experiment switch
                    return series, source_label(elev)
            df, summary = site_weather(site, plots[site.plot_id], load, run_id, fill, start=first_season_start,
                                       station_heights=heights)
            validate_frame(df)
            frames.append(df)
            report["sites"][code.value] |= {"weather_hours": summary["hours"],
                                            "weather_first_hour": summary.get("first_hour"),
                                            "weather_last_hour": summary.get("last_hour"),
                                            "weather_qc": summary["variables"],
                                            "weather_backfill": summary.get("backfill"),
                                            "weather_stations": summary["stations"]}
        outputs.append(str(write_table(pd.concat(frames, ignore_index=True), paths.weather)))

    after = input_files(inputs, source_root)
    if [(f.path, f.sha256) for f in after] != [(f.path, f.sha256) for f in before]:
        raise LabImportError("an input file changed while the import ran; outputs are not trustworthy, run it again")
    counts = {f"{site}_{k}": v for site, d in report["sites"].items() for k, v in d.items() if isinstance(v, int)}
    manifest = RunManifest(
        run_id=run_id, kind=RunKind.data_import, status="ok", created_at=created, finished_at=datetime.now(UTC),
        config_hash=config.config_hash(), data_hash=data_hash(before), software_version=software_version(),
        git_commit=git_commit(Path(__file__).parent), profile_ids_used=profile_ids, inputs=before, outputs=outputs,
        counts=counts, warnings=warnings, runtime_s=round(time.time() - t0, 1))
    RunRegistry(paths.registry).record(manifest)
    mpath = paths.manifests / f"{run_id}.json"
    mpath.write_text(manifest.model_dump_json(indent=1))
    report |= {"inputs": len(before), "data_hash": manifest.data_hash, "config_hash": manifest.config_hash,
               "manifest": str(mpath), "warnings": warnings, "runtime_s": manifest.runtime_s}
    return report


# --------------------------------------------------------------------------------------------- read side


def data_status(paths: LabPaths) -> dict[str, bool]:
    return {"profiles": paths.profiles.exists(), "layers": paths.layers.exists(),
            "observations": paths.observations.exists(), "weather": paths.weather.exists(),
            "registry": paths.registry.exists()}


def load_profiles(paths: LabPaths, site: str | None = None, start: pd.Timestamp | None = None,
                  end: pd.Timestamp | None = None) -> pd.DataFrame:
    df = read_table(paths.profiles)
    if df.empty:
        return df
    if site:
        df = df[df["site_code"] == site]
    if start is not None:
        df = df[df["observed_at"] >= start]
    if end is not None:
        df = df[df["observed_at"] <= end]
    return df.sort_values("observed_at").reset_index(drop=True)


def load_layers(paths: LabPaths, profile_id: str) -> pd.DataFrame:
    df = read_table(paths.layers, filters=[("profile_id", "==", profile_id)]) if paths.layers.exists() else (
        pd.DataFrame())
    return df.sort_values("top_depth_m").reset_index(drop=True) if len(df) else df


def load_profile(paths: LabPaths, profile_id: str) -> SnowProfile | None:
    p = read_table(paths.profiles, filters=[("profile_id", "==", profile_id)]) if paths.profiles.exists() else (
        pd.DataFrame())
    if p.empty:
        return None
    return profile_from_rows(p.iloc[0].to_dict(), load_layers(paths, profile_id).to_dict("records"))


def load_weather(paths: LabPaths, site: str, start: pd.Timestamp | None = None, end: pd.Timestamp | None = None,
                 columns: list[str] | None = None) -> pd.DataFrame:
    if not paths.weather.exists():
        return pd.DataFrame(columns=columns or [])
    filters: list = [("site_code", "==", site)]
    if start is not None:
        filters.append(("observed_at", ">=", pd.Timestamp(start)))
    if end is not None:
        filters.append(("observed_at", "<=", pd.Timestamp(end)))
    return read_table(paths.weather, columns=columns, filters=filters)


def coverage(paths: LabPaths, config: LabConfig) -> dict[str, pd.DataFrame]:
    """Profiles and weather per site and season (season from the 15 Sep start)."""
    prof = read_table(paths.profiles, columns=None) if paths.profiles.exists() else pd.DataFrame()
    if len(prof):
        prof = prof.assign(on_review_list=prof["review_reasons_json"] != "[]")
        pc = (prof.groupby(["site_code", "season"])
              .agg(profiles=("profile_id", "size"), unique_usable=("unique_usable", "sum"),
                   on_review_list=("on_review_list", "sum"), layers=("n_layers", "sum"))
              .reset_index())
    else:
        pc = pd.DataFrame(columns=["site_code", "season", "profiles", "unique_usable", "on_review_list", "layers"])
    cols = ["site_code", "observed_at", "air_temperature_k_qc", "precipitation_mm_qc", "snow_depth_m_qc"]
    w = read_table(paths.weather, columns=cols) if paths.weather.exists() else pd.DataFrame(columns=cols)
    if len(w):
        w = w.assign(season=season_keys(w["observed_at"], config.season_start))
        agg = {"hours": ("observed_at", "size")}
        for c, name in (("air_temperature_k_qc", "temperature_ok"), ("precipitation_mm_qc", "precipitation_ok"),
                        ("snow_depth_m_qc", "snow_depth_ok")):
            w[name] = w[c] == "ok"
            agg[name] = (name, "mean")
        wc = w.groupby(["site_code", "season"]).agg(**agg).reset_index()
        for c in ("temperature_ok", "precipitation_ok", "snow_depth_ok"):
            wc[c] = (wc[c] * 100).round(1)
    else:
        wc = pd.DataFrame(columns=["site_code", "season", "hours", "temperature_ok", "precipitation_ok",
                                   "snow_depth_ok"])
    return {"profiles": pc, "weather": wc}


def latest_runs(paths: LabPaths, limit: int = 10) -> list[RunManifest]:
    return RunRegistry(paths.registry).latest(limit)


_GFS_CACHE: dict = {}


def _gfs_day1_all(plot: dict, dirs: str) -> pd.DataFrame:
    """GFS day-1 composite of every archived run (both folders), hourly, cached per point."""
    from snowagent.weather.sources import gfs_day1_series

    key = (plot["gfs_point"], dirs)
    if key not in _GFS_CACHE:
        full = pd.date_range("2021-09-13", "2026-06-30 23:00", freq="h", tz="UTC")
        parts, elev = [], float("nan")
        for d in dirs.split(":"):
            g, e = gfs_day1_series(plot["gfs_point"], full, gfs_dir=Path(d), fallback_days=2)
            elev = e if e == e else elev
            parts.append(g[g["ta"].notna() & g["iswr"].notna() & g["ilwr"].notna() & g["psum"].notna()])
        g = pd.concat(parts).sort_index()
        _GFS_CACHE[key] = (g[~g.index.duplicated()], elev)
    return _GFS_CACHE[key]


def _gfs_overlay(series: pd.DataFrame, era5_elev: float, plot: dict, idx: pd.DatetimeIndex) -> pd.DataFrame:
    """EXPERIMENT (thread "Measure what live weather costs us", not for merge). SNOWAGENT_LAB_GFS_FILL="dir1:dir2":
    the backfill takes the live site's GFS day-1 composite (00 UTC runs, leads 1-24 h, up to 2 days' fallback)
    wherever those folders hold a run, inside SNOWAGENT_LAB_GFS_WINDOW ("start,end"), for the variables in
    SNOWAGENT_LAB_GFS_VARS (default all; ta rh vw dw iswr ilwr psum). Temperature is moved from the GFS surface height
    to the ERA5 cell height so the one source label still says the right height. Elsewhere ERA5 as before.

    SNOWAGENT_LAB_GFS_STANDIN="first_donor_year,last_donor_year,seed" (with the same FILL folders): no GFS run exists
    for the window, so wind, sunshine and sky heat are made GFS-like from ERA5: a per-month quantile map ERA5 -> GFS
    fitted on the donor winters, plus the donor's own hour-by-hour miss (GFS minus mapped ERA5) on the same calendar
    day and hour, the donor winter drawn at random per 5-day block."""
    import os

    import numpy as np

    dirs = os.environ.get("SNOWAGENT_LAB_GFS_FILL")
    if not dirs or not len(idx):
        return series
    from snowagent.lab.ingest.era5 import VARIABLES

    a, b = os.environ.get("SNOWAGENT_LAB_GFS_WINDOW", "2021-09-01,2023-06-30").split(",")
    sub = idx[(idx >= pd.Timestamp(a, tz="UTC")) & (idx <= pd.Timestamp(b + " 23:00", tz="UTC"))]
    if not len(sub):
        return series
    keep = os.environ.get("SNOWAGENT_LAB_GFS_VARS", "ta,rh,vw,dw,iswr,ilwr,psum").split(",")
    g, gelev = _gfs_day1_all(plot, dirs)
    out = series.copy()
    standin = os.environ.get("SNOWAGENT_LAB_GFS_STANDIN")
    if not standin:
        g = g.loc[g.index.intersection(sub)]
        g = g.assign(ta=g["ta"] + (-0.0065) * (era5_elev - gelev))
        for c, var in VARIABLES.items():
            if c in keep:
                out.loc[g.index, var] = g[c].to_numpy(dtype=float)
        return out
    y0, y1, seed = (int(x) for x in standin.split(","))
    rng = np.random.default_rng(seed + sum(map(ord, plot["gfs_point"])))
    wy = lambda t: np.where(t.month >= 7, t.year, t.year - 1)  # noqa: E731  winter's first year
    gi = g.index[(wy(g.index) >= y0) & (wy(g.index) <= y1)].intersection(idx)
    donors = sorted(set(wy(gi)))
    q = np.linspace(0.0, 1.0, 101)
    # blocks: 5-day blocks of the target window, one donor winter each
    blk = ((sub - sub[0]) / pd.Timedelta(days=5)).astype(int)
    pick = rng.choice(donors, size=blk.max() + 1)
    dyear = pick[blk]
    for c in ("vw", "iswr", "ilwr"):
        if c not in keep:
            continue
        var = VARIABLES[c]
        e_d, g_d = series.loc[gi, var].astype(float), g.loc[gi, c].astype(float)
        mapped_d = pd.Series(np.nan, index=gi)
        mapped_t = pd.Series(np.nan, index=sub)
        for m in range(1, 13):
            dm, tm = gi.month == m, sub.month == m
            if not tm.any():
                continue
            if dm.sum() < 200:  # no donor hours in this month (May-Aug): ERA5 stays
                mapped_t[tm] = series.loc[sub[tm], var].to_numpy(dtype=float)
                continue
            if c == "iswr":  # map daylight hours only
                day = e_d[dm] > 1.0
                qe, qg = np.quantile(e_d[dm][day], q), np.quantile(g_d[dm][day], q)
            else:
                qe, qg = np.quantile(e_d[dm], q), np.quantile(g_d[dm], q)
            f = lambda x: np.interp(x, qe, qg)  # noqa: E731
            mapped_d[dm] = f(e_d[dm].to_numpy())
            mapped_t[tm] = f(series.loc[sub[tm], var].to_numpy(dtype=float))
            if c == "iswr":
                mapped_d[dm] = np.where(e_d[dm] > 1.0, mapped_d[dm], g_d[dm] * 0.0)
                mapped_t[tm] = np.where(series.loc[sub[tm], var].to_numpy(dtype=float) > 1.0, mapped_t[tm], 0.0)
        resid = (g_d - mapped_d)
        # donor residual at the same month-day-hour (29 Feb -> 28 Feb)
        def stamp(t, year_first):
            md = [(mm, min(dd, 28) if mm == 2 else dd) for mm, dd in zip(t.month, t.day)]
            yy = [yf + (0 if mm >= 7 else 1) for yf, (mm, _d) in zip(year_first, md)]
            return pd.DatetimeIndex([pd.Timestamp(year=int(y_), month=mm, day=dd, hour=int(h), tz="UTC")
                                     for y_, (mm, dd), h in zip(yy, md, t.hour)])
        r = resid.reindex(stamp(sub, dyear)).to_numpy()
        val = mapped_t.to_numpy() + np.where(np.isfinite(r), r, 0.0)
        val = np.where(np.isfinite(r) | (mapped_t.to_numpy() == mapped_t.to_numpy()), val, np.nan)
        hi = float(g_d.max())
        val = np.clip(val, 0.0 if c != "ilwr" else 80.0, hi)
        if c == "iswr":
            val = np.where(series.loc[sub, var].to_numpy(dtype=float) > 1.0, val, 0.0)
        ok = np.isfinite(val)
        out.loc[sub[ok], var] = val[ok]
    return out
