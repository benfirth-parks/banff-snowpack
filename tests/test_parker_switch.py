"""ADR-239: the Parker SNOWPACK switch (off by default) and its one spring check."""

import json
from datetime import UTC, datetime

import pandas as pd
import pytest

from snowagent.lab.services import parker_switch as ps


@pytest.fixture
def cfg():
    return ps.load_switch()


def test_switch_is_off_and_pinned(cfg):
    assert cfg.enabled is False
    assert cfg.site_codes == ["PARK"]
    assert set(cfg.alternatives) == {"best_snowpack", "adriana"}
    assert cfg.check.season == "2026-2027"
    assert cfg.check.primary == "best_snowpack"


def test_alternatives_are_the_pinned_snowpack_genomes(cfg):
    from snowagent.lab.settings import load_lab_config

    spec = load_lab_config().genome
    for alt in cfg.alternatives.values():
        g = alt.checked_genome(spec)
        assert g.family.value == "snowpack"
        assert g.genome_hash == alt.genome_hash


def test_changed_genome_is_refused(cfg):
    alt = cfg.alternatives["best_snowpack"].model_copy(update={"genome_hash": "0" * 64})
    with pytest.raises(ValueError, match="pinned"):
        alt.checked_genome()


def test_model_for_only_when_enabled_at_parker_with_a_pit_in_spring(cfg):
    apr = datetime(2027, 4, 10, 18, tzinfo=UTC)
    assert ps.model_for(cfg, "PARK", 1, apr) == "main"  # off by default
    on = cfg.model_copy(update={"enabled": True})
    assert ps.model_for(on, "PARK", 1, apr) == "best_snowpack"
    assert ps.model_for(on, "PARK", 0, apr) == "main"
    assert ps.model_for(on, "PARK", 2, apr, hide_pits=True) == "main"
    assert ps.model_for(on, "BOW", 1, apr) == "main"
    assert ps.model_for(on, "PARK", 1, datetime(2027, 1, 10, tzinfo=UTC)) == "main"  # winter: main model
    assert ps.model_for(on.model_copy(update={"spring_only": False}), "PARK", 1, datetime(2027, 1, 10, tzinfo=UTC)) \
        == "best_snowpack"
    assert ps.model_for(on.model_copy(update={"use": "adriana"}), "PARK", 1, apr) == "adriana"


def test_bad_key_refused(cfg):
    raw = cfg.model_dump()
    raw["use"] = "nobody"
    with pytest.raises(ValueError):
        ps.SwitchConfig.model_validate(raw)


def test_spring_window(cfg):
    r = cfg.check
    assert ps.in_spring(datetime(2027, 3, 1, 18, tzinfo=UTC), r)
    assert ps.in_spring(datetime(2027, 6, 30, 18, tzinfo=UTC), r)
    assert not ps.in_spring(datetime(2027, 2, 28, 18, tzinfo=UTC), r)
    assert not ps.in_spring(datetime(2026, 12, 15, 18, tzinfo=UTC), r)
    assert not ps.in_spring(datetime(2026, 3, 15, 18, tzinfo=UTC), r)  # last winter


def test_spring_pit_ids(cfg, tmp_path):
    f = tmp_path / "obs.jsonl"
    recs = [{"profile_id": "a", "obs_time_utc": "2027-03-10T19:00:00Z", "site_key": "parker_ridge"},
            {"profile_id": "b", "obs_time_utc": "2027-01-10T19:00:00Z", "site_key": "parker_ridge"},
            {"profile_id": "c", "obs_time_utc": "2027-04-02T19:00:00Z", "site_key": "bow_summit"},
            {"profile_id": "d", "obs_time_utc": "2022-04-02T19:00:00", "site_key": "parker_ridge"},
            {"profile_id": "e", "obs_time_utc": None, "site_key": "parker_ridge"}]
    f.write_text("\n".join(json.dumps(r) for r in recs))
    assert ps.spring_pit_ids(f, cfg, {"parker_ridge"}) == ["a"]
    assert ps.spring_pit_ids(f, cfg, {"parker_ridge"}, season="2021-2022") == ["d"]


def _rows(diff_c: float, diff_p: float, pits: int = 6) -> pd.DataFrame:
    rows = []
    for i in range(pits):
        for kind in ("n", "f"):
            cid = f"p{i}{kind}"
            base_c, base_p = 0.55 + 0.01 * i, 0.50
            rows.append({"case_id": cid, "pit_id": f"p{i}", "model": "main", "composite": base_c, "published": base_p})
            rows.append({"case_id": cid, "pit_id": f"p{i}", "model": "best_snowpack",
                         "composite": base_c + diff_c, "published": base_p + diff_p})
            rows.append({"case_id": cid, "pit_id": f"p{i}", "model": "adriana",
                         "composite": base_c + diff_c / 2, "published": base_p - 0.01})
    return pd.DataFrame(rows)


def test_summary_pass_takes_primary(cfg):
    s = ps.summarise(_rows(0.05, 0.03), cfg)
    assert s["pits"] == 6 and s["cases"] == 12
    assert s["alternatives"]["best_snowpack"]["passes"] is True
    assert s["alternatives"]["best_snowpack"]["composite"]["difference"] == pytest.approx(5.0)
    assert s["alternatives"]["adriana"]["passes"] is False  # behind on the published measure
    assert s["switch_takes"] == "best_snowpack"
    assert s["verdict"].startswith("pass")
    assert any("does not pass" in x for x in ps.report_lines(s))


def test_summary_needs_both_measures_and_enough_pits(cfg):
    assert ps.summarise(_rows(0.05, -0.01), cfg)["switch_takes"] is None
    assert ps.summarise(_rows(-0.02, 0.03), cfg)["switch_takes"] is None
    few = ps.summarise(_rows(0.05, 0.03, pits=3), cfg)
    assert few["switch_takes"] is None
    assert "only 3 spring pits" in few["alternatives"]["best_snowpack"]["why_not"][0]
    no_pub = _rows(0.05, 0.03).assign(published=float("nan"))
    s = ps.summarise(no_pub, cfg, "R is not installed")
    assert s["switch_takes"] is None and s["verdict"].startswith("fail")


def test_summary_empty(cfg):
    s = ps.summarise(pd.DataFrame(columns=["case_id", "pit_id", "model", "composite", "published"]), cfg)
    assert s["verdict"] == "no cases" and s["switch_takes"] is None


def test_check_guards(tmp_path):
    with pytest.raises(ValueError, match="rehearsal"):
        ps.run_check(rehearsal="2024-2025", out_dir=tmp_path)
    with pytest.raises(ValueError, match="rehearsal"):
        ps.run_check(rehearsal="2026-2027", out_dir=tmp_path)
    with pytest.raises(ValueError, match="once, after 2027-06-30"):
        ps.run_check(now=datetime(2027, 5, 1, tzinfo=UTC), out_dir=tmp_path)
    (tmp_path / "result.json").write_text("{}")
    with pytest.raises(FileExistsError):
        ps.run_check(now=datetime(2027, 7, 15, tzinfo=UTC), out_dir=tmp_path)
