"""The regional snowpack map's live run set beside this winter's pits and MIN reports (ADR-262; owner 2026-12-21,
"Yes, both"). A lab check, check-only: nothing here feeds the engine, training, tuning or the site, and the
2026-27 pits and reports stay a blind test (owner 2026-12-11: no training on 2026-27 pits).

Inputs:
- the region live output (``web/research-data/region/live``: ``index.json``, ``spots.json.gz``; ADR-201), which holds
  a profile every 7 days and one at the last nowcast hour for each named spot and each station check spot;
- the map's numbers kept as issued by each daily run (``archive/region_live/<season>/issued/``, ADR-470; before that
  the snapshots this module kept), so a pit or report can be set beside what the map showed on that day. The weekly profiles are rerun every day with the day's
  station-matched snowfall (ADR-242), so they know the station depth sensors after the date; a snapshot does not;
- this winter's pit transcriptions (``observations/transcriptions/<season>/``, from the owner's Drive pit folder);
- MIN reports near any regional spot (``archive/min_region``, the same feed and raw archive rules as ADR-164);
- the full SnowPilot profiles some of those reports carry as photos, read by ``obs.min_profiles`` (ADR-299) into
  ``observations/min_profiles/<season>/``; they are compared like pits and labelled as machine-read MIN photos.

Each pit or report is matched to one spot by distance, elevation and aspect (``match_spot``) and compared with the
spot's profile nearest in time, at most ``MAX_HOURS_OFF`` away. A pit gives four plain checks: snow depth, layer type
by relative height, its weak layers (facets, depth hoar, surface hoar) and crusts. A MIN report is read with the
ADR-164 word rules (``obs.min_layers``) and each statement is checked the same way. The map has no hardness, so
hardness is not compared. Other report photos are listed for a person to look at.
"""

from __future__ import annotations

import gzip
import json
import math
from pathlib import Path

import pandas as pd

from snowagent.obs.min_layers import ReportReading, check_statement, read_report

FORMAT = "region-check-1"
LIVE_DIR = Path("web/research-data/region/live")
SNAP_DIR = Path("archive/region_live")
MIN_DIR = Path("archive/min_region")
TRANSCRIPTIONS = Path("observations/transcriptions")
MIN_PROFILES = Path("observations/min_profiles")  # SnowPilot profile photos in MIN reports, machine-read (ADR-299)
MIN_RADIUS_KM = 10.0  # MIN reports kept within this distance of a spot
MAX_KM = 10.0  # a pit or report further than this from every spot is listed, not compared
MAX_HOURS_OFF = 84.0  # half the 7-day gap between weekly profiles
KM_PER_100M = 0.5  # matching cost: 100 m of elevation counts as 0.5 km of distance
KM_PER_45DEG = 0.5  # 45 degrees of aspect counts as 0.5 km; a slope against a flat spot as 0.5 km
ISSUED_FIRST_H = 24.0  # a profile kept as issued this close in time goes before any rerun profile (ADR-470)
CLOSE_KM, CLOSE_DZ_M = 5.0, 200.0
WEAK_TOL_CM, WEAK_TOL_FRAC = 10.0, 0.15  # a weak layer is matched within the larger of these (of the pit depth)
STEP_CM = 1.0
ASPECT_DEG = {"N": 0, "NNE": 22.5, "NE": 45, "ENE": 67.5, "E": 90, "ESE": 112.5, "SE": 135, "SSE": 157.5, "S": 180,
              "SSW": 202.5, "SW": 225, "WSW": 247.5, "W": 270, "WNW": 292.5, "NW": 315, "NNW": 337.5}
NAMES = {"new": "new snow", "rounded": "rounded grains", "facets": "facets or hoar", "melt": "wet grains",
         "crust": "crust"}


# ------------------------------------------------------------------------------------------------ grains
def grain_class(g: str | None) -> str | None:
    """A grain code in five classes: new (PP, DF), rounded (RG), facets (FC, DH, SH), melt (MF) and crust."""
    if not g:
        return None
    if g in ("MFcr", "IF") or g.startswith("IF"):
        return "crust"
    two = g[:2]
    return {"PP": "new", "DF": "new", "RG": "rounded", "FC": "facets", "DH": "facets", "SH": "facets",
            "MF": "melt", "PPgp": "new"}.get(two)


