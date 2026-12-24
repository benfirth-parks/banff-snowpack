"""Ten-day range from the GEFS ensemble (ADR-690)."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from snowagent.ingest import gefs
from snowagent.lab.agents.column import Forcing
from snowagent.ops import ten_day as td

ROOT = Path(__file__).resolve().parents[2]
RUN = pd.Timestamp("2026-12-22T00:00Z")
CFG = td.load_config()


def _rows(plots, mm=1.0, t2m=263.15):
    return pd.DataFrame([{"run_utc": RUN.isoformat(), "member": m, "lead_h": ld, "point": p, "t2m_k": t2m,
                          "rh2m_pct": 80.0, "u10": 3.0, "v10": 4.0, "apcp_kgm2": mm * k, "sw_wm2": 40.0, "lw_wm2": 220.0}
                         for p in plots for k, m in enumerate(gefs.TEN_DAY_MEMBERS) for ld in gefs.TEN_DAY_LEADS])


def test_index_ranges_and_missing_variable():
    lines = [v.format(h=12, a=6) for v in gefs.TEN_DAY_VARS.values()]
    idx = "\n".join(f"{i + 1}:{i * 100}:d=2026122200:{ln}:ENS=+1" for i, ln in enumerate(lines))
    r = gefs.message_ranges(idx, 12)
    assert r["t2m_k"] == "bytes=0-99" and r["lw_wm2"] == "bytes=600-"
    with pytest.raises(ValueError):
        gefs.message_ranges(idx, 18)


def test_member_weather_is_corrected_and_keeps_the_water():
    fix = CFG["plots"]["bow_summit"]
    b = td.member_weather(_rows(["bow_summit"]), "bow_summit", (51.7, -116.5), RUN, fix, -20.0)
    assert len(b) == 11 and all(len(v) == 240 for v in b[3].values())
    assert b[3]["psum"].sum() == pytest.approx(3 * 40 * fix["precip"])
    assert b[0]["vw"][100] == pytest.approx(5 * fix["wind"])
    assert b[0]["ta"][23] == pytest.approx(-10 + fix["ta_by_hour"][0])
    assert b[0]["ta"][0] < b[0]["ta"][5]  # drawn in from the plot's colder last reading
    assert (b[0]["sw"] >= 0).all() and b[0]["sw"].max() > 100


def test_join_copies_and_leaves_the_season_alone():
    n = 48
    wx = Forcing(t=np.arange(-47.0, 1.0), ta=np.full(n, -5.0), rh=np.full(n, .8), vw=np.ones(n), sw=np.zeros(n),
                 lw=np.full(n, 220.0), psum=np.zeros(n), measured=np.ones(n, bool), hs=np.ones(n), dw=None,
                 gauge=np.ones(n, bool))
    b = td.member_weather(_rows(["bow_summit"]), "bow_summit", (51.7, -116.5), RUN, CFG["plots"]["bow_summit"], -5.0)[1]
    f = td.join(wx, 40, b)
    assert len(f.t) == 280 and f.t[40] == wx.t[39] + 1 and np.isnan(f.hs[40:]).all() and f.dw is None
    assert len(wx.t) == n and wx.hs.all()


def test_range_widens_with_spread_and_lead():
    calm, wild = np.full(11, 10.0), np.linspace(-10, 30, 11)
    w = lambda x, d: td.depth_range(x, CFG["depth"][d])[2] - td.depth_range(x, CFG["depth"][d])[0]  # noqa: E731
    assert w(wild, "3") > w(calm, "3") > 0
    assert w(calm, "3") < w(calm, "5") < w(calm, "7") < w(calm, "10")


def test_typical_is_the_run_most_like_the_others():
    a = [[100.0, 60.0, "RG", 3.0], [60.0, 0.0, "FC", 2.0]]
    odd = [[100.0, 0.0, "MFcr", 5.0]]
    assert td.typical([odd, a, a, a]) in (1, 2, 3)
    assert td.typical([[], a, a]) in (1, 2)


def test_season_and_whole_runs(tmp_path):
    assert td.in_season(RUN, CFG) and td.in_season(pd.Timestamp("2027-04-05T00Z"), CFG)
    assert not td.in_season(pd.Timestamp("2027-04-06T00Z"), CFG) and not td.in_season(pd.Timestamp("2026-10-31T00Z"), CFG)
    f = td.run_path(RUN, tmp_path)
    assert td.read_run(f, CFG["plots"]) is None
    d = _rows(CFG["plots"])
    d.to_csv(f, index=False)
    assert td.read_run(f, CFG["plots"]) is not None
    d.iloc[:-1].to_csv(f, index=False)
    assert td.read_run(f, CFG["plots"]) is None


def test_no_recent_run_gives_no_range(tmp_path):
    assert td.plot_range("bow_summit", None, pd.DatetimeIndex([RUN]), [], {}, None, "BOW", RUN + pd.Timedelta(hours=14),
                         tmp_path) is None
    assert td.plot_range("parker_ridge", None, None, [], {}, None, "PARK", RUN, tmp_path) is None  # not checked there
    f = td.write_file(tmp_path, {}, {"genome_hash": "x"}, RUN)
    rec = json.loads(f.read_text())
    assert rec["plots"] == {} and rec["config_hash"] and "Not an avalanche forecast" in rec["label"]


def test_every_run_knows_the_date_for_the_calendar_rules(tmp_path, monkeypatch):
    """The late-winter ground rule (ADR-297, on since ADR-680) needs the day of year of the forcing's hour 0."""
    from types import SimpleNamespace

    from snowagent.ops import main_model as mm

    times = pd.date_range(RUN - pd.Timedelta(hours=47), RUN, freq="h")
    n, seen = len(times), []
    wx = Forcing(t=np.arange(-47.0, 1.0), ta=np.full(n, -5.0), rh=np.full(n, .8), vw=np.ones(n), sw=np.zeros(n),
                 lw=np.full(n, 220.0), psum=np.zeros(n), measured=np.ones(n, bool), hs=np.ones(n), dw=None,
                 gauge=np.ones(n, bool))

    def column(_wx, _pit, _g, new_ext, _site, _t):
        seen.append(new_ext().doy)
        return SimpleNamespace(hs=1.0)

    monkeypatch.setattr(td, "_column", column)
    monkeypatch.setattr(mm, "site_rows", lambda *_a: [[100.0, 0.0, "RG", 3.0]])
    _rows(["bow_summit"]).to_csv(td.run_path(RUN, tmp_path), index=False)
    out = td.plot_range("bow_summit", wx, times, [], {}, lambda: SimpleNamespace(doy=None), "BOW",
                        RUN + pd.Timedelta(hours=14), tmp_path)
    assert out["runs"] == 11 and len(seen) == 1 + 11 * 4 and set(seen) == {float(times[0].dayofyear)}


