"""ADR-801: the grain blend relabels only bulk grain types the network is sure of, and leaves everything else alone."""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import grain_blend as gb  # noqa: E402
from snowagent.lab.agents import make_agent  # noqa: E402
from snowagent.lab.benchmark.builder import build_cases  # noqa: E402
from snowagent.lab.benchmark.loader import load_visible_case  # noqa: E402
from snowagent.lab.competition.runner import select_cases, without_pits  # noqa: E402
from snowagent.lab.genome import default_genome, make_genome  # noqa: E402
from snowagent.lab.settings import load_lab_config  # noqa: E402
from snowagent.lab.storage.paths import LabPaths  # noqa: E402
from tests.unit.lab_fixtures import write_multiseason_lab  # noqa: E402


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    root = tmp_path_factory.mktemp("blend")
    cfg = load_lab_config()
    write_multiseason_lab(root / "lab", root / "checkout", cfg, ("2021-2022", "2022-2023"))
    paths = LabPaths(root / "lab")
    build_cases(paths, cfg, root / "checkout")
    return [load_visible_case(d) for d, _ in select_cases(paths, cfg.splits.case_set())]


def _agent(**genes):
    return make_agent(make_genome("process_settle", default_genome("process_settle").genes | genes))


def _bare(d):
    """A layer without the three fields the blend may change."""
    return {k: v for k, v in d.items() if k not in ("grain_form", "critical_class", "is_layer_of_concern")}


def test_the_blend_changes_grain_types_only(cases):
    plain, blend = _agent(), _agent(proc_grain_blend="v1")
    changed = ok = 0
    for case in cases:
        for c in (case, without_pits(case)):
            a, b = plain.predict(c, 1), blend.predict(c, 1)
            assert a.status == b.status
            if a.status != "ok":
                continue
            ok += 1
            assert a.bulk_state == b.bulk_state and a.confidence.overall == b.confidence.overall
            la, lb = [x.model_dump() for x in a.layers], [x.model_dump() for x in b.layers]
            assert [_bare(x) for x in la] == [_bare(x) for x in lb]
            diff = [(x, y) for x, y in zip(la, lb, strict=True) if x["grain_form"] != y["grain_form"]]
            assert len(diff) == b.model_metadata["grain_blend_layers"]
            assert all(gb.bulk_of(x["grain_form"][0])[1] == 0 for x, _ in diff)
            changed += len(diff)
    assert ok and changed


def test_a_sure_share_relabels_and_an_unsure_one_or_a_crust_does_not(cases):
    pred = next(p for p in (_agent().predict(c, 1) for c in cases) if p.status == "ok" and len(p.layers) >= 2)
    d = pred.model_dump()
    d["layers"][0]["grain_form"], d["layers"][1]["grain_form"] = ["RG"], ["MFcr"]
    pred = type(pred).model_validate(d)

    def share(p):
        s = np.full((gb.BANDS, 6), (1 - p) / 5)
        s[:, gb.BULK.index("FC")] = p
        return s

    sure, n = gb.relabel(pred, share(0.61))
    assert n >= 1 and sure.layers[0].grain_form == ["FC"] and sure.layers[0].is_layer_of_concern
    assert sure.layers[1].grain_form == ["MFcr"]
    unsure, n = gb.relabel(pred, share(0.59))
    assert n == 0 and unsure.layers == pred.layers


def test_a_changed_weights_file_is_refused(monkeypatch):
    monkeypatch.setitem(gb.VERSIONS, "v1", (gb.VERSIONS["v1"][0], "0" * 64))
    gb.networks.cache_clear()
    with pytest.raises(ValueError, match="is not the file"):
        gb.networks("v1")
    gb.networks.cache_clear()


def test_the_shares_can_go_into_the_search_for_the_cuts(cases):
    """ADR-900: names and cuts together. Depth stays the column's, nothing is relabelled afterwards, and it needs the cuts."""
    cuts, both = _agent(col_layer_cuts="on"), _agent(col_layer_cuts="on", proc_grain_blend="v1-cuts")
    ok = changed = 0
    for case in cases:
        for c in (case, without_pits(case)):
            a, b = cuts.predict(c, 1), both.predict(c, 1)
            assert a.status == b.status
            if a.status != "ok":
                continue
            ok += 1
            assert a.bulk_state == b.bulk_state and "grain_blend_layers" not in b.model_metadata
            changed += [x.grain_form for x in a.layers] != [x.grain_form for x in b.layers]
    assert ok and changed
    with pytest.raises(ValueError, match="needs col_layer_cuts on"):
        _agent(proc_grain_blend="v1-cuts").predict(cases[0], 1)
