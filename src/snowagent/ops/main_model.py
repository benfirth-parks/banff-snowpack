"""The site's main simulated snowpack: an evolved lab column model (ADR-137; owner 2026-11-22: "lets put Carver as
the main simulated snowpack on our app").

The model is named in ``config/site_main_model.json`` (a display name, its genome and where it came from). Swapping
the main model is replacing that file: nothing else names it. Only the lab's column-model families run here
(``process``: the column with switchable processes, ADR-120; ``process_melt``: the same with its melt and water
settings free, ADR-136; ``column``: the plain column, ADR-118); a SNOWPACK
genome stays on the experimental-agent route (ADR-084).

What runs is the lab agent's own code, not a copy: ``lab.agents.column.run_hours`` steps the column hour by hour,
exactly as ``simulate`` does for a lab case, and the site reads the column at its output hours. The season is run
as the lab's cases see it: from snow-free at the season start until the first pit with layers, then from each pit
(its layers, grain forms, hardness and temperatures as observed) to the next one. So a profile at any time is the
model's answer to "the latest pit plus the weather since", which is the question it was trained and tested on.

Weather: the site's plot forcing (stations at the plot, ERA5 or the GFS day-1 fill where a station is missing), at
the plot unit, with the precipitation factors the lab uses (ADR-024/038/106: the plot's gauge factor on gauge hours,
its ERA5 factor on reanalysis hours, raw on GFS hours) and the genome's plot snowfall gene on measured hours. Snowfall
comes from the plot's snow depth sensor up to the switch (00 UTC of the last reading's day, ADR-101), then from
precipitation, as in the lab (ADR-100).

Output, per plot and season: ``web/data/<plot>/<season>_main.json`` (6-hourly profiles in the site's layer layout,
daily snow depth, scores at each pit, run id, genome hash, forcing hash, code version, the pits the run restarted
from) and the index ``web/data/main_model.json``. In the live season also ``<season>_main_forecasts.json`` (ADR-222): for every
00 UTC issue the season run on measured weather up to the issue hour, then 72 h on that issue's forecast weather alone
(HRDPS 2.5 km for 48 h, then GFS, as the site's standard forecasts; raw forecast precipitation, no sensor), with
6-hourly profiles. At the Banff plots the precipitation of hours 48-72 is the scaled average of several models when
the day's file is in the archive (ADR-405, ``ops.model_blend``), else of the GraphCast backup (ADR-890,
``ops.ai_backup``). A failure is a warning on the status page: the standard SNOWPACK
output is never touched, and the page falls back to it."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator

from snowagent.lab.agents import grain_blend, hardness_fix, layer_cuts
from snowagent.ops.site_agents import NAME, PLOT_CODES
from snowagent.web import sk38_series

CONFIG = Path("config/site_main_model.json")
FAMILIES = ("process", "process_melt", "process_settle", "column")  # the lab column model's families (ADR-118/120/136)
OUTPUT_EVERY_H = 6
FC_HOURS = 72  # ADR-222: the main model's forecasts, as long as the site's standard SNOWPACK forecasts
FC_LABEL = ("Main model forecast: the main simulated snowpack run on measured weather up to the issue time, then on "
            "that day's forecast weather only (Environment Canada HRDPS 2.5 km for 48 h, then NOAA GFS). Recomputed by "
            "the current main model, so not stored as first issued. Research and decision support only, not an "
            "avalanche forecast.")
LABEL = ("Main simulated snowpack: an evolved lab column model (no SNOWPACK), chosen by the owner on 2026-11-22 "
         "after it scored level with the best standard SNOWPACK on winters it never saw (better on facets and depth "
         "hoar, worse on crusts, spring and the next pit). Research and decision support only, not an avalanche "
         "forecast. Standard SNOWPACK is one choice away in the Model menu.")


class MainModelSource(BaseModel):
    model_config = ConfigDict(extra="ignore")

    run_id: str | None = Field(default=None, max_length=120)
    label: str | None = Field(default=None, max_length=64)  # the genome's label in its run, e.g. r14-x04-process
    genome_name: str | None = Field(default=None, max_length=48)  # the genome's own agent name, e.g. Carver Daniels
    evidence: str | None = Field(default=None, max_length=400)


class MainModel(BaseModel):
    """``config/site_main_model.json``. ``name`` labels the main model on the site (owner 2026-11-22: "keep it
    at Carver Daniels"); ``source.genome_name`` names the genome behind it, which can be swapped for a better one."""

    model_config = ConfigDict(extra="forbid")

    name: str
    genome: dict
    source: MainModelSource = Field(default_factory=MainModelSource)
    chosen_utc: str
    decision: str = Field(default="ADR-137", max_length=60)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not NAME.match(v):
            raise ValueError("name: 1-64 letters, digits, spaces or _.,:+()'-")
        return v

    def checked_genome(self, spec=None):
        """The genome under the lab's contract (ValueError otherwise); a column-model family only."""
        from snowagent.lab.schemas.genome import AgentGenome

        g = AgentGenome.model_validate(self.genome, context={"spec": spec} if spec else None)
        if g.family.value not in FAMILIES:
            raise ValueError(f"family {g.family.value}: the site's main model must be one of {', '.join(FAMILIES)}")
        return g


def load_main(path: Path = CONFIG) -> MainModel | None:
    """The configured main model, or None when the file is absent (the site then shows standard SNOWPACK first)."""
    if not Path(path).is_file():
        return None
    return MainModel.model_validate(json.loads(Path(path).read_text()))


def model_parts(genome):
    """(genes, a new extension per run, agent version) of a column-model genome, as its lab agent uses them."""
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import process as pr

    if genome.family.value in ("process", "process_melt", "process_settle"):  # all built by ProcessAgent
        g = pr.genes_of(genome)
        return g, (lambda: pr.ProcessExt(g)), pr.AGENT_VERSION
    return dict(genome.genes), (lambda: None), cm.AGENT_VERSION


def code_version() -> str:
    """sha256 (16 hex) of the column model's source and this module: what makes a profile, besides genes and weather."""
    import snowagent.lab.agents.column as cm
    import snowagent.lab.agents.common as common
    import snowagent.lab.agents.process as pr

    h = hashlib.sha256()
    for mod in (cm, common, pr, hardness_fix, grain_blend, layer_cuts):
        h.update(Path(mod.__file__).read_bytes())
    h.update(Path(__file__).read_bytes())
    h.update(hardness_fix.fix_hash().encode())  # ADR-177: the hardness fix's fitted trees
    h.update(layer_cuts.odds_hash().encode())  # ADR-790: the usual layer thicknesses (the networks' hash is in the code)
    return h.hexdigest()[:16]


# --------------------------------------------------------------------------------------------- inputs


def lab_psum_factors(sources: pd.Series, plot_cfg: dict) -> np.ndarray:
    """Per hour, the factor the lab applies to the plot's precipitation (ADR-106): raw on GFS hours, the ERA5 factor on
    reanalysis hours, the gauge factor otherwise."""
    gauge = float(plot_cfg.get("psum_factor", 1.0))
    era5 = float(plot_cfg.get("era5_psum_factor", gauge))
    s = sources.astype(str)
    return np.where(s.str.startswith("gfs"), 1.0, np.where(s.str.startswith("era5"), era5, gauge))


def column_inputs(pf, smet: pd.DataFrame, plot_cfg: dict, hs: pd.Series | None):
    """The column's ``Forcing`` from the site's plot forcing (``pf``, with the site's uniform gauge factor already in
    its precipitation) and its unit forcing ``smet``; the clock is hours after ``smet``'s first hour."""
    from snowagent.lab.agents.column import Forcing

    idx = smet.index
    ref = idx[0]
    src = pf.sources["psum"].reindex(idx).fillna("missing")
    site_factor = float(plot_cfg.get("psum_factor", 1.0))
    raw = smet["PSUM"].to_numpy(dtype=float) / site_factor
    psum = np.nan_to_num(raw, nan=0.0).clip(min=0.0) * lab_psum_factors(src, plot_cfg)
    gfs = src.astype(str).str.startswith("gfs").to_numpy()
    lw = smet["ILWR"].ffill().bfill().to_numpy(dtype=float)
    if not np.isfinite(lw).all():
        raise ValueError("no incoming longwave in the forcing")
    t = ((idx - ref) / pd.Timedelta(hours=1)).to_numpy(dtype=float)
    hs_arr = None if hs is None else hs.reindex(idx).to_numpy(dtype=float)
    return Forcing(t=t, ta=smet["TA"].to_numpy(dtype=float) - 273.15, rh=smet["RH"].to_numpy(dtype=float),
                   vw=smet["VW"].to_numpy(dtype=float), sw=smet["ISWR"].to_numpy(dtype=float), lw=lw, psum=psum,
                   measured=~gfs, hs=hs_arr,
                   dw=smet["DW"].to_numpy(dtype=float) if "DW" in smet else None), ref


def start_pits(records: list[dict], site_code: str, ref: pd.Timestamp) -> list[tuple[dict, object]]:
    """The plot's pits with layers as the column starts from them (the lab's ``VisiblePit``: layers, temperatures and
    snow depth, times on the forcing's clock), oldest first. A record the lab's import refuses is left out."""
    from snowagent.lab.ingest.profiles import profile_from_observed
    from snowagent.lab.schemas.benchmark import VisibleLayer, VisiblePit
    from snowagent.lab.schemas.common import SiteCode

    fields = set(VisibleLayer.model_fields)
    out = []
    for rec in records:
        try:
            p = profile_from_observed(rec, SiteCode(site_code))
        except (ValueError, TypeError):
            continue
        if not p.layers:
            continue
        t = pd.Timestamp(p.observed_at)
        t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
        layers = [VisibleLayer(**{k: v for k, v in ly.model_dump().items() if k in fields}) for ly in p.layers]
        vp = VisiblePit(pit_key=f"pit_{len(out) + 1:02d}", t_rel_h=(t - ref) / pd.Timedelta(hours=1),
                        day_of_year=min(t.dayofyear, 366), season_offset=0, available_rel_h=(t - ref) / pd.Timedelta(hours=1),
                        availability_assumption="observed_at", snow_depth_m=p.snow_depth_m,
                        profile_depth_m=p.profile_depth_m, temperatures=p.temperatures, layers=layers)
        out.append((rec, vp))
    out.sort(key=lambda x: x[1].t_rel_h)
    return out


# --------------------------------------------------------------------------------------------- output


SECOND_BITS = {"RG": 8, "FC": 16, "DH": 32, "DF": 64}  # ADR-504: the layer's second grain type in the row's flags


def second_flag(grain: str, second: str | None) -> int:
    """The flag bit of a layer's second grain type; 0 without one, or when the first code already says it (FCxr is
    facets with rounds, RGxf rounds with facets)."""
    if not second or (grain[:4], second) in (("FCxr", "RG"), ("RGxf", "FC")):
        return 0
    return SECOND_BITS.get(second, 0)


def site_rows(col, g: dict, pit, fix: tuple | None = None, weather_only: tuple | None = None) -> list[list]:
    """The column as the site's display layers (top first): [top_cm, bottom_cm, grain, hardness, density, temp_c,
    lwc_pct, flags] (heights above ground; flags bit 1 crust, bit 2 persistent grain form, bit 4 drawn as rounding
    facets on the weather-only run's second opinion and not a weak layer, ADR-278; bits 8, 16, 32 and 64 a second
    grain type, rounded grains, facets, depth hoar or fragments, ADR-504), the layers the lab scores
    (``layers_from_column``) with temperature and liquid water averaged over their elements. ``weather_only``: the
    same hour's weather-only column as (element thicknesses, classes), for a run from a pit with the rule on."""
    from snowagent.lab.agents import process as pr
    from snowagent.lab.agents.column import layers_from_column, mark_mixed

    if not len(col):
        return []
    hs = col.hs
    tops = np.cumsum(col.dz)
    bots = tops - col.dz
    water_pct = np.where(col.dz > 0, col.water / 1000.0 / np.maximum(col.dz, 1e-9) * 100.0, 0.0)
    rows = []
    naming = None
    if grain_blend.is_on(g):  # ADR-960: names and cuts in one search, as the lab's agent draws them (ADR-900)
        if not grain_blend.joint(g):
            raise ValueError("the site draws proc_grain_blend v1-cuts only")
        if fix is None:
            raise ValueError("proc_grain_blend needs the run's weather; switch it off for a column without it")
        wx, t_valid, site_code, doy = fix
        shares = grain_blend.run_shares(wx, t_valid, pit, site_code, doy, str(g["proc_grain_blend"]))
        if shares is not None:
            naming = pr.naming_of(g, shares, *(weather_only if weather_only is not None and pit is not None else ()))
    layers = layers_from_column(col, g, pit, fix[3] if fix is not None else None, fix[2] if fix is not None else "",
                                naming)
    if fix is not None and hardness_fix.is_on(g):  # ADR-177: (forcing, valid hour, plot code, day of year)
        wx, t_valid, site_code, doy = fix
        hardness_fix.apply(layers, hs, wx, t_valid, pit, site_code, doy, guard=str(g.get("proc_hardfix_guard", "off")),
                           step=str(g.get("proc_hardfix_step", "off")))
    if naming is None and weather_only is not None and pit is not None and pr.second_opinion_on(g):  # ADR-278, as the lab
        pr.second_opinion_layers(layers, hs, weather_only[0], weather_only[1], str(g["proc_pit_second"]),
                                 float(g.get("proc_pit_second_frac", 0.5)), float(g.get("proc_pit_second_prob", 0.0)),
                                 keep=str(g.get("proc_pit_second_keep", "off")) == "on")
    mark_mixed(col, layers)  # ADR-504: display only, after every rule that may change a layer
    for ly in layers:
        top_h, bot_h = hs - ly.top, hs - ly.bottom
        ov = np.clip(np.minimum(tops, top_h) - np.maximum(bots, bot_h), 0.0, None)
        w = ov.sum()
        temp = float((col.T * ov).sum() / w) if w > 0 else float("nan")
        lwc = float((water_pct * ov).sum() / w) if w > 0 else 0.0
        grain = ly.grain or ""
        not_weak = bool(ly.extra.get("not_weak"))
        flags = ((1 if grain.startswith(("MFcr", "IF")) else 0) | (4 if not_weak else 0)
                 | (2 if grain[:2] in ("FC", "DH", "SH") and not not_weak else 0)
                 | (0 if not_weak else second_flag(grain, ly.extra.get("second"))))
        rows.append([max(round(top_h * 100, 1), 0.0), max(round(bot_h * 100, 1), 0.0), grain,
                     None if ly.hardness_index is None else round(float(ly.hardness_index), 2),
                     None if ly.density is None else round(float(ly.density)),
                     None if not math.isfinite(temp) else round(min(temp, 0.0), 1), round(lwc, 1), flags])
    return [r for r in rows if r[0] > r[1]]


def step_season(wx, times: pd.DatetimeIndex, starts: list[tuple[dict, object]], g: dict, new_ext, site_code: str,
                want, sk38_days: dict | None = None) -> tuple[list[dict], pd.Series, list[dict]]:
    """The season as consecutive column runs: from snow-free to the first start pit, then from each pit to the next
    (``starts``: ``start_pits``). Returns the profiles at the hours ``want(time)`` selects (time order), the hourly
    modelled depth (m) and the pits the runs started from. ``sk38_days``: filled with each day's 18 UTC column as
    SK38-CCL layers (``web.sk38_series``, ADR-1025; a display extra that never stops the run)."""
    from snowagent.lab.agents import process as pr
    from snowagent.lab.agents.column import run_hours

    horizon = float(wx.t[-1])
    profiles: dict[str, dict] = {}
    hs_hourly = pd.Series(np.nan, index=times)
    used: list[dict] = []
    segments = [(None, None), *starts]
    second = pr.second_opinion_on(g) and bool(starts)  # ADR-278: the snow-free run carries on as the second opinion
    weather_only: dict[str, tuple] = {}
    for k, (rec, pit) in enumerate(segments):
        nxt = segments[k + 1][1] if k + 1 < len(segments) else None
        stop = nxt.t_rel_h if nxt is not None else math.inf
        if pit is not None and pit.t_rel_h > horizon:
            break
        if pit is not None:
            used.append({"id": rec["profile_id"], "t": pd.Timestamp(rec["obs_time_utc"]).strftime("%Y-%m-%dT%H:%M")})
        end = horizon if (second and pit is None) else min(horizon, stop + 1.0)
        ext = new_ext()
        ext.doy = float(min(times[0].dayofyear, 365))  # ADR-297: the calendar genes need the date of hour 0
        for col, _notes, i in run_hours(wx, pit, g, ext, site_code, end):
            if i < 0:
                continue
            if wx.t[i] >= stop - 1e-6:  # the next pit starts its own run from this hour
                if second and pit is None and want(times[i]):
                    weather_only[times[i].strftime("%Y-%m-%dT%H")] = (col.dz.copy(), list(col.cls))
                continue
            ts = times[i]
            hs_hourly.iloc[i] = col.hs
            if want(ts):
                swe = float(col.ice.sum() + col.water.sum()) if len(col) else 0.0
                key = ts.strftime("%Y-%m-%dT%H")
                profiles[key] = {"t": key, "hs": round(col.hs * 100, 1), "swe": round(swe),
                                 "L": site_rows(col, g, pit, (wx, float(wx.t[i]), site_code,
                                                              ts.dayofyear + ts.hour / 24.0), weather_only.get(key))}
                if sk38_days is not None and ts.hour == sk38_series.DAY_HOUR:
                    try:
                        sk38_days[key[:10]] = sk38_series.day(key[:10], col.hs * 100, sk38_series.column_layers(col))
                    except Exception:  # noqa: BLE001
                        pass
    return [profiles[k] for k in sorted(profiles)], hs_hourly, used


def weather_spread(wx, times: pd.DatetimeIndex, starts: list[tuple[dict, object]], g: dict, new_ext, site_code: str,
                   nowcast: list[dict], key: str, copies: int | None = None) -> dict:
    """ADR-580: the season stepped ``copies`` more times on slightly different weather (``weather_copies.perturbed``),
    and for the daily 18 UTC profiles and the latest one of ``nowcast`` the share of copies that draw another grain
    group in each shown layer (``d``, one list per time of ``t``, in the order of that profile's layers). The shown
    profiles are not changed."""
    from snowagent.web import weather_copies as wc

    n = wc.N_COPIES if copies is None else copies
    shown = {pr["t"]: pr["L"] for pr in nowcast if pr["t"].endswith("T18")}
    if nowcast:
        shown[nowcast[-1]["t"]] = nowcast[-1]["L"]
    want = lambda ts: ts.strftime("%Y-%m-%dT%H") in shown  # noqa: E731
    runs = []
    for k in range(1, n + 1):
        prof, _hs, _used = step_season(wc.perturbed(wx, k, key), times, starts, g, new_ext, site_code, want)
        runs.append({pr["t"]: pr["L"] for pr in prof})
    keys = sorted(shown)
    return {"version": wc.VERSION, "decision": wc.DECISION, "copies": n,
            "weather": {"temperature_sd_k": wc.SD_T, "precipitation_log_sd": wc.SD_P, "sun_log_sd": wc.SD_SW,
                        "wind_log_sd": wc.SD_VW, "drift_hours": [wc.TAU_SLOW_H, wc.TAU_P_H]},
            "t": keys, "d": [wc.layer_disagreement(shown[t], [r.get(t, []) for r in runs]) for t in keys]}


def run_main_season(plot: str, y: int, model: MainModel, now: pd.Timestamp | None = None, spec=None,
                    observed: Path | None = None, forecasts: dict | bool | None = None,
                    spread: bool = False, ten_day: bool = False) -> dict:
    """The main model's run of season ``y`` at ``plot``: profiles every 6 h (daily at 18 UTC in a reanalysis season),
    daily snow depth and a score at each pit, with the run's traceability. With ``forecasts`` (True, or the previous
    forecasts file to reuse issues from) a measured season also gets its 72 h forecasts under ``"_forecasts"``
    (``main_forecasts``, ADR-222), and with ``spread`` its weather copies' disagreement under ``"_spread"``
    (``weather_spread``, ADR-580); with ``ten_day`` its ten-day range under ``"_ten_day"`` (``ops.ten_day``, ADR-690)."""
    from snowagent.baseline.evaluate import plot_pits
    from snowagent.baseline.run import plot_unit
    from snowagent.baseline.snow_depth import observed_snow_depth, snow_depth_plan
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
    from snowagent.web.build import OBSERVED, _pit_record, _plot_cfg, _score, season_forcing, station_loader

    genome = model.checked_genome(spec)
    g, new_ext, agent_version = model_parts(genome)
    cfg = _plot_cfg(plot)
    p = cfg["plots"][plot]
    pf, start, end, mode = season_forcing(plot, y, now)
    measured = mode in ("station", "live")
    unit = plot_unit(plot, p["lat"], p["lon"], p["elevation_m"])
    smet = build_unit_forcing(pf.data, p["lat"], p["lon"], p["elevation_m"], unit, ForcingConfig()).smet
    smet = smet[(smet.index >= start) & (smet.index <= end)]
    hs = switch = None
    if measured:
        hs, switch = snow_depth_plan(observed_snow_depth(p.get("hs_check", []), station_loader(cfg)), smet.index, start, end)
    wx, ref = column_inputs(pf, smet, p, hs)
    site_code = PLOT_CODES[plot]
    pits, _excluded = plot_pits(Path(observed or OBSERVED), plot, start, end)
    starts = start_pits(pits, site_code, ref)
    every_h = OUTPUT_EVERY_H if measured else 24
    want = (lambda ts: ts.hour % OUTPUT_EVERY_H == 0) if measured else (lambda ts: ts.hour == 18)
    sk38_days: dict[str, list] = {}  # SK38-CCL by day and layer for its research page (ADR-1025)
    nowcast, hs_hourly, used = step_season(wx, smet.index, starts, g, new_ext, site_code, want, sk38_days)
    days = pd.date_range(start.floor("D"), end.floor("D"), freq="D")
    hs_daily = hs_hourly.resample("D").mean()
    pit_scores = []
    for o in pits:  # each pit against the last profile before it: from the run of the pit before, never this one
        t = pd.Timestamp(o["obs_time_utc"])
        t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
        rec = _pit_record(o)
        before = [pr for pr in nowcast if pd.Timestamp(pr["t"] + ":00", tz="UTC") <= t]
        if not before:
            continue
        near = before[-1]
        dt_h = (t - pd.Timestamp(near["t"] + ":00", tz="UTC")) / pd.Timedelta(hours=1)
        pit_scores.append({"id": rec["id"], "pit_t": rec["t"], "t": near["t"],
                           **(_score(o, near["L"]) if dt_h <= 13 and near["L"] else {})})
    try:  # the deep slab flags of each day (research page, ADR-251): never stops the run
        from snowagent.web.deep_slab import season_days

        deep_slab = season_days(nowcast, wx, smet.index, g)
    except Exception:  # noqa: BLE001
        deep_slab = None
    spread_out = None
    if spread and measured:  # ADR-580: never stops the run
        try:
            spread_out = weather_spread(wx, smet.index, starts, g, new_ext, site_code, nowcast, f"{plot}|{y}")
        except Exception:  # noqa: BLE001
            spread_out = None
    ten_day_out = None
    if ten_day and measured:  # ADR-690: never stops the run; build_main reports a failure
        from snowagent.ops.ten_day import plot_range

        try:
            ten_day_out = plot_range(plot, wx, smet.index, starts, g, new_ext, site_code, now)
        except Exception as exc:  # noqa: BLE001
            ten_day_out = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    fh = hashlib.sha256()
    for a in (wx.t, wx.ta, wx.rh, wx.vw, wx.sw, wx.lw, wx.psum, wx.measured.astype(float),
              wx.hs if wx.hs is not None else np.zeros(0)):
        fh.update(np.ascontiguousarray(np.round(a, 6)).tobytes())
    fhash = fh.hexdigest()[:16]
    ghash = genome.genome_hash
    cver = code_version()
    season = f"{y}-{y + 1}"
    snowfall = ({"source": "snow depth sensor", "until_utc": switch.strftime("%Y-%m-%dT%H"),
                 "stations": p.get("hs_check", []), "then": "precipitation"} if switch is not None
                else {"source": "precipitation"} | ({"reason": "too few snow depth sensor readings"} if measured else {}))
    return {"id": genome.agent_id, "name": model.name, "label": LABEL, "family": genome.family.value,
            "genome_hash": ghash, "genes": genome.genes, "source": model.source.model_dump(),
            "chosen_utc": model.chosen_utc, "decision": model.decision, "snowfall": snowfall,
            "run_id": f"main-{plot}-{season}-{genome.agent_id}-{cver[:8]}-{fhash[:8]}", "forcing_hash": fhash,
            "engine": {"version": f"lab {genome.family.value} model {agent_version} (no SNOWPACK)",
                       "code_version": cver, "config_hash": ghash[:16]},
            "mode": mode, "nowcast_every_h": every_h, "nowcast": nowcast,
            "restarts": {"method": "layers", "pits": used, "profile_ids": [u["id"] for u in used]},
            "daily": {"d0": days[0].strftime("%Y-%m-%d"),
                      "hs_model": [None if pd.isna(v) else round(v * 100, 1) for v in hs_daily.reindex(days)]},
            "pits": pit_scores} | ({"_deep_slab": deep_slab} if deep_slab is not None else {}) | (
        {"_sk38": [sk38_days[k] for k in sorted(sk38_days)]} if sk38_days else {}) | (
        {"_spread": spread_out} if spread_out is not None else {}) | (
        {"_ten_day": ten_day_out} if ten_day_out is not None else {}) | (
        {"_forecasts": main_forecasts(plot, cfg, unit, smet, wx, ref, starts, g, new_ext, site_code,
                                      {"genome_hash": ghash, "code_version": cver, "id": genome.agent_id,
                                       "name": model.name},
                                      forecasts if isinstance(forecasts, dict) else None)}
        if forecasts and measured else {})


# --------------------------------------------------------------------------------------------- forecasts (ADR-222)
def forecast_forcing(wx, times: pd.DatetimeIndex, ref: pd.Timestamp, issue: pd.Timestamp, fc: pd.DataFrame):
    """The season's forcing ``wx`` (hours ``times``) up to ``issue``, then the forecast hours of ``fc`` (unit forcing
    at the plot, SMET columns): precipitation raw (not measured: no gauge or snowfall gene), no sensor depth."""
    from dataclasses import replace

    n = int((times <= issue).sum())
    k = len(fc)
    cat = lambda a, b: np.concatenate([a[:n], b])  # noqa: E731
    col = lambda name: fc[name].to_numpy(dtype=float)  # noqa: E731
    out = replace(wx, t=cat(wx.t, ((fc.index - ref) / pd.Timedelta(hours=1)).to_numpy(dtype=float)),
                  ta=cat(wx.ta, col("TA") - 273.15), rh=cat(wx.rh, col("RH")), vw=cat(wx.vw, col("VW")),
                  sw=cat(wx.sw, col("ISWR")), lw=cat(wx.lw, fc["ILWR"].ffill().bfill().to_numpy(dtype=float)),
                  psum=cat(wx.psum, np.nan_to_num(col("PSUM"), nan=0.0).clip(min=0.0)),
                  measured=cat(wx.measured, np.zeros(k, bool)),
                  hs=None if wx.hs is None else cat(wx.hs, np.full(k, np.nan)),
                  dw=None if wx.dw is None else cat(wx.dw, col("DW") if "DW" in fc else np.zeros(k)),
                  gauge=None if wx.gauge is None else cat(wx.gauge, np.zeros(k, bool)))
    return out, times[:n].append(fc.index)


def main_forecasts(plot: str, cfg: dict, unit, smet: pd.DataFrame, wx, ref: pd.Timestamp, starts, g: dict, new_ext,
                   site_code: str, model: dict, previous: dict | None = None) -> dict:
    """72 h forecasts of the main model for every 00 UTC issue of the season with a forecast run (the site's
    ``forecast_source``: HRDPS for 48 h then GFS, or GFS) and measured weather up to the issue hour. Each issue runs
    the season to the issue hour on measured weather (restarting from the pits dug before it), then on the forecast
    alone. An issue of ``previous`` made by the same genome and code is kept as it is. The newest issue also gets the
    snow depths of the same forecast on each of nine weather models (``models``, ADR-611), when they were fetched."""
    from snowagent.ops import ai_backup, model_blend, model_runs
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
    from snowagent.web.build import _dirs, _forecast_weather

    blend_cfg = model_blend.load_config() if model_blend.CONFIG.exists() else {"enabled": False}
    p, dirs = cfg["plots"][plot], _dirs(cfg)
    source = cfg.get("forecast_source") or (cfg.get("site") or {}).get("forecast_source", "gfs")
    same = (previous or {}).get("model", {})
    keep = ({r["issue"]: r for r in (previous or {}).get("issues", [])}
            if same.get("genome_hash") == model["genome_hash"] and same.get("code_version") == model["code_version"]
            and (previous or {}).get("forecast_source") == source else {})
    times = smet.index
    issues = [t for t in times if t.hour == 0 and t > times[0]]
    out, reused = [], 0
    for issue in issues:
        key = issue.strftime("%Y-%m-%dT%H")
        # ADR-611: the newest issue is run again when the nine weather models arrived after it was made
        late = issue == issues[-1] and "models" not in keep.get(key, {}) and model_runs.day_path(
            issue, model_runs.ARCHIVE).exists()
        if key in keep and not late:
            out.append(keep[key])
            reused += 1
            continue
        fw, gelev, info = _forecast_weather(issue, p["gfs_point"], source,
                                            **({"hrdps_dir": dirs["hrdps"]} if dirs["hrdps"] else {}),
                                            gfs_dir=dirs["gfs"])
        if fw is None:
            continue
        fw = fw[(fw.index > issue) & (fw.index <= issue + pd.Timedelta(hours=FC_HOURS))].dropna()
        if len(fw) < FC_HOURS:
            continue
        fc = build_unit_forcing(fw, p["lat"], p["lon"], gelev, unit, ForcingConfig()).smet
        fc = fc[(fc.index > issue) & (fc.index <= issue + pd.Timedelta(hours=FC_HOURS))]
        # ADR-405: day 3 snowfall water from the average of several models, when that day's file is there; if not, from
        # the AI forecast backup (ADR-890)
        blend = ai_backup.day3_psum(issue, plot, blend_cfg)
        if blend is not None:
            fc = fc.copy()
            fc.loc[blend[0].index, "PSUM"] = blend[0].to_numpy()
            info = {**info, "day3_snowfall": blend[1]}
        fwx, ftimes = forecast_forcing(wx, times, ref, issue, fc)
        t_issue = float(fwx.t[int((ftimes <= issue).sum()) - 1])
        before = [s for s in starts if s[1].t_rel_h <= t_issue]
        want = {issue + pd.Timedelta(hours=h) for h in range(OUTPUT_EVERY_H, FC_HOURS + 1, OUTPUT_EVERY_H)}
        prof, _hs, used = step_season(fwx, ftimes, before, g, new_ext, site_code, want.__contains__)
        fh = hashlib.sha256()  # ADR-271: every variable over the whole run, measured hours and forecast alike
        for name in ("t", "ta", "rh", "vw", "sw", "lw", "psum", "dw"):
            a = getattr(fwx, name, None)
            if a is not None:
                fh.update(name.encode() + np.ascontiguousarray(np.round(np.asarray(a, float), 6)).tobytes())
        nine = None
        if issue == issues[-1]:  # ADR-611: the same forecast on each of nine weather models; never stops the run
            try:
                nine = model_runs.spread(plot, issue, fwx, ftimes, before[-1][1] if before else None, g, new_ext,
                                         site_code, archive=model_runs.ARCHIVE)
            except Exception:  # noqa: BLE001
                nine = None
        out.append({"issue": key, "weather": info, "forecast_surface_m": round(gelev),
                    "forcing_hash": fh.hexdigest()[:16], "forcing_hash_scope": "all variables, whole run",
                    "restart_pit": used[-1]["id"] if used else None,
                    "restart_pits": [u["id"] for u in used], "P": prof,
                    "wx": {"ta": (fc.TA - 273.15).round(1).tolist(), "rh": (fc.RH * 100).round().tolist(),
                           "vw": fc.VW.round(1).tolist(), "iswr": fc.ISWR.round().tolist(),
                           "psum": fc.PSUM.clip(lower=0).round(2).tolist()},
                    **({"models": nine} if nine else {})})
    return {"label": FC_LABEL, "hours": FC_HOURS, "forecast_source": source, "model": model, "issues": out,
            "reused": reused}


def build_main(y: int, out_dir: Path, now: pd.Timestamp | None = None, config: Path = CONFIG,
               seasons: list[int] | None = None, spec=None, observed: Path | None = None) -> dict:
    """Run the main model at every plot for season ``y`` (or each of ``seasons``, a backfill) and write the files the
    site reads; ``write_index`` lists each season's file in sites.json (key ``main``). Never raises for one plot: a
    failure is a warning and the plot keeps its last file (the page says when that run was made), so standard
    SNOWPACK's output and the deploy check (ADR-045) are untouched. Each file names the model that made it, so past
    seasons run by an earlier main model stay labelled with that model until they are run again."""
    from snowagent.web.build import SITES

    now = now or pd.Timestamp.now(tz="UTC")
    out_dir = Path(out_dir)
    warnings: list[dict] = []
    try:
        model = load_main(config)
        genome = model.checked_genome(spec) if model is not None else None
    except (ValueError, OSError) as exc:
        model = genome = None
        warnings.append({"level": "warning", "source": "main_model",
                         "message": f"main model not run ({config}): {str(exc).splitlines()[0][:200]}; the site "
                                    "shows standard SNOWPACK first"})
    index_path = out_dir / "main_model.json"
    if model is None:
        if index_path.exists():
            index_path.unlink()  # no main model: the page shows standard SNOWPACK first again
        return {"model": None, "plots": {}, "warnings": warnings}
    built: dict[str, list[str]] = {}
    fc_built: list[str] = []
    deep_built = sk38_built = False
    ranges: dict[str, dict] = {}  # ADR-690: each plot's ten-day range
    for yy in seasons or [y]:
        season = f"{yy}-{yy + 1}"
        for plot in SITES:
            ff = out_dir / plot / f"{season}_main_forecasts.json"
            fc_arg = None
            if yy == y:  # the live season: the main model's 72 h forecasts too (ADR-222), reusing unchanged issues
                try:
                    fc_arg = json.loads(ff.read_text()) if ff.exists() else True
                except (OSError, ValueError):
                    fc_arg = True
            try:
                run = (run_main_season(plot, yy, model, now, spec, observed, forecasts=fc_arg, spread=True, ten_day=True) if fc_arg
                       else run_main_season(plot, yy, model, now, spec, observed))
            except Exception as exc:  # noqa: BLE001 - the main model never stops the update
                kept = (out_dir / plot / f"{season}_main.json").exists()
                warnings.append({"level": "warning", "source": f"main_model:{plot}",
                                 "message": f"main model {model.name} at {SITES[plot]} {season}: "
                                            f"{type(exc).__name__}: {str(exc)[:200]}; "
                                            + ("the page keeps its last run" if kept else "standard SNOWPACK shown")})
                continue
            f = out_dir / plot / f"{season}_main.json"
            f.parent.mkdir(parents=True, exist_ok=True)
            deep = run.pop("_deep_slab", None)  # the research page's deep slab flags (ADR-251)
            if deep is not None:
                try:
                    from snowagent.web import deep_slab as ds

                    ds.write_season(out_dir.parent / "research-data" / "deep_slab", plot, season, run, deep)
                    deep_built = True
                except OSError:
                    pass
            sk = run.pop("_sk38", None)  # SK38-CCL by day and layer (ADR-1025)
            if sk:
                try:
                    sk38_series.write_plot(out_dir.parent / "research-data" / "sk38", plot, season, run, sk)
                    sk38_built = True
                except OSError:
                    pass
            td = run.pop("_ten_day", None)
            if td is not None and "error" in td:
                warnings.append({"level": "warning", "source": f"ten_day:{plot}",
                                 "message": f"no ten-day range at {SITES[plot]}: {td['error']}"})
            elif td is not None:
                ranges[plot] = td
            # ADR-580: where slightly different weather changes the layers. A failed day keeps the last file: the
            # page uses it only with the run it was made for (run_id).
            sp = run.pop("_spread", None)
            sf = out_dir / plot / f"{season}_main_spread.json"
            if sp is not None:
                sf.write_text(json.dumps({"label": LABEL, "site": plot, "season": season,
                                          "generated_utc": now.isoformat(timespec="seconds"),
                                          "run_id": run.get("run_id"), **sp}, separators=(",", ":")))
            fcs = run.pop("_forecasts", None)
            if fcs is not None:
                reused = fcs.pop("reused", 0)
                ff.write_text(json.dumps({"site": plot, "season": season, "generated_utc": now.isoformat(timespec="seconds"),
                                          **fcs, "initial_state_run_id": run.get("run_id")}, separators=(",", ":")))
                fc_built.append(f"{plot} {season}: {len(fcs['issues'])} issues "
                                                         f"({reused} kept)")
            f.write_text(json.dumps({"label": LABEL, "site": plot, "season": season,
                                     "generated_utc": now.isoformat(timespec="seconds"), "main": run},
                                    separators=(",", ":")))
            built.setdefault(plot, []).append(season)
    if y in (seasons or [y]):
        from snowagent.ops.ten_day import write_file

        write_file(out_dir, ranges, {"id": genome.agent_id, "name": model.name, "genome_hash": genome.genome_hash,
                                     "code_version": code_version()}, now)
    if deep_built:
        from snowagent.web import deep_slab as ds

        ds.write_index(out_dir.parent / "research-data" / "deep_slab", dict(SITES))
    if sk38_built:
        sk38_series.write_index(out_dir.parent / "research-data" / "sk38", dict(SITES))
    index = {"label": LABEL, "generated_utc": now.isoformat(timespec="seconds"),
             "model": {"id": genome.agent_id, "name": model.name, "family": genome.family.value,
                       "genome_hash": genome.genome_hash, "source": model.source.model_dump(),
                       "chosen_utc": model.chosen_utc, "decision": model.decision}}
    out_dir.mkdir(parents=True, exist_ok=True)
    index_path.write_text(json.dumps(index, indent=1))
    return {"model": genome.agent_id, "plots": built, "forecasts": fc_built, "ten_day": sorted(ranges),
            "warnings": warnings}
