"""Regional snowpack map data (ADR-197): the build turns column runs into the page's files, and the page is linked."""

import gzip
import io
import json
import re
import tarfile
from pathlib import Path

from snowagent.web import region_map as rm
from snowagent.web.region_map import build, daily_series, merge_layers, season_numbers

ROOT = Path(__file__).resolve().parents[2]


def _rec(winter="2015-16", variant="base"):
    return {"id": "east-2200-steep-S-0", "band": "east", "z_band": "2200-2500", "steep": "steep", "aspect": "S",
            "lat": 51.4, "lon": -115.8, "elev_m": 2350.0, "station": "stanley_lower", "boost": 1.15,
            "variant": variant, "winter": winter, "ends": "2016-06-30",
            "hs_cm_daily": {"2015-10-01": 0.0, "2015-10-02": 4.6, "2015-10-04": 3.2, "2016-03-15": 53.5},
            "profiles": {"2016-03-15": [[10.0, "DH"], [0.0, "FC"], [5.0, "DH"], [0.1, "MFcr"], [2.0, "PP"]]},
            "mar1_hs_cm": 50.0, "mar1_crusts": 2, "mar1_facet_cm": 30.0,
            "mar1_layers": [[30.0, "FC"], [20.0, "DF"]], "peak_cm": 56.7, "melt_out": "2016-05-03"}


def test_layers_merge_across_empty_layers():
    assert merge_layers([[10, "DH"], [0.0, "FC"], [5, "DH"], [0.1, "MFcr"]]) == [[15.0, "DH"], [0.1, "MFcr"]]


def test_daily_series_keeps_gaps():
    start, hs = daily_series({"2015-10-01": 0.0, "2015-10-03": 4.6})
    assert start == "2015-10-01" and hs == [0, None, 5]


def test_season_numbers_drop_melt_out_for_runs_that_stop_in_spring():
    r = _rec()
    assert season_numbers(r) == {"peak": 57, "mar15": 54, "crusts": 2, "facet": 60, "melt": 124}
    r["ends"] = "2015-04-30"
    assert season_numbers(r)["melt"] is None


def test_build_writes_index_and_gzipped_spot_files(tmp_path):
    cols = tmp_path / "cols.json"
    cols.write_text(json.dumps([{"id": "east-2200-steep-S-0", "band": "east", "z_band": "2200-2500", "steep": "steep",
                                 "aspect": "S", "lat": 51.4, "lon": -115.8, "elev_m": 2350.0, "era5_elev_m": 2100.0,
                                 "station": "stanley_lower", "station_km": 20.0,
                                 "unit": {"slope_deg": 35.0, "aspect_deg": 180.0, "sky_view_factor": 0.8,
                                          "land_cover": "open"}}]))
    archives = {}
    for v in ("base", "combined"):
        tgz = tmp_path / f"{v}.tgz"
        with tarfile.open(tgz, "w:gz") as tf:
            for w in ("2015-16", "2016-17"):
                b = json.dumps(_rec(w, v)).encode()
                info = tarfile.TarInfo(f"region_columns/x_{w}.json")
                info.size = len(b)
                tf.addfile(info, io.BytesIO(b))
        archives[v] = tgz
    out = tmp_path / "out"
    idx = build(cols, archives, out, terrain=None, source="test", model_config=ROOT / "config" / "site_main_model.json",
                model={"name": "M", "genome_hash": "g", "code_version": "c"})
    assert idx["run_id"].startswith("region-map-") and idx["engine"].startswith("lab column model")
    assert idx["model"] == {"name": "M", "genome_hash": "g", "code_version": "c"}  # traceability (ADR-232)
    assert idx["default_variant"] == "combined" and list(idx["variants"]) == ["combined", "base"]
    assert idx["winters"] == ["2015-16", "2016-17"] and len(idx["spots"]) == 1
    s = idx["spots"][0]
    assert s["file"] == "east_2200-2500" and s["season"]["base"]["2015-16"] == [57, 54, 2, 60, 124]
    chunk = json.loads(gzip.decompress((out / "spots" / "base" / "east_2200-2500.json.gz").read_bytes()))
    w = chunk["spots"]["east-2200-steep-S-0"]["winters"]["2015-16"]
    assert w["profiles"]["2016-03-15"] == [[15.0, "DH"], [0.1, "MFcr"], [2.0, "PP"]]
    assert "2016-03-01" in w["profiles"] and w["hs"][:4] == [0, 5, None, 3]
    assert json.loads((out / "index.json").read_text())["source"] == "test"


def test_region_page_is_linked_and_its_data_is_committed():
    assert 'href="region.html"' in (ROOT / "web" / "research.html").read_text()
    html = (ROOT / "web" / "region.html").read_text()
    assert "Checked once on three held-back winters" in html and "experimental" in html and "region.js" in html and "Not an avalanche forecast" in html
    idx = json.loads((ROOT / "web" / "research-data" / "region" / "index.json").read_text())
    assert idx["format"] == "region-map-1" and "Checked once" in idx["label"] and "not instability" in idx["label"]
    assert idx["run_id"] and idx["model"]["genome_hash"]  # provenance on the committed map data (ADR-232)
    assert list(idx["variants"]) == [idx["default_variant"]]  # one model setting on the site (ADR-1015)
    for v in idx["variants"]:
        zones = set(idx.get("zones_in", {}).get(v, idx["zones"]))  # the north end runs in the default setting only
        for f in {s["file"] for s in idx["spots"] if not s.get("named") and s["zone"] in zones}:  # named spots may await their runs
            assert (ROOT / "web" / "research-data" / "region" / "spots" / v / f"{f}.json.gz").is_file()


