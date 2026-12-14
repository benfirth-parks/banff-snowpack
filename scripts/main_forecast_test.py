"""Main model 72 h forecasts at the plots this winter: GFS vs HRDPS 2.5 km (+GFS after 48 h), checked against the
plots' snow depth sensors (ADR-222 test).

For every 00 UTC issue time the main model (config/site_main_model.json) runs the season on the site's measured
forcing up to the issue hour (snowfall from the sensor, as on the site), then 72 h on forecast weather only (raw
forecast precipitation, no sensor). Its depth change at +24/+48/+72 h is compared with the sensor's change, and its
profile at those hours with the nowcast profile the measured weather later gave (grain agreement of the top layers).

    python scripts/main_forecast_test.py run --out /tmp/mft [--plots bow_summit ...] [--workers 4]
    python scripts/main_forecast_test.py report --out /tmp/mft
"""

from __future__ import annotations

import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

LEADS = (24, 48, 72)
SOURCES = ("gfs", "hrdps")
CHECK = "measured"  # the station weather itself with the sensor hidden: a perfect forecast
PSUM_K = (0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0)  # forecast precipitation multipliers tried (1.0 = raw, as the site does)


def plot_inputs(plot: str, now: pd.Timestamp):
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
    pf, start, end, mode = season_forcing(plot, 2026, now)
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


def forecast_forcing(I: dict, issue: pd.Timestamp, source: str, k: float):
    """The measured forcing up to ``issue`` then 72 h of forecast weather (raw precipitation x ``k``)."""
    from dataclasses import replace

    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing
    from snowagent.web.build import _dirs, _forecast_weather

    p, dirs = I["p"], _dirs(I["cfg"])
    if source == CHECK:
        wx, idx = I["wx"], I["smet"].index
        n = int((idx <= issue).sum())
        if n + 72 > len(idx):
            return None, {}
        m = n + 72
        hs = None if wx.hs is None else np.concatenate([wx.hs[:n], np.full(72, np.nan)])
        return (replace(wx, t=wx.t[:m], ta=wx.ta[:m], rh=wx.rh[:m], vw=wx.vw[:m], sw=wx.sw[:m], lw=wx.lw[:m],
                        psum=wx.psum[:m] * np.concatenate([np.ones(n), np.full(72, k)]), measured=wx.measured[:m],
                        hs=hs, dw=None if wx.dw is None else wx.dw[:m],
                        gauge=None if wx.gauge is None else wx.gauge[:m]), idx[:m]), {"source": "station"}
    fw, gelev, info = _forecast_weather(issue, p["gfs_point"], source,
                                        **({"hrdps_dir": dirs["hrdps"]} if dirs["hrdps"] else {}),
                                        gfs_dir=dirs["gfs"])
    if fw is None:
        return None, {}
    fw = fw[fw.index <= issue + pd.Timedelta(hours=72)].dropna()
    if len(fw) < 72 or (source == "hrdps" and info.get("hrdps_hours", 0) < 48):
        return None, info
    sm = build_unit_forcing(fw, p["lat"], p["lon"], gelev, I["unit"], ForcingConfig()).smet
    sm = sm[(sm.index > issue) & (sm.index <= issue + pd.Timedelta(hours=72))]
    wx, idx = I["wx"], I["smet"].index
    n = int((idx <= issue).sum())
    tf = ((sm.index - I["ref"]) / pd.Timedelta(hours=1)).to_numpy(dtype=float)
    cat = lambda a, b: np.concatenate([a[:n], b])  # noqa: E731
    lw = sm["ILWR"].ffill().bfill().to_numpy(dtype=float)
    out = replace(wx, t=cat(wx.t, tf), ta=cat(wx.ta, sm["TA"].to_numpy(dtype=float) - 273.15),
                  rh=cat(wx.rh, sm["RH"].to_numpy(dtype=float)), vw=cat(wx.vw, sm["VW"].to_numpy(dtype=float)),
                  sw=cat(wx.sw, sm["ISWR"].to_numpy(dtype=float)), lw=cat(wx.lw, lw),
                  psum=cat(wx.psum, np.nan_to_num(sm["PSUM"].to_numpy(dtype=float)).clip(min=0) * k),
                  measured=cat(wx.measured, np.zeros(len(sm), bool)),
                  hs=None if wx.hs is None else cat(wx.hs, np.full(len(sm), np.nan)),
                  dw=None if wx.dw is None else cat(wx.dw, sm["DW"].to_numpy(dtype=float) if "DW" in sm
                                                    else np.zeros(len(sm))),
                  gauge=None if wx.gauge is None else cat(wx.gauge, np.zeros(len(sm), bool)))
    times = idx[:n].append(sm.index)
    return (out, times), info


