"""Reported surface hoar on the regional map (ADR-341): the surface hoar layers people reported this winter (MIN
reports near the map's spots, the owner's pits and SnowPilot profiles in MIN photos), found in every spot's modelled
snowpack by date.

The main model does not keep thin buried surface hoar, and adding it lost on past winters (ADR-256, ADR-274,
ADR-275), so the map shows none. This module does not change the model. It uses the live run's day surfaces
(``region_live.day_surfaces``: how far below the surface each past day's surface lies at a saved profile) to:

1. date each sighting at its nearest spot. Hoar seen on the surface is named by the last day before the next snow
   covered it by ``BURY_CM`` at that spot; hoar seen buried at a depth is named by the day whose surface lay at that
   depth at the time ("about", since it rests on the model's snow depth and settling);
2. group sightings across the region whose dates fall within ``GROUP_DAYS`` of each other into one layer, named by
   its most common date, as bulletins name layers;
3. give, at every spot, the depth of that day's surface in the spot's snowpack now and the model's grain just below
   it, with the distance to the nearest report of the layer.

Whether the hoar survived at a spot is not known: the map shows where the dated surface lies, and how close the
nearest report is. Decision support only, not an avalanche forecast.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

VERSION = "region-hoar-1"
RADIUS_KM = 15.0  # a report this close counts as "reported nearby" (the site's MIN radius, ADR-276)
MAX_KM = 25.0  # sightings farther than this from every spot are left out
GROUP_DAYS = 3
SNAP_CM, SNAP_FRAC = 8.0, 0.2  # a buried sighting belongs to a dated layer when its depth is this close to it
MIN_DEPTH_ONLY = 2  # sightings dated by depth alone make a layer only when this many agree
BURY_CM = 2.0  # snow on top (as it lies now) that buries a surface (weak_layers.BURIED_MIN_CM)
QUOTE_CHARS = 160
NOTE = ("Surface hoar people reported this winter, found in each spot's modelled snowpack by date: the line is where "
        "that day's snow surface lies now. The model itself does not keep thin buried surface hoar, so whether the "
        "hoar survived at a spot is not known; solid marks have a report of the layer within 15 km. Check in the "
        "field.")
TEST_WORDS = re.compile(r"compression test|column test|\b(?:CT|ECT|PST|RB)[A-Z]?\s?\d|\bfail(?:ing|ed|s|ure)?\b|"
                        r"\bpropagat|\bsudden (?:planar|collapse)", re.I)


@dataclass
class Sighting:
    t: pd.Timestamp
    source: str  # "min" | "pit" | "min-profile"
    title: str
    lat: float
    lon: float
    elev_m: float | None
    where: str  # "surface" | "buried" | "unknown" (treated as surface)
    depth_cm: float | None = None  # below the surface, buried only
    hs_cm: float | None = None  # the observer's snow depth, when given
    size_mm: float | None = None
    quote: str = ""
    url: str | None = None
    spot: str | None = None
    km: float | None = None

    def out(self) -> dict:
        return {"t": self.t.strftime("%Y-%m-%dT%H:%MZ"), "src": self.source, "title": self.title,
                "lat": round(self.lat, 4), "lon": round(self.lon, 4), "elev": self.elev_m, "where": self.where,
                "depth": None if self.depth_cm is None else round(self.depth_cm, 1), "size": self.size_mm,
                "quote": self.quote, "url": self.url, "spot": self.spot,
                "km": None if self.km is None else round(self.km, 1)}


@dataclass
class _Placed:
    s: Sighting
    day: str  # the layer's date at this sighting (ISO day)
    by_depth: bool


@dataclass
class _Layer:
    members: list[_Placed] = field(default_factory=list)


def _q(text: str) -> str:
    q = " ".join(str(text).split())
    return q[:QUOTE_CHARS] + ("…" if len(q) > QUOTE_CHARS else "")


def _is_sh(grain, tag) -> bool:
    g = str(grain or "")
    t = str(tag or "")
    return g.startswith("SH") or "surface hoar" in t.lower() or " SH" in f" {t}"


def _top(x: dict, hs: float, down: bool) -> float:
    """A transcribed layer's top, above the ground."""
    a, b = float(x["top_cm"]), float(x["bottom_cm"])
    if down:
        a, b = hs - a, hs - b
    return max(a, b)


# ------------------------------------------------------------------------------------------------ sightings