def _is_crust(g: str | None, hardness: str | None = None, comment: str | None = None) -> bool:
    if grain_class(g) == "crust":
        return True
    return bool(g and g.startswith("MF") and ((hardness or "")[:1] in ("P", "K", "I")
                                              or "crust" in (comment or "").lower()))


# ------------------------------------------------------------------------------------------------ spots
def load_live(live_dir: Path = LIVE_DIR) -> tuple[dict, list[dict]]:
    live_dir = Path(live_dir)
    index = json.loads((live_dir / "index.json").read_text())
    spots = json.loads(gzip.decompress((live_dir / "spots.json.gz").read_bytes()))
    return index, spots


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _aspect(a) -> float | None:
    if a is None or a == "":
        return None
    if isinstance(a, int | float):
        return float(a) % 360
    s = str(a).strip().upper()
    if s in ("FLAT", "--", "-", "NONE"):
        return None
    if s in ASPECT_DEG:
        return float(ASPECT_DEG[s])
    try:
        return float(s) % 360
    except ValueError:
        return None


def match_spot(lat: float, lon: float, elev_m: float | None, aspect, flat: bool | None,
               spots: list[dict]) -> dict | None:
    """The spot with the smallest cost: km + 0.5 km per 100 m of height + 0.5 km per 45 degrees of aspect (0.5 km
    for a slope against a flat spot, or the reverse). Unknown elevation or aspect adds nothing."""
    a = _aspect(aspect)
    best = None
    for s in spots:
        km = _km((lat, lon), (float(s["lat"]), float(s["lon"])))
        dz = None if elev_m is None else float(s["elev_m"]) - float(elev_m)
        sa = _aspect(s.get("aspect"))
        if a is not None and sa is not None:
            dd = abs((a - sa + 180) % 360 - 180)
            ap = dd / 45 * KM_PER_45DEG
        elif flat is not None and (sa is None) != flat:  # a flat pit against a sloped spot, or the reverse
            dd, ap = None, KM_PER_45DEG
        else:
            dd, ap = None, 0.0
        cost = km + (abs(dz) / 100 * KM_PER_100M if dz is not None else 0.0) + ap
        if best is None or cost < best["cost"]:
            best = {"spot": s, "km": round(km, 2), "dz_m": None if dz is None else round(dz), "aspect_diff_deg": dd,
                    "cost": round(cost, 2)}
    if best is not None:
        best["close"] = best["km"] <= CLOSE_KM and (best["dz_m"] is None or abs(best["dz_m"]) <= CLOSE_DZ_M)
    return best


def spot_label(s: dict) -> str:
    asp = s.get("aspect") or "flat"
    kind = {"tour": "touring spot", "hwy": "highway path", "station": "weather station check spot"}.get(
        s.get("kind"), s.get("kind") or "spot")
    role = f", {s['role']}" if s.get("role") else ""
    return f"{s.get('name')} ({kind}{role}, {float(s['elev_m']):.0f} m, {asp})"


# ------------------------------------------------------------------------------------------------ profiles
def _key_time(k: str) -> pd.Timestamp:
    """Profile keys: ``YYYY-MM-DD`` (weekly, 18 UTC) or ``YYYY-MM-DDTHH`` (the last nowcast hour)."""
    return pd.Timestamp(k + ("T18" if len(k) == 10 else "") + ":00", tz="UTC")


def snapshot(live_dir: Path = LIVE_DIR, snap_dir: Path = SNAP_DIR) -> Path | None:
    """Keep today's last-nowcast profile of every spot (``<season>/<nowcast_end>.json.gz``); an existing file for
    the same nowcast hour is left as it is (raw data are immutable). Nothing is written when the daily run already
    kept the whole run as issued (ADR-470)."""
    index, spots = load_live(live_dir)
    end = index.get("nowcast_end")
    if not end:
        return None
    issued = Path(snap_dir) / str(index.get("season", "unknown")) / "issued" / f"{end}.json.gz"
    if issued.exists():
        return issued
    rec = {"format": "region-live-snapshot-1", "run_id": index.get("run_id"), "built_utc": index.get("built_utc"),
           "config_sha256": index.get("config_sha256"), "forcing_hash": index.get("forcing_hash"),
           "model": index.get("model"), "nowcast_end": end, "spots": {}}
    for s in spots:
        k = s.get("nowcast_end")
        lay = (s.get("profiles") or {}).get(k) if k else None
        if lay is None:
            continue
        hs = (s.get("hs_cm_daily") or {}).get(k[:10])
        rec["spots"][s["id"]] = {"t": k, "layers": lay, "hs_cm_day": hs}
    dest = Path(snap_dir) / str(index.get("season", "unknown")) / f"{end.replace(':', '')}.json.gz"
    if dest.exists():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(gzip.compress(json.dumps(rec, separators=(",", ":")).encode(), mtime=0))
    return dest


