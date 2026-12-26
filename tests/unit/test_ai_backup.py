"""Day-3 snowfall water from GraphCast when the nine-model average is missing (ADR-890)."""
import h5py
import numpy as np
import pandas as pd
import pytest

from snowagent.ops import ai_backup as ab
from snowagent.ops import model_blend as mb

NOW = pd.Timestamp("2026-12-23T13:00Z")
ISSUE = pd.Timestamp("2026-12-23T00:00Z")
WATER = {"GFS": [6.0, 0.0, 12.0, -0.01], "IFS": [0.0, 0.0, 6.0, 0.0]}


def _read(calls=None, water=None):
    def read(url, valid, points):
        if calls is not None:
            calls.append(url)
        assert list(valid) == [ISSUE + pd.Timedelta(hours=h) for h in (54, 60, 66, 72)]
        start = "GFS" if "GRAP_v100_GFS/" in url else "IFS"
        return {p: np.array((water or WATER)[start], float) for p in points}
    return read


def _nine(folder, models, day=ISSUE):
    hours = pd.date_range(day + pd.Timedelta(hours=1), periods=72, freq="h")
    folder.mkdir(exist_ok=True)
    pd.DataFrame([{"valid_utc": t.isoformat(), "point": p, "model": m, "precip_mm": 0.5} for p in mb.load_config()["plots"]
                  for m in models for t in hours]).to_csv(mb.day_path(day, folder), index=False)


def test_fetched_once_and_only_on_a_day_without_the_nine_model_average(tmp_path):
    cfg, nine, calls = mb.load_config(), tmp_path / "nine", []
    _nine(nine, cfg["models"])
    assert ab.fetch_backup(NOW, tmp_path, blend_archive=nine, read=_read(calls))["added"] is None and not calls
    _nine(nine, cfg["models"][:4])  # a file with too few models is no average
    early = ab.fetch_backup(ISSUE + pd.Timedelta(minutes=5), tmp_path, blend_archive=nine, read=_read(calls))
    assert early == {"added": None, "warnings": []} and not calls  # the files are not out at 00:05 UTC
    res = ab.fetch_backup(NOW, tmp_path, blend_archive=nine, read=_read(calls))
    assert res["added"] == "2026-12-23" and not res["warnings"] and len(calls) == 2
    assert calls[0].endswith("GRAP_v100_GFS/2026/1223/GRAP_v100_GFS_2026122300_f000_f240_06.nc")
    assert (tmp_path / "graphcast_20261223.provenance.json").exists()
    assert ab.fetch_backup(NOW, tmp_path, blend_archive=nine, read=_read(calls))["added"] is None and len(calls) == 2
    summer = ab.fetch_backup(pd.Timestamp("2027-07-01T13:00Z"), tmp_path, blend_archive=nine, read=_read(calls))
    assert summer["added"] is None and len(calls) == 2


def test_water_is_the_scaled_average_spread_over_each_six_hours(tmp_path):
    ab.fetch_backup(NOW, tmp_path, blend_archive=tmp_path / "none", read=_read())
    psum, info = ab.backup_psum(ISSUE, "simpson", tmp_path)
    scale = mb.load_config()["backup"]["plots"]["simpson"]
    assert len(psum) == 24 and psum.index[0] == ISSUE + pd.Timedelta(hours=49)
    assert psum.to_numpy() == pytest.approx(np.repeat([0.5, 0.0, 1.5, 0.0], 6) * scale)  # the tiny negative counts as 0
    assert info["backup"] and info["models"] == ["graphcast_gfs", "graphcast_ecmwf"] and info["scale"] == scale
    assert ab.backup_psum(ISSUE, "parker_ridge", tmp_path) is None  # not a checked plot
    assert ab.backup_psum(ISSUE + pd.Timedelta(days=1), "simpson", tmp_path) is None  # no file of that day


def test_a_failed_or_incomplete_run_is_a_note_and_stores_nothing(tmp_path):
    def gone(url, valid, points):
        raise FileNotFoundError(url)

    for read in (gone, _read(water={**WATER, "IFS": [0.0, np.nan, 0.0, 0.0]})):
        res = ab.fetch_backup(NOW, tmp_path, blend_archive=tmp_path / "none", read=read)
        assert res["added"] is None and res["failed"] and "GFS snowfall" in res["warnings"][0]["message"]
        assert not ab.day_path(ISSUE, tmp_path).exists() and ab.backup_psum(ISSUE, "simpson", tmp_path) is None


def test_order_is_nine_models_then_backup_then_gfs(tmp_path, monkeypatch):
    cfg, nine = mb.load_config(), tmp_path / "nine"
    monkeypatch.setattr(mb, "ARCHIVE", nine)
    monkeypatch.setattr(ab, "ARCHIVE", tmp_path)
    assert ab.day3_psum(ISSUE, "simpson", cfg) is None
    ab.fetch_backup(NOW, tmp_path, blend_archive=nine, read=_read())
    assert ab.day3_psum(ISSUE, "simpson", cfg)[1]["backup"] is True
    off = {**cfg, "backup": {**cfg["backup"], "enabled": False}}
    assert ab.day3_psum(ISSUE, "simpson", off) is None and ab.day3_psum(ISSUE, "simpson", {"enabled": False}) is None
    _nine(nine, cfg["models"])
    assert "backup" not in ab.day3_psum(ISSUE, "simpson", cfg)[1]


def test_read_run_takes_the_right_cell_and_steps(tmp_path):
    f = tmp_path / "run.nc"
    with h5py.File(f, "w") as h:
        h["time"] = np.array([int((ISSUE + pd.Timedelta(hours=6 * i)).timestamp()) for i in range(41)])
        x = h.create_dataset("apcp", shape=(41, 721, 1440), dtype="f4", chunks=(1, 721, 1440), fillvalue=1e36)
        x.attrs["units"] = np.bytes_(b"m")
        for i in range(9, 13):
            layer = np.zeros((721, 1440), "f4")
            layer[155, 977] = i / 1000  # 51.25 N, 115.75 W
            x[i] = layer
    valid = ab._steps(ISSUE, [48, 72])
    import fsspec
    real = fsspec.filesystem
    with pytest.MonkeyPatch.context() as m:
        m.setattr(fsspec, "filesystem", lambda *a, **k: real("file"))
        got = ab.read_run(str(f), valid, {"a": (51.2, -115.8, 0.0), "b": (0.0, 0.0, 0.0)})
        assert got["a"] == pytest.approx([9, 10, 11, 12]) and got["b"] == pytest.approx([0] * 4)
        assert np.isnan(ab.read_run(str(f), valid + pd.Timedelta(days=2), {"a": (51.2, -115.8, 0.0)})["a"]).all()
        with pytest.raises(ValueError):
            ab.read_run(str(f), valid + pd.Timedelta(hours=1), {"a": (51.2, -115.8, 0.0)})