def min_sightings(reports: list, raw_dir: Path | None = None) -> list[Sighting]:
    """MIN reports (``ingest.min`` records) that say surface hoar is there (``obs.min_layers``, captions too)."""
    from snowagent.obs.min_layers import read_report
    from snowagent.obs.region_check import with_captions

    out = []
    for r in reports:
        rd = read_report(r)
        if raw_dir is not None and getattr(r, "raw_path", None):
            rd = with_captions(rd, Path(raw_dir) / r.raw_path)
        st = [s for s in rd.statements if s.kind == "surface_hoar" and s.present]
        if not st:
            continue
        s = next((x for x in st if x.where in ("buried", "under_crust") and x.depth_cm is not None), None) \
            or next((x for x in st if x.where == "surface"), None) \
            or next((x for x in st if x.where in ("buried", "under_crust")), None) or st[0]
        where = "buried" if s.where == "under_crust" else s.where
        if where != "buried" and TEST_WORDS.search(s.quote):  # "failing on surface hoar" in a test: it is buried
            where = "buried"
        out.append(Sighting(pd.Timestamp(r.obs_time_utc).tz_convert("UTC"), "min", (r.title or "MIN report").strip(),
                            float(r.lat), float(r.lon), rd.elevation_m, where,
                            s.depth_cm if where == "buried" else None, r.hs_cm, None, _q(s.quote), r.url))
    return out


def pit_sightings(transcriptions: list[dict], source: str = "pit") -> list[Sighting]:
    """Pit transcriptions (``transcription-1``): hoar on top, and buried layers drawn as SH or tagged surface hoar."""
    from snowagent.obs.region_check import pit_time

    out = []
    for tr in transcriptions:
        h = tr.get("header") or {}
        t = pit_time(tr)
        if not tr.get("readable", True) or not tr.get("is_snow_profile", True) or t is None or \
                h.get("lat") is None or h.get("lon") is None:
            continue
        lay = [x for x in tr.get("layers") or [] if x.get("top_cm") is not None and x.get("bottom_cm") is not None]
        hs = h.get("hs_cm") or (max(max(x["top_cm"], x["bottom_cm"]) for x in lay) if lay else None)
        if not lay or not hs:
            continue
        hs = float(hs)
        down = tr.get("height_reference") == "depth_from_surface"
        tops = {id(x): _top(x, hs, down) for x in lay}
        lay = sorted(lay, key=lambda x: -tops[id(x)])
        place = h.get("site_name_as_written") or str(tr.get("record_id", ""))
        title = f"{'Pit' if source == 'pit' else 'MIN profile photo'}: {place}, {t:%Y-%m-%d}"
        base = {"t": t.tz_convert("UTC"), "source": source, "title": title, "lat": float(h["lat"]),
                "lon": float(h["lon"]), "elev_m": h.get("elevation_m"), "hs_cm": hs}
        for i, x in enumerate(lay):
            if not _is_sh(x.get("grain_form"), x.get("date_tag")):
                continue
            size = x.get("grain_size_mm")
            size = max((v for v in size if v is not None), default=None) if isinstance(size, list) else size
            top = tops[id(x)]
            if i == 0 and hs - top < BURY_CM:
                out.append(Sighting(**base, where="surface", size_mm=size, quote="surface hoar on the surface"))
            else:
                tag = x.get("date_tag")
                words = f"{x.get('grain_form') or ''} layer {hs - top:g} cm down" + (f", tagged \"{tag}\"" if tag else "")
                out.append(Sighting(**base, where="buried", depth_cm=hs - top, size_mm=size, quote=words))
    return out


def season_sightings(season: str, spots: list[dict], min_dir: Path, transcriptions: Path,
                     min_profiles: Path) -> list[Sighting]:
    """Every sighting of ``season`` (``2026-2027``) from the archived MIN reports and the transcriptions."""
    from snowagent.ingest.min import load_reports
    from snowagent.obs.region_check import region_points
    from snowagent.web.build import unique_reports

    y0 = int(season[:4])
    lo, hi = pd.Timestamp(f"{y0}-09-01", tz="UTC"), pd.Timestamp(f"{y0 + 1}-08-31", tz="UTC")
    try:
        reports = unique_reports(load_reports(Path(min_dir), region_points(spots)))
    except FileNotFoundError:
        reports = []
    reports = [r for r in reports if lo <= pd.Timestamp(r.obs_time_utc) <= hi]
    out = min_sightings(reports, Path(min_dir))
    for folder, source in ((transcriptions, "pit"), (min_profiles, "min-profile")):
        d = Path(folder) / season
        if d.is_dir():
            out += pit_sightings([json.loads(f.read_text()) for f in sorted(d.glob("*.json"))], source)
    return out


