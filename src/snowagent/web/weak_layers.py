"""Weak layer tracker for forecasters (ADR-194): the main model's buried weak layers, named by burial date, followed
day by day through a season, with plain statuses and hints for avalanche problem types.

Research page only, decision support only (ADR-189): nothing here is a danger rating or a probability. Every value
comes from the main model's own published layers (the site's ``*_main.json`` nowcast rows); nothing is invented.

How a layer is followed: snow settles, so a layer's depth changes, but the snow (water equivalent) between it and
the ground does not, apart from melt at the base. So each weak layer is placed by the water equivalent below it
("mass height", mm), and a layer on the next day is the same layer when the two mass intervals overlap. Its burial
date is the last day the snow surface stood at its top (in mass height), which is how bulletins name layers.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.lab.services.column_stability import sk38

LABEL = ("Research and decision support only. Not an avalanche forecast, danger rating or likelihood. "
         "Model layers at one flat study plot; check them in the field.")
VERSION = "weak-layers-3"
PERSISTENT = ("FC", "DH", "SH")
GRAIN_WORDS = {"FC": "facets", "DH": "depth hoar", "SH": "surface hoar", "CR": "crust"}
TRACK_CRUSTS = "separate"  # each crust followed and named on its own (ADR-194 held-out check: names match more often)
DAY_HOUR = 18  # the daily profile (18 UTC, late morning local): every season mode has it
BURIED_MIN_CM = 2.0  # a layer with less snow above is still at the surface
RECENT_DAYS = 7
LOADING_MM = 10.0  # water equivalent added on top in 3 days (about 10 cm of new snow)
DEEP_CM = 100.0  # deeper than this: hard for a skier to reach, large if it goes
STORM_MM = 25.0  # 3-day water equivalent for storm-slab conditions (about 25-30 cm of new snow)
WET_PCT = 0.5  # % water by volume in the top 20 cm
GAP_DAYS = 5  # a layer not found this many days running is gone
BRIDGE_CM = 3.0  # a crust or a row this thin between two weak rows joins them


def sk38_class(grain: str, flags: int) -> str:
    """The skier-index grain class of a site row's grain code."""
    if flags & 1 or grain.startswith(("MFcr", "IF")):
        return "MFcr"
    g = grain[:2]
    if flags & 4 and g == "FC":  # ADR-278: not a weak layer
        return "RG"
    return g if g in ("PP", "DF", "RG", "FC", "DH", "SH", "MF") else "RG"


@dataclass
class Row:
    top_cm: float
    bot_cm: float
    grain: str
    hard: float
    rho: float
    lwc: float
    flags: int
    m_bot: float = 0.0  # mass height (mm w.e. from the ground) of the bottom
    m_top: float = 0.0

    @property
    def dz_cm(self) -> float:
        return self.top_cm - self.bot_cm

    @property
    def kind(self) -> str | None:
        g = self.grain[:2]
        if self.flags & 4:  # ADR-278: rounding facets on the weather-only run's second opinion, not a weak layer
            return None
        return g if g in PERSISTENT else None


def parse_rows(L: list[list]) -> list[Row]:
    """Site nowcast rows (surface first: top cm, bottom cm, grain, hardness index, density, temp, water %, flags)
    with each row's mass heights."""
    rows = [Row(float(r[0]), float(r[1]), str(r[2] or ""), float(r[3]) if r[3] is not None else 1.0,
                float(r[4]) if r[4] is not None else 200.0, float(r[6] or 0.0), int(r[7] or 0)) for r in L]
    m = 0.0
    for r in reversed(rows):  # from the ground up
        r.m_bot = m
        m += r.rho * r.dz_cm / 100.0  # kg m-2 = mm w.e.
        r.m_top = m
    return rows


@dataclass
class Restart:
    """The model's column replaced by a pit's: ``k`` is the first day index after it. ``before`` and ``after`` are
    the mass heights of the same shares of the snow depth in the last profile before and the first one after."""
    k: int
    t: str  # the first profile after the restart (nowcast key)
    before: np.ndarray
    after: np.ndarray


@dataclass
class SeasonMass:
    """A season's daily profiles, and how to carry a mass height from one day's column to another's (ADR-437)."""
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


