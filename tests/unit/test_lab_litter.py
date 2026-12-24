"""Needles and dirt darkening the snow near trees (ADR-615): off by default, separate from the clean-snow albedo."""

from __future__ import annotations

import numpy as np
import pytest

from snowagent.lab.agents import column as cm
from snowagent.lab.agents import fastcol
from snowagent.lab.agents import process as pr
from snowagent.lab.genome import default_genome


def _wx(snow_at: tuple[int, ...] = (), warm_from: int = 10_000, hours: int = 1500) -> cm.Forcing:
    """300 mm of snow in the first days, then dry sunny weather, with small storms and a thaw on request."""
    t = np.arange(1, hours + 1) - float(hours)
    psum = np.where(np.arange(hours) < 100, 3.0, 0.0)
    for h in snow_at:
        psum[h] = 15.0
    ta = np.where(np.arange(hours) < warm_from, -8.0, 4.0)
    return cm.Forcing(t=t, ta=ta, rh=np.full(hours, 0.6), vw=np.full(hours, 2.0),
                      sw=np.clip(500 * np.sin(2 * np.pi * t / 24), 0, None), lw=np.full(hours, 260.0), psum=psum,
                      measured=np.ones(hours, dtype=bool), hs=None, gauge=np.zeros(hours, dtype=bool))


def _run(monkeypatch, wx: cm.Forcing, **genes) -> tuple[list[float], dict]:
    """The albedo of every hour with snow, and the run's notes."""
    seen: list[float] = []
    real = cm._surface_temperature

    def spy(g, col, ta, vw, sw, lw, albedo):
        seen.append(albedo)
        return real(g, col, ta, vw, sw, lw, albedo)

    monkeypatch.setattr(cm, "_surface_temperature", spy)
    g = pr.genes_of(default_genome("process")) | genes
    for _, _notes, i in cm.run_hours(wx, None, g, pr.ProcessExt(g), "BOW", 0.0):
        if i < 0:
            break
    monkeypatch.setattr(cm, "_surface_temperature", real)
    return seen, dict(_notes)


def test_off_by_default_and_the_side_settings_do_nothing_alone(monkeypatch):
    base = _run(monkeypatch, _wx((600,), 1000))
    assert pr.genes_of(default_genome("process"))["proc_lit_rate"] == 0.0
    assert _run(monkeypatch, _wx((600,), 1000), proc_lit_effect=2.0, proc_lit_resurface="off") == base


def test_litter_darkens_dry_snow_day_by_day_and_new_snow_covers_it(monkeypatch):
    wx = _wx((600,))
    clean, dirty = (np.array(_run(monkeypatch, wx, proc_lit_rate=r)[0]) for r in (0.0, 0.006))
    gap = clean - dirty
    # the last flake falls in hour 99: 500 hours of cover at 0.6% a day, each unit costing 0.5
    assert gap[599] - gap[99] == pytest.approx(0.5 * 0.006 * 500 / 24, abs=1e-9)
    assert gap[600] < 0.1 * gap[599]


def test_buried_litter_comes_back_with_melt_only_when_asked(monkeypatch):
    wx = _wx((600, 700, 800), 1000)
    on, off = (np.array(_run(monkeypatch, wx, proc_lit_rate=0.006, proc_lit_resurface=s)[0]) for s in ("on", "off"))
    assert (on <= off + 1e-12).all() and on[-1] < off[-1] - 0.005


def test_never_darker_than_litter_and_the_clean_value_replaces_old_snow(monkeypatch):
    dark = _run(monkeypatch, _wx(), proc_lit_rate=0.05, proc_lit_effect=3.0)[0]
    assert min(dark) == cm.LIT_ALBEDO
    g = pr.genes_of(default_genome("process"))
    clean = _run(monkeypatch, _wx(), proc_lit_clean_old=0.75)[0]
    assert clean[-1] == pytest.approx(0.75, abs=1e-3) and g["col_albedo_old"] < 0.75


@pytest.mark.skipif(fastcol.library() is None, reason="no C compiler here")
def test_the_compiled_copy_was_updated_with_the_rule():
    assert fastcol.reference_sha() == fastcol.REFERENCE_SHA
