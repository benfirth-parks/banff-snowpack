"""Reported surface hoar on the regional map (ADR-341): day surfaces in the live run, dating and grouping sightings."""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from snowagent.ops.region_live import day_surfaces
from snowagent.web import region_hoar as rh


class _Col(SimpleNamespace):
    def __len__(self) -> int:
        return len(self.dz)


def test_day_surfaces_from_element_ages():
    t = pd.Timestamp("2026-12-10 18:00", tz="UTC")
    d0 = pd.Timestamp("2026-12-01", tz="UTC")
    # bottom to top: 30 cm from 2 Dec (old), 10 cm from 6 Dec, 5 cm from 9 Dec
    ages = [(t - pd.Timestamp(x, tz="UTC")) / pd.Timedelta(hours=1)
            for x in ("2026-12-02 12:00", "2026-12-06 06:00", "2026-12-09 20:00")]
    col = _Col(dz=np.array([0.30, 0.10, 0.05]), age=np.array(ages))
    s = day_surfaces(col, t, d0)
    assert len(s) == 9  # 1-9 Dec
    assert s[0] == pytest.approx(45.0)  # end of 1 Dec: before the first snow, on the ground
    assert s[1] == pytest.approx(15.0)  # end of 2 Dec: under the 6 and 9 Dec snow
    assert s[4] == pytest.approx(15.0)  # 5 Dec: same surface
    assert s[5] == pytest.approx(5.0)  # 6 Dec: under the 9 Dec snow
    assert s[8] == pytest.approx(0.0)  # 9 Dec: the surface
    assert day_surfaces(_Col(dz=np.array([]), age=np.array([])), t, d0) == [None] * 9
    assert day_surfaces(col, d0, d0) == []


def _rec(sid: str, lat: float, lon: float, surfaces: list[float], hs: dict[str, float]) -> dict:
    key = "2026-12-21T13"
    return {"id": sid, "lat": lat, "lon": lon, "elev_m": 2200.0, "aspect": "N", "nowcast_end": key,
            "surfaces_from": "2026-12-01", "surfaces": {key: surfaces},
            "hs_cm_daily": hs, "profiles": {key: [[30.0, "FC", 0.3], [25.0, "RG", 0.2], [20.0, "PP", None]]}}


def _days(n: int) -> list[str]:
    return [(pd.Timestamp("2026-12-01") + pd.Timedelta(days=i)).strftime("%Y-%m-%d") for i in range(n)]


# 1-20 Dec, depth now of each day's surface: snow on 6, 8, 10, 17-20 Dec; the 7 Dec surface is 35 cm down
SURF = [55.0] * 5 + [35.0] * 2 + [30.0, 30.0, 25.0] + [20.0] * 6 + [10.0, 5.0, 2.0, 0.0]
HS = {d: 40.0 + (i >= 7) * 20.0 + (i >= 16) * 20.0 for i, d in enumerate(_days(21))}


def _s(t: str, where: str = "surface", depth=None, lat=51.10, lon=-115.80, hs=None) -> rh.Sighting:
    return rh.Sighting(pd.Timestamp(t, tz="UTC"), "min", "test", lat, lon, 2200.0, where, depth, hs, None, "q", None)


def test_surface_sighting_named_by_last_day_before_burial():
    rec = _rec("a", 51.10, -115.80, SURF, HS)
    p = rh.date_sighting(_s("2026-12-06 19:00"), rec)
    assert p is not None and p.day == "2026-12-07" and not p.by_depth  # 8 Dec snow buried it
    assert rh.date_sighting(_s("2026-12-03 19:00"), rec).day == "2026-12-05"
    assert rh.date_sighting(_s("2026-12-21 10:00"), rec).day == "surface"  # not covered yet