def load_issued(snap_dir: Path, season: str, issued: list[dict] | None = None
                ) -> tuple[dict[str, dict[str, list]], dict[str, dict[str, float]]]:
    """What the map showed on each day of the season, from the first run kept that day (``issued``: the records
    of ``ops.region_issued.load``, ADR-470; the older snapshots in ``snap_dir`` fill a day without one): ``spot id -> {profile key: layers}`` and ``spot id -> {day: snow depth cm}``."""
    days: dict[str, dict[str, dict]] = {}
    for rec in issued or []:
        days[rec["run"]["nowcast_end"][:10]] = {sid: v["nowcast"] for sid, v in rec["spots"].items()}
    for f in sorted((Path(snap_dir) / season).glob("*.json.gz")):
        rec = json.loads(gzip.decompress(f.read_bytes()))
        days.setdefault(rec["nowcast_end"][:10], rec.get("spots", {}))
    layers: dict[str, dict[str, list]] = {}
    depths: dict[str, dict[str, float]] = {}
    for day, recs in sorted(days.items()):
        for sid, v in recs.items():
            layers.setdefault(sid, {})[v["t"]] = v["layers"]
            if v.get("hs_cm_day") is not None:
                depths.setdefault(sid, {})[day] = float(v["hs_cm_day"])
    return layers, depths


def nearest_profile(spot: dict, t: pd.Timestamp, snaps: dict[str, dict[str, list]]) -> dict | None:
    """The spot's profile nearest ``t``. One the map showed at the time ("snapshot") within ``ISSUED_FIRST_H`` goes
    before today's rerun, which knows the station sensors after the date; further off, the nearest of both.
    ``{"t", "hours_off", "source", "layers"}``; None past ``MAX_HOURS_OFF``."""
    cands = []
    for k, lay in (snaps.get(spot["id"]) or {}).items():
        cands.append((abs((_key_time(k) - t).total_seconds()) / 3600, 0, k, "snapshot", lay))
    for k, lay in (spot.get("profiles") or {}).items():
        src = "nowcast" if len(k) > 10 else "weekly rerun"
        cands.append((abs((_key_time(k) - t).total_seconds()) / 3600, 1, k, src, lay))
    if not cands:
        return None
    h, _, k, src, lay = min(cands, key=lambda c: (not (c[1] == 0 and c[0] <= ISSUED_FIRST_H), c[0], c[1]))
    if h > MAX_HOURS_OFF:
        return None
    off = (_key_time(k) - t).total_seconds() / 3600
    return {"t": k, "hours_off": round(off, 1), "source": src, "layers": lay}


def model_rows(layers: list) -> list[dict]:
    """Region layers ``[thickness cm, grain, P]`` bottom to top -> rows with heights above the ground."""
    z, out = 0.0, []
    for th, g, _p in layers:
        out.append({"bot": z, "top": z + float(th), "g": g})
        z += float(th)
    return out


def display_rows(layers: list) -> list[list]:
    """Region layers -> the site's display rows (top to bottom ``[top, bottom, grain, ..., flags]``) that
    ``obs.min_layers.check_statement`` reads."""
    return [[r["top"], r["bot"], r["g"], None, None, None, None, 0] for r in reversed(model_rows(layers))]


