"""ADR-566: web/new-weak.js, the "new, less certain" mark on weak layers that have just appeared."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from snowagent.ops.deploy import STATIC_FILES

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")


def row(top, bot, weak):
    return [top, bot, "FC" if weak else "RG", 2, 250, -4, 0, 2 if weak else 0]


def day(d, weak=(), hs=100):
    rows, top = [], hs
    for lo, hi in sorted(weak, reverse=True):
        rows += [row(top, hi, False), row(hi, lo, True)]
        top = lo
    return {"t": f"2026-01-{d:02d}T18", "hs": hs, "L": rows + [row(top, 0, False)]}


def new(profiles, key, pits=()):
    code = (f"const N = require({json.dumps(str(ROOT / 'web' / 'new-weak.js'))});"
            f"console.log(JSON.stringify(N.at({json.dumps(profiles)}, {json.dumps(list(pits))}, {json.dumps(key)})));")
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_marked_for_three_days_when_it_appears_inside_the_pack():
    run = [day(1), day(2, [(40, 45)]), day(3, [(39, 44)]), day(4, [(39, 44)]), day(5, [(39, 44)])]
    assert [new(run, p["t"]) for p in run] == [[], [[40, 45]], [[39, 44]], [[39, 44]], []]


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_not_marked_at_the_surface_on_the_first_day_after_a_gap_or_after_a_pit_restart():
    assert new([day(1), day(2, [(92, 98)]), day(3, [(92, 98)])], "2026-01-03T18") == []  # began at the surface
    assert new([day(1, [(40, 45)])], "2026-01-01T18") == []  # no day before it
    gap = [day(1), day(2, [(40, 45)]), day(3), day(4), day(5), day(6, [(40, 45)])]
    assert new(gap[:2], "2026-01-02T18") == [[40, 45]] and new(gap[:4] + [day(5, [(40, 45)])], "2026-01-05T18") == []
    run = [day(1), day(2, [(40, 45)])]
    assert new(run, "2026-01-02T18", [{"t": "2026-01-02T12:00"}]) == []


def test_the_page_loads_and_the_deploy_ships_the_file():
    page = (ROOT / "web" / "profiles.html").read_text()
    assert "new-weak.js" in STATIC_FILES and page.index("new-weak.js") < page.index('"app.js"')
