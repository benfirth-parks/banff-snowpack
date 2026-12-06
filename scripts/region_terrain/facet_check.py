"""How much of the pack is faceted: Carver (ERA5 only, height snowfall rule, slope sun) against field pits, at the
study plots and away from them (exploratory, 2026-12-05). Pits: observations/transcriptions, December to April,
winters 2015-16 to 2022-23 (no locked or blind winter), with GPS and height inside the ERA5 box."""
import glob
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
SEASONS = {f"{y}-{y + 1}" for y in range(2015, 2023)}
PLOTS = ("bow_summit", "goats_eye", "simpson")
FACET = ("FC", "DH")


def pits():
    out = []
    for f in sorted(glob.glob("observations/transcriptions/*/*.json")):
        season = f.split("/")[2]
        if season not in SEASONS:
            continue
        d = json.load(open(f))
        h = d.get("header") or {}
        if not d.get("is_snow_profile") or not d.get("layers") or not h.get("lat") or not h.get("elevation_m"):
            continue
        date = h.get("date_local") or d["record_id"][:10]
        t = pd.Timestamp(date)
        if t.month not in (12, 1, 2, 3, 4) or not (50.5 <= h["lat"] <= 52.0 and -117.0 <= h["lon"] <= -115.25):
            continue
        ly = [x for x in d["layers"] if x.get("top_cm") is not None and x.get("bottom_cm") is not None]
        if d.get("height_reference") != "height_above_ground" or not ly:
            continue
        hs = max(x["top_cm"] for x in ly)
        fac = sum(x["top_cm"] - x["bottom_cm"] for x in ly if (x.get("grain_form") or "")[:2] in FACET)
        group = "plot" if any(p in d["record_id"] for p in PLOTS) else ("away, 2250 m and up" if h["elevation_m"] >= 2250 else "away, below 2250 m")
        out.append({"id": d["record_id"], "group": group, "lat": h["lat"], "lon": h["lon"], "elev": h["elevation_m"],
                    "t": t, "season0": int(season[:4]), "hs_obs": hs, "facet_obs": fac})
    return out


def one(p):
    from carver_at_point import run_point_detail
    try:
        r = run_point_detail(p["lat"], p["lon"], p["season0"], snap=pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18))
    except Exception as e:  # noqa: BLE001
        return p | {"error": str(e)[:80]}
    return p | {"hs_model": r.get("mar1_hs_cm"), "facet_model": r.get("mar1_facet_cm"), "boost": r["boost"],
                "dem_elev": r["elev_m"], "slope": r["slope_deg"], "aspect": r["aspect_deg"]}


def main():
    ps = pits()
    print(len(ps), "pits", pd.Series([p["group"] for p in ps]).value_counts().to_dict(), flush=True)
    with ProcessPoolExecutor(4) as ex:
        rows = list(ex.map(one, ps))
    d = pd.DataFrame(rows)
    d.to_csv("data/raw/region_terrain/facet_check.csv", index=False)
    ok = d.dropna(subset=["hs_model"])
    ok = ok[ok.hs_obs > 0]
    ok["frac_obs"] = ok.facet_obs / ok.hs_obs
    ok["frac_model"] = ok.facet_model / ok.hs_model.clip(lower=1)
    print(ok.groupby("group")[["hs_obs", "hs_model", "facet_obs", "facet_model", "frac_obs", "frac_model"]].agg(["mean", "count"]).round(2).to_string())


if __name__ == "__main__":
    main()