# ------------------------------------------------------------------------------------------------ pits
def pit_rows(tr: dict) -> tuple[float | None, list[dict]]:
    """A transcription's layers as rows with heights above the ground, bottom first, and its snow depth."""
    h = tr.get("header") or {}
    lay = [x for x in tr.get("layers") or [] if x.get("top_cm") is not None and x.get("bottom_cm") is not None]
    hs = h.get("hs_cm") or (max(max(x["top_cm"], x["bottom_cm"]) for x in lay) if lay else None)
    if hs is None:
        return None, []
    rows = []
    for x in lay:
        a, b = float(x["top_cm"]), float(x["bottom_cm"])
        if tr.get("height_reference") == "depth_from_surface":
            a, b = hs - a, hs - b
        top, bot = max(a, b), min(a, b)
        rows.append({"bot": bot, "top": top, "g": x.get("grain_form"), "g2": x.get("grain_form_2"),
                     "crust": _is_crust(x.get("grain_form"), x.get("hardness"), x.get("comment"))})
    return float(hs), sorted(rows, key=lambda r: r["bot"])


def _class_at(rows: list[dict], z: float, key: str = "g") -> str | None:
    for r in rows:
        if r["bot"] <= z < r["top"] or (z == r["top"] and r is rows[-1]):
            return "crust" if r.get("crust") else grain_class(r[key])
    return None


def _spans(rows: list[dict], pick) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for r in rows:
        if not pick(r):
            continue
        if out and r["bot"] - out[-1][1] <= 0.5:
            out[-1][1] = r["top"]
        else:
            out.append([r["bot"], r["top"]])
    return [(a, b) for a, b in out]


def _words(spans: list[tuple[float, float]], hs: float, what: str) -> str:
    if not spans:
        return f"no {what}"
    return "; ".join(f"{what} {hs - b:.0f}-{hs - a:.0f} cm down" for a, b in spans[:3]) + (
        f" (+{len(spans) - 3} more)" if len(spans) > 3 else "")


def day_depth(spot: dict, t: pd.Timestamp, issued: dict[str, dict[str, float]] | None = None
              ) -> tuple[float | None, str | None]:
    """The map's snow depth (cm) at the spot on the UTC day of ``t`` and its source: as shown that day when it was
    kept ("snapshot"), else today's rerun of that day ("rerun")."""
    day = t.strftime("%Y-%m-%d")
    v = ((issued or {}).get(spot["id"]) or {}).get(day)
    if v is not None:
        return v, "snapshot"
    v = (spot.get("hs_cm_daily") or {}).get(day)
    return (None, None) if v is None else (float(v), "rerun")


