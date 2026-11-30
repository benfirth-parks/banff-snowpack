"""Process switches + settling (ADR-169): the column model's settling (compaction) settings evolve; at their defaults
the new family predicts exactly as process switches, so Carver Daniels can seed a run of it with every switch kept."""

from __future__ import annotations

import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import ProcessAgent, make_agent  # noqa: E402
from snowagent.lab.benchmark import builder  # noqa: E402
from snowagent.lab.benchmark.loader import case_dirs, load_visible_case, read_manifest  # noqa: E402
from snowagent.lab.genome import as_family, default_genome, make_genome, mutate, widen_seeds  # noqa: E402
from snowagent.lab.schemas.genome import STANDARD_FAMILIES, AgentFamily  # noqa: E402
from snowagent.lab.services import labels  # noqa: E402
from snowagent.lab.services.training import PRESETS  # noqa: E402
from snowagent.lab.settings import load_lab_config  # noqa: E402
from snowagent.lab.storage.paths import LabPaths  # noqa: E402
from tests.unit.lab_fixtures import write_synthetic_lab  # noqa: E402
from tests.unit.test_lab_benchmark import CONFIG  # noqa: E402

SETTLE_GENES = ("col_viscosity_mult", "col_destructive_mult", "col_max_density_kg_m3")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("settle")
    cfg = load_lab_config(CONFIG)
    paths = LabPaths(tmp / "lab")
    write_synthetic_lab(paths.root, tmp / "checkout", cfg)
    builder.build_cases(paths, cfg, tmp / "checkout", exclude_flagged=True)
    return [(d, read_manifest(d)) for d in case_dirs(paths)]


def _carver_like():
    """A process genome away from its defaults, with a weather switch on (which process_melt cannot carry)."""
    g = default_genome(AgentFamily.process)
    return make_genome(AgentFamily.process, g.genes | {"proc_sw_surface": "off", "proc_crust_boost_below": 3.0,
                                                       "snow_mult_goat": 1.11, "proc_sw_phase": "on",
                                                       "proc_phase_shift_k": 1.0}, label="carver-like")


def _layers(p):
    return [(ly.grain_form, round(ly.top_depth_m.p50, 6), round(ly.bottom_depth_m.p50, 6)) for ly in p.layers]


def test_process_settle_is_process_plus_the_settling_genes():
    settle, proc = default_genome(AgentFamily.process_settle), default_genome(AgentFamily.process)
    assert set(settle.genes) - set(proc.genes) == set(SETTLE_GENES)
    assert set(proc.genes) <= set(settle.genes)
    assert AgentFamily.process_settle not in STANDARD_FAMILIES
    assert isinstance(make_agent(settle), ProcessAgent)
    assert labels.evolution_of(["process_settle"]) == "process_settle"
    assert any(p.get("initial") == ["process_settle"] for p in PRESETS.values())


def test_carver_widens_with_its_weather_switches_and_predicts_exactly_as_before(built):
    carver = _carver_like()
    wide = as_family(carver, AgentFamily.process_settle)
    assert wide.family == AgentFamily.process_settle and wide.parents == [carver.genome_hash]
    assert all(wide.genes[k] == v for k, v in carver.genes.items())
    a, b = make_agent(carver), make_agent(wide)
    ok = 0
    for d, _m in built:
        case = load_visible_case(d)
        pa, pb = a.predict(case, seed=1), b.predict(case, seed=1)
        assert pa.status == pb.status
        if pa.status == "ok":
            ok += 1
            assert _layers(pa) == _layers(pb)
            assert pa.bulk_state.snow_depth_m.p50 == pytest.approx(pb.bulk_state.snow_depth_m.p50)
    assert ok


def test_stiffer_snow_settles_less(built):
    base = default_genome(AgentFamily.process_settle)
    stiff = make_genome(AgentFamily.process_settle, base.genes | {"col_viscosity_mult": 3.0,
                                                                  "col_destructive_mult": 0.3})
    deeper = 0
    for d, _m in built:
        case = load_visible_case(d)
        pa, pb = make_agent(base).predict(case, seed=1), make_agent(stiff).predict(case, seed=1)
        if pa.status == pb.status == "ok":
            assert pb.bulk_state.snow_depth_m.p50 >= pa.bulk_state.snow_depth_m.p50 - 1e-9
            deeper += pb.bulk_state.snow_depth_m.p50 > pa.bulk_state.snow_depth_m.p50 + 1e-6
    assert deeper


def test_mutation_moves_the_settling_genes_and_seeds_widen_for_a_settle_run():
    base = default_genome(AgentFamily.process_settle)
    moved = set()
    for s in range(40):
        child = mutate(base, 0.5, s)
        moved |= {k for k in SETTLE_GENES if child.genes[k] != base.genes[k]}
    assert moved == set(SETTLE_GENES)
    carver = _carver_like()
    assert widen_seeds([carver], [base])[0].family == AgentFamily.process_settle
    plain = default_genome(AgentFamily.process)  # weather switches off: it can join a process_melt run as before
    assert widen_seeds([plain], [default_genome(AgentFamily.process_melt)])[0].family == AgentFamily.process_melt
    assert widen_seeds([carver], [default_genome(AgentFamily.process)])[0] is carver
