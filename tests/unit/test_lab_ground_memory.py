"""ADR-342: the ground under thin snow has a memory (process families, switched off by default)."""

from __future__ import annotations

import math
from types import SimpleNamespace

from snowagent.lab.agents.column import Hour
from snowagent.lab.agents.process import GROUND_E_FOLD_M, ProcessExt

BASE = {"proc_sw_ground": "on", "proc_ground_cool_frac": 0.2}


def _run(genes: dict, depths: list[float], ta: float = -20.0, bare_h: int = 0) -> list[float]:
    ext = ProcessExt(genes)
    hr = Hour(ta=ta, vw=1.0, rh=0.7, sw=0.0, lw=200.0)
    for _ in range(bare_h):
        ext.bare_ground(genes, hr)
    return [ext.ground_temp(genes, SimpleNamespace(hs=hs), 0.0, hr) for hs in depths]


def test_without_the_new_genes_the_ground_rule_is_unchanged():
    depths = [0.1] * 48 + [1.5] * 48
    want = [0.2 * -20.0 * math.exp(-hs / GROUND_E_FOLD_M) for hs in depths]
    assert _run(BASE, depths) == want
    assert _run({**BASE, "proc_ground_freeze_days": 0.0, "proc_ground_thaw_days": 0.0, "proc_ground_bare": "off"},
                depths) == want
    assert _run(BASE, depths, bare_h=500) == want  # snow-free hours leave no trace when bare is off


def test_frozen_ground_stays_cold_under_deeper_snow_and_cools_slowly_with_a_freeze_lag():
    depths = [0.1] * 240 + [1.5] * 240
    now = _run(BASE, depths)
    thaw = _run({**BASE, "proc_ground_thaw_days": 30.0}, depths)
    assert thaw[:240] == now[:240]  # cooling is immediate without a freeze lag
    assert thaw[-1] < -2.0 < now[-1] < 0.0  # ten days under 1.5 m: still frozen, where the plain rule is near 0
    assert all(a >= b for a, b in zip(thaw[240:], thaw[239:-1], strict=True))  # warming only
    slow = _run({**BASE, "proc_ground_freeze_days": 5.0}, depths)
    assert now[23] < slow[23] < 0.0 and slow[239] < slow[23]


def test_bare_ground_frost_meets_the_first_snow():
    g = {**BASE, "proc_ground_bare": "on", "proc_ground_thaw_days": 30.0}
    first = _run(g, [1.0], ta=-5.0, bare_h=24 * 20)[0]
    assert first < -0.9  # close to 0.2 x -5 from the snow-free weeks, although 1 m fell at once
    assert _run({**BASE, "proc_ground_thaw_days": 30.0}, [1.0], ta=-5.0, bare_h=24 * 20)[0] > -0.1
