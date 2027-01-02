"""ADR-1027: the regional map's 2.5 km hexagon layer (research preview)."""

import json
import re
from pathlib import Path

import pytest

from snowagent.web import hex_layer

ROOT = Path(__file__).resolve().parents[2]
TRACE = {"run_id": "r", "config_sha256": "c", "forcing_hash": "f", "genome_hash": "g"}
MAP = {"crs": "EPSG:32611", "bounds": [485820.0, 5605290.0, 620370.0, 5790240.0]}


def _hex(hid, lon, lat):
    ring = [[lon + dx, lat + dy] for dx, dy in ((0.02, 0), (0.01, 0.01), (-0.01, 0.01), (-0.02, 0), (-0.01, -0.01), (0.01, -0.01))]
    return {"type": "Feature", "properties": {"id": hid, "region": "Sunshine"}, "geometry": {"type": "Polygon", "coordinates": [[*ring, ring[0]]]}}


def _zone(hid, band, ha, ccl, depth=40.0, hs=90.0):
    return {"hex": hid, "height_band": band, "hectares": ha, "ccl": ccl, "layer_depth_cm": depth, "hs_cm": hs}


def test_weighted_median_follows_the_area():
    assert hex_layer.weighted_median([1.0, 2.0, 3.0], [1, 1, 1]) == 2.0
    assert hex_layer.weighted_median([1.0, 2.0, 3.0], [10, 1, 1]) == 1.0
    assert hex_layer.weighted_median([float("nan"), 2.0], [5, 1]) == 2.0
    assert hex_layer.weighted_median([float("nan")], [1]) is None


def test_build_gathers_zones_per_hexagon_and_band():
    hx = {"features": [_hex("h1", -115.8, 51.1), _hex("h2", -115.7, 51.1)]}
    zones = [_zone("h1", "alpine", "10", 1.2), _zone("h1", "alpine", "30", 1.8), _zone("h1", "treeline", "5", 0.9), _zone("h1", "alpine", "2", None, None)]
    out = hex_layer.build(hx, zones, MAP, as_of="2027-01-01", trace=TRACE)
    a, b = out["hexagons"]
    assert a["v"]["alpine"] == [1.8, 1.2, 1.8, 40.0, 90.0, 3]  # the typical zone by area; the range; three zones
    assert a["v"]["treeline"][0] == 0.9 and a["v"]["all"][5] == 4 and "below treeline" not in a["v"]
    assert b["v"] == {}  # no start zone: no value is made up
    assert len(a["xy"]) == 6 and all(0 < x < 1 and 0 < y < 1 for x, y in a["xy"])
    assert out["start_zones"] == 4 and out["run_id"] == "r" and out["profile_ids"] == []
    assert "not a hazard class" in out["label"].lower() and "decision support" in out["label"].lower()


def test_a_zone_with_nothing_to_read_stays_empty():
    out = hex_layer.build({"features": [_hex("h1", -115.8, 51.1)]}, [_zone("h1", "alpine", "10", None, None, 12.0)], MAP, as_of="2027-01-01", trace=TRACE)
    assert out["hexagons"][0]["v"]["alpine"] == [None, None, None, None, 12.0, 1]


def test_build_needs_its_trace_and_known_hexagons():
    hx = {"features": [_hex("h1", -115.8, 51.1)]}
    with pytest.raises(ValueError, match="trace"):
        hex_layer.build(hx, [], MAP, as_of="2027-01-01", trace={"run_id": "r"})
    with pytest.raises(ValueError, match="not on the map"):
        hex_layer.build(hx, [_zone("h9", "alpine", "1", 1.0)], MAP, as_of="2027-01-01", trace=TRACE)


def test_published_layer_is_well_formed():
    d = json.loads((ROOT / "web/research-data/start-zones/hexagons.json").read_text())
    assert d["schema_version"] == 1 and re.fullmatch(r"\d{4}-\d\d-\d\d", d["as_of"])
    assert all(d.get(k) for k in ("run_id", "config_sha256", "forcing_hash", "genome_hash"))
    assert "not a hazard class" in d["label"].lower() and "not an avalanche forecast" in d["label"].lower()
    assert len(d["hexagons"]) > 500 and d["failed"] <= 0.02 * d["start_zones"]
    for h in d["hexagons"]:
        assert len(h["xy"]) == 6 and set(h["v"]) <= set(d["bands"])
        for c in h["v"].values():
            assert len(c) == len(d["fields"]) and c[5] >= 1 and (c[0] is None or 0 <= c[1] <= c[0] <= c[2])
    assert not re.search(r"hazard_class|danger|rating", json.dumps([h["v"] for h in d["hexagons"]]))


def test_page_words_keep_to_research():
    js = (ROOT / "web/region-hex.js").read_text()
    words = re.sub(r"//.*", "", js)
    assert not re.search(r"\b(un)?stable\b|\bunder 1\b|below 1\b", words, re.I)  # no stable/unstable words, no line at 1
    assert "no better than the weather record alone" in words and "not a hazard class or a danger rating" in words
    assert "Decision support only, not an avalanche forecast" in words
    html = (ROOT / "web/region.html").read_text()
    assert html.index("region-hex.js") < html.index('src="region.js"') and 'id="hex"' in html and "(research)" in html
    assert not re.search(r'id="hex"[^>]*checked', html)  # off until ticked
