"""ADR-276: surface hoar people reported, placed in the main model's snowpack beside the weak layer tracker."""

import json

import pandas as pd

from snowagent.obs.public import PublicObservation
from snowagent.web.reported_hoar import Sighting, min_sightings, pit_sightings, reported_layers
from tests.unit.test_weak_layers import _season


def _min(sid, t, text, km=3.0):
    return PublicObservation(source="min", source_id=sid, url=f"https://example.org/{sid}", obs_time_utc=t, lat=51.0,
                             lon=-115.7, title=f"Report {sid}", comments={"snowpack": text}, distance_km={"p": km},
                             raw_path="x", raw_sha256="0" * 64)


def test_surface_report_is_buried_and_named_by_its_burial_day():
    # the test season: day 2 (Jan 3) is the last day before 30 cm of snow
    rep = reported_layers(_season(), [Sighting("2026-01-03T19:00Z", "min", "Bowl", "surface")])
    [L] = rep["layers"]
    assert L["name"] == "Jan 3 surface hoar (reported)" and L["buried"] == "2026-01-03" and L["seen_on_surface"]
    d = dict((j, (dep, g)) for j, dep, g in L["depth"])
    assert d[2][0] < 2.0  # on the surface the day it was seen
    assert d[9][0] > 20.0 and d[9][1] == "FC"  # buried under the new snow, on the model's facets
    assert d[9][0] < d[5][0]  # the snow above settles


def test_pit_layer_placed_by_depth_joins_the_reported_layer_and_undated_reports_are_listed():
    s = [Sighting("2026-01-03T19:00Z", "min", "Bowl", "surface"),
         # a pit with 50 cm of snow draws the hoar 21 cm above the ground: the same share of the model's snow
         Sighting("2026-01-10T19:00Z", "pit", "Plot pit", "buried", 29.0, 21.0 / 50.0),
         Sighting("2026-01-09T19:00Z", "min", "Ridge", "buried")]
    rep = reported_layers(_season(), s)
    [L] = rep["layers"]
    assert [x["src"] for x in L["sightings"]] == ["min", "pit"]
    assert [m["title"] for m in rep["mentions"]] == ["Ridge"]


def test_hoar_still_on_the_surface_and_buried_only_layers():
    rep = reported_layers(_season(), [Sighting("2026-01-10T19:00Z", "min", "Late", "unknown")])
    assert rep["layers"][0]["buried"] is None and rep["layers"][0]["name"].startswith("surface hoar on the surface")
    # a pit's depth comes with its snow depth, so it is placed on its own, "about"
    rep = reported_layers(_season(), [Sighting("2026-01-10T19:00Z", "pit", "Plot pit", "buried", 25.0, 0.5)])
    assert rep["layers"][0]["name"].startswith("about Jan") and not rep["layers"][0]["seen_on_surface"]


def test_min_and_pit_sightings():
    reports = [_min("a", "2026-01-03T19:00Z", "Lots of surface hoar on the surface, 5 mm."),
               _min("b", "2026-01-03T19:00Z", "Lots of surface hoar on the surface.", km=40.0),  # too far
               _min("c", "2026-01-04T19:00Z", "Nice skiing, no problems.")]
    out = min_sightings(reports, "p", pd.Timestamp("2026-01-01", tz="UTC"), pd.Timestamp("2026-02-01", tz="UTC"))
    assert [(s.title, s.where, s.url) for s in out] == [("Report a", "surface", "https://example.org/a")]
    deep = _min("d", "2026-01-09T19:00Z", "Buried surface hoar down 30 cm, reactive.").model_copy(update={"hs_cm": 120.0})
    [d] = min_sightings([deep], "p", pd.Timestamp("2026-01-01", tz="UTC"), pd.Timestamp("2026-02-01", tz="UTC"))
    assert d.where == "buried" and d.depth_cm == 30.0 and abs(d.frac - 0.75) < 1e-9  # scaled by its own snow depth
    pit = {"obs_time_utc": "2026-01-10T19:00:00+00:00", "hs_cm": 50.0, "layers": [
        {"top_cm": 50.0, "bottom_cm": 49.0, "grain_form": "SH", "grain_size_mm": [4.0, 6.0]},
        {"top_cm": 49.0, "bottom_cm": 21.0, "grain_form": "RG"},
        {"top_cm": 21.0, "bottom_cm": 15.0, "grain_form": "FC", "date_tag": "Jan 3 surface hoar"},
        {"top_cm": 15.0, "bottom_cm": 0.0, "grain_form": "DH"}]}
    s = pit_sightings([pit])
    assert [(x.where, x.size_mm) for x in s] == [("surface", 6.0), ("buried", None)]
    assert s[1].depth_cm == 29.0 and abs(s[1].frac - 0.42) < 1e-9 and json.dumps(s[1].out())


