"""Ten-day range of snow depth and the most typical day-ten profile, from the GEFS ensemble (ADR-690).

The main model's snowpack at 00 UTC is run on through the control and the first ten perturbed runs of NOAA's GEFS, each
corrected to the plot's own weather record. The spread and mean of the modelled depth change become an 8-in-10 range
through a fit on past winters' depth sensors, and the run most like the others is the drawn profile. Settings
(``config/ten_day_range.json``) come from open winters only; the test held each winter out. The runs start from a copy
of the state and never write back.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.ingest import gefs
from snowagent.ops.storm_chance import LOOKBACK_DAYS, MAX_RUN_AGE, _latest_run, plot_points

CONFIG = Path("config/ten_day_range.json")
ARCHIVE = Path("archive/forecasts/gefs_ten_day")
FILE = "ten_day_range.json"
HOURS = 240
Z80 = 1.2816  # half width of an 8-in-10 range, in standard deviations


def load_config(path: Path = CONFIG) -> dict:
    return json.loads(Path(path).read_text())


def in_season(run: pd.Timestamp, cfg: dict) -> bool:
    """Issue dates the test covered: 1 November to 5 April."""
    (m0, d0), (m1, d1) = cfg["first_issue"], cfg["last_issue"]
    return (run.month, run.day) >= (m0, d0) or (run.month, run.day) <= (m1, d1)


def run_path(run: pd.Timestamp, archive: Path = ARCHIVE) -> Path:
    return Path(archive) / f"gefs_ten_day_{run:%Y%m%d%H}.csv.gz"


def read_run(path: Path, plots) -> pd.DataFrame | None:
    """An archived run, or None unless every plot has every member and lead."""
    try:
        d = pd.read_csv(path)
        n = d.dropna().drop_duplicates(["point", "member", "lead_h"]).groupby("point").size()
    except (ValueError, KeyError, OSError):
        return None
    return d if all(n.get(p, 0) == len(gefs.TEN_DAY_MEMBERS) * len(gefs.TEN_DAY_LEADS) for p in plots) else None


def fetch_ten_day(now: pd.Timestamp | None = None, archive: Path = ARCHIVE, config: Path = CONFIG) -> dict:
    """The newest 00 UTC run, if not archived yet (older ones are of no use to the page)."""
    from snowagent.ops.update import warning

    now = now or pd.Timestamp.now(tz="UTC")
    cfg, run = load_config(config), _latest_run(now)
    if not in_season(run, cfg) or read_run(run_path(run, archive), cfg["plots"]) is not None:
        return {"runs_added": [], "warnings": []}
    try:
        rows, prov = gefs.extract_ten_day(run.to_pydatetime(), plot_points(cfg["plots"]))
    except Exception as exc:  # noqa: BLE001 - a missing or broken run is retried at the next fetch
        return {"runs_added": [], "warnings": [warning("info", "gefs_ten_day", f"GEFS ten-day run {run:%Y-%m-%d}: "
                                                       f"{type(exc).__name__}: {str(exc)[:120]}; retried")]}
    f = run_path(run, archive)
    f.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(f.with_name(f.name.replace(".csv.gz", ".provenance.json.gz")), "wt") as fh:
        json.dump(prov, fh)
    tmp = f.with_suffix(".part")
    pd.DataFrame(rows).to_csv(tmp, index=False, compression="gzip")
    tmp.replace(f)  # last, so the values file marks a whole run
    return {"runs_added": [f"{run:%Y-%m-%d}"], "warnings": []}


def _sun(t: pd.DatetimeIndex, lat: float, lon: float) -> np.ndarray:
    dec = np.radians(23.45 * np.sin(2 * np.pi * (284 + t.dayofyear.to_numpy()) / 365))
    ha, la = np.radians((t.hour.to_numpy() - 0.5 + lon / 15 - 12) * 15), math.radians(lat)
    return np.clip(np.sin(la) * np.sin(dec) + np.cos(la) * np.cos(dec) * np.cos(ha), 0, None)


def member_weather(rows: pd.DataFrame, plot: str, point: tuple[float, float], run: pd.Timestamp, fix: dict,
                   ta0: float) -> list[dict[str, np.ndarray]]:
    """Hourly weather (hours 1 to 240 after ``run``) of each member at the plot, corrected with ``fix``: temperature
    offset by UTC hour, humidity and longwave offsets, precipitation, wind and sun factors. ``ta0``: the plot's last
    measured temperature, from which the first hours are drawn in."""
    t = pd.date_range(run + pd.Timedelta(hours=1), periods=HOURS, freq="h")
    x, leads = np.arange(1, HOURS + 1), np.array(gefs.TEN_DAY_LEADS)
    w = _sun(t, *point).reshape(-1, 6)
    tot = w.sum(axis=1, keepdims=True)
    share = np.where(tot > 0.02, w / np.maximum(tot, 0.02) * 6, 0.0)
    out = []
    for m in gefs.TEN_DAY_MEMBERS:
        d = rows[(rows.point == plot) & (rows.member == m)].set_index("lead_h").loc[leads]
        ta = np.interp(x, leads, d.t2m_k) - 273.15 + np.asarray(fix["ta_by_hour"])[t.hour]
        ta[:5] = np.interp(x[:5], [0, 6], [ta0, ta[5]])
        out.append({"ta": ta, "rh": (np.interp(x, leads, d.rh2m_pct / 100).clip(0.05, 1) + fix["rh"]).clip(0.05, 1),
                    "vw": np.interp(x, leads, np.hypot(d.u10, d.v10)) * fix["wind"],
                    "sw": (d.sw_wm2.to_numpy()[:, None] * share).ravel() * fix["sun"],
                    "lw": np.repeat(d.lw_wm2.to_numpy(), 6) + fix["lw"],
                    "psum": np.repeat(d.apcp_kgm2.to_numpy() / 6, 6) * fix["precip"]})
    return out


def join(wx, n: int, b: dict[str, np.ndarray]):
    """The season's forcing up to and including hour ``n - 1``, then the member's hours. As in the test, the plot's
    snowfall setting applies on (the precipitation was corrected to the plot's own record) and no sensor is read."""
    k = len(b["ta"])
    cat = lambda a, x: None if a is None else np.concatenate([a[:n], x])  # noqa: E731
    return replace(wx, t=cat(wx.t, wx.t[n - 1] + np.arange(1.0, k + 1)), **{v: cat(getattr(wx, v), b[v]) for v in b},
                   measured=cat(wx.measured, np.ones(k, bool)), hs=cat(wx.hs, np.full(k, np.nan)),
                   dw=cat(wx.dw, np.zeros(k)), gauge=cat(wx.gauge, np.ones(k, bool)))


def _column(wx, pit, g: dict, new_ext, site_code: str, t: float):
    """The column at hour ``t``; the compiled model when it handles the rules, else the Python reference."""
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import fastcol

    ext = new_ext()
    if fastcol.handles(ext):
        r = fastcol.run(cm.begin_run(wx, pit, g, ext, site_code), g, ext, t)
        if r is not None:
            return r[0]
    *_, (col, _notes, _i) = cm.run_hours(wx, pit, g, new_ext(), site_code, t)
    return col


def typical(profiles: list[list[list]]) -> int:
    """The profile whose grain group and hardness agree most with the others', twentieth by twentieth of its depth."""
    grain = lambda c: "cr" if c.startswith("MFcr") else c[:2]  # noqa: E731
    G, H = [], []
    for L in profiles:
        hs = L[0][0] if L else 0.0
        at = [next((x for x in L if x[1] < (1 - z) * hs <= x[0]), None) for z in (np.arange(20) + 0.5) / 20]
        G.append(["" if x is None else grain(x[2]) for x in at])
        H.append([np.nan if x is None or x[3] is None else x[3] for x in at])
    G, H = np.array(G), np.array(H, float)
    s = [((G == G[i]).mean(axis=1) * 0.6 + np.nan_to_num(1 - np.abs(H - H[i]) / 2).clip(0).mean(axis=1) * 0.4).sum()
         for i in range(len(G))]
    return int(np.argmax(s))


def depth_range(change_cm: np.ndarray, fit: dict) -> tuple[float, float, float]:
    """(low, middle, high) depth change, cm: the 8-in-10 range from the runs' mean and spread."""
    mid = fit["a"] + fit["b"] * float(np.mean(change_cm))
    sd = math.sqrt(fit["var0"] + fit["var1"] * float(np.var(change_cm, ddof=1)))
    return mid - Z80 * sd, mid, mid + Z80 * sd


def plot_range(plot: str, wx, times: pd.DatetimeIndex, starts, g: dict, new_ext, site_code: str,
               now: pd.Timestamp | None = None, archive: Path = ARCHIVE, config: Path = CONFIG) -> dict | None:
    """The plot's entry of ``ten_day_range.json`` from the newest archived run, or None: plot not checked, out of
    season, no recent run, or measured weather that stops before the run starts."""
    from snowagent.ops.main_model import site_rows

    now = now or pd.Timestamp.now(tz="UTC")
    cfg = load_config(config)
    if plot not in cfg["plots"]:
        return None
    for run in pd.date_range(end=_latest_run(now), periods=LOOKBACK_DAYS + 1, freq="D")[::-1]:
        if in_season(run, cfg) and now - run <= MAX_RUN_AGE and run in times:
            rows = read_run(run_path(run, archive), [plot])
            if rows is not None:
                break
    else:
        return None
    n = int(times.get_loc(run)) + 1
    t0 = float(wx.t[n - 1])

    def dated_ext():  # the calendar genes need the date of hour 0 (ADR-297), as in main_model.run_segments
        ext = new_ext()
        ext.doy = float(min(times[0].dayofyear, 365))
        return ext

    before = [s for s in starts if s[1].t_rel_h <= t0]
    rec, pit = before[-1] if before else (None, None)
    hs0 = 100 * _column(wx, pit, g, dated_ext, site_code, t0).hs
    days = [int(d) for d in cfg["depth"]]
    depth, drawn, fh = [], [], hashlib.sha256()
    valid = run + pd.Timedelta(days=days[-1])
    for b in member_weather(rows, plot, plot_points([plot])[plot], run, cfg["plots"][plot], float(wx.ta[n - 1])):
        fwx = join(wx, n, b)
        for v in ("t", "ta", "rh", "vw", "sw", "lw", "psum"):
            fh.update(np.ascontiguousarray(np.round(getattr(fwx, v), 6)).tobytes())
        cols = [_column(fwx, pit, g, dated_ext, site_code, t0 + 24 * d) for d in days]
        depth.append([100 * c.hs for c in cols])
        drawn.append(site_rows(cols[-1], g, pit, (fwx, t0 + 24 * days[-1], site_code, valid.dayofyear + valid.hour / 24)))
    change = np.array(depth) - hs0
    out = []
    for j, d in enumerate(days):
        lo, mid, hi = (max(hs0 + v, 0.0) for v in depth_range(change[:, j], cfg["depth"][str(d)]))
        out.append({"day": d, "valid_utc": (run + pd.Timedelta(days=d)).isoformat(), "low_cm": round(lo),
                    "mid_cm": round(mid), "high_cm": round(hi), "runs_cm": [round(v, 1) for v in np.array(depth)[:, j]]})
    k = typical(drawn)
    return {"run": run.isoformat(), "start_cm": round(hs0, 1), "days": out, "runs": len(depth),
            "typical": {"member": gefs.TEN_DAY_MEMBERS[k], "valid_utc": valid.isoformat(), "hs": round(depth[k][-1], 1),
                        "L": drawn[k]},
            "restart_pit": rec["profile_id"] if rec else None, "forcing_hash": fh.hexdigest()[:16]}


def write_file(out_dir: Path, plots: dict[str, dict], model: dict, now: pd.Timestamp, config: Path = CONFIG) -> Path:
    """``web/data/ten_day_range.json``; plots without a range are left out, so an old range is never shown as new."""
    raw = Path(config).read_bytes()
    chash = hashlib.sha256(raw).hexdigest()
    for p, v in plots.items():
        v["run_id"] = f"ten-day-{p}-{v['run'][:10]}-{model['genome_hash'][:8]}-{v['forcing_hash'][:8]}"
    rec = {"label": "Experimental decision support. Not an avalanche forecast.",
           "source": f"NOAA GEFS 0.5 deg, control and {len(gefs.TEN_DAY_MEMBERS) - 1} runs, 00 UTC",
           "generated_utc": now.isoformat(timespec="seconds"), "config_hash": chash, "model": model,
           "tested": json.loads(raw)["tested"], "plots": plots}
    f = Path(out_dir) / FILE
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(rec, separators=(",", ":")))
    return f
