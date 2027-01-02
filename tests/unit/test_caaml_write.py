"""CAAML v6 writer (ADR-1020): a record written and read back is the same pit; what CAAML cannot hold is a comment."""

from __future__ import annotations

import copy
import csv
import json
from pathlib import Path

import pytest

from snowagent.obs.caaml import parse_caaml_v6, xml_kind
from snowagent.obs.caaml_write import (
    _precip_code,
    aspect,
    ct_score,
    ect_score,
    export,
    read_back_problems,
    to_caaml,
)

TZ = "Etc/GMT+7"


def layer(top, bottom, grain, hard, **kw):
    return {"top_cm": top, "bottom_cm": bottom, "grain_form": grain, "grain_form_2": None, "grain_size_mm": None,
            "hardness": hard, "hardness_bottom": None, "moisture": None, "density_kg_m3": None, "date_tag": None,
            "uncertain_fields": []} | kw


def a_test(kind, raw, result=None, score=None, h=None, fc=None):
    return {"type": kind, "raw": raw, "result": result, "score": score, "height_cm": h, "fracture_character": fc,
            "shear_quality": None, "layer_date_tag": None, "comment": None}


REC = {
    "profile_id": "2026-01-09_simpson_abc123", "source_sha256": "abc123" + "0" * 58, "site_key": "simpson",
    "category": "study_plot", "obs_time_utc": "2026-01-09T18:30:00+00:00", "hs_cm": 100.0, "profile_depth_cm": None,
    "height_reference": "height_above_ground", "lat": 51.0, "lon": -115.9, "elevation_m": 2060.4, "aspect": "flat",
    "slope_deg": 0, "site_name_as_written": "Simpson", "location_qc": [], "flags": [], "duplicate_of": None,
    "provenance": {"confidence": "high"}, "comments": "Windy. Observer: Jane Doe. Good pit & <dry>",
    "layers": [layer(100, 70.5, "PP", "F", grain_size_mm=[1, 2], moisture="D", density_kg_m3=90),
               layer(70.5, 70, "SH", "F-", grain_size_mm=[5], date_tag="Jan 3"),
               layer(70, 0, "FC", "4F+", grain_form_2="DH", hardness_bottom="1F")],
    "temperatures": [{"height_cm": 100, "t_c": -12.5}, {"height_cm": 0, "t_c": 0.4}],
    "tests": [a_test("CT", "CT12 SP", "CT12", 12, 70, "SP"), a_test("CT", "CTH 25", "CTH25", 25, 20),
              a_test("CT", "CT13 SP", "CT13", 13, 70, "SP"), a_test("CT", "CTN", "CTN"),
              a_test("ECT", "ECTP14", "ECTP14", 14, 70), a_test("PST", "PST 30/100 End", "PST30/100 (End)", 30, 70),
              a_test("DT", "DT22 SC @20", "DT22", 22, 20, "SC"), a_test("CT", "CT9 no arrow", "CT9", 9)],
}


def written(tmp_path, rec, reading=None):
    f = tmp_path / "x.caaml"
    f.write_bytes(to_caaml(rec, TZ, reading))
    return f, parse_caaml_v6(f, TZ)


def test_written_and_read_back(tmp_path):
    f, r = written(tmp_path, REC)
    assert xml_kind(f.read_bytes()) == "caaml_v6" and read_back_problems(f, REC, TZ) == []
    assert (r["lat"], r["lon"], r["elevation_m"], r["aspect"], r["slope_deg"]) == (51.0, -115.9, 2060, "n/a", 0)
    pp, sh, fc = r["layers"]
    assert (pp["top_cm"], pp["bottom_cm"], pp["density_kg_m3"], pp["moisture"]) == (100, 70.5, 90, "D")
    assert (sh["date_tag"], sh["grain_size_mm"]) == ("Jan 3", [5])
    assert fc["hardness"] == "4F+" and "1F at the bottom" in fc["comment"]
    assert r["temperatures"] == [{"height_cm": 100, "t_c": -12.5}]
    assert [(t["result"], t["height_cm"]) for t in r["tests"]] == [
        ("CT12", 70), ("CT25", 20), ("CT13", 70), ("ECTP14", 70), ("PST30/100 End", 70), ("CTN", None)]
    text = f.read_text()
    assert "DT22 SC @20" in text and "CT9 no arrow" in text and "0.4 C at 100 cm below" in text  # kept as comments
    assert "Jane" not in text and "Good pit" in text and REC["profile_id"] in r["comments"]


def test_same_test_at_two_depths_shares_an_element(tmp_path):
    """niViz draws only the first element of a kind."""
    f, _ = written(tmp_path, REC)
    text = f.read_text()
    assert text.count("<caaml:ComprTest>") == 3  # 12 and 25 taps; 13 taps at the first depth again; no failure
    assert text.index("noFailure") > text.rindex("testScore")


