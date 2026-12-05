"""Instability beside the site's profiles (ADR-186): a separate file per plot and season, so the season files the
page and the weather explorer read stay exactly as they are.

Two files, one per model shown on the page:

- ``<season>_instability.json``: standard SNOWPACK's nowcast profiles. Each element carries the Swiss instability
  model's P(unstable) (Mayer et al. 2022, on SNOWPACK's own sphericity, grain size, settling rate and shear strength)
  and SNOWPACK's skier stability index SK38.
- ``<season>_main_instability.json``: the site's main model (Carver Daniels, no SNOWPACK). Each element carries SK38 by
  SNOWPACK's published formula on Carver's own elements, and the Swiss model's P(unstable) with estimated grains
  (kept for the lab; ADR-186 found it not yet good enough to show).

Per profile time: ``B`` bands from the surface down, ``[top_cm, bottom_cm, value]`` of the number the page shows for
that model (``bands``: punstable for SNOWPACK, sk38 for the main model; heights above the ground, adjacent elements
with the same rounded value merged), and ``W`` the weakest layer below the ski penetration depth for each number (depth below the surface, value, grain form, burial date where known), which is what
a forecaster's summary would build on.

Decision support only, not an avalanche forecast. Lives in ``ops`` (outside the prediction-code hash).
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.lab.services import instability as ins

LABEL = ("Decision support only, not an avalanche forecast. Layer instability on a flat study plot, from simulated "
         "layers: check it in the field.")
CODES = {"0501": "h", "0502": "rho", "0505": "birth", "0509": "sph", "0512": "gs", "0513": "gt", "0523": "vdr",
         "0533": "sk38", "0601": "tau"}
GRAIN = {1: "PP", 2: "DF", 3: "RG", 4: "FC", 5: "DH", 6: "SH", 7: "MF", 8: "IF", 9: "FCxr"}
SK38_WEAK = 1.0


def parse_pro(path: Path) -> dict[str, dict[str, list[str]]]:
    """The codes this module needs from a SNOWPACK ``.pro`` file, by profile time key (``YYYY-MM-DDTHH``)."""
    out: dict[str, dict[str, list[str]]] = {}
    cur = None
    in_data = False
    with open(path) as fh:
        for raw in fh:
            line = raw.strip()
            if line.startswith("["):
                in_data = line == "[DATA]"
                continue
            if not in_data or not line:
                continue
            code, _, rest = line.partition(",")
            if code == "0500":
                t = datetime.strptime(rest.strip(), "%d.%m.%Y %H:%M:%S")
                cur = out.setdefault(t.strftime("%Y-%m-%dT%H"), {})
            elif cur is not None and code in CODES:
                cur[CODES[code]] = rest.split(",")[1:]
    return out


def _num(vals: list[str] | None, n: int) -> np.ndarray:
    a = np.full(n, np.nan)
    for i in range(min(n, len(vals or []))):
        try:
            v = float(vals[i])
        except ValueError:
            continue
        if v > -999 and math.isfinite(v):
            a[i] = v
    return a


STEP = {"punstable": 0.05, "sk38": 0.25}
CAP = {"punstable": 1.0, "sk38": 3.0}  # the strip's scale; anything stronger draws the same  # display precision: bands merge where the rounded value is the same


def bands(top_cm: np.ndarray, bot_cm: np.ndarray, vals: np.ndarray, step: float, cap: float = np.inf) -> list[list]:
    """Elements (surface first) as compact bands ``[top_cm, bottom_cm, value]``, values rounded to ``step``."""
    out: list[list] = []
    for t, b, v in zip(top_cm, bot_cm, vals, strict=True):
        rv = None if not np.isfinite(v) else round(round(min(float(v), cap) / step) * step, 2)
        if out and out[-1][2] == rv and abs(out[-1][1] - t) < 0.05:
            out[-1][1] = round(float(b), 1) + 0.0
        else:
            out.append([round(float(t), 1) + 0.0, round(float(b), 1) + 0.0, rv])
    return [x for x in out if x[0] > x[1]]


def weakest(top_cm: np.ndarray, hs_cm: float, pk_m: float, pu: np.ndarray, sk: np.ndarray, grain: list[str | None],
            birth: list[str | None]) -> dict:
    """The weakest element below the ski penetration depth for each number: depth below the surface (cm), value,
    grain form and burial (deposition) date."""
    depth = hs_cm - top_cm
    below = depth >= pk_m * 100.0 - 1e-6
    w: dict = {"pk_cm": round(pk_m * 100.0, 1)}
    for key, vals, best in (("punstable", pu, np.nanargmax), ("sk38", sk, np.nanargmin)):
        v = np.where(below, vals, np.nan)
        if not np.isfinite(v).any():
            continue
        i = int(best(v))
        w[key] = {"depth_cm": round(float(depth[i]), 1), "value": round(float(v[i]), 2), "grain": grain[i],
                  "buried": birth[i][:10] if birth[i] else None}
        if key == "punstable":
            w[key]["likely_unstable"] = bool(v[i] >= ins.LIKELY_UNSTABLE)
        else:
            w[key]["weak"] = bool(v[i] <= SK38_WEAK)
    return w


def snowpack_profile(d: dict[str, list[str]]) -> dict | None:
    """One SNOWPACK profile's bands and weakest layers, or None without snow."""
    h = _num(d.get("h"), len(d.get("h") or []))
    n = len(h)
    if n == 0 or (n == 1 and h[0] <= 0):
        return None
    bot = np.concatenate([[0.0], h[:-1]])
    keep = h > np.maximum(bot, 0.0)
    idx = np.flatnonzero(keep)[::-1]  # surface first
    if not len(idx):
        return None
    top_cm, bot_cm = h[idx], np.maximum(bot[idx], 0.0)
    dz = (top_cm - bot_cm) / 100.0
    rho, gs, sph, vdr, tau, sk = (_num(d.get(k), n)[idx] for k in ("rho", "gs", "sph", "vdr", "tau", "sk38"))
    gt = _num(d.get("gt"), n)[idx]
    grain = [None if not np.isfinite(g) else ("MFcr" if int(g) == 772 else GRAIN.get(int(g) // 100)) for g in gt]
    births = list(d.get("birth") or [])
    birth = [births[i] if i < len(births) and births[i] not in ("-999", "") else None for i in idx]
    pu = ins.punstable(dz, rho, gs, sph, vdr, tau)
    hs = float(top_cm[0])
    return {"hs": round(hs, 1), "B": bands(top_cm, bot_cm, pu, STEP["punstable"]),
            "W": weakest(top_cm, hs, ins.penetration_depth(dz, np.nan_to_num(rho)), pu, sk, grain, birth)}


def snowpack_series(segs, times: list[str]) -> list[dict]:
    """The nowcast profiles' instability from the runs' ``.pro`` files, segment by segment as ``web.build`` takes
    them (each run's profiles within [from, to), the last run's ``to`` included)."""
    want = set(times)
    got: dict[str, dict] = {}
    for i, (t_from, t_to, ro) in enumerate(segs):
        last = i == len(segs) - 1
        for key, d in parse_pro(Path(ro.pro)).items():
            if key not in want:
                continue
            ts = pd.Timestamp(key + ":00", tz="UTC")
            if len(segs) > 1 and not (t_from <= ts < t_to or (last and ts == t_to)):
                continue
            prof = snowpack_profile(d)
            if prof is not None:
                got[key] = prof
    return [{"t": k} | got[k] for k in times if k in got]


def write_snowpack(segs, nowcast: list[dict], out_dir: Path, plot: str, season: str, run_id: str) -> Path | None:
    """``<season>_instability.json`` for standard SNOWPACK's nowcast (never raises: a failure leaves no file)."""
    try:
        series = snowpack_series(segs, [p["t"] for p in nowcast])
        f = Path(out_dir) / plot / f"{season}_instability.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"label": LABEL, "site": plot, "season": season, "model": "standard SNOWPACK",
                                 "source_run_id": run_id, "instability_model": ins.MODEL_NAME,
                                 "likely_unstable": ins.LIKELY_UNSTABLE, "sk38_weak": SK38_WEAK,
                                 "bands": "punstable", "profiles": series}, separators=(",", ":")))
        return f
    except Exception:  # noqa: BLE001 - instability never stops the site update
        return None