def mass_at_height(rows: list[Row], h_cm: float) -> float:
    for r in reversed(rows):  # from the ground up
        if r.bot_cm <= h_cm <= r.top_cm:
            f = (h_cm - r.bot_cm) / r.dz_cm if r.dz_cm > 0 else 1.0
            return r.m_bot + f * (r.m_top - r.m_bot)
    return rows[0].m_top if rows and h_cm > rows[0].top_cm else 0.0


def _utc(t: str) -> pd.Timestamp:
    t = str(t)
    return pd.Timestamp(f"{t}:00" if len(t) == 13 else t.rstrip("Z"), tz="UTC")


def season_mass(nowcast: list[dict], restarts: list[dict]) -> SeasonMass:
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
        out.append(Restart(k, nowcast[j]["t"], np.array([mass_at_height(a, z * a[0].top_cm) for z in share]),
                           np.array([mass_at_height(b, z * b[0].top_cm) for z in share])))
    return SeasonMass(dates, days, [r[0].m_top if r else 0.0 for r in days], out)


def weak_units(rows: list[Row], crusts: bool | str = False) -> list[list[int]]:
    """Weak layers (row indexes, surface first): runs of persistent rows, joined across a crust or a row thinner
    than ``BRIDGE_CM`` between them, as bulletins speak of one "crust/facet complex". ``crusts``: "separate" adds
    each crust row as a layer of its own; True joins crusts into the runs."""
    units: list[list[int]] = []
    cur: list[int] = []
    gap: list[int] = []
    for i, r in enumerate(rows):
        if r.kind is not None or (crusts is True and r.flags & 1):
            cur += gap + [i] if cur else [i]
            gap = []
        elif cur and (r.flags & 1 or r.dz_cm <= BRIDGE_CM) and sum(rows[j].dz_cm for j in gap) + r.dz_cm <= 2 * BRIDGE_CM:
            gap.append(i)
        else:
            if cur:
                units.append(cur)
            cur, gap = [], []
    if cur:
        units.append(cur)
    if crusts == "separate":
        units += [[i] for i, r in enumerate(rows) if r.flags & 1]
        units.sort(key=lambda u: u[0])
    return units


def unit_kind(rows: list[Row], u: list[int]) -> str:
    """The persistent grain kind with the most thickness in a weak layer."""
    th: dict[str, float] = {}
    for i in u:
        if rows[i].kind:
            th[rows[i].kind] = th.get(rows[i].kind, 0.0) + rows[i].dz_cm
    return max(th, key=th.get) if th else "CR"


def column_sk38(rows: list[Row]) -> list[float]:
    """Skier index at the top of each row (surface first), from the rows' density and grain."""
    if not rows:
        return []
    dz = np.array([r.dz_cm / 100.0 for r in rows])
    rho = np.array([r.rho for r in rows])
    return sk38(dz, rho, [sk38_class(r.grain, r.flags) for r in rows])


