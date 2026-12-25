"""InfoEx local-only tools (ADR-280): run checks, readers that never keep or print records, checks, no-show output.

Everything here runs on invented data: ``samples.make`` and the small hand-made model files below.
"""

import datetime as dt
import json
import os
import shutil
import signal
import subprocess
import warnings
from concurrent.futures import Future
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
import pytest
from typer.testing import CliRunner

from snowagent.infoex import (
    FAKE_MARKER,
    bank,
    checks,
    download,
    exclude,
    formats,
    guard,
    layerlink,
    model,
    plotlike,
    queue,
    report,
    samples,
    settings,
    sides,
    terms,
    train,
)
from snowagent.infoex.cli import app


@pytest.fixture(autouse=True)
def _environment_put_back():
    """Tests that run a worker in this process set the hardness fix file; later tests must not see it."""
    with mock.patch.dict(os.environ):
        yield


ROOT = Path(__file__).resolve().parents[2]
SEASON = "2025-2026"
D0 = dt.date(2025, 12, 1)
SECRET = "ZZ-private-observer-note-ZZ"


def _model_dir(tmp: Path) -> Path:
    """One plot-winter: a facet layer buried 10 Dec, 30-35 cm down, 150 cm of snow; deep slab flags rise in January."""
    days, flags = [], []
    for i in range(130):
        d = D0 + dt.timedelta(days=i)
        layers = []
        if d >= dt.date(2025, 12, 10):
            layers = [{"id": 1, "depth": 30.0, "dz": 5.0, "grain": "FC", "weak": True, "status": "dormant"}]
        days.append({"t": d.isoformat(), "hs": 150.0, "layers": layers, "hints": []})
        on = 1 if dt.date(2026, 1, 5) <= d <= dt.date(2026, 1, 20) else 0
        flags.append({"t": d.isoformat(), "a": [on, on, 0, None]})
    tracks = [{"id": 1, "name": "Dec 10 facets", "kind": "FC", "basal": False, "buried": "2025-12-10", "weak": True,
               "first": "2025-12-09", "last": "2026-04-09", "gone": None, "depth": []},
              {"id": 2, "name": "Jan 30 facets", "kind": "FC", "basal": False, "buried": "2026-01-30", "weak": True,
               "first": "2026-01-29", "last": "2026-02-20", "gone": "2026-02-25", "depth": []}]
    m = tmp / "model"
    (m / "weak_layers").mkdir(parents=True)
    (m / "deep_slab").mkdir()
    (m / "weak_layers" / f"bow_summit_{SEASON}.json").write_text(json.dumps(
        {"days": days, "tracks": tracks, "run_id": "test-run", "forcing_hash": "f", "restarts": []}))
    (m / "deep_slab" / f"bow_summit_{SEASON}.json").write_text(json.dumps(
        {"keys": ["weak_layer", "loading", "rain", "avalanches"], "days": flags, "run_id": "test-run"}))
    return m


def _settings(**kw) -> settings.Settings:
    return settings.Settings(**({"first_season": SEASON, "plots": ["bow_summit"], "region_wide_plots": ["bow_summit"],
                                "locations": {"Plot A": "bow_summit"}} | kw))


def _real_vault(tmp: Path) -> Path:
    v = tmp / "vault"
    v.mkdir()
    (v / guard.MARKER).write_text(json.dumps({"kind": "real"}))
    return v


# ------------------------------------------------------------------------------------------------ run checks

def test_real_vault_refused_under_ai_agent(tmp_path):
    v = _real_vault(tmp_path)
    with pytest.raises(guard.VaultError, match="AI coding agent"):
        guard.open_vault(v, env={"CLAUDECODE": "1"}, is_tty=True, encrypted=True)
    with pytest.raises(guard.VaultError, match="AI coding agent"):
        guard.open_vault(v, env={"CLAUDE_CODE_SOMETHING_NEW": "x"}, is_tty=True, encrypted=True)


def test_real_vault_needs_terminal_and_encryption(tmp_path):
    v = _real_vault(tmp_path)
    with pytest.raises(guard.VaultError, match="interactive terminal"):
        guard.open_vault(v, env={}, is_tty=False, encrypted=True)
    with pytest.raises(guard.VaultError, match="not encrypted"):
        guard.open_vault(v, env={}, is_tty=True, encrypted=False)
    with pytest.raises(guard.VaultError, match="encrypted volume"):
        guard.open_vault(v, env={}, is_tty=True, encrypted=None)
    assert guard.open_vault(v, env={}, is_tty=True, encrypted=True).kind == "real"