def compare_pit(tr: dict, layers: list, map_hs_day: float | None = None) -> dict:
    """One pit against one map profile: depth (the map's depth that day when given, else the profile's), layer type
    by relative height, weak layers and crusts."""
    hs_p, prow = pit_rows(tr)
    mrow = model_rows(layers)
    hs_m = mrow[-1]["top"] if mrow else 0.0
    hs_d = hs_m if map_hs_day is None else map_hs_day
    out: dict = {"pit_hs_cm": hs_p, "map_hs_cm": round(hs_d, 1), "map_profile_hs_cm": round(hs_m, 1),
                 "depth_diff_cm": None if hs_p is None else round(hs_d - hs_p, 1)}
    if not prow or not hs_p or hs_m <= 0:
        return out | {"layer_type_match": None}
    # layer type, at the same share of the depth above the ground (depth differences do not count twice)
    n, same, plain, conf = 0, 0, 0, {}
    z = STEP_CM / 2
    while z < hs_p:
        a = _class_at(prow, z)
        b = _class_at(mrow, z / hs_p * hs_m)
        if a is not None:
            n += 1
            same += a == b
            plain += a == ("facets" if z < hs_p / 2 else "new")
            conf[f"{a}>{b}"] = conf.get(f"{a}>{b}", 0) + 1
        z += STEP_CM
    out["layer_type_match"] = round(same / n, 3) if n else None
    # a plain guess to set the match beside: facets in the bottom half, new snow in the top half
    out["plain_guess_match"] = round(plain / n, 3) if n else None
    out["layer_type_mixups_cm"] = dict(sorted(((k, v) for k, v in conf.items() if k.split(">")[0] != k.split(">")[1]),
                                              key=lambda kv: -kv[1])[:4])
    # weak layers: facets / depth hoar / surface hoar, matched at the same share of the depth
    weak = lambda r: grain_class(r["g"]) == "facets" or grain_class(r.get("g2")) == "facets"  # noqa: E731
    ps, ms = _spans(prow, weak), _spans([r | {"g2": None} for r in mrow], weak)
    tol = max(WEAK_TOL_CM, WEAK_TOL_FRAC * hs_p)
    scale = hs_p / hs_m

    def overl(a, b, c, d):
        return a - tol <= d and c <= b + tol

    hits = [s for s in ps if any(overl(s[0], s[1], m[0] * scale, m[1] * scale) for m in ms)]
    false = [m for m in ms if not any(overl(s[0], s[1], m[0] * scale, m[1] * scale) for s in ps)]
    out["weak_layers"] = {"pit": len(ps), "found": len(hits), "missed": len(ps) - len(hits),
                          "map_extra": len(false), "pit_words": _words(ps, hs_p, "facets/hoar"),
                          "map_words": _words(ms, hs_m, "facets/hoar")}
    # surface hoar on its own: inside a facet span it would count as found above
    out["surface_hoar"] = {"pit": len(_spans(prow, lambda r: (r["g"] or "").startswith("SH"))),
                           "map": len(_spans(mrow, lambda r: (r["g"] or "").startswith("SH")))}
    pc, mc = _spans(prow, lambda r: r["crust"]), _spans(mrow, lambda r: grain_class(r["g"]) == "crust")
    out["crusts"] = {"pit": len(pc), "map": len(mc), "pit_words": _words(pc, hs_p, "crust"),
                     "map_words": _words(mc, hs_m, "crust")}
    # stability test failures: a weak layer or crust in the map near the same share of the depth
    tests = []
    for t in tr.get("tests") or []:
        hgt = t.get("height_cm")
        if hgt is None or not t.get("score") and "X" not in str(t.get("result") or "") and "N" not in str(
                t.get("result") or ""):
            continue
        if tr.get("height_reference") == "depth_from_surface":
            hgt = hs_p - hgt
        zm = hgt / hs_p * hs_m
        near = [r for r in mrow if grain_class(r["g"]) in ("facets", "crust") and r["bot"] - tol <= zm <= r["top"] + tol]
        tests.append({"test": t.get("raw"), "depth_cm": round(hs_p - hgt), "map_has_weak_layer_near": bool(near)})
    out["tests"] = tests
    return out


def pit_time(tr: dict) -> pd.Timestamp | None:
    from snowagent.obs.localtime import to_utc

    h = tr.get("header") or {}
    if not h.get("date_local"):
        return None
    try:  # pit exports are written in the configured zone (ADR-111 / Alberta Time from 2026-11-01)
        return to_utc(f"{h['date_local']} {h.get('time_local') or '12:00'}", "Etc/GMT+7")
    except ValueError:  # an unreadable time: local noon
        return to_utc(f"{h['date_local']} 12:00", "Etc/GMT+7")


# ------------------------------------------------------------------------------------------------ MIN
def region_points(spots: list[dict]) -> dict[str, tuple[float, float]]:
    return {s["id"]: (float(s["lat"]), float(s["lon"])) for s in spots}


def check_min(reading: ReportReading, layers: list, hs_day: float | None = None) -> dict:
    """Each statement against the map's profile; snow depth against the map's depth on the report's day."""
    rows = display_rows(layers)
    hs = hs_day if hs_day is not None else (rows[0][0] if rows else 0.0)
    checks = [check_statement(s, hs, rows) for s in reading.statements]
    n = {v: sum(c.verdict == v for c in checks) for v in ("agrees", "differs", "not_checked")}
    return {"checks": [c.model_dump() for c in checks], **n}


def with_captions(reading: ReportReading, raw_path: Path) -> ReportReading:
    """Add what the report's photo captions say ("Chains of depth hoar at the base", "ECTP10 failed at ground"),
    read with the same word rules; the photos themselves are not read."""
    from snowagent.obs.min_layers import read_text

    try:
        obj = json.loads(gzip.decompress(Path(raw_path).read_bytes()))
    except (OSError, ValueError):
        return reading
    have = {(x.kind, x.present, x.where, x.depth_cm) for x in reading.statements}
    st = list(reading.statements)
    for im in obj.get("images") or []:
        cap = str((im or {}).get("caption") or "").strip()
        if not cap:
            continue
        more, _ = read_text(cap)
        for x in more:
            k = (x.kind, x.present, x.where, x.depth_cm)
            if k not in have and not (x.kind == "hs" and any(y.kind == "hs" for y in st)):
                have.add(k)
                st.append(x.model_copy(update={"quote": "photo caption: " + x.quote}))
    return reading.model_copy(update={"statements": st})


