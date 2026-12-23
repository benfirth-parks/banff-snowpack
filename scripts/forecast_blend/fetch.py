"""Fetch past forecasts at fixed lead (Open-Meteo Previous Runs API) for the plots. One model and one month per
request, all plots together, each answer kept (larger requests stall and use up the free daily limit).
python fetch.py RAW_DIR SIDE_DIR PARTS_DIR   (RAW = past winters, SIDE = 2026-27)"""

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

PLOTS = {
    "bow_summit": (51.70946, -116.47950, 2040),
    "goats_eye": (51.089530, -115.754620, 2280),
    "simpson": (50.98516, -115.98430, 2115),
}
MODELS = [
    "gfs_global",
    "ecmwf_ifs025",
    "gem_global",
    "gem_regional",
    "gem_hrdps_continental",
    "icon_global",
    "meteofrance_arpege_world",
    "ukmo_global_deterministic_10km",
    "jma_gsm",
]
VARS = [f"precipitation_previous_day{d}" for d in (1, 2, 3)]
SPANS = [
    ("2023", "2024-01-01", "2024-04-30"),
    ("2024", "2024-11-01", "2025-04-30"),
    ("2025", "2025-11-01", "2026-04-30"),
    ("2026", "2026-11-01", "2026-12-21"),
]
raw, side, parts = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
names = list(PLOTS)
for season, y0, y1 in SPANS:
    out = side if season == "2026" else raw
    hourly = {p: {} for p in names}
    months = pd.period_range(y0, y1, freq="M")
    for m in MODELS:
        for mo in months:
            a0, a1 = (
                max(mo.start_time, pd.Timestamp(y0)).date(),
                min(mo.end_time, pd.Timestamp(y1)).date(),
            )
            part = parts / f"{mo}_{m}.json"
            if not part.exists():
                q = urllib.parse.urlencode(
                    {
                        "latitude": ",".join(str(PLOTS[p][0]) for p in names),
                        "longitude": ",".join(str(PLOTS[p][1]) for p in names),
                        "elevation": ",".join(str(PLOTS[p][2]) for p in names),
                        "hourly": ",".join(VARS),
                        "models": m,
                        "start_date": a0,
                        "end_date": a1,
                        "timezone": "GMT",
                    }
                )
                for a in range(15):
                    try:
                        with urllib.request.urlopen(
                            "https://previous-runs-api.open-meteo.com/v1/forecast?" + q,
                            timeout=45,
                        ) as r:
                            body = r.read()
                        json.loads(body)
                        part.write_bytes(body)
                        break
                    except Exception as e:
                        print(mo, m, "retry", e, flush=True)
                        time.sleep(min(20 * (a + 1), 120))
                else:
                    sys.exit(f"gave up on {mo} {m}")
                time.sleep(6)
            for p, j in zip(names, json.loads(part.read_text()), strict=True):
                for k, v in j["hourly"].items():
                    key = k if k == "time" else f"{k}_{m}"
                    hourly[p].setdefault(key, [])
                    if k != "time" or m == MODELS[0]:
                        hourly[p][key].extend(v)
    for p in names:
        (out / f"{p}_{season}.json").write_text(json.dumps({"hourly": hourly[p]}))
    print(season, "done", flush=True)
