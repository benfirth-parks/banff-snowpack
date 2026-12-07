"""Persistent-slab index vs Parks field-pit stability tests at 2200 m and up (exploratory, 2026-12-06).

Target per pit: a test (CT, ECT, PST, DT) that failed at 20 taps or fewer (ECT: propagated; PST: End) on a layer the
observer called facets, depth hoar or surface hoar. Model (combined_v2 open/forest settings, station + height
snowfall) at the pit's spot on the pit day: punstable maximum, thickness of buried weak layers 15-150 cm down,
slab above the shallowest, and the longest dry spell (>= 10 days) of the last 75 days buried by >= 40 cm since.
Training winters only (2014-15..2022-23). Writes data/raw/region_terrain/inst_pits.csv.
"""
import glob
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from facet_fix_pits import genes_for  # noqa: E402
from spot_combined_rule import SLOW, snow_rule, tree_share  # noqa: E402

PWL = ("FC", "DH", "SH")


def pit_rows(years=range(2014, 2023)):
    out = []
    for f in sorted(glob.glob("observations/transcriptions/*/*.json")):
        season = f.split("/")[2]
        if not season[:4].isdigit():
            continue
        y0 = int(season[:4])
        if y0 not in years:
            continue
        d = json.load(open(f))
        h = d.get("header") or {}
        if not d.get("is_snow_profile") or not h.get("lat") or (h.get("elevation_m") or 0) < 2200 or not d.get("tests"):
            continue
        t = pd.Timestamp(h.get("date_local") or d["record_id"][:10])
        if t.month not in (12, 1, 2, 3, 4) or d.get("height_reference") != "height_above_ground":
            continue
        ly = [x for x in d.get("layers") or [] if x.get("top_cm") is not None and x.get("bottom_cm") is not None]
        if not ly:
            continue

        def grain_at(z):
            for x in ly:
                if x["bottom_cm"] <= z <= x["top_cm"]:
                    return (x.get("grain_form") or "")[:2]
            return ""
        hit = 0
        for te in d["tests"]:
            s, typ, r = te.get("score"), te.get("type"), str(te.get("result") or "")
            if te.get("height_cm") is None:
                continue
            easy = (typ in ("CT", "DT") and s is not None and s <= 20) or (typ == "ECT" and "ECTP" in r and (s or 0) <= 20) \
                or (typ == "PST" and "End" in r)
            g = grain_at(te["height_cm"])
            g2 = grain_at(te["height_cm"] - 1) if g not in PWL else g
            if easy and (g in PWL or g2 in PWL):
                hit = 1
        out.append({"id": d["record_id"], "lat": h["lat"], "lon": h["lon"], "elev": h["elevation_m"], "t": t,
                    "season0": y0, "plot": int(any(p in d["record_id"] for p in ("goats_eye", "bow", "simpson", "parker"))),
                    "unstable_pwl": hit})
    return out


def features(lay, hs: pd.Series, t: pd.Timestamp) -> dict:
    th = np.array([x[0] for x in lay], float)
    above = th[::-1].cumsum()[::-1] - th
    pw = [k for k, x in enumerate(lay) if x[1] in PWL and x[0] >= 1 and 15 <= above[k] <= 150]
    pu = [x[2] for k, x in enumerate(lay) if len(x) > 2 and x[2] is not None and above[k] >= 15]
    top = min(pw, key=lambda k: above[k]) if pw else None
    hs = hs.asfreq("D").interpolate()
    inc = hs.diff().clip(lower=0).fillna(0)
    snowday = (inc > 1.0).to_numpy()
    best, i = 0, 0
    while i < len(hs):
        if not snowday[i] and hs.iloc[i] > 10:
            j = i
            while j < len(hs) and not snowday[j]:
                j += 1
            b = hs.index[j - 1]
            if j - i >= 10 and t - pd.Timedelta(days=75) <= b < t and inc[(inc.index > b) & (inc.index <= t)].sum() >= 40:
                best = max(best, j - i)
            i = j
        else:
            i += 1
    return {"pu_max": max(pu) if pu else 0.0, "pwl_cm": float(sum(th[k] for k in pw)),
            "slab_cm": float(above[top]) if top is not None else 0.0, "dry_spell_d": best}


def one(p):
    from carver_at_point import run_point
    from slope_unit import slope_unit

    from snowagent.baseline.assemble import era5_cell_series

    unit, z = slope_unit(p["lat"], p["lon"])
    _, ez = era5_cell_series(p["lat"], p["lon"], pd.date_range("2016-01-01", periods=2, freq="h", tz="UTC"),
                             Path("data/interim/era5"))
    boost = snow_rule("station + height above it")(p["lat"], p["lon"], z, ez)
    genes = genes_for("combined_v2") if tree_share(p["lat"], p["lon"]) < 0.5 else {"col_albedo_refresh_mm": 5.0}
    snap = pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18)
    det: dict = {}
    try:
        from region_columns import winter_end
        hs = run_point(p["lat"], p["lon"], z, p["season0"], boost, unit=unit, detail=det, snaps=[snap], genes=genes,
                       pu=True, end_date=winter_end(p["season0"]))
    except Exception as exc:  # noqa: BLE001
        return p | {"error": str(exc)[:80]}
    prof = det.get("profiles", {})
    lay = prof.get(snap.strftime("%Y-%m-%d")) or (list(prof.values())[0] if prof else [])
    hsd = (hs * 100).resample("D").mean()
    hsd.index = hsd.index.tz_localize(None)
    return p | features(lay, hsd[:p["t"]], snap.tz_localize(None)) | {"open": SLOW is not None and "col_facet_gradient_k_m" in genes}


def main():
    ps = pit_rows()
    print(len(ps), "pits with tests at 2200 m and up", flush=True)
    with ProcessPoolExecutor(4) as ex:
        d = pd.DataFrame(list(ex.map(one, ps)))
    d.to_csv("data/raw/region_terrain/inst_pits.csv", index=False)
    from sklearn.metrics import roc_auc_score
    d = d.dropna(subset=["pu_max"])
    d["index_z"] = sum((d[c] - d[c].mean()) / (d[c].std() + 1e-9) for c in ("pwl_cm", "slab_cm", "dry_spell_d"))
    for grp, x in [("all", d), ("away", d[d["plot"] == 0]), ("plot", d[d["plot"] == 1])]:
        if x.unstable_pwl.nunique() < 2:
            continue
        print(grp, len(x), "share unstable", round(x.unstable_pwl.mean(), 2),
              {c: round(roc_auc_score(x.unstable_pwl, x[c]), 2) for c in ("pu_max", "pwl_cm", "slab_cm", "dry_spell_d", "index_z")})


if __name__ == "__main__":
    main()
