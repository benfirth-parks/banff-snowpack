"""The compiled column model (ADR-545): the Python reference's numbers to the last bit, or the Python version."""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import numpy as np
import pytest

from snowagent.lab.agents import column as cm
from snowagent.lab.agents import fastcol
from snowagent.lab.agents import process as pr
from snowagent.lab.agents.story import StoryExt
from snowagent.lab.genome import default_genome, load_genome
from snowagent.lab.schemas.benchmark import VisibleLayer, VisiblePit

REPO = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("check_fastcol", REPO / "scripts" / "check_fastcol.py")
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

needs_library = pytest.mark.skipif(fastcol.library() is None, reason="no C compiler here")


def _wx(seed: int, hours: int = 700, sensor: bool = False) -> cm.Forcing:
    """A made-up winter month with storms, rain, thaws and clear nights."""
    r = np.random.default_rng(seed)
    t = np.arange(1, hours + 1) - float(hours)
    day, slow = np.sin(2 * np.pi * t / 24), np.sin(2 * np.pi * t / 400 + seed)
    ta = -5 + 7 * slow + 5 * day + r.normal(0, 1.5, hours)
    hs = None
    if sensor:
        hs = np.clip(np.linspace(0.4, 1.8, hours) + r.normal(0, 0.03, hours), 0, None)
        hs[r.random(hours) < 0.1] = np.nan
    return cm.Forcing(t=t, ta=ta, rh=r.uniform(0.4, 1.0, hours), vw=r.gamma(2.0, 1.0, hours),
                      sw=np.clip(500 * day, 0, None), lw=230 + 25 * slow + r.normal(0, 15, hours),
                      psum=np.where(r.random(hours) < 0.15, r.gamma(1.0, 1.5, hours), 0.0),
                      measured=np.arange(hours) < hours - 48, hs=hs, gauge=np.arange(hours) < hours // 2,
                      gauge_factor=1.2)


def _pit(t_rel_h: float = -600.0) -> VisiblePit:
    rows = [(0.0, 0.2, "PP", "DF", 1.0), (0.2, 0.21, "SH", None, 1.0), (0.21, 0.5, "RG", "FCxr", 3.0),
            (0.5, 0.53, "MFcr", None, 4.5), (0.53, 0.8, "FCxr", "DHcp", 2.5), (0.8, 0.9, "MF", None, 5.0),
            (0.9, 1.1, "DHch", "FC", 2.0)]
    lays = [VisibleLayer(top_depth_m=a, bottom_depth_m=b, grain_primary=g, grain_secondary=g2, hardness_index=h)
            for a, b, g, g2, h in rows]
    return VisiblePit(pit_key="pit_01", t_rel_h=t_rel_h, day_of_year=20, season_offset=0, available_rel_h=t_rel_h,
                      availability_assumption="observed_at", snow_depth_m=1.1, layers=lays)


def _both(genome, wx, pit):
    process = genome.family.value != "column"
    g = pr.genes_of(genome) if process else dict(genome.genes)

    def ext():
        return pr.ProcessExt(g) if process else cm.ColumnExt()

    *_, (col, notes, _i) = cm.run_hours(wx, pit, g, ext(), "BOW", 0.0)
    e = ext()
    return (col, notes), fastcol.run(cm.begin_run(wx, pit, g, e, "BOW"), g, e, 0.0)


def test_the_compiled_copy_was_checked_against_todays_rules():
    """Fails when a rule of the column model was edited: match fastcol.c, run scripts/check_fastcol.py, then set
    REFERENCE_SHA to the value shown. Until then the lab runs the Python version, with the right answers."""
    assert fastcol.reference_sha() == fastcol.REFERENCE_SHA


@needs_library
@pytest.mark.parametrize("sensor", [False, True])
@pytest.mark.parametrize("start", ["pit", "season"])
def test_the_main_model_is_identical(sensor, start):
    genome = load_genome(REPO / "config" / "site_main_model.json")
    ref, fast = _both(genome, _wx(3, sensor=sensor), _pit() if start == "pit" else None)
    assert fast is not None and fastcol.same(ref, fast) == ""
    assert len(ref[0]) > 10  # there is a snowpack to compare
    if start == "pit":  # and the observer's second types are still in it (ADR-504)
        assert any(ref[0].code2) and cm.element_second(ref[0]) == cm.element_second(fast[0])


@needs_library
def test_random_genomes_are_identical():
    rng = np.random.default_rng(5)
    for k in range(24):
        genome = check.random_genome(rng, ("process_settle", "process_melt", "column")[k % 3])
        ref, fast = _both(genome, _wx(k, hours=400, sensor=k % 4 == 0), _pit(-300.0) if k % 2 else None)
        assert fast is not None and fastcol.same(ref, fast) == "", (k, genome.genes)


