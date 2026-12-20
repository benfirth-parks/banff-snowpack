"""ADR-257: weather-only facet layers get their own confidence (doubted facets held below the weak-layer line)."""
from __future__ import annotations

from snowagent.lab.agents import column as colmod
from snowagent.lab.agents.common import Lyr
from snowagent.lab.agents.process import facet_doubt


def _col(temps: list[float]) -> colmod.Column:
    """Ten 10 cm elements, bottom first, with the given temperatures (bottom first)."""
    c = colmod.Column.empty()
    for t in temps:
        c.append(0.1, 25.0, t, "FC", "FC")
    return c


def _layers() -> list[Lyr]:
    return [Lyr(0.0, 0.2, "RG", 2.0, prob=0.55), Lyr(0.2, 0.4, "FC", 2.0, prob=0.55),
            Lyr(0.4, 0.6, "RG", 3.0, prob=0.55), Lyr(0.6, 0.8, "FC", 3.0, prob=0.55),
            Lyr(0.8, 1.0, "DH", 2.0, prob=0.55)]


def test_only_facets_on_rounds_are_doubted_in_cold_midwinter():
    layers = _layers()
    n = facet_doubt(layers, _col([-5.0] * 10), valid_doy=30.0, p_low=0.45)
    assert n == 1
    assert [ly.prob for ly in layers] == [0.55, 0.45, 0.55, 0.55, 0.55]  # FC on RG; FC on DH and basal DH kept


def test_april_doubts_every_facet_and_depth_hoar_layer_but_not_rounds():
    layers = _layers()
    assert facet_doubt(layers, _col([-5.0] * 10), valid_doy=100.0, p_low=0.45) == 3
    assert [ly.prob for ly in layers] == [0.55, 0.45, 0.55, 0.45, 0.45]


def test_near_zero_snow_is_doubted_and_lower_presences_are_kept():
    layers = _layers()
    layers[4].prob = 0.3
    temps = [-0.2] * 2 + [-6.0] * 8  # bottom 20 cm (the DH) near 0 degC
    assert facet_doubt(layers, _col(temps), valid_doy=30.0, p_low=0.45) == 1  # FC on RG only; DH already low
    assert layers[4].prob == 0.3
