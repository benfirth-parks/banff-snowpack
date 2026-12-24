"""ADR-504: a start pit's second grain type can give a layer a head start; off by default."""

from types import SimpleNamespace

import pytest

from snowagent.lab.agents import column as cm


def _ly(first: str, second: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(grain_primary=first, grain_secondary=second)


def test_second_type_is_ignored_by_default():
    assert cm.mixed_start(_ly("RG", "FC"), "RG", (0.0, 0.0)) == (0.0, 0.0)
    assert cm.mixed_start(_ly("FC", "DH"), "FC", (0.0, 0.0)) == (1.0, 0.0)
    assert cm.mixed_start(_ly("DH", "FC"), "DH", (0.0, 0.0)) == (1.0, 1.0)


@pytest.mark.parametrize(("first", "second"), [("RG", "FC"), ("RG", "FCxr"), ("RGxf", None), ("RG", "RGxf")])
def test_rounds_written_with_facets_start_part_way_to_facets(first, second):
    assert cm.mixed_start(_ly(first, second), "RG", (0.5, 0.0)) == (0.5, 0.0)


def test_facets_written_with_depth_hoar_start_part_way_to_depth_hoar():
    assert cm.mixed_start(_ly("FC", "DH"), "FC", (0.0, 0.75)) == (1.0, 0.75)
    assert cm.mixed_start(_ly("FC", "DHcp"), "FC", (0.5, 2.0)) == (1.0, 0.99)  # never past the switch itself


def test_plain_layers_and_other_mixes_are_untouched():
    assert cm.mixed_start(_ly("RG"), "RG", (0.5, 0.5)) == (0.0, 0.0)
    assert cm.mixed_start(_ly("RG", "DF"), "RG", (0.5, 0.5)) == (0.0, 0.0)
    assert cm.mixed_start(_ly("FC", "RG"), "FC", (0.5, 0.5)) == (1.0, 0.0)
    assert cm.mixed_start(_ly("DF", "FC"), "DF", (0.5, 0.5)) == (0.0, 0.0)


def _col(rows) -> cm.Column:
    """A column of 5 cm elements, bottom first: rows of (class, fac, dhp, rnd)."""
    col = cm.Column.empty()
    for c, fac, dhp, rnd in rows:
        col.append(0.05, 0.05 * 250.0, -5.0, c, c, 2.0, 250.0, age=240.0, fac=fac, dhp=dhp, rnd=rnd, new=True)
    return col


def test_second_type_follows_the_progress_counters():
    col = _col([("DH", 3.0, 2.0, 0.0), ("DH", 3.0, 1.2, 0.0), ("FC", 3.0, 0.7, 0.0), ("FC", 3.0, 0.0, 0.0),
                ("FC", 3.0, 0.0, 0.8), ("FC", 1.2, 0.0, 0.0), ("RG", 0.6, 0.0, 1.0), ("RG", 0.1, 0.0, 1.0)])
    assert cm.element_second(col) == [None, "FC", "DH", None, "RG", "RG", "FC", None]


def test_a_layer_takes_a_second_type_only_when_half_of_it_has_one():
    from snowagent.lab.agents.common import Lyr, predicted_layer

    col = _col([("FC", 3.0, 0.0, 0.0), ("FC", 3.0, 0.0, 0.0), ("FC", 1.2, 0.0, 0.0), ("RG", 0.6, 0.0, 1.0)])
    hs = col.hs
    layers = [Lyr(top=0.0, bottom=0.05, grain="RG", hardness_index=2.0), Lyr(top=0.05, bottom=hs, grain="FC",
                                                                             hardness_index=2.0)]
    before = [(ly.top, ly.bottom, ly.grain, ly.hardness_index, ly.prob) for ly in layers]
    cm.mark_mixed(col, layers)
    assert [(ly.top, ly.bottom, ly.grain, ly.hardness_index, ly.prob) for ly in layers] == before  # nothing scored moves
    assert layers[0].extra.get("second") == "FC" and "second" not in layers[1].extra  # one third of the facets only
    assert predicted_layer(0, layers[0], 0.02, 0.5).grain_form == ["RG", "FC"]
    assert predicted_layer(1, layers[1], 0.02, 0.5).grain_form == ["FC"]


def test_start_pit_layers_keep_what_the_observer_wrote_until_the_model_changes_them():
    col = cm.Column.empty()
    for c, sec in (("DH", "FC"), ("FC", "DHcp"), ("FC", None), ("FC", "MF")):
        col.append(0.05, 12.5, -5.0, c, c, 2.0, 250.0, fac=1.0, dhp=0.0, new=False, code2=sec)
    assert cm.element_second(col) == ["FC", "DH", None, None]  # no mark from the counters, no odd pairs
    cm._set(col, 1, "DH")
    assert cm.element_second(col)[1] is None
    col.merge(0)
    assert len(col.code2) == len(col) == 3
