"""ADR-580: weather copies of the main model, their disagreement per layer, the fit and the page."""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from snowagent.lab.agents import column as cm
from snowagent.ops import main_model as mm
from snowagent.ops.deploy import DATA_KEYS, STATIC_FILES
from snowagent.web import weather_copies as wc

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")


def _wx(hours: int = 240) -> cm.Forcing:
    t = np.arange(hours, dtype=float)
    n = len(t)
    return cm.Forcing(
        t=t,
        ta=np.full(n, -6.0),
        rh=np.full(n, 0.8),
        vw=np.full(n, 2.0),
        sw=np.full(n, 50.0),
        lw=np.full(n, 230.0),
        psum=np.full(n, 0.4),
        measured=np.ones(n, dtype=bool),
        hs=np.full(n, 0.5),
        dw=np.zeros(n),
    )


def row(top, bot, grain):
    return [top, bot, grain, 2, 250, -4, 0, 0]


def test_a_copy_is_repeatable_differs_from_the_weather_and_leaves_the_sensor_alone():
    wx = _wx()
    a, b, other = (
        wc.perturbed(wx, 3, "goats_eye|2026"),
        wc.perturbed(wx, 3, "goats_eye|2026"),
        wc.perturbed(wx, 4, "goats_eye|2026"),
    )
    assert wc.perturbed(wx, 0, "x") is wx
    assert np.array_equal(a.ta, b.ta) and np.array_equal(a.psum, b.psum)
    assert not np.allclose(a.ta, wx.ta) and not np.allclose(a.ta, other.ta)
    assert (
        np.array_equal(a.hs, wx.hs)
        and (a.psum >= 0).all()
        and (a.vw > 0).all()
        and (a.sw >= 0).all()
    )
    assert np.array_equal(a.measured, wx.measured)
    # warmer air comes with more incoming longwave
    assert np.sign(a.lw - wx.lw).tolist() == np.sign(a.ta - wx.ta).tolist()


def test_tomorrows_run_repeats_todays_drift():
    short, long = wc.perturbed(_wx(120), 2, "bow_summit|2026"), wc.perturbed(
        _wx(144), 2, "bow_summit|2026"
    )
    assert np.allclose(short.ta, long.ta[:120]) and np.allclose(
        short.psum, long.psum[:120]
    )


def test_the_drifts_are_about_the_stated_size():
    wx = _wx(24 * 200)
    d = np.concatenate([wc.perturbed(wx, k, "p|1").ta - wx.ta for k in range(1, 11)])
    f = np.concatenate(
        [np.log(wc.perturbed(wx, k, "p|1").psum / wx.psum) for k in range(1, 11)]
    )
    assert (
        abs(d.std() - wc.SD_T) < 0.3
        and abs(d.mean()) < 0.4
        and abs(f.std() - wc.SD_P) < 0.1
    )


def test_disagreement_is_the_share_of_copies_with_another_grain_group_at_the_same_relative_height():
    shown = [row(100, 60, "RG"), row(60, 20, "FCxr"), row(20, 0, "DH")]
    same = [
        row(200, 120, "RG"),
        row(120, 40, "FC"),
        row(40, 0, "FC"),
    ]  # twice as deep, same picture: DH = facets group
    crust = [row(100, 60, "RG"), row(60, 20, "MFcr"), row(20, 0, "DH")]
    assert wc.layer_disagreement(shown, [same, same]) == [0.0, 0.0, 0.0]
    assert wc.layer_disagreement(shown, [same, crust]) == [0.0, 0.5, 0.0]
    half = [
        row(100, 60, "RG"),
        row(60, 40, "RG"),
        row(40, 0, "FC"),
    ]  # the top half of the middle layer differs
    assert wc.layer_disagreement(shown, [half]) == [0.0, 0.5, 0.0]
    assert wc.layer_disagreement(shown, [[]]) == [
        1.0,
        1.0,
        1.0,
    ]  # a copy with no snow differs everywhere
    assert wc.layer_disagreement([row(100, 0, "??")], [same]) == [None]
    assert (
        wc.layer_disagreement(shown, []) == [None, None, None]
        and wc.layer_disagreement([], [same]) == []
    )


