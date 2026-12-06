"""Sentinel-2 melt-out at every region column, springs 2017-2023 (check only, ADR-122; exploratory 2026-12-06).
Same 3x3-pixel rule as aspect_meltout.py: last clear view >= half snow before the first two snow-free views."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "site_terrain"))
from aspect_meltout import s2  # noqa: E402

SPRINGS = range(2017, 2024)
OUT = Path("data/raw/region_terrain/s2_columns.csv")


def one(job):
    c, y = job
    try:
        r = s2(c["lat"], c["lon"], y)
    except Exception as e:  # noqa: BLE001
        r = {"error": str(e)[:80]}
    return {"id": c["id"], "spring": y, **r}


def main():
    cols = json.loads(Path(sys.argv[1] if len(sys.argv) > 1 else "scripts/region_terrain/region_columns.json").read_text())
    done = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame(columns=["id", "spring"])
    have = set(zip(done.id, done.spring, strict=True))
    jobs = [(c, y) for c in cols for y in SPRINGS if (c["id"], y) not in have]
    rows = []
    with ThreadPoolExecutor(4) as ex:
        for n, r in enumerate(ex.map(one, jobs), 1):
            rows.append(r)
            if n % 100 == 0 or n == len(jobs):
                pd.concat([done, pd.DataFrame(rows)]).to_csv(OUT, index=False)
                print(n, "/", len(jobs), flush=True)


if __name__ == "__main__":
    main()
