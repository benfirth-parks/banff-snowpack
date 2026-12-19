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

SETTLE_GENES = ("col_viscosity_mult", "col_destructive_mult", "col_max_density_kg_m3", "col_facet_visc_mult",
                "col_facet_visc_cold", "col_pit_visc_mult", "col_pit_destructive_mult",
                "col_facet_visc_scope")
EVOLVING = SETTLE_GENES[:3]  # the facet settling genes (ADR-179) are fixed: set per run, never mutated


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
    assert moved == set(EVOLVING)
    carver = _carver_like()
    assert widen_seeds([carver], [base])[0].family == AgentFamily.process_settle
    plain = default_genome(AgentFamily.process)  # weather switches off: it can join a process_melt run as before
    assert widen_seeds([plain], [default_genome(AgentFamily.process_melt)])[0].family == AgentFamily.process_melt
    assert widen_seeds([carver], [default_genome(AgentFamily.process)])[0] is carver


def test_facet_settling_genes_at_their_defaults_keep_genome_ids():
    base = default_genome(AgentFamily.process_settle)
    without = {k: v for k, v in base.genes.items() if k not in SETTLE_GENES[3:]}
    same = make_genome(AgentFamily.process_settle, without)
    assert same.genome_hash == base.genome_hash
    stiff = make_genome(AgentFamily.process_settle, base.genes | {"col_facet_visc_mult": 3.0})
    assert stiff.genome_hash != base.genome_hash


def test_stiffer_facets_settle_less_and_leave_other_snow_alone():
    import numpy as np

    from snowagent.lab.agents import column

    g = {"col_viscosity_mult": 1.0, "col_destructive_mult": 1.0, "col_max_density_kg_m3": 550.0}

    def run(extra):
        col = column.Column.empty()
        for cls_ in ("RG", "FC", "DH", "RG"):
            col.append(0.2, 0.2 * 200.0, -8.0, cls_, cls_, new=False)
        for _ in range(240):
            column._settle(g | extra, col)
        return np.array(col.dz)

    plain, stiff, cold = run({}), run({"col_facet_visc_mult": 3.0}), run({"col_facet_visc_mult": 3.0,
                                                                            "col_facet_visc_cold": 0.1})
    assert np.allclose(run({"col_facet_visc_mult": 1.0, "col_facet_visc_cold": 0.0}), plain)
    assert stiff[1] > plain[1] and stiff[2] > plain[2]  # facets and depth hoar settle less
    assert cold[1] > stiff[1] and cold[2] > stiff[2]  # and less still when cold
    assert stiff[0] == pytest.approx(plain[0]) and stiff[3] == pytest.approx(plain[3])


def test_pit_snow_can_settle_more_slowly_and_new_snow_is_untouched():
    import numpy as np

    from snowagent.lab.agents import column

    g = {"col_viscosity_mult": 1.0, "col_destructive_mult": 1.0, "col_max_density_kg_m3": 550.0}

    def run(extra):
        col = column.Column.empty()
        col.append(0.3, 0.3 * 200.0, -5.0, "RG", "RG", new=False)
        col.append(0.1, 0.1 * 150.0, -5.0, "DF", "DF", new=False)
        col.append(0.1, 0.1 * 100.0, -5.0, "PP", "PP", new=True)
        for _ in range(72):
            column._settle(g | extra, col)
        return np.array(col.dz)

    plain = run({})
    stiff = run({"col_pit_visc_mult": 2.0, "col_pit_destructive_mult": 0.3})
    assert np.allclose(run({"col_pit_visc_mult": 1.0, "col_pit_destructive_mult": 1.0}), plain)
    assert stiff[0] > plain[0] and stiff[1] > plain[1]  # pit snow settles less
    assert stiff[2] == pytest.approx(plain[2])  # snow that fell in the run settles as before