def test_buried_sighting_found_by_depth():
    rec = _rec("a", 51.10, -115.80, SURF, HS)
    # on 12 Dec someone finds hoar 5 cm down: the 10 Dec surface lay 5 cm below the 12 Dec one; 10 cm: 7 Dec
    p = rh.date_sighting(_s("2026-12-12 19:00", "buried", 5.0), rec)
    assert p is not None and p.by_depth and p.day == "2026-12-10"
    assert rh.date_sighting(_s("2026-12-12 19:00", "buried", 10.0), rec).day == "2026-12-09"
    assert rh.date_sighting(_s("2026-12-12 19:00", "buried", None), rec) is None  # no depth: listed only


def test_build_groups_region_and_places_at_every_spot():
    near = _rec("near", 51.10, -115.80, SURF, HS)
    far = _rec("far", 51.60, -116.40, [x + 5 for x in SURF], HS)
    out = rh.build([near, far], [_s("2026-12-06 19:00"), _s("2026-12-07 19:00", lat=51.11),
                                 _s("2026-12-12 19:00", "buried", None)])
    assert len(out["layers"]) == 1 and len(out["mentions"]) == 1
    L = out["layers"][0]
    assert L["name"] == "Dec 7 surface hoar (reported)" and L["date"] == "2026-12-07" and not L["about"]
    assert L["spots"]["near"][0] == 35.0 and L["spots"]["far"][0] == 40.0
    assert L["spots"]["near"][2] < rh.RADIUS_KM < L["spots"]["far"][2] and L["near"] == 1
    assert L["spots"]["near"][1] == "RG"  # the model's grain just under the 7 Dec surface (35 cm down of 75)
    json.dumps(out)


def test_buried_sightings_join_a_dated_layer_or_need_two_to_agree():
    near = _rec("near", 51.10, -115.80, SURF, HS)
    seen = [_s("2026-12-06 19:00"), _s("2026-12-07 19:00", lat=51.11)]
    # 14 Dec, 18 cm down: the 7 Dec surface lay 15 cm down then (35 - 20), so it is that layer
    out = rh.build([near], [*seen, _s("2026-12-14 19:00", "buried", 18.0)])
    assert len(out["layers"]) == 1 and [o["by_depth"] for o in out["layers"][0]["sightings"]] == [False, False, True]
    assert out["layers"][0]["date"] == "2026-12-07" and not out["mentions"]
    # 35 cm down fits the ground (1-5 Dec surface), not the dated layer: one such report is only listed ...
    out = rh.build([near], [*seen, _s("2026-12-14 19:00", "buried", 35.0)])
    assert len(out["layers"]) == 1 and len(out["mentions"]) == 1
    # ... two that agree make a layer of their own, named "about"
    out = rh.build([near], [*seen, _s("2026-12-14 19:00", "buried", 35.0), _s("2026-12-15 19:00", "buried", 34.0)])
    assert [x["name"] for x in out["layers"]] == ["Dec 7 surface hoar (reported)", "about Dec 5 surface hoar (reported)"]


def test_hoar_named_in_a_test_result_is_buried():
    assert rh.TEST_WORDS.search("Failing easily on compression test on surface hoar")
    assert rh.TEST_WORDS.search("CT12RP down 40 on 4mm SH")
    assert not rh.TEST_WORDS.search("3-7 mm surface hoar on the surface")


def test_pit_sightings_read_drawn_and_tagged_hoar():
    tr = {"header": {"date_local": "2026-12-12", "time_local": "13:37", "lat": 51.7, "lon": -116.49,
                     "elevation_m": 2200, "hs_cm": 100, "site_name_as_written": "Bow"},
          "height_reference": "height_above_ground",
          "layers": [{"top_cm": 100, "bottom_cm": 60, "grain_form": "PP"},
                     {"top_cm": 60, "bottom_cm": 59, "grain_form": "SH", "grain_size_mm": 5},
                     {"top_cm": 59, "bottom_cm": 30, "grain_form": "FC", "date_tag": "Nov 24 surface hoar"},
                     {"top_cm": 30, "bottom_cm": 0, "grain_form": "FC"}]}
    s = rh.pit_sightings([tr])
    assert [(x.where, x.depth_cm) for x in s] == [("buried", 40.0), ("buried", 41.0)]
    assert s[0].size_mm == 5 and s[0].hs_cm == 100.0
