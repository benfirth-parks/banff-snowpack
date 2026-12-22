"""Why the main model's 3-day forecasts give too little snow on snow days (ADR-311 diagnosis).

For every 00 UTC issue in past winters (archived GFS 00 UTC runs, Nov-Apr 2021-26, Bow Summit, Goat's Eye, Simpson)
the main model runs the season on the site's measured forcing to the issue hour, then 72 h under four weathers:
  base   forecast weather (as the site)
  meas   the measured station weather itself, depth sensor hidden ("perfect forecast")
  mfp    measured weather but the forecast's precipitation (isolates the forecast water)
  lag    forecast weather, precipitation averaged hour by hour over this run and the two previous 00 UTC runs
         that cover the hour (time-lagged ensemble; a fix candidate)
  pm     forecast weather, precipitation x the plot's own snowfall setting, which measured precipitation already gets
         (a fix candidate)
Daily forecast and measured water, mean temperatures and the depth at issue+0/24/48/72 h go to one JSON line each.
    python scripts/forecast_snowfall/diag.py --out DIR [--seasons 2021 ...] [--plots ...] [--source gfs|hrdps]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

_spec = importlib.util.spec_from_file_location("mft", Path(__file__).parents[1] / "main_forecast_test.py")
mft = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mft)

PLOTS = ("bow_summit", "goats_eye", "simpson")
LEADS = (24, 48, 72)


def plot_inputs(plot: str, y: int, now: pd.Timestamp):
    from snowagent.baseline.evaluate import plot_pits
    from snowagent.baseline.run import plot_unit
    from snowagent.baseline.snow_depth import observed_snow_depth, snow_depth_plan
    from snowagent.ops.main_model import column_inputs, load_main, model_parts, start_pits
    from snowagent.ops.site_agents import PLOT_CODES
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
    from snowagent.web.build import OBSERVED, _plot_cfg, season_forcing, station_loader

    model = load_main()
    genome = model.checked_genome()
    g, new_ext, _ = model_parts(genome)
    cfg = _plot_cfg(plot)
    p = cfg["plots"][plot]
    pf, start, end, mode = season_forcing(plot, y, now)
    unit = plot_unit(plot, p["lat"], p["lon"], p["elevation_m"])
    smet = build_unit_forcing(pf.data, p["lat"], p["lon"], p["elevation_m"], unit, ForcingConfig()).smet
    smet = smet[(smet.index >= start) & (smet.index <= end)]
    obs = observed_snow_depth(p.get("hs_check", []), station_loader(cfg))
    hs, _switch = snow_depth_plan(obs, smet.index, start, end)
    wx, ref = column_inputs(pf, smet, p, hs)
    pits, _ = plot_pits(Path(OBSERVED), plot, start, end)
    starts = start_pits(pits, PLOT_CODES[plot], ref)
    src = pf.sources["psum"].astype(str).reindex(smet.index) if "psum" in pf.sources else None
    gauge = None if src is None else ~src.str.contains("era5|gfs|casr|hrdps|nan", case=False)
    return dict(g=g, new_ext=new_ext, cfg=cfg, p=p, smet=smet, wx=wx, ref=ref, starts=starts, unit=unit,
                obs=obs, end=end, mode=mode, site_code=PLOT_CODES[plot], genome_hash=genome.genome_hash,
                gauge=gauge, plot_mult=_plot_mult(g, plot))


def _plot_mult(g, plot):
    from snowagent.lab.agents.column import plot_snow_mult
    from snowagent.ops.site_agents import PLOT_CODES
    try:
        return float(plot_snow_mult(g, str(getattr(PLOT_CODES[plot], "value", PLOT_CODES[plot]))))
    except Exception:  # noqa: BLE001
        return None


def _cm(v):
    return None if v is None or not np.isfinite(v) else round(float(v) * 100, 2)


def season_job(args):
    plot, y, out, source = args
    now = min(pd.Timestamp(f"{y + 1}-05-15", tz="UTC"), pd.Timestamp.now(tz="UTC").floor("h"))
    try:
        I = plot_inputs(plot, y, now)  # noqa: E741
    except Exception as exc:  # noqa: BLE001
        return plot, y, f"inputs failed: {type(exc).__name__}: {exc}"
    first = f"{y}-10-01" if y >= 2026 else f"{y}-11-01"
    issues = [t for t in pd.date_range(first, f"{y + 1}-04-27", freq="D", tz="UTC")
              if t + pd.Timedelta(hours=72) <= I["end"]]
    past = {}  # issue -> hourly forecast psum Series (72 h)
    recs = []
    for issue in issues:
        ff, info = mft.forecast_forcing(I, issue, source, 1.0)
        if ff is None:
            continue
        wx, times = ff
        n = int((times <= issue).sum())
        fpsum = pd.Series(wx.psum[n:n + 72], index=times[n:n + 72])
        past[issue] = fpsum
        mm, _ = mft.forecast_forcing(I, issue, mft.CHECK, 1.0)
        if mm is None:
            continue
        mwx, mtimes = mm
        P = [float(fpsum.iloc[24 * d:24 * (d + 1)].sum()) for d in range(3)]
        mp = mwx.psum[n:n + 72] * (I["plot_mult"] or 1.0)
        Pm = [float(mp[24 * d:24 * (d + 1)].sum()) for d in range(3)]
        G = None
        if I["gauge"] is not None:
            gg = I["gauge"].reindex(mtimes[n:n + 72]).fillna(False).to_numpy()
            G = [bool(gg[24 * d:24 * (d + 1)].all()) for d in range(3)]
        T = [float(np.mean(wx.ta[n + 24 * d:n + 24 * (d + 1)])) for d in range(3)]
        Tm = [float(np.mean(mwx.ta[n + 24 * d:n + 24 * (d + 1)])) for d in range(3)]
        # hybrids
        mfp = replace(mwx, psum=np.concatenate([mwx.psum[:n], fpsum.to_numpy()]),
                      measured=np.concatenate([mwx.measured[:n], np.zeros(72, bool)]))
        lagp = []
        for h, t in enumerate(fpsum.index):
            vals = [fpsum.iloc[h]]
            for k in (1, 2):
                prev = past.get(issue - pd.Timedelta(days=k))
                if prev is not None and t in prev.index:
                    vals.append(float(prev.loc[t]))
            lagp.append(float(np.mean(vals)))
        lag = replace(wx, psum=np.concatenate([wx.psum[:n], np.asarray(lagp)]))
        pmult = replace(wx, psum=np.concatenate([wx.psum[:n], fpsum.to_numpy() * (I["plot_mult"] or 1.0)]))
        PL = [float(np.sum(lagp[24 * d:24 * (d + 1)])) for d in range(3)]
        rec = {"plot": plot, "season": y, "source": source, "issue": issue.strftime("%Y-%m-%dT%H"), "P": P, "Pm": Pm,
               "PL": PL, "gauge": G, "T": T, "Tm": Tm, "runs": {}}
        for name, w, tt in (("base", wx, times), ("meas", mwx, mtimes), ("mfp", mfp, mtimes), ("lag", lag, times),
                             ("pm", pmult, times)):
            _prof, hs_h = mft.run_one(I, w, tt, issue)
            rec["runs"][name] = {"hs0": _cm(hs_h.get(issue)),
                                 **{str(L): _cm(hs_h.get(issue + pd.Timedelta(hours=L))) for L in LEADS}}
        recs.append(rec)
    Path(out).mkdir(parents=True, exist_ok=True)
    with open(Path(out) / f"{plot}_{y}_{source}.jsonl", "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    return plot, y, len(recs)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seasons", type=int, nargs="+", default=[2021, 2022, 2023, 2024, 2025])
    ap.add_argument("--plots", nargs="+", default=list(PLOTS))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--source", default="gfs", choices=["gfs", "hrdps"])
    a = ap.parse_args()
    jobs = [(p, y, a.out, a.source) for y in a.seasons for p in a.plots]
    with ProcessPoolExecutor(a.workers) as ex:
        for res in ex.map(season_job, jobs):
            print(*res, flush=True)