# ------------------------------------------------------------------------------------------------ season
def check_season(season: str, live_dir: Path = LIVE_DIR, snap_dir: Path = SNAP_DIR, min_dir: Path = MIN_DIR,
                 transcriptions: Path = TRANSCRIPTIONS, min_profiles: Path = MIN_PROFILES,
                 issued: list[dict] | None = None) -> dict:
    """Every pit transcription and MIN report of ``season`` (``2026-2027``) set beside its matched map spot, as the
    map was shown that day where it was kept (``issued``, see ``load_issued``)."""
    from snowagent.ingest.min import load_reports
    from snowagent.web.build import unique_reports

    index, spots = load_live(live_dir)
    snaps, depths = load_issued(snap_dir, season, issued)
    y0 = int(season[:4])
    lo, hi = pd.Timestamp(f"{y0}-09-01", tz="UTC"), pd.Timestamp(f"{y0 + 1}-08-31", tz="UTC")
    out: dict = {"format": FORMAT, "season": season, "map_run": {k: index.get(k) for k in (
        "run_id", "built_utc", "config_sha256", "forcing_hash", "model", "nowcast_end")},
                 "snapshots": len({k[:10] for v in snaps.values() for k in v}),
                 "rules": {"max_km": MAX_KM, "max_hours_off": MAX_HOURS_OFF, "km_per_100m": KM_PER_100M,
                           "km_per_45deg": KM_PER_45DEG, "weak_tol_cm": WEAK_TOL_CM, "weak_tol_frac": WEAK_TOL_FRAC},
                 "pits": [], "min": []}
    files = [(f, "pit") for f in sorted(Path(transcriptions, season).glob("*.json"))]
    files += [(f, "MIN profile photo") for f in sorted(Path(min_profiles, season).glob("*.json"))]
    for f, source in files:
        tr = json.loads(f.read_text())
        if source != "pit":  # machine-read SnowPilot charts vs other pit pictures read by eye (ADR-299)
            by_reader = (tr.get("transcriber") or {}).get("method") == "snowpilot-chart-1"
            source += ", machine-read" if by_reader else ", read by eye"
        if not tr.get("readable", True) or not tr.get("is_snow_profile", True):
            continue
        h = tr.get("header") or {}
        t = pit_time(tr)
        place = h.get("site_name_as_written") or str(tr.get("record_id", ""))[11:].rsplit("_", 1)[0].replace("_", " ")
        row = {"record_id": tr.get("record_id"), "source": source, "place": place, "t": t.isoformat() if t else None,
               "elev_m": h.get("elevation_m"), "aspect": h.get("aspect")}
        if h.get("lat") is None or h.get("lon") is None or t is None:
            out["pits"].append(row | {"not_compared": "no location or time on the pit"})
            continue
        flat = (h.get("slope_deg") == 0) if h.get("slope_deg") is not None else None
        m = match_spot(float(h["lat"]), float(h["lon"]), h.get("elevation_m"), h.get("aspect"), flat, spots)
        row["match"] = {k: v for k, v in m.items() if k != "spot"} | {"spot": m["spot"]["id"],
                                                                      "label": spot_label(m["spot"])}
        if m["km"] > MAX_KM:
            out["pits"].append(row | {"not_compared": f"nearest spot {m['km']:.0f} km away"})
            continue
        prof = nearest_profile(m["spot"], t, snaps)
        if prof is None:
            out["pits"].append(row | {"not_compared": "no map profile within 3.5 days"})
            continue
        hs_day, hs_source = day_depth(m["spot"], t, depths)
        row["profile"] = {k: prof[k] for k in ("t", "hours_off", "source")} | {"depth_source": hs_source}
        out["pits"].append(row | {"compare": compare_pit(tr, prof["layers"], hs_day)})
    try:
        reports = unique_reports(load_reports(Path(min_dir), region_points(spots)))
    except FileNotFoundError:
        reports = []
    for r in reports:
        t = pd.Timestamp(r.obs_time_utc)
        if not lo <= t <= hi:
            continue
        rd = with_captions(read_report(r), Path(min_dir) / r.raw_path)
        row = {"id": r.source_id, "t": t.strftime("%Y-%m-%d"), "title": r.title.strip(), "url": r.url,
               "photos": list(r.image_urls), "elev_m": rd.elevation_m,
               "read": [x.model_dump(exclude_defaults=True) for x in rd.statements]}
        m = match_spot(r.lat, r.lon, rd.elevation_m, None, None, spots)
        row["match"] = {k: v for k, v in m.items() if k != "spot"} | {"spot": m["spot"]["id"],
                                                                      "label": spot_label(m["spot"])}
        if not rd.statements:
            out["min"].append(row | {"not_compared": "the report names no snowpack layer or depth"})
            continue
        if m["km"] > MAX_KM:
            out["min"].append(row | {"not_compared": f"nearest spot {m['km']:.0f} km away"})
            continue
        prof = nearest_profile(m["spot"], t, snaps)
        if prof is None:
            out["min"].append(row | {"not_compared": "no map profile within 3.5 days"})
            continue
        hs_day, hs_source = day_depth(m["spot"], t, depths)
        row["profile"] = {k: prof[k] for k in ("t", "hours_off", "source")} | {"depth_source": hs_source}
        out["min"].append(row | {"compare": check_min(rd, prof["layers"], hs_day)})
    out["summary"] = summarize(out)
    return out


