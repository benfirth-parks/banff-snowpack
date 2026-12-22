"""ADR-299: SnowPilot profile photos in MIN reports found, read once, and kept without the photo."""

import json
from pathlib import Path

from snowagent.ingest.min import archive_report
from snowagent.obs import min_profiles as mp
from snowagent.obs import snowpilot_chart as sc

REPORT = {"submissionID": "38eefd1c-0000-0000-0000-000000000000", "title": "Test", "datetime": "2026-12-19T18:30:00Z",
          "location": {"latitude": 51.06, "longitude": -115.78},
          "images": [{"url": "https://example.org/a.jpg", "width": 4032, "height": 3024},
                     {"url": "https://example.org/chart.jpg", "width": 994, "height": 840},
                     {"url": "http://example.org/insecure.jpg", "width": 994, "height": 840}]}


def test_chart_images_by_listed_size():
    assert mp.chart_images(REPORT) == [(1, "https://example.org/chart.jpg")]
    assert mp.record_id(REPORT, 1) == "2026-12-19_min_38eefd1c_1"
    assert mp.season_of(mp.report_time(REPORT)) == "2026-2027"


def _fake_read(data, glyphs=None, source="", record_id=""):
    return {"record_id": record_id, "source_file": source, "is_snow_profile": True, "readable": True,
            "header": {"hs_cm": 100.0}, "layers": [{"top_cm": 100, "bottom_cm": 0, "grain_form": "FC"}]}


def test_update_reads_each_photo_once_and_fills_from_report(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "read_chart", _fake_read)
    monkeypatch.setattr(sc, "have_ocr", lambda: True)
    arch = tmp_path / "arch"
    archive_report(json.dumps(REPORT).encode(), "x", arch)
    calls = []

    def fetch(url):
        calls.append(url)
        return b"img"

    n = mp.update(arch, "2026-2027", tmp_path / "out", fetch=fetch, glyphs=[])
    assert n["photos"] == 1 and n["read"] == 1 and calls == ["https://example.org/chart.jpg"]
    rec = json.loads(next(Path(tmp_path / "out" / "2026-2027").glob("*.json")).read_text())
    assert rec["header"]["date_local"] == "2026-12-19" and rec["header"]["time_local"] == "11:30"
    assert rec["header"]["lat"] == 51.06 and rec["min"]["filled_from_report"] == ["date", "location"]
    assert rec["min"]["check_only"] is True
    n = mp.update(arch, "2026-2027", tmp_path / "out", fetch=fetch, glyphs=[])
    assert n["already"] == 1 and len(calls) == 1
    assert mp.update(arch, "2025-2026", tmp_path / "out", fetch=fetch, glyphs=[])["reports"] == 0


def test_failed_download_is_tried_again(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "have_ocr", lambda: True)
    arch = tmp_path / "arch"
    archive_report(json.dumps(REPORT).encode(), "x", arch)

    def dead(url):
        raise OSError("404")

    assert mp.update(arch, "2026-2027", tmp_path / "out", fetch=dead, glyphs=[])["failed"] == 1
    assert not (tmp_path / "out" / "2026-2027").exists()
