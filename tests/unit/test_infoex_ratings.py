"""InfoEx tools: our readings against the operation's own hazard ratings (ADR-1026). Invented data only."""

import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from snowagent.infoex import FAKE_MARKER, cli, download, guard, settings, terms
from snowagent.infoex import ratings as R

SEASONS = [f"{y}-{y + 1}" for y in range(2018, 2026)]


def _readings(seed=1, seasons=SEASONS, days=80):
    rng = np.random.default_rng(seed)
    n = len(seasons) * days
    season = np.repeat(np.arange(len(seasons)), days)
    doy = np.tile(47 + 2 * np.arange(days), len(seasons))
    return R.Readings(list(seasons), season, doy, rng.normal(size=(n, 4)), {k: rng.normal(size=n) for k in R.READINGS})


def _file(tmp_path, r=None, name="readings.npz"):
    r = r or _readings()
    f = tmp_path / name
    np.savez_compressed(f, format=1, seasons=np.array(r.seasons), season_of_day=r.season_of_day, doy=r.doy, weather=r.weather, **r.values)
    return f


def _settings(tmp_path, exclusions="[]"):
    f = tmp_path / "s.yaml"
    f.write_text(f"fatality_exclusions: {exclusions}\n")
    return settings.load(f)


def test_a_rating_is_read_from_words_and_numbers():
    read = terms.hazard_rating
    assert [read(x) for x in ("Low", "3", "3 - Considerable", "HIGH", "Considerable/High", "5.0")] == [1, 3, 3, 4, 3.5, 5]
    assert [read(x) for x in (None, "", "No Rating", "N/A", "0", "7", "2026")] == [None] * 7


def test_rating_columns_are_found_by_name_and_the_owners_list_comes_first():
    heads = ["uuid", "obDate", "locations", "comment", "hazardRatingAlpine", "hazardRatingTreeline", "hazardRatingBelowTreeline", "confidenceAlpine",
             "alpineTomorrow", "avProblem1_character", "avProblem1_aspectElevation_Alpine", "avProblem1_sizeMin", "avProblem1_sizeMax", "avProblem2_typicalSize"]
    assert download.rating_columns(heads) == {"Alp": ["hazardRatingAlpine"], "TL": ["hazardRatingTreeline"], "BTL": ["hazardRatingBelowTreeline"]}
    assert download.rating_columns(["uuid", "alp", "tl", "btl", "elevation"]) == {"Alp": ["alp"], "TL": ["tl"], "BTL": ["btl"]}
    assert download.rating_columns(["uuid", "Danger Rating (Alpine)", "My Odd Name"], {"hazard": {"rating_alp": ["My Odd Name"]}})["Alp"] == ["My Odd Name"]
    assert download.rating_columns(["uuid", "obDate", "locations", "comment"]) == {"Alp": [], "TL": [], "BTL": []}
    assert download.size_columns(heads) == {1: ["avProblem1_sizeMin", "avProblem1_sizeMax"], 2: ["avProblem2_typicalSize"]}


def test_which_days_are_rated(tmp_path):
    d = [dt.date(2025, 12, 1) + dt.timedelta(days=k) for k in range(10)]
    rating = pd.DataFrame([{"date_local": d[0], "elev_band": "Alp", "rating": 2.0}, {"date_local": d[0], "elev_band": "Alp", "rating": 3.0},   # morning and afternoon
                           {"date_local": d[0], "elev_band": "TL", "rating": 5.0}, {"date_local": d[1], "elev_band": "BTL", "rating": 1.0},
                           {"date_local": d[5], "elev_band": "Alp", "rating": 4.0}])
    hz = pd.DataFrame([{"date_local": d[0], "elev_band": "Alp", "problem": "Persistent slab", "likelihood": None, "likelihood_rank": 5.0, "size": 2.5},
                       {"date_local": d[0], "elev_band": "Alp", "problem": "Deep persistent slab", "likelihood": "Possible", "likelihood_rank": None, "size": 3.5},
                       {"date_local": d[1], "elev_band": "Alp", "problem": "Storm slab", "likelihood": "Likely", "likelihood_rank": None, "size": 2.0},
                       {"date_local": d[2], "elev_band": "TL", "problem": "Persistent slab", "likelihood": "Likely", "likelihood_rank": None, "size": 2.0},
                       {"date_local": d[3], "elev_band": "Alp", "problem": "Persistent slab", "likelihood": None, "likelihood_rank": None, "size": None},
                       {"date_local": d[5], "elev_band": "Alp", "problem": "Persistent slab", "likelihood": "Very likely", "likelihood_rank": None, "size": 3.0},
                       {"date_local": d[6], "elev_band": "Alp", "problem": "Wind slab", "rating": "Considerable", "likelihood": None, "likelihood_rank": None, "size": None}])
    y = R.rated_days({"rating": rating, "hazard": hz}, d, _settings(tmp_path, f"[{{date: {d[5]}}}]"))
    assert y["rating"][0] == 2.5 and np.isnan(y["rating"][1])                 # the day's alpine ratings averaged; other bands are not the alpine
    assert y["rating"][6] == 3.0                                              # a rating beside a problem in a plain CSV
    assert y["likelihood"][:4].tolist()[:3] == [5.0, 0.0, 0.0] and np.isnan(y["likelihood"][3])   # highest; none in the alpine = 0; not graded = unknown
    assert y["size"][0] == 3.5 and np.isnan(y["size"][1])
    assert all(np.isnan(y[k][5]) for k in R.RULERS)                           # a listed day is unknown on every ruler
    assert np.isnan(y["likelihood"][4]) and np.isnan(y["rating"][4])          # nobody assessed that day


