"""The regional map's raw weather kept as issued (ADR-514).

The map's RDPS and HRDPS extracts live in ``data/interim`` (not in git) and the Datamart keeps only about 7 weeks of
runs, so a fresh container lost the older days and no later test could rerun the winter on the weather the map had.
Every complete run is therefore copied once to ``<archive>/<source>/<source>_<YYYYMMDDHH>.csv.gz`` with its file
provenance beside it, never rewritten, and copied back when the extract is missing. GFS is not kept: the public AWS
archive holds every run.

Values are stored to 6 significant figures (0.001 K for temperature), well inside the precision of the source files.
"""

from __future__ import annotations

import gzip
import io
import os
from pathlib import Path

import pandas as pd

ARCHIVE = Path("archive/forecasts/region")


def _files(folder: Path, source: str, run: pd.Timestamp) -> tuple[Path, Path]:
    stem = f"{source}_{run:%Y%m%d%H}"
    return Path(folder) / f"{stem}.csv", Path(folder) / f"{stem}.provenance.json"


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def keep(source: str, run: pd.Timestamp, local_dir: Path, archive: Path = ARCHIVE) -> Path | None:
    """Copy one run's extract to the archive; returns the file written, or None when it is already kept. The caller
    passes only complete runs. The provenance is written first, so a kept CSV always has it."""
    csv, prov = _files(local_dir, source, run)
    dest_csv, dest_prov = _files(Path(archive) / source, source, run)
    dest = dest_csv.with_name(dest_csv.name + ".gz")
    if dest.exists() or not csv.exists():
        return None
    buf = io.StringIO()
    pd.read_csv(csv).to_csv(buf, index=False, float_format="%.6g")
    if prov.exists():
        _write(dest_prov.with_name(dest_prov.name + ".gz"), gzip.compress(prov.read_bytes(), mtime=0))
    _write(dest, gzip.compress(buf.getvalue().encode(), mtime=0))
    return dest


def restore(source: str, run: pd.Timestamp, local_dir: Path, archive: Path = ARCHIVE) -> bool:
    """Put a kept run back where the extract belongs when it is missing there; True when it did."""
    csv, prov = _files(local_dir, source, run)
    kept_csv, kept_prov = _files(Path(archive) / source, source, run)
    kept = kept_csv.with_name(kept_csv.name + ".gz")
    if csv.exists() or not kept.exists():
        return False
    kp = kept_prov.with_name(kept_prov.name + ".gz")
    if kp.exists():
        _write(prov, gzip.decompress(kp.read_bytes()))
    _write(csv, gzip.decompress(kept.read_bytes()))
    return True