def summarize(res: dict) -> dict:
    pits = [p["compare"] for p in res["pits"] if "compare" in p]
    mins = [m["compare"] for m in res["min"] if "compare" in m]
    by_kind: dict[str, dict[str, int]] = {}
    for m in res["min"]:
        for c in (m.get("compare") or {}).get("checks", []):
            k = by_kind.setdefault(c["kind"], {"agrees": 0, "differs": 0, "not_checked": 0})
            k[c["verdict"]] += 1
    dd = [p["depth_diff_cm"] for p in pits if p.get("depth_diff_cm") is not None]
    lt = [p["layer_type_match"] for p in pits if p.get("layer_type_match") is not None]
    pg = [p["plain_guess_match"] for p in pits if p.get("plain_guess_match") is not None]
    wl = [p["weak_layers"] for p in pits if p.get("weak_layers")]
    return {"pits": len(res["pits"]), "pits_compared": len(pits),
            "pit_mean_depth_diff_cm": round(sum(dd) / len(dd), 1) if dd else None,
            "pit_mean_abs_depth_diff_cm": round(sum(map(abs, dd)) / len(dd), 1) if dd else None,
            "pit_layer_type_match": round(sum(lt) / len(lt), 3) if lt else None,
            "pit_plain_guess_match": round(sum(pg) / len(pg), 3) if pg else None,
            "pit_weak_layers": {"pit": sum(w["pit"] for w in wl), "found": sum(w["found"] for w in wl),
                                "map_extra": sum(w["map_extra"] for w in wl)},
            "pit_surface_hoar": {"pit": sum(p.get("surface_hoar", {}).get("pit", 0) for p in pits),
                                 "map": sum(p.get("surface_hoar", {}).get("map", 0) for p in pits)},
            "min_reports": len(res["min"]), "min_compared": len(mins),
            "min_statements": {v: sum(m[v] for m in mins) for v in ("agrees", "differs", "not_checked")},
            "min_by_kind": by_kind,
            "min_photos": sum(len(m["photos"]) for m in res["min"])}