def test_the_daily_build_writes_the_range_and_warns_when_a_plot_fails(tmp_path, monkeypatch):
    from snowagent.ops import main_model as mm

    def fake(plot, y, model, now=None, spec=None, observed=None, forecasts=None, spread=False, ten_day=False):
        td_ = {"_ten_day": {"error": "ValueError: x"} if plot == "simpson" else
               {"run": RUN.isoformat(), "forcing_hash": "abcdef0123456789", "days": []}} if ten_day else {}
        return {"id": "x", "name": model.name, "run_id": f"main-{plot}", "nowcast": [{"t": "2026-12-22T12"}]} | td_

    monkeypatch.setattr(mm, "run_main_season", fake)
    monkeypatch.chdir(ROOT)
    res = mm.build_main(2026, tmp_path, RUN + pd.Timedelta(hours=14))
    d = json.loads((tmp_path / td.FILE).read_text())
    assert "simpson" not in d["plots"] and d["plots"]["bow_summit"]["run_id"].startswith("ten-day-bow_summit-2026-12-22-")
    assert any(w["source"] == "ten_day:simpson" for w in res["warnings"])
    assert "_ten_day" not in json.loads((tmp_path / "bow_summit/2026-2027_main.json").read_text())["main"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_page_hides_old_runs_and_past_days():
    js = """const T=require(process.argv[1]);const D=86400e3,r=Date.parse('2026-12-22T00:00Z');
    const p={run:'2026-12-22T00:00Z',start_cm:100,runs:11,days:[3,10].map(d=>({day:d,valid_utc:new Date(r+d*D).toISOString(),low_cm:100-d,mid_cm:100,high_cm:100+d})),
      typical:{valid_utc:new Date(r+10*D).toISOString(),hs:100,L:[[100,0,'RG',3]]}};
    const data={plots:{a:p}},n=(d)=>'D'+d.getUTCDate();
    const h=T.html(T.entry(data,'a',r+D),n,()=>'<svg/>',{range_holds:0.8});
    console.log(JSON.stringify([T.entry(data,'a',r+3*D),T.entry(data,'b',r),T.entry(null,'a',r),h.includes('90 to 110 cm'),h.includes('8 times in 10'),h.includes('<svg/>'),T.bars(T.entry(data,'a',r),n).rows[1]]))"""
    out = json.loads(subprocess.run(["node", "-e", js, str(ROOT / "web/ten-day.js")], capture_output=True, text=True,
                                    check=True).stdout)
    assert out[:3] == [None, None, None] and out[3:6] == [True, True, True]
    assert out[6]["left"] == 0 and out[6]["width"] == 100 and out[6]["mid"] == 50
