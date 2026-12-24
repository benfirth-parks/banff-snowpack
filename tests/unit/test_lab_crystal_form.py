"""ADR-645: new-snow crystals guessed from the cloud temperature (off by default)."""

import numpy as np
import pytest

from snowagent.lab.agents import column as cm
from snowagent.lab.agents.process import genes_of
from snowagent.lab.genome import default_genome
from snowagent.lab.schemas.genome import AgentFamily


def _genes(**kw):
    return genes_of(default_genome(AgentFamily.process_settle)) | kw


def _two(form=(-1.0, 1.0), cls="PP", fac=0.0):
    c = cm.Column.empty()
    for f in form:
        c.append(0.05, 5.0, -8.0, cls, cls, form=f, fac=fac)
    return c


@pytest.mark.parametrize("cloud, form", [(-15.0, 1.0), (-12.0, 1.0), (-18.0, 1.0), (-11.0, 0.0), (-19.0, 0.0),
                                         (-10.0, -1.0), (-5.0, -1.0), (-30.0, -1.0)])
def test_form_follows_the_cloud_temperature(cloud, form):
    assert cm.crystal_form(cloud + 7.0, 7.0) == pytest.approx(form)


def test_off_by_default_and_branched_snow_settles_faster_when_on():
    g = _genes()
    assert g["col_crystal_settle"] == g["col_crystal_facet"] == 0.0
    a, b = _two((0.0, 0.0)), _two()
    cm._settle(g, a)
    cm._settle(g, b)
    assert (a.dz == b.dz).all()
    c = _two()
    cm._settle(g | {"col_crystal_settle": 0.3}, c)
    assert c.dz[0] > a.dz[0] and c.dz[1] < a.dz[1]


def test_plain_crystals_become_facets_with_less_progress():
    c = _two(cls="DF", fac=0.9)
    dry, tf = np.ones(2, dtype=bool), np.ones(2)
    cm.grain_changes(_genes(col_crystal_facet=0.3), c, dry, tf)
    assert c.cls == ["FC", "DF"]


def test_merging_mixes_the_crystals_by_mass():
    c = _two()
    c.ice[1] = 15.0
    c.merge(0)
    assert c.form[0] == pytest.approx(0.5)
