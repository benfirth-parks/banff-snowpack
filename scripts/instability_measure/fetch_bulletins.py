"""Banff, Yoho and Kootenay bulletins after 2022-23 from Avalanche Canada's public product list, in the older archive's file layout.
usage: python fetch_bulletins.py OUT_DIR FIRST_YEAR    (one winter, 1 November to 30 April)

Keeps only issue times, danger ratings, problems and the avalanche summary. The bulletin in force at 18:00 UTC each day."""
import gzip
import json
import sys
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

URL = "https://api.avalanche.ca/forecasts/en/products?date={}T18:00:00Z"
KEEP = ("title", "dateIssued", "validUntil", "dangerRatings", "problems")

if __name__ == "__main__":
    out, y = Path(sys.argv[1]), int(sys.argv[2])
    assert y <= 2025, "the 2026-27 bulletins stay unread until the July 2027 test"
    out.mkdir(parents=True, exist_ok=True)
    rows, failed, d = [], [], date(y, 11, 1)
    while d <= date(y + 1, 4, 30):
        got = None
        for k in range(4):
            try:
                q = urllib.request.Request(URL.format(d), headers={"User-Agent": "snowpack-research-client"})
                got = json.load(urllib.request.urlopen(q, timeout=60))
                break
            except (OSError, ValueError):
                time.sleep(3 * (k + 1))
        if got is None:
            failed.append(str(d))
        for x in got or []:
            r = x.get("report") or {}
            if str(r.get("title", "")).startswith("Banff"):
                s = [v for v in r.get("summaries") or [] if v["type"]["value"] == "avalanche-summary"]
                rows.append({"date": str(d), "area": r["title"], "report": {k: r.get(k) for k in KEEP} | {"summaries": s}})
        d += timedelta(days=1)
        time.sleep(0.15)
    with gzip.open(out / f"{y}-{y + 1}.jsonl.gz", "wt") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    print(y, len(rows), "days; failed:", failed)