def test_tracker_files_carry_reported_layers(tmp_path):
    from snowagent.web.weak_layers import build_files

    data = tmp_path / "data"
    (data / "p").mkdir(parents=True)
    main = {"site": "p", "season": "2025-2026", "generated_utc": "2026-01-11T00:00:00+00:00",
            "main": {"name": "M", "run_id": "r", "forcing_hash": "h", "engine": {"version": "v"},
                     "restarts": {"pits": []}, "nowcast": _season()}}
    (data / "p" / "2025-2026_main.json").write_text(json.dumps(main))
    (data / "sites.json").write_text(json.dumps({"sites": [{"id": "p", "name": "Plot", "seasons": [
        {"season": "2025-2026", "mode": "live", "main": "data/p/2025-2026_main.json"}]}]}))
    obs = tmp_path / "observed.jsonl"
    obs.write_text(json.dumps({"profile_id": "x", "site_key": "p", "obs_time_utc": "2026-01-03T19:00:00+00:00",
                               "height_reference": "height_above_ground", "hs_cm": 22.0,
                               "layers": [{"top_cm": 22.0, "bottom_cm": 21.5, "grain_form": "SH"},
                                          {"top_cm": 21.5, "bottom_cm": 0.0, "grain_form": "RG"}]}) + "\n")
    out = tmp_path / "wl"
    idx = build_files(data, out, min_dir=tmp_path / "no-min", observed=obs)
    assert "1 reported hoar layers" in idx["built"][0]
    tr = json.loads((out / "p_2025-2026.json").read_text())
    assert tr["reported"]["layers"][0]["name"] == "Jan 3 surface hoar (reported)"
    # neither input: no "reported" key, the page says so
    build_files(data, out, min_dir=None, observed=None)
    assert "reported" not in json.loads((out / "p_2025-2026.json").read_text())


def test_a_public_depth_joins_a_layer_seen_on_the_surface_or_is_listed():
    seen = Sighting("2026-01-03T19:00Z", "min", "Bowl", "surface")
    [d] = [z for j, z, _g in reported_layers(_season(), [seen])["layers"][0]["depth"] if j == 9]
    near = Sighting("2026-01-10T19:00Z", "min", "Near", "buried", d + 5.0)
    far = Sighting("2026-01-10T19:00Z", "min", "Far", "buried", d + 15.0)
    rep = reported_layers(_season(), [seen, near, far])
    assert [[x["title"] for x in L["sightings"]] for L in rep["layers"]] == [["Bowl", "Near"]]
    assert [m["title"] for m in rep["mentions"]] == ["Far"]
    # with nothing seen on the surface, a lone depth gets no line and no date
    rep = reported_layers(_season(), [far])
    assert rep["layers"] == [] and rep["mentions"][0]["depth"] == round(d + 15.0, 1)


def _column(day, *layers):
    rows, z = [], 0.0
    for dz, grain, rho in layers:  # from the ground up
        rows.insert(0, [round(z + dz, 1), round(z, 1), grain, 1.0, rho, -5.0, 0.0, 0])
        z += dz
    return {"t": f"2026-01-{day:02d}T18", "hs": z, "L": rows}


def test_a_layer_keeps_its_share_of_the_snow_depth_when_the_model_restarts_from_a_pit():
    old, new = (40.0, "FC", 300.0), (40.0, "PP", 100.0)
    # the pit has the same two layers, but its old snow is lighter: half the water, the same heights
    light = (40.0, "FC", 150.0)
    nowcast = [_column(1, old), _column(2, old), _column(3, old, new), _column(4, light, new), _column(5, light, new)]
    s = [Sighting("2026-01-02T19:00Z", "min", "Bowl", "surface")]
    pit = [{"t": "2026-01-03T20:00", "id": "p"}]
    [L] = reported_layers(nowcast, s, pit)["layers"]
    assert L["name"] == "Jan 2 surface hoar (reported)"
    assert [z for _j, z, _g in L["depth"]] == [0.0, 40.0, 40.0, 40.0]
    assert L["mass"] == [["2026-01-02T00", 120.0], ["2026-01-04T18", 60.0]]
    # followed by water alone it is lost: the lighter column holds less water than lay below the layer
    assert len(reported_layers(nowcast, s)["layers"][0]["depth"]) == 2
    # hoar a pit finds after the restart is dated by the surface before it, in the older column
    after = Sighting("2026-01-05T19:00Z", "pit", "Plot pit", "buried", 40.0, 0.5)
    [L] = reported_layers(nowcast, s + [after], pit)["layers"]
    assert [x["src"] for x in L["sightings"]] == ["min", "pit"]


def test_an_observers_date_names_the_layer():
    pit = {"obs_time_utc": "2026-01-10T19:00:00+00:00", "hs_cm": 50.0, "layers": [
        {"top_cm": 50.0, "bottom_cm": 21.0, "grain_form": "RG"},
        {"top_cm": 21.0, "bottom_cm": 20.0, "grain_form": "SH", "date_tag": "Jan 5 SH"},
        {"top_cm": 20.0, "bottom_cm": 0.0, "grain_form": "SH", "date_tag": "Early Jan surface hoar"}]}
    a, b = pit_sightings([pit])
    assert a.dated == "2026-01-05" and b.dated is None
    rep = reported_layers(_season(), [a])
    assert rep["layers"][0]["name"] == "Jan 5 surface hoar (reported)" and not rep["layers"][0]["about"]
    a.dated = "2025-06-01"  # not a day of this winter: dated by its depth
    assert reported_layers(_season(), [a])["layers"][0]["about"]
