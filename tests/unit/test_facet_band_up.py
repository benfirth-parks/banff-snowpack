"""ADR-259: the faceted band reaching up into the snow above (reported profile only)."""
from snowagent.lab.agents.column import Column, facet_band_up


def _col(layers):
    col = Column.empty()
    for dz, c in layers:  # ground first
        col.append(dz, dz * 200.0, -5.0, c, c)
    return col


def test_off_by_default_and_reaches_only_through_fragments_and_rounds():
    col = _col([(0.10, "FC"), (0.01, "DF"), (0.02, "RG"), (0.05, "DF"), (0.01, "MFcr"), (0.01, "DF")])
    assert not facet_band_up(col, 0.0).any()
    up = facet_band_up(col, 0.03)
    assert up.tolist() == [False, True, True, False, False, False]  # the crust stops the band; the 5 cm element is too far