def test_the_season_spread_rates_the_shown_profiles_and_never_changes_them():
    times = pd.date_range("2027-01-01", periods=240, freq="h", tz="UTC")
    wx = _wx()
    wx.hs = None
    model = mm.load_main(ROOT / "config" / "site_main_model.json")
    g, new_ext, _v = mm.model_parts(model.checked_genome())
    nowcast, _hs, _used = mm.step_season(
        wx, times, [], g, new_ext, "GOAT", lambda ts: ts.hour % 6 == 0
    )
    before = json.dumps(nowcast)
    sp = mm.weather_spread(
        wx, times, [], g, new_ext, "GOAT", nowcast, "goats_eye|2026", copies=3
    )
    assert json.dumps(nowcast) == before
    by_t = {p["t"]: p for p in nowcast}
    assert (
        sp["t"] == sorted({t for t in by_t if t.endswith("T18")} | {nowcast[-1]["t"]})
        and sp["copies"] == 3
    )
    for t, d in zip(sp["t"], sp["d"], strict=True):
        assert len(d) == len(by_t[t]["L"]) and all(
            x is None or 0.0 <= x <= 1.0 for x in d
        )
    again = mm.weather_spread(
        wx, times, [], g, new_ext, "GOAT", nowcast, "goats_eye|2026", copies=3
    )
    assert again["d"] == sp["d"]


def _table():
    from snowagent.web import layer_confidence as lc

    cells = {
        f"{g}|{m}|{b}|{p}": {
            "n": 100,
            "p": [0.7 if x == g else 0.075 for x in lc.GROUP_ORDER],
        }
        for g in lc.GROUP_ORDER
        for m in lc.MODES
        for b in lc.BANDS
        for p in lc.SEASON_PARTS
    }
    return {"order": list(lc.GROUP_ORDER), "grain": cells}


def test_the_fit_lowers_the_share_where_copies_disagree_and_the_page_does_the_same_sum():
    rng = np.random.default_rng(5)
    rows = []
    for i in range(1200):
        dis = float(rng.choice([0.0, 0.1, 0.4, 0.8]))
        n = 20
        rows.append(
            {
                "area": "banff",
                "mode": "hide" if i % 2 else "pits",
                "case_id": f"c{i // 4}",
                "season": f"{2000 + i % 6}-{2001 + i % 6}",
                "month": 1,
                "group": "facet",
                "rel": 0.5,
                "dis": dis,
                "n": n,
                "s": int(rng.binomial(n, 0.85 - 0.5 * dis)),
            }
        )
    f = wc.fit(pd.DataFrame(rows), _table())
    assert set(f["coef"]) == {"pits", "hide"} and all(
        c[2] < -1.0 for c in f["coef"].values()
    )
    h = f["held_out"]["banff-hide"]
    assert (
        h["brier_with_copies"] < h["brier_table"]
        and h["right_when_agree"] > h["right_when_disagree"] + 0.2
    )
    coef = f["coef"]["hide"]
    assert wc.adjust(0.7, 0.0, coef) > wc.adjust(0.7, 0.8, coef)
    if NODE is None:
        pytest.skip("node not installed")
    code = (
        f"const W = require({json.dumps(str(ROOT / 'web' / 'weather-copies.js'))});"
        f"console.log(JSON.stringify([W.adjust(0.7, 0.8, {json.dumps(coef)}), W.adjust(0.999, 0, {json.dumps(coef)})]));"
    )
    js = json.loads(
        subprocess.run(
            [NODE, "-e", code], capture_output=True, text=True, check=True
        ).stdout
    )
    assert js == pytest.approx([wc.adjust(0.7, 0.8, coef), wc.adjust(0.999, 0.0, coef)])


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_the_page_uses_a_spread_file_only_for_its_own_run_and_keeps_shares_summing_to_one():
    spread = {
        "run_id": "main-a",
        "copies": 10,
        "t": ["2026-12-20T18"],
        "d": [[0.0, 0.6, None]],
    }
    conf = [
        {
            "group": "facets",
            "own": 0.8,
            "dist": [{"k": "facets", "p": 0.8}, {"k": "rounds", "p": 0.2}],
        },
        {
            "group": "facets",
            "own": 0.8,
            "dist": [{"k": "facets", "p": 0.8}, {"k": "rounds", "p": 0.2}],
        },
        None,
    ]
    fit = {"copies": 10, "coef": {"hide": [0.5, 0.8, -2.0], "pits": [0.5, 0.7, -2.4]}}
    code = (
        f"const W = require({json.dumps(str(ROOT / 'web' / 'weather-copies.js'))});"
        f"const s = {json.dumps(spread)}, c = {json.dumps(conf)}, f = {json.dumps(fit)};"
        "const d = W.at(s, 'main-a', '2026-12-20T18', 3);"
        "console.log(JSON.stringify({other: W.at(s, 'main-b', '2026-12-20T18', 3), miss: W.at(s, 'main-a', '2026-12-21T18', 3),"
        " rows: W.at(s, 'main-a', '2026-12-20T18', 4), out: W.apply(c, d, f, false), none: W.apply(c, d, null, false)}));"
    )
    r = json.loads(
        subprocess.run(
            [NODE, "-e", code], capture_output=True, text=True, check=True
        ).stdout
    )
    assert (
        r["other"] is None
        and r["miss"] is None
        and r["rows"] is None
        and r["none"] == conf
    )
    agree, differ, empty = r["out"]
    assert (
        empty is None
        and agree["copies"] == {"differ": 0, "n": 10}
        and differ["copies"] == {"differ": 6, "n": 10}
    )
    assert differ["own"] < agree["own"] and differ["tableOwn"] == 0.8
    for c in (agree, differ):
        assert sum(x["p"] for x in c["dist"]) == pytest.approx(1.0)
        assert c["dist"] == sorted(c["dist"], key=lambda x: -x["p"])


