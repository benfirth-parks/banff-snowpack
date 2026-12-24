"""ADR-630: snow brightness from the grain type and wetness of the top snow. Fixed switches, off by default; lab only."""

from __future__ import annotations

import math

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as cm  # noqa: E402
from snowagent.lab.agents import fastcol  # noqa: E402
from snowagent.lab.agents import process as pr  # noqa: E402
from snowagent.lab.genome import default_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402

TABLE = {"col_albedo_mode": "table", "col_albedo_dry": 0.78, "col_albedo_melt": 0.55, "col_albedo_wet_drop": 0.05}
OPTICAL = {"col_albedo_mode": "optical", "col_albedo_wet_drop": 0.05}


def _genes(**over):
    return pr.genes_of(default_genome(AgentFamily.process)) | over


def _col(*classes: str, dz: float = 0.03, water: float = 0.0) -> cm.Column:
    """Elements of 250 kg m-3 from the ground up."""
    col = cm.Column.empty(0)
    for c in classes:
        col.append(dz, dz * 250.0, -2.0, c, c, new=True)
    col.water[-1] = water
    return col


def _wx(days: int = 40) -> cm.Forcing:
    """A snowy day every ten, sunny afternoons a little above freezing between."""
    n = 24 * days
    hod, day = np.arange(n) % 24, np.arange(n) // 24
    noon, snow = (hod >= 10) & (hod <= 16), day % 10 == 0
    ta = np.where(snow, -8.0, np.where(noon, 2.0, -7.0))
    return cm.Forcing(t=np.arange(n, dtype=float), ta=ta, rh=np.full(n, 0.6), vw=np.full(n, 1.5),
                      sw=np.where(noon & ~snow, 500.0, 0.0), lw=np.full(n, 235.0), psum=np.where(snow, 1.5, 0.0),
                      measured=np.ones(n, bool), hs=None)


def test_off_by_default_the_brightness_follows_the_days_alone():
    g = _genes()
    want = g["col_albedo_old"] + (g["col_albedo_fresh"] - g["col_albedo_old"]) * math.exp(-1.0)
    for col in (_col("FC"), _col("MF", water=1.0)):
        assert cm.surface_albedo(g, col, 24.0 * g["col_albedo_decay_days"]) == pytest.approx(want)


@pytest.mark.parametrize("on", [TABLE, OPTICAL])
def test_melt_forms_are_darker_than_dry_grains_and_wet_snow_darker_still(on):
    g = _genes(**on)
    dry, melt = cm.surface_albedo(g, _col("FC"), 480.0), cm.surface_albedo(g, _col("MF"), 480.0)
    assert dry > melt
    assert cm.surface_albedo(g, _col("MF", water=1.0), 480.0) == pytest.approx(melt - 0.05)


def test_only_the_top_three_centimetres_count():
    g = _genes(**TABLE)
    assert cm.surface_albedo(g, _col("MF", "FC"), 1e6) == pytest.approx(0.78)
    thin = _col("MF", "FC")
    thin.dz[-1] = 0.01
    assert cm.surface_albedo(g, thin, 1e6) == pytest.approx((0.78 + 2 * 0.55) / 3)


def test_the_optical_formula_gives_the_published_range():
    fresh, old, melt = (cm.optical_albedo(d, 0.0) for d in (0.1, 0.4, 1.0))
    assert fresh == pytest.approx(0.857, abs=0.002) and old == pytest.approx(0.807, abs=0.002)
    assert melt == pytest.approx(0.749, abs=0.002)
    assert cm.optical_albedo(0.4, 60 * 24.0) < old


@pytest.mark.parametrize("on", [TABLE, OPTICAL])
def test_the_compiled_copy_agrees(on):
    if fastcol.library() is None:
        pytest.skip("no C compiler")
    g, wx = _genes(**on), _wx()
    ext = pr.ProcessExt(g)
    *_, (col, notes, _i) = cm.run_hours(wx, None, g, ext, "BOW", float(wx.t[-1]))
    e = pr.ProcessExt(g)
    fast = fastcol.run(cm.begin_run(wx, None, g, e, "BOW"), g, e, float(wx.t[-1]))
    assert notes["melt_mm"] > 0 and fast is not None and not fastcol.same((col, notes), fast)