def test_the_score_is_the_chance_of_the_right_order():
    y = np.array([1.0, 2, 2, 3, np.nan] * 5)
    o = R.Ordered(y, np.arange(25))
    assert o.enough and o.score(np.nan_to_num(y)) == 1.0 and o.score(-np.nan_to_num(y)) == 0.0 and o.score(np.zeros(25)) == 0.5
    assert not R.Ordered(np.full(25, 2.0), np.arange(25)).enough and not R.Ordered(y[:10], np.arange(10)).enough
    gain = o.redrawn(np.nan_to_num(y), np.zeros(25), draws=50)
    assert np.allclose(gain[np.isfinite(gain)], 0.5)


def test_the_marks():
    assert R.verdict(0.03, 0.01, 0.05, 0.0, 0.01) == "yes"
    assert R.verdict(0.03, 0.01, 0.05, 0.02, 0.01) == "can't tell"      # a chance version that gains half as much
    assert R.verdict(0.03, 0.01, 0.05, 0.0, -0.01) == "can't tell"      # the later winters alone must gain
    assert R.verdict(0.03, 0.01, 0.05, 0.0, None) == "can't tell"
    assert R.verdict(0.03, -0.01, 0.05, 0.0, 0.01) == "can't tell" and R.verdict(0.019, 0.01, 0.03, 0.0, 0.01) == "can't tell"
    assert R.verdict(0.0, -0.01, 0.019, 0.0, 0.0) == "no"
    assert R.verdict(0.03, 0.01, 0.05, 0.0, 0.01, weather=0.59) == "can't tell"   # ratings that weather cannot order were probably misread
    assert R.verdict(0.03, 0.01, 0.05, 0.0, 0.01, ahead=0.6) == "can't tell" and R.verdict(0.03, 0.01, 0.05, 0.0, 0.01, 0.6, 2 / 3) == "yes"


def _rate(r, weights, seed=0, noise=0.5):
    rng = np.random.default_rng(seed)
    v = r.weather[:, 0] + sum(w * (r.values[k] - r.values[k].mean()) / r.values[k].std() for k, w in weights.items()) + rng.normal(0, noise, len(r.doy))
    return np.clip(np.round(2.5 + v), 1, 5)


def test_a_planted_reading_gets_yes_and_the_others_do_not():
    r = _readings()
    said = {k: R.judge(r, x, _rate(r, {"sk38": 1.0})) for k, x in r.values.items()}
    assert said["sk38"]["answer"] == "yes" and said["sk38"]["gain"] > 0.05 and said["sk38"]["later_winters"] == 4
    assert said["slab"]["answer"] != "yes" and said["size"]["answer"] != "yes"
    none = R.judge(r, r.values["sk38"], _rate(r, {}))
    assert none["answer"] == "no" and none["scores"]["weather"] > 0.7 and abs(none["scores"]["alone"] - 0.5) < 0.05


def test_thin_winters_are_left_out_and_too_few_is_said():
    r = _readings()
    y = _rate(r, {"sk38": 1.0})
    y[r.season_of_day >= 3] = np.nan
    assert R.judge(r, r.values["sk38"], y) == {"rated_days": 240, "winters": SEASONS[:3], "answer": "too few records"}
    y = _rate(r, {"sk38": 1.0})
    y[r.season_of_day >= 4] = np.nan                                      # the later winters are not there: no yes without them
    assert R.judge(r, r.values["sk38"], y)["answer"] == "can't tell"


def test_a_file_past_the_last_winter_or_a_broken_one_is_refused(tmp_path):
    with pytest.raises(guard.VaultError, match="2026-27 is not read"):
        R.load(_file(tmp_path, _readings(seasons=[*SEASONS, "2026-2027"])))
    f = _file(tmp_path)
    assert R.load(f)[0].dates[0] == dt.date(2018, 11, 1)
    f.write_bytes(f.read_bytes()[:200])
    with pytest.raises(guard.VaultError, match="could not be read"):
        R.load(f)
    with pytest.raises(guard.VaultError, match="No readings file"):
        R.load(tmp_path / "none.npz")


HEADS = ("uuid,obDate,locations,comment,hazardRatingAlpine,hazardRatingTreeline,avProblem1_uuid,avProblem1_character,avProblem1_sensitivity,"
         "avProblem1_distribution,avProblem1_pwls,avProblem1_aspectElevation_Alpine,avProblem1_sizeMin,avProblem1_sizeMax")
