"""InfoEx tools: the owner's private reports (ADR-898). Invented records only."""

import datetime as dt
import json

import pytest
from typer.testing import CliRunner

from snowagent.infoex import FAKE_MARKER, cli, guard, reports, settings
from snowagent.infoex import reports as R

SEASON = "2015-2016"
D0 = dt.date(2015, 11, 1)
SECRET = "ZZ-private-note-ZZ"
PWL = "uuid,pwlUUID,locations,obDate,comment,crystalType,crystalType2,depthMax,depthMin,pwl,status"
WX = "uuid,obDate,locations,observers,hs,hn24,tempMax,tempMin,comments"


def _winter(mode="station") -> R.Winter:
    """Two centimetres of snow a day; facets buried 10 December, a crust 5 January."""
    days = [D0 + dt.timedelta(days=i) for i in range(150)]
    burial, crust = dt.date(2015, 12, 10), dt.date(2016, 1, 5)
    tracks = [{"kind": k, "basal": False, "weak": k != "CR", "buried": b, "days": {d: [2.0 * (d - b).days, 3.0] for d in days if d > b}}
              for k, b in (("FC", burial), ("CR", crust))]
    return R.Winter(mode, {d: i for i, d in enumerate(days)}, [[2.0 * (i - j) for j in range(i + 1)] for i in range(150)],
                    {d: 50 + 2.0 * i for i, d in enumerate(days)}, tracks, {d: [-10.0, -5.0, 2.0, 1.5] for d in days})


MODEL = {("bow_summit", SEASON): _winter()}


def _layer(burial, family="FC", **depths) -> R.Layer:
    return R.Layer(SEASON, burial, family, {"bow_summit"}, depths={burial + dt.timedelta(days=int(k[1:])): v for k, v in depths.items()})


def _reason(layer, snow=None) -> str | None:
    x = R.judge_depths(MODEL, R.Records([layer], 0, [], {"bow_summit": snow or {}}))[0]
    return x["reason"] if x["wrong"] else "right"


def test_reasons_for_a_wrong_depth():
    b = dt.date(2015, 12, 10)
    assert _reason(_layer(b, d14=(25, 35), d28=(50, 60))) == "right"
    assert _reason(_layer(b, d14=(60, 70), d28=(110, 120))) == "early"
    assert _reason(_layer(b, d14=(25, 30), d28=(90, 100), d35=(110, 120))) == "later"
    assert _reason(_layer(b, d28=(90, 100))) == "unknown"
    assert _reason(_layer(b, d28=(72, 72), d30=(76, 76))) == "date"  # 6 cm in 3 days
    day = b + dt.timedelta(days=28)
    assert _reason(_layer(b, d28=(110, 114)), {day: 2 * MODEL[("bow_summit", SEASON)].hs[day]}) == "total"


@pytest.mark.parametrize("burial,family,want", [
    (dt.date(2015, 12, 12), "SH", "found"), (dt.date(2016, 1, 5), "CR", "found"), (dt.date(2016, 1, 6), "FC", "type"),
    (dt.date(2015, 12, 17), "FC", "date"), (dt.date(2016, 2, 15), "FC", "nothing")])
def test_why_a_layer_is_missing(burial, family, want):
    assert R.look(_layer(burial, family), MODEL) == want


def test_weak_snow_at_the_recorded_depth_and_a_layer_never_buried():
    b = dt.date(2016, 2, 15)
    on = (b + dt.timedelta(days=20) - dt.date(2015, 12, 10)).days * 2.0
    assert R.look(_layer(b, d20=(on, on)), MODEL) == "depth"
    w = _winter()
    w.marks = [[0.0] * len(m) for m in w.marks]
    assert R.look(_layer(b), {("bow_summit", SEASON): w}) == "snow"