def test_facet_scope_pit_leaves_new_facets_alone():
    import numpy as np

    from snowagent.lab.agents import column

    g = {"col_viscosity_mult": 1.0, "col_destructive_mult": 1.0, "col_max_density_kg_m3": 550.0,
         "col_facet_visc_mult": 3.0}

    def run(extra):
        col = column.Column.empty()
        col.append(0.3, 0.3 * 250.0, -8.0, "FC", "FC", new=False)
        col.append(0.2, 0.2 * 200.0, -8.0, "FC", "FC", new=True)
        for _ in range(72):
            column._settle(g | extra, col)
        return np.array(col.dz)

    allf, pitf, none = run({}), run({"col_facet_visc_scope": "pit"}), run({"col_facet_visc_mult": 1.0})
    assert pitf[0] == pytest.approx(allf[0])  # the pit's facets stiffen either way
    assert pitf[1] == pytest.approx(none[1]) and allf[1] > none[1]  # new facets only with scope all


def test_parker_sensor_scale_only_touches_parker_and_keeps_genome_ids():
    from snowagent.lab.agents import column

    assert column.plot_sensor_scale({"sensor_scale_park": 1.3}, "PARK") == 1.3
    assert column.plot_sensor_scale({"sensor_scale_park": 1.3}, "BOW") == 1.0
    assert column.plot_sensor_scale({}, "PARK") == 1.0
    base = default_genome(AgentFamily.process_settle)
    assert make_genome(AgentFamily.process_settle, base.genes | {"sensor_scale_park": 1.0}).genome_hash == base.genome_hash


def test_parker_sensor_switches_are_neutral_by_default_and_parker_only():
    """ADR-184: sensor_use_park turns Big Bend off; sensor_scale_scope nopit scales it only without a start pit."""
    from snowagent.lab.agents import column

    assert column.plot_sensor_used({}, "PARK") and column.plot_sensor_used({"sensor_use_park": "on"}, "PARK")
    assert not column.plot_sensor_used({"sensor_use_park": "off"}, "PARK")
    assert column.plot_sensor_used({"sensor_use_park": "off"}, "BOW")
    base = default_genome(AgentFamily.process_settle)
    same = base.genes | {"sensor_use_park": "on", "sensor_scale_scope": "all"}
    assert make_genome(AgentFamily.process_settle, same).genome_hash == base.genome_hash


def test_sensor_start_offset_is_neutral_by_default_and_follows_the_lowest_reading():
    """ADR-241: off by default (hash unchanged); start from the first 14 daily medians, then the running lowest."""
    import numpy as np

    from snowagent.lab.agents import column

    hs = np.r_[np.full(24 * 7, 0.08), np.full(24 * 7, 0.05), np.full(24 * 30, 0.6)]
    assert column.sensor_start_offset({}, hs, 0) is None
    off = column.sensor_start_offset({"sensor_start_offset": "min"}, hs, 0)
    assert len(off) == len(hs) and np.allclose(off, 0.05)
    off = column.sensor_start_offset({"sensor_start_offset": "median"}, hs, 0)
    assert np.allclose(off[: 24 * 14], 0.065) and np.allclose(off[24 * 14:], 0.05)  # then the lowest read so far
    assert column.sensor_start_offset({"sensor_start_offset": "median"}, np.full(24 * 20, 0.01), 0) is None
    neg = np.full(24 * 20, -0.2)
    assert column.sensor_start_offset({"sensor_start_offset": "min"}, neg, 0) is None
    assert np.allclose(column.sensor_start_offset({"sensor_start_offset": "min_signed"}, neg, 0), -0.2)
    assert column.sensor_start_offset({"sensor_start_offset": "min"}, np.full(24 * 2, 0.1), 0) is None  # too few days
    gone = np.r_[np.full(24 * 20, 0.1), np.zeros(24 * 5), np.full(24 * 10, 0.5)]  # the sensor reads bare ground again
    off = column.sensor_start_offset({"sensor_start_offset": "min"}, gone, 24)
    assert off[0] == 0.0 and np.allclose(off[24: 24 * 20], 0.1) and np.allclose(off[24 * 20:], 0.0)
    base = default_genome(AgentFamily.process_settle)
    assert make_genome(AgentFamily.process_settle, base.genes | {"sensor_start_offset": "off"}).genome_hash == base.genome_hash
