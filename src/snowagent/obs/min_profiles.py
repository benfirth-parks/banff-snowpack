"""SnowPilot profile pictures in MIN reports, read into layers (ADR-299).

Some Avalanche Canada MIN reports carry the observer's full SnowPilot profile as a photo: the program's standard
994 x 840 "graph" export. The feed lists each photo's width and height, so those photos are found without
downloading anything else. Each one is fetched once, read with ``obs.snowpilot_chart`` and written as a
transcription-1-shaped record to ``observations/min_profiles/<season>/<record_id>.json``.

The record keeps the photo's address and sha256, never the photo, and never the observer's name. Where the chart's
header has no date or location the report's are used, and the record says so. These records are DERIVED, machine
read, unreviewed data: check data only. This winter's (2026-27) are part of the blind test and never train or tune
anything (owner 2026-12-11).
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from snowagent.obs import snowpilot_chart as sc

OUT_DIR = Path("observations/min_profiles")
REPORT_URL = "https://avalanche.ca/map?panel=mountain-information-network-submissions/{id}"
LOCAL_TZ = "Etc/GMT+7"  # the region's standard time, as for pit exports (ADR-111)


def season_of(t: pd.Timestamp) -> str:
    y = t.year if t.month >= 9 else t.year - 1
    return f"{y}-{y + 1}"


def chart_images(obj: dict) -> list[tuple[int, str]]:
    """(index, url) of the report's photos whose listed size is the SnowPilot export's."""
    out = []
    for i, im in enumerate(obj.get("images") or []):
        im = im or {}
        if (im.get("width"), im.get("height")) == sc.SIZE and str(im.get("url") or "").startswith("https://"):
            out.append((i, str(im["url"])))
    return out


def report_time(obj: dict) -> pd.Timestamp | None:
    t = obj.get("datetime") or obj.get("date")
    try:
        ts = pd.Timestamp(t)
    except (TypeError, ValueError):
        return None
    if ts is pd.NaT:
        return None
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")


def record_id(obj: dict, index: int) -> str:
    t = report_time(obj)
    day = t.tz_convert(LOCAL_TZ).strftime("%Y-%m-%d") if t is not None else "nodate"
    return f"{day}_min_{str(obj['submissionID'])[:8]}_{index}"


def read_image(obj: dict, index: int, url: str, data: bytes, glyphs: list[dict] | None = None) -> dict:
    """One chart photo of one report, read, with the report's date and place filled in where the chart has none."""
    rid = record_id(obj, index)
    rec = sc.read_chart(data, glyphs, source=url, record_id=rid)
    h = rec["header"]
    filled = []
    t = report_time(obj)
    if not h.get("date_local") and t is not None:
        loc = t.tz_convert(LOCAL_TZ)
        h["date_local"], h["time_local"] = loc.strftime("%Y-%m-%d"), loc.strftime("%H:%M")
        filled.append("date")
    where = obj.get("location") or {}
    if (h.get("lat") is None or h.get("lon") is None) and where.get("latitude") is not None:
        h["lat"], h["lon"] = float(where["latitude"]), float(where["longitude"])
        filled.append("location")
    rec["min"] = {"id": obj["submissionID"], "report_url": REPORT_URL.format(id=obj["submissionID"]),
                  "image_index": index, "image_url": url, "filled_from_report": filled,
                  "check_only": True}
    return rec


def _fetch(url: str) -> bytes:
    import requests

    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return r.content


def update(min_dir: Path, season: str, out_dir: Path = OUT_DIR, fetch: Callable[[str], bytes] = _fetch,
           glyphs: list[dict] | None = None) -> dict:
    """Read every not-yet-read SnowPilot photo in the archived MIN reports of ``season`` (``2026-2027``)."""
    from snowagent.ingest.min import latest_versions

    if not sc.have_ocr():
        return {"error": "tesseract not installed; nothing read"}
    glyphs = sc.load_glyphs() if glyphs is None else glyphs
    dest = Path(out_dir) / season
    n = {"reports": 0, "photos": 0, "read": 0, "already": 0, "not_chart": 0, "failed": 0}
    for rec in latest_versions(Path(min_dir)).values():
        try:
            obj = json.loads(gzip.decompress((Path(min_dir) / rec["path"]).read_bytes()))
        except (OSError, ValueError):
            continue
        t = report_time(obj)
        if t is None or season_of(t) != season:
            continue
        n["reports"] += 1
        for i, url in chart_images(obj):
            n["photos"] += 1
            f = dest / f"{record_id(obj, i)}.json"
            if f.exists() and json.loads(f.read_text()).get("min", {}).get("image_url") == url:
                n["already"] += 1
                continue
            try:
                data = fetch(url)
                out = read_image(obj, i, url, data, glyphs)
            except Exception:  # noqa: BLE001 - a dead link or an unreadable file is skipped, tried again next run
                n["failed"] += 1
                continue
            n["read" if out["is_snow_profile"] else "not_chart"] += 1
            dest.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(out, indent=1))
    return n
