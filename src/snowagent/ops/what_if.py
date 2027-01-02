"""What-if runs of the main model on the profiles page (owner list, 2026-12-24; ADR-695).

"What would 30 cm of new snow do to this snowpack?" The main model answers by running its latest 72 h forecast again
on changed weather, from the same pit and the same measured weather up to the issue hour:

* ``storm``: ``STORM_CM`` of new snow in the forecast's first ``STORM_H`` hours, spread evenly, in place of the snow
  the forecast has there. It is sized so that the snowpack stands that much higher at the end of the storm than with
  no snow in those hours (the new snow settles while it falls, so more than that falls). Storm weather goes with it:
  between ``STORM_MIN_TA`` and ``STORM_MAX_TA`` C as in past storms, damp, overcast, little sun; the forecast's
  wind. Then the forecast's own weather.

A "3 degrees warmer" what-if was built and left out (owner, 2026-12-24): on past warm spells it brought the profile no
closer to the pits.

How they were checked on past winters is in ``web/research-data/what_if.json`` and ADR-695. Nothing here changes the main run or its forecasts
(principle 4): each what-if is a separate run, written to ``web/data/<plot>/<season>_main_whatif.json`` with the
issue, the genome, the code version and its forcing hash. A what-if is a model answer to made-up weather, not a
forecast.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.ops import main_model as mm

VERSION = "what-if-1"
DECISION = "ADR-695"
STORM_CM, STORM_H = 30.0, 24
STORM_MIN_TA, STORM_MAX_TA = -9.0, -3.0  # deg C: 9 in 10 past storms of 20 to 45 cm in a day were warmer than -9
STORM_MIN_RH, STORM_SUN = 0.90, 0.4  # fraction, factor on incoming shortwave
LEADS = (24, 48, 72)  # the profiles kept, hours after the issue
SIGMA_SB = 5.670374e-8
LABEL = ("What-if: the main model's latest forecast run again on made-up weather. Not a forecast of what will happen. "
         "Research and decision support only, not an avalanche forecast.")


# --------------------------------------------------------------------------------------------- the recipes
def storm(wx, i0: int, fall_m: float, g: dict, hours: int = STORM_H):
    """``wx`` with ``fall_m`` of snow (depth as it lands, before it settles) spread evenly over the ``hours`` from
    ``i0``, in place of the precipitation there, on storm weather. 0 gives the same weather with no snow."""
    from snowagent.lab.agents.common import new_snow_density

    s = slice(i0, i0 + hours)
    ta, rh, sw, lw, psum = (a.copy() for a in (wx.ta, wx.rh, wx.sw, wx.lw, wx.psum))
    ta[s] = np.clip(ta[s], STORM_MIN_TA, STORM_MAX_TA)
    rh[s] = np.maximum(rh[s], STORM_MIN_RH)
    sw[s] = sw[s] * STORM_SUN
    lw[s] = np.maximum(lw[s], SIGMA_SB * (ta[s] + 273.15) ** 4)  # overcast
    n = len(ta[s])
    psum[s] = fall_m / max(n, 1) * new_snow_density(ta[s], wx.vw[s], g)
    return replace(wx, ta=ta, rh=rh, sw=sw, lw=lw, psum=psum)


def sized_storm(wx, i0: int, rise_m: float, g: dict, depth_after, hours: int = STORM_H):
    """The storm that leaves the snowpack ``rise_m`` higher after ``hours`` than no snow would. ``depth_after(wx)``
    runs the model and returns its depth (m) at the storm's end. Returns (forcing, snow that fell in m)."""
    dry = depth_after(storm(wx, i0, 0.0, g, hours))
    fall = rise_m * 1.2
    for _ in range(2):
        rise = depth_after(storm(wx, i0, fall, g, hours)) - dry
        if rise <= 0 or abs(rise - rise_m) < 0.005:
            break
        fall = fall * float(np.clip(rise_m / rise, 0.5, 2.0))
    return storm(wx, i0, fall, g, hours), fall


def forcing_hash(wx) -> str:
    """As the forecasts' own hash (ADR-271): every variable over the whole run."""
    h = hashlib.sha256()
    for name in ("t", "ta", "rh", "vw", "sw", "lw", "psum", "dw"):
        a = getattr(wx, name, None)
        if a is not None:
            h.update(name.encode() + np.ascontiguousarray(np.round(np.asarray(a, float), 6)).tobytes())
    return h.hexdigest()[:16]


