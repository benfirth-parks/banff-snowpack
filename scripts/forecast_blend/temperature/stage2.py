"""Stage 2 and the nine separate forecasts. python stage2.py run RAW_P RAW_T OUT [seasons...] | report OUT
Every 00 UTC issue through the site's main model (compiled column, ADR-545), snow depth at 24/48/72 h."""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import common as c

REPO = Path(__file__).resolve().parents[3]
KEYS = ("site", "avg3", "avg2", "avg23", "x3", "off3", "off2", "file3")
D2, D3 = slice(24, 48), slice(48, 72)


def _load(name, path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def col_at(wx, pit, I, h):
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import fastcol
    ext = I["new_ext"]()
    done = fastcol.run(cm.begin_run(wx, pit, I["g"], ext, I["site_code"]), I["g"], ext, h)
    if done is None:
        raise RuntimeError("compiled column refused the run")
    return done[0]


def job(a):
    plot, y, raw_p, raw_t, out = a
    from snowagent.ops.main_model import site_rows
    diag = _load("diag", REPO / "scripts/forecast_snowfall/diag.py")
    s2 = _load("s2", REPO / "scripts/forecast_blend/stage2.py")
    mft = diag.mft
    now = min(pd.Timestamp(f"{y + 1}-05-15", tz="UTC"), pd.Timestamp.now(tz="UTC").floor("h"))
    I = diag.plot_inputs(plot, y, now)
    hw = s2.hourly(Path(raw_p), plot)
    if y == 2026:  # the blind winter's files sit apart; scale from the three past winters
        k2 = s2.scales(s2.hourly(Path(raw_p).parent / "raw", plot), y)[1]
    else:
        k2 = s2.scales(hw, y)[1]
    P = {k: c.read(raw_p, plot, "precipitation", k) for k in (1, 2)}
    T = {k: c.read(raw_t, plot, "temperature_2m", k) for k in (1, 2)}
    avg = {k: T[k].drop(columns="season").mean(axis=1).where(T[k].drop(columns="season").notna().sum(axis=1) >= 5) for k in (1, 2)}
    # offsets: mean miss of the other winters at the plot's thermometers (stage 1's C3 and T3)
    off = {}
    folder = Path(raw_t).parent / "raw_t"
    obs = pd.concat([c.measured_ta(plot, z)[0] for z in (2023, 2024, 2025) if z != y])
    obs = obs[~obs.index.duplicated()]
    for k in (1, 2):
        d = c.read(folder, plot, "temperature_2m", k)
        d = d[d.season != y]
        ms = [m for m in d if m != "season"]
        a1, c1 = d[ms].mean(axis=1).where(d[ms].notna().sum(axis=1) >= 5), d[c.CONTROL[k]]
        ok = a1.notna() & c1.notna() & obs.reindex(d.index).notna()
        off[k] = [float((v - obs.reindex(d.index))[ok].mean()) for v in (a1, c1)]
    recs = []
    import os
    for issue in pd.date_range(os.environ.get("FROM", f"{y}-11-01"), f"{y + 1}-04-27", freq="D", tz="UTC"):
        if issue + pd.Timedelta(hours=72) > I["end"]:
            continue
        ff, _ = mft.forecast_forcing(I, issue, "gfs", 1.0)
        mm_, _ = mft.forecast_forcing(I, issue, mft.CHECK, 1.0)
        if ff is None:
            continue
        wx, times = ff
        n = int((times <= issue).sum())
        tt = times[n:n + 72]
        w = hw.reindex(tt)
        t_ = {k: T[k].reindex(tt[s]) for k, s in ((1, D2), (2, D3))}
        a_ = {k: avg[k].reindex(tt[s]) for k, s in ((1, D2), (2, D3))}
        need = [w.hrdps1.iloc[D2], w.blend2.iloc[D3], t_[1][c.CONTROL[1]], t_[2][c.CONTROL[2]], a_[1], a_[2]]
        if any(v.isna().any() for v in need):
            continue

        def swap(p2, p3, t2, t3, wx=wx, n=n):
            p, t = wx.psum[n:n + 72].copy(), wx.ta[n:n + 72].copy()
            p[D2], p[D3], t[D2], t[D3] = p2, p3, t2, t3
            return replace(wx, psum=np.concatenate([wx.psum[:n], p.clip(min=0)]), ta=np.concatenate([wx.ta[:n], t]))

        hr, b3 = w.hrdps1.to_numpy()[D2], w.blend2.to_numpy()[D3] * k2
        c2, c3 = t_[1][c.CONTROL[1]].to_numpy(), t_[2][c.CONTROL[2]].to_numpy()
        v = {"site": swap(hr, b3, c2, c3), "avg3": swap(hr, b3, c2, a_[2].to_numpy()),
             "avg2": swap(hr, b3, a_[1].to_numpy() - off[1][0], c3),
             "avg23": swap(hr, b3, a_[1].to_numpy() - off[1][0], a_[2].to_numpy()),
             "x3": swap(hr, b3, c2, a_[2].to_numpy() - off[2][0]), "off3": swap(hr, b3, c2, c3 - off[2][1]),
             "off2": swap(hr, b3, c2 - off[1][1], c3), "file3": swap(hr, b3, c2, wx.ta[n:n + 72][D3])}
        for m in c.MODELS:  # each model on its own temperature and precipitation; HRDPS goes on as GFS
            m3 = m if m in T[2] and m in P[2] else "gfs_global"
            if m not in T[1] or m not in P[1]:
                continue
            q = [P[1][m].reindex(tt[D2]), P[2][m3].reindex(tt[D3]), t_[1][m], t_[2][m3]]
            if not any(x.isna().any() for x in q):
                v["m_" + m] = swap(*[x.to_numpy() for x in q])
        t0 = float(wx.t[n - 1])
        before = [s for s in I["starts"] if s[1].t_rel_h <= t0]
        pit = before[-1][1] if before else None
        hs0, hs24 = (col_at(wx, pit, I, t0 + h).hs * 100 for h in (0, 24))
        rec = {"plot": plot, "season": y, "issue": issue.strftime("%Y-%m-%dT%H"), "hs0": hs0, "hs24": hs24, "runs": {}, "agree": {},
               "ta": {"file3": float(wx.ta[n:n + 72][D3].mean()), "gfs3": float(c3.mean()), "avg3": float(a_[2].mean())}}
        for k, f in v.items():
            rec["runs"][k] = [round(col_at(f, pit, I, t0 + h).hs * 100, 3) for h in (48, 72)]
        if mm_ is not None:  # grain types of the top 40 cm against the run on measured weather
            mwx, _t = mm_

            def rows(f, h):
                col = col_at(f, pit, I, t0 + h)
                wo = None
                if pit is not None:
                    o = col_at(f, None, I, t0 + h)
                    wo = (o.dz.copy(), list(o.cls))
                ts = issue + pd.Timedelta(hours=h)
                return site_rows(col, I["g"], pit, (f, t0 + h, I["site_code"], ts.dayofyear + ts.hour / 24), wo)
            for h in (48, 72):
                ref = rows(mwx, h)
                rec["agree"][str(h)] = {k: mft.grain_agree(rows(v[k], h), ref) for k in KEYS}
        recs.append(rec)
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / f"{plot}_{y}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    return plot, y, len(recs), round(k2, 3)


def table(out):
    ana = _load("ana", REPO / "scripts/forecast_snowfall/analyze.py")
    rows = []
    for f in sorted(Path(out).glob("*.jsonl")):
        for line in f.read_text().splitlines():
            r = json.loads(line)
            obs = ana.obs_of(r["plot"])
            t0 = pd.Timestamp(r["issue"] + ":00", tz="UTC")
            s = [ana.fc.sensor_depth_cm(obs, t0 + pd.Timedelta(hours=h)) for h in (0, 24, 48, 72)]
            if any(v is None or not np.isfinite(v) for v in s) or max(s) < ana.fc.BARE_CM:
                continue
            row = {k: r[k] for k in ("plot", "season", "issue")} | {"y2": s[2] - s[1], "y3": s[3] - s[2], "y23": s[3] - s[1]}
            for k, (a, b) in r["runs"].items():
                row |= {f"{k}|2": a - r["hs24"], f"{k}|3": b - a, f"{k}|23": b - r["hs24"]}
            for h, d in (("48", "2"), ("72", "3")):
                for k, v in r["agree"].get(h, {}).items():
                    row[f"agree|{k}|{d}"] = v
            row |= {f"ta|{k}": v for k, v in r["ta"].items()}
            rows.append(row)
    return pd.DataFrame(rows)


def report(out):
    d = table(out)
    d.to_csv(Path(out) / "days.csv", index=False)
    res, rng = {"n": len(d), "n_winter": d.season.value_counts().to_dict()}, np.random.default_rng(0)
    wk = d.issue.map(lambda s: pd.Timestamp(s + ":00").strftime("%G%V")).to_numpy()
    res["mean_ta_day3"] = d[[k for k in d if k.startswith("ta|")]].mean().round(2).to_dict()
    for day in ("2", "3", "23"):
        y, t = d[f"y{day}"], {}
        for k in KEYS:
            f = d[f"{k}|{day}"]
            e, e0 = (f - y).abs(), (d[f"site|{day}"] - y).abs()
            g = pd.DataFrame({"a": e, "b": e0}).groupby(wk).sum().to_numpy()
            pick = rng.integers(0, len(g), (4000, len(g)))
            b = g[pick].sum(1)
            snow, called = y >= 5, f >= 5
            t[k] = {"miss": round(e.mean(), 3), "vs_site_pct": round(100 * (e.mean() / e0.mean() - 1), 2),
                    "luck_pct": [round(100 * float(q), 2) for q in np.quantile(b[:, 0] / b[:, 1] - 1, [.025, .975])],
                    "winter_pct": {int(s): round(100 * (e[i].mean() / e0[i].mean() - 1), 2) for s, i in d.groupby("season").groups.items()},
                    "plot_pct": {s: round(100 * (e[i].mean() / e0[i].mean() - 1), 2) for s, i in d.groupby("plot").groups.items()},
                    "false": int((called & (y < 1)).sum()), "hits": int((called & snow).sum()), "snow_days": int(snow.sum()),
                    "snow_share": round(float(f[snow].clip(lower=0).sum() / y[snow].sum()), 3)}
            if day != "23":
                a = d[[f"agree|{k}|{day}", f"agree|site|{day}"]].dropna()
                t[k]["agree"] = round(float(a.iloc[:, 0].mean()), 4)
                t[k]["agree_minus_site"] = round(float((a.iloc[:, 0] - a.iloc[:, 1]).mean()), 4)
        # the nine separate forecasts: how often the sensor ended inside their range
        M = d[[f"m_{m}|{day}" for m in c.MODELS if f"m_{m}|{day}" in d]]
        ok = M.notna().sum(axis=1) >= 5
        lo, hi, yy = M[ok].min(axis=1), M[ok].max(axis=1), y[ok]
        inside = (yy >= lo - .5) & (yy <= hi + .5)  # half a cm: the page shows whole centimetres
        w = hi - lo
        miss = (d.loc[ok, f"site|{day}"] - yy).abs()
        t["nine"] = {"n": int(ok.sum()), "inside": round(float(inside.mean()), 3), "above": round(float((yy > hi + .5).mean()), 3),
                     "below": round(float((yy < lo - .5).mean()), 3), "median_range_cm": round(float(w.median()), 1),
                     "inside_winter": {int(s): round(float(inside[i].mean()), 3) for s, i in yy.groupby(d.season[ok]).groups.items()},
                     "inside_plot": {s: round(float(inside[i].mean()), 3) for s, i in yy.groupby(d["plot"][ok]).groups.items()},
                     "snow_days_inside": round(float(inside[yy >= 5].mean()), 3), "snow_days_above": round(float((yy > hi + .5)[yy >= 5].mean()), 3),
                     "site_miss_by_range": {f"{a}-{b} cm": [int(((w >= a) & (w < b)).sum()), round(float(miss[(w >= a) & (w < b)].mean()), 2)]
                                            for a, b in ((0, 2), (2, 5), (5, 10), (10, 99))},
                     "rank_corr_range_miss": round(float(w.corr(miss, method="spearman")), 3),
                     "miss_each": {k[2:].split("|")[0]: round(float((M[k] - y).abs().mean()), 2) for k in M}}
        res["day" + day] = t
    (Path(out) / "tables.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        ys = [int(s) for s in sys.argv[5:]] or [2023, 2024, 2025]
        with ProcessPoolExecutor(4) as ex:
            for r in ex.map(job, [(p, y, *sys.argv[2:5]) for y in ys for p in c.PLOTS]):
                print(*r, flush=True)
    else:
        report(sys.argv[2])
