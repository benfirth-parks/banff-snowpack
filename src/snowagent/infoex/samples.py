"""Invented sample files in the shape of InfoEx CSV exports, for building and testing the tools (ADR-280).

Every value here is made up by a random number generator. Each file starts with the FAKE SAMPLE marker line and
the vault is marked ``fake-samples``, so the tools treat it as test data. Locations are invented names; the
"Observer" and "Comments" columns are filled with placeholders to show that the readers skip them.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np

from snowagent.infoex.formats import write_fake_csv
from snowagent.infoex.guard import MARKER
from snowagent.infoex.settings import PLOTS, TEMPLATE

FAKE_LOCATIONS = {"Sample Plot A": "bow_summit", "Sample Plot B": "goats_eye", "Sample Plot C": "simpson"}
GRAINS_P = ["FC", "FCxr", "SH", "DH"]
GRAINS = ["PP", "DF", "RG", "RGxf", "FC", "FCxr", "SH", "DH", "MFcr"]
HARD = ["F", "4F", "1F", "P", "K"]


def _days(season: str) -> list[dt.date]:
    y = int(season[:4])
    d0, d1 = dt.date(y, 12, 1), dt.date(y + 1, 4, 15)
    return [d0 + dt.timedelta(days=i) for i in range((d1 - d0).days + 1)]


def _near(rng, plot: str) -> tuple[float, float, int]:
    lat, lon, el = PLOTS[plot]
    return round(lat + rng.normal(0, 0.02), 5), round(lon + rng.normal(0, 0.03), 5), int(el + rng.normal(0, 120))


def make(root: Path, seasons: tuple[str, ...] = ("2024-2025", "2025-2026"), seed: int = 7) -> Path:
    rng = np.random.default_rng(seed)
    root.mkdir(parents=True, exist_ok=True)
    (root / MARKER).write_text(json.dumps({"kind": "fake-samples", "note": "invented test data"}) + "\n")
    (root / "settings.yaml").write_text(
        TEMPLATE.replace("first_season: 2012-2013", f"first_season: {seasons[0]}")
        .replace("\nfatality_exclusions:\n", f"\nfatality_exclusions:\n  - date: {seasons[0][5:]}-01-15\n")  # an invented date
        .replace("locations: {}", "locations:\n  " + "\n  ".join(f'"{k}": {v}' for k, v in FAKE_LOCATIONS.items())))
    inc = root / "incoming"
    av, tests, prof, pwl, hz, wx = [], [], [], [], [], []
    for season in seasons:
        days = _days(season)
        layers = sorted({days[0] + dt.timedelta(days=int(k)) for k in rng.integers(0, 90, 5)})
        for b in layers:
            g = str(rng.choice(["SH", "FC", "FC", "MFcr"]))
            word = {"SH": "SH", "FC": "facets", "MFcr": "crust"}[g]
            name = f"{b:%b} {b.day} {word}"
            for k in range(0, int(rng.integers(20, 90)), 7):
                d = b + dt.timedelta(days=k)
                pwl.append({"Date": d.isoformat(), "Layer Name": name, "Burial Date": b.isoformat(), "Grain Form": g,
                            "Status": "Dormant" if k > 60 else "Active", "Depth Min": 10 + k, "Depth Max": 30 + k,
                            "Elevation Band": "TL", "Comments": "placeholder"})
        for d in days:
            for loc, plot in FAKE_LOCATIONS.items():
                lat, lon, el = _near(rng, plot)
                hs = int(80 + 120 * (d - days[0]).days / len(days) + rng.normal(0, 15))
                if rng.random() < 0.6:
                    wx.append({"Date": d.isoformat(), "Location": loc, "HS": hs, "HN24": max(0, int(rng.normal(3, 6))),
                               "Max Temp": round(rng.normal(-6, 5), 1), "Min Temp": round(rng.normal(-14, 5), 1),
                               "Observer": "placeholder"})
                for _ in range(rng.poisson(0.4)):
                    pers = rng.random() < 0.4
                    av.append({"Date": d.isoformat(), "Location": loc, "Latitude": lat, "Longitude": lon,
                               "Elevation": el, "Aspect": str(rng.choice(["N", "NE", "E", "S", "W", "NW"])),
                               "Number": int(rng.integers(1, 4)), "Size": str(rng.choice(["1", "1.5", "2", "2.5", "3"])),
                               "Trigger": str(rng.choice(["Na", "Sa", "Sc", "Xe"])),
                               "Character": "Persistent slab" if pers else str(rng.choice(["Storm slab", "Wind slab", "Wet loose"])),
                               "Slab Thickness": int(rng.integers(20, 180)),
                               "Weak Layer": f"{layers[0]:%b} {layers[0].day}" if pers else "",
                               "Weak Layer Grain": str(rng.choice(GRAINS_P)) if pers else "",
                               "Observer": "placeholder", "Comments": "placeholder"})
                if rng.random() < 0.08:
                    t = str(rng.choice(["ECT", "CT", "PST"]))
                    res = {"ECT": f"ECT{rng.choice(['P', 'N'])}{rng.integers(5, 30)}", "CT": f"CT{rng.choice(['E', 'M', 'H'])}{rng.integers(5, 30)}",
                           "PST": f"{rng.integers(20, 80)}/100 {rng.choice(['End', 'SF', 'Arr'])}"}[t]
                    tests.append({"Date": d.isoformat(), "Location": loc, "Test": t, "Result": res,
                                  "Fracture Character": str(rng.choice(["SP", "SC", "RP", "BRK"])),
                                  "Depth": int(rng.integers(10, hs)), "Weak Layer Grain": str(rng.choice(GRAINS)),
                                  "HS": hs, "Observer": "placeholder"})
                if rng.random() < 0.03:
                    pid = f"FAKE-{plot}-{d:%Y%m%d}"
                    tops = sorted(rng.choice(np.arange(5, hs), size=min(6, hs - 6), replace=False))[::-1]
                    edges = [hs, *[int(x) for x in tops[1:]], 0]
                    for a, b in zip(edges[:-1], edges[1:], strict=True):
                        prof.append({"Date": d.isoformat(), "Location": loc, "Profile ID": pid, "HS": hs, "Top": a,
                                     "Bottom": b, "Grain Form": str(rng.choice(GRAINS)),
                                     "Grain Size": round(float(rng.uniform(0.3, 4)), 1),
                                     "Hardness": str(rng.choice(HARD)), "Observer": "placeholder"})
            if d.weekday() == 0:
                for band in ("Alp", "TL", "BTL"):
                    for prob in rng.choice(["Storm slab", "Wind slab", "Persistent slab", "Deep persistent slab"],
                                           size=int(rng.integers(1, 3)), replace=False):
                        hz.append({"Date": d.isoformat(), "Elevation Band": band, "Problem": str(prob),
                                   "Likelihood": str(rng.choice(["Unlikely", "Possible", "Likely", "Very likely"])),
                                   "Size Min": "1", "Size Max": str(rng.choice(["2", "2.5", "3"])),
                                   "Hazard Rating": ["Low", "Moderate", "Considerable", "High"][(d.toordinal() // 7 + len(band)) % 4],
                                   "Comments": "placeholder"})
    write_fake_csv(inc / "avalanche_observations.csv", av, list(av[0]))
    write_fake_csv(inc / "stability_tests.csv", tests, list(tests[0]))
    write_fake_csv(inc / "snow_profiles.csv", prof, list(prof[0]))
    write_fake_csv(inc / "pwl_tracking.csv", pwl, list(pwl[0]))
    write_fake_csv(inc / "hazard_assessments.csv", hz, list(hz[0]))
    write_fake_csv(inc / "weather_observations.csv", wx, list(wx[0]))
    (root / "results").mkdir(exist_ok=True)
    return root