# --------------------------------------------------------------------------------------------- one plot
def run_what_ifs(wx, times: pd.DatetimeIndex, issue: pd.Timestamp, starts, g: dict, new_ext, site_code: str) -> list[dict]:
    """The what-ifs of one issue. ``wx`` (hours ``times``): measured weather up to ``issue``, then the forecast."""
    i0 = int((times <= issue).sum())
    want = {issue + pd.Timedelta(hours=h) for h in LEADS}
    before = [s for s in starts if s[1].t_rel_h <= float(wx.t[i0 - 1])]

    def run(w):
        prof, hs, _used = mm.step_season(w, times, before, g, new_ext, site_code, want.__contains__)
        return prof, hs

    def depth_after(w):
        n = i0 + STORM_H  # nothing after the storm matters here
        cut = replace(w, **{k: v[:n] for k, v in vars(w).items() if isinstance(v, np.ndarray)})
        return float(mm.step_season(cut, times[:n], before, g, new_ext, site_code, lambda _t: False)[1].iloc[-1])

    out = []
    w, fall = sized_storm(wx, i0, STORM_CM / 100.0, g, depth_after)
    out.append({"id": "storm", "forcing_hash": forcing_hash(w), "P": run(w)[0],
                "water_mm": round(float(w.psum[i0:i0 + STORM_H].sum())), "fell_cm": round(fall * 100),
                "in_place_of_mm": round(float(wx.psum[i0:i0 + STORM_H].sum()), 1)})
    return out


def _season_inputs(plot: str, y: int, now, observed):
    """The live season's inputs as ``main_model.run_main_season`` makes them."""
    from snowagent.baseline.evaluate import plot_pits
    from snowagent.baseline.run import plot_unit
    from snowagent.baseline.snow_depth import observed_snow_depth, snow_depth_plan
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
    from snowagent.web.build import OBSERVED, _plot_cfg, season_forcing, station_loader

    cfg = _plot_cfg(plot)
    p = cfg["plots"][plot]
    pf, start, end, mode = season_forcing(plot, y, now)
    unit = plot_unit(plot, p["lat"], p["lon"], p["elevation_m"])
    smet = build_unit_forcing(pf.data, p["lat"], p["lon"], p["elevation_m"], unit, ForcingConfig()).smet
    smet = smet[(smet.index >= start) & (smet.index <= end)]
    hs = None
    if mode in ("station", "live"):
        hs, _ = snow_depth_plan(observed_snow_depth(p.get("hs_check", []), station_loader(cfg)), smet.index, start, end)
    wx, ref = mm.column_inputs(pf, smet, p, hs)
    pits, _ = plot_pits(Path(observed or OBSERVED), plot, start, end)
    return cfg, p, unit, smet, wx, ref, mm.start_pits(pits, mm.PLOT_CODES[plot], ref)


def issue_forcing(plot: str, issue: pd.Timestamp, cfg: dict, p: dict, unit, wx, times: pd.DatetimeIndex, ref: pd.Timestamp):
    """(forcing, hours) of the forecast issued at ``issue``, as ``main_model.main_forecasts`` makes it; None without
    its weather. ``build_what_if`` checks the result against the hash the site's forecast was stored with."""
    from snowagent.ops import ai_backup, model_blend
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
    from snowagent.web.build import _dirs, _forecast_weather

    dirs = _dirs(cfg)
    source = cfg.get("forecast_source") or (cfg.get("site") or {}).get("forecast_source", "gfs")
    end = issue + pd.Timedelta(hours=mm.FC_HOURS)
    fw, gelev, _info = _forecast_weather(issue, p["gfs_point"], source,
                                         **({"hrdps_dir": dirs["hrdps"]} if dirs["hrdps"] else {}), gfs_dir=dirs["gfs"])
    if fw is None:
        return None
    fw = fw[(fw.index > issue) & (fw.index <= end)].dropna()
    fc = build_unit_forcing(fw, p["lat"], p["lon"], gelev, unit, ForcingConfig()).smet
    fc = fc[(fc.index > issue) & (fc.index <= end)]
    blend_cfg = model_blend.load_config() if model_blend.CONFIG.exists() else {"enabled": False}
    blend = ai_backup.day3_psum(issue, plot, blend_cfg)
    if blend is not None:
        fc = fc.copy()
        fc.loc[blend[0].index, "PSUM"] = blend[0].to_numpy()
    return mm.forecast_forcing(wx, times, ref, issue, fc)


