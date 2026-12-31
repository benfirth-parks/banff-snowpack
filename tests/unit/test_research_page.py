"""The research notes page (ADR-189): its genome data matches the site's main model and every gene has a label."""

import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _builder():
    spec = importlib.util.spec_from_file_location(
        "build_research_genome", ROOT / "scripts" / "build_research_genome.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_every_main_model_gene_has_a_label_and_the_page_data_is_current():
    data = _builder().build()
    genes = json.loads((ROOT / "config" / "site_main_model.json").read_text())["genome"]["genes"]
    page = {g["k"]: g["now"] for g in data["genes"]}
    assert all(page[k] == v for k, v in genes.items())
    js = (ROOT / "web" / "research-genome.js").read_text()
    stored = json.loads(js.split("window.RESEARCH_GENOME = ", 1)[1].rstrip().rstrip(";"))
    assert stored == data, "rerun python scripts/build_research_genome.py"


def test_research_page_is_linked_and_keeps_the_instability_section():
    html = (ROOT / "web" / "test-record.html").read_text()
    assert 'id="instability"' in html and "research-genome.js" in html and "research.js" in html
    assert 'href="research.html"' in (ROOT / "web" / "index.html").read_text()
    assert 'href="research.html"' in (ROOT / "web" / "profiles.html").read_text()
    assert 'id="ch-skier"' in html and 'id="tb-skier"' in html


def test_every_gene_has_a_place_in_the_genome_picture():
    data = _builder().build()
    panels = {key for key, _ in data["groups"]} - {"switch"}
    for g in data["genes"]:
        assert g.get("s") and len(g["s"]) <= 27, f"{g['k']}: short picture label missing or too long"
        assert g.get("p") in panels, f"{g['k']}: picture panel {g.get('p')!r} is not a gene group"
    html = (ROOT / "web" / "test-record.html").read_text()
    assert 'id="g-map"' in html and 'id="gm-legend"' in html and 'id="g-list"' in html


def test_scores_are_shown_beside_the_tougher_bars():
    html = (ROOT / "web" / "test-record.html").read_text()
    table = html.split('id="tb-bars"', 1)[1].split("</table>", 1)[0]
    for row in (
        "Our model, rebuilt",
        "Best SNOWPACK",
        "Copying the last pit",
        "Simple guess",
        "The real earlier pit",
    ):
        assert row in table
    assert 'href="#tb-bars"' in html


def _page(name):
    return (ROOT / "web" / name).read_text(encoding="utf-8")


def test_old_links_into_the_long_page_are_forwarded():
    """ADR-1014: a section that lives only in the full record is sent there from research.html."""
    short, record = _page("research.html"), _page("test-record.html")
    forward = re.compile(re.search(r"if \(/(.*?)/\.test\(location\.hash\)", short).group(1))
    here = set(re.findall(r'\bid="([\w-]+)"', short))
    for i in re.findall(r'<(?:section|h3|table) id="([\w-]+)"', record):
        assert bool(forward.search("#" + i)) != (i in here), i


def test_links_between_the_research_pages_have_a_target():
    ids = {n: set(re.findall(r'\bid="([\w-]+)"', _page(n))) for n in ("research.html", "test-record.html", "how-it-works.html")}
    for page in sorted((ROOT / "web").glob("*.html")):
        for name, anchor in re.findall(r'href="([\w-]+\.html)#([\w-]+)"', page.read_text(encoding="utf-8")):
            assert name not in ids or anchor in ids[name], f"{page.name}: {name}#{anchor}"


def test_the_headline_scores_agree_on_every_page():
    record = _page("test-record.html").split('id="summary"', 1)[1].split("</section>", 1)[0]
    bars = re.findall(r"<b>([\d.]+)</b><i ", _page("research.html").split('id="sc"', 1)[1].split("</div>\n  <ul>", 1)[0])
    assert bars == ["64.1", "61.1", "58.4", "51.9"]
    assert all(b in record for b in bars)
    how = _page("how-it-works.html").split('id="brief"', 1)[1].split("</section>", 1)[0]
    assert re.findall(r"\d\d\.\d", how) == bars[:2]


def test_the_summary_draws_the_blind_test_from_the_published_file():
    js = _page("research-short.js")
    assert "data/blind_test.json" in js and "research-data/model_changes.json" in js
    for i in re.findall(r'\$\("([\w-]+)"\)', js):
        assert f'id="{i}"' in _page("research.html"), i
