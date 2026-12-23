"""Weekly check of the Parks pits dug away from the study plots (scripts/other_pits_check.py)."""

import importlib.util
import json
from pathlib import Path

import pandas as pd

spec = importlib.util.spec_from_file_location(
    "other_pits_check", Path(__file__).resolve().parents[2] / "scripts/other_pits_check.py")
opc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(opc)

TABLE = {json.dumps([b, 12]): ({"facets": 50.0, "new": 1.0} if b < 8 else {"new": 50.0}) for b in range(10)}


def _pit(folder: str = "Test profiles", lat: float = 51.0) -> dict:
    return {"record_id": "p1", "source_file": f"profiles/2026-2027/{folder}/x.pdf",
            "height_reference": "height_above_ground",
            "header": {"date_local": "2026-12-20", "time_local": "13:00", "lat": lat, "lon": -116.0,
                       "elevation_m": 2200, "slope_deg": 0, "hs_cm": 100},
            "layers": [{"top_cm": 100, "bottom_cm": 80, "grain_form": "DF"},
                       {"top_cm": 80, "bottom_cm": 0, "grain_form": "FC"}]}


def _map(grain: str) -> dict:
    lay = {"cm": [50.0, 50.0], "g": [["FC", 1], [grain, 1]], "p": [None, None]}
    return {"run": {"run_id": "r"}, "spots": {"s": {
        "name": "S", "kind": "station", "lat": 51.0, "lon": -116.0, "elev_m": 2200, "aspect": None,
        "nowcast": {"hs_cm_day": 90.0, "layers": lay}}}}


def test_study_plot_pits_are_left_out():
    assert opc.is_other_pit(_pit())
    assert not opc.is_other_pit(_pit("Study Plot profiles/Bow Summit"))


def test_only_a_map_from_before_the_pit_is_used():
    # the pit is dug at 20:00 UTC on 20 December; the next morning's map is nearer than nothing but came later
    maps = {"2026-12-20": ("2026-12-20T13", _map("DF")), "2026-12-21": ("2026-12-21T13", _map("MF"))}
    t = pd.Timestamp("2026-12-20T20:00Z")
    assert opc.issued_before(maps, t)[0] == "2026-12-20T13"
    assert opc.issued_before({"2026-12-21": maps["2026-12-21"]}, t) is None
    assert opc.issued_before(maps, pd.Timestamp("2026-12-24T20:00Z")) is None


def test_map_and_guess_are_scored_on_the_same_pit():
    r = opc.check(_pit(), {"2026-12-20": ("2026-12-20T13", _map("DF"))}, TABLE)
    assert r["compare"]["layer_type_match"] == 0.7
    assert r["learned_guess_match"] == 1.0
    assert r["compare"]["depth_diff_cm"] == -10.0
    assert "not_compared" in opc.check(_pit(lat=53.0), {"2026-12-20": ("2026-12-20T13", _map("DF"))}, TABLE)


def test_a_snapshot_scores_like_the_full_record():
    full = _map("DF")
    now = full["spots"]["s"]["nowcast"]
    snap = {"run_id": "r", "spots": {"s": {"layers": opc.unpack(now["layers"]), "hs_cm_day": 90.0}}}
    rec = opc.from_snapshot(snap, full["spots"])
    a, b = (opc.check(_pit(), {"2026-12-20": ("2026-12-20T13", r)}, TABLE) for r in (full, rec))
    assert a["compare"] == b["compare"]


def test_a_corrected_transcription_does_not_replace_the_first_result():
    r = opc.check(_pit(), {"2026-12-20": ("2026-12-20T13", _map("DF"))}, TABLE)
    better = json.loads(json.dumps(r))
    better["compare"]["layer_type_match"] = 1.0
    text = opc.report([r, better], "2026-2027")
    assert "| Map as published | 70% |" in text and "map 100%" in text and "1 of 1 pits" in text