def run_one(I: dict, wx, times, issue: pd.Timestamp | None):
    from snowagent.ops.main_model import step_season

    keep = {issue + pd.Timedelta(hours=h) for h in (0, *LEADS)} if issue is not None else None
    starts = [s for s in I["starts"] if issue is None or s[1].t_rel_h <= float(wx.t[int((times <= issue).sum()) - 1])]
    want = (lambda ts: ts in keep) if keep else (lambda ts: ts.hour == 0)
    prof, hs_h, _ = step_season(wx, times, starts, I["g"], I["new_ext"], I["site_code"], want)
    return {pr["t"]: pr for pr in prof}, hs_h


def grain_agree(a: list, b: list, depth_cm: float = 40.0) -> float | None:
    """Share of the top ``depth_cm`` (cm-weighted) where the two profiles have the same main grain class."""
    if not a or not b:
        return None
    def at(rows, top_hs):
        out = []
        for d in np.arange(0.5, depth_cm, 1.0):
            h = top_hs - d
            g = next((r[2][:2] for r in rows if r[1] <= h < r[0]), None)
            out.append(g)
        return out
    ga, gb = at(a, a[0][0]), at(b, b[0][0])
    pairs = [(x, y) for x, y in zip(ga, gb) if x is not None and y is not None]
    return None if not pairs else float(np.mean([x == y for x, y in pairs]))


def plot_job(args):
    plot, now_iso, out, issues_from = args
    now = pd.Timestamp(now_iso)
    I = plot_inputs(plot, now)
    end = I["end"]
    ref_prof, ref_hs = run_one(I, I["wx"], I["smet"].index, None)  # the nowcast: measured weather to the end
    # nowcast profiles at every 00 UTC are in ref_prof; sensor depth hourly
    sens = I["wx"].hs
    sens_s = pd.Series(sens if sens is not None else np.nan, index=I["smet"].index)
    obs = I["obs"]
    obs = obs.reindex(I["smet"].index) if obs is not None and len(obs) else pd.Series(np.nan, index=I["smet"].index)
    rows = []
    issues = pd.date_range(pd.Timestamp(issues_from, tz="UTC"), (end - pd.Timedelta(hours=72)).floor("D"), freq="D")
    for issue in issues:
        for src in (*SOURCES, CHECK):
            for k in (PSUM_K if src != CHECK else (1.0,)):
                ff, info = forecast_forcing(I, issue, src, k)
                if ff is None:
                    continue
                wx, times = ff
                prof, hs_h = run_one(I, wx, times, issue)
                h0 = hs_h.get(issue, np.nan)
                s0 = obs.get(issue, np.nan)
                for L in LEADS:
                    t = issue + pd.Timedelta(hours=L)
                    key = t.strftime("%Y-%m-%dT%H")
                    fp = prof.get(key, {})
                    rp = ref_prof.get(key, {})
                    rows.append({"plot": plot, "issue": issue.isoformat(), "source": src, "k": k, "lead": L,
                                 "model_hs0": h0, "model_hs": hs_h.get(t, np.nan), "sensor_hs0": s0,
                                 "sensor_hs": obs.get(t, np.nan), "nowcast_hs": ref_hs.get(t, np.nan),
                                 "fc_psum_mm": float(wx.psum[(times > issue) & (times <= t)].sum()),
                                 "grain_agree40": grain_agree(fp.get("L", []), rp.get("L", [])),
                                 "hrdps_hours": info.get("hrdps_hours"), "src_used": info.get("source", "GFS")})
    df = pd.DataFrame(rows)
    df.to_parquet(Path(out) / f"{plot}.parquet")
    return plot, len(df)