def test_unknown_values_are_left_out_not_made_up(tmp_path):
    rec = copy.deepcopy(REC) | {"hs_cm": None, "flags": ["time_unknown_date_only"], "aspect": None, "slope_deg": None,
                                "obs_time_utc": "2026-01-09T07:00:00+00:00", "lat": None}
    rec["layers"][1]["grain_form"] = None
    f, r = written(tmp_path, rec)
    text = f.read_text()
    assert "<caaml:timePosition>2026-01-09</caaml:timePosition>" in text and "Time of day not recorded" in text
    assert "caaml:hS" not in text and "Snow depth not recorded" in text and "validAspect" not in text
    assert "gml:Point" not in text and r["layers"][1]["grain_form"] is None
    assert "time_unknown_date_only" in r["flags"] and read_back_problems(f, rec, TZ) == []


def test_depth_only_record(tmp_path):
    rec = copy.deepcopy(REC) | {"hs_cm": None, "height_reference": "depth_from_surface", "temperatures": [],
                                "layers": [layer(0, 30, "DF", "F"), layer(30, 80, "FC", "4F")],
                                "tests": [a_test("CT", "CT5", "CT5", 5, 30)]}
    f, r = written(tmp_path, rec)
    assert read_back_problems(f, rec, TZ) == [] and "<caaml:depthTop uom=\"cm\">30</caaml:depthTop>" in f.read_text()
    assert r["tests"][0]["height_cm"] == 50  # the reader counts heights from the pit bottom: 80 - 30


def test_weather_and_comments_from_the_chart_reading(tmp_path):
    reading = {"header": {"sky": "Broken Clouds", "precipitation": "NO", "wind": "SW Moderate", "air_temp_c": -7,
                          "foot_pen_cm": 25, "notes": "Obs: Jane Doe"},
               "layers": [{"comment": "stellars"}, {}, {}]}
    text = written(tmp_path, REC, reading)[0].read_text()
    for part in ("skyCond>BKN<", "precipTI>Nil<", 'airTempPres uom="degC">-7<', "position>SW<", "wind as written: SW",
                 'penetrationFoot uom="cm">25<', "stellars"):
        assert part in text
    assert "Doe" not in text and "windSpd" not in text


@pytest.mark.parametrize(("test", "want"), [
    (a_test("CT", "", "CT7", 7), "7"), (a_test("CT", "", "CTM10", 10), "10"), (a_test("CT", "", "CTV"), "CTV"),
    (a_test("CT", "Compression H  - Hard 6 DH"), "CTH"), (a_test("CT", "Compression H  - Hard 6 DH", None, 6), "CTH"),
    (a_test("CT", "Compression E  - Easy 0", None, 0), "CTE"), (a_test("CT", "", "CTNF"), "none"),
    (a_test("CT", "CT? blurred"), None)])
def test_ct_score(test, want):
    assert ct_score(test) == want


def test_ect_score_and_aspect():
    assert ect_score(a_test("ECT", "", "ECTN 21")) == "ECTN21" and ect_score(a_test("ECT", "", "ECTX")) == "none"
    assert ect_score(a_test("ECT", "", "ECTP", 16)) == "ECTP16" and ect_score(a_test("ECT", "", "ECTP")) is None
    assert [aspect(a) for a in ("South West", "135° SE", "SW (225°)", "ENE", "inapplicable", "??", None)] == [
        "SW", "135", "225", "68", "n/a", None, None]


def test_export_lists_what_it_cannot_convert_and_updates(tmp_path):
    dup = copy.deepcopy(REC) | {"profile_id": "dup", "duplicate_of": REC["profile_id"]}
    empty = copy.deepcopy(REC) | {"profile_id": "empty", "layers": []}
    out = tmp_path / "caaml"
    rep = export([REC, dup, empty], out, TZ, zip_path=tmp_path / "all.zip")
    assert (rep["pits"], rep["files"], rep["new"], rep["read_back_problems"]) == (2, 1, 1, {})
    assert rep["not_converted"] == {"empty": "no layers recorded"} and (tmp_path / "all.zip").is_file()
    assert (out / "2025-2026" / f"{REC['profile_id']}.caaml").is_file()
    (out / "mine.txt").write_text("kept")
    renamed = copy.deepcopy(REC) | {"profile_id": "2026-01-09_other_abc123"}
    rep = export([renamed], out, TZ)
    assert (rep["new"], rep["removed"]) == (1, 1) and (out / "mine.txt").is_file()
    assert export([renamed], out, TZ)["new"] == 0
    assert len(list(csv.DictReader(open(out / "manifest.csv")))) == 1


