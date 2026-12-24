"""NOAA GEFS ensemble precipitation at points (AWS Open Data, s3://noaa-gefs-pds, 31 members, 0.5 deg).

Only the 6-hour precipitation messages are read, by HTTP byte range from each file's .idx (as
``ingest.gfs_archive`` does for GFS). The public archive is the immutable raw source; we keep the bilinear point
values and, per message, the URL, byte range and sha256 of the bytes read.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import requests

BASE = "https://noaa-gefs-pds.s3.amazonaws.com"
MEMBERS = ("gec00", *(f"gep{i:02d}" for i in range(1, 31)))
LEADS = tuple(range(6, 73, 6))
RES = 0.5
TRIES = 4
# the ten-day range (ADR-690): the runs and variables its test used
TEN_DAY_MEMBERS = MEMBERS[:11]
TEN_DAY_LEADS = tuple(range(6, 241, 6))
TEN_DAY_VARS = {"t2m_k": "TMP:2 m above ground:{h} hour fcst", "rh2m_pct": "RH:2 m above ground:{h} hour fcst",
                "u10": "UGRD:10 m above ground:{h} hour fcst", "v10": "VGRD:10 m above ground:{h} hour fcst",
                "apcp_kgm2": "APCP:surface:{a}-{h} hour acc fcst", "sw_wm2": "DSWRF:surface:{a}-{h} hour ave fcst",
                "lw_wm2": "DLWRF:surface:{a}-{h} hour ave fcst"}


def member_url(run: datetime, member: str, lead: int) -> str:
    return f"{BASE}/gefs.{run:%Y%m%d}/{run:%H}/atmos/pgrb2ap5/{member}.t{run:%H}z.pgrb2a.0p50.f{lead:03d}"


def precip_range(idx_text: str, lead: int) -> tuple[str, str]:
    """(HTTP Range value, description) of the 6-hour precipitation message ending at ``lead`` in an .idx file."""
    parts = [ln.split(":") for ln in idx_text.strip().splitlines()]
    want = f"{lead - 6}-{lead} hour acc fcst"
    for i, p in enumerate(parts):
        if len(p) > 5 and p[3] == "APCP" and p[4] == "surface" and p[5] == want:
            end = int(parts[i + 1][1]) - 1 if i + 1 < len(parts) else ""
            return f"bytes={p[1]}-{end}", want
    raise ValueError(f"no APCP {want} in the index")


def bilinear(lat: float, lon: float) -> tuple[list[tuple[int, int]], list[float]]:
    """The four surrounding (row, column) grid points (from 90 N, 0 E) and their weights."""
    lon = lon % 360
    i, j = int((90 - lat) // RES), int(lon // RES)
    fy, fx = ((90 - lat) - i * RES) / RES, (lon - j * RES) / RES
    return ([(i, j), (i, j + 1), (i + 1, j), (i + 1, j + 1)],
            [(1 - fy) * (1 - fx), (1 - fy) * fx, fy * (1 - fx), fy * fx])


def _get(url: str, **kw) -> requests.Response:
    for k in range(TRIES):
        try:
            r = requests.get(url, timeout=60, **kw)
            r.raise_for_status()
            return r
        except requests.RequestException as exc:
            code = getattr(exc.response, "status_code", None)
            if k == TRIES - 1 or code == 404:  # not published (yet): no point in waiting here
                raise
            time.sleep(2.0 * 2**k)
    raise AssertionError("unreachable")


def _message(run: datetime, member: str, lead: int, points: dict[str, tuple[float, float]]) -> tuple[list[dict], dict]:
    import eccodes

    url = member_url(run, member, lead)
    rng, desc = precip_range(_get(url + ".idx").text, lead)
    data = _get(url, headers={"Range": rng}).content
    gid = eccodes.codes_new_from_message(data)
    try:
        ni, nj = eccodes.codes_get(gid, "Ni"), eccodes.codes_get(gid, "Nj")
        field = eccodes.codes_get_values(gid).reshape(nj, ni)
    finally:
        eccodes.codes_release(gid)
    rows = []
    for name, (lat, lon) in points.items():
        ij, w = bilinear(lat, lon)
        mm = float(sum(wi * field[i, j % ni] for (i, j), wi in zip(ij, w, strict=True)))
        rows.append({"run_utc": run.isoformat(), "member": member, "lead_h": lead, "point": name,
                     "apcp_kgm2": round(mm, 4)})
    return rows, {"url": url, "range": rng, "desc": desc, "sha256": hashlib.sha256(data).hexdigest()}


def extract_run(run: datetime, points: dict[str, tuple[float, float]], workers: int = 24) -> tuple[list[dict], list[dict]]:
    """(rows, provenance) of one run: every member's 6-hour precipitation to 72 h. Raises if any message is missing,
    so a run is only ever kept whole."""
    first = member_url(run, MEMBERS[-1], LEADS[-1]) + ".idx"  # among the last files published: fail fast
    _get(first)
    jobs = [(m, ld) for m in MEMBERS for ld in LEADS]
    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(lambda a: _message(run, *a, points), jobs))
    return [r for rows, _ in res for r in rows], [p for _, p in res]


def message_ranges(idx_text: str, lead: int) -> dict[str, str]:
    """HTTP Range value of each ten-day variable in an .idx file."""
    parts = [ln.split(":", 3) for ln in idx_text.strip().splitlines()]
    at = {p[3].rsplit(":ENS", 1)[0].rstrip(":"): i for i, p in enumerate(parts)}
    out = {}
    for name, pattern in TEN_DAY_VARS.items():
        i = at.get(pattern.format(h=lead, a=lead - 6))
        if i is None:
            raise ValueError(f"no {name} at {lead} h in the index")
        out[name] = f"bytes={parts[i][1]}-{int(parts[i + 1][1]) - 1 if i + 1 < len(parts) else ''}"
    return out


def _point_values(data: bytes, points: dict[str, tuple[float, float]]) -> dict[str, float]:
    import eccodes

    gid = eccodes.codes_new_from_message(data)
    try:
        ni, nj = eccodes.codes_get(gid, "Ni"), eccodes.codes_get(gid, "Nj")
        field = eccodes.codes_get_values(gid).reshape(nj, ni)
    finally:
        eccodes.codes_release(gid)
    out = {}
    for name, (lat, lon) in points.items():
        ij, w = bilinear(lat, lon)
        out[name] = float(sum(wi * field[i, j % ni] for (i, j), wi in zip(ij, w, strict=True)))
    return out


def extract_ten_day(run: datetime, points: dict[str, tuple[float, float]], workers: int = 48) -> tuple[list[dict], dict]:
    """(rows, provenance) of the first eleven members to 240 h, one row per member, lead and point. Raises if any
    message is missing. Provenance keeps every file's byte ranges and one sha256 over the bytes read from it."""
    _get(member_url(run, TEN_DAY_MEMBERS[-1], TEN_DAY_LEADS[-1]) + ".idx")  # among the last published: fail fast

    def one(job: tuple[str, int]) -> tuple[list[dict], dict]:
        member, lead = job
        url = member_url(run, member, lead)
        ranges, sha = message_ranges(_get(url + ".idx").text, lead), hashlib.sha256()
        rows = {p: {"run_utc": run.isoformat(), "member": member, "lead_h": lead, "point": p} for p in points}
        for name, rng in ranges.items():
            data = _get(url, headers={"Range": rng}).content
            sha.update(data)
            for p, v in _point_values(data, points).items():
                rows[p][name] = float(f"{v:.6g}")
        return list(rows.values()), {"member": member, "lead_h": lead, "ranges": list(ranges.values()),
                                     "sha256": sha.hexdigest()}

    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, [(m, ld) for m in TEN_DAY_MEMBERS for ld in TEN_DAY_LEADS]))
    return ([r for rows, _ in res for r in rows],
            {"retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"), "base": BASE, "run_utc": run.isoformat(),
             "variables": list(TEN_DAY_VARS), "files": [p for _, p in res]})


def run_complete(path: Path, points: Iterable[str]) -> bool:
    """True when an extracted run holds every point with every member and lead."""
    if not Path(path).exists():
        return False
    try:
        d = pd.read_csv(path)
        n = d.dropna(subset=["apcp_kgm2"]).drop_duplicates(["point", "member", "lead_h"]).groupby("point").size()
    except (ValueError, KeyError, OSError):
        return False
    return all(n.get(p, 0) == len(MEMBERS) * len(LEADS) for p in points)


def write_run(rows: list[dict], prov: list[dict], out_dir: Path, run: datetime) -> Path:
    """``gefs_<run>.csv.gz`` and its gzipped provenance; the values file is written last, so it marks a whole run."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"gefs_{run:%Y%m%d%H}"
    with gzip.open(out_dir / f"{stem}.provenance.json.gz", "wt") as fh:
        json.dump({"retrieved_utc": datetime.now(UTC).isoformat(timespec="seconds"), "messages": prov}, fh)
    f, tmp = out_dir / f"{stem}.csv.gz", out_dir / f"{stem}.part"
    pd.DataFrame(rows).to_csv(tmp, index=False, compression="gzip")
    tmp.replace(f)
    return f
