"""How a start pit's measured temperatures and densities set the column's start (ADR-401): by default the readings
are used as before; ``col_pit_temp_use`` and ``col_pit_rho_use`` can ignore them or use them more fully. Fixed and
neutral by default, so every saved genome loads and predicts as before."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip(
    "pyarrow", reason="lab extra not installed (pip install -e '.[lab]')"
)

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

GENES = ("col_pit_temp_use", "col_pit_rho_use")


def _ly(top, bot, grain, hard, rho=None):
    return SimpleNamespace(
        top_depth_m=top,
        bottom_depth_m=bot,
        grain_primary=grain,
        hardness_index=hard,
        density_kg_m3=rho,
    )


def _pit():
    """1 m of snow, four layers; densities measured in the top two (both 20% lighter than their hardness suggests);
    temperatures read down to 60 cm only."""
    g1, g2 = colmod.density_from_hardness(2.0), colmod.density_from_hardness(3.0)
    return SimpleNamespace(
        snow_depth_m=1.0,
        layers=[
            _ly(0.0, 0.2, "RG", 2.0, 0.8 * g1),
            _ly(0.2, 0.5, "RG", 3.0, 0.8 * g2),
            _ly(0.5, 0.8, "FC", 3.0),
            _ly(0.8, 1.0, "DH", 2.0),
        ],
        temperatures=[
            SimpleNamespace(depth_m=d, temperature_c=t)
            for d, t in ((0.0, -12.0), (0.2, -8.0), (0.4, -6.0), (0.6, -4.0))
        ],
    )


def _start(**genes):
    c = colmod.Column.empty()
    colmod._start_from_pit(c, _pit(), -10.0, 0.0, genes)
    return c


def test_defaults_are_neutral_and_ids_unchanged():
    g = default_genome(AgentFamily.process_settle)
    assert (
        g.genes["col_pit_temp_use"] == "measured"
        and g.genes["col_pit_rho_use"] == "measured"
    )
    legacy = make_genome(
        AgentFamily.process_settle, {k: v for k, v in g.genes.items() if k not in GENES}
    )
    assert legacy.genome_hash == g.genome_hash
    a, b = _start(), _start(col_pit_temp_use="measured", col_pit_rho_use="measured")
    assert np.allclose(a.T, b.T) and np.allclose(a.rho, b.rho)


def test_measured_readings_set_the_start():
    c = _start()
    g1, g3 = colmod.density_from_hardness(2.0), colmod.density_from_hardness(3.0)
    assert c.rho[-1] == pytest.approx(0.8 * g1) and c.rho[0] == pytest.approx(
        g1
    )  # measured top, guessed base
    assert c.T[-1] < -8.0 and c.T[0] == pytest.approx(
        -4.0
    )  # below the deepest reading: that reading
    assert c.rho[np.argmin(np.abs(np.cumsum(c.dz) - 0.35))] == pytest.approx(
        g3
    )  # unmeasured facets


def test_temperature_off_and_anchored():
    off, anc, meas = (
        _start(col_pit_temp_use="off"),
        _start(col_pit_temp_use="anchored"),
        _start(),
    )
    assert off.T[0] > -1.0 and off.T[-1] == pytest.approx(
        -10.0, abs=1.0
    )  # straight line, ground to air
    assert (
        -1.0 < anc.T[0] <= 0.0
    )  # carried on to the ground along the 10 K/m of the deepest readings
    top = np.cumsum(anc.dz) > 0.45
    assert np.allclose(anc.T[top], meas.T[top])  # the measured part is untouched


def test_density_off_and_calibrated():
    off, cal, meas = (
        _start(col_pit_rho_use="off"),
        _start(col_pit_rho_use="calib"),
        _start(),
    )
    assert off.rho[-1] == pytest.approx(colmod.density_from_hardness(2.0))
    assert cal.rho[-1] == pytest.approx(
        meas.rho[-1]
    )  # measured layers keep their measurement
    assert cal.rho[0] == pytest.approx(
        0.8 * meas.rho[0]
    )  # unmeasured layers take the pit's own ratio