def _still_answers(f: Path, rec: dict, model: dict) -> bool:
    """True when the what-if file ``f`` was made from the stored forecast ``rec`` of ``model`` by this version (ADR-1030).

    A season with a filled station gap can't always rebuild an issued forecast's weather to the last digit: the fill's
    constant offset is a mean over every station hour so far, so each new hour moves it. The stored forecast has not
    changed, so the what-if made from it still answers it."""
    try:
        old = json.loads(f.read_text())
    except (OSError, ValueError):
        return False
    return (isinstance(old, dict) and old.get("version") == VERSION and old.get("issue") == rec["issue"]
            and (old.get("forecast") or {}).get("forcing_hash") == rec["forcing_hash"] and old.get("model") == model
            and bool(old.get("runs")))


def build_what_if(y: int, out_dir: Path, now: pd.Timestamp | None = None, config: Path = mm.CONFIG,
                  observed: Path | None = None) -> dict:
    """Write each plot's what-ifs for the newest issue of its main model forecasts file. Never raises for one plot: a
    plot that fails, or whose forecast can't be reproduced exactly, loses its file, and the page hides the card.

    One exception (ADR-1030): when the forecast can't be reproduced but the what-if file already there was made from
    that same stored forecast (same issue, forcing hash, model and what-if version), the file is kept as it is. The
    plot is then in both ``plots`` and ``kept``."""
    from snowagent.web.build import SITES

    now = now or pd.Timestamp.now(tz="UTC")
    season, out_dir = f"{y}-{y + 1}", Path(out_dir)
    built, kept, warnings = [], [], []
    model = mm.load_main(config)
    if model is None:
        return {"plots": built, "kept": kept, "warnings": warnings}
    g, new_ext, _ = mm.model_parts(model.checked_genome())
    for plot, name in SITES.items():
        f = out_dir / plot / f"{season}_main_whatif.json"
        src = out_dir / plot / f"{season}_main_forecasts.json"
        try:
            if not src.exists():
                f.unlink(missing_ok=True)
                continue
            fcs = json.loads(src.read_text())
            if not fcs.get("issues"):
                f.unlink(missing_ok=True)
                continue
            rec = max(fcs["issues"], key=lambda r: r["issue"])
            if fcs["model"]["genome_hash"] != model.checked_genome().genome_hash:
                raise ValueError("the forecasts are from another main model")
            cfg, p, unit, smet, wx, ref, starts = _season_inputs(plot, y, now, observed)
            issue = pd.Timestamp(rec["issue"] + ":00", tz="UTC")
            made = issue_forcing(plot, issue, cfg, p, unit, wx, smet.index, ref)
            if made is None or forcing_hash(made[0]) != rec["forcing_hash"]:
                if _still_answers(f, rec, fcs["model"]):  # ADR-1030: the file on hand is this forecast's what-if
                    built.append(plot)
                    kept.append(plot)
                    continue
                raise ValueError(f"the weather of the {rec['issue']} forecast could not be reproduced")
            keep = {(issue + pd.Timedelta(hours=h)).strftime("%Y-%m-%dT%H") for h in LEADS}
            runs = run_what_ifs(*made, issue, starts, g, new_ext, mm.PLOT_CODES[plot])
            f.write_text(json.dumps(
                {"label": LABEL, "site": plot, "season": season, "generated_utc": now.isoformat(timespec="seconds"),
                 "version": VERSION, "decision": DECISION, "issue": rec["issue"], "model": fcs["model"],
                 "initial_state_run_id": fcs.get("initial_state_run_id"), "restart_pit": rec.get("restart_pit"),
                 "recipe": {"storm_cm": STORM_CM, "storm_hours": STORM_H, "storm_min_ta_c": STORM_MIN_TA,
                            "storm_max_ta_c": STORM_MAX_TA,
                            "storm_min_rh": STORM_MIN_RH, "storm_sun_factor": STORM_SUN},
                 "leads": list(LEADS),
                 "forecast": {"forcing_hash": rec["forcing_hash"], "weather": rec.get("weather"),
                              "P": [q for q in rec["P"] if q["t"] in keep]},
                 "runs": runs}, separators=(",", ":")))
            built.append(plot)
        except Exception as exc:  # noqa: BLE001 - a what-if never stops the update
            f.unlink(missing_ok=True)
            warnings.append({"level": "info", "source": f"what_if:{plot}",
                             "message": f"no what-if runs at {name} today: {type(exc).__name__}: {str(exc)[:200]}"})
    return {"plots": built, "kept": kept, "warnings": warnings}
