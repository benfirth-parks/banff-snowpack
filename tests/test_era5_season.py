"""One winter's ERA5 kept month by month outside the lab cache (ADR-370)."""

import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from snowagent.ingest import era5, era5_cds

spec = importlib.util.spec_from_file_location("era5_season", Path(__file__).parents[1] / "scripts" / "era5_season.py")
es = importlib.util.module_from_spec(spec)
spec.loader.exec_module(es)

MID = {"2t": 265.0, "2d": 260.0, "10u": 1.0, "10v": 1.0, "sp": 80000.0, "tcc": 0.5, "mtpr": 1e-5, "msdwswrf": 100.0,
       "msdwlwrf": 250.0}


def month(folder, ym="202610", hours=None, final=False, ta=265.0, blank=0, box="banff"):
    t = pd.date_range(f"{ym}01", periods=24 * pd.Timestamp(f"{ym}01").days_in_month, freq="h", tz="UTC")[:hours]
    b = es.BOXES[box]
    lat = np.arange(np.floor(b[1] * 4) / 4, b[0] - 1e-6, -0.25)
    lon = np.arange(np.ceil(b[2] * 4) / 4, b[3] + 1e-6, 0.25)
    data = {v: np.full((len(t), len(lat), len(lon)), x, dtype="float32") for v, x in (MID | {"2t": ta}).items()}
    if blank:
        data["mtpr"][-blank:] = np.nan
    f = folder / box / f"era5_box_{ym}.npz"
    f.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(f, time_utc=t.astype("int64").to_numpy(), lat=lat, lon=lon, **data)
    f.with_suffix(".json").write_text(json.dumps(
        {"source": era5.BASE} if final else {"source": era5_cds.URL, "expver_hours": {"0005": len(t)}}))
    return f


def test_better_copy_wins_and_the_old_one_is_kept(tmp_path):
    s = tmp_path / "season"
    act = lambda f: es.adopt(f, "banff", s)  # noqa: E731
    assert act(month(tmp_path / "a", hours=300))["action"] == "added"
    assert act(month(tmp_path / "b"))["action"] == "replaced"  # whole beats partial
    assert act(month(tmp_path / "c", hours=300, final=True))["action"].startswith("kept")  # partial final does not
    r = act(month(tmp_path / "d", final=True, ta=265.5))
    assert r["action"] == "replaced" and r["was"] == "preliminary"
    assert r["new_minus_old"]["2t"]["mean"] == pytest.approx(0.5)
    assert act(month(tmp_path / "e"))["action"].startswith("kept")  # an early copy never replaces the final one
    assert len(list((s / "replaced/banff").glob("*.npz"))) == 2
    assert np.load(s / "banff/era5_box_202610.npz")["2t"].mean() == pytest.approx(265.5)


def test_wrong_box_is_refused(tmp_path):
    with pytest.raises(ValueError, match="outside the banff box"):
        es.adopt(month(tmp_path, box="north_west"), "banff", tmp_path / "s")


def test_check_finds_each_kind_of_fault(tmp_path):
    for b in es.BOXES:
        for ym in ("202608", "202609", "202610"):
            month(tmp_path, ym, box=b)
        (tmp_path / b / "era5_box_z.npz").touch()
        month(tmp_path, "202611", hours=200, blank=1, box=b)  # the running month: partial is not a fault
    now = pd.Timestamp("2026-11-15")
    assert es.cmd_check(tmp_path, 2026, now)["ok"]
    (tmp_path / "north_west/era5_box_202609.npz").unlink()
    month(tmp_path, "202608", hours=700)
    month(tmp_path, "202610", blank=3, ta=20.0)
    r = es.cmd_check(tmp_path, 2026, now)
    assert r["problems"] == ["banff 2026-08: 44 hours missing", "banff 2026-10: blank values {'mtpr': 3}",
                             "banff 2026-10: impossible values {'2t': 744}", "north_west 2026-09: missing"]
    assert r["months_to_download"] == ["2026-08", "2026-09", "2026-10"]
    assert "2026-09 | missing" in (tmp_path / "status.md").read_text()


def test_month_is_due_only_once_the_cds_should_have_all_of_it():
    due = lambda d: [f"{m:%Y-%m}" for m in es.season_months(2026, pd.Timestamp(d))]  # noqa: E731
    assert due("2027-01-06")[-1] == "2026-11" and due("2027-01-08")[-1] == "2026-12"
    assert due("2028-01-01")[-1] == "2027-06"


def test_one_cds_request_covers_both_boxes(tmp_path):
    import h5py

    class Client:
        requests = []

        def retrieve(self, dataset, req, target):
            self.requests.append(req)
            n, w, s, e = req["area"]
            lat, lon = np.arange(n, s - 1e-6, -0.25), np.arange(w, e + 1e-6, 0.25)
            t = pd.date_range("2026-12-01", periods=48, freq="h")
            short = {v: k for k, v in era5_cds.REQUEST.items()}
            with h5py.File(target, "w") as h:
                h.create_dataset("valid_time", data=np.arange(48) * 3600 + int(t[0].timestamp())).attrs["units"] = \
                    "seconds since 1970-01-01"
                h["latitude"], h["longitude"] = lat, lon
                for v in req["variable"]:
                    a = np.broadcast_to(lat[:, None] * 1000 + lon[None, :], (48, len(lat), len(lon)))
                    h[era5_cds.NC_NAMES[short[v]][0]] = a.astype("float64")

    r = es.cmd_cds(["2026-12"], tmp_path, Client())
    assert not r["failed"] and [q["area"] for q in Client.requests] == [[52.5, -118.0, 50.5, -115.25]] * 2
    for b, (la0, la1, lo0, lo1) in es.BOXES.items():
        z = np.load(tmp_path / b / "era5_box_202612.npz")
        assert la0 <= z["lat"].min() and z["lat"].max() <= la1 and lo0 <= z["lon"].min() and z["lon"].max() <= lo1
        assert z["2t"][0, 1, 2] == pytest.approx(z["lat"][1] * 1000 + z["lon"][2])
    assert np.load(tmp_path / "banff/era5_box_202612.npz")["2t"].shape == (48, 7, 8)
