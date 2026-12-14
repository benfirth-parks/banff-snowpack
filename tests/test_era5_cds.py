"""CDS ERA5 reader writes the mirror's box layout (ADR-234)."""

from pathlib import Path

import h5py
import numpy as np
import pandas as pd

from snowagent.ingest import era5_cds
from snowagent.ingest.era5 import AN, MF


def _write_nc(path: Path, variables: list[str], hours: pd.DatetimeIndex, ascending_lat: bool) -> None:
    lat = np.arange(50.5, 52.01, 0.25)
    lat = lat if ascending_lat else lat[::-1]
    lon = np.arange(-117.0, -115.24, 0.25)
    with h5py.File(path, "w") as h:
        tv = h.create_dataset("valid_time", data=(hours.asi8 // 10**9).astype("int64"))
        tv.attrs["units"] = "seconds since 1970-01-01"
        h.create_dataset("latitude", data=lat)
        h.create_dataset("longitude", data=lon)
        for v in variables:
            name = era5_cds.NC_NAMES[v][0]
            # value = hour of the month * 1000 + latitude, so time and latitude order can be checked
            hr = ((hours - hours.min().replace(day=1, hour=0)) / pd.Timedelta(hours=1)).to_numpy()
            a = hr[:, None, None] * 1000.0 + lat[None, :, None] + 0 * lon[None, None, :]
            d = h.create_dataset(name, data=a.astype("float32"))
            d.attrs["_FillValue"] = np.float32(np.nan)


class FakeClient:
    def __init__(self, last: str):
        self.last = pd.Timestamp(last, tz="UTC")
        self.requests = []

    def retrieve(self, dataset, req, target):
        self.requests.append((dataset, req))
        y, m = int(req["year"][0]), int(req["month"][0])
        hours = pd.date_range(pd.Timestamp(y, m, 1, tz="UTC"), periods=24 * pd.Timestamp(y, m, 1).days_in_month,
                              freq="h")
        hours = hours[hours <= self.last]
        short = {era5_cds.REQUEST[k]: k for k in era5_cds.REQUEST}
        variables = [short[x] for x in req["variable"]]
        flux = variables[0] in MF
        if flux:  # flux file one hour short at the end, to check NaN fill
            hours = hours[:-1]
        _write_nc(Path(target), variables, hours[::-1], ascending_lat=flux)


def test_partial_month_matches_mirror_layout(tmp_path):
    c = FakeClient("2026-12-08T23:00")
    dest = era5_cds.extract_month(2026, 12, tmp_path, client=c)
    z = np.load(dest)
    assert set(z.files) == {"time_utc", "lat", "lon"} | set(AN) | set(MF)
    t = pd.to_datetime(z["time_utc"], utc=True)
    assert t[0] == pd.Timestamp("2026-12-01", tz="UTC") and t[-1] == pd.Timestamp("2026-12-08T23:00", tz="UTC")
    assert (np.diff(z["lat"]) < 0).all() and (np.diff(z["lon"]) > 0).all()
    assert z["2t"].shape == (len(t), 7, 8)
    # analysis was written newest first: sorted back, first row hour 0 at the north edge
    assert z["2t"][1, 0, 0] == 1000 + 52.0
    # flux was written with ascending latitude: flipped to descending, last hour missing -> NaN
    assert z["mtpr"][0, 0, 0] != z["mtpr"][0, -1, 0] and z["mtpr"][0, 0, 0] > z["mtpr"][0, -1, 0]
    assert np.isnan(z["msdwswrf"][-1]).all() and np.isfinite(z["msdwswrf"][:-1]).all()
    info = __import__("json").loads(dest.with_suffix(".json").read_text())
    assert info["complete_month"] is False and info["hours"] == len(t)
    assert [r["area"] for _, r in c.requests] == [[52.0, -117.0, 50.5, -115.25]] * 2
