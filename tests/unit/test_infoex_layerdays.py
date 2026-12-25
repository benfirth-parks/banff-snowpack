"""InfoEx training: how deep dated layers sit and how long they last (twelfth list 23 to 27). Invented data only."""

import datetime as dt
import json

import numpy as np

from snowagent.infoex import train
from tests.unit.test_infoex import _pack


def test_marks_follow_the_snow_surface_of_each_day(tmp_path, monkeypatch):
    pack = _pack(tmp_path / "pack")
    monkeypatch.setenv("SNOWAGENT_HARDFIX", str(pack / "starts" / "fix-A.json"))
    season = train.load_season(pack / "seasons" / "bow_summit_2014-2015.npz")
    r = train.season_run(season, "BOW", train._genome(json.loads((pack / "starts" / "A.json").read_text())))
    days, z = r["marks"]["days"], r["marks"]["cm"]
    assert z.shape == (len(days), len(days)) and days[1] - days[0] == dt.timedelta(days=1)
    n = len(days) - 1
    assert (np.diff(z[n]) <= 1e-3).all() and z[n, n] == 0  # an older surface is never shallower
    assert abs(z[n, 0] - r["hs"][days[n]]) < 3  # everything fell after the first day: the whole snowpack
    assert np.isnan(z[5, 6:]).all()  # a day has no surfaces of later days
