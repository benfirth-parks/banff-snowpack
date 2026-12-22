"""Second opinion from the weather-driven column (ADR-278; first tried 19 Dec on a branch): with a start pit, pit-run layers of rounded grains (and,
by mode, fragments and melt forms) that the same model run on weather alone has faceted are drawn as facets, with
their presence capped below the weak-layer line. Fixed and off by default, so saved genomes keep their ids.
"""

from __future__ import annotations

import pytest

pytest.importorskip(
    "pyarrow", reason="lab extra not installed (pip install -e '.[lab]')"
)

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents import process as pm  # noqa: E402
from snowagent.lab.agents.common import Lyr  # noqa: E402
from snowagent.lab.competition import runner  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

GENES = ("proc_pit_second", "proc_pit_second_frac", "proc_pit_second_prob")


def _weather_column():
    """Weather-only column, 2 m deep (bottom first): 1 m facets, 1 m rounded grains above."""
    c = colmod.Column.empty()
    c.append(1.0, 250.0, -2.0, "FC", "FC")
    c.append(1.0, 250.0, -6.0, "RG", "RG")
    return c


def _layers():
    """Pit-run layers, 1 m deep (surface first): RG on top half, RG / MFcr / DF in the lower half."""
    return [
        Lyr(top=0.0, bottom=0.5, grain="RG", prob=0.55),
        Lyr(top=0.5, bottom=0.7, grain="RG", prob=0.55),
        Lyr(top=0.7, bottom=0.75, grain="MFcr", prob=0.55),
        Lyr(top=0.75, bottom=1.0, grain="DF", prob=0.55),
    ]


@pytest.fixture
def weather_only(monkeypatch):
    monkeypatch.setattr(runner, "without_pits", lambda case: case)
    monkeypatch.setattr(
        pm.cm, "simulate", lambda case, g, ext=None: (_weather_column(), {})
    )


def test_off_by_default_and_ids_unchanged():
    g = default_genome(AgentFamily.process)
    assert g.genes["proc_pit_second"] == "off"
    legacy = make_genome(
        AgentFamily.process, {k: v for k, v in g.genes.items() if k not in GENES}
    )
    assert legacy.genome_hash == g.genome_hash


def test_rounds_under_weather_facets_become_facets_below_the_weak_layer_line(
    weather_only,
):
    ly = _layers()
    n = pm.second_opinion(None, {}, ly, 1.0, "rg", 0.5, 0.45)
    assert n == 1
    assert [x.grain for x in ly] == ["RG", "FC", "MFcr", "DF"]
    assert ly[1].prob == 0.45 and ly[1].extra["second_opinion"] and ly[0].prob == 0.55


def test_mode_rgdf_adds_fragments_and_crusts_never_change(weather_only):
    ly = _layers()
    assert pm.second_opinion(None, {}, ly, 1.0, "rgdfmf", 0.5) == 2
    assert [x.grain for x in ly] == ["RG", "FC", "MFcr", "FC"] and ly[
        1
    ].prob == 0.55  # prob 0: unchanged


def test_share_of_facets_must_reach_frac(weather_only):
    ly = [
        Lyr(top=0.4, bottom=0.6, grain="RG")
    ]  # half its relative depth over weather-only facets
    assert pm.second_opinion(None, {}, ly, 1.0, "rg", 0.75) == 0 and ly[0].grain == "RG"
    assert pm.second_opinion(None, {}, ly, 1.0, "rg", 0.5) == 1 and ly[0].grain == "FC"


def test_keep_mode_draws_rounding_facets_that_are_not_a_weak_layer(weather_only):
    """ADR-278: the relabelled layer keeps its presence, is drawn FCxr and is classed as ordinary snow."""
    from snowagent.lab.schemas.profile import CriticalClass

    ly = _layers()
    assert pm.second_opinion(None, {}, ly, 1.0, "rgdfmf", 0.5, 0.45, keep=True) == 2
    assert [x.grain for x in ly] == ["RG", "FCxr", "MFcr", "FCxr"]
    assert (
        ly[1].prob == 0.55
        and ly[1].extra["not_weak"]
        and ly[1].critical == CriticalClass.other
    )
    assert (
        Lyr(top=0.0, bottom=0.1, grain="FCxr").critical == CriticalClass.facets
    )  # an ordinary FCxr layer still is
