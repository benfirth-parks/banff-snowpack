"""Tables for the forecast-snowfall diagnosis (ADR-277) from diag.py output.
    python scripts/forecast_snowfall/analyze.py DIR [DIR ...] [--json OUT]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

from snowagent.baseline.snow_depth import observed_snow_depth
from snowagent.ops import forecast_check as fc
from snowagent.web.build import _plot_cfg, station_loader

RUNS = ("base", "meas", "mfp", "lag", "pm")
STORM = fc.STORM_CM
_OBS: dict = {}


def obs_of(plot):
    if plot not in _OBS:
        cfg = _plot_cfg(plot)
        from snowagent.lab.agents.snowpack import despike_hs
        _OBS[plot] = despike_hs(observed_snow_depth(cfg["plots"][plot].get("hs_check", []), station_loader(cfg)))
    return _OBS[plot]


def day_rows(dirs) -> pd.DataFrame:
    rows = []
    for d in dirs:
        for f in sorted(Path(d).glob("*.jsonl")):
            for line in f.read_text().splitlines():
                r = json.loads(line)
                obs = obs_of(r["plot"])
                t0 = pd.Timestamp(r["issue"] + ":00", tz="UTC")
                s = [fc.sensor_depth_cm(obs, t0 + pd.Timedelta(hours=h)) for h in (0, 24, 48, 72)]
                for k in range(3):
                    row = {"plot": r["plot"], "season": r["season"], "source": r["source"], "issue": r["issue"],
                           "day": k + 1, "P": r["P"][k], "Pm": r["Pm"][k], "PL": r["PL"][k],
                           "gauge": bool(r["gauge"][k]) if r.get("gauge") else None, "T": r["T"][k], "Tm": r["Tm"][k],
                           "s_prev": s[k], "s": s[k + 1], "s0": s[0]}
                    for v in RUNS:
                        R = r["runs"][v]
                        prev = R["hs0"] if k == 0 else R[str(24 * k)]
                        cur = R[str(24 * (k + 1))]
                        row[f"{v}_new"] = None if None in (prev, cur) else max(cur - prev, 0.0)
                        row[f"{v}_chg"] = None if None in (R["hs0"], cur) else cur - R["hs0"]
                    rows.append(row)
    df = pd.DataFrame(rows)
    ok = df.s.notna() & df.s_prev.notna() & df.base_new.notna()
    ok &= df[["s", "s_prev"]].max(axis=1) >= fc.BARE_CM
    df = df[ok].copy()
    df["rise"] = df.s - df.s_prev
    df["schg"] = df.s - df.s0
    return df


def tables(df: pd.DataFrame) -> dict:
    out = {}
    for src, D in df.groupby("source"):
        res = {}
        for day, d in D.groupby("day"):
            snow = d[d.rise >= STORM]
            fsnow = d[d.base_new >= STORM]
            g = snow[snow.gauge == True]  # noqa: E712
            mae = {v: float((d[f"{v}_chg"] - d.schg).abs().mean()) for v in RUNS}
            mae["no_change"] = float(d.schg.abs().mean())
            res[day] = {
                "n": int(len(d)), "snow_days": int(len(snow)), "sensor_cm": round(float(snow.rise.sum()), 0),
                **{f"{v}_cm": round(float(snow[f"{v}_new"].sum()), 0) for v in RUNS},
                "water_fc_mm_gauge_days": round(float(g.P.sum()), 0), "water_meas_mm_gauge_days": round(float(g.Pm.sum()), 0),
                "gauge_snow_days": int(len(g)),
                "base_cm_gauge_days": round(float(g.base_new.sum()), 0), "meas_cm_gauge_days": round(float(g.meas_new.sum()), 0),
                "sensor_cm_gauge_days": round(float(g.rise.sum()), 0),
                "fc_snow_days": int(len(fsnow)), "fc_snow_days_model_cm": round(float(fsnow.base_new.sum()), 0),
                "fc_snow_days_sensor_cm": round(float(fsnow.rise.clip(lower=0).sum()), 0),
                "all_days_model_cm": round(float(d.base_new.sum()), 0),
                "all_days_meas_cm": round(float(d.meas_new.sum()), 0),
                "all_days_sensor_rise_cm": round(float(d.rise.clip(lower=0).sum()), 0),
                "mae_chg": {k: round(v, 3) for k, v in mae.items()},
                "false_snow": {v: int(((d.rise < 1.0) & (d[f"{v}_new"] >= STORM)).sum()) for v in RUNS},
                "corr_P_Pm_gauge": round(float(d[d.gauge == True][["P", "Pm"]].corr().iloc[0, 1]), 3),  # noqa: E712
            }
            # reliability of forecast water (gauge days): mean measured water by forecast-water bin
            gd = d[d.gauge == True]  # noqa: E712
            bins = [-0.01, 0.5, 2, 5, 10, 100]
            gd = gd.assign(b=pd.cut(gd.P, bins))
            res[day]["water_by_fc_bin"] = {str(k): {"n": int(len(x)), "fc": round(float(x.P.mean()), 2),
                                                     "meas": round(float(x.Pm.mean()), 2)}
                                           for k, x in gd.groupby("b", observed=True)}
            gd = gd.assign(bm=pd.cut(gd.Pm, bins))
            res[day]["water_by_meas_bin"] = {str(k): {"n": int(len(x)), "fc": round(float(x.P.mean()), 2),
                                                       "meas": round(float(x.Pm.mean()), 2)}
                                             for k, x in gd.groupby("bm", observed=True)}
            # depth per mm on snow days, sensor vs model on measured weather (gauge days with >=3 mm)
            gg = d[(d.gauge == True) & (d.Pm >= 3) & (d.Tm < -2)]  # noqa: E712  (chosen on water, not on the sensor)
            res[day]["water_days_n"] = int(len(gg))
            res[day]["cm_per_mm_sensor"] = round(float(gg.rise.sum() / gg.Pm.sum()), 2) if len(gg) else None
            res[day]["cm_per_mm_model_meas"] = round(float(gg.meas_new.sum() / gg.Pm.sum()), 2) if len(gg) else None
            gf = d[(d.gauge == True) & (d.P >= 3) & (d["T"] < -2)]  # noqa: E712
            res[day]["cm_per_mm_model_fc"] = round(float(gf.base_new.sum() / gf.P.sum()), 2) if len(gf) else None
            # per winter MAE base vs lag
            pw = d.groupby("season").apply(lambda x: pd.Series({v: (x[f"{v}_chg"] - x.schg).abs().mean() for v in RUNS}),
                                           include_groups=False)
            res[day]["lag_better_winters"] = f"{int((pw.lag < pw.base).sum())} of {len(pw)}"
            res[day]["pm_better_winters"] = f"{int((pw.pm < pw.base).sum())} of {len(pw)}"
        # 3-day window: storm totals
        w = D.groupby(["plot", "issue"]).agg(s3=("schg", "last"), b3=("base_chg", "last"), m3=("meas_chg", "last"),
                                             P3=("P", "sum"), Pm3=("Pm", "sum"), maxrise=("rise", "max"), nd=("day", "size"))
        w = w[w.nd == 3]
        st = w[w.maxrise >= STORM]
        res["window3"] = {"n": int(len(st)), "sensor_change_cm": round(float(st.s3.sum()), 0),
                          "base_change_cm": round(float(st.b3.sum()), 0), "meas_change_cm": round(float(st.m3.sum()), 0),
                          "fc_water": round(float(st.P3.sum()), 0), "meas_water": round(float(st.Pm3.sum()), 0)}
        out[src] = res
    return out


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    df = day_rows(args)
    t = tables(df)
    print(json.dumps(t, indent=1))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(t, indent=1))
    df.to_csv(Path(args[0]) / "days.csv", index=False)