def test_the_file_says_how_a_date_was_settled(tmp_path):
    for flags, want in ((["date_order_resolved_by_filename:3/2/2001"], "writes the date as 3/2/2001"),
                        (["date_ambiguous:11/1/2001:a|b", "date_from_filename"], "Date doubtful: the file says 11/1/2001"),
                        (["time_from_file_date_from_filename"], "The date is from the file's name"),
                        (["file_date_2005-01-03_differs_from_filename_2005-01-04"], "To check: file date 2005-01-03")):
        assert want in written(tmp_path, REC | {"flags": flags})[0].read_text()


def test_precipitation_codes():
    light = ("Snow - 1 cm/hr", "Snow, Light 1 cm/hr", "S1", "S-1", "Snow <0.5cm/hr", "Snow Very Light")
    assert {_precip_code(x) for x in light} == {"-SN"}
    assert [_precip_code(x) for x in ("Snow 2cm/hr", "S2", "NO", "Nil Light", "Rain", "Mixed Rain and Snow", None)] == [
        "SN", "SN", "Nil", "Nil", "RA", "RASN", None]


def test_corrections_reach_the_file_and_not_the_record(tmp_path):
    fixes = tmp_path / "fixes.json"
    fix = {"hardness": [{"top_cm": 100, "bottom_cm": 70.5, "was": "F", "is": "4F"},
                        {"top_cm": 70, "bottom_cm": 0, "was": "K", "is": "P"}],  # no longer the misread value: left alone
           "tests_missed": [a_test("CT", "CT23 SP", "CT23", 23, 40, "SP"),
                            a_test("ECT", "ECTP14", "ECTP14", 14, 70)]}  # already in the record: not added twice
    copy_of = copy.deepcopy(REC) | {"profile_id": "copy", "source_sha256": "f" * 64}
    fixes.write_text(json.dumps({"pits": {REC["source_sha256"]: fix, "f" * 64: {"same_pit_as": REC["profile_id"]}}}))
    before = copy.deepcopy(REC)
    rep = export([REC, copy_of], tmp_path / "out", TZ, corrections=fixes)
    f = tmp_path / "out" / "2025-2026" / f"{REC['profile_id']}.caaml"
    assert REC == before and rep["read_back_problems"] == {} and "same pit as" in rep["not_converted"]["copy"]
    assert [ly["hardness"] for ly in parse_caaml_v6(f, TZ)["layers"]] == ["4F", "F-", "4F+"]
    text = f.read_text()
    assert "100-70.5 cm is 4F, first read as F" in text and "Test added from the sheet" in text
    got = [(t["result"], t["height_cm"]) for t in parse_caaml_v6(f, TZ)["tests"]]
    assert ("CT23", 40) in got and got.count(("ECTP14", 70)) == 1


def test_blank_grain_types_are_filled_in_the_file_only(tmp_path):
    rec = copy.deepcopy(REC)
    rec["layers"][0]["grain_form"] = None
    top, bottom = rec["layers"][0]["top_cm"], rec["layers"][0]["bottom_cm"]
    second = rec["layers"][1]
    fix = {"grain_form": [{"top_cm": top, "bottom_cm": bottom, "is": "DHla"},
                          {"top_cm": second["top_cm"], "bottom_cm": second["bottom_cm"], "is": "PPrm"}],  # not blank
           "grain_size_2": [{"top_cm": top, "bottom_cm": bottom, "mm": [2.0]}]}
    fixes = tmp_path / "fixes.json"
    fixes.write_text(json.dumps({"pits": {rec["source_sha256"]: fix}}))
    before = copy.deepcopy(rec)
    rep = export([rec], tmp_path / "out", TZ, corrections=fixes)
    f = tmp_path / "out" / "2025-2026" / f"{rec['profile_id']}.caaml"
    got = parse_caaml_v6(f, TZ)["layers"]
    assert rec == before and rep["read_back_problems"] == {}
    assert got[0]["grain_form"] == "DHla" and got[1]["grain_form"] == second["grain_form"] != "PPrm"
    text = f.read_text()
    assert "Grain type filled from the sheet's symbol" in text and "second grain size 2 mm" in text


def test_listed_grain_fills_point_at_a_blank_slot_in_the_record():
    """Every grain type in the corrections list names a layer of its record whose slot is still blank."""
    root = Path(__file__).resolve().parents[2] / "observations"
    pits = json.loads((root / "caaml_corrections.json").read_text())["pits"]
    seen = 0
    for sha, fix in pits.items():
        files = list((root / "transcriptions").glob(f"*/{fix.get('profile_id')}.json"))
        if not files or not fix.get("grain_form"):
            continue  # this winter's records are not on every branch
        rec = json.loads(files[0].read_text())
        assert rec["source_sha256"] == sha
        for g in fix["grain_form"]:
            key = "grain_form_2" if g.get("secondary") else "grain_form"
            hit = [ly for ly in rec["layers"] if (ly["top_cm"], ly["bottom_cm"]) == (g["top_cm"], g["bottom_cm"])]
            assert len(hit) == 1 and not hit[0].get(key), (fix["profile_id"], g)
            seen += 1
    assert seen >= 4
