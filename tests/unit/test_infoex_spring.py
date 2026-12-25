"""The spring check of the frozen model against the blind winter's records (ADR-893), on invented layers only."""

import datetime as dt
import json

import pytest

from snowagent.infoex import spring
from snowagent.infoex.guard import VaultError
from snowagent.infoex.settings import Settings
from snowagent.infoex.train import Observed

OPEN = [f"{y}-{y + 1}" for y in range(2012, 2023)]
MODEL = {"bow_summit": [(dt.date(2026, 11, 20), "FC"), (dt.date(2027, 1, 8), "SH"), (dt.date(2027, 2, 14), "FC")]}


def layers(season: str, shift: int) -> list:
    y = int(season[:4])
    return [(dt.date(y, 11, 20) + dt.timedelta(days=shift), "FC"), (dt.date(y + 1, 1, 8) + dt.timedelta(days=shift), "SH"),
            (dt.date(y + 1, 2, 14) + dt.timedelta(days=shift), "FC"), (dt.date(y + 1, 3, 9), "SH"), (dt.date(y + 1, 3, 28), "FC")]


def records(own_shift: int, winters=OPEN) -> Observed:
    obs = {("bow_summit", s): layers(s, 9 + i) for i, s in enumerate(winters)}
    return Observed(obs | {("bow_summit", spring.WINTER): layers(spring.WINTER, own_shift)}, {})


def test_it_opens_only_after_the_season():
    with pytest.raises(VaultError, match="opens on 2027-07-01"):
        spring.may_open(False, dt.date(2027, 6, 30))
    spring.may_open(False, dt.date(2027, 7, 1))


def test_the_right_winter_must_beat_every_other():
    own, others, n = spring.compare(records(1), MODEL)
    assert n == 5 and len(others) == 11 and own > max(others.values())
    own, others, _ = spring.compare(records(12), MODEL)
    assert any(v >= own for v in others.values())


def test_too_few_records_end_the_check():
    with pytest.raises(VaultError, match="Too few other winters"):
        spring.compare(records(1, OPEN[:8]), MODEL)
    obs = records(1)
    obs.layers[("bow_summit", spring.WINTER)] = obs.layers[("bow_summit", spring.WINTER)][:4]
    with pytest.raises(VaultError, match="Too few dated weak layers"):
        spring.compare(obs, MODEL)


def test_the_locked_winters_are_not_read_and_the_answer_stays_in_the_vault(tmp_path, monkeypatch):
    seen = {}

    def observed(data, st, join, ok):
        seen.update(last=st.last_season, ok=[s for s in ("2022-2023", "2023-2024", "2025-2026", spring.WINTER, "2027-2028") if ok(s)])
        return records(1)

    monkeypatch.setattr(spring.T, "observed", observed)
    f = tmp_path / "model.json"
    f.write_text(json.dumps({"format": 1, "season": spring.WINTER, "layers": {"bow_summit": [[str(d), k] for d, k in MODEL["bow_summit"]]}}))
    out = spring.answer(tmp_path / "vault", {}, Settings(fatality_exclusions=[]), f)
    assert seen == {"last": spring.WINTER, "ok": ["2022-2023", spring.WINTER]}
    assert out == spring.existing(tmp_path / "vault") and "**Yes" in out.read_text()


def test_a_model_file_for_another_winter_is_refused(tmp_path):
    f = tmp_path / "model.json"
    f.write_text(json.dumps({"format": 1, "season": "2025-2026", "layers": {}}))
    with pytest.raises(VaultError, match="not for the 2026-2027 check"):
        spring.load_model(f)