# ------------------------------------------------------------------------------------------------ placing


def _now_key(rec: dict) -> str | None:
    k = rec.get("nowcast_end")
    return k if k in (rec.get("surfaces") or {}) else max(rec.get("surfaces") or {}, default=None)


def _days(rec: dict) -> list[str]:
    d0 = pd.Timestamp(rec["surfaces_from"])
    n = len(rec["surfaces"][_now_key(rec)])
    return [(d0 + pd.Timedelta(days=i)).strftime("%Y-%m-%d") for i in range(n)]


def _hs_at(rec: dict, day: str) -> float | None:
    hs = rec.get("hs_cm_daily") or {}
    return hs.get(day) if day in hs else None


def date_sighting(s: Sighting, rec: dict) -> _Placed | None:
    """The layer's date for one sighting at its spot (``rec``: the spot's live record with ``surfaces``)."""
    key = _now_key(rec)
    if key is None:
        return None
    sn = rec["surfaces"][key]  # depth now of each day's surface
    days = _days(rec)
    tday = s.t.strftime("%Y-%m-%d")
    if tday not in days:  # seen today (no full day yet) or before tracking began
        if tday >= key[:10] and days:
            i0 = len(days) - 1
        else:
            return None
    else:
        i0 = days.index(tday)
    if sn[i0] is None:
        return None
    if s.where in ("surface", "unknown"):
        # buried once BURY_CM of the snow that lies on it now had fallen; named by the last day before that
        for j in range(i0 + 1, len(days)):
            if sn[j] is not None and sn[i0] - sn[j] >= BURY_CM:
                return _Placed(s, days[j - 1], False)
        top = sn[-1] if sn[-1] is not None else 0.0
        if sn[i0] - top >= BURY_CM:  # covered on the last (part) day
            return _Placed(s, days[-1], False)
        return _Placed(s, "surface", False)
    if s.depth_cm is None:
        return None
    then = depths_then(rec, tday)
    best, err = None, None
    for day, zi in then.items():
        e = abs(zi - s.depth_cm)
        if err is None or e <= err:  # equal: the last day that surface stood (as layers are named)
            best, err = day, e
    if best is None or err > max(SNAP_CM, SNAP_FRAC * s.depth_cm):  # no day's surface near the reported depth
        return None
    return _Placed(s, best, True)


def depths_then(rec: dict, tday: str) -> dict[str, float]:
    """How far below the surface each earlier day's surface lay at this spot on ``tday`` (cm): its depth now less
    the snow that has fallen since ``tday``, stretched back by how much the snow of ``tday`` has settled since. The
    report's depth is used as written, not as a share of its snow depth: the snow above a layer is storm snow,
    which differs less between slopes than the whole snowpack does."""
    key = _now_key(rec)
    days = _days(rec) if key else []
    if tday not in days:
        return {}
    sn = rec["surfaces"][key]
    i0 = days.index(tday)
    hs_t = _hs_at(rec, tday)
    if sn[i0] is None or not hs_t or hs_t <= 0:
        return {}
    hs = rec.get("hs_cm_daily") or {}
    old = (hs[max(hs)] if hs else 0.0) - sn[i0]  # the snow that was there at the sighting, as it lies now
    c = old / hs_t if old > 0 else 1.0  # how much it has settled since
    return {days[i]: (sn[i] - sn[i0]) / c for i in range(i0 + 1) if sn[i] is not None}


def _grain_at(layers: list, depth_cm: float) -> str | None:
    """The model's grain just below ``depth_cm`` under the surface (layers ``[cm, grain, P]`` bottom to top)."""
    tot = sum(float(x[0]) for x in layers)
    z = tot - depth_cm - 0.5  # height above the ground, just under the surface of that day
    acc = 0.0
    for x in layers:
        acc += float(x[0])
        if z < acc:
            g = str(x[1])
            return g[:4] if g.startswith("MFcr") else g[:2]
    return None


def _name(day: str, about: bool) -> str:
    if day == "surface":
        return "Surface hoar on the surface now (reported)"
    d = pd.Timestamp(day)
    return f"{'about ' if about else ''}{d:%b} {d.day} surface hoar (reported)"


