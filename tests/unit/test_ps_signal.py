"""Persistent-slab signal for the regional map (ADR-206, experimental)."""

from __future__ import annotations

import pandas as pd

from snowagent.web import ps_signal as ps


def _hs(start: str, values: list[float]) -> dict[str, float]:
    days = pd.date_range(start, periods=len(values), freq="D")
    return {str(d.date()): v for d, v in zip(days, values, strict=True)}


def test_dry_spell_counts_only_when_buried():
    # 20 days of snow at 50 cm, a 15-day dry spell, then 45 cm over 5 days
    hs = [30 + 1.5 * i for i in range(14)] + [50.0] * 15 + [59, 68, 77, 86, 95]
    h = _hs("2020-01-01", hs)
    assert ps.dry_spell(h, "2020-02-03") == 15
    assert ps.dry_spell(h, "2020-02-02") == 0  # 36 cm on it so far: not yet 40
    assert ps.dry_spell(h, "2020-01-29") == 0  # still dry: not buried yet
    assert ps.dry_spell(h | {}, "2020-06-01") == 0  # longer ago than the look-back


def test_features_and_signal():
    lay = [[20, "DH"], [30, "RG"], [5, "FC"], [60, "RG"], [10, "DF"]]  # bottom to top
    f = ps.features(lay, {}, "2020-02-01")
    assert f == {"pwl_cm": 25.0, "slab_cm": 70.0, "dry_spell_d": 0.0}
    hi = ps.signal(lay, {}, "2020-02-01")
    lo = ps.signal([[100, "RG"], [20, "DF"]], {}, "2020-02-01")
    assert 0 <= lo < hi <= 100
    assert ps.signal([], {}, "2020-02-01") is None
    assert ps.applies(2300) and not ps.applies(2000) and not ps.applies(None)
