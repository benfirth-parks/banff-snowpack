"""Main model 72 h forecasts on archived GFS runs in past winters, with forecast-weather perturbations, for fitting
a storm-snow boost leave-one-winter-out (ADR-226 test). For every 00 UTC issue the main model runs the season on the
site's measured forcing to the issue hour (as on the site), then 72 h on forecast weather. Variants:
  base  raw forecast (as the site)          d1/d2/d3  forecast precipitation x2 in that forecast day only
  t2    forecast temperature +2 K           rule:<json>  a candidate boost, for the final check
Depth change from d1-d3 runs gives each day's sensitivity, so any day-wise precipitation rule can be scored
without rerunning (checked afterwards with real runs of the chosen rules).
    python scripts/storm_boost/engine.py run --out DIR --seasons 2021 2022 ... [--variants base d1 d2 d3 t2]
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
    return dict(g=g, new_ext=new_ext, cfg=cfg, p=p, smet=smet, wx=wx, ref=ref, starts=starts, unit=unit,
                obs=obs, end=end, mode=mode, site_code=PLOT_CODES[plot], genome_hash=genome.genome_hash)


def day_factors(rule: dict, P: np.ndarray, lag: dict, plot: str) -> np.ndarray:
    """Per-forecast-day precipitation factors of a candidate rule; P = 3 daily forecast totals (mm)."""
    f = np.ones(3)
    k = rule.get("k", {}).get(plot, rule.get("k_all", 1.0))
    for d in range(3):
        big = P[d] >= rule.get("thr", 0.0)
        if rule.get("agree") and big:
            big = lag.get(d) is not None and lag[d] >= rule.get("agree_thr", rule.get("thr", 0.0))
        if big:
            f[d] = k
        elif rule.get("small_k") is not None:
            f[d] = rule["small_k"]
    return f


def perturb(wx, times, issue, variant):
    n = int((times <= issue).sum())
    psum, ta = wx.psum.copy(), wx.ta.copy()
    if variant in ("d1", "d2", "d3"):
        d = int(variant[1]) - 1
        psum[n + 24 * d:n + 24 * (d + 1)] *= 2.0
    elif variant == "t2":
        ta[n:] += 2.0
    elif isinstance(variant, tuple):  # ("rule", factors per day, ta offset)
        _, f, dt = variant
        for d in range(3):
            psum[n + 24 * d:n + 24 * (d + 1)] *= f[d]
        ta[n:] += dt
    return replace(wx, psum=psum, ta=ta)


def season_job(args):
    plot, y, out, variants, rules, source = args
    now = min(pd.Timestamp(f"{y + 1}-05-15", tz="UTC"), pd.Timestamp.now(tz="UTC").floor("h"))
    try:
        I = plot_inputs(plot, y, now)
    except Exception as exc:  # noqa: BLE001
        return plot, y, f"inputs failed: {type(exc).__name__}: {exc}"
    issues = [t for t in pd.date_range(f"{y}-10-01" if y >= 2026 else f"{y}-11-01", f"{y + 1}-04-27", freq="D", tz="UTC")
              if t + pd.Timedelta(hours=72) <= I["end"]]
    recs = []
    lagP = {}
    for issue in issues:
        ff, info = mft.forecast_forcing(I, issue, source, 1.0)
        if ff is None:
            continue
        wx, times = ff
        n = int((times <= issue).sum())
        P = np.array([float(wx.psum[n + 24 * d:n + 24 * (d + 1)].sum()) for d in range(3)])
        lagP[issue] = P
        lag = {d: (lagP[issue - pd.Timedelta(days=1)][d + 1] if (issue - pd.Timedelta(days=1)) in lagP and d < 2
                   else None) for d in range(3)}
        T = [float(np.mean(wx.ta[n + 24 * d:n + 24 * (d + 1)])) for d in range(3)]
        rec = {"plot": plot, "season": y, "source": source, "issue": issue.strftime("%Y-%m-%dT%H"), "P": P.tolist(), "T": T,
               "lag": [lag[d] for d in range(3)], "runs": {}}
        todo = [(v, v) for v in variants] + [(name, ("rule", day_factors(r, P, lag, plot), r.get("dt", 0.0)))
                                              for name, r in rules.items()]
        for name, v in todo:
            w = perturb(wx, times, issue, v)
            _prof, hs_h = mft.run_one(I, w, times, issue)
            rec["runs"][name] = {"hs0": _cm(hs_h.get(issue)),
                                 **{str(L): _cm(hs_h.get(issue + pd.Timedelta(hours=L))) for L in LEADS}}
        recs.append(rec)
    Path(out).mkdir(parents=True, exist_ok=True)
    with open(Path(out) / f"{plot}_{y}{'' if source == 'gfs' else '_' + source}.jsonl", "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    return plot, y, len(recs)


def _cm(v):
    return None if v is None or not np.isfinite(v) else round(float(v) * 100, 2)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seasons", type=int, nargs="+", default=[2021, 2022, 2023, 2024, 2025])
    ap.add_argument("--plots", nargs="+", default=list(PLOTS))
    ap.add_argument("--variants", nargs="*", default=["base", "d1", "d2", "d3", "t2"])
    ap.add_argument("--rules", default=None, help="JSON file {name: rule}")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--source", default="gfs", choices=["gfs", "hrdps"])
    a = ap.parse_args()
    rules = json.loads(Path(a.rules).read_text()) if a.rules else {}
    jobs = [(p, y, a.out, a.variants, rules, a.source) for y in a.seasons for p in a.plots]
    with ProcessPoolExecutor(a.workers) as ex:
        for res in ex.map(season_job, jobs):
            print(*res, flush=True)
