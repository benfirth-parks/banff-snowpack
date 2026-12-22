"""ADR-299: reading SnowPilot profile chart exports (the pieces that need no image)."""

import io
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from snowagent.obs import snowpilot_chart as sc


@pytest.mark.parametrize("raw,want,guessed", [
    ("05", "0.5", False), ("1-15", "1-1.5", False), ("2(25)", "2(2.5)", False), ("0.5-1", "0.5-1", False),
    ("3-6", "3-6", False), ("34", "3-4", True)])
def test_repair_size(raw, want, guessed):
    assert sc.repair_size(raw) == (want, guessed)


def test_parse_size():
    assert sc.parse_size("0.5(0.3)") == ([0.5], [0.3])
    assert sc.parse_size("1-2") == ([1.0, 2.0], None)


@pytest.mark.parametrize("line,result,score,height", [
    ("ECTP14 @ 88cm SP", "ECTP14", 14, 88), ("CT12 SC @ 40cm", "CT12", 12, 40), ("ECTX", "ECTX", None, None),
    ("\u2014ECTN11 @ 81cm", "ECTN11", 11, 81), ("ECTN11 @8icm", "ECTN11", 11, 81), ("CIN", "CTN", None, None),
    ("CTV @ 100 cm", "CTV", None, 100), ("ECTPS @ 30cm", "ECTP5", 5, 30)])
def test_parse_test(line, result, score, height):
    t = sc.parse_test(line)
    assert t["result"] == result and t["score"] == score and t["height_cm"] == height


def test_hardness_scale_ticks():
    assert [sc.hardness_at(x)[0] for x in sc.DEFAULT_HARD_TICKS] == ["I", "K", "P", "1F", "4F", "F"]
    assert sc.hardness_at(150)[0] == "P+" and sc.hardness_at(None) == (None, None)
    stretched = [63, 111, 255, 351, 399, 435]  # the Fairy Meadows variant
    assert sc.hardness_at(351, stretched)[0] == "1F" and sc.hardness_at(399, stretched)[0] == "4F"


def test_parse_header_feet_degrees_and_coordinates():
    h = sc.parse_header("Rock Isle Lake  19/12/2026 - 11:30\nElevation: 7388 ft Aspect: 45\u00b0 Slope Angle: 28\n"
                        "HS: 118 Co-ord: 51.0643 N, 115.7823 W\nSky Cover: BKN Air Temperature: -8.5 PF: 40")
    assert h["date_local"] == "2026-12-19" and h["time_local"] == "11:30"
    assert h["elevation_m"] == 2252 and h["aspect"] == "NE" and h["hs_cm"] == 118
    assert h["lat"] == 51.0643 and h["lon"] == -115.7823 and h["sky"] == "BKN"


def test_glyph_table_loads_and_matches_itself():
    g = sc.load_glyphs()
    forms = [x for x in g if x.get("kind") not in ("moisture", "size_char")]
    assert len(forms) > 50 and any(x.get("kind") == "moisture" for x in g)
    fc = next(x for x in forms if x.get("grain_form") == "FC")
    assert sc.match_glyph(fc["bitmap"], g)["grain_form"] == "FC"


def test_other_pictures_are_not_charts():
    buf = io.BytesIO()
    Image.fromarray(np.full((840, 994, 3), 255, np.uint8)).save(buf, "PNG")
    rec = sc.read_chart(buf.getvalue(), glyphs=[])
    assert rec["is_snow_profile"] is False and rec["layers"] == []


@pytest.mark.skipif(not os.environ.get("SNOWPILOT_CHART_FIXTURE") or not sc.have_ocr(),
                    reason="needs a private chart image (pit files stay out of the repo) and tesseract")
def test_reads_a_real_chart():
    rec = sc.read_chart(Path(os.environ["SNOWPILOT_CHART_FIXTURE"]).read_bytes())
    assert rec["readable"] and rec["layers"] and rec["transcriber"]["method"] == sc.READER
