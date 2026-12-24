"""Rimed new snow as a kind of its own (ADR-645): off by default, and each part acts only on new snow."""

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from snowagent.lab.agents import column as cm
from snowagent.lab.agents import fastcol
from snowagent.lab.agents import process as pr
from snowagent.lab.genome import default_genome

_spec = importlib.util.spec_from_file_location("fastcol_cases", Path(__file__).with_name("test_fastcol.py"))
made_up = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(made_up)
ON = {"col_rime": "on", "col_rime_density_mult": 1.3, "col_rime_settle_mult": 0.5, "col_rime_age_mult": 0.5}


def _run(extra: dict, pit=None, seed: int = 1):
    g = pr.genes_of(default_genome("process")) | extra
    *_, (col, _notes, _i) = cm.run_hours(made_up._wx(seed), pit, g, pr.ProcessExt(g), "BOW", 0.0)
    return col


def _graupel_pit():
    pit = made_up._pit()
    top = pit.layers[0].model_copy(update={"grain_primary": "PPgp"})
    return pit.model_copy(update={"layers": [top, *pit.layers[1:]]})


def test_share_by_air_temperature():
    assert cm.rime_share({}, np.array([-20.0, -8.5, -4.5, -0.5, 1.0])).tolist() == [0.0, 0.0, 0.5, 1.0, 1.0]
    assert cm.rime_share({"col_rime_flat": 0.3}, np.array([-20.0, 0.0])).tolist() == [0.3, 0.3]


def test_off_ignores_the_other_settings():
    pit = _graupel_pit()
    a, b = _run({}, pit), _run({**ON, "col_rime": "off"}, pit)
    assert not a.rime.any() and a.cls == b.cls
    assert np.array_equal(a.dz, b.dz) and np.array_equal(a.fac, b.fac)


def test_on_with_neutral_settings_only_records_the_share():
    a, b = _run({}), _run({"col_rime": "on"})
    assert np.array_equal(a.dz, b.dz) and a.cls == b.cls
    assert b.rime.max() > 0.0 and b.rime.min() >= 0.0 and b.rime.max() <= 1.0


def test_pace_applies_to_new_snow_only():
    col = cm.Column.empty()
    for c in ("RG", "DF", "PP"):
        col.append(0.05, 10.0, -5.0, c, c, rime=1.0)
    assert cm.rime_pace({"col_rime_age_mult": 0.5}, col).tolist() == [1.0, 0.5, 0.5]
    assert cm.rime_pace({}, col) is None


def test_start_pit_graupel_counts_as_rimed():
    pit = _graupel_pit()
    col = cm.Column.empty()
    cm._start_from_pit(col, pit, -5.0, 0.0)
    top = np.cumsum(col.dz) > col.hs - 0.2 + 1e-6
    assert (col.rime[top] == 1.0).all() and not col.rime[~top].any()


@pytest.mark.skipif(fastcol.library() is None, reason="no C compiler here")
@pytest.mark.parametrize("family", ["process", "column"])
def test_compiled_copy_agrees(family):
    genome = default_genome(family)
    genome = genome.model_copy(update={"genes": {**genome.genes, **ON}})
    for seed in (1, 2):
        for pit in (None, made_up._pit()):
            slow, fast = made_up._both(genome, made_up._wx(seed), pit)
            assert fast is not None and fastcol.same(slow, fast) == ""
