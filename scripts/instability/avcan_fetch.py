"""Fetch Avalanche Canada's archived daily forecasts (Banff-Yoho-Kootenay and Jasper only), one gzip jsonl per winter."""
import gzip, json, sys, time, urllib.request
from datetime import date, timedelta
from pathlib import Path
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
KEEP = ("Banff", "Jasper")
for y in range(2012, 2023):
    f = out / f"{y}-{y+1}.jsonl.gz"
    if f.exists():
        continue
    rows = []
    d = date(y, 11, 1)
    while d <= date(y + 1, 4, 30):
        url = f"https://api.avalanche.ca/forecasts/en/archive/{d.isoformat()}T18:00:00Z"
        for attempt in range(4):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "snowpack-research-client"}), timeout=60) as r:
                    a = json.load(r)
                break
            except Exception as e:
                time.sleep(5 * (attempt + 1)); a = None
        for x in a or []:
            if any(k in x.get("area", {}).get("name", "") for k in KEEP):
                rows.append({"date": d.isoformat(), "area": x["area"]["name"], "report": x.get("report")})
        d += timedelta(days=1)
        time.sleep(0.7)
    tmp = f.with_suffix(".tmp")
    with gzip.open(tmp, "wt") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    tmp.rename(f)
    print(y, len(rows), flush=True)
