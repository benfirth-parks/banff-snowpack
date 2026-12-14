"""Go to observation (ADR-232): the site moves to the simulated time each pit was scored against for the chosen
weather input, not the output nearest the pit (which for a model restarted from pits is already the after-pit profile
and has no scores). Runs web/app.js's scoredTime in node with a stub page state."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "web" / "app.js"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node not installed")

PIT = {"id": "p1", "t": "2026-03-04T17:36", "nowcast": {"t": "2026-03-04T18"}, "nowcast_free": {"t": "2026-03-05T00"}}
MAIN = {"nowcast": [{"t": "2026-03-04T12"}], "pits": [{"id": "p1", "t": "2026-03-04T12"}]}


def _scored(mode: str) -> str:
    fn = re.search(r"function scoredTime\(pit\) \{.*?\n\}\n", APP.read_text(), re.S)
    assert fn, "scoredTime not found in web/app.js"
    js = (f"const S = {{ mode: {json.dumps(mode)}, mainData: {{ main: {json.dumps(MAIN)} }} }};\n"
          "const mainRun = () => S.mainData.main; const isAgent = (m) => m.startsWith('agent:');\n"
          "const currentAgent = () => null; const fromKey = (k) => new Date(k + ':00Z');\n"
          + fn.group(0) + f"console.log(scoredTime({json.dumps(PIT)}).toISOString());")
    return subprocess.run([NODE, "-e", js], capture_output=True, text=True, check=True).stdout.strip()


def test_main_model_goes_to_the_profile_before_the_pit():
    assert _scored("main") == "2026-03-04T12:00:00.000Z"


def test_snowpack_inputs_use_their_own_scored_times():
    assert _scored("nowcast") == "2026-03-04T18:00:00.000Z"
    assert _scored("free") == "2026-03-05T00:00:00.000Z"


def test_forecasts_and_missing_scores_fall_back_to_the_pit_time():
    assert _scored("fc1") == "2026-03-04T17:36:00.000Z"
    assert _scored("precip") == "2026-03-04T17:36:00.000Z"