def test_instability_survives_merging_and_gives_the_lowest_value():
    from snowagent.web.region_map import profile_ccl

    layers = merge_layers([[20, "DH", 1.4], [10, "DH", 0.9], [0.0, "FC", 0.01], [30, "RG", 2.2], [1.0, "PP", None]])
    assert layers == [[30.0, "DH", 0.9], [30.0, "RG", 2.2], [1.0, "PP", None]]  # a merged layer keeps its weakest value
    assert profile_ccl(layers) == [0.9, 31]  # depth is to the layer's top
    assert profile_ccl([[10.0, "FC"]]) is None


def test_page_reads_this_winter_files_when_present() -> None:
    """The 'this winter' view (ADR-203) reads the daily run's live files, which stay out of git."""
    root = Path(__file__).resolve().parents[2]
    js = (root / "web" / "region.js").read_text()
    assert "live/index.json" in js and "live/spots.json.gz" in js
    assert 'id="live-label"' in (root / "web" / "region.html").read_text()
    assert "web/research-data/region/live/" in (root / ".gitignore").read_text()


def test_persistent_slab_signal_file_for_high_spots_only(tmp_path):
    vdir = tmp_path / "spots" / "v"
    vdir.mkdir(parents=True)
    lay = [[20.0, "DH"], [30.0, "RG"], [5.0, "FC"], [60.0, "RG"]]
    w = {"start": "2015-11-01", "hs": [100] * 40, "profiles": {"2015-11-29": lay, "2015-12-01": lay}}
    blob = {"spots": {"hi": {"winters": {"2015-16": w}}, "lo": {"winters": {"2015-16": w}}}}
    (vdir / "c.json.gz").write_bytes(gzip.compress(json.dumps(blob).encode()))
    name = rm.ps_signal_file(tmp_path, "v", {"hi": {"elev": 2400}, "lo": {"elev": 1800}})
    d = json.loads(gzip.decompress((tmp_path / name).read_bytes()))
    assert d["weeks"] == [28] and set(d["spots"]) == {"hi"}  # 29 Nov only (a whole week from 1 Nov); high spot only
    assert 0 <= d["spots"]["hi"]["2015-16"][0] <= 100


def test_build_reads_several_columns_files_and_the_north_zone(tmp_path):
    """ADR-289: the north end's columns come in their own file; a setting without north runs leaves them out."""
    def col(i, band, lat):
        return {"id": i, "band": band, "z_band": "2200-2500", "steep": "steep", "aspect": "S", "lat": lat,
                "lon": -117.0, "elev_m": 2300.0, "station": "bow_summit", "station_km": 60.0, "unit": {}}
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps([col("west-1", "west", 51.9)]))
    b.write_text(json.dumps([col("north-1", "north", 52.2)]))
    archives = {}
    for v, ids in (("combined_v4", ("west-1", "north-1")), ("base", ("west-1",))):
        tgz = tmp_path / f"{v}.tgz"
        with tarfile.open(tgz, "w:gz") as tf:
            for i in ids:
                rec = _rec("2015-16", v) | {"id": i}
                data = json.dumps(rec).encode()
                info = tarfile.TarInfo(f"region_columns/{i}.json")
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
        archives[v] = tgz
    idx = build([a, b], archives, tmp_path / "out", terrain=None)
    assert {s["id"] for s in idx["spots"]} == {"west-1", "north-1"}
    assert idx["zones"]["north"].startswith("North end")
    assert idx["zones_in"] == {"combined_v4": ["north", "west"], "base": ["west"]}
    assert len(idx["columns_sha256"].split(", ")) == 2
    assert (tmp_path / "out" / "spots" / "combined_v4" / "north_2200-2500.json.gz").is_file()


def test_the_map_comes_first_with_three_controls():
    """ADR-1015: winter, colour and time in view; everything else is folded, with every id once."""
    html = (ROOT / "web" / "region.html").read_text()
    js = (ROOT / "web" / "region.js").read_text()
    controls = html.split('id="controls"', 1)[1].split('class="grid2"', 1)[0]
    assert re.findall(r'<(?:select|input)[^>]* id="(\w+)"', controls) == ["winter", "metric", "week"]
    ids = re.findall(r'\bid="([\w-]+)"', html)
    assert len(ids) == len(set(ids))
    assert set(re.findall(r'\$\("([\w-]+)"\)', js)) <= set(ids)
    open_part = re.sub(r"<details.*?</details>", "", html, flags=re.S)
    for i in ("layer", "filters", "rose", "named", "zonetable", "caveats", "trace", "terrain"):
        assert f'id="{i}"' in html and f'id="{i}"' not in open_part, i


def test_skier_reading_words_draw_no_cut_off():
    """Audit of 2027-01-01: SK38-CCL on the map is a research reading; no line at 1, no stable/unstable claim."""
    js = re.sub(r"//.*", "", (ROOT / "web" / "region.js").read_text())
    html = (ROOT / "web" / "region.html").read_text()
    caveat = html.split("The instability number is a weak guide", 1)[1].split("</li>", 1)[0]
    for text in (js, caveat):
        assert not re.search(r"under 1\b(?![.,]?\d)|\bunstable\b|release on its own", text, re.I)
    assert "no better than the weather record alone" in js and "no better than the weather record alone" in caveat
    assert "unstable_below" not in js
