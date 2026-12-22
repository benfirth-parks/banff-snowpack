"""The pit before the latest one (ADR-380): the start from the latest pit can take hidden state from the column run
from the previous pit, and that run can be a second opinion on grain type. Fixed and off by default, so saved
genomes keep their ids. Tested and not adopted; see docs/decisions.md.
"""

from __future__ import annotations

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents import process as pm  # noqa: E402
from snowagent.lab.agents.common import Lyr  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

GENES = ("col_pit2", "col_pit2_fac")


def _old():
    """Run from the previous pit, 2 m deep (bottom first): facets, half-faceted rounds, fragments."""
    c = colmod.Column.empty()
    c.append(1.0, 250.0, -2.0, "FC", "FC", fac=1.0, dhp=0.4, rnd=0.2, new=False)
    c.append(0.5, 250.0, -5.0, "RG", "RG", fac=0.6, rnd=1.0, new=False)
    c.append(0.5, 100.0, -8.0, "DF", "DF", age=30.0, rnd=0.05)
    c.gbar[:] = [12.0, 8.0, 20.0]
    return c


def _start():
    """Start column from the latest pit, 1 m deep (bottom first): rounds, facets, rounds, fragments."""
    c = colmod.Column.empty()
    c.append(0.25, 75.0, -1.0, "RG", "RG", rnd=1.0, new=False)
    c.append(0.25, 75.0, -2.0, "FC", "FC", fac=1.0, new=False)
    c.append(0.25, 75.0, -4.0, "RG", "RG", rnd=1.0, new=False)
    c.append(0.25, 40.0, -6.0, "DF", "DF", age=48.0, new=False)
    return c


def test_off_by_default_and_ids_unchanged():
    g = default_genome(AgentFamily.process_settle)
    assert g.genes["col_pit2"] == "off" and g.genes["col_pit2_fac"] == 0.0
    legacy = make_genome(AgentFamily.process_settle, {k: v for k, v in g.genes.items() if k not in GENES})
    assert legacy.genome_hash == g.genome_hash


def test_state_is_carried_at_the_same_relative_height_and_the_pit_is_not_changed():
    col, before = _start(), _start()
    n = colmod.carry_state(col, _old(), has_temps=True, w=0.5)
    assert n == 1  # the lowest rounds lie where the previous pit's run has facets
    assert col.cls == before.cls and col.code == before.code
    assert (col.dz == before.dz).all() and (col.ice == before.ice).all() and (col.T == before.T).all()
    assert list(col.gbar) == [12.0, 12.0, 8.0, 20.0]
    assert list(col.fac[[0, 2, 3]]) == [0.5, 0.3, 0.0]  # half of 1 (facets there), of 0.6, of 0
    assert col.fac[1] == 1.0 and col.dhp[1] == 0.4 and col.rnd[1] == 0.2  # facets in both: progress carries on
    assert col.age[3] == 30.0 and col.rnd[3] == 0.05  # fragments in both


def test_no_weight_carries_no_faceting_and_a_pit_without_temperatures_takes_the_runs():
    col = _start()
    colmod.carry_state(col, _old(), has_temps=False, w=0.0)
    assert list(col.fac) == [0.0, 1.0, 0.0, 0.0]
    assert list(col.T) == [-2.0, -2.0, -5.0, -8.0]


def test_vote_draws_rounding_facets_that_are_not_weak_layers(monkeypatch):
    monkeypatch.setattr(pm.cm, "previous_pit_column", lambda case, g, ext, to: _old())
    g = default_genome(AgentFamily.process_settle).genes

    class Case:
        horizon_hours = 72.0

    def layers():
        return [Lyr(top=0.0, bottom=0.5, grain="RG", prob=0.55), Lyr(top=0.5, bottom=1.0, grain="RG", prob=0.55)]

    ly = layers()
    assert pm.previous_pit_opinion(Case(), g, ly, 1.0, 0.5) == 1
    assert [x.grain for x in ly] == ["RG", "FCxr"] and ly[1].prob == 0.55 and ly[1].extra["not_weak"]
    ly = layers()  # those facets were in the previous pit (not new), so they still count
    assert pm.previous_pit_opinion(Case(), g, ly, 1.0, 0.5, observed_only=True) == 1
    old = _old()
    old.new[0] = True
    monkeypatch.setattr(pm.cm, "previous_pit_column", lambda case, g, ext, to: old)
    assert pm.previous_pit_opinion(Case(), g, layers(), 1.0, 0.5, observed_only=True) == 0
