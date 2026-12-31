"""ADR-1011: the shared grain table, dates and small profile drawing (web/common.js), and the short Today page."""

import json
import re
import subprocess
from pathlib import Path

WEB = Path(__file__).parents[2] / "web"


def _js(expr: str):
    code = f"const Snow = require({json.dumps(str(WEB / 'common.js'))}); console.log(JSON.stringify({expr}));"
    return json.loads(subprocess.run(["node", "-e", code], check=True, capture_output=True, text=True).stdout)


def test_grain_codes_and_dates():
    assert _js('["FCso", "FCxr", "MFcr", "MFcl", "PPgp", "XX", null].map(Snow.key)') == ["FC", "FCxr", "MFcr", "MF", "PPgp", None, None]
    assert _js("[Snow.GRAIN.FC[1], Snow.FORMAL.FC[1]]") == ["facets", "Faceted crystals"]
    assert _js('Snow.dayMonthYear("2026-12-30T13")') == "30 Dec 2026"


def test_profiles_share_one_height_scale_and_point_at_the_layer():
    layers = [[50, 20, "RG", 3], [20, 0, "DH", 1]]
    svg = _js(f"Snow.column({json.dumps(layers)}, 50, {{ scale: 100, mark: 30 }})")
    bars = re.findall(r'<rect x="[\d.]+" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" fill="(#\w+)"', svg)
    assert [(float(y), float(h)) for y, _, h, _ in bars] == [(100, 60), (160, 40)]  # 200 units stand for 100 cm
    assert float(bars[0][1]) > float(bars[1][1])  # harder snow, longer bar
    assert "M132 160.0" in svg  # 30 cm below a 50 cm surface
    assert [float(t) for t in re.findall(r"<text[^>]*>(\d+)<", svg)] == [0, 50, 100]
    assert "pc-mark" not in _js(f"Snow.column({json.dumps(layers)}, 50, {{ scale: 100 }})")


def test_pages_load_the_shared_script_before_their_own():
    for page, own in (("index", "today"), ("profiles", "app"), ("plot-sheet", "plot-sheet"), ("judge", "judge")):
        html = (WEB / f"{page}.html").read_text()
        assert html.index('src="common.js"') < html.index(f'src="{own}.js"'), page
    for f in ("app.js", "judge.js", "plot-sheet.js", "today.js"):
        assert not re.search(r"const GRAIN = \{", (WEB / f).read_text()), f


def test_today_stays_short_and_keeps_its_notes():
    html = (WEB / "index.html").read_text()
    body = html[html.index("<main>"):html.index("</main>")]
    shown = re.sub(r"<[^>]+>", " ", re.sub(r"<details.*?</details>", "", body, flags=re.S))
    assert len(shown.split()) < 40  # the explanation is folded, one tap away
    assert "Not an avalanche forecast, danger rating or operational guidance" in html
    assert "how far to trust it" in body
    js = (WEB / "today.js").read_text()
    folded = js.index('<details class="pc-more">')
    assert js.index("${less ?") < folded and js.index("stormFact(R.storm") < folded  # cautions are never folded
