"""Reported surface hoar beside the main model (ADR-276): surface hoar that people saw (Mountain Information Network
reports near a plot, and the plot's own pits), placed in the main model's snowpack and followed after snow buried it.

The main model does not keep thin buried surface hoar (ADR-256, ADR-274, ADR-275: three ways of adding it lost on
past winters). Forecasters still want to see the layers people reported. This module does not change the model: it
only uses the model's daily profiles to place each sighting, the way the weak layer tracker places the model's own
layers (by "mass height", the water equivalent below it, which does not change as snow settles):

- hoar seen on the surface sits at the model's snow surface that day;
- hoar seen buried at a depth sits that far below the model's surface (a pit's depth is scaled by the pit's own
  snow depth, so a pit with more or less snow than the model still lands on the same layer);
- a public report that gives a depth but not its own snow depth cannot be scaled: it joins the dated layer
  (seen on the surface, or dated in a pit) whose depth that day is closest (within ``SNAP_CM`` or ``SNAP_FRAC``), and is listed, not dated, when
  none is that close (ADR-431, the regional map's rule, ADR-341);
- its burial date is the last day the model's surface stood at that mass height, which is how bulletins name layers;
  a pit layer its observer dated ("Jan 24 SH") keeps the observer's date (ADR-431);
- sightings with burial dates within ``GROUP_DAYS`` of each other are one layer;
- each day after, the layer's depth is the model's snow above that mass height, and the model's own grain there is
  shown beside it;
- when the model restarts from a pit its whole column is replaced, so mass heights before and after are not the same
  snow: a layer keeps its share of the snow depth across the restart (``Restart``, ADR-431).

A report of buried hoar that cannot be placed is listed on its own. Decision support only.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.web.weak_layers import BURIED_MIN_CM, DAY_HOUR, Row, parse_rows

VERSION = "reported-hoar-2"
RADIUS_KM = 15.0  # the same MIN radius as the site's report lists (web.build.PUBLIC_RADIUS_KM)
GROUP_DAYS = 2
SNAP_CM, SNAP_FRAC = 8.0, 0.2  # a depth without a snow depth belongs to a dated layer this close (as web.region_hoar)
QUOTE_CHARS = 160
NOTE = ("Surface hoar people reported near this plot, placed in the main model's snowpack and followed after snow "
        "buried it. The model itself does not keep thin buried surface hoar; these layers come from the reports. "
        "Reports can come from other slopes up to 15 km away: check them in the field.")
GRAIN_WORDS = {"PP": "new snow", "DF": "broken new snow", "RG": "rounds", "FC": "facets", "DH": "depth hoar",
               "SH": "surface hoar", "MF": "melt forms", "MFcr": "a crust", "IF": "ice"}
SH_WORDS = re.compile(r"surface\s*hoar|\bSH\b", re.I)


@dataclass
class Sighting:
    t: str  # UTC, ISO minutes
    source: str  # "min" | "pit"
    title: str
    where: str  # "surface" | "buried" | "unknown" (the report does not say: treated as surface)
    depth_cm: float | None = None  # below the surface, when buried
    frac: float | None = None  # pits: the layer's height as a share of the pit's snow depth
    size_mm: float | None = None
    quote: str = ""
    url: str | None = None
    km: float | None = None
    dated: str | None = None  # pits: the layer's date by its observer (ISO day)

    def out(self) -> dict:
        return {"t": self.t, "src": self.source, "title": self.title, "where": self.where,
                "depth": None if self.depth_cm is None else round(self.depth_cm, 1), "size": self.size_mm,
                "quote": self.quote, "url": self.url, "km": None if self.km is None else round(self.km, 1)}


@dataclass
class _Placed:
    s: Sighting
    k: int  # day index of the sighting
    m: float  # mass height (mm w.e. from the ground)
    named: int | None  # burial day index (last day the surface stood at m), None while on the surface


@dataclass
class _Layer:
    members: list[_Placed] = field(default_factory=list)


@dataclass
class Restart:
    """The model's column replaced by a pit's: ``k`` is the first day index after it. ``before`` and ``after`` are
    the mass heights of the same shares of the snow depth in the last profile before and the first one after."""
    k: int
    t: str  # the first profile after the restart (nowcast key)
    before: np.ndarray
    after: np.ndarray


@dataclass
class _Season:
    dates: list[str]
    days: list[list[Row]]
    surface: list[float]  # each day's surface mass height, in that day's own column
    restarts: list[Restart]

    def carry(self, m: float, k_from: int, k_to: int) -> float:
        """Mass height ``m`` in the column of day ``k_from``, as the mass height of the same layer on day ``k_to``."""
        for r in self.restarts:
            if k_from < r.k <= k_to:
                m = float(np.interp(m, r.before, r.after))
        for r in reversed(self.restarts):
            if k_to < r.k <= k_from:
                m = float(np.interp(m, r.after, r.before))
        return m

    def last_surface(self, m: float, k: int, first: int = 0) -> int | None:
        """The last day in [first, k] on which the surface stood at or below mass height ``m`` of day ``k``."""
        return max((i for i in range(first, k + 1) if self.surface[i] <= self.carry(m, k, i) + 0.5), default=None)


def _iso(t) -> str:
    return pd.Timestamp(t).tz_convert("UTC").strftime("%Y-%m-%dT%H:%MZ")


def _size(v) -> float | None:
    if isinstance(v, list):
        v = max((x for x in v if x is not None), default=None)
    return float(v) if v else None


def min_sightings(reports: list, plot: str, start: pd.Timestamp, end: pd.Timestamp,
                  radius_km: float = RADIUS_KM) -> list[Sighting]:
    """Reports within ``radius_km`` of ``plot`` in [start, end] that say surface hoar is there (``obs.min_layers``)."""
    from snowagent.obs.min_layers import read_report

    out = []
    for r in reports:
        km = r.distance_km.get(plot)
        t = pd.Timestamp(r.obs_time_utc)
        if km is None or km > radius_km or not start <= t <= end:
            continue
        st = [s for s in read_report(r).statements if s.kind == "surface_hoar" and s.present]
        if not st:
            continue
        # one sighting per report: a depth if any statement gives one, else surface, else buried, else unknown
        s = next((x for x in st if x.where == "buried" and x.depth_cm is not None), None) \
            or next((x for x in st if x.where == "surface"), None) or next((x for x in st if x.where == "buried"), None) \
            or st[0]
        where = "buried" if s.where == "under_crust" else s.where
        q = " ".join(s.quote.split())
        # with the report's own snow depth, a depth is scaled like a pit's (same share of the model's snow)
        frac = (r.hs_cm - s.depth_cm) / r.hs_cm if where == "buried" and s.depth_cm is not None and r.hs_cm and \
            r.hs_cm > s.depth_cm else None
        out.append(Sighting(_iso(t), "min", r.title or "MIN report", where, s.depth_cm, frac, None,
                            q[:QUOTE_CHARS] + ("…" if len(q) > QUOTE_CHARS else ""), r.url, km))
    return out


def _tag_day(tag: str, pit_day: str) -> str | None:
    """The day in an observer's layer name ("Jan 24 SH"), in the pit's winter; None without a day."""
    from snowagent.lab.services.named_layers import formation_date, parse_tag

    t = parse_tag(tag)
    if t is None or t.day is None:
        return None
    return formation_date(t, dt.date.fromisoformat(pit_day))[0].isoformat()


def pit_sightings(pits: list[dict]) -> list[Sighting]:
    """The plot's own pits: hoar on top (top layer SH), and buried layers drawn or tagged as
    surface hoar (observers often draw an old hoar layer as facets and name it in the tag)."""
    out = []
    for p in pits:
        hs = p.get("hs_cm")
        L = sorted(p.get("layers") or [], key=lambda x: -(x.get("top_cm") or 0.0))
        if not L or not hs:
            continue
        t = _iso(p["obs_time_utc"])
        day = t[:10]
        top = L[0]
        if str(top.get("grain_form") or "").startswith("SH"):
            out.append(Sighting(t, "pit", f"Plot pit {day}", "surface", None, None, _size(top.get("grain_size_mm")),
                                "surface hoar on the surface"))
        for x in L[1:]:
            tag = str(x.get("date_tag") or "")
            if not (str(x.get("grain_form") or "").startswith("SH") or SH_WORDS.search(tag)):
                continue
            top_cm = float(x.get("top_cm") or 0.0)
            words = f"{x.get('grain_form') or ''} layer {top_cm:g} cm above the ground" + (f", tagged \"{tag}\"" if tag else "")
            out.append(Sighting(t, "pit", f"Plot pit {day}", "buried", max(0.0, float(hs) - top_cm),
                                top_cm / float(hs), _size(x.get("grain_size_mm")), words, dated=_tag_day(tag, day)))
    return out


def _mass_at_height(rows: list[Row], h_cm: float) -> float:
    for r in reversed(rows):  # from the ground up
        if r.bot_cm <= h_cm <= r.top_cm:
            f = (h_cm - r.bot_cm) / r.dz_cm if r.dz_cm > 0 else 1.0
            return r.m_bot + f * (r.m_top - r.m_bot)
    return rows[0].m_top if rows and h_cm > rows[0].top_cm else 0.0


def _at_mass(rows: list[Row], m: float) -> tuple[float, str] | None:
    """(depth below the surface cm, the model's grain) at mass height ``m``; None when the snow there is gone."""
    if not rows or m > rows[0].m_top + 0.5:
        return None
    hs = rows[0].top_cm
    for r in rows:  # from the surface down
        if r.m_bot < m <= r.m_top + 0.5 or (m <= 0.0 and r is rows[-1]):
            f = min(1.0, (m - r.m_bot) / (r.m_top - r.m_bot)) if r.m_top > r.m_bot else 1.0
            g = r.grain[:4] if r.grain.startswith("MFcr") else r.grain[:2]
            return max(0.0, hs - (r.bot_cm + f * r.dz_cm)), g
    return None


def _utc(t: str) -> pd.Timestamp:
    t = str(t)
    return pd.Timestamp(f"{t}:00" if len(t) == 13 else t.rstrip("Z"), tz="UTC")


def _season(nowcast: list[dict], restarts: list[dict]) -> _Season:
    daily = [p for p in nowcast if p["t"].endswith(f"T{DAY_HOUR:02d}")]
    dates = [p["t"][:10] for p in daily]
    days = [parse_rows(p.get("L") or []) for p in daily]
    out = []
    times = [_utc(p["t"]) for p in nowcast]
    for pit in sorted(restarts, key=lambda x: x["t"]):
        j = next((i for i, t in enumerate(times) if t >= _utc(pit["t"])), None)  # as since-pit.js startOf
        if not j:
            continue
        a, b = parse_rows(nowcast[j - 1].get("L") or []), parse_rows(nowcast[j].get("L") or [])
        k = next((i for i, p in enumerate(daily) if p["t"] >= nowcast[j]["t"]), None)
        if not a or not b or k is None:
            continue
        share = sorted({0.0, 1.0} | {r.top_cm / x[0].top_cm for x in (a, b) for r in x if x[0].top_cm > 0})
        out.append(Restart(k, nowcast[j]["t"], np.array([_mass_at_height(a, z * a[0].top_cm) for z in share]),
                           np.array([_mass_at_height(b, z * b[0].top_cm) for z in share])))
    return _Season(dates, days, [r[0].m_top if r else 0.0 for r in days], out)


def _place(s: Sighting, sn: _Season) -> _Placed | None:
    dates, days = sn.dates, sn.days
    k = max((i for i, d in enumerate(dates) if d <= s.t[:10]), default=None)
    if k is None or not days[k]:
        return None
    rows = days[k]
    if s.where in ("surface", "unknown"):
        m = sn.surface[k]
    elif s.frac is not None:
        m = _mass_at_height(rows, s.frac * rows[0].top_cm)
    elif s.depth_cm is not None:
        m = _mass_at_height(rows, rows[0].top_cm - s.depth_cm)
    else:
        return None
    named = None
    if s.where in ("surface", "unknown"):
        # buried once snow covers it by BURIED_MIN_CM; named by the last day the surface stood at it
        for j in range(k + 1, len(days)):
            a = _at_mass(days[j], sn.carry(m, k, j))
            if a is None:
                break
            if a[0] >= BURIED_MIN_CM:
                named = max((i for i in range(k, j) if sn.surface[i] <= sn.carry(m, k, i) + 0.5), default=k)
                break
    elif s.dated in dates:
        named = dates.index(s.dated)
    else:
        named = sn.last_surface(m, k)
        if named is None:
            return None  # below the model's first snow: cannot be named
    return _Placed(s, k, m, named)


def _name(day: str | None, by_depth: bool = False) -> str:
    if day is None:
        return "surface hoar on the surface (reported)"
    d = dt.date.fromisoformat(day)
    return f"{'about ' if by_depth else ''}{d:%b} {d.day} surface hoar (reported)"


def _is_dated(p: _Placed) -> bool:
    return p.s.where in ("surface", "unknown") or p.s.dated is not None


def _snap(s: Sighting, placed: list[_Placed], sn: _Season) -> _Placed | None:
    """A public report's depth, without its own snow depth: on the layer seen on the surface (and buried by then) or
    dated in a pit, whose depth that day is closest to it, or None when none is close."""
    k = max((i for i, d in enumerate(sn.dates) if d <= s.t[:10]), default=None)
    best = None
    for p in placed:
        if k is None or not _is_dated(p) or p.named is None or p.named >= k:
            continue
        m = sn.carry(p.m, p.k, k)
        a = _at_mass(sn.days[k], m)
        err = None if a is None else abs(a[0] - s.depth_cm)
        if err is not None and err <= max(SNAP_CM, SNAP_FRAC * s.depth_cm) and (best is None or err < best[0]):
            best = (err, _Placed(s, k, m, p.named))
    return best[1] if best else None


def reported_layers(nowcast: list[dict], sightings: list[Sighting], restarts: list[dict] | None = None) -> dict:
    """The reported layers of one season: placed and grouped sightings with their daily depth in the model.
    ``restarts``: the pits the model restarted from (the main file's ``restarts.pits``). Each layer's ``mass`` lists
    its mass height from each time on (``[time, mm]``, one entry per restart), so the page can find it in any
    profile."""
    sn = _season(nowcast, restarts or [])
    dates, days = sn.dates, sn.days
    placed, unplaced, loose = [], [], []
    for s in sorted(sightings, key=lambda x: x.t):
        if s.where == "buried" and s.depth_cm is not None and s.frac is None:
            loose.append(s)
            continue
        p = _place(s, sn)
        (placed if p is not None else unplaced).append(p if p is not None else s)
    for s, p in [(s, _snap(s, placed, sn)) for s in loose]:
        (placed if p is not None else unplaced).append(p if p is not None else s)
    unplaced.sort(key=lambda x: x.t)
    # one layer per burial date (within GROUP_DAYS); still-unburied surface sightings form one layer at the end
    groups: list[_Layer] = []
    for p in sorted(placed, key=lambda x: (x.named is None, x.named if x.named is not None else x.k, x.s.t)):
        g = groups[-1] if groups else None
        if g and ((p.named is None and g.members[0].named is None)
                  or (p.named is not None and g.members[0].named is not None
                      and p.named - max(x.named for x in g.members) <= GROUP_DAYS)):
            g.members.append(p)
        else:
            groups.append(_Layer([p]))
    layers = []
    for g in groups:
        surf = [x for x in g.members if x.s.where in ("surface", "unknown")]
        ref = surf or g.members
        mid = sorted(ref, key=lambda x: sn.carry(x.m, x.k, len(days) - 1))[len(ref) // 2]
        tagged = sorted(x.named for x in g.members if x.s.dated == dates[x.named or 0])
        if tagged:  # the observers' own date, the most common one
            named = max(tagged, key=lambda i: (tagged.count(i), i))
        else:
            named = max((x.named for x in g.members if x.named is not None), default=None) if surf else \
                min(x.named for x in g.members)
        about = not surf and not tagged
        k0 = min(x.k for x in g.members)
        series = []
        for j in range(k0, len(days)):
            a = _at_mass(days[j], sn.carry(mid.m, mid.k, j))
            if a is None:
                break
            series.append([j, round(a[0], 1), a[1]])
        mass = [[f"{dates[k0]}T00", round(sn.carry(mid.m, mid.k, k0), 1)]] + \
            [[x.t, round(sn.carry(mid.m, mid.k, x.k), 1)] for x in sn.restarts if x.k > k0]
        layers.append({"name": _name(dates[named] if named is not None else None, about),
                       "buried": dates[named] if named is not None else None,
                       "seen_on_surface": bool(surf), "about": about,
                       "first_seen": min(x.s.t for x in g.members)[:10], "mass": mass,
                       "sightings": [x.s.out() for x in sorted(g.members, key=lambda x: x.s.t)], "depth": series})
    return {"version": VERSION, "radius_km": RADIUS_KM, "note": NOTE, "layers": layers,
            "mentions": [s.out() for s in unplaced]}


def season_reports(plot: str, dates: list[str], min_reports: list | None, observed: Path | None) -> list[Sighting]:
    """Every sighting at ``plot`` within the season's dates, from the MIN archive and the observed pits."""
    if not dates:
        return []
    start = pd.Timestamp(dates[0], tz="UTC") - pd.Timedelta(days=1)
    end = pd.Timestamp(dates[-1], tz="UTC") + pd.Timedelta(days=1)
    out = min_sightings(min_reports or [], plot, start, end)
    if observed is not None and Path(observed).is_file():
        from snowagent.baseline.evaluate import pits_at_plot

        recs = (json.loads(line) for line in Path(observed).read_text().splitlines() if line.strip())
        out += pit_sightings(pits_at_plot(recs, plot, start, end))
    return out