def report(out: Path) -> str:
    df = pd.concat([pd.read_parquet(f) for f in sorted(Path(out).glob("*.parquet"))])
    df["d_model"] = (df.model_hs - df.model_hs0) * 100
    df["d_sensor"] = (df.sensor_hs - df.sensor_hs0) * 100
    df["err"] = df.d_model - df.d_sensor
    # fair comparison: issues where both GFS and HRDPS (k=1) ran
    base = df[(df.k == 1.0)]
    both = base.groupby(["plot", "issue", "lead"]).source.nunique()
    ok = both[both == 2].index
    base = base.set_index(["plot", "issue", "lead"]).loc[ok].reset_index()
    base = base[np.isfinite(base.err)]
    lines = ["# Main model 72 h forecasts: GFS vs HRDPS, depth change vs sensors", ""]
    lines.append(f"issues per plot (both sources, sensor valid): "
                 + ", ".join(f"{p} {n}" for p, n in base[base.lead == 24].groupby("plot").issue.nunique().items()))
    lines.append("")
    lines.append("## Depth-change error (cm), mean absolute | bias, by lead")
    for (plot), d in [("all", base), *base.groupby("plot")]:
        cells = []
        for L in LEADS:
            for s in SOURCES:
                e = d[(d.lead == L) & (d.source == s)].err
                cells.append(f"{s} {L}h {e.abs().mean():.1f}|{e.mean():+.1f}")
        lines.append(f"- {plot}: " + "; ".join(cells))
    lines.append("")
    lines.append("## Storm windows (sensor rise >= 5 cm in the lead): forecast rise vs sensor rise (cm, summed)")
    for L in LEADS:
        d = base[base.lead == L]
        st = d[d.d_sensor >= 5]
        cells = [f"{s} {st[st.source == s].d_model.sum():.0f}" for s in SOURCES]
        lines.append(f"- {L}h: {st[st.source == 'gfs'].shape[0]} windows, sensor {st[st.source == 'gfs'].d_sensor.sum():.0f}; "
                     + ", ".join(cells))
    lines.append("")
    lines.append("## Grain agreement with the later nowcast profile, top 40 cm (share)")
    for L in LEADS:
        d = base[base.lead == L]
        lines.append(f"- {L}h: " + ", ".join(f"{s} {d[d.source == s].grain_agree40.mean():.3f}" for s in SOURCES))
    lines.append("")
    lines.append("## HRDPS precipitation multiplier (k): depth-change MAE by plot, all leads")
    h = df[(df.source == "hrdps") & np.isfinite(df.err)]
    h = h.set_index(["plot", "issue", "lead"]).loc[h.set_index(["plot", "issue", "lead"]).index.isin(ok)].reset_index()
    for plot, d in h.groupby("plot"):
        lines.append(f"- {plot}: " + ", ".join(f"x{k} {e.abs().mean():.2f}" for k, e in d.groupby("k").err))
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--plots", nargs="*", default=["bow_summit", "goats_eye", "simpson", "parker_ridge"])
    ap.add_argument("--now", default=None)
    ap.add_argument("--issues-from", default="2026-10-15")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "run":
        now = pd.Timestamp(a.now, tz="UTC") if a.now else pd.Timestamp.now(tz="UTC").floor("h")
        jobs = [(p, now.isoformat(), str(a.out), a.issues_from) for p in a.plots]
        with ProcessPoolExecutor(min(a.workers, len(jobs))) as ex:
            for plot, n in ex.map(plot_job, jobs):
                print(plot, n, flush=True)
    text = report(a.out)
    (a.out / "report.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