def season_summary(res: dict) -> str:
    """The season file in plain words (Markdown)."""
    s = res["summary"]
    run = res["map_run"]
    lines = [f"# Regional map against this winter's pits and MIN reports, {res['season']}", "",
             "Check only: nothing here trains or tunes anything (this winter is the blind test). The map has no "
             "hardness, so hardness is not compared. MIN reports are other people's unverified notes; a difference "
             "is something to look into, not a score.", "",
             f"Map run {run.get('run_id')} (built {run.get('built_utc')}); {res['snapshots']} daily snapshots kept so "
             "far. A \"weekly rerun\" profile is today's run of a past week, which already knows the station snow "
             "sensors up to today; a \"snapshot\" is what the map showed that day.", "",
             "## Pits", ""]
    if s["pits_compared"]:
        w = s["pit_weak_layers"]
        lines += [f"{s['pits_compared']} of {s['pits']} pits compared. Snow depth: map {s['pit_mean_depth_diff_cm']:+.0f} cm "
                  f"on average (typical miss {s['pit_mean_abs_depth_diff_cm']:.0f} cm). Layer type matches over "
                  f"{s['pit_layer_type_match'] * 100:.0f}% of the pit depth (a plain guess of facets in the bottom half and new "
                  f"snow on top: {s['pit_plain_guess_match'] * 100:.0f}%). Weak layers (facets, depth hoar, surface "
                  f"hoar): {w['found']} of {w['pit']} found; {w['map_extra']} in the map that the pits don't have. Surface hoar "
                  f"layers on their own: pits {s['pit_surface_hoar']['pit']}, map {s['pit_surface_hoar']['map']}.", ""]
    for p in res["pits"]:
        head = (f"- **{p['t'][:10] if p.get('t') else '?'} {p.get('place')}** ({p.get('elev_m')} m, "
                f"{p.get('aspect') or 'flat'}" + (f"; {p['source']}" if p.get("source", "pit") != "pit" else "") + ")")
        if "compare" not in p:
            lines += [head + f": not compared, {p.get('not_compared')}"]
            continue
        c, m, pr = p["compare"], p["match"], p["profile"]
        lines += [head + f" vs {m['label']}, {m['km']:.1f} km away; map profile {pr['t']} ({pr['source']}, "
                  f"{pr['hours_off']:+.0f} h)",
                  f"  - depth: pit {c['pit_hs_cm']:.0f} cm, map {c['map_hs_cm']:.0f} cm that day",
                  f"  - layer type matches over {c['layer_type_match'] * 100:.0f}% of the depth (plain guess "
                  f"{c['plain_guess_match'] * 100:.0f}%)"
                  + (" (biggest mix-ups: " + ", ".join(
                      f"pit {NAMES.get(k.split('>')[0], k.split('>')[0])} where the map has "
                      f"{NAMES.get(k.split('>')[1], k.split('>')[1])} {v:.0f} cm" for k, v in
                      c["layer_type_mixups_cm"].items()) + ")" if c.get("layer_type_mixups_cm") else ""),
                  f"  - weak layers: pit {c['weak_layers']['pit_words']}; map {c['weak_layers']['map_words']}",
                  f"  - crusts: pit {c['crusts']['pit_words']}; map {c['crusts']['map_words']}"]
        for t in c.get("tests", []):
            lines.append(f"  - test {t['test']} {t['depth_cm']} cm down: map "
                         + ("has a weak layer or crust near there" if t["map_has_weak_layer_near"] else
                            "has no weak layer or crust near there"))
    lines += ["", "## MIN reports", ""]
    ms = s["min_statements"]
    lines += [f"{s['min_reports']} reports near the map's spots; {s['min_compared']} name something the map can be "
              f"checked on: {ms['agrees']} statements agree, {ms['differs']} differ, {ms['not_checked']} not checked. "
              f"{s['min_photos']} photos listed for a person to look at.", ""]
    for k, v in s["min_by_kind"].items():
        lines.append(f"- {k.replace('_', ' ')}: {v['agrees']} agree, {v['differs']} differ")
    lines.append("")
    for m in res["min"]:
        if "compare" not in m:
            continue
        pr = m["profile"]
        lines.append(f"- {m['t']} [{m['title']}]({m['url']}) vs {m['match']['label']}, {m['match']['km']:.1f} km "
                     f"({pr['source']} {pr['t']}, {pr['hours_off']:+.0f} h)"
                     + (f"; {len(m['photos'])} photos" if m["photos"] else ""))
        lines += [f"  - {x['verdict'].replace('_', ' ')}: report {x['said']}; map {x['model']}"
                  for x in m["compare"]["checks"]]
    return "\n".join(lines) + "\n"
