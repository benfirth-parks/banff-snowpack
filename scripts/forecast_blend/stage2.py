"""Stage 2 of the forecast-blend test (ADR-405): the main model's 72 h forecasts with the water of hours 24-72
swapped for other models' or a blend's (see the stage-2 test card in the report folder).

    python scripts/forecast_blend/stage2.py run --raw RAW_DIR --out DIR [--seasons 2023 2024 2025]
    python scripts/forecast_blend/stage2.py report --out DIR
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MODELS = [
    "gfs_global",
    "ecmwf_ifs025",
    "gem_global",
    "gem_regional",
    "gem_hrdps_continental",
    "icon_global",
    "meteofrance_arpege_world",
    "ukmo_global_deterministic_10km",
    "jma_gsm",
]
PLOTS = ("bow_summit", "goats_eye", "simpson")
RUNS = ("gfs", "site", "blend3", "blend23", "blend23r")
STORM, DRY = 5.0, 1.0


def hourly(raw: Path, plot: str) -> pd.DataFrame:
    """Valid hour -> hrdps1, gfs1, gfs2, blend1, blend2 (mm in the hour before the stamp); season column."""
    out = []
    for f in sorted(raw.glob(f"{plot}_*.json")):
        h = pd.DataFrame(json.loads(f.read_text())["hourly"])
        t = pd.to_datetime(h.pop("time"), utc=True)
        h = h.astype(float).set_index(t)
        d = pd.DataFrame(index=h.index)
        for lead in (1, 2):
            x = h[[c for c in h if c.startswith(f"precipitation_previous_day{lead}_")]]
            x = x.loc[:, x.notna().mean() > 0.5]
            d[f"blend{lead}"] = x.mean(axis=1).where(
                x.notna().sum(axis=1) >= max(3, x.shape[1] // 2 + 1)
            )
            d[f"gfs{lead}"] = h[f"precipitation_previous_day{lead}_gfs_global"]
        d["hrdps1"] = h["precipitation_previous_day1_gem_hrdps_continental"]
        d["season"] = int(f.stem.rsplit("_", 1)[1])
        out.append(d)
    return pd.concat(out).sort_index()


def scales(hw: pd.DataFrame, season: int) -> tuple[float, float]:
    """Blend-to-GFS total ratio per lead on the other winters (so the blend adds no snow overall)."""
    tr = hw[(hw.season != season) & (hw.season < 2026)].dropna()
    return float(tr.gfs1.sum() / tr.blend1.sum()), float(
        tr.gfs2.sum() / tr.blend2.sum()
    )


def _cm(v):
    return None if v is None or not np.isfinite(v) else round(float(v) * 100, 2)


def season_job(args):
    plot, y, raw, out = args
    diag = _load("diag", HERE.parent / "forecast_snowfall" / "diag.py")
    mft = diag.mft
    now = min(
        pd.Timestamp(f"{y + 1}-05-15", tz="UTC"), pd.Timestamp.now(tz="UTC").floor("h")
    )
    try:
        I = diag.plot_inputs(plot, y, now)  # noqa: E741
    except Exception as exc:  # noqa: BLE001
        return plot, y, f"inputs failed: {type(exc).__name__}: {exc}"
    hw = hourly(Path(raw), plot)
    k1, k2 = scales(hw, y)
    recs = []
    for issue in pd.date_range(f"{y}-11-01", f"{y + 1}-04-27", freq="D", tz="UTC"):
        if issue + pd.Timedelta(hours=72) > I["end"]:
            continue
        ff, _info = mft.forecast_forcing(I, issue, "gfs", 1.0)
        if ff is None:
            continue
        wx, times = ff
        n = int((times <= issue).sum())
        tt = times[n : n + 72]
        w = hw.reindex(tt)
        d2, d3 = slice(24, 48), slice(48, 72)
        if (
            w.iloc[d2][["hrdps1", "blend1"]].isna().any().any()
            or w.iloc[d3][["gfs2", "blend2"]].isna().any().any()
        ):
            continue
        f = wx.psum[n : n + 72].copy()

        def swap(p2, p3, f=f, wx=wx, n=n, d2=d2, d3=d3):
            p = f.copy()
            p[d2], p[d3] = p2, p3
            return replace(wx, psum=np.concatenate([wx.psum[:n], p]))

        hr, g2 = w.hrdps1.to_numpy()[d2], w.gfs2.to_numpy()[d3]
        b1, b2 = w.blend1.to_numpy()[d2], w.blend2.to_numpy()[d3]
        variants = {
            "gfs": wx,
            "site": swap(hr, g2),
            "blend3": swap(hr, b2 * k2),
            "blend23": swap(b1 * k1, b2 * k2),
            "blend23r": swap(b1, b2),
        }
        rec = {
            "plot": plot,
            "season": y,
            "issue": issue.strftime("%Y-%m-%dT%H"),
            "k": [k1, k2],
            "runs": {},
            "water": {
                "gfs_file": [float(f[s].sum()) for s in (d2, d3)],
                "hrdps": float(hr.sum()),
                "gfs": float(g2.sum()),
                "blend": [float(b1.sum()), float(b2.sum())],
            },
        }
        for name, v in variants.items():
            _prof, hs_h = mft.run_one(I, v, times, issue)
            rec["runs"][name] = {
                "hs0": _cm(hs_h.get(issue)),
                **{
                    str(L): _cm(hs_h.get(issue + pd.Timedelta(hours=L)))
                    for L in (24, 48, 72)
                },
            }
        recs.append(rec)
    Path(out).mkdir(parents=True, exist_ok=True)
    with open(Path(out) / f"{plot}_{y}.jsonl", "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    return plot, y, len(recs)


def report(out: Path) -> dict:
    ana = _load("ana", HERE.parent / "forecast_snowfall" / "analyze.py")
    fc = ana.fc
    rows = []
    for f in sorted(out.glob("*.jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            obs = ana.obs_of(r["plot"])
            t0 = pd.Timestamp(r["issue"] + ":00", tz="UTC")
            s = [
                fc.sensor_depth_cm(obs, t0 + pd.Timedelta(hours=h))
                for h in (0, 24, 48, 72)
            ]
            if any(v is None or not np.isfinite(v) for v in s) or max(s) < fc.BARE_CM:
                continue
            row = {
                "plot": r["plot"],
                "season": r["season"],
                "issue": r["issue"],
                "y2": s[2] - s[1],
                "y3": s[3] - s[2],
                "y72": s[3] - s[0],
            }
            ok = True
            for v in RUNS:
                R = r["runs"][v]
                if None in (R["hs0"], R["24"], R["48"], R["72"]):
                    ok = False
                    break
                row[f"{v}_2"], row[f"{v}_3"], row[f"{v}_72"] = (
                    R["48"] - R["24"],
                    R["72"] - R["48"],
                    R["72"] - R["hs0"],
                )
            if ok:
                rows.append(row)
    d = pd.DataFrame(rows)
    d.to_csv(out / "days.csv", index=False)
    res = {"n": int(len(d))}
    for key in ("2", "3", "72"):
        y = d[f"y{key}"]
        tab = {}
        for v in RUNS:
            f = d[f"{v}_{key}"]
            snow, called = y >= STORM, f >= STORM
            tab[v] = {
                "miss": round(float((f - y).abs().mean()), 3),
                "per_winter": {
                    int(s): round(
                        float((x[f"{v}_{key}"] - x[f"y{key}"]).abs().mean()), 3
                    )
                    for s, x in d.groupby("season")
                },
                "per_plot": {
                    p: round(float((x[f"{v}_{key}"] - x[f"y{key}"]).abs().mean()), 3)
                    for p, x in d.groupby("plot")
                },
                "snow_days": int(snow.sum()),
                "snow_share": round(
                    float(f[snow].clip(lower=0).sum() / y[snow].sum()), 3
                ),
                "called": int(called.sum()),
                "called_cm": round(float(f[called].sum()), 0),
                "called_sensor_cm": round(float(y[called].clip(lower=0).sum()), 0),
                "hits": int((called & snow).sum()),
                "false": int((called & (y < DRY)).sum()),
                "total_cm": round(float(f.clip(lower=0).sum()), 0),
            }
        for v in RUNS:
            tab[v]["vs_site_pct"] = round(
                100 * (tab[v]["miss"] / tab["site"]["miss"] - 1), 2
            )
            tab[v]["winters_better"] = sum(
                tab[v]["per_winter"][s] < tab["site"]["per_winter"][s]
                for s in tab["site"]["per_winter"]
            )
        res[key] = tab
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report"])
    ap.add_argument("--raw")
    ap.add_argument("--out", required=True)
    ap.add_argument("--seasons", type=int, nargs="+", default=[2023, 2024, 2025])
    ap.add_argument("--plots", nargs="+", default=list(PLOTS))
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.cmd == "run":
        jobs = [(p, y, a.raw, a.out) for y in a.seasons for p in a.plots]
        with ProcessPoolExecutor(a.workers) as ex:
            for r in ex.map(season_job, jobs):
                print(*r, flush=True)
    else:
        res = report(Path(a.out))
        (Path(a.out) / "tables.json").write_text(json.dumps(res, indent=1))
        json.dump(res, sys.stdout, indent=1)