@needs_library
def test_a_changed_rule_runs_the_python_version(monkeypatch):
    g = pr.genes_of(load_genome(REPO / "config" / "site_main_model.json"))
    assert fastcol.handles(pr.ProcessExt(g))
    kept = cm._settle

    def _settle(g, col):
        kept(g, col)

    with monkeypatch.context() as m:
        m.setattr(cm, "_settle", _settle)
        assert not fastcol.handles(pr.ProcessExt(g))
    assert fastcol.handles(pr.ProcessExt(g))


def test_other_families_and_the_off_switch_run_the_python_version(monkeypatch):
    class Mine(pr.ProcessExt):
        pass

    g = pr.genes_of(default_genome("process"))
    assert not fastcol.handles(Mine(g))
    assert not fastcol.handles(object.__new__(StoryExt))
    monkeypatch.setenv("SNOWAGENT_FASTCOL", "off")
    assert not fastcol.handles(pr.ProcessExt(g))


@needs_library
def test_weather_with_a_gap_is_left_to_the_python_version():
    g = pr.genes_of(default_genome("process"))
    wx = _wx(1, hours=100)
    wx.rh[50] = math.nan
    e = pr.ProcessExt(g)
    assert fastcol.run(cm.begin_run(wx, None, g, e, "BOW"), g, e, 0.0) is None


@needs_library
def test_a_library_that_differs_on_this_computer_is_not_used(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setattr(fastcol, "same", lambda a, b: "dz")
    fastcol.library.cache_clear()
    try:
        assert fastcol.library() is None
        assert not list(tmp_path.rglob("*.proved"))
    finally:
        fastcol.library.cache_clear()


def test_no_compiler_means_the_python_version(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.setenv("CC", "no-such-compiler")
    fastcol.library.cache_clear()
    try:
        assert fastcol.library() is None
        assert not fastcol.handles(cm.ColumnExt())
    finally:
        fastcol.library.cache_clear()


def _columns(genome, wx, pit, hours):
    process = genome.family.value != "column"
    g = pr.genes_of(genome) if process else dict(genome.genes)

    def new_ext():
        return pr.ProcessExt(g) if process else cm.ColumnExt()

    depth, cols = fastcol.run_at(wx, pit, g, new_ext, "BOW", 0.0, hours)
    return depth, list(cols)


@needs_library
@pytest.mark.parametrize("start", ["pit", "season"])
def test_reading_a_run_on_the_way_is_identical(start, monkeypatch):
    """ADR-750: the regional map reads the depth every hour and the column at chosen hours; every hour is compared."""
    genome = load_genome(REPO / "config" / "site_main_model.json")
    wx, pit = _wx(3, sensor=start == "pit"), _pit() if start == "pit" else None
    hours = range(-2, len(wx.t) + 5)  # hours outside the run are left out
    real, ran = fastcol.run, []
    monkeypatch.setattr(fastcol, "run", lambda *a, **k: ran.append(real(*a, **k)) or ran[-1])
    fast_depth, fast = _columns(genome, wx, pit, hours)
    assert len(ran) == 1 and ran[0] is not None  # the compiled version did it
    monkeypatch.setenv("SNOWAGENT_FASTCOL", "off")
    depth, cols = _columns(genome, wx, pit, hours)
    assert len(ran) == 1  # and here the Python version
    assert np.array_equal(depth, fast_depth, equal_nan=True) and [i for _, i in cols] == [i for _, i in fast]
    assert len(cols) == np.isfinite(depth).sum() > 500
    assert all(fastcol.same((a, 0), (b, 0)) == "" for (a, _), (b, _) in zip(cols, fast, strict=True))


@needs_library
def test_reading_a_run_does_not_change_it():
    g = pr.genes_of(load_genome(REPO / "config" / "site_main_model.json"))
    wx = _wx(4)
    plain, tracked = (fastcol.run(cm.begin_run(wx, None, g, e, "BOW"), g, e, 0.0, track=t)
                      for e, t in ((pr.ProcessExt(g), None), (pr.ProcessExt(g), fastcol.Track([0, 100, 699]))))
    assert fastcol.same(plain, tracked) == ""


def test_reading_a_run_with_a_weather_gap_uses_the_python_version():
    g = pr.genes_of(default_genome("process"))
    wx = _wx(1, hours=100)
    wx.psum[:] = 0.0
    wx.rh[50] = math.nan  # no snow yet: the Python version steps over it
    depth, cols = fastcol.run_at(wx, None, g, lambda: pr.ProcessExt(g), "BOW", 0.0, [99])
    assert np.isfinite(depth).all() and [i for _, i in cols] == [99]
