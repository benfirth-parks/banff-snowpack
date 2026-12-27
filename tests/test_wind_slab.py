"""The locked wind slab number's snow store (ADR-935)."""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]


def _load(monkeypatch):
    monkeypatch.syspath_prepend(str(HERE / "scripts/instability_measure"))
    for name in ("measure", "features", "spring", "swiss"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    spec = importlib.util.spec_from_file_location("wind_slab", HERE / "scripts/instability_measure/wind_slab.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_store_empties_and_restarts_each_winter(monkeypatch):
    ws = _load(monkeypatch)
    win, d = np.array([1, 1, 1, 2]), np.array([50, 51, 52, 50])
    moved, recent = ws.blown(win, d, np.array([10.0, 0, 0, 0]), np.full(4, 1e6), np.full(4, -5.0), 1.0)
    assert np.allclose(moved, [10, 0, 0, 0]) and recent[0] > recent[1] > recent[2] > 0 and recent[3] == 0
    calm, _ = ws.blown(win, d, np.full(4, 10.0), np.zeros(4), np.full(4, -5.0), 1.0)
    warm, _ = ws.blown(win, d, np.full(4, 10.0), np.full(4, 1e6), np.full(4, 1.0), 1.0)
    assert not calm.any() and not warm.any()


def test_frozen_numbers_never_saw_later_winters():
    j = json.loads((HERE / "config/instability_wind_slab_2026-12-27.json").read_text())
    assert max(j["winters"]) == 2021 and len(j["models"]["wind_slab"]["combined"]) == 2
