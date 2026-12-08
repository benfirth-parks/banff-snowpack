"""`snowagent lab init` / `lab import`: Parquet tables, run registry, raw inputs never changed, lazy lab deps."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from snowagent.lab.ingest.profiles import profile_from_observed
from snowagent.lab.settings import load_lab_config
from snowagent.lab.storage.paths import LabPaths

REPO = Path(__file__).resolve().parents[2]
FIX = REPO / "tests/fixtures/lab"


@pytest.fixture()
def source(tmp_path: Path) -> Path:
    root = tmp_path / "checkout"
    shutil.copytree(FIX / "fts360", root / "data/raw/fts360")
    (root / "data/interim/obs").mkdir(parents=True)
    shutil.copy(FIX / "observed_profiles.jsonl", root / "data/interim/obs/observed_profiles.jsonl")
    return root


def _snapshot(root: Path) -> dict[str, tuple[str, int, int]]:
    return {str(p.relative_to(root)): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns,
                                       p.stat().st_mode)
            for p in sorted(root.rglob("*")) if p.is_file()}


def test_lab_extra_not_imported_by_core_cli():
    """The daily run imports snowagent.cli; with the lab packages unavailable it must still import and run."""
    code = (
        "import sys, importlib.abc\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name.split('.')[0] in {'streamlit', 'plotly', 'pyarrow', 'sklearn'}:\n"
        "            raise ImportError('blocked: ' + name)\n"
        "sys.meta_path.insert(0, Block())\n"
        "import snowagent.cli, snowagent.ops.update, snowagent.web.build, snowagent.lab.cli\n"
        "from typer.testing import CliRunner\n"
        "r = CliRunner().invoke(snowagent.cli.app, ['lab', '--help'])\n"
        "assert r.exit_code == 0, r.output\n"
        "print(sorted(m for m in sys.modules if m.split('.')[0] in {'streamlit', 'plotly', 'pyarrow', 'sklearn'}))\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=REPO)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "[]"


def test_import_writes_tables_and_registry_without_touching_inputs(source, tmp_path):
    pytest.importorskip("pyarrow")
    from snowagent.lab.services.data import (
        coverage,
        data_status,
        import_data,
        latest_runs,
        load_profile,
        load_weather,
    )

    cfg = load_lab_config(REPO / "config/lab.yaml")
    paths = LabPaths(tmp_path / "lab")
    before = _snapshot(source)
    report = import_data(source, paths, cfg)
    assert _snapshot(source) == before  # raw files never changed (content, time, mode)
    assert all(data_status(paths).values())
    bow = report["sites"]["BOW"]
    assert (bow["profiles"], bow["profiles_unique_usable"], bow["profiles_duplicates"]) == (2, 1, 1)
    assert bow["layers"] == 7 and bow["layers_of_concern"] == 4 and bow["stability_tests"] == 1
    assert bow["weather_hours"] == 48 and report["sites"]["SIMP"]["weather_hours"] == 0
    assert report["sites"]["SIMP"]["profiles_on_review_list"] == 1
    assert report["profiles_skipped"] == {"not_a_lab_site:tak_falls": 1, "not_a_lab_site:unknown": 1,
                                          "no_observation_time": 1}
    assert report["inputs"] == 3

    # registry: one write-once manifest with provenance
    runs = latest_runs(paths)
    assert len(runs) == 1
    m = runs[0]
    assert m.run_id == report["run_id"] and m.kind == "data_import" and m.config_hash == cfg.config_hash()
    assert len(m.data_hash) == 64 and len(m.inputs) == 3 and m.software_version
    assert "2024-01-24_goats_eye_syn003" in m.profile_ids_used and m.counts["BOW_weather_hours"] == 48
    assert json.loads((paths.manifests / f"{m.run_id}.json").read_text())["run_id"] == m.run_id
    with sqlite3.connect(paths.registry) as con:
        assert con.execute("SELECT count(*) FROM run_manifest").fetchone()[0] == 1

    # the stored profile is the converted profile
    rec = json.loads((FIX / "observed_profiles.jsonl").read_text().splitlines()[0])
    assert load_profile(paths, rec["profile_id"]) == profile_from_observed(rec, "BOW")
    w = load_weather(paths, "BOW")
    assert len(w) == 48 and str(w["observed_at"].dt.tz) == "UTC"
    cov = coverage(paths, cfg)
    assert cov["profiles"].set_index("site_code").loc["BOW", "season"] == "2023-2024"
    assert cov["weather"].iloc[0]["hours"] == 48

    # a second import adds a second manifest and the same data hash
    again = import_data(source, paths, cfg)
    assert again["data_hash"] == report["data_hash"] and len(latest_runs(paths)) == 2


def test_import_refuses_to_write_into_inputs(source):
    from snowagent.lab.services.data import LabImportError, import_data

    with pytest.raises(LabImportError, match="read-only input"):
        import_data(source, LabPaths(source / "data/raw/lab"), load_lab_config(REPO / "config/lab.yaml"))


def test_empty_data_root_reads_as_empty(tmp_path):
    from snowagent.lab.services.data import coverage, data_status, latest_runs, load_profiles, load_weather

    paths = LabPaths(tmp_path / "nothing")
    cfg = load_lab_config(REPO / "config/lab.yaml")
    assert not any(data_status(paths).values())
    assert load_profiles(paths).empty and load_weather(paths, "BOW").empty and latest_runs(paths) == []
    cov = coverage(paths, cfg)
    assert cov["profiles"].empty and cov["weather"].empty


def test_cli_init_and_import(source, tmp_path):
    pytest.importorskip("pyarrow")
    from snowagent.cli import app

    runner = CliRunner()
    root = tmp_path / "lab"
    cwd = os.getcwd()
    os.chdir(REPO)
    try:
        r = runner.invoke(app, ["lab", "init", "--data-root", str(root)])
        assert r.exit_code == 0, r.output
        out = json.loads(r.output)
        assert out["sites"]["SIMP"]["plot"] == "simpson" and out["split_mode"] == "all"  # ADR-059
        assert (root / "registry.sqlite").exists() and (root / "benchmark/all/training").is_dir()
        r = runner.invoke(app, ["lab", "import", "--source", str(source), "--data-root", str(root), "--only",
                                "profiles"])
        assert r.exit_code == 0, r.output
        rep = json.loads(r.output)
        assert rep["sites"]["GOAT"]["profiles"] == 1 and "weather_hours" not in rep["sites"]["BOW"]
        r = runner.invoke(app, ["lab", "import", "--source", str(tmp_path / "missing"), "--data-root", str(root)])
        assert r.exit_code == 2 and "snowagent obs profiles" in r.output
        r = runner.invoke(app, ["lab", "coverage", "--data-root", str(root)])
        assert r.exit_code == 0 and json.loads(r.output)["weather"] == []
    finally:
        os.chdir(cwd)


def test_era5_backfill_fills_only_what_no_station_supplied(source, tmp_path):
    """Owner 2026-10-05: "FTS360, else ERA5 backfill". Filled values are flagged and their source named; station
    values are never replaced; the raw files are unchanged (ADR-059)."""
    pytest.importorskip("pyarrow")
    from snowagent.lab.services.data import import_data, load_weather
    from tests.unit.lab_fixtures import write_era5

    write_era5(source, ["2024-01"])
    before = _snapshot(source)
    paths = LabPaths(tmp_path / "lab")
    report = import_data(source, paths, load_lab_config(REPO / "config/lab.yaml"), ("weather",))
    assert _snapshot(source) == before
    assert report["sites"]["BOW"]["weather_backfill"] == "era5_cell_2100m"
    assert report["inputs"] > 3  # the ERA5 files are hashed with the station files
    w = load_weather(paths, "BOW").set_index("observed_at")
    # radiation and pressure are never measured at the plot: every hour is an ERA5 value, flagged filled
    assert (w["shortwave_radiation_wm2_qc"] == "filled").all() and (w["shortwave_radiation_wm2"] == 150.0).all()
    assert (w["station_pressure_pa_source"] == "era5_cell_2100m").all()
    # temperature: both Bow stations cover every hour, so no ERA5 value is used
    assert (w["air_temperature_k_qc"] == "ok").all()
    # humidity (one station): its gap hours are ERA5, flagged and named; station hours untouched
    filled = w["relative_humidity_frac_qc"] == "filled"
    assert filled.sum() == 2 and (w.loc[filled, "relative_humidity_frac_source"] == "era5_cell_2100m").all()
    assert (w.loc[~filled, "relative_humidity_frac_source"] == "bow_summit").all()
    pf = w["precipitation_mm_qc"] == "filled"
    assert pf.sum() == 2 and w.loc[pf, "precipitation_mm"].sub(0.2).abs().max() < 1e-9
    assert (w["snow_depth_m_qc"] != "filled").all()  # ERA5 has no snow depth: gaps stay missing
    assert set(w["quality_flag"]) <= {"ok", "filled", "suspect", "bad"}


def _write_casr(root: Path, months: list[str], elev: float = 2300.0) -> None:
    """A 3x3 CaSR grid around the Bow plot and hourly cell files over the given months (ADR-215)."""
    import numpy as np
    import pandas as pd

    d = root / "data/interim/casr_lab"
    d.mkdir(parents=True)
    lat, lon = np.meshgrid([51.6, 51.7, 51.8], [-116.6, -116.5, -116.4], indexing="ij")
    np.savez(d / "grid.npz", lat=lat, lon=lon, elev=np.full(lat.shape, elev))
    idx = pd.date_range(f"{months[0]}-01", pd.Timestamp(f"{months[-1]}-01") + pd.offsets.MonthEnd(1)
                        + pd.Timedelta(hours=23), freq="h", tz="UTC", name="time_utc")
    df = pd.DataFrame({"air_temperature_k": 265.0, "relative_humidity_frac": 0.7, "precipitation_mm": 0.3,
                       "wind_speed_ms": 3.0, "wind_direction_deg": 270.0, "shortwave_radiation_wm2": 120.0,
                       "longwave_radiation_wm2": 250.0, "station_pressure_pa": 78000.0}, index=idx)
    for i in range(3):
        for j in range(3):
            df.to_parquet(d / f"cell_{i}_{j}.parquet")


def test_casr_backfill_is_named_and_counts_as_reanalysis(source, tmp_path):
    """ADR-215: with weather.backfill_source casr, gaps take the nearest CaSR cell, sourced casr_cell_<h>m, and
    the case builder and agents treat those hours as reanalysis hours, like ERA5's."""
    pytest.importorskip("pyarrow")
    import pandas as pd

    from snowagent.lab.ingest.era5 import REANALYSIS
    from snowagent.lab.services.data import import_data, load_weather

    _write_casr(source, ["2024-01"])
    cfg = load_lab_config(REPO / "config/lab.yaml")
    cfg = cfg.model_copy(update={"weather": cfg.weather.model_copy(update={"backfill_source": "casr"})})
    before = _snapshot(source)
    paths = LabPaths(tmp_path / "lab")
    report = import_data(source, paths, cfg, ("weather",))
    assert _snapshot(source) == before
    assert report["sites"]["BOW"]["weather_backfill"] == "casr_cell_2300m"
    w = load_weather(paths, "BOW").set_index("observed_at")
    assert (w["shortwave_radiation_wm2_qc"] == "filled").all() and (w["shortwave_radiation_wm2"] == 120.0).all()
    assert (w["station_pressure_pa_source"] == "casr_cell_2300m").all()
    assert (w["air_temperature_k_qc"] == "ok").all()  # station values are never replaced
    assert pd.Series(["casr_cell_2300m", "era5_cell_2100m", "bow_summit"]).str.startswith(REANALYSIS).tolist() \
        == [True, True, False]


