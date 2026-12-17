"""Small pit surface hoar starts as facets (ADR-171): ``proc_sw_pitsh = facets`` turns the start pit's surface hoar
with grains smaller than ``proc_pitsh_min_mm`` into facets; large hoar and hoar without a size stay. Fixed and off by
default, so every saved process genome loads and predicts as before."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents.process import ProcessExt, genes_of, small_hoar_to_facets  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def _ly(top, bot, grain, size=None, size_max=None):
    return SimpleNamespace(top_depth_m=top, bottom_depth_m=bot, grain_primary=grain, grain_size_mm=size,
                           grain_size_max_mm=size_max)


def _pit(size=None, size_max=None):
    """1 m of snow: rounded grains, a 1 cm hoar layer 30-31 cm down, rounded grains below."""
    return SimpleNamespace(snow_depth_m=1.0, layers=[_ly(0.0, 0.30, "RG"), _ly(0.30, 0.31, "SH", size, size_max),
                                                     _ly(0.31, 1.0, "RG")])


def _column():
    """The column ``_start_from_pit`` would build (bottom first): 69 cm RG, 1 cm SH, 30 cm RG."""
    c = colmod.Column.empty()
    c.append(0.69, 0.69 * 250, -3.0, "RG", "RG", hard0=3.0, rho0=250.0, new=False)
    c.append(0.01, 0.01 * 100, -5.0, "SH", "SH", hard0=1.0, rho0=100.0, new=False)
    c.append(0.30, 0.30 * 200, -8.0, "RG", "RG", hard0=2.0, rho0=200.0, new=False)
    return c


def test_off_by_default_and_ids_unchanged():
    g = default_genome(AgentFamily.process)
    assert g.genes["proc_sw_pitsh"] == "off"
    legacy = make_genome(AgentFamily.process, {k: v for k, v in g.genes.items()
                                               if k not in ("proc_sw_pitsh", "proc_pitsh_min_mm")})
    assert legacy.genome_hash == g.genome_hash
    c = _column()
    gg = genes_of(g)
    ProcessExt(gg).start(gg, c, _pit(3.0))
    assert list(c.cls) == ["RG", "SH", "RG"]


def test_small_hoar_starts_as_facets_with_its_hardness():
    g = genes_of(make_genome(AgentFamily.process, dict(default_genome(AgentFamily.process).genes)
                             | {"proc_sw_pitsh": "facets", "proc_pitsh_min_mm": 6.0}))
    c = _column()
    ProcessExt(g).start(g, c, _pit(3.0))
    assert list(c.cls) == ["RG", "FC", "RG"] and c.hard0[1] == 1.0 and c.fac[1] == 1.0


def test_large_or_unsized_hoar_stays_and_max_size_is_used_when_alone():
    c = _column()
    assert small_hoar_to_facets(c, _pit(8.0), 6.0) == 0 and c.cls[1] == "SH"
    c = _column()
    assert small_hoar_to_facets(c, _pit(None), 6.0) == 0 and c.cls[1] == "SH"
    c = _column()
    assert small_hoar_to_facets(c, _pit(None, 4.0), 6.0) == 1 and c.cls[1] == "FC"


def test_keep_deep_small_hoar_stays_hoar_adr238():
    # hoar top 30 cm down: kept when the keep depth is shallower, converted when it is deeper or 0 (off)
    c = _column()
    assert small_hoar_to_facets(c, _pit(3.0), 6.0, keep_deep_m=0.2) == 0 and c.cls[1] == "SH"
    c = _column()
    assert small_hoar_to_facets(c, _pit(3.0), 6.0, keep_deep_m=0.5) == 1 and c.cls[1] == "FC"
    c = _column()
    assert small_hoar_to_facets(c, _pit(3.0), 6.0, keep_deep_m=0.0) == 1 and c.cls[1] == "FC"


def test_keep_deep_default_keeps_ids():
    g = default_genome(AgentFamily.process)
    assert g.genes["proc_pitsh_keep_deep_m"] == 0.0
    legacy = make_genome(AgentFamily.process, {k: v for k, v in g.genes.items() if k != "proc_pitsh_keep_deep_m"})
    assert legacy.genome_hash == g.genome_hash
