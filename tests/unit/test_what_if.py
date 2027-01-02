"""ADR-695: the what-if runs (30 cm of new snow) and the card that shows them."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from snowagent.lab.agents.column import Forcing
from snowagent.ops import main_model as mm
from snowagent.ops import what_if as wi

ROOT = Path(__file__).resolve().parents[2]
N, I0 = 24 * 20, 24 * 17
TIMES = pd.date_range("2027-01-01", periods=N, freq="h", tz="UTC")


def _wx(ta=-10.0):
    h = np.arange(N)
    psum = np.where((h % 96) < 10, 1.0, 0.0)
    return Forcing(t=h.astype(float), ta=ta + 3 * np.sin(h / 24 * 2 * np.pi), rh=np.full(N, 0.7), vw=np.full(N, 2.0),
                   sw=np.clip(300 * np.sin((h % 24 - 6) / 12 * np.pi), 0, None), lw=np.full(N, 220.0), psum=psum,
                   measured=h < I0, hs=None)


@pytest.fixture(scope="module")
def parts():
    model = mm.load_main(ROOT / "config" / "site_main_model.json")
    return mm.model_parts(model.checked_genome())


@pytest.fixture(scope="module")
def runs(parts):
    g, new_ext, _ = parts
    wx = _wx()
    before = {k: v.copy() for k, v in vars(wx).items() if isinstance(v, np.ndarray)}
    out = wi.run_what_ifs(wx, TIMES, TIMES[I0 - 1], [], g, new_ext, "GOAT")
    assert all(np.array_equal(v, getattr(wx, k)) for k, v in before.items())  # the forecast's weather is untouched
    return {r["id"]: r for r in out}


def test_only_the_weather_after_the_issue_changes(parts):
    wx = _wx()
    s = wi.storm(wx, I0, 0.3, parts[0])
    for k in ("ta", "rh", "vw", "sw", "lw", "psum"):
        assert np.array_equal(getattr(s, k)[:I0], getattr(wx, k)[:I0])
    end = I0 + wi.STORM_H
    assert np.array_equal(s.psum[end:], wx.psum[end:]) and np.array_equal(s.ta[end:], wx.ta[end:])
    assert (s.ta[I0:end] <= wi.STORM_MAX_TA).all() and (s.ta[I0:end] >= wi.STORM_MIN_TA).all()
    assert (s.rh[I0:end] >= wi.STORM_MIN_RH).all()
    assert wi.storm(wx, I0, 0.0, parts[0]).psum[I0:end].sum() == 0.0  # it takes the place of the forecast's own snow


def test_the_storm_stands_thirty_centimetres_higher_after_its_day(parts, runs):
    g, new_ext, _ = parts
    dry = wi.storm(_wx(), I0, 0.0, g)
    hs = mm.step_season(dry, TIMES, [], g, new_ext, "GOAT", lambda _t: False)[1]
    day1 = runs["storm"]["P"][0]
    assert day1["t"] == TIMES[I0 - 1 + 24].strftime("%Y-%m-%dT%H")
    assert day1["hs"] - 100 * hs.iloc[I0 + 23] == pytest.approx(30.0, abs=1.5)
    assert runs["storm"]["fell_cm"] > 30 and [p["hs"] for p in runs["storm"]["P"]] == sorted(
        (p["hs"] for p in runs["storm"]["P"]), reverse=True)  # and then it settles
    assert [len(r["P"]) for r in runs.values()] == [3]


def test_a_plot_whose_forecast_cannot_be_reproduced_loses_its_file(tmp_path, monkeypatch):
    model = mm.load_main(ROOT / "config" / "site_main_model.json")
    d = tmp_path / "goats_eye"
    d.mkdir()
    (d / "2026-2027_main_forecasts.json").write_text(json.dumps(
        {"model": {"genome_hash": model.checked_genome().genome_hash, "code_version": "c"}, "initial_state_run_id": "r",
         "issues": [{"issue": "2027-01-17T23", "forcing_hash": "not this", "P": []}]}))
    old = d / "2026-2027_main_whatif.json"
    old.write_text("{}")
    wx = _wx()
    monkeypatch.setattr(wi, "_season_inputs", lambda *a: ({}, {}, None, pd.DataFrame(index=TIMES), wx, TIMES[0], []))
    monkeypatch.setattr(wi, "issue_forcing", lambda *a: (wx, TIMES))
    cfg = ROOT / "config" / "site_main_model.json"
    res = wi.build_what_if(2026, tmp_path, config=cfg)
    assert not old.exists() and res["plots"] == [] and "could not be reproduced" in res["warnings"][0]["message"]
    f = d / "2026-2027_main_forecasts.json"
    rec = json.loads(f.read_text())
    rec["issues"][0]["forcing_hash"] = wi.forcing_hash(wx)
    f.write_text(json.dumps(rec))
    assert wi.build_what_if(2026, tmp_path, config=cfg)["plots"] == ["goats_eye"]
    out = json.loads(old.read_text())
    assert out["initial_state_run_id"] == "r" and [r["id"] for r in out["runs"]] == ["storm"]


def test_a_what_if_made_from_the_same_stored_forecast_is_kept(tmp_path, monkeypatch):
    """ADR-1030: new station hours move a filled gap's offset, so the issued forecast's weather can't be rebuilt to
    the last digit; the what-if already made from that forecast stays."""
    model = mm.load_main(ROOT / "config" / "site_main_model.json")
    cfg = ROOT / "config" / "site_main_model.json"
    d = tmp_path / "goats_eye"
    d.mkdir()
    wx = _wx()
    src = d / "2026-2027_main_forecasts.json"
    fcs = {"model": {"genome_hash": model.checked_genome().genome_hash, "code_version": "c"}, "initial_state_run_id": "r",
           "issues": [{"issue": "2027-01-17T23", "forcing_hash": wi.forcing_hash(wx), "P": []}]}
    src.write_text(json.dumps(fcs))
    monkeypatch.setattr(wi, "_season_inputs", lambda *a: ({}, {}, None, pd.DataFrame(index=TIMES), wx, TIMES[0], []))
    monkeypatch.setattr(wi, "issue_forcing", lambda *a: (wx, TIMES))
    assert wi.build_what_if(2026, tmp_path, config=cfg)["kept"] == []
    f = d / "2026-2027_main_whatif.json"
    first = f.read_bytes()

    monkeypatch.setattr(wi, "issue_forcing", lambda *a: (_wx(ta=-10.01), TIMES))  # a later build: the fill has moved
    res = wi.build_what_if(2026, tmp_path, config=cfg)
    assert res["plots"] == ["goats_eye"] and res["kept"] == ["goats_eye"] and res["warnings"] == []
    assert f.read_bytes() == first  # untouched, not rewritten

    monkeypatch.setattr(wi, "issue_forcing", lambda *a: None)  # the forecast's weather is gone altogether: still kept
    assert wi.build_what_if(2026, tmp_path, config=cfg)["kept"] == ["goats_eye"] and f.read_bytes() == first

    # not kept: a file of another what-if version, of another build of the model, or of an older forecast
    monkeypatch.setattr(wi, "issue_forcing", lambda *a: (_wx(ta=-10.01), TIMES))
    for change in ({"version": "what-if-0"}, {"model": {**fcs["model"], "code_version": "d"}}, {"issue": "2027-01-16T23"},
                   {"forecast": {"forcing_hash": "other"}}, {"runs": []}):
        f.write_text(json.dumps({**json.loads(first), **change}))
        res = wi.build_what_if(2026, tmp_path, config=cfg)
        assert not f.exists() and res["plots"] == [] and res["kept"] == [], change
        assert "could not be reproduced" in res["warnings"][0]["message"]
    f.write_bytes(first)
    fcs["issues"].append({"issue": "2027-01-18T23", "forcing_hash": "a newer forecast", "P": []})
    src.write_text(json.dumps(fcs))
    assert wi.build_what_if(2026, tmp_path, config=cfg)["plots"] == [] and not f.exists()


def test_the_index_and_the_deploy_carry_the_file(tmp_path):
    from snowagent.ops.deploy import DATA_KEYS

    assert "main_whatif" in DATA_KEYS
    src = (ROOT / "src/snowagent/ops/deploy.py").read_text()
    assert '"what-if.js"' in src and '"research-data/what_if.json"' in src
    checks = json.loads((ROOT / "web/research-data/what_if.json").read_text())
    assert checks["trust"] and all(t["for"] == ["storm"] for t in checks["trust"])
    assert all({"part", "verdict", "why", "for"} <= set(t) for t in checks["trust"])


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_page_says_what_changed():
    script = """
      const W = require(process.argv[1]);
      const P = (hs, L, swe) => ({t: "2027-01-02T00", hs, swe, L});
      const base = P(100, [[100, 60, "RG", 2, 200, -5, 0, 0], [60, 0, "FC", 2, 250, -3, 0, 2]], 230);
      const storm = P(125, [[125, 98, "PP", 1, 100, -5, 0, 0], [98, 58, "RG", 2, 205, -5, 0, 0], [58, 0, "FC", 2, 255, -3, 0, 2]], 257);
      const warm = P(98, [[98, 90, "MF", 1, 300, 0, 2, 0], [90, 60, "RG", 2, 200, -2, 0, 0], [60, 0, "FC", 2, 250, -2, 0, 2]], 230);
      const f = {issue: "2027-01-01T00", initial_state_run_id: "r", forecast: {P: [base]}, runs: [{id: "storm", P: [storm]}]};
      console.log(JSON.stringify({s: W.say(base, storm), w: W.say(base, warm), same: W.say(base, base),
        pair: !!W.pair(f, "storm", 24), none: W.pair(f, "storm", 48), use: W.usable(f, {run_id: "r"}), old: W.usable(f, {run_id: "x"})}));
    """
    r = json.loads(subprocess.run(["node", "-e", script, str(ROOT / "web/what-if.js")], check=True, capture_output=True,
                                  text=True).stdout)
    assert r["s"][0] == "Snow depth: 125 cm, 25 cm more than in the forecast (100 cm)."
    assert "New and settling snow on top: 27 cm, against 0 cm." in r["s"]
    assert "Weight of the snowpack: 27 mm of water more." in r["s"]
    assert r["s"][-1] == "Weak layers drawn: 1 in both; the highest is 67 cm down, against 40 cm."
    assert "Wet snow: 8 cm, against 0 cm." in r["w"] and not any("Wet" in x for x in r["same"])
    assert r["pair"] and r["none"] is None and r["use"] and not r["old"]