WORDS = {1: "Low", 2: "Moderate", 3: "Considerable", 4: "High", 5: "Extreme"}


def _vault(tmp_path, r, y, heads=HEADS, exclusions="[]"):
    """An invented vault in the layout of InfoEx's own download: a morning and an afternoon assessment for every rated day."""
    v = tmp_path / "vault"
    (v / "incoming").mkdir(parents=True)
    (v / guard.MARKER).write_text(json.dumps({"kind": "fake-samples"}))
    (v / "settings.yaml").write_text(f"fatality_exclusions: {exclusions}\n")
    rows = []
    for i, (d, level) in enumerate(zip(r.dates, y, strict=True)):
        for part in ("am", "pm"):
            prob = f"p{i}{part},Persistent slab,Reactive,{'Widespread' if level >= 3 else 'Isolated'},,N NE,1,{min(level, 4)}" if level >= 2 else ",,,,,,,"
            rows.append(f"h{i}{part},{d},Region,SECRET WORDS,{WORDS[int(level)]},{int(level)},{prob}")
    text = FAKE_MARKER + "\n\n****hazardRating****\n" + "\n".join([heads, *rows]) + "\n\n"
    (v / "incoming" / "operationData.csv").write_text(text.replace("\n", "\r\n"), newline="")
    return v


def _run(vault, f, *more):
    return CliRunner().invoke(cli.app, ["ratings", str(vault), "--file", str(f), *more])


def test_the_command_reads_once_and_keeps_everything_in_the_vault(tmp_path):
    r = _readings()
    y = _rate(r, {"sk38": 1.0})
    f = _file(tmp_path, r)
    day = r.dates[7]
    vault = _vault(tmp_path, r, y, exclusions=f"[{{date: {day}}}]")
    before = {p for p in tmp_path.rglob("*") if p.is_file()}
    look = _run(vault, f, "--columns")
    assert look.exit_code == 0 and "hazardRatingAlpine" in look.output and "Nothing was scored" in look.output
    assert f"alpine hazard rating: {len(y) - 1}" in look.output and {p for p in tmp_path.rglob("*") if p.is_file()} == before
    out = _run(vault, f)
    assert out.exit_code == 0, out.output
    new = {p for p in tmp_path.rglob("*") if p.is_file()} - before
    assert {p.relative_to(vault).as_posix() for p in new} == {"hazard-ratings/answer.md", "hazard-ratings/result.json"}
    text = (vault / "hazard-ratings" / "answer.md").read_text()
    said = json.loads((vault / "hazard-ratings" / "result.json").read_text())["rulers"]
    y[7] = np.nan
    direct = R.judge(r, r.values["sk38"], y)
    assert said["rating"]["sk38"]["answer"] == direct["answer"] == "yes" and said["rating"]["sk38"]["gain"] == pytest.approx(direct["gain"])
    assert said["size"]["sk38"]["rated_days"] == int((y >= 2).sum()) and said["likelihood"]["sk38"]["rated_days"] == len(y) - 1
    assert "not an avalanche forecast" in text and "SECRET" not in text + out.output and "Yes" not in out.output and "0." not in out.output
    again = _run(vault, _file(tmp_path, _readings(seed=5), "other.npz"), "--show")      # another file does not buy a second look
    assert "read once" in again.output and text in again.output
    s = vault / "settings.yaml"
    s.write_text("fatality_exclusions: []\n")
    assert "read once" not in _run(vault, f).output                                     # a changed fatality list makes it again


def test_without_a_rating_column_nothing_is_scored_and_the_headings_are_named(tmp_path):
    r = _readings()
    heads = HEADS.replace("hazardRatingAlpine", "oddOne").replace("hazardRatingTreeline", "oddTwo")
    vault = _vault(tmp_path, r, _rate(r, {}), heads)
    out = _run(vault, _file(tmp_path, r))
    assert out.exit_code == 2 and "oddOne" in out.output and "rating_alp" in out.output and not (vault / "hazard-ratings").exists()
    (vault / "settings.yaml").write_text("fatality_exclusions: []\ncolumns:\n  hazard:\n    rating_alp: [oddOne]\n")
    assert _run(vault, _file(tmp_path, r)).exit_code == 0


def test_a_real_vault_refuses_an_ai_tool_and_a_real_looking_file(tmp_path, monkeypatch):
    r = _readings()
    vault = _vault(tmp_path, r, _rate(r, {}))
    data = vault / "incoming" / "operationData.csv"
    data.write_text(data.read_text().replace(FAKE_MARKER, "", 1))
    assert _run(vault, _file(tmp_path, r)).exit_code != 0 and not (vault / "hazard-ratings").exists()
    (vault / guard.MARKER).write_text('{"kind": "real"}')
    monkeypatch.setenv("CLAUDECODE", "1")
    assert _run(vault, _file(tmp_path, r)).exit_code != 0 and not (vault / "hazard-ratings").exists()