@dataclass
class Track:
    id: int
    kind: str
    first_day: int
    m_bot: float
    m_top: float
    basal: bool
    buried_day: int | None = None
    last_day: int = 0
    days: dict[int, dict] = field(default_factory=dict)
    missing: int = 0
    kinds: dict[str, int] = field(default_factory=dict)
    gone_day: int | None = None


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def track_season(nowcast: list[dict], crusts: bool | str = TRACK_CRUSTS, restarts: list[dict] | None = None) -> dict:
    """Follow the weak layers through one season's daily profiles. Returns days (one summary per day) and tracks.
    ``restarts``: the pits the model restarted from (the main file's ``restarts.pits``); without them a restart is
    read as a change of the snow itself."""
    daily = [p for p in nowcast if p["t"].endswith(f"T{DAY_HOUR:02d}")]
    sm = season_mass(nowcast, restarts or [])
    dates = sm.dates
    tracks: list[Track] = []
    out_days: list[dict] = []
    for d, prof in enumerate(daily):
        rows, total = sm.days[d], sm.surface[d]
        if any(r.k == d for r in sm.restarts):  # the column was replaced: find each layer again by its share of the depth
            for t in tracks:
                t.m_bot, t.m_top = sm.carry(t.m_bot, d - 1, d), sm.carry(t.m_top, d - 1, d)
        sk = column_sk38(rows)
        hs = float(prof.get("hs") or 0.0)
        seen: set[int] = set()
        units = weak_units(rows, crusts)
        for u in units:
            top, bot = rows[u[0]], rows[u[-1]]
            kind = unit_kind(rows, u)
            m0, m1 = bot.m_bot, top.m_top
            live = [t for t in tracks if t.gone_day is None and t.id not in seen
                    and (crusts != "separate" or (t.kind == "CR") == (kind == "CR"))]
            best = max(live, key=lambda t: _overlap(m0, m1, t.m_bot, t.m_top), default=None)
            if best is None or _overlap(m0, m1, best.m_bot, best.m_top) <= 0.0:
                best = Track(len(tracks), kind, d, m0, m1, basal=bot.bot_cm <= 0.5)
                tracks.append(best)
            seen.add(best.id)
            best.m_bot, best.m_top, best.last_day, best.missing = m0, m1, d, 0
            best.kinds[kind] = best.kinds.get(kind, 0) + 1
            depth = hs - top.top_cm
            if best.buried_day is None and depth >= BURIED_MIN_CM:
                best.buried_day = d
            above = rows[: u[0]]
            slab_dz = sum(r.dz_cm for r in above)
            slab_h = sum(r.hard * r.dz_cm for r in above) / slab_dz if slab_dz > 0 else None
            pers = [i for i in u if rows[i].kind]
            hard = min(rows[i].hard for i in (pers or u))
            crust_rows = [i for i in u if rows[i].flags & 1]
            inner_crust = any(rows[i].flags & 1 for i in u)
            nb = [rows[i].hard for i in (u[0] - 1, u[-1] + 1) if 0 <= i < len(rows)]
            jump = max((abs(h - hard) for h in nb), default=0.0)
            four = sum([bool(pers), hard <= 1.3 + 1e-9, jump >= 1.7, 18.0 <= depth <= 94.0])
            on_crust = inner_crust or (u[-1] + 1 < len(rows) and bool(rows[u[-1] + 1].flags & 1))
            under_crust = u[0] > 0 and bool(rows[u[0] - 1].flags & 1)
            best.days[d] = {"depth": round(depth, 1), "dz": round(top.top_cm - bot.bot_cm, 1),
                            "grain": kind, "complex": inner_crust, "hard": round(hard, 2), "slab_cm": round(slab_dz, 1),
                            "slab_hard": None if slab_h is None else round(slab_h, 2),
                            "above_mm": round(total - m1, 1), "signs": four, "weak": bool(pers),
                            "crust_above_mm": round(total - rows[crust_rows[0]].m_top, 1) if crust_rows else None,
                            "sk38": round(float(min(sk[i] for i in u)), 2) if sk else None,
                            "crust": "on" if on_crust else ("under" if under_crust else None)}
        for t in tracks:
            if t.gone_day is None and t.id not in seen:
                t.missing += 1
                if t.missing >= GAP_DAYS:
                    t.gone_day = d
        out_days.append(_day_summary(d, dates[d], hs, rows, total, sm, tracks))
    named = [_track_out(t, dates, sm) for t in tracks if t.buried_day is not None or t.basal]
    keep = {t["id"] for t in named}
    for day in out_days:
        day["layers"] = [x for x in day["layers"] if x["id"] in keep]
    for day in out_days:
        day["hints"] = _hints(day, {t["id"]: t for t in named})
    return {"version": VERSION, "label": LABEL, "dates": dates, "days": out_days, "tracks": named}


def _burial_date(t: Track, dates: list[str], sm: SeasonMass) -> str:
    """The last day the snow surface stood at (or below) the layer's top: the date bulletins name it by."""
    if t.basal:
        return dates[t.first_day]
    end = t.buried_day if t.buried_day is not None else t.first_day
    v = t.days[end]
    m_top = sm.surface[end] - (v["crust_above_mm"] if v.get("crust_above_mm") is not None else v["above_mm"])
    k = sm.last_surface(m_top, end)
    k = t.first_day if k is None else k
    return dates[k]


def _name(kind: str, buried: str, basal: bool, crust: str | None) -> str:
    import datetime as dt

    word = GRAIN_WORDS[kind]
    if basal:
        return f"basal {word}"
    day = dt.date.fromisoformat(buried)
    when = f"{day:%b} {day.day}"
    if kind == "CR":
        return f"{when} crust"
    if crust == "complex":
        return f"{when} crust/{'facet' if kind == 'FC' else word} complex"
    return f"{when} {word}" + (" on a crust" if crust == "on" else (" under a crust" if crust == "under" else ""))


