"""Build the regional map's 2.5 km hexagon layer (ADR-1027): the main model at every start zone, this winter.

Research preview. Runs the site's main model, with the live map's settings and snowfall factors, at each start zone
on the saved 2.5 km weather (GFS to 21 Oct, HRDPS at the map's nearest spot 22 Oct to 10 Nov, HRDPS at each hexagon
from 11 Nov), reads SK38-CCL (ADR-1001) from the last 18 UTC profile and gathers it per hexagon
(`snowagent.web.hex_layer`). It fetches nothing and reads no bulletins, ratings, pits or InfoEx.

usage, from the repo root:
  python scripts/build_hex_layer.py --zones ZONES.json --hexagons HEXAGONS.geojson --weather DIR --live LIVE_INDEX.json
      [--out web/research-data/start-zones/hexagons.json] [--every N] [--workers 4]
DIR holds gfs-2026-27/ and hrdps-2026-27/ (the start-zone work's saved weather). LIVE_INDEX is the live map's
index.json, for the day's snowfall factors.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
import time
import warnings
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
T0 = pd.Timestamp("2026-09-15", tz="UTC")
G: dict = {}  # shared with the worker processes (fork)


def hex_points(hexagons: dict) -> dict[str, tuple[float, float]]:
    pts = {}
    for f in hexagons["features"]:
        g = f["geometry"]
        c = (g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0])[:-1]
        pts[str(f["properties"].get("id", f.get("id")))] = (sum(p[1] for p in c) / len(c), sum(p[0] for p in c) / len(c))
    return pts


def _load(files: list[Path]) -> list[tuple[str, dict]]:
    return [(f.name.split("_")[1][:10], dict(iter(pd.read_csv(f).groupby("point")))) for f in files]


def _day1(files, point, reader):
    """The first 24 h of each daily run, joined."""
    parts, elev = [], None
    for run, df in files:
        r = pd.Timestamp(pd.to_datetime(run, format="%Y%m%d%H"), tz="UTC")
        h, elev = reader(df, point)
        parts.append(h[(h.index > r) & (h.index <= r + pd.Timedelta(hours=24))].dropna())
    h = pd.concat(parts)
    return h[~h.index.duplicated(keep="last")], elev


def hex_weather(h: str):
    from snowagent.forecast.gfs_point import gfs_hourly
    from snowagent.ops import region_live as rl
    from snowagent.ops.rdps import rdps_hourly

    D, sp = G["D"], G["spots"]
    la, lo = G["pts"][h]
    near = min((s for s in sp if s in D["old"][0][1]), key=lambda s: rl._km((la, lo), (sp[s]["lat"], sp[s]["lon"])))
    gfs = lambda d, p: gfs_hourly(d[p], p)  # noqa: E731
    hr = lambda d, p: rdps_hourly(d[p], p)  # noqa: E731
    return h, [(*_day1(D["gfs"], h, gfs), "gfs"), (*_day1(D["old"], near, hr), "hrdps"), (*_day1(D["new"], h, hr), "hrdps")]


def job(c: dict):
    try:
        from snowagent.contracts import TerrainUnit
        from snowagent.lab.agents import fastcol
        from snowagent.lab.agents.column import Forcing
        from snowagent.ops import region_live as rl
        from snowagent.ops.main_model import load_main, model_parts
        from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing

        cfg, end = G["cfg"], G["end"]
        s = dict(c, tree_share=0.0)
        ll = (c["lat"], c["lon"])
        loc = cfg["station_location"]
        if min(loc, key=lambda k: rl._km(ll, loc[k])) == "big_bend":
            s |= {"station": "big_bend", "wetness": 1.0, "station_km": rl._km(ll, loc["big_bend"])}
        g, ext, _ = model_parts(load_main().checked_genome())
        g.update(rl.spot_genes(s, cfg))
        unit = c["unit"] if isinstance(c["unit"], dict) else ast.literal_eval(c["unit"])
        u = TerrainUnit(**unit)
        parts, mult = [], []
        last = T0 - pd.Timedelta(hours=1)
        for h, z, src in G["wx"][c["hex"]]:
            h = h[(h.index >= T0) & (h.index <= end)]
            q = build_unit_forcing(h, *ll, z, u, ForcingConfig()).smet
            q = q[q.index > last]
            last = q.index[-1]
            parts.append(q)
            mult += [rl.spot_boost(s, cfg, src)] * len(q)
        m = pd.concat(parts)
        ok = m[["TA", "RH", "ISWR"]].notna().all(axis=1)
        mult, m = np.array(mult)[ok], m[ok]
        i = m.index
        f = lambda k: m[k].to_numpy(float)  # noqa: E731
        wx = Forcing(
            t=((i - i[0]) / pd.Timedelta(hours=1)).to_numpy(float), ta=f("TA") - 273.15, rh=f("RH"), vw=f("VW"),
            sw=f("ISWR"), lw=m["ILWR"].ffill().bfill().to_numpy(float),
            psum=np.nan_to_num(f("PSUM")).clip(min=0) * mult / float(g.get("col_precip_mult_bow", 1.0)),
            measured=np.ones(len(i), bool), hs=None, dw=f("DW") if "DW" in m else None,
        )  # fmt: skip
        want = np.flatnonzero(i == end).tolist()
        if not want:
            return c["id"], f"no weather at {end}"
        hs, cols = fastcol.run_at(wx, None, g, ext, "VIRT", float(wx.t[-1]), want)
        col = list(cols)[-1][0]
        low = rl._layers(col)[1] if len(col) else None
        gap = int((i[-1] - i[0]) / pd.Timedelta(hours=1)) + 1 - len(i)
        return c["id"], {"hs_cm": round(float(hs[want[-1]]) * 100, 1), "ccl": low and low[0], "layer_depth_cm": low and low[1], "gap_h": gap}
    except Exception:
        import traceback

        return c["id"], traceback.format_exc()[-900:]


def main() -> None:
    from snowagent.ops import region_live as rl
    from snowagent.ops.main_model import load_main
    from snowagent.web import hex_layer

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zones", required=True, type=Path)
    ap.add_argument("--hexagons", required=True, type=Path)
    ap.add_argument("--weather", required=True, type=Path)
    ap.add_argument("--live", required=True, type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "web/research-data/start-zones/hexagons.json")
    ap.add_argument("--every", type=int, default=1)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    t = time.time()
    zones = json.loads(a.zones.read_text())[:: a.every]
    hexagons = json.loads(a.hexagons.read_text())
    live = json.loads(a.live.read_text())
    cfg = rl.settings()
    cfg["hrdps_ratio"] = live["settings"]["hrdps_ratio"]
    new = sorted((a.weather / "hrdps-2026-27").glob("hrdps_*.csv"))
    files = {
        "gfs": sorted((a.weather / "gfs-2026-27").glob("*.csv")),
        "old": [f for f in sorted((ROOT / "archive/forecasts/region/hrdps").glob("*.csv.gz")) if f.name[6:14] < "20261111"],
        "new": new,
    }
    end = pd.Timestamp(new[-1].name[6:14], tz="UTC") + pd.Timedelta(hours=18)
    sha = hashlib.sha256()
    for f in [x for k in files for x in files[k]]:
        sha.update(f.name.encode() + hashlib.sha256(f.read_bytes()).digest())
    G.update(pts=hex_points(hexagons), spots={s["id"]: s for s in rl.spots()}, cfg=cfg, end=end, D={k: _load(v) for k, v in files.items()})
    hx = sorted({c["hex"] for c in zones})
    with Pool(a.workers) as p:
        G["wx"] = dict(p.map(hex_weather, hx, chunksize=8))
    G["D"] = None
    print("weather ready for", len(hx), "hexagons to", end, round(time.time() - t), "s", flush=True)
    with Pool(a.workers) as p:
        res = dict(p.map(job, zones, chunksize=10))
    bad = {k: v for k, v in res.items() if isinstance(v, str)}
    gaps = sum(1 for v in res.values() if not isinstance(v, str) and v["gap_h"])
    print(len(res), "start zones run,", len(bad), "failed,", gaps, "with missing hours", round(time.time() - t), "s", *list(bad.values())[:1], flush=True)
    if len(bad) > 0.02 * len(res):
        sys.exit("FAILED: too many start zones failed; layer not written")
    rows = [{"hex": z["hex"], "height_band": z["height_band"], "hectares": z["hectares"], **res[z["id"]]} for z in zones if z["id"] not in bad]
    genome = load_main().checked_genome()
    gh = hashlib.sha256(json.dumps(genome, sort_keys=True, default=str).encode()).hexdigest()
    cs = hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()
    trace = {
        "run_id": f"hex-layer-2026-{gh[:10]}-{cs[:8]}-{end:%Y%m%dT%H}",
        "genome_hash": gh,
        "config_sha256": cs,
        "forcing_hash": sha.hexdigest(),
        "engine": "lab column model (no SNOWPACK)",
        "live_run_id": live.get("run_id"),
        "time_utc": end.isoformat(),
        "built_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
        "failed": len(bad),
        "source": "main model at start zones on 2.5 km forecast weather with the live map's settings (ADR-1027)",
    }
    idx = json.loads((ROOT / "web/research-data/region/index.json").read_text())
    out = hex_layer.build(hexagons, rows, idx["map"], as_of=str(end.date()), trace=trace)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, separators=(",", ":")))
    v = [h["v"]["all"][0] for h in out["hexagons"] if h["v"].get("all") and h["v"]["all"][0] is not None]
    print(f"RESULT: {a.out} written for {out['as_of']}: {len(v)} hexagons with a reading, median {np.median(v):.2f}; {round(time.time() - t)} s")


if __name__ == "__main__":
    main()
