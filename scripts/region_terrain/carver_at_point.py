"""Carver at any point, from ERA5 weather alone (exploratory, wider-region groundwork, 2026-12-05).

The site's main model (``config/site_main_model.json``) runs from bare ground on 15 September to 30 June at a point
that has no station: ERA5 nearest cell moved to the point's height (lapse rate, dew point kept; no station-fitted
offset), a flat open unit, no snow depth sensor, no pits. ERA5 precipitation is multiplied by one regional snowfall
factor ``--snow-factor`` (the total that reaches the column, after the genome's own Bow multiplier, which unknown
plot codes fall back to). Returns the daily snow depth.

    python scripts/region_terrain/carver_at_point.py --lat 51.457 --lon -116.358 --elev 2210 --season 2016
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

END_MMDD = "06-30"  # season end; the melt-out check runs to mid-August
# Before ADR-231 (2026-12-14) snowfall on a slope was cut by cos(slope) and the column's depth then read as vertical
# depth. True keeps that old behaviour (for comparisons only); env REGION_SLOPE_CUT=1 sets it for a whole run.
SLOPE_CUT = os.environ.get("REGION_SLOPE_CUT", "0") == "1"
VIRT = "VIRT"  # plot code with no plot genes: Carver's Bow snowfall gene applies (column.plot_snow_mult)


CASR_DIR = Path("data/raw/casr")


def casr_precip(lat: float, lon: float, idx: pd.DatetimeIndex) -> pd.Series:
    """CaSR v3.2 hourly precipitation (CaPA analysis, ~10 km, README §6), nearest cell, mm per hour."""
    import h5py

    from snowagent.ingest.casr import _read, nearest_cell

    parts = []
    for f in sorted(CASR_DIR.glob("CaSR_v3.2_A_PR0_SFC_*.nc")):
        with h5py.File(f, "r") as h:
            i, j, _ = nearest_cell(h["lat"][:], h["lon"][:], lat, lon)
        parts.append(_read(f, "A_PR0_SFC", i, j) * 1000.0)
    s = pd.concat(parts).sort_index()
    s = s[~s.index.duplicated()]
    return s.reindex(idx)


def _es(t_c):
    return 6.112 * np.exp(17.62 * t_c / (243.12 + t_c))


def _dew(t_c, rh):
    g = np.log(np.clip(rh, 0.01, 1.0)) + 17.62 * t_c / (243.12 + t_c)
    return 243.12 * g / (17.62 - g)


def run_point(lat: float, lon: float, elev: float, season: int, snow_factor: float,
              era5_dir: Path = Path("data/interim/era5"), unit=None, precip: str = "era5",
              detail: dict | None = None, snap: pd.Timestamp | None = None,
              genes: dict | None = None, temps: str = "era5", snaps: list | None = None,
              end_date: str | None = None, pu: bool = False, psum_scale: pd.Series | None = None,
              hs_obs: pd.Series | None = None, trace: list | None = None,
              slope_cut: bool | None = None) -> pd.Series:
    from snowagent.baseline.assemble import assemble
    from snowagent.lab.agents.column import run_hours
    from snowagent.ops.main_model import column_inputs, load_main, model_parts
    from snowagent.spatial_forcing.builder import ForcingConfig, build_unit_forcing, vertical_column_psum
    from snowagent.terrain.units import site_unit

    g, new_ext, _ = model_parts(load_main().checked_genome())
    if genes:  # experiment overrides (the genome's own dict is shared by new_ext, so update it in place)
        g.update(genes)
    bow = float(g.get("col_precip_mult_bow", 1.0))
    p = {"lat": lat, "lon": lon, "elevation_m": elev, "psum_factor": 1.0, "era5_psum_factor": snow_factor / bow}
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
        yaml.safe_dump({"plots": {"pt": p}, "station_elevation_m": {}}, fh)
        cfg_path = Path(fh.name)
    start = pd.Timestamp(f"{season}-09-15", tz="UTC")
    end = pd.Timestamp(end_date or f"{season + 1}-{END_MMDD}", tz="UTC")
    pf = assemble("pt", str(start - pd.Timedelta(hours=6)), str(end), cfg_path=cfg_path, era5_dir=era5_dir,
                  era5_only={"method": "constant", "ta_offset_k": 0.0, "psum_ratio": 1.0})
    cfg_path.unlink()
    if precip == "casr":  # CaSR precipitation in place of ERA5's; sources stay "era5" so the same factor applies
        c = casr_precip(lat, lon, pf.data.index)
        pf.data["psum"] = c.fillna(pf.data["psum"]).clip(lower=0.0)
    if psum_scale is not None:  # daily snowfall scale (tz-naive dates), e.g. a storm-by-storm station anchor
        day = pf.data.index.tz_localize(None).normalize()
        pf.data["psum"] = pf.data["psum"] * psum_scale.reindex(day).fillna(1.0).to_numpy(dtype=float)
    if temps == "stations":  # the nearest Parks stations' readings, moved to the spot's height; ERA5 fills gaps
        import sys

        sys.path.insert(0, str(Path(__file__).parent))
        from station_temps import spot_ta

        st = spot_ta(lat, lon, elev, pf.data.index)
        ta0 = pf.data["ta"] - 273.15
        td = _dew(ta0, pf.data["rh"])
        ta1 = st.fillna(ta0)
        pf.data["ta"] = ta1 + 273.15
        pf.data["rh"] = (_es(td) / _es(ta1)).clip(upper=1.0)
        if detail is not None:
            detail["station_share"] = round(float(st.notna().mean()), 2)
    unit = unit or site_unit("pt", "region", "flat-open-v1", lat, lon, elev)
    smet = build_unit_forcing(pf.data, lat, lon, elev, unit, ForcingConfig()).smet
    if not (SLOPE_CUT if slope_cut is None else slope_cut):  # ADR-231: the column's depth is vertical depth
        smet = vertical_column_psum(smet, unit.slope_deg)
    smet = smet[(smet.index >= start) & (smet.index <= end)].dropna(subset=["TA", "RH", "ISWR"])
    wx, _ = column_inputs(pf, smet, p, hs_obs)  # hs_obs: a depth sensor (m, hourly) in sensor mode
    hs = np.full(len(smet), np.nan)
    mar1 = snap if snap is not None else pd.Timestamp(f"{season + 1}-03-01 18:00", tz="UTC")
    snapset = set(snaps or [])
    for col, _notes, i in run_hours(wx, None, g, new_ext(), VIRT, float(wx.t[-1])):
        if i >= 0:
            hs[i] = col.hs
            if trace is not None:  # per hour: time, sensor-added snow (m), precipitation snow (mm), new-snow density
                from snowagent.lab.agents.column import new_snow_density
                trace.append((smet.index[i], _notes["sensor_snow_m"], _notes["precip_snow_mm"],
                              float(new_snow_density(float(wx.ta[i]), float(wx.vw[i]), g)), float(wx.psum[i])))
            if detail is not None and smet.index[i] in snapset:  # extra profile snapshots (thickness cm, grain)
                day = str(smet.index[i].date())
                lay = [[round(float(col.dz[k]) * 100, 1), list(col.cls)[k]] for k in range(len(col.cls))]
                if pu and len(col):  # + P(unstable) per element, bottom to top; null for the top element and NaN
                    from snowagent.lab.services.instability import column_punstable
                    pv = column_punstable(col, g)[::-1]
                    for k in range(len(lay)):
                        v = float(pv[k])
                        lay[k].append(None if k == len(lay) - 1 or not np.isfinite(v) else round(v, 2))
                    depth = np.cumsum(np.asarray(col.dz, float)[::-1])[::-1]  # depth below surface to element bottom
                    top = depth - np.asarray(col.dz, float)  # depth to element top
                    ok = [k for k in range(len(lay)) if top[k] >= 0.02 and lay[k][2] is not None]
                    if ok:
                        kk = max(ok, key=lambda k: lay[k][2])
                        detail.setdefault("pmax", {})[day] = [lay[kk][2], round(float(top[kk] + col.dz[kk] / 2) * 100, 1)]
                detail.setdefault("profiles", {})[day] = lay
            if detail is not None and smet.index[i] == mar1:
                cls = list(col.cls)
                detail["mar1_hs_cm"] = round(col.hs * 100, 1)
                detail["mar1_crusts"] = sum(1 for k in range(len(cls)) if cls[k] == "MFcr" and (k == 0 or cls[k - 1] != "MFcr"))
                detail["mar1_facet_cm"] = round(float(sum(col.dz[k] for k in range(len(cls)) if cls[k] in ("FC", "DH"))) * 100, 1)
                detail["mar1_layers"] = [(round(float(col.dz[k]) * 100, 1), cls[k]) for k in range(len(cls))]
    d = pd.Series(hs, index=smet.index).resample("D").mean()
    if detail is not None:
        win = smet["ISWR"][(smet.index.month.isin([12, 1, 2]))]
        detail["sun_dec_feb_wm2"] = round(float(win.mean()), 1)
        peak = d.idxmax()
        gone = d[peak:][d[peak:] < 0.05]
        detail["peak_cm"] = round(float(d.max()) * 100, 1)
        detail["melt_out_doy"] = int(gone.index[0].dayofyear) if len(gone) else None
        detail["melt_out"] = str(gone.index[0].date()) if len(gone) else None
    return d


HEIGHT_RULE = (1.42, 0.14)  # ERA5 boost = a + b per 100 m above the ERA5 square (snow_rule_loso.py, 2026-12-05)


def run_point_detail(lat: float, lon: float, season: int, sloped: bool = True,
                     snap: pd.Timestamp | None = None, genes: dict | None = None, temps: str = "era5",
                     boost_fn=None, end_date: str | None = None, psum_scale: pd.Series | None = None,
                     slope_cut: bool | None = None) -> dict:
    """One winter at a real point with the height snowfall rule (or boost_fn(lat, lon, z, era5_z)): sun received, melt-out, and the 1 March layers."""
    import sys

    sys.path.insert(0, str(Path(__file__).parent))
    from slope_unit import slope_unit

    from snowagent.baseline.assemble import era5_cell_series

    unit, z = slope_unit(lat, lon)
    if not sloped:
        unit = unit.model_copy(update={"slope_deg": 0.0, "aspect_deg": None, "sky_view_factor": 1.0,
                                       "horizon_elevation_deg": [0.0] * len(unit.horizon_azimuths_deg)})
    _, ez = era5_cell_series(lat, lon, pd.date_range("2016-01-01", periods=2, freq="h", tz="UTC"),
                             Path("data/interim/era5"))
    boost = HEIGHT_RULE[0] + HEIGHT_RULE[1] * (z - ez) / 100.0 if boost_fn is None else boost_fn(lat, lon, z, ez)
    out = {}
    run_point(lat, lon, z, season, boost, unit=unit, detail=out, snap=snap, genes=genes, temps=temps, end_date=end_date,
              psum_scale=psum_scale, slope_cut=slope_cut)
    out |= {"slope_deg": round(unit.slope_deg, 1), "aspect_deg": round(unit.aspect_deg or -1), "elev_m": round(z),
            "boost": round(boost, 2)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lat", type=float, required=True)
    ap.add_argument("--lon", type=float, required=True)
    ap.add_argument("--elev", type=float, required=True)
    ap.add_argument("--season", type=int, required=True, help="first year, e.g. 2016 for 2016-17")
    ap.add_argument("--snow-factor", type=float, default=1.3)
    ap.add_argument("--precip", choices=["era5", "casr"], default="era5")
    a = ap.parse_args()
    s = run_point(a.lat, a.lon, a.elev, a.season, a.snow_factor, precip=a.precip)
    print(json.dumps({"peak_cm": round(float(s.max()) * 100, 1), "peak_day": str(s.idxmax().date())}))


if __name__ == "__main__":
    main()