def _track_out(t: Track, dates: list[str], sm: SeasonMass) -> dict:
    buried = _burial_date(t, dates, sm)
    crusts = [v["crust"] for v in t.days.values() if v["crust"]]
    crust = max(set(crusts), key=crusts.count) if crusts else None
    complex_ = sum(v["complex"] for v in t.days.values()) * 2 > len(t.days)
    weak = sum(v["weak"] for v in t.days.values()) * 2 > len(t.days)
    pk = {k: n for k, n in t.kinds.items() if k != "CR"}
    t.kind = max(pk, key=pk.get) if weak and pk else ("CR" if "CR" in t.kinds else t.kind)
    t.name = _name(t.kind, buried, t.basal, "complex" if complex_ else crust)  # type: ignore[attr-defined]
    return {"id": t.id, "name": t.name, "kind": t.kind, "basal": t.basal, "buried": buried, "weak": weak,  # type: ignore[attr-defined]
            "first": dates[t.first_day], "last": dates[t.last_day],
            "gone": None if t.gone_day is None else dates[t.gone_day],
            "depth": [[d, v["depth"], v["dz"]] for d, v in sorted(t.days.items())]}


def _status(v: dict, age_days: int | None, load3: float | None) -> str:
    if v["depth"] < BURIED_MIN_CM:
        return "at surface"
    if load3 is not None and load3 >= LOADING_MM:
        return "loading"
    if v["depth"] >= DEEP_CM:
        return "deep"
    if age_days is not None and age_days <= RECENT_DAYS:
        return "recently buried"
    return "dormant"


def _day_summary(d: int, date: str, hs: float, rows: list[Row], total: float, sm: SeasonMass,
                 tracks: list[Track]) -> dict:
    # new snow in 3 days: the snow above the surface of 3 days ago, found again in today's column after a restart
    swe3 = total - sm.carry(sm.surface[d - 3], d - 3, d) if d >= 3 else None
    restarted = any(d - 3 < r.k <= d for r in sm.restarts)
    top20 = [r for r in rows if r.top_cm >= hs - 20.0]
    wet = max((r.lwc for r in top20), default=0.0)
    layers = []
    for t in tracks:
        v = t.days.get(d)
        if v is None:
            continue
        prev = t.days.get(d - 3)
        # a restart redraws the slab too, so the load since then is the new snow, not the change in the slab's water
        load3 = None if not prev else swe3 if restarted else v["above_mm"] - prev["above_mm"]
        age = d - t.buried_day if t.buried_day is not None else None
        layers.append({"id": t.id, **v, "load3_mm": None if load3 is None else round(load3, 1),
                       "ddepth3": None if prev is None else round(v["depth"] - prev["depth"], 1),
                       "status": _status(v, age, load3)})
    layers.sort(key=lambda x: x["depth"])
    surface = rows[0].grain if rows else None
    return {"t": date, "hs": round(hs, 1), "swe": round(total, 1),
            "swe3_mm": None if swe3 is None else round(swe3, 1), "wet_top": round(wet, 1),
            "surface": surface, "layers": layers}


def _hints(day: dict, tracks: dict[int, dict]) -> list[dict]:
    """Conditions for storm slab and wet avalanche problems, each with its reason (field-guide thresholds that
    matched the bulletins on past winters, ADR-194)."""
    out = []
    if day["swe3_mm"] is not None and day["swe3_mm"] >= STORM_MM:
        out.append({"type": "storm slab", "why": f"{day['swe3_mm']:.0f} mm water equivalent of new snow in 3 days"})
    # persistent and deep persistent slab hints were dropped: no rule tried showed skill on held-out winters (ADR-194)
    if day["wet_top"] >= WET_PCT:
        out.append({"type": "wet", "why": f"{day['wet_top']:.1f}% water in the top 20 cm"})
    return out


def season_tracker(main_file: dict) -> dict:
    """The tracker for one site ``*_main.json`` file, with the run's traceability."""
    m = main_file["main"]
    out = track_season(m["nowcast"], restarts=(m.get("restarts") or {}).get("pits", []))
    out.update({"site": main_file["site"], "season": main_file["season"], "model": m.get("name"),
                "run_id": m.get("run_id"), "forcing_hash": m.get("forcing_hash"),
                "engine": (m.get("engine") or {}).get("version"), "generated_utc": main_file.get("generated_utc"),
                "restarts": (m.get("restarts") or {}).get("pits", [])})
    return out


