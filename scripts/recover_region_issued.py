"""Recover the regional map's issued records (ADR-470) from the site versions that were published.

Every publish force-pushes one commit to the ``site`` branch (ADR-107). GitHub still serves the replaced commits by
their id for a while, so a day whose record was not kept can be taken from the files the site actually showed. Nothing
is recomputed, and a record already kept is never rewritten.

    python scripts/recover_region_issued.py <file with "published_utc commit" lines> [--archive archive/region_live]

The list comes from GitHub's activity log of the branch:
``gh api 'repos/<owner>/<repo>/activity?ref=refs/heads/site&per_page=100' -q '.[]|"\\(.timestamp) \\(.after)"'``
"""

from __future__ import annotations

import argparse
import gzip
import json
import subprocess
from pathlib import Path

from snowagent.ops.region_issued import keep

LIVE = "research-data/region/live"


def _git(*a: str) -> bytes:
    return subprocess.run(["git", *a], check=True, capture_output=True).stdout


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("commits", type=Path)
    ap.add_argument("--archive", type=Path, default=Path("archive/region_live"))
    a = ap.parse_args()
    for line in sorted(a.commits.read_text().split("\n")):
        if not line.strip():
            continue
        published, commit = line.split()
        try:
            _git("fetch", "-q", "--depth=1", "--filter=blob:none", "origin", commit)
            index = json.loads(_git("show", f"{commit}:{LIVE}/index.json"))
            spots = json.loads(gzip.decompress(_git("show", f"{commit}:{LIVE}/spots.json.gz")))
        except subprocess.CalledProcessError as exc:
            print(f"{published} {commit[:8]}: no map files ({exc.stderr.decode().strip()[:100]})")
            continue
        f = keep(index, spots, a.archive, {"by": "recovered from the published site", "site_commit": commit,
                                           "published_utc": published})
        print(f"{published} {commit[:8]}: {f or 'already kept'}")


if __name__ == "__main__":
    main()
