"""ADR-504: second grain types on the site: the model's row flags, the pit record's list, and web/mixed-layers.js."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from snowagent.ops.deploy import STATIC_FILES
from snowagent.ops.main_model import SECOND_BITS, second_flag

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which("node")


def js(expr: str):
    code = f"const M = require({json.dumps(str(ROOT / 'web' / 'mixed-layers.js'))}); console.log(JSON.stringify({expr}));"
    return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, check=True).stdout)


def test_the_flag_bits_leave_the_older_ones_alone_and_skip_what_the_first_code_says():
    assert not any(b & 7 for b in SECOND_BITS.values()) and len(set(SECOND_BITS.values())) == len(SECOND_BITS)
    assert second_flag("FC", "DH") == 32 and second_flag("FC", None) == 0
    assert second_flag("FCxr", "RG") == 0 and second_flag("FCxr", "DH") == 32 and second_flag("RGxf", "FC") == 0


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_the_page_reads_the_bits_and_the_pit_list():
    row = [40, 20, "FC", 3, 250, -4, 0]
    assert js(f"M.code({row + [2 | 32]})") == "FC (DH)" and js(f"M.code({row + [2]})") == "FC"
    pit = {"L": [[60, 40, "FC", 2, None], [40, 0, "FCxr", 3, None], [20, 0, "DH", 3, None]], "g2": ["DH", "RG", None]}
    assert js(f"M.pitRows({json.dumps(pit)}).map(M.code)") == ["FC (DH)", "FCxr", "DH"]
    assert js(f"M.pitRows({json.dumps({'L': pit['L']})}).map(M.code)") == ["FC", "FCxr", "DH"]


def test_the_page_loads_and_the_deploy_ships_the_file():
    page = (ROOT / "web" / "profiles.html").read_text()
    assert "mixed-layers.js" in STATIC_FILES and page.index("mixed-layers.js") < page.index('"app.js"')
