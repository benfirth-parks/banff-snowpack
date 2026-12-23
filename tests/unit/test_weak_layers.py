"""Weak layer tracker (ADR-194): layers followed by mass height, named by burial date, statuses and hints."""

import json
from pathlib import Path

from snowagent.web.weak_layers import parse_rows, season_tracker, summary_text, track_season, weak_units

ROOT = Path(__file__).resolve().parents[2]


def _row(top, bot, grain, hard=2.0, rho=200.0, lwc=0.0, flags=0):
    return [top, bot, grain, hard, rho, -5.0, lwc, flags]


def _season():
    """Ten days: a facet layer forms at the surface on day 2 (Jan 3), is buried by 30 cm of snow on days 3-4, and
    settles; 20 cm of old snow below it."""
    days = []
    for d in range(10):
        t = f"2026-01-{d + 1:02d}T18"
        base = [_row(20.0, 0.0, "RG", 3.0, 300.0)]
        if d < 2:
            L = base
        elif d == 2:
            L = [_row(22.0, 20.0, "FC", 1.0, 180.0, flags=2)] + base
        else:
            new = 30.0 if d >= 4 else 15.0
            new -= 0.5 * max(0, d - 4)  # settling
            L = [_row(22.0 + new, 22.0, "PP" if d < 6 else "RG", 2.0, 100.0 * 30.0 / new if d >= 4 else 100.0)] + \
                [_row(22.0, 20.0, "FC", 1.0, 180.0, flags=2)] + base
        days.append({"t": t, "hs": L[0][0], "L": L})
    days.append({"t": "2026-01-10T12", "hs": 0.0, "L": []})  # other hours are ignored
    return days


def test_mass_heights_from_the_ground():
    rows = parse_rows([_row(30.0, 20.0, "PP", rho=100.0), _row(20.0, 0.0, "RG", rho=300.0)])
    assert rows[1].m_bot == 0.0 and abs(rows[1].m_top - 60.0) < 1e-9
    assert abs(rows[0].m_top - 70.0) < 1e-9


def test_crust_between_facets_joins_one_weak_layer():
    rows = parse_rows([_row(50, 30, "DF"), _row(30, 25, "FC", flags=2), _row(25, 24, "MFcr", 4.0, 400, flags=1),
                       _row(24, 20, "FCxr", flags=2), _row(20, 0, "RG")])
    assert weak_units(rows) == [[1, 2, 3]]


def test_layer_is_followed_named_and_loaded():
    tr = track_season(_season())
    assert len(tr["days"]) == 10
    [t] = tr["tracks"]
    assert t["name"] == "Jan 3 facets" and t["buried"] == "2026-01-03"
    assert [x["status"] for x in tr["days"][2]["layers"]] == ["at surface"]
    d6 = tr["days"][6]["layers"][0]
    assert d6["status"] == "loading" and d6["load3_mm"] >= 10.0
    assert tr["days"][9]["layers"][0]["status"] == "recently buried"
    assert tr["days"][9]["layers"][0]["depth"] < tr["days"][5]["layers"][0]["depth"]  # settled, same layer


def test_hints_and_summary_text():
    tr = track_season(_season())
    types = {h["type"] for h in tr["days"][5]["hints"]}
    assert "storm slab" in types  # 30 mm water in 3 days
    assert not types & {"persistent slab", "deep persistent slab"}  # dropped: no skill on held-out winters
    text = summary_text(tr, 9, "Test plot")
    assert text.startswith("Test plot, 2026-01-10: ") and "Jan 3 facets" in text


def test_snapshot_files_match_the_page():
    out = ROOT / "web" / "research-data" / "weak_layers"
    idx = json.loads((out / "index.json").read_text())
    assert idx["files"] and "Not an avalanche forecast" in idx["label"]
    for files in idx["files"].values():
        for name in files.values():
            tr = json.loads((out / name).read_text())
            assert tr["run_id"] and tr["days"] and {"dates", "tracks", "label"} <= set(tr)


def test_season_tracker_carries_traceability():
    f = {"site": "x", "season": "2025-2026", "generated_utc": "2026-01-11T00:00:00+00:00",
         "main": {"name": "M", "run_id": "r", "forcing_hash": "h", "engine": {"version": "v"},
                  "restarts": {"pits": []}, "nowcast": _season()}}
    tr = season_tracker(f)
    assert (tr["run_id"], tr["forcing_hash"], tr["engine"], tr["model"]) == ("r", "h", "v", "M")


