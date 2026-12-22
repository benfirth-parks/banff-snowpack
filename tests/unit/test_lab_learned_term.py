"""The learned faceting term (ADR-366): bounded whatever the weights, exactly 1 at zero weights, off unless both the
switch and a weights file are there, and when on it changes only how fast faceting progresses."""

from __future__ import annotations

import json

import numpy as np
import pytest

pytest.importorskip("pyarrow", reason="lab extra not installed (pip install -e '.[lab]')")

from snowagent.lab.agents import column as colmod  # noqa: E402
from snowagent.lab.agents import learned_term as lt  # noqa: E402
from snowagent.lab.agents.column import Hour  # noqa: E402
from snowagent.lab.agents.process import ProcessExt, genes_of  # noqa: E402
from snowagent.lab.genome import default_genome  # noqa: E402
from snowagent.lab.schemas.genome import AgentFamily  # noqa: E402


def test_multiplier_is_bounded_and_one_at_zero_weights():
    t, rho, zr = np.linspace(-40, 5, 50), np.linspace(30, 900, 50), np.linspace(-1, 2, 50)
    assert np.allclose(lt.multiplier(np.zeros(lt.N_WEIGHTS), t, rho, zr), 1.0)
    for seed in range(20):
        m = lt.multiplier(np.random.default_rng(seed).normal(0, 50, lt.N_WEIGHTS), t, rho, zr)
        assert np.isfinite(m).all() and m.min() >= 1 / 3 - 1e-9 and m.max() <= 3 + 1e-9
    assert np.abs(lt.features(t, rho, zr)).max() <= 1.0


def test_off_without_switch_or_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SNOWAGENT_LEARNTERM", str(tmp_path / "none.json"))
    g = genes_of(default_genome(AgentFamily.process))
    assert not lt.is_on(g) and not lt.is_on(g | {"proc_sw_learnfacet": "on"}) and lt.term_hash() == ""
    f = tmp_path / "w.json"
    f.write_text(json.dumps({"weights": [0.1] * lt.N_WEIGHTS}))
    monkeypatch.setenv("SNOWAGENT_LEARNTERM", str(f))
    assert lt.is_on(g | {"proc_sw_learnfacet": "on"}) and not lt.is_on(g) and len(lt.term_hash()) == 16
    f.write_text(json.dumps({"weights": [0.1] * 3}))
    lt._load.cache_clear()
    with pytest.raises(ValueError):
        lt.weights()


def _progress(g: dict, hours: int = 20) -> np.ndarray:
    c = colmod.Column.empty()
    for i in range(10):  # a cold, strongly layered column: every element is above the faceting gradient
        c.append(0.03, 0.03 * 200.0, -2.0 - 2.0 * i, "RG", "RG")
    ext = ProcessExt(g)
    hr = Hour(ta=-25.0, vw=1.0, rh=80.0, sw=0.0, lw=200.0, p=0.0, rain=0.0, dz_new=0.0, ts=-25.0, since_snow=100.0)
    for _ in range(hours):
        ext.metamorphism(g, c, -25.0, 0.0, hr)
    return c.fac


def test_term_scales_faceting_progress_only(tmp_path, monkeypatch):
    g = genes_of(default_genome(AgentFamily.process))
    base = _progress(g)
    assert base.max() > 0.0
    w = np.zeros(lt.N_WEIGHTS)
    w[6:8], w[8:] = 5.0, 5.0  # hidden biases saturate both units, output weights push to the upper bound
    f = tmp_path / "w.json"
    f.write_text(json.dumps({"weights": w.tolist()}))
    monkeypatch.setenv("SNOWAGENT_LEARNTERM", str(f))
    assert np.allclose(_progress(g), base)  # switch off: unchanged
    fast = _progress(g | {"proc_sw_learnfacet": "on"})
    grew = (base > 0) & (fast < 1.0)  # elements that have not yet turned to facets in either run
    assert grew.sum() >= 5
    assert np.allclose(fast[grew] / base[grew], 3.0, rtol=1e-3)
    f.write_text(json.dumps({"weights": [0.0] * lt.N_WEIGHTS}))
    lt._load.cache_clear()
    assert np.allclose(_progress(g | {"proc_sw_learnfacet": "on"}), base)  # zero weights: the model as it was