# --------------------------------------------------------------------------------------------- the main model


def column_profile(col, g: dict, t0: pd.Timestamp | None = None) -> dict | None:
    """The main model's column (ground up) as bands and weakest layers: SK38 by SNOWPACK's formula on its elements
    and the Swiss model with estimated grains (``instability.column_punstable``)."""
    from snowagent.lab.services.column_stability import sk38

    n = len(col)
    if n == 0:
        return None
    idx = np.arange(n - 1, -1, -1)
    dz = np.asarray(col.dz, dtype=float)[idx]
    rho = np.asarray(col.rho, dtype=float)[idx]
    cls_ = [col.cls[i] for i in idx]
    age = np.asarray(col.age, dtype=float)[idx]
    sk = np.array(sk38(dz, rho, cls_, age_h=age, temp_c=np.asarray(col.T, dtype=float)[idx]), dtype=float)
    try:
        pu = ins.column_punstable(col, g) if ins.GRAIN_TABLE_PATH.is_file() else np.full(n, np.nan)
    except Exception:  # noqa: BLE001
        pu = np.full(n, np.nan)
    hs_cm = float(dz.sum() * 100.0)
    top_cm = hs_cm - (np.cumsum(dz) - dz) * 100.0
    bot_cm = top_cm - dz * 100.0
    birth = [None if t0 is None else (t0 - pd.Timedelta(hours=float(a))).strftime("%Y-%m-%d") for a in age]
    return {"hs": round(hs_cm, 1), "B": bands(top_cm, bot_cm, sk, STEP["sk38"], CAP["sk38"]),
            "W": weakest(top_cm, hs_cm, ins.penetration_depth(dz, rho), pu, sk, cls_, birth)}


def write_main(series: list[dict], out_dir: Path, plot: str, season: str, run: dict) -> Path | None:
    """``<season>_main_instability.json`` for the main model (never raises)."""
    try:
        f = Path(out_dir) / plot / f"{season}_main_instability.json"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"label": LABEL, "site": plot, "season": season, "model": run.get("name"),
                                 "source_run_id": run.get("run_id"), "instability_model": ins.MODEL_NAME,
                                 "likely_unstable": ins.LIKELY_UNSTABLE, "sk38_weak": SK38_WEAK,
                                 "bands": "sk38", "profiles": series}, separators=(",", ":")))
        return f
    except Exception:  # noqa: BLE001
        return None


__all__ = ["LABEL", "bands", "column_profile", "parse_pro", "snowpack_profile", "snowpack_series", "weakest",
           "write_main", "write_snowpack"]
