"""Shared unit-test setup."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _no_live_regional_spots(request, monkeypatch):
    """The daily update's regional spot steps (ADR-201) download forecasts for the whole season and run 155 spots:
    tests of the update as a whole get empty results instead; test_region_live tests them on their own."""
    if request.module.__name__.endswith("test_region_live"):
        return
    from snowagent.ops import region_live

    empty = {"runs_added": [], "failed": [], "warnings": []}
    for name in ("fetch_region_gfs", "fetch_region_rdps", "fetch_region_hrdps"):
        monkeypatch.setattr(region_live, name, lambda *a, **k: dict(empty), raising=False)
    monkeypatch.setattr(region_live, "build_region_live", lambda *a, **k: {"spots": 0, "failed": [], "warnings": []})