def summary_text(tr: dict, d: int = -1, site_name: str | None = None) -> str:
    """Today in one paragraph, written from the tracker (no AI)."""
    day = tr["days"][d]
    names = {t["id"]: t["name"] for t in tr["tracks"]}
    buried = [x for x in day["layers"] if x["depth"] >= BURIED_MIN_CM]
    parts = [f"{site_name or tr['site']}, {day['t']}: {day['hs']:.0f} cm of snow."]
    if not buried:
        parts.append("No buried weak layer tracked.")
    else:
        ranked = sorted(buried, key=lambda x: (-x["signs"], x["depth"]))[:3]
        bits = []
        for x in sorted(ranked, key=lambda x: x["depth"]):
            s = f"{names[x['id']]} ({x['depth']:.0f} cm down, {x['status']}"
            if x["load3_mm"] and x["load3_mm"] >= 1:
                s += f", {x['load3_mm']:.0f} mm new load in 3 days"
            bits.append(s + ")")
        parts.append(f"Buried layers to watch: {'; '.join(bits)}.")
    surf = [x for x in day["layers"] if x["depth"] < BURIED_MIN_CM]
    if surf:
        g = surf[0]["grain"]
        parts.append(f"At the surface: {GRAIN_WORDS[g]}, " + ("a bed surface once buried." if g == "CR" else "a weak layer once buried."))
    if day["swe3_mm"] is not None:
        parts.append(f"New snow in 3 days: {day['swe3_mm']:.0f} mm water equivalent.")
    return " ".join(parts)


MIN_ARCHIVE = Path("archive/min")
OBSERVED = Path("data/interim/obs/observed_profiles.jsonl")


def _min_reports(min_dir: Path | None) -> list | None:
    if min_dir is None or not Path(min_dir).is_dir():
        return None
    from snowagent.ingest.min import load_reports
    from snowagent.web.build import unique_reports

    return unique_reports(load_reports(Path(min_dir)))


def build_files(data: Path, out: Path, seasons: list[str] | None = None, min_dir: Path | None = MIN_ARCHIVE,
                observed: Path | None = OBSERVED) -> dict:
    """One tracker file per plot and season from ``<data>/sites.json`` and its ``*_main.json`` files, plus
    ``index.json``. Run by scripts/build_weak_layers.py and by the daily update (ADR-232), so the page follows the
    main model's live season. Each file also carries ``reported``: surface hoar people reported near the plot (MIN
    reports in ``min_dir``, the plot's pits in ``observed``), placed in the model's snowpack (ADR-276); absent when
    neither input is there. Returns the index, with ``built`` (one line per file or missing input)."""
    from snowagent.web.reported_hoar import reported_layers, season_reports

    index: dict = {"label": None, "sites": {}, "files": {}, "live": None}
    if not (data / "sites.json").is_file():  # nothing built yet: the page keeps the files it has
        return index | {"built": [f"missing {data / 'sites.json'}"]}
    sites = json.loads((data / "sites.json").read_text())
    reports = _min_reports(min_dir)
    observed = observed if observed is not None and Path(observed).is_file() else None
    out.mkdir(parents=True, exist_ok=True)
    built: list[str] = []
    for site in sites["sites"]:
        for s in site["seasons"]:
            f = s.get("main")
            if not f or (seasons and s["season"] not in seasons):
                continue
            src = data / Path(f).relative_to("data") if f.startswith("data/") else data / f
            if not src.is_file():
                built.append(f"missing {src}")
                continue
            main_file = json.loads(src.read_text())
            tr = season_tracker(main_file)
            if reports is not None or observed is not None:  # ADR-276
                found = season_reports(site["id"], tr["dates"], reports, observed)
                tr["reported"] = reported_layers(main_file["main"]["nowcast"], found, tr["restarts"])
            name = f"{site['id']}_{s['season']}.json"
            (out / name).write_text(json.dumps(tr, separators=(",", ":")))
            index["sites"][site["id"]] = site["name"]
            index["files"].setdefault(site["id"], {})[s["season"]] = name
            index["label"] = tr["label"]
            if s.get("mode") == "live":
                index["live"] = s["season"]
            rep = f", {len(tr['reported']['layers'])} reported hoar layers" if "reported" in tr else ""
            built.append(f"{name}: {len(tr['days'])} days, {len(tr['tracks'])} layers{rep}")
    (out / "index.json").write_text(json.dumps(index, indent=1))
    return index | {"built": built}