def build(recs: list[dict], sightings: list[Sighting]) -> dict:
    """The reported layers across the map: dated, grouped, and found in every spot's snowpack now."""
    from snowagent.obs.region_check import match_spot

    spots = [r for r in recs if r.get("surfaces")]
    by_id = {r["id"]: r for r in spots}
    direct, deep, mentions = [], [], []
    for s in sorted(sightings, key=lambda x: x.t):
        if not spots:
            mentions.append(s)
            continue
        m = match_spot(s.lat, s.lon, s.elev_m, None, None, spots)
        s.spot, s.km = m["spot"]["id"], float(m["km"])
        if s.km > MAX_KM or (s.where == "buried" and s.depth_cm is None):
            mentions.append(s)
        elif s.where == "buried":
            deep.append(s)
        else:
            p = date_sighting(s, by_id[s.spot])
            (direct.append(p) if p is not None else mentions.append(s))
    groups = _group(direct)
    # hoar found buried at a depth: the dated layer whose surface lay closest to that depth there, else its own date
    loose = []
    for s in deep:
        then = depths_then(by_id[s.spot], s.t.strftime("%Y-%m-%d"))
        best = min(((abs(then[_day(g)] - s.depth_cm), i) for i, g in enumerate(groups) if _day(g) in then),
                   default=None)
        if best is not None and best[0] <= max(SNAP_CM, SNAP_FRAC * s.depth_cm):
            groups[best[1]].members.append(_Placed(s, _day(groups[best[1]]), True))
            continue
        p = date_sighting(s, by_id[s.spot])
        (loose.append(p) if p is not None else mentions.append(s))
    for g in _group(loose):
        if len(g.members) >= MIN_DEPTH_ONLY:
            groups.append(g)
        else:
            mentions += [x.s for x in g.members]
    mentions.sort(key=lambda x: x.t)
    layers = []
    for g in groups:
        day = _day(g)
        about = all(x.by_depth for x in g.members)
        at = {}
        for r in spots:
            key = _now_key(r)
            days = _days(r)
            if day == "surface":
                d = 0.0
            elif day in days:
                d = r["surfaces"][key][days.index(day)]
            else:
                d = None
            if d is None:
                continue
            km = min(_km((r["lat"], r["lon"]), (x.s.lat, x.s.lon)) for x in g.members)
            layers_now = (r.get("profiles") or {}).get(key) or []
            at[r["id"]] = [round(d, 1), _grain_at(layers_now, d) if layers_now else None, round(km, 1)]
        layers.append({"name": _name(day, about), "date": None if day == "surface" else day, "about": about,
                       "sightings": [x.s.out() | {"date": x.day, "by_depth": x.by_depth}
                                     for x in sorted(g.members, key=lambda x: x.s.t)],
                       "near": sum(1 for v in at.values() if v[2] <= RADIUS_KM), "spots": at})
    # still on the surface first, then the newest buried layer
    layers.sort(key=lambda x: (x["date"] is not None, -pd.Timestamp(x["date"]).toordinal() if x["date"] else 0))
    return {"version": VERSION, "note": NOTE, "radius_km": RADIUS_KM, "bury_cm": BURY_CM,
            "group_days": GROUP_DAYS, "layers": layers, "mentions": [s.out() for s in mentions]}


def _day(g: _Layer) -> str:
    """A layer's date: the most common date of its sightings (those seen on the surface first; ties: the later)."""
    seen = [x for x in g.members if not x.by_depth] or g.members
    cnt = Counter(x.day for x in seen)
    return max(cnt, key=lambda d: (cnt[d], d))


def _group(placed: list[_Placed]) -> list[_Layer]:
    """Sightings whose dates fall within ``GROUP_DAYS`` of the group's first are one layer."""
    groups: list[_Layer] = []
    for p in sorted(placed, key=lambda x: (x.day == "surface", x.day, x.s.t)):
        g = groups[-1] if groups else None
        first = g.members[0].day if g else None
        if g and (p.day == first == "surface" or (p.day != "surface" and first != "surface" and
                                                   (pd.Timestamp(p.day) - pd.Timestamp(first)).days <= GROUP_DAYS)):
            g.members.append(p)
        else:
            groups.append(_Layer([p]))
    return groups


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    from snowagent.obs.region_check import _km as km

    return km(a, b)


def write(recs: list[dict], season: str, out: Path, run: dict, min_dir: Path, transcriptions: Path,
          min_profiles: Path) -> dict:
    """Build and write ``reported_hoar.json`` next to the live spot file; returns a short summary."""
    res = build(recs, season_sightings(season, recs, min_dir, transcriptions, min_profiles))
    res["run"] = run
    res["season"] = season
    Path(out, FILE).write_text(json.dumps(res, separators=(",", ":")))
    return {"layers": [(x["name"], len(x["sightings"]), x["near"]) for x in res["layers"]],
            "mentions": len(res["mentions"])}


FILE = "reported_hoar.json"