def test_the_daily_build_writes_the_spread_beside_the_run_and_the_index_lists_it(
    tmp_path, monkeypatch
):
    from snowagent.web import build

    cfg = tmp_path / "main.json"
    cfg.write_text((ROOT / "config" / "site_main_model.json").read_text())
    asked = {}

    def fake(
        plot, y, model, now=None, spec=None, observed=None, forecasts=None, spread=False,
        ten_day=False,
    ):
        asked[(plot, y)] = spread
        run = {
            "id": "x",
            "name": model.name,
            "run_id": f"main-{plot}",
            "nowcast": [{"t": "2026-12-20T18"}],
        }
        return run | (
            {
                "_spread": {
                    "version": wc.VERSION,
                    "copies": 10,
                    "t": ["2026-12-20T18"],
                    "d": [[0.2]],
                }
            }
            if spread
            else {}
        )

    monkeypatch.setattr(mm, "run_main_season", fake)
    out = tmp_path / "data"
    mm.build_main(
        2026, out, pd.Timestamp("2026-12-21T13:00Z"), config=cfg, seasons=[2025, 2026]
    )
    assert (
        asked[("goats_eye", 2026)] is True and asked[("goats_eye", 2025)] is False
    )  # the live season only
    d = json.loads((out / "goats_eye" / "2026-2027_main_spread.json").read_text())
    assert (
        d["run_id"] == "main-goats_eye"
        and d["d"] == [[0.2]]
        and "not an avalanche forecast" in d["label"]
    )
    assert (
        "_spread"
        not in json.loads((out / "goats_eye" / "2026-2027_main.json").read_text())[
            "main"
        ]
    )
    assert not (out / "goats_eye" / "2025-2026_main_spread.json").exists()
    monkeypatch.chdir(ROOT)
    (out / "goats_eye" / "2026-2027.json").write_text(
        json.dumps({"season": "2026-2027", "mode": "live", "pits": []})
    )
    idx = build.write_index(out, pd.Timestamp("2026-12-21T13:00Z"))
    goat = next(s for s in idx["sites"] if s["id"] == "goats_eye")
    assert [s["season"] for s in goat["seasons"]] == ["2026-2027"]
    assert (
        goat["seasons"][0]["main_spread"] == "data/goats_eye/2026-2027_main_spread.json"
    )


def test_the_fit_file_the_page_and_the_deploy_agree():
    fit = json.loads(
        (ROOT / "web" / "research-data" / "weather_copies.json").read_text()
    )
    assert (
        fit["version"] == wc.VERSION
        and fit["copies"] == wc.N_COPIES
        and set(fit["coef"]) == {"pits", "hide"}
    )
    assert not {"2023-2024", "2024-2025", "2025-2026", "2026-2027"} & set(
        fit["seasons"]
    )
    for r in fit["held_out"].values():
        assert (
            r["brier_with_copies"] < r["brier_table"]
            and r["right_when_agree"] > r["right_when_disagree"]
        )
    page = (ROOT / "web" / "profiles.html").read_text()
    assert page.index("weather-copies.js") < page.index('"app.js"')
    assert {"weather-copies.js", "research-data/weather_copies.json"} <= set(
        STATIC_FILES
    ) and "main_spread" in DATA_KEYS
