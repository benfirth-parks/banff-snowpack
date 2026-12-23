"""Where the last pit's stability tests broke, on the profiles page (ADR-444): web/pit-breaks.js run in node."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from snowagent.lab.services.stability import parse_test
from snowagent.ops.deploy import STATIC_FILES

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node not installed")


def _prof(t, *layers):
    rows, z = [], 0.0
    for dz, rho in layers:  # from the ground up
        rows.insert(0, [z + dz, z, "FC", 1, rho, -5, 0, 0])
        z += dz
    return {"t": t, "hs": z, "L": rows}


def _test(result, height, typ="CT", score=None, fc=None):
    return {"type": typ, "result": result, "score": score, "fracture_character": fc, "height_cm": height}


def _pit(day, hs, *tests, id="p"):
    return {"id": id, "t": f"2026-12-{day:02d}T20:00", "hs": hs, "L": [], "tests": list(tests)}


def _node(expr):
    code = f"const B = require({json.dumps(str(ROOT / 'web' / 'pit-breaks.js'))}); console.log(JSON.stringify({expr}));"
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


def _at(nowcast, pits, ref, restarts=(), t=None, p=None):
    main = {"nowcast": nowcast, "restarts": {"pits": list(restarts)}}
    return _node(f"B.at({json.dumps(main)}, {json.dumps(pits)}, {json.dumps(p or nowcast[-1])}, new Date({json.dumps(ref)}), new Date({json.dumps(t or ref)}))")


NOWCAST = [_prof("2026-12-01T18", (90, 200)), _prof("2026-12-02T00", (50, 200), (50, 100)),
           _prof("2026-12-10T00", (40, 250), (40, 125), (30, 100))]


@needs_node
def test_a_break_follows_its_snow_down():
    # 80 cm pit, broke at 40 cm: half way up the model's 100 cm, which settles to 40 cm under 30 cm of new snow
    o = _at(NOWCAST, [_pit(1, 80, _test("CT13", 40, fc="SP"))], "2026-12-10T00:00Z")
    [m] = o["marks"]
    assert o["status"] == "drawn" and m["tests"] == ["CT13 SP"]
    assert (m["down"], m["now"], m["depth"]) == (40, 40, 70)


@needs_node
def test_a_mark_keeps_its_share_of_the_depth_across_a_newer_pit_without_a_test():
    nowcast = [*NOWCAST, _prof("2026-12-12T00", (110, 300)), _prof("2026-12-14T00", (110, 300), (10, 100))]
    pits = [_pit(1, 80, _test("CT13", 40)), _pit(11, 110, id="q")]
    o = _at(nowcast, pits, "2026-12-14T00:00Z", [{"t": "2026-12-01T20:00", "id": "p"}, {"t": "2026-12-11T20:00", "id": "q"}])
    assert o["untested"]["id"] == "q" and o["pit"]["id"] == "p"
    assert [round(o["marks"][0][k], 6) for k in ("now", "depth")] == [40, 80]


@needs_node
def test_the_last_pit_with_a_test_counts_and_marks_stop_after_a_month():
    broke, held = _pit(1, 80, _test("CT13", 40)), _pit(9, 100, _test("CTN", None), id="q")
    o = _at(NOWCAST, [broke, held], "2026-12-10T00:00Z")
    assert (o["pit"]["id"], o["status"], o["marks"]) == ("q", "none", [])  # its tests did not break: nothing is marked
    assert _at(NOWCAST, [broke], "2027-01-02T00:00Z")["status"] == "old"
    # a forecast: the pit must be known at its issue, the age counts to the profile's own time
    assert _at(NOWCAST, [broke], "2026-12-30T00:00Z", t="2027-01-02T00:00Z")["status"] == "old"
    assert _at(NOWCAST, [broke], "2026-12-01T00:00Z") is None
    assert _at(NOWCAST, [_pit(9, 100, _test("CT5", 90))], "2026-12-09T22:00Z", p=NOWCAST[1])["status"] == "early"
    assert _at(NOWCAST, [_pit(1, 80)], "2026-12-10T00:00Z") is None  # no test on file


@needs_node
def test_tests_on_one_layer_are_one_mark():
    pit = _pit(1, 80, _test("CTM", 40, score=15, fc="SC"), _test("CT12", 41), _test("ECTP14", 20, "ECT"), _test("CT12", 41))
    assert _node(f"B.breaks({json.dumps(pit)})") == [{"height": 41, "tests": ["CT12", "CTM15 SC"]}, {"height": 20, "tests": ["ECTP14"]}]


@needs_node
@pytest.mark.parametrize(("typ", "result"), [
    ("CT", "CT13"), ("CT", "CTN"), ("CT", "CTM"), ("CT", None), ("compression", "CTH"), ("compression", "CTN"), ("CT", "CTV"),
    ("ECT", "ECTP14"), ("ECT", "ECTN22"), ("ECT", "ECTX"), ("extendedColumn", "ECTX"), ("DT", "DT24"), ("deepTap", "DTN"),
    ("PST", "PST33/100 (End)"), ("propagationSaw", "PSTS"), ("RutschBlock", "RB1"), ("shovelShear", "STM"), ("other", "OT6")])
def test_what_counts_as_a_break_is_the_labs_own_rule(typ, result):
    t = _test(result, 40, typ)
    assert (_node(f"B.label({json.dumps(t)})") is not None) == (parse_test(t | {"depth_m": 0.4}) is not None)


def test_the_page_loads_the_script_and_always_shows_the_past_rate():
    page, app = (ROOT / "web" / "profiles.html").read_text(), (ROOT / "web" / "app.js").read_text()
    assert page.index("reported-hoar.js") < page.index("pit-breaks.js") < page.index("app.js")
    assert "pit-breaks.js" in STATIC_FILES
    assert "rate.hidden = !drawn" in app and "This is not a forecast." in app