@pytest.mark.parametrize(("volume", "mounted_at", "image", "want"), [
    ({}, "vault", {"encrypted": True}, True),         # encrypted image, plain volume inside it: the normal vault
    ({}, "vault", {"encrypted": False}, False),       # plain disk image
    ({}, "vault", None, None),                        # image found but macOS gives no answer
    ({}, "elsewhere", {"encrypted": True}, False),    # some other encrypted image is open, not this volume's
    ({"FileVault": True}, "elsewhere", None, True),   # an encrypted volume that is not an image
    (None, "vault", {"encrypted": True}, None),
])
def test_encryption_is_read_from_the_disk_image(tmp_path, monkeypatch, volume, mounted_at, image, want):
    root = (tmp_path / "vault").resolve()
    (root / "incoming").mkdir(parents=True)
    answers = {
        ("diskutil", "info"): volume,
        ("hdiutil", "info"): {"images": [{"image-path": "/x/InfoEx.sparsebundle", "system-entities": [
            {"dev-entry": "/dev/disk5"}, {"dev-entry": "/dev/disk6s1", "mount-point": str(tmp_path.resolve() / mounted_at)}]}]},
        ("hdiutil", "isencrypted"): image,
    }

    def run(cmd, **kw):
        ans = answers[tuple(cmd[:2])]
        if ans is None:
            raise subprocess.CalledProcessError(1, cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=guard.plistlib.dumps(ans))

    monkeypatch.setattr(guard.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(guard.subprocess, "run", run)
    monkeypatch.setattr(Path, "is_mount", lambda p: p == root)
    assert guard.volume_encrypted(root / "incoming") is want


@pytest.mark.parametrize(("listed", "token", "want"), [
    (True, None, True),                       # macOS lists the open image as encrypted
    (None, b"encrcdsa\0\0\0\2 keys", True),   # its header says so
    (None, b"keys" * 9 + b"cdsaencr\0\0\0\1", True),
    (None, b"", False),                       # a plain bundle has an empty token
    (False, None, False),
    (None, b"something else", None),
    (None, None, None),
])
def test_open_image_that_isencrypted_cannot_answer_for(tmp_path, monkeypatch, listed, token, want):
    """``hdiutil isencrypted`` gave no answer for the owner's open vault."""
    monkeypatch.setattr(guard, "_mac_plist", lambda *cmd: None)
    if token is not None:
        (tmp_path / "token").write_bytes(token)
    img = {"image-path": str(tmp_path)} | ({} if listed is None else {"image-encrypted": listed})
    notes = []
    assert guard._image_encrypted(img, notes) is want
    assert notes and str(tmp_path) not in " ".join(notes)


def test_real_vault_refused_in_repo_or_cloud_folder(tmp_path):
    assert guard.path_problems(ROOT / "data" / "infoex")
    home = tmp_path / "home"
    assert any("cloud" in p for p in guard.path_problems(home / "Library/CloudStorage/x/InfoEx", home=home))
    assert any("cloud" in p for p in guard.path_problems(home / "Dropbox/InfoEx", home=home))
    assert guard.path_problems(Path("/Volumes/InfoEx"), home=home) == []


def test_not_a_vault(tmp_path):
    with pytest.raises(guard.VaultError, match="not an InfoEx vault"):
        guard.open_vault(tmp_path)


def test_sample_vault_refuses_unmarked_file(tmp_path):
    v = samples.make(tmp_path / "sv", seasons=(SEASON,))
    (v / "incoming" / "export.csv").write_text("Date,Size,Trigger\n2026-01-01,2,Na\n")
    with pytest.raises(guard.VaultError, match="no FAKE SAMPLE marker"):
        formats.read_folder(v / "incoming", fake=True)


# ------------------------------------------------------------------------------------------------ readers

def test_reader_keeps_only_listed_fields_and_never_quotes_cells(tmp_path):
    f = tmp_path / "avalanche_obs.csv"
    f.write_text(FAKE_MARKER + "\nDate,Location,Size,Trigger,Observer,Comments,Slab Thickness\n"
                 f"2026-01-05,Plot A,D2.5,Na,{SECRET},{SECRET},{SECRET}\n2026-01-06,Plot A,2,Sc,x,y,80\n")
    t = formats.read_table(f)
    assert t.kind == "avalanche"
    assert "Observer" in t.unknown_headings and "Comments" in t.unknown_headings
    assert SECRET not in t.frame.to_csv()
    assert t.frame["size"].tolist() == [2.5, 2.0]
    assert t.bad_cells == {"slab_cm": 1}
    bad = tmp_path / "broken.csv"
    bad.write_text(f'Date,Size,Trigger\n2026-01-05,2,Na\n2026-01-06,"{SECRET},3\n')
    with pytest.raises(guard.VaultError) as e:
        formats.read_table(bad)
    assert SECRET not in str(e.value)


def test_detect_kinds():
    assert formats.detect_kind(["Date", "Test", "Result", "Depth"]) == "test"
    assert formats.detect_kind(["Date", "Layer Name", "Burial Date", "Status"]) == "pwl"
    assert formats.detect_kind(["Date", "Elevation Band", "Problem", "Likelihood"]) == "hazard"
    assert formats.detect_kind(["Date", "Top", "Bottom", "Grain Form", "Hardness"]) == "profile"
    assert formats.detect_kind(["Date", "HS", "HN24"]) == "weather"
    assert formats.detect_kind(["Name", "Comment"]) is None
    extra = {"avalanche": {"size": ["Sz"], "trigger": ["Trig"]}}
    assert formats.detect_kind(["Date", "Sz", "Trig"], extra=extra) == "avalanche"


def test_terms():
    assert [terms.grain_family(x) for x in ("FCxr", "SHsu", "Dec 9 SH", "Nov 19 crust", "Shallow", "PP")] == \
        ["FC", "SH", "SH", "CR", None, None]
    assert terms.date_in_name("Dec 9 SH", SEASON) == dt.date(2025, 12, 9)
    assert terms.date_in_name("Feb 14 crust", SEASON) == dt.date(2026, 2, 14)
    assert terms.test_outcome("ECT", "ECTP12") == (True, True)
    assert terms.test_outcome("ECT", "ECTN20") == (True, False)
    assert terms.test_outcome("ECT", "ECTX") == (False, False)
    assert terms.test_outcome("PST", "45/100 End") == (True, True)
    assert terms.test_outcome("CT", "CTM15", "SP") == (True, True)
    assert terms.test_outcome("CT", "CTN") == (False, False)
    assert terms.likelihood("Very likely") == 4 and terms.likelihood("x") is None
    assert terms.problem_kind("Deep Persistent Slab") == "deep persistent"
    assert terms.season_of(dt.date(2026, 1, 3)) == SEASON


# ------------------------------------------------------------------------------------------------ checks

def test_auc():
    assert checks.auc(np.array([3.0, 4.0, 1.0, 2.0]), np.array([True, True, False, False])) == 1.0
    assert checks.auc(np.array([1.0, 1.0, 1.0, 1.0]), np.array([True, False, True, False])) == 0.5
    assert checks.auc(np.array([1.0, 2.0]), np.array([False, False])) is None


def test_pwl_check(tmp_path):
    md = model.load(_model_dir(tmp_path))
    pwl = pd.DataFrame([
        {"date_local": dt.date(2025, 12, 20), "layer_name": "Dec 11 FC", "burial_date": None, "grain": "FC",
         "status": "Active"},
        {"date_local": dt.date(2026, 2, 20), "layer_name": "Dec 11 FC", "burial_date": None, "grain": "FC",
         "status": "Dormant"},
        {"date_local": dt.date(2026, 1, 3), "layer_name": "Jan 2 SH", "burial_date": dt.date(2026, 1, 2),
         "grain": "SH", "status": "Active"}])
    s, det = checks.pwl_check(pwl, md, _settings())
    assert s["n"] == 2
    assert s["found_any_weak_layer"] == 0.5 and s["found_same_grain"] == 0.5
    assert s["burial_error_days_median"] == 1.0
    assert s["model_weak_layers"] == {"n": 2, "share_not_named_by_infoex": 0.5}  # the Jan 30 layer
    assert 0.0 <= s["found_by_chance"] <= 1.0


def test_tests_check(tmp_path):
    md = model.load(_model_dir(tmp_path))
    t = pd.DataFrame([
        {"date_local": dt.date(2026, 1, 10), "location": "Plot A", "test_type": "ECT", "result": "ECTP14",
         "depth_cm": 33.0, "hs_cm": 150.0, "layer_grain": "FC"},
        {"date_local": dt.date(2026, 1, 10), "location": "Plot A", "test_type": "CT", "result": "CTH25",
         "fracture": "BRK", "depth_cm": 100.0, "hs_cm": 150.0, "layer_grain": "RG"},
        {"date_local": dt.date(2026, 1, 10), "location": "Plot A", "test_type": "ECT", "result": "ECTX",
         "depth_cm": 50.0, "hs_cm": 150.0},
        {"date_local": dt.date(2026, 1, 10), "location": "Elsewhere", "test_type": "ECT", "result": "ECTP3",
         "depth_cm": 33.0}])
    s, _ = checks.tests_check(t, md, _settings())
    assert s["n"] == 2  # no-fracture test and the unplaced test left out
    assert s["all_failures"]["hit"] == 0.5 and s["reactive"] == {"n": 1, "hit": 1.0, "chance": pytest.approx(25 / 150, abs=1e-3),
                                                                 "hit_depth_scaled_to_model_hs": 1.0, "n_scaled": 1}


def test_avalanche_check(tmp_path):
    md = model.load(_model_dir(tmp_path))
    av = pd.DataFrame([{"date_local": dt.date(2026, 1, d), "location": "Plot A", "size": 2.5, "trigger": "Na",
                        "character": "Persistent slab", "slab_cm": 60.0} for d in (8, 12, 16)])
    s, _ = checks.avalanche_check(av, md, _settings())
    assert s["persistent"]["deep_slab_flags"]["auc"] > 0.9  # flags were on around those days
    assert s["deep"]["deep_slab_flags"]["events"] == 0


def test_hazard_and_profile_and_weather(tmp_path):
    md = model.load(_model_dir(tmp_path))
    hz = pd.DataFrame([{"date_local": D0 + dt.timedelta(days=i), "elev_band": "TL",
                        "problem": "Persistent slab" if 35 <= i <= 50 else "Storm slab", "likelihood": "Likely"}
                       for i in range(0, 120, 3)])
    s, _ = checks.hazard_check(hz, md, _settings())
    assert s["TL"]["deep_slab_flags"]["persistent_problem"]["auc"] > 0.8
    pr = pd.DataFrame([{"date_local": dt.date(2026, 1, 10), "location": "Plot A", "profile_id": "p1", "hs_cm": 140.0,
                        "top_cm": a, "bottom_cm": b, "grain": g} for a, b, g in
                       ((140, 112, "RG"), (112, 106, "FC"), (106, 0, "RG"))])
    s, _ = checks.profile_check(pr, md, _settings())
    assert s["observed_persistent_layers_found"] == 1.0 and s["hs_bias_cm"] == 10.0
    wx = pd.DataFrame([{"date_local": dt.date(2026, 1, 10), "location": "Plot A", "hs_cm": 160.0}])
    s, _ = checks.weather_check(wx, md, _settings())
    assert s["hs_bias_cm"] == -10.0


def test_blind_winter_left_out(tmp_path):
    md = model.load(_model_dir(tmp_path))
    st = _settings()
    t = pd.DataFrame([{"date_local": dt.date(2026, 12, 15), "location": "Plot A", "test_type": "ECT",
                       "result": "ECTP14", "depth_cm": 33.0}])
    assert checks.tests_check(t, md, st)[0] == {"n": 0}


# ------------------------------------------------------------------------------------------------ command line

def test_score_shows_nothing_by_default(tmp_path):
    v = samples.make(tmp_path / "sv", seasons=(SEASON,))
    m = _model_dir(tmp_path)
    r = CliRunner().invoke(app, ["score", str(v), "--model-dir", str(m)])
    assert r.exit_code == 0, r.output
    assert "Nothing about them is shown" in r.output
    for word in ("found", "auc", "hit", "bias"):
        assert word not in r.output
    out = sorted((v / "results").iterdir())[-1]
    data = json.loads((out / "summary.json").read_text())
    assert data["meta"]["model_files"][0]["run_id"] == "test-run"
    assert {"pwl", "test", "avalanche", "hazard", "profile", "weather"} <= set(data["checks"])
    r = CliRunner().invoke(app, ["score", str(v), "--model-dir", str(m), "--show"])
    assert "auc" in r.output


def test_export_summary_off_by_default_and_suppressed(tmp_path):
    v = samples.make(tmp_path / "sv", seasons=(SEASON,))
    m = _model_dir(tmp_path)
    CliRunner().invoke(app, ["score", str(v), "--model-dir", str(m)])
    r = CliRunner().invoke(app, ["export-summary", str(v)])
    assert r.exit_code == 2 and "allow_summary_export is off" in r.output
    st = v / "settings.yaml"
    st.write_text(st.read_text().replace("allow_summary_export: false", "allow_summary_export: true"))
    r = CliRunner().invoke(app, ["export-summary", str(v)])
    assert r.exit_code == 0, r.output
    shared = json.loads(next((v / "share").glob("*.json")).read_text())
    assert "settings" not in json.dumps(shared) and "Sample Plot" not in json.dumps(shared)
    assert report.suppress({"n": 3, "auc": 0.9}, 10).startswith("suppressed")
    assert report.suppress({"a": {"n": 30, "auc": 0.6}}, 10) == {"a": {"n": 30, "auc": 0.6}}


def test_settings_template_parses():
    st = settings.Settings.model_validate(__import__("yaml").safe_load(settings.TEMPLATE))
    assert st.allow_summary_export is False and st.last_season == "2025-2026"
    assert not st.seasons_ok("2026-2027")


# ------------------------------------------------------------------------------------------------ fatality exclusions

def _records() -> dict[str, pd.DataFrame]:
    d = dt.date(2026, 1, 12)
    return {"avalanche": pd.DataFrame([
                {"date_local": d, "location": "Plot A", "size": 2.5},
                {"date_local": d, "location": "Plot B", "size": 1.0},
                {"date_local": d, "location": None, "size": 1.5},
                {"date_local": d, "location": "Unmapped", "size": 3.0},
                {"date_local": dt.date(2026, 1, 20), "location": "Plot A", "size": 2.0}]),
            "pwl": pd.DataFrame([{"date_local": pd.NaT, "layer_name": "Dec 11 FC", "status": "Active"},
                                 {"date_local": d, "layer_name": "Dec 11 FC", "status": "Active"}])}


def _excl(*entries) -> settings.Settings:
    return settings.Settings(first_season=SEASON, plots=["bow_summit", "simpson"],
                             locations={"Plot A": "bow_summit", "Plot B": "simpson"}, fatality_exclusions=list(entries))


def test_exclusion_without_place_drops_the_day_everywhere():
    out, counts, undated = exclude.apply(_records(), _excl({"date": "2026-01-12"}))
    assert out["avalanche"]["size"].tolist() == [2.0] and out["pwl"].empty
    assert counts == [5] and undated == 1


@pytest.mark.parametrize("place", ["bow_summit", "Plot A", " plot  a"])
def test_exclusion_with_place_keeps_only_records_clearly_elsewhere(place):
    out, _, _ = exclude.apply(_records(), _excl({"first": "2026-01-11", "last": "2026-01-13", "place": place}))
    assert out["avalanche"]["size"].tolist() == [1.0, 2.0]  # Plot B that day, and Plot A a week later


def test_exclusion_list_must_be_filled_in_and_valid():
    with pytest.raises(guard.VaultError, match="fatality_exclusions"):
        exclude.apply(_records(), settings.Settings())
    kept, counts, undated = exclude.apply(_records(), _excl())
    assert len(kept["avalanche"]) == 5 and counts == [] and undated == 0
    with pytest.raises(guard.VaultError, match="entry 1") as e:
        exclude.apply(_records(), _excl({"date": "2026-01-12", "place": "Misspelt"}))
    assert "Misspelt" not in str(e.value)
    for bad in ({"date": "2026-01-12", "palce": "x"}, {"first": "2026-01-12"}, {"place": "Plot A"},
                {"first": "2026-01-12", "last": "2026-01-11"}, {"date": "2026-01-12", "last": "2026-01-14"}):
        with pytest.raises(ValueError):
            _excl(bad)


def test_excluded_day_leaves_the_avalanche_comparison(tmp_path):
    md = model.load(_model_dir(tmp_path))
    av = pd.DataFrame([{"date_local": dt.date(2026, 1, d), "location": "Plot A", "size": 2.5, "trigger": "Na",
                        "character": "Persistent slab", "slab_cm": 60.0} for d in (8, 12)])
    st = _settings(fatality_exclusions=[{"date": "2026-01-12"}])
    kept, _, _ = exclude.apply({"avalanche": av}, st)
    _, det = checks.avalanche_check(kept["avalanche"], md, st)
    days = set(det["date"])
    assert not {dt.date(2026, 1, 11), dt.date(2026, 1, 12)} & days  # 11 Jan looks ahead to 12 Jan
    assert {dt.date(2026, 1, 10), dt.date(2026, 1, 13)} <= days


def test_exclusions_on_the_command_line(tmp_path):
    v = samples.make(tmp_path / "sv", seasons=(SEASON,))
    m = _model_dir(tmp_path)
    r = CliRunner().invoke(app, ["check", str(v)])
    assert r.exit_code == 0 and "entry 1:" in r.output and "2026-01-15" not in r.output
    assert CliRunner().invoke(app, ["score", str(v), "--model-dir", str(m)]).exit_code == 0
    out = sorted((v / "results").iterdir())[-1]
    for f in out.iterdir():
        if f.name != "details_pwl.csv":  # weak layer burial and end dates are not record dates
            assert "2026-01-15" not in f.read_text(), f.name
    st = v / "settings.yaml"
    text = st.read_text().replace("allow_summary_export: false", "allow_summary_export: true")
    st.write_text(text.replace("- date: 2026-01-15", "- date: 2026-01-16"))
    r = CliRunner().invoke(app, ["export-summary", str(v)])
    assert r.exit_code == 2 and "score` again" in r.output
    st.write_text(text.replace("\n  - date: 2026-01-15", ""))
    r = CliRunner().invoke(app, ["score", str(v), "--model-dir", str(m)])
    assert r.exit_code == 2 and "fatality_exclusions" in r.output
    assert len(list((v / "results").iterdir())) == 1


# ------------------------------------------------------------------------------------------------ repository safety

def test_no_infoex_records_tracked_in_repo():
    """No tracked file is a vault marker or an InfoEx-shaped CSV without the FAKE SAMPLE marker."""
    try:
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    for name in files.splitlines():
        p = ROOT / name
        assert p.name != guard.MARKER, name
        if p.suffix.lower() != ".csv" or not p.is_file():
            continue
        heads, _ = formats._headings(p)
        if formats.detect_kind(heads, p.name) not in (None, "weather"):  # weather tables look like station data
            assert p.read_text(errors="replace").startswith(FAKE_MARKER), f"{name} looks like an InfoEx export"


def test_gitignore_blocks_vaults():
    gi = (ROOT / ".gitignore").read_text()
    assert ".infoex-vault.json" in gi and "*.sparsebundle" in gi


# ------------------------------------------------------------------------------------ InfoEx's own stacked download

HEAD = {
    "avalanche": "uuid,obDate,operation,locations,observers,num,trigger,comments,character,depth,size,grainForm,pwls,occurrenceFrom",
    "snowpack": "uuid,obDate,operation,locations,exactLocations,elevation,hs,depth,snowProfile,snowStabilityTests,observers",
    "weather": "uuid,obDate,locations,observers,hs,hn24,tempMax,tempMin,comments",
    "hazardRating": "uuid,obDate,locations,comment,avProblem1_uuid,avProblem1_character,avProblem1_sensitivity,"
                    "avProblem1_distribution,avProblem1_aspectElevation_Alpine,avProblem1_aspectElevation_Treeline",
    "pwlAssessment": "uuid,pwlUUID,locations,obDate,comment,crystalType,crystalType2,depthMax,depthMin,pwl,status",
}


def _download(path: Path, tables: dict[str, list[str]], heads: dict | None = None) -> None:
    text = FAKE_MARKER + "\n\n"
    for name, rows in tables.items():
        text += f"****{name}****\n" + "\n".join([(heads or HEAD).get(name, "uuid,comments"), *rows]) + "\n\n"
    path.write_text(text.replace("\n", "\r\n"), newline="")


def _download_vault(tmp: Path) -> Path:
    v = tmp / "vault"
    (v / "incoming").mkdir(parents=True)
    (v / guard.MARKER).write_text(json.dumps({"kind": "fake-samples"}))
    (v / "settings.yaml").write_text(f"fatality_exclusions: []\nfirst_season: {SEASON}\nplots: [bow_summit]\n"
                                     f"region_wide_plots: [bow_summit]\nmodel_dir: {_model_dir(tmp)}\n")
    first = {
        "avalanche": [f'a1,2026-01-10,Op,"Plot A; Zone 9",{SECRET},2,Na,"{SECRET}\nsecond line, with a comma",Persistent slab,80-120,2.5,,Dec 10 FC,',
                      f"a2,2026/01/12,Op,Plot A,{SECRET},1,Sa,,Storm slab,40,1.5,,,2026-01-11"],
        "fieldSummary": [f"f1,{SECRET}"],
        "snowpack": [f's1,2026-01-10,Op,Zone 9,Plot A,2040,150,,,"CTM 15 (SP) down 33 on FC 2 mm {SECRET}\nECTN12 @ 90 cm",{SECRET}'],
        "weather": [f"w1,2026-01-10,Plot A,{SECRET},148,3,-4,-12.5,"],
        "hazardRating": [f"h1,2026-01-10,Region,{SECRET},p1,PERSISTENT_SLAB,Reactive,Specific,N NE,",
                         f"h2,2026-01-11,Region,{SECRET},,,,,,"],
        "pwlAssessment": [f"q1,L1,Region,2026-01-02,{SECRET},FC,,40,30,Dec 10 2025,Active",
                          f"q2,L1,Region,2026-02-02,{SECRET},FCxr,,60,50,Dec 10 2025,Dormant"],
    }
    _download(v / "incoming" / "operationData.csv", first)
    _download(v / "incoming" / "operationData (1).csv", {"avalanche": first["avalanche"][:1], "weather": first["weather"]})
    return v


def test_download_reads_each_table_and_keeps_no_wording(tmp_path):
    v = _download_vault(tmp_path)
    tables = formats.read_folder(v / "incoming", fake=True)
    data = formats.combine(tables)
    assert SECRET not in "".join(t.frame.to_csv() for t in tables)
    av = data["avalanche"]
    assert len(av) == 2 and av["slab_cm"].tolist() == [40.0, 100.0] or av["slab_cm"].tolist() == [100.0, 40.0]
    assert sorted(av["date_local"]) == [dt.date(2026, 1, 10), dt.date(2026, 1, 12)]
    t = data["test"]
    assert t["result"].tolist() == ["CTM15", "ECTN12"] and t["depth_cm"].tolist() == [33.0, 90.0]
    assert t["fracture"].tolist() == ["SP", None] and t["layer_grain"].tolist() == ["FC", None]
    assert data["weather"]["tmin_c"].tolist() == [-12.5]
    hz = data["hazard"]
    assert hz[hz["problem"].notna()][["elev_band", "likelihood_rank"]].to_numpy().tolist() == [["Alp", 5.0]]
    assert len(hz) == 6  # three bands on each of two assessments


def test_download_columns_may_change_between_files(tmp_path):
    f = tmp_path / "x.csv"
    _download(f, {"avalanche": ["a1,2026-01-10,3,Na"]}, {"avalanche": "uuid,obDate,sizeMax,trigger"})
    assert formats.combine(formats.read_folder(tmp_path, fake=True))["avalanche"]["size"].tolist() == [3.0]


def test_download_with_an_open_quote_is_refused_without_quoting_it(tmp_path):
    f = tmp_path / "x.csv"
    _download(f, {"weather": [f'w1,2026-01-10,Plot A,"{SECRET},1,1,1,1,'], "avalanche": ["a1,2026-01-10,,,,,,,,,,,,"]})
    with pytest.raises(guard.VaultError, match="not closed") as e:
        formats.read_folder(tmp_path, fake=True)
    assert SECRET not in str(e.value)


def test_download_on_the_command_line(tmp_path):
    v = _download_vault(tmp_path)
    run = CliRunner()
    r = run.invoke(app, ["locations", str(v)])
    assert r.exit_code == 0, r.output
    assert "Plot A" not in r.output and "3 place names" not in r.output  # Plot A and Zone 9
    f = v / "locations.yaml"
    assert '"Plot A":' in f.read_text() and '"Zone 9":' in f.read_text()
    f.write_text(f.read_text().replace('"Plot A": ', '"Plot A": bow_summit '))
    assert run.invoke(app, ["locations", str(v)]).exit_code == 0
    assert settings.load(v / "settings.yaml").locations == {"Plot A": "bow_summit"}  # kept when listed again
    r = run.invoke(app, ["check", str(v)])
    assert r.exit_code == 0, r.output
    assert "avalanche: 2 rows (1 repeats across files dropped)" in r.output
    assert "burial date in the layer name: 100% understood" in r.output
    assert SECRET not in r.output and "Zone 9" not in r.output
    r = run.invoke(app, ["score", str(v)])
    assert r.exit_code == 0, r.output
    summ = json.loads(next((v / "results").glob("*/summary.json")).read_text())["checks"]
    assert summ["pwl"]["n"] == 1 and summ["pwl"]["found_same_grain"] == 1.0
    assert summ["test"]["n"] == 2 and summ["weather"]["hs_bias_cm"] == 2.0
    assert summ["avalanche"]["n_records"] == 2 and summ["hazard"]["n_records"] == 6
    f.write_text('"Plot A": bow_sumit\n')
    r = run.invoke(app, ["check", str(v)])
    assert r.exit_code == 2 and "bow_sumit" not in r.output


def test_exclusion_also_uses_the_day_it_happened(tmp_path):
    v = _download_vault(tmp_path)
    data = formats.combine(formats.read_folder(v / "incoming", fake=True))
    st = _settings(fatality_exclusions=[{"date": "2026-01-11", "place": "Plot A"}])
    kept, counts, _ = exclude.apply(data, st)
    assert kept["avalanche"]["date_local"].tolist() == [dt.date(2026, 1, 10)]
    assert counts[0] >= 1


@pytest.mark.parametrize(("name", "want"), [
    ("9 December SH", dt.date(2025, 12, 9)), ("20251209 SH", dt.date(2025, 12, 9)), ("Dec 9th, 2025", dt.date(2025, 12, 9)),
    ("Layer 2 Dec 9", dt.date(2025, 12, 9)), ("2025/12/9", dt.date(2025, 12, 9)), ("Dec 2025 basal", None), ("Basal facets", None)])
def test_layer_name_dates(name, want):
    assert terms.date_in_name(name, SEASON) == want


@pytest.mark.parametrize(("text", "want"), [
    ("ECT P 12 @ 45cm FCxr", [("ECT", "ECTP12", 45.0, "FC")]),
    ("CTH22 RP at 60, CTN", [("CT", "CTH22", 60.0, None), ("CT", "CTN", None, None)]),
    ("PST 45/100 End down 50 on SH", [("PST", "PST45 End", 50.0, "SH")]),
    ('[{"depth": 40, "type": "CT", "result": "M 13", "crystal": "DH"}]', [("CT", "CTM13", 40.0, "DH")]),
    ("no result", [])])
def test_split_tests(text, want):
    assert [(t["test_type"], t["result"], t["depth_cm"], t["layer_grain"]) for t in terms.split_tests(text)] == want


def test_download_values():
    assert [download.parse_date(x) for x in ("2026-01-05T23:10:00Z", "5 Jan 2026", "03/04/2020", "x")] == \
        [dt.date(2026, 1, 5), dt.date(2026, 1, 5), None, None]
    assert [download.measure(x) for x in ("30-60", "2,100 m", "80", "deep")] == [45.0, 2100.0, 80.0, None]
    assert terms.problem_rank("Reactive", "Widespread") > terms.problem_rank("Unreactive", "Isolated") == 2
    assert terms.problem_rank(None, "Specific") is None
    assert download.location_names('["A", "B, west"]') == ["A", "B, west"]
    assert download.count_names(["A", "A, B", "Peak, north side"]) == [("A", 2), ("B", 1), ("Peak, north side", 1)]


def test_check_and_score_with_both_problem_tables_and_layers_named_elsewhere(tmp_path):
    """Two tables of one kind in one file must not stop ``check``; layer names come from other tables when the layer
    table has none; a column blank in one winter raises no pandas warning."""
    v = _download_vault(tmp_path)
    heads = {**HEAD, "avProblems": "uuid,obDate,locations,character,sensitivity,distribution,pwls,aspectElevation_Alpine",
             "snowpackDescription": "uuid,obDate,locations,pwls,snowpackSummary"}
    for f in (v / "incoming").glob("*.csv"):
        f.unlink()
    _download(v / "incoming" / "operationData.csv", {
        "avalanche": ["a1,2026-01-10,Op,Plot A,,2,,,Persistent slab,,,,,"],
        "avProblems": ["p1,2026-01-10,Region,Persistent Slab,Reactive,Specific,\"Dec 10, 2025 FC\",N"],
        "hazardRating": ["h1,2026-01-10,Region,,p1,Persistent Slab,Reactive,Specific,N,"],
        "snowpackDescription": [f"d1,2026-01-20,Region,Dec 10 FC,{SECRET}"],
        "snowpack": ["s1,2026-01-10,Op,Zone 9,Plot A,2040,150,,,,"],
        "pwlAssessment": ["q1,L1,Region,2026-01-02,,FC,,40,30,,Active"]}, heads)
    _download(v / "incoming" / "operationData (1).csv", {"avalanche": ["a2,2026-01-12,Op,Plot A,,1,Na,,Storm slab,40,2,,,"]})
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        data = formats.combine(formats.read_folder(v / "incoming", fake=True))
    av = data["avalanche"]
    assert not terms.natural(av.loc[av["slab_cm"].isna(), "trigger"].iloc[0])  # a blank trigger is not a natural
    r = CliRunner().invoke(app, ["check", str(v)])
    assert r.exit_code == 0, r.output
    assert "burial date in the layer name: none filled in" in r.output
    assert "snowpack snowStabilityTests: 0 filled in, 1 records" in r.output
    assert "avProblems pwls: 1 filled in, 1 records (1 with a date)" in r.output
    assert SECRET not in r.output and "Dec 10" not in r.output
    r = CliRunner().invoke(app, ["score", str(v)])
    assert r.exit_code == 0, r.output
    summ = json.loads(next((v / "results").glob("*/summary.json")).read_text())["checks"]
    assert summ["pwl"]["n"] == 1 and summ["pwl"]["found_same_grain"] == 1.0


# ------------------------------------------------------------------------------------ training with the records (ADR-790)

def test_layer_f_and_depth_fit():
    d = dt.date(2015, 1, 10)
    day = lambda n: d + dt.timedelta(days=n)  # noqa: E731
    assert train.layer_f([([(d, "FC")], [(day(2), "FC")])]) == 1.0
    assert train.layer_f([([(d, "FC")], [(day(4), "FC")])]) == 0.0
    # the wrong weak grain is half a find; an extra model layer costs precision
    assert train.layer_f([([(d, "SH")], [(d, "FC")])]) == pytest.approx(2 * 0.5 / 1.5)
    assert train.layer_f([([(d, None)], [(d, "FC"), (day(20), "DH")])]) == pytest.approx(2 * 0.5 / 1.5)
    assert train.layer_f([]) is None and train.layer_f([([(d, "FC")], [])]) == 0.0
    # a constant ratio between two places costs nothing, a wrong shape does
    assert train.depth_fit([("a", 100, 50), ("a", 200, 100)]) == 1.0
    assert train.depth_fit([("a", 100, 100), ("a", 200, 100)]) < 0.8


def test_training_takes_open_winters_only():
    st = _settings(first_season="2012-2013", last_season="2025-2026", plots=["bow_summit"], region_wide_plots=["bow_summit"],
                   locations={"Plot A": "bow_summit"})
    pwl = pd.DataFrame([{"date_local": d, "layer_name": n, "grain": g, "location": None} for d, n, g in [
        (dt.date(2015, 1, 20), "Jan 10 FC", None), (dt.date(2015, 2, 20), "Feb 1 crust", None),
        (dt.date(2024, 1, 20), "Jan 10 FC", None), (dt.date(2026, 12, 20), "Dec 10 FC", None)]])
    wx = pd.DataFrame([{"date_local": dt.date(y, 1, 5), "location": "Plot A", "hs_cm": 90.0} for y in (2015, 2023, 2024, 2027)])
    o = train.observed({"pwl": pwl, "weather": wx}, st)
    assert o.layers == {("bow_summit", "2014-2015"): [(dt.date(2015, 1, 10), "FC")]}
    assert o.winters() == {"2014-2015", "2022-2023"}


def test_objective_keeps_the_pits_in_charge():
    assert train.objective("P", 60.0, 90.0, 60.0) == 60.0
    assert train.objective("I", 60.0, 40.0, 60.0) == 70.0
    assert train.objective("I", 59.4, 100.0, 60.0) == float("-inf")


def _pack(folder: Path, winters=("2014-2015", "2015-2016")) -> Path:
    """A small pack around the site's main model: no pit cases (stubbed), two invented plot-winters."""
    n = 24 * 200
    t = np.arange(n, dtype=float)
    rng = np.random.default_rng(3)
    (folder / "starts").mkdir(parents=True)
    (folder / "seasons").mkdir()
    main = json.loads((ROOT / "config" / "site_main_model.json").read_text())["genome"]
    (folder / "starts" / "A.json").write_text(json.dumps({k: main[k] for k in ("schema_version", "family", "genes")}))
    shutil.copy(ROOT / "config" / "hardness_fix.json", folder / "starts" / "fix-A.json")
    for f in ("lab.yaml", "plot_forcing.yaml"):
        shutil.copy(ROOT / "config" / f, folder / f)
    for w in winters:
        np.savez(folder / "seasons" / f"bow_summit_{w}.npz", start=f"{w[:4]}-10-01T00:00:00+00:00", t=t,
                 ta=-8 + 5 * np.sin(t / 24 * 2 * np.pi), rh=np.full(n, 0.8), vw=np.full(n, 2.0),
                 sw=np.clip(300 * np.sin((t - 13) / 24 * 2 * np.pi), 0, None), lw=np.full(n, 220.0),
                 psum=np.where(rng.random(n) < 0.05, 1.5, 0.0), measured=np.ones(n, bool))
    (folder / "pack.json").write_text(json.dumps({
        "format": 1, "groups": {"A": ["2016-2017"]}, "free": ["col_facet_hours", "snow_mult_bow", "col_dh_hours"], "seeds": [1],
        "rounds": 2, "population": 4, "survivors": 2, "mutation_strength": 0.3, "crossover_share": 0.25,
        "cases": [{"id": "x", "area": "banff", "season": "2014-2015"}],
        "seasons": [{"name": f"bow_summit_{w}", "plot": "bow_summit", "season": w, "code": "BOW", "mode": "station"} for w in winters]}))
    return folder


class _Here:  # a pool that runs in this process
    def __init__(self, n, initializer=None, initargs=()):
        keep = signal.getsignal(signal.SIGINT)
        initializer(*initargs)
        signal.signal(signal.SIGINT, keep)

    def shutdown(self, **k):
        pass

    def map(self, fn, items, chunksize=1):
        return map(fn, items)


def test_train_and_export_let_only_settings_out(tmp_path, monkeypatch):
    v = _download_vault(tmp_path)
    st = v / "settings.yaml"
    st.write_text(st.read_text().replace(f"first_season: {SEASON}", "first_season: 2012-2013") + 'locations: {"Plot A": bow_summit}\n')
    for f in (v / "incoming").glob("*.csv"):
        f.unlink()
    _download(v / "incoming" / "operationData.csv", {
        "weather": [f"w{i},2015-01-{i:02d},Plot A,{SECRET},{100 + i},0,-4,-9," for i in range(10, 20)],
        "pwlAssessment": [f"q1,L1,Region,2015-01-20,{SECRET},FC,,40,30,Dec 10 2014,Active"]})
    pack = _pack(tmp_path / "pack")
    monkeypatch.setattr(train, "ProcessPoolExecutor", _Here)
    monkeypatch.setattr(train, "_case_scores", lambda task: [0.6] * len(task[2]))
    run = CliRunner()
    out = tmp_path / "settings.json"
    r = run.invoke(app, ["train-export", str(v), "--pack", str(pack), "--out", str(out)])
    assert r.exit_code == 2 and "not finished" in r.output and not out.exists()
    r = run.invoke(app, ["train", str(v), "--pack", str(pack)])
    assert r.exit_code == 0, r.output
    assert "Training 2 of 2" in r.output and "score" not in r.output.lower() and SECRET not in r.output
    states = sorted((v / "training").glob("*/*.json"))
    assert [f.name for f in states] == ["A-1-I.json", "A-1-P.json"]
    side = {f.name[4]: json.loads(f.read_text()) for f in states}
    assert side["P"]["pool"][0]["rec"] is None and side["I"]["pool"][0]["rec"] is not None
    r = run.invoke(app, ["train", str(v), "--pack", str(pack)])
    assert r.output.count("already finished") == 2
    r = run.invoke(app, ["train-export", str(v), "--pack", str(pack), "--out", str(out)])
    assert r.exit_code == 0, r.output
    res = json.loads(out.read_text())
    assert set(res) == {"what", "pack", "runs"} and set(res["runs"]) == {"A-1-P", "A-1-I"}
    assert all(set(x) == {"schema_version", "family", "genes"} for x in res["runs"].values())
    assert "pit" not in {k for x in res["runs"].values() for k in x} and SECRET not in out.read_text()


def test_a_pack_with_a_locked_winter_is_refused(tmp_path):
    p = _pack(tmp_path / "pack", winters=("2014-2015", "2023-2024"))
    with pytest.raises(guard.VaultError, match="2023-2024"):
        train.load_pack(p)


# ------------------------------------------------------------------------------------ widespread, plot-like layers (ADR-798)

@pytest.mark.parametrize(("cell", "want"), [
    ("N NE", {"N", "NE"}), ('["N","SW"]', {"N", "SW"}), ('{"N": true, "S": false}', {"N"}), ("north-east, South", {"NE", "S"}),
    ("N,NE,E", {"N", "NE", "E"}), ("true", set()), (None, set())])
def test_aspects(cell, want):
    assert plotlike.aspects(cell) == want


@pytest.mark.parametrize(("change", "want"), [
    ({}, True), ({"distribution": "Specific"}, False), ({"distribution": None}, False), ({"distribution": "SPECIFIC_WIDESPREAD"}, True),
    ({"problem": "Wind Slab"}, False), ({"treeline": "S SW"}, False), ({"treeline": "S W"}, True), ({"treeline": None}, False),
    ({"treeline": '{"N": false}'}, False), ({"treeline": "true"}, True), ({"treeline": None, "banded": False}, True)])
def test_which_assessments_fit_the_plots(change, want):
    row = {"distribution": "Widespread", "problem": "Persistent Slab", "banded": True, "treeline": "N NE"}
    assert plotlike.fits({**row, **change}) is want


def _graded_vault(tmp: Path, years=range(2013, 2018)) -> Path:
    """Each winter: three widespread treeline layers, one isolated, one only alpine, and one no assessment names."""
    v = _download_vault(tmp)
    st = v / "settings.yaml"
    st.write_text(st.read_text().replace(f"first_season: {SEASON}", "first_season: 2012-2013"))
    for f in (v / "incoming").glob("*.csv"):
        f.unlink()
    bands = "aspectElevation_Alpine,aspectElevation_Treeline"
    heads = {**HEAD, "avProblems": f"uuid,obDate,locations,character,sensitivity,distribution,pwls,{bands}",
             "hazardRating": "uuid,obDate,locations," + ",".join(f"avProblem2_{c}" for c in (
                 "uuid,character,sensitivity,distribution,pwls," + bands).split(",")),
             "snowpackDescription": "uuid,obDate,locations,pwls"}
    av, hz, sp = [], [], []
    for y in years:
        p = f"{y}-03-01,Region"
        av += [f"a{y},{p},Persistent Slab,Reactive,Widespread,Dec 1 FC; Dec 20 SH,N,N NE",
               f"b{y},{p},Persistent Slab,Reactive,Isolated,Jan 10 FC,N,N", f"c{y},{p},Persistent Slab,Reactive,Widespread,Jan 25 FC,N,"]
        hz.append(f"h{y},{p},q{y},Deep Persistent Slab,Stubborn,Widespread,Feb 5 SH,,E")
        sp.append(f"d{y},{p},Feb 20 FC")
    _download(v / "incoming" / "operationData.csv", {"avProblems": av, "hazardRating": hz, "snowpackDescription": sp}, heads)
    return v


def test_only_widespread_plot_like_layers_are_scored(tmp_path):
    v = _graded_vault(tmp_path)
    st = settings.load(v / "settings.yaml")
    data = formats.combine(formats.read_folder(v / "incoming", fake=True))
    o = plotlike.observed(data, st)
    k = ("bow_summit", "2013-2014")
    D = dt.date
    assert sorted(o.layers[k]) == [(D(2013, 12, 1), "FC"), (D(2013, 12, 20), "SH"), (D(2014, 2, 5), "SH")]
    assert sorted(o.aside[k]) == [D(2014, 1, 10), D(2014, 1, 25), D(2014, 2, 20)]
    every = train.observed(data, st)
    assert len(every.layers[k]) == 6 and {x for x, _ in every.layers[k]} == {x for x, _ in o.layers[k]} | set(o.aside[k])
    # a set-aside layer neither helps nor hurts; a model layer no record names still costs
    found, w = list(o.layers[k]), {k[1]}
    whole = plotlike.score({k: {"layers": found, "hs": {}}}, o, w)
    assert whole == 100.0
    assert plotlike.score({k: {"layers": [*found, (D(2014, 1, 11), "FC")], "hs": {}}}, o, w) == whole
    assert plotlike.score({k: {"layers": [*found, (D(2014, 3, 25), "FC")], "hs": {}}}, o, w) < whole


def test_too_few_plot_like_layers_stop_the_training(tmp_path):
    v = _graded_vault(tmp_path, years=range(2013, 2017))
    st = settings.load(v / "settings.yaml")
    with pytest.raises(guard.VaultError, match="Too few"):
        plotlike.observed(formats.combine(formats.read_folder(v / "incoming", fake=True)), st)


def test_check_counts_the_grades_without_showing_them(tmp_path):
    r = CliRunner().invoke(app, ["check", str(_graded_vault(tmp_path))])
    assert r.exit_code == 0, r.output
    assert "how widespread: 100% understood" in r.output and "aspects at treeline: 100% understood" in r.output
    assert "Dec 1" not in r.output and "Region" not in r.output
# ------------------------------------------------------------------- layer table joined to its dates, model bank (ADR-795)

ID1, ID2 = "0a1b2c3d-1111-4222-8333-444455556666", "20251209-1111-4222-8333-444455556667"


@pytest.mark.parametrize("cell,want", [
    (f'[{{"uuid": "{ID1}", "name": "Dec 10 SH"}}]', [(ID1, "Dec 10 SH")]),
    (f'[{{"id": "{ID1.upper()}", "label": "Dec 10 SH", "status": "Active"}}]', [(ID1, "Dec 10 SH")]),
    (f'["Dec 10 SH ({ID1})", "{ID2}"]', [(ID1, "Dec 10 SH"), (ID2, None)]),
    (f"{ID1}, Dec 10 SH, {ID2}, Jan 5 crust", [(ID1, "Dec 10 SH"), (ID2, "Jan 5 crust")]),
    ("Dec 10, 2025 FC; Jan 5 crust", [(None, "Dec 10 2025 FC"), (None, "Jan 5 crust")]),
])
def test_layer_cells_give_ids_and_names(cell, want):
    assert download.layer_refs(cell) == want


def _layer_rows(rows: list[tuple]) -> pd.DataFrame:
    """(day, layer ID or None, grain, name or None, ID beside the name)"""
    d = dt.date(2025, 12, 1)
    return pd.DataFrame([{"rec": str(i), "date_local": d + dt.timedelta(days=k), "location": "Region", "layer_id": lid, "grain": g,
                          "layer_name": n, "status": "Active", "depth_min_cm": 10.0 + k, "depth_max_cm": 20.0 + k, "ref_id": ref,
                          "mention": True if lid is None else None} for i, (k, lid, g, n, ref) in enumerate(rows)])


def test_layer_table_joined_by_id():
    df = _layer_rows([(10, "L1", "FC", None, None), (20, "L1", "FC", None, None), (12, "L2", "SH", None, None),
                      (15, None, None, "Dec 9 FC", "L1"), (16, None, None, "Dec 5 crust", None)])
    out, n = layerlink.join(df)
    assert n == {"layers": 2, "own": 0, "ID": 1, "days": 0, "none": 1}
    lay = checks.infoex_layers(df).set_index("family")
    assert set(lay.index) == {"FC", "CR"}  # joined once, not again as a mention; the crust still stands in
    assert lay.loc["FC", "burial"] == dt.date(2025, 12, 9) and lay.loc["FC", "last_active"] == dt.date(2025, 12, 21)
    assert set(checks.infoex_layers(df, join=False)["family"]) == {"FC", "CR"}  # as before: only the names, without a depth
    assert (lay.loc["FC", "depth_first_cm"], lay.loc["FC", "depth_last_cm"], lay.loc["FC", "depth_entries"]) == (25.0, 35.0, 2)


def test_layer_table_joined_by_days_only_when_clear():
    named = [(k, None, None, "Dec 9 FC", None) for k in range(9, 30)] + [(k, None, None, "Jan 2 SH", None) for k in range(33, 50)]
    good = [(k, "L1", "FC", None, None) for k in range(9, 30, 2)] + [(k, "L2", "SH", None, None) for k in range(33, 50, 2)]
    out, n = layerlink.join(_layer_rows(named + good))
    assert n["days"] == 2 and dict(zip(out["layer_id"], out["layer_name"], strict=True))["L2"] == "Jan 2 SH"
    twins = [(k, None, None, "Dec 6 FC", None) for k in range(9, 30)]
    assert layerlink.join(_layer_rows(named + twins + good[:11]))[1] == {"layers": 1, "own": 0, "ID": 0, "days": 0, "none": 1}
    early = [(k, "L1", "FC", None, None) for k in range(2, 30, 2)]  # assessed a week before the name's date: not that layer
    assert layerlink.join(_layer_rows(named + early))[1]["days"] == 0
    wrong = [(k, "L1", "SH", None, None) for k in range(9, 30, 2)]
    assert layerlink.join(_layer_rows(named + wrong))[1]["days"] == 0


def test_check_counts_joined_layers_and_shows_no_id_or_name(tmp_path):
    v = _download_vault(tmp_path)
    for f in (v / "incoming").glob("*.csv"):
        f.unlink()
    _download(v / "incoming" / "operationData.csv", {
        "avalanche": [f"a1,2026-01-10,Op,Plot A,,2,,,Persistent slab,,,,Dec 10 FC {ID1},"],
        "pwlAssessment": [f"q1,{ID1.upper()},Region,2026-01-02,,FC,,40,30,,Active", f"q2,{ID2},Region,2026-01-02,,SH,,40,30,,Active"]})
    r = CliRunner().invoke(app, ["check", str(v)])
    assert r.exit_code == 0, r.output
    assert "2 layers. Dated by their own name: 0. Joined to a dated name by ID: 1, by the days they were in use: 0. " \
           "Left without a date: 1." in r.output
    assert "1 with an ID beside a date" in r.output and "Dec 10" not in r.output and ID1 not in r.output.lower()


def test_bank_comparison():
    rng = np.random.default_rng(0)
    rows = [{"group": g, "rec": x, "pits": 10 * g + x + rng.normal(0, 0.5), "none": rng.normal()} for g in range(6) for x in rng.normal(size=15)]
    linked, unlinked = bank.compare(rows, "rec"), bank.compare(rows, "none")
    assert linked["n"] == 90 and linked["match"] > 0.7 and bank.verdict(linked) == "yes"
    assert abs(unlinked["match"]) < 0.3 and bank.verdict(unlinked) != "yes"
    assert bank.compare(rows[:3], "rec")["match"] is None
    # groups at different levels are not a link by themselves
    level = [{"group": g, "rec": g + rng.normal(0, 0.1), "pits": g + rng.normal(0, 0.1)} for g in range(8) for _ in range(12)]
    assert bank.verdict(bank.compare(level, "rec")) != "yes"


def test_bank_keeps_the_answer_in_the_vault(tmp_path, monkeypatch):
    v = _download_vault(tmp_path)
    st = v / "settings.yaml"
    st.write_text(st.read_text().replace(f"first_season: {SEASON}", "first_season: 2012-2013") + 'locations: {"Plot A": bow_summit}\n')
    for f in (v / "incoming").glob("*.csv"):
        f.unlink()
    _download(v / "incoming" / "operationData.csv", {
        "weather": [f"w{y}{i},{y}-01-{i:02d},Plot A,{SECRET},{100 + i * i % 40},0,-4,-9," for y in (2015, 2016) for i in range(10, 20)]})
    pack = _pack(tmp_path / "pack")
    start = json.loads((pack / "starts" / "A.json").read_text())
    models = [{"id": f"m{i}", "family": "T", "group": "A", "hidden": ["2014-2015"], "fix": "f", "pits": 60.0 + i, "half_a": 60.0 + i,
               "half_b": 61.0 + i, "genome": start | {"genes": start["genes"] | {"snow_mult_bow": 0.8 + 0.1 * i}}} for i in range(6)]
    f = tmp_path / "models.json"
    fix = json.loads((pack / "starts" / "fix-A.json").read_text())
    f.write_text(json.dumps({"format": 1, "models": models, "fixes": {"f": fix}}))

    class Pool(_Here):
        def submit(self, fn, *a):
            j = Future()
            j.set_result(fn(*a))
            return j

    monkeypatch.setattr(bank, "ProcessPoolExecutor", Pool)
    args = ["bank", str(v), "--pack", str(pack), "--models", str(f)]
    r = CliRunner().invoke(app, args)
    assert r.exit_code == 0, r.output
    assert "Done. The answer is in" in r.output and "Match" not in r.output and SECRET not in r.output
    text = next((v / "bank").glob("**/summary.md")).read_text()
    assert "Yardstick" in text and SECRET not in text
    monkeypatch.setattr(bank, "_model_runs", None)  # finished models are not run again
    r = CliRunner().invoke(app, [*args, "--show"])
    assert r.exit_code == 0 and "Yardstick" in r.output
    f.write_text(json.dumps({"format": 1, "models": [models[0] | {"hidden": ["2024-2025"]}], "fixes": {"f": fix}}))
    r = CliRunner().invoke(app, args)
    assert r.exit_code == 2 and "2024-2025" in r.output


def test_no_prediction_module_imports_the_infoex_tools():
    """The tools stay outside the prediction-code hash, so editing them re-runs no cached forecast (ADR-790). If a
    hashed module ever imports them, they must come back into the hash."""
    import re

    from snowagent.lab.training import cache as cache_mod

    assert "infoex/" in cache_mod.CODE_EXCLUDE
    imports = re.compile(r"^\s*(from|import)\s+(snowagent\.infoex\b|\.+infoex\b|snowagent\s+import\s+.*\binfoex\b)", re.M)
    hashed = [f for f in sorted(cache_mod.SRC.rglob("*.py"))
              if not (r := f.relative_to(cache_mod.SRC).as_posix()).startswith(cache_mod.CODE_EXCLUDE)
              and r not in cache_mod.CODE_EXCLUDE and "__pycache__" not in r]
    assert hashed and not [f for f in hashed if imports.search(f.read_text())]


# ----------------------------------------------------------------------------- several tests in one vault opening (ADR-835)

def test_wrong_winter_moves_whole_winters_and_never_uses_a_hidden_one():
    winters = [f"{y}-{y + 1}" for y in range(2012, 2019)]
    layers, depth = {}, {}
    for i, s in enumerate(winters):
        for p in ("bow_summit", "goats_eye"):
            layers[(p, s)] = [(dt.date(int(s[:4]) + 1, 2, 1 + i), "FC")]  # the day of February names the winter
            depth[(p, s)] = {dt.date(int(s[:4]) + 1, 1, 1): 100.0 + i}
    obs = plotlike.PlotLike(layers, depth, {("bow_summit", winters[0]): [dt.date(2013, 3, 1)]})
    want = [(p, s) for p in ("bow_summit", "goats_eye") for s in winters[1:]]  # the first winter is hidden
    out = sides.wrong_winter(obs, want, 835)
    assert isinstance(out, plotlike.PlotLike) and not out.aside
    assert set(out.layers) == set(out.depth) == set(want)
    used = []
    for i, s in enumerate(winters):
        if not i:
            continue
        (d, _), = out.layers[("bow_summit", s)]
        donor = d.day - 1 if d.year == int(s[:4]) + 1 and d.month == 2 else pytest.fail("the date left its season")
        assert donor not in (0, i) and out.layers[("goats_eye", s)] == out.layers[("bow_summit", s)]
        assert list(out.depth[("bow_summit", s)].values()) == [100.0 + donor]
        used.append(donor)
    assert sorted(used) == [1, 2, 3, 4, 5, 6]
    assert sides.wrong_winter(obs, want, 835) == out  # fixed, not drawn again on a restart
    with pytest.raises(guard.VaultError):
        sides.wrong_winter(obs, want[:1], 835)


def test_side_names():
    assert sides.side("Ix").control and sides.side("Ix").observe == sides.side("I").observe
    for bad in ("Px", "Ixx", "Q", "x"):
        with pytest.raises(guard.VaultError):
            sides.side(bad)


def _run_vault(tmp_path, monkeypatch, tests) -> tuple[Path, Path, Path]:
    """An invented vault with two winters of records, a small pack and a run.json."""
    v = _download_vault(tmp_path)
    st = v / "settings.yaml"
    st.write_text(st.read_text().replace(f"first_season: {SEASON}", "first_season: 2012-2013") + 'locations: {"Plot A": bow_summit}\n')
    for f in (v / "incoming").glob("*.csv"):
        f.unlink()
    _download(v / "incoming" / "operationData.csv", {
        "weather": [f"w{y}{i},{y}-01-{i:02d},Plot A,{SECRET},{100 + i},0,-4,-9," for y in (2015, 2016) for i in range(10, 20)],
        "pwlAssessment": [f"q1,L1,Region,2015-01-20,{SECRET},FC,,40,30,Dec 10 2014,Active",
                          f"q2,L2,Region,2016-01-20,{SECRET},FC,,40,30,Jan 5 2016,Active"]})
    pack, files = _pack(tmp_path / "pack"), tmp_path / "files"
    files.mkdir()
    (files / "run.json").write_text(json.dumps({"format": 1, "tests": tests}))
    monkeypatch.setattr(train, "ProcessPoolExecutor", _Here)
    monkeypatch.setattr(queue, "ProcessPoolExecutor", _Here)
    monkeypatch.setattr(queue, "hangup_as_ctrl_c", lambda: None)
    monkeypatch.setattr(train, "_case_scores", lambda task: [0.6] * len(task[2]))
    return v, pack, files


def _run_all(v, pack, files, *more):
    return CliRunner().invoke(app, ["run-all", str(v), "--pack", str(pack), "--files", str(files),
                                    "--out", str(files / "out.json"), *more])


def test_run_all_goes_on_after_a_failed_test_and_lets_only_settings_out(tmp_path, monkeypatch):
    v, pack, files = _run_vault(tmp_path, monkeypatch, [{"test": "bad"}, {"test": "own"}, {"test": "train", "sides": ["P", "I", "W", "Ix"], "hidden_start": False}])

    def bad(ctx):
        raise ValueError(SECRET)

    def own(ctx):
        ctx.out.mkdir(parents=True)
        (ctx.out / "answer.md").write_text("PRIVATE-ANSWER")
        return ctx.out / "answer.md"

    ok = lambda *a: None  # noqa: E731
    monkeypatch.setitem(queue.TESTS, "bad", queue.Test("a broken one", "nothing", bad, ok))
    monkeypatch.setitem(queue.TESTS, "own", queue.Test("an answer for the owner", "nothing", own, ok))
    r = _run_all(v, pack, files, "--only-check")
    assert r.exit_code == 0 and not (v / "run-all").exists(), r.output
    r = _run_all(v, pack, files)
    assert "unexpected ValueError" in r.output and "2 of 3 tests finished" in r.output
    assert SECRET not in r.output and "PRIVATE-ANSWER" not in r.output and "Too few widespread" in r.output
    res = json.loads((files / "out.json").read_text())
    assert set(res) == {"what", "pack", "runs"} and set(res["runs"]) == {"A-1-P", "A-1-I"}  # W had too few layers
    assert "kept in the vault: Ix" in r.output
    assert all(set(x) == {"schema_version", "family", "genes"} for x in res["runs"].values())
    assert "PRIVATE-ANSWER" in CliRunner().invoke(app, ["answers", str(v)]).output
    r = _run_all(v, pack, files)
    assert r.output.count("already finished") == 3


def test_a_side_kept_in_the_vault_can_be_copied_out_later(tmp_path, monkeypatch):
    v, pack, files = _run_vault(tmp_path, monkeypatch, [{"test": "train", "sides": ["P", "I", "F", "Ix"], "export": ["P", "F"]}])
    out = files / "out.json"
    more = lambda *k: CliRunner().invoke(app, ["run-export", str(v), *k, "--pack", str(pack), "--out", str(out)])  # noqa: E731
    assert more("Ix").exit_code != 0 and not out.exists()  # nothing has run yet
    assert "kept in the vault: I, Ix" in _run_all(v, pack, files).output
    assert set(json.loads(out.read_text())["runs"]) == {"A-h-P", "A-h-F"}
    assert more("W").exit_code != 0 and more("Fx").exit_code != 0
    r = more("Ix")
    assert r.exit_code == 0 and SECRET not in r.output, r.output
    res = json.loads(out.read_text())
    assert set(res) == {"what", "pack", "runs"} and set(res["runs"]) == {"A-h-P", "A-h-F", "A-h-Ix"}
    assert all(set(x) == {"schema_version", "family", "genes"} for x in res["runs"].values())
    (files / "run.json").write_text(json.dumps({"format": 1, "tests": [{"test": "train", "sides": ["P"], "export": ["F"]}]}))
    assert "exports a side that is not trained" in _run_all(v, pack, files).output


def test_run_all_carries_on_from_the_first_training(tmp_path, monkeypatch):
    v, pack, files = _run_vault(tmp_path, monkeypatch, [{"test": "train", "sides": ["P", "I"], "hidden_start": False}])
    assert CliRunner().invoke(app, ["train", str(v), "--pack", str(pack)]).exit_code == 0
    r = _run_all(v, pack, files)
    assert r.output.count("already finished") == 2, r.output
    # other records: the pits-only training still counts, the one with records is run again
    f = v / "incoming" / "operationData.csv"
    f.write_text(f.read_text().replace(",110,0,", ",111,0,"))
    r = _run_all(v, pack, files)
    assert r.output.count("already finished") == 1, r.output
    # another model: nothing is reused
    monkeypatch.setattr(train, "_case_scores", lambda task: [0.7] * len(task[2]))
    r = _run_all(v, pack, files)
    assert "model code has changed" in r.output and "already finished" not in r.output
    r = _run_all(v, pack, files)
    assert r.output.count("already finished") == 2, r.output


def test_run_all_stops_tidily_and_leaves_an_unfinished_side_in_the_vault(tmp_path, monkeypatch):
    v, pack, files = _run_vault(tmp_path, monkeypatch, [{"test": "train", "sides": ["P", "I"]}, {"test": "train", "sides": ["Ix"]}])
    closed, real = [], train.train_one

    def one(pool, folder, pk, g, s, arm, *a, **k):
        if arm == "I":
            raise KeyboardInterrupt
        return real(pool, folder, pk, g, s, arm, *a, **k)

    monkeypatch.setattr(train, "train_one", one)
    monkeypatch.setattr(queue, "close_vault", lambda *a: closed.append(1))
    r = _run_all(v, pack, files)
    assert r.exit_code == 1 and "stopped" in r.output and "Test 2" not in r.output and closed == [1]
    assert set(json.loads((files / "out.json").read_text())["runs"]) == {"A-h-P"}


def test_run_all_checks_everything_before_it_starts(tmp_path, monkeypatch):
    v, pack, files = _run_vault(tmp_path, monkeypatch, [{"test": "train", "sides": ["P"]}, {"test": "bank", "models": "missing.json"}])
    r = _run_all(v, pack, files)
    assert r.exit_code == 2 and "No models file" in r.output and not (v / "training").exists()
    r = CliRunner().invoke(app, ["run-all", str(v), "--pack", str(pack), "--files", str(files), "--out", str(v / "x.json")])
    assert r.exit_code == 2 and "outside the vault" in r.output


def test_only_trained_settings_pass_the_gate(tmp_path):
    folder = _pack(tmp_path / "pack")
    pack = train.load_pack(folder)
    spec = train._spec(folder, pack["free"])
    g = train._plain(train.start_genome(folder, "A", spec))
    assert queue.clean(g | {"pit": 61.2}, folder, "A", pack, spec, 17) == g
    gene = "snow_mult_bow"
    out = queue.clean(g | {"genes": g["genes"] | {gene: 1.0234567}}, folder, "A", pack, spec)
    assert out["genes"][gene] == 1.02 and all(out["genes"][k] == v for k, v in g["genes"].items() if k not in pack["free"])
    fixed = next(k for k, v in g["genes"].items() if k not in pack["free"] and isinstance(v, float))
    for genes in (g["genes"] | {"note": SECRET}, g["genes"] | {fixed: g["genes"][fixed] + 1e-3}, g["genes"] | {fixed: SECRET}):
        with pytest.raises((guard.VaultError, ValueError)):
            queue.clean(g | {"genes": genes}, folder, "A", pack, spec)


@pytest.mark.parametrize("image,codes,want", [(None, [], False), ({"image-path": "x"}, [0], True), ({"image-path": "x"}, [1, 0], True),
                                              ({"image-path": "x"}, [1, 1, 1], False)])
def test_closing_the_vault(tmp_path, monkeypatch, image, codes, want):
    said, calls, left = [], [], list(codes)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(guard, "_image_of", lambda *a: image)
    monkeypatch.setattr(queue.subprocess, "run", lambda c, **k: calls.append(c) or subprocess.CompletedProcess(c, left.pop(0)))
    assert queue.close_vault(guard.Vault(tmp_path, "real"), said.append, tries=3, wait=0) is want
    assert ("STILL OPEN" in said[-1]) is not want and all("-force" not in c for c in calls)


def test_season_run_skips_only_the_hardness(tmp_path, monkeypatch):
    """The hardness fit is left out of the season runs for speed: the layers and depths used must not change."""
    from snowagent.ops import main_model

    folder = _pack(tmp_path / "pack")
    monkeypatch.setenv("SNOWAGENT_HARDFIX", str(folder / "starts" / "fix-A.json"))
    season = train.load_season(folder / "seasons" / "bow_summit_2014-2015.npz")
    genome = train._genome(json.loads((folder / "starts" / "A.json").read_text()))
    real, seen = main_model.site_rows, []

    def with_hardness(col, g, *a, **k):
        seen.append(g["proc_sw_hardfix"])
        return real(col, {**g, "proc_sw_hardfix": "on"}, *a, **k)

    fast = train.season_run(season, "BOW", genome)
    monkeypatch.setattr(main_model, "site_rows", with_hardness)
    full = train.season_run(season, "BOW", genome)
    assert set(seen) == {"off"} and all(full[k] == fast[k] for k in ("layers", "hs"))
    np.testing.assert_array_equal(full["marks"]["cm"], fast["marks"]["cm"])

    def without_hardness(run):
        return [{**t, "days": {d: (z, dz, sk) for d, (z, dz, _, sk) in t["days"].items()}} for t in run["tracks"]]

    assert without_hardness(full) == without_hardness(fast)


def test_the_random_start_stays_in_the_vault(tmp_path, monkeypatch):
    v, pack, files = _run_vault(tmp_path, monkeypatch, [{"test": "train", "sides": ["P", "Ix", "D", "Dx"]}])
    used, real = [], train.train_one
    monkeypatch.setattr(train, "train_one", lambda pool, f, pk, g, s, *a, **k: used.append(s) or real(pool, f, pk, g, s, *a, **k))
    r = _run_all(v, pack, files)
    secret = (v / "training" / "hidden-start").read_text()
    assert used == [int(secret)] * 4 and int(secret) > 2**64
    text = (files / "out.json").read_text()
    assert set(json.loads(text)["runs"]) == {f"A-h-{k}" for k in ("P", "D")} and secret not in text + r.output
    _run_all(v, pack, files)
    assert (v / "training" / "hidden-start").read_text() == secret and len(used) == 4
