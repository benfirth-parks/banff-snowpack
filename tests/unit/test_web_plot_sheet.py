"""The one-page plot summary to print (ADR-490): web/plot-sheet.js run in node on hand-made plot files."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from snowagent.ops.deploy import STATIC_FILES

WEB = Path(__file__).resolve().parents[2] / "web"
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")

PIT = {"id": "pit-1", "t": "2026-12-10T20:00", "hs": 100, "L": [[100, 60, "DF", 1, None], [60, 30, "RG", 3, None], [30, 0, "DH", 1, None]],
       "tests": [{"type": "CT", "result": "CT13", "score": 13, "fracture_character": "SP", "height_cm": 30}]}
START = {"t": "2026-12-11T00", "hs": 100, "L": [[100, 60, "DF", 1, 100, -5, 0, 0], [60, 30, "RG", 3, 200, -5, 0, 0], [30, 0, "DH", 1, 300, -2, 0, 2]]}
NOW = {"t": "2026-12-22T12", "hs": 110, "L": [[110, 90, "PP", 1, 80, -12, 0, 0], [90, 60, "DF", 2, 133, -8, 0, 0],
                                             [60, 30, "RG", 3, 200, -5, 0, 0], [30, 0, "DH", 1, 300, -2, 0, 2]]}
WEAK = {"tracks": [{"id": 1, "name": "basal depth hoar"}, {"id": 2, "name": "Nov 5 crust"}],
        "days": [{"t": "2026-12-21", "layers": [
            {"id": 1, "depth": 80, "hard": 1, "load3_mm": 14.6, "status": "loading", "weak": True, "signs": 2, "grain": "DH"},
            {"id": 2, "depth": 95, "hard": 3, "load3_mm": 1, "status": "dormant", "weak": False, "signs": 0, "grain": "CR"}], "hints": []}]}


def _data(**kw):
    main = {"id": "m-1", "name": "Model <M>", "run_id": "run-1", "genome_hash": "abcdef1234", "forcing_hash": "ffff000011",
            "engine": {"version": "lab 1", "code_version": "c0de"}, "nowcast": [START, NOW], "restarts": {"pits": [{"id": "pit-1", "t": PIT["t"]}]}}
    return {"site": {"id": "bow_summit", "name": "Bow Summit", "elevation_m": 2040}, "main": main, "pits": [PIT], "weak": WEAK,
            "forecast": {"P": [{"t": "2026-12-25T00", "hs": 121}]}, "status": {"warnings": []},
            "rates": json.loads((WEB / "research-data" / "since_pit.json").read_text())} | kw


def _node(expr: str):
    # the page loads the four scripts one after the other, so they share one scope
    code = "".join((WEB / f).read_text() + "\n" for f in ("common.js", "since-pit.js", "reported-hoar.js", "pit-breaks.js", "plot-sheet.js"))
    out = subprocess.run([NODE, "-"], input=f"{code}console.log(JSON.stringify({expr}));", capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def _sheet(data, clock="2026-12-22T14:00Z"):
    html = _node(f"PlotSheet.sheet({json.dumps(data)}, new Date({json.dumps(clock)}))")
    return html, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


@needs_node
def test_a_sheet_carries_the_profile_the_weak_layers_and_the_changes():
    html, text = _sheet(_data())
    assert "22 Dec 2026, 06:00 AT" in text and "110 cm" in text and "121 cm on 24 Dec, on the forecast" in text
    assert html.count("<rect") == 4  # one bar per layer
    assert "80–110" in text and "depth hoar" in text  # the bottom layer, in cm down and in words
    assert "basal depth hoar 80 F 15 loading" in text and "Crusts: 95 cm down." in text and "21 Dec" in text
    assert "+10 cm, from 100 to 110 cm" in text and "60–90 cm, F to 4F" in text
    assert "depth hoar at 0–30 cm in the pit: assume still there." in text
    assert "CT13 SP, now 80 cm down" in text and "45% of the time, against 31% by chance" in text


@needs_node
def test_every_sheet_says_what_it_is_and_where_it_came_from():
    html, text = _sheet(_data())
    assert "EXPERIMENTAL" in text and "Not an avalanche forecast" in text
    for x in ("run-1", "m-1", "abcdef12", "ffff0000", "c0de", "pit-1"):
        assert x in text
    assert "Model &lt;M&gt;" in html  # text from data is escaped


@needs_node
def test_without_a_pit_or_the_optional_files_the_page_still_prints():
    d = _data(weak=None, forecast=None, rates=None, status=None, pits=[])
    d["main"]["restarts"]["pits"] = []
    _, text = _sheet(d)
    assert "No plot pit yet this winter" in text and "no file for this plot" in text
    assert "on the forecast" not in text and "undefined" not in text and "NaN" not in text


@needs_node
def test_old_numbers_and_data_warnings_are_printed_on_the_sheet():
    assert "sh-warn" not in _sheet(_data())[0]
    _, text = _sheet(_data(status={"warnings": [{"level": "info"}, {"level": "warning"}]}), "2026-12-25T12:00Z")
    assert "3 days old" in text and "1 data warning on the site" in text


@needs_node
def test_a_plot_without_past_checks_says_so():
    _, text = _sheet(_data(site={"id": "tak_falls", "name": "Tak Falls (Yoho)"}))
    assert "not tested here" in text and "Not tested at this plot" in text


@needs_node
def test_layer_labels_keep_apart_and_inside_the_chart():
    at = _node("PlotSheet.spread([10, 11, 12, 98, 99], 12, 5, 100)")
    assert all(b - a >= 12 - 1e-9 for a, b in zip(at, at[1:], strict=False)) and at[0] >= 5 and at[-1] <= 100
    many = _node("PlotSheet.spread(Array.from({length: 40}, (_, i) => i), 12, 5, 100)")
    assert many == sorted(many) and many[0] >= 5 - 1e-9 and many[-1] <= 100 + 1e-9


def test_the_page_is_published_and_linked():
    page = (WEB / "plot-sheet.html").read_text()
    order = [page.index(f'src="{f}"') for f in ("common.js", "since-pit.js", "reported-hoar.js", "pit-breaks.js", "plot-sheet.js")]
    assert order == sorted(order)
    assert {"plot-sheet.html", "plot-sheet.js", "plot-sheet.css"} <= set(STATIC_FILES)
    assert "plot-sheet.html" in (WEB / "index.html").read_text() and "plot-sheet.html?site=" in (WEB / "today.js").read_text()
