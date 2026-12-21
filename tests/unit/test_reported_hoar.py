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
    rep = reported_layers(_season(), [Sighting("2026-01-10T19:00Z", "min", "Deep", "buried", 25.0)])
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