def test_crusts_are_followed_and_named_on_their_own():
    days = []
    for d in range(8):
        base = [_row(20.0, 0.0, "RG", 3.0, 300.0)]
        crust = [_row(21.0, 20.0, "MFcr", 4.5, 450.0, flags=1)]
        L = base if d < 2 else crust + base if d < 4 else [_row(41.0, 21.0, "DF", 2.0, 120.0)] + crust + base
        days.append({"t": f"2026-02-{d + 1:02d}T18", "hs": L[0][0], "L": L})
    tr = track_season(days)
    [t] = tr["tracks"]
    assert t["kind"] == "CR" and t["name"] == "Feb 4 crust" and not t["weak"]
    assert track_season(days, crusts=False)["tracks"] == []


def test_build_files_from_site_data(tmp_path):
    """ADR-232: the daily update rebuilds the tracker from the site's own files (live season included)."""
    from snowagent.web.weak_layers import build_files

    data = tmp_path / "data"
    (data / "p").mkdir(parents=True)
    main = {"site": "p", "season": "2026-2027", "generated_utc": "2026-01-11T00:00:00+00:00",
            "main": {"name": "M", "run_id": "r", "forcing_hash": "h", "engine": {"version": "v"},
                     "restarts": {"pits": []}, "nowcast": _season()}}
    (data / "p" / "2026-2027_main.json").write_text(json.dumps(main))
    sites = {"sites": [{"id": "p", "name": "Plot", "seasons": [
        {"season": "2025-2026", "mode": "station", "main": "data/p/2025-2026_main.json"},
        {"season": "2026-2027", "mode": "live", "main": "data/p/2026-2027_main.json"}]}]}
    (data / "sites.json").write_text(json.dumps(sites))
    out = tmp_path / "research-data" / "weak_layers"
    idx = build_files(data, out)
    assert idx["live"] == "2026-2027" and idx["files"] == {"p": {"2026-2027": "p_2026-2027.json"}}
    assert any(b.startswith("missing") for b in idx["built"])
    written = json.loads((out / "index.json").read_text())
    assert "built" not in written and json.loads((out / "p_2026-2027.json").read_text())["run_id"] == "r"


def _season_with_pit():
    """The same ten days, but on day 7 (Jan 7) the model restarts from a pit whose old snow holds 60 mm more water."""
    days = _season()
    for d in days[6:10]:
        d["L"][-1] = _row(20.0, 0.0, "RG", 3.0, 600.0)
    return days


def test_pit_restart_keeps_the_layer_and_its_date():
    pit = [{"t": "2026-01-07T17", "id": "p1"}]
    [t] = track_season(_season_with_pit(), restarts=pit)["tracks"]
    assert t["buried"] == "2026-01-03" and t["name"] == "Jan 3 facets"
    assert [d for d, *_ in t["depth"]] == list(range(2, 10))  # one layer, before and after


def test_pit_restart_water_is_not_new_snow():
    days = _season_with_pit()
    pit = [{"t": "2026-01-07T17", "id": "p1"}]
    raw, tr = track_season(days), track_season(days, restarts=pit)
    assert raw["days"][8]["swe3_mm"] >= 55.0  # the pit's extra water read as a storm
    assert "storm slab" in {h["type"] for h in raw["days"][8]["hints"]}
    d8 = tr["days"][8]
    assert abs(d8["swe3_mm"]) < 5.0 and "storm slab" not in {h["type"] for h in d8["hints"]}
    assert d8["layers"][0]["status"] != "loading"


def test_snow_after_a_pit_restart_still_counts():
    days = _season_with_pit()
    for d in days[8:10]:  # 20 cm of new snow (20 mm) the day after next
        d["L"] = [_row(d["hs"] + 20.0, d["hs"], "PP", 1.0, 100.0), *d["L"]]
        d["hs"] += 20.0
    d8 = track_season(days, restarts=[{"t": "2026-01-07T17", "id": "p1"}])["days"][8]
    assert 17.0 <= d8["swe3_mm"] <= 24.0 and d8["layers"][0]["status"] == "loading"


def test_seasons_without_a_pit_are_unchanged():
    assert track_season(_season(), restarts=[]) == track_season(_season())