def test_casr_precipitation_factor_defaults_to_era5s_and_can_be_overridden(monkeypatch):
    from snowagent.lab.agents.column import _plot_factors
    from snowagent.lab.agents.snowpack import ERA5_SOURCE

    gauge, era5, casr = _plot_factors("goats_eye")
    assert casr == era5
    monkeypatch.setenv("SNOWAGENT_CASR_PSUM", '{"goats_eye": 2.4}')
    assert _plot_factors("goats_eye") == (gauge, era5, 2.4)
    assert ERA5_SOURCE.match("casr_cell_1944m")[1] == "1944"  # temperature is moved from the cell's height


def test_casr_for_some_variables_keeps_era5_for_the_rest(source, tmp_path):
    """ADR-215: casr_variables takes only the named variables from CaSR, each value labelled by its own source."""
    pytest.importorskip("pyarrow")
    from snowagent.lab.services.data import import_data, load_weather
    from tests.unit.lab_fixtures import write_era5

    write_era5(source, ["2024-01"])
    _write_casr(source, ["2024-01"])
    cfg = load_lab_config(REPO / "config/lab.yaml")
    cfg = cfg.model_copy(update={"weather": cfg.weather.model_copy(
        update={"backfill_source": "casr", "casr_variables": ["shortwave_radiation_wm2"]})})
    paths = LabPaths(tmp_path / "lab")
    import_data(source, paths, cfg, ("weather",))
    w = load_weather(paths, "BOW").set_index("observed_at")
    assert (w["shortwave_radiation_wm2_source"] == "casr_cell_2300m").all() and (w["shortwave_radiation_wm2"] == 120.0).all()
    assert (w["station_pressure_pa_source"] == "era5_cell_2100m").all()