def test_luck_between_winters():
    assert R.by_luck({"a": [1.0] * 8, "b": [0.0] * 8, "c": [0.0] * 8}) < 0.01
    assert R.by_luck({"a": [0.0, 1.0] * 4, "b": [1.0, 0.0] * 4, "c": [0.0, 1.0] * 4}) > 0.5
    assert R.by_luck({"a": [1.0], "b": [0.0]}) is None


def _vault(tmp, exclusions="[]"):
    v = tmp / "vault"
    (v / "incoming").mkdir(parents=True)
    (v / guard.MARKER).write_text(json.dumps({"kind": "fake-samples"}))
    (v / "settings.yaml").write_text(f"fatality_exclusions: {exclusions}\nlocations: {{Plot A: bow_summit}}\n")
    pwl = [f"q{y}{i},L{y}{i},Region,{y + 1}-0{m}-10,{SECRET},FC,,60,50,Jan {i + 3} {y + 1},Active"
           for y in (2015, 2024) for i in range(6) for m in (2, 3)]
    wx = [f"w{i},2016-02-{i + 1:02d},Plot A,{SECRET},150,3,-4,-12,{SECRET}" for i in range(20)]
    text = f"{FAKE_MARKER}\n\n****pwlAssessment****\n{PWL}\n" + "\n".join(pwl) + f"\n\n****weather****\n{WX}\n" + "\n".join(wx) + "\n"
    (v / "incoming" / "operationData.csv").write_text(text)
    return v


def test_reports_stay_in_the_vault_and_leave_out_the_locked_winters(tmp_path, monkeypatch):
    v = _vault(tmp_path)
    monkeypatch.chdir(tmp_path)
    before = {p for p in tmp_path.rglob("*")}
    r = CliRunner().invoke(cli.app, ["reports", str(v), "--no-read"])
    assert r.exit_code == 0, r.output
    new = [p for p in tmp_path.rglob("*") if p not in before]
    assert new and all((v / "reports") in [p, *p.parents] for p in new)
    names = sorted(p.name for p in new if p.is_file())
    assert names == ["0-summary.txt", "1-wrong-depth.txt", "2-worst-winters.txt", "3-missed-layers.txt"]
    text = "".join(p.read_text() for p in new if p.is_file())
    assert "2015-2016" in text and "2024-2025" not in text and SECRET not in text
    assert "Jan" not in r.output and "2015" not in r.output and SECRET not in r.output  # nothing about them on screen
    assert "6 of 6 dated layers" in text or "of 6 dated layers" in text
    r = CliRunner().invoke(cli.app, ["reports", str(v), "--last"])
    assert r.exit_code == 0 and "LAYERS IT MISSES" in r.output


def test_fatality_list_is_needed_and_used(tmp_path):
    v = _vault(tmp_path, "[{date: 2016-02-10}, {date: 2016-03-10}]")
    r = CliRunner().invoke(cli.app, ["reports", str(v)])
    assert r.exit_code == 0 and "No dated weak layer" in r.output
    (v / "settings.yaml").write_text("fatality_exclusions:\n")
    r = CliRunner().invoke(cli.app, ["reports", str(v)])
    assert r.exit_code == 2 and "fatality_exclusions" in r.output


def test_an_error_shows_its_place_but_not_its_message(tmp_path, monkeypatch):
    monkeypatch.setattr(reports, "judge_layers", lambda *a: (_ for _ in ()).throw(ValueError(SECRET)))
    r = CliRunner().invoke(cli.app, ["reports", str(_vault(tmp_path))])
    assert r.exit_code == 2 and "ValueError at" in r.output and SECRET not in r.output


def test_an_empty_vault_still_gives_reports(tmp_path):
    texts = R.build({}, settings.Settings(fatality_exclusions=[]), R.load_model())
    assert len(texts) == 4 and "can't be judged" in texts["0-summary.txt"]


def test_the_model_file_holds_open_winters_only():
    m = R.load_model()
    assert len(m) == 33 and max(s for _, s in m) == "2022-2023"
