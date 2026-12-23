"""Regional snowpack map data for the research page (ADR-197): Carver at representative spots across Banff, Yoho
and Kootenay, turned into small files for web/region.html.

Inputs are the region work's outputs, read only (the model and its runs belong to scripts/region_terrain):
- ``region_columns.json``: the spots, each with its 30 m terrain unit (slope, aspect, sky view, land cover);
- one archive of column-winter JSONs per model variant (``region_columns*.tgz``, made by
  ``region_columns.py pack``): daily snow depth, profile snapshots as ``[thickness cm, grain]`` bottom to top,
  and a few season numbers;
- optionally the 90 m terrain layers (``build_region_terrain.py``) for forest share, sun hours and wind shelter
  at each spot, and the 90 m elevation for the map's hillshade picture.

Outputs (``out``): ``index.json`` (spots, terrain, season numbers for the overview, traceability), ``map.jpg``, and
gzipped spot files ``spots/<variant>/<zone>_<height band>.json.gz``, each holding the ~32 spots of one zone and
height band with every winter's daily depth and merged profile snapshots (gzip keeps the repository small; the page
unpacks them in the browser).
Any number of profile snapshots per winter is kept, so a run that saves weekly profiles shows up without a page
change. Nothing here is checked against pits yet: the label says so.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import tarfile
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

LABEL = ("Checked once on three held-back winters (snow depth, facets, melt-out; not instability; the 7 Dec snowfall "
         "changes for wetter spots and valley floors, and the 22 Dec change to faceting on open slopes, were tested on "
         "training winters only). Research preview of "
         "the main snowpack model run at sample spots across Banff, Yoho and Kootenay from reanalysis weather. "
         "Decision support only, not an avalanche forecast.")
FORMAT = "region-map-1"
PS_LABEL = ("Persistent-slab signal, treeline and alpine only. EXPERIMENTAL: follows the archived bulletins' persistent-slab "
            "days better than the instability number (0.64 vs 0.52 held out by winter) but not checked against field "
            "pits (0.52 on 83 high pits). 0-100 = rank among past winters' high-terrain profiles.")
VARIANT_NAMES = {
    "combined_v5": ("Open slopes facet like forest spots (the slower faceting on open slopes is gone, ADR-402), "
                    "with the wetter-spot and valley-floor snowfall and the melt fix"),
    "combined_v4": ("Wetter-spot snowfall with less on valley floors (below 1,800 m near a station), plus the melt "
                    "fix"),
    "combined_v3": ("Wetter-spot snowfall: the station's snowfall raised where the 10 km Canadian reanalysis is wetter "
                    "than at the station (up to 1.5x), plus the melt fix"),
    "combined_v2": "Combined with the melt fix: surface brightens only after 5 mm of new snow (water equivalent)",
    "combined": "Combined: station snowfall rising with height, slower faceting on open slopes",
    "base": "Snowfall from the nearest station",
    "height_station": "Snowfall from height plus nearby stations",
    "facet_open": "Slower faceting on all slopes",
}
DEFAULT_ORDER = ("combined_v5", "combined_v4", "combined_v3", "combined_v2", "combined", "base")  # the region work's preferred setting first (combined_v4 from 2026-12-07, ADR-210), then older ones
ZONE_NAMES = {"east": "Front Ranges (east)", "middle": "Divide (middle)", "west": "Western ranges (west)",
              "north": "North end (Saskatchewan Crossing to Parker Ridge)"}
ASPECTS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
FACETS = ("FC", "DH", "FCxr")
STATIONS = {  # snow-depth stations whose boost sets a spot's snowfall (scripts/region_terrain/station_depth_test.py)
    "bow_summit": ("Bow Summit", 51.70946, -116.47950),
    "simpson_lower": ("Simpson Lower", 50.98516, -115.98430),
    "sunshine_village_ab_env": ("Sunshine Village", 51.078358, -115.782455),
    "bosworth_lower": ("Bosworth Lower", 51.457, -116.358),
    "stanley_lower": ("Stanley Lower", 51.185, -116.089),
}
PLACES = {  # reference labels for the map (town centres and the four study plots)
    "Banff": (51.1784, -115.5708), "Canmore": (51.0892, -115.3593), "Lake Louise": (51.4254, -116.1773),
    "Field": (51.3955, -116.4910), "Golden": (51.2985, -116.9631), "Radium": (50.6200, -116.0730),
    "Saskatchewan Crossing": (51.9679, -116.7262),
}
PLOTS = {"Goat's Eye plot": (51.08953, -115.75462), "Bow Summit plot": (51.70946, -116.4795),
         "Simpson plot": (50.98516, -115.9843), "Parker Ridge plot": (52.19587, -117.10408)}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def merge_layers(layers: list) -> list[list]:
    """Adjacent layers of the same grain as one, thickness summed (cm, 1 decimal), bottom to top. A layer may carry
    a third value, its instability (punstable, 0-1, ADR-203): a merged layer keeps the largest."""
    out: list[list] = []
    for layer in layers:
        thick, grain = layer[0], layer[1]
        pu = _pu(layer[2]) if len(layer) > 2 else None
        if round(float(thick), 1) <= 0:
            continue
        if out and out[-1][1] == grain:
            out[-1][0] = round(out[-1][0] + float(thick), 1)
            if len(out[-1]) > 2 and pu is not None:
                out[-1][2] = pu if out[-1][2] is None else max(out[-1][2], pu)
        else:
            out.append([round(float(thick), 1), grain] + ([pu] if len(layer) > 2 else []))
    return out


def _pu(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else round(f, 2)


def profile_pmax(layers: list, skip_top_cm: float = 2.0) -> list | None:
    """[largest instability below the top ``skip_top_cm``, depth cm of that layer's top] of a bottom-to-top
    profile whose layers carry instability; None without instability values."""
    if not layers or len(layers[0]) < 3:
        return None
    total = sum(float(x[0]) for x in layers)
    best, depth, top = None, None, total
    for thick, _g, pu in reversed(layers):
        d_top = total - top
        top -= float(thick)
        if d_top < skip_top_cm or pu is None:
            continue
        if best is None or pu > best:
            best, depth = pu, round(d_top)
    return None if best is None else [best, depth]


def daily_series(hs: dict[str, float]) -> tuple[str | None, list[int | None]]:
    """``{date: cm}`` as (first date, whole cm per day with None for a missing day)."""
    if not hs:
        return None, []
    days = sorted(hs)
    d0 = date.fromisoformat(days[0])
    n = (date.fromisoformat(days[-1]) - d0).days + 1
    vals: list[int | None] = [None] * n
    for d, v in hs.items():
        vals[(date.fromisoformat(d) - d0).days] = None if v is None else int(round(v))
    return days[0], vals


def season_numbers(rec: dict) -> dict[str, Any]:
    """The overview's numbers for one spot and winter."""
    hs = rec.get("hs_cm_daily") or {}
    y1 = int(rec["winter"][:4]) + 1
    mar15 = hs.get(f"{y1}-03-15")
    fac = rec.get("mar1_facet_cm")
    mar1 = rec.get("mar1_hs_cm")
    ends = rec.get("ends") or ""
    melt = rec.get("melt_out") if ends >= f"{y1}-06-01" else None  # pre-2015 winters stop in March or April
    return {
        "peak": _r(rec.get("peak_cm")),
        "mar15": _r(mar15),
        "crusts": rec.get("mar1_crusts"),
        "facet": round(100 * fac / mar1) if fac is not None and mar1 else None,
        "melt": (date.fromisoformat(melt) - date(y1, 1, 1)).days + 1 if melt else None,
    }


def _r(v: Any) -> int | None:
    return None if v is None else int(round(float(v)))


def spot_file(recs: list[dict]) -> dict[str, Any]:
    """One spot and variant: every winter's daily depth and merged profile snapshots."""
    winters = {}
    for rec in sorted(recs, key=lambda r: r["winter"]):
        start, hs = daily_series(rec.get("hs_cm_daily") or {})
        snaps = {d: merge_layers(v) for d, v in (rec.get("profiles") or {}).items()}
        y1 = int(rec["winter"][:4]) + 1
        if rec.get("mar1_layers"):
            snaps.setdefault(f"{y1}-03-01", merge_layers(rec["mar1_layers"]))
        pmax = {d: v for d, v in ((d, profile_pmax(v)) for d, v in sorted(snaps.items())) if v is not None}
        for d, v in (rec.get("pmax") or {}).items():  # the run's own value, over the whole column
            if isinstance(v, list | tuple) and v and _pu(v[0]) is not None:
                pmax[d] = [_pu(v[0]), _r(v[1]) if len(v) > 1 else None]
        winters[rec["winter"]] = {"start": start, "hs": hs, "ends": rec.get("ends"),
                                  "profiles": dict(sorted(snaps.items())), **season_numbers(rec)}
        if pmax:
            winters[rec["winter"]]["pmax"] = dict(sorted(pmax.items()))
    last = recs[-1]  # archives laid over each other: the last one given is the setting's newest run
    return {"format": FORMAT, "id": last["id"], "variant": last.get("variant", "base"),
            "boost": last.get("boost"), "winters": winters}


def chunk_name(spot: dict) -> str:
    """The spot file a spot lives in: zone and height band, e.g. ``east_1600-1900``; named spots by kind and park,
    e.g. ``named_hwy_yoho``."""
    if spot.get("named"):
        return f"named_{spot['named']['kind']}_{spot['named']['park'].lower()}"
    return f"{spot['zone']}_{spot['z_band']}"


def read_archive(path: Path) -> dict[str, list[dict]]:
    """Column-winter records of one archive, by spot id."""
    by_spot: dict[str, list[dict]] = defaultdict(list)
    with tarfile.open(path, "r:gz") as tf:
        for m in tf.getmembers():
            if not (m.isfile() and m.name.endswith(".json")):
                continue
            f = tf.extractfile(m)
            if f is None:
                continue
            rec = json.loads(f.read())
            by_spot[rec["id"]].append(rec)
    return by_spot


def wind_word(sx: float | None) -> str | None:
    """Plain words for the mean upwind shelter angle (Winstral Sx over 300 m, westerly winds), degrees."""
    if sx is None or math.isnan(sx):
        return None
    if sx >= 4:
        return "sheltered"
    if sx <= -4:
        return "exposed"
    return "partly exposed"


def cover_word(t: dict) -> str | None:
    """Plain words for the ground cover around a spot from the 90 m cover shares (0-1)."""
    f, b, i = t.get("forest"), t.get("bare"), t.get("ice")
    if f is None:
        return None
    if f >= 0.5:
        return "forest"
    if f >= 0.2:
        return "open forest"
    if (i or 0) >= 0.3:
        return "glacier or snowfield"
    if (b or 0) >= 0.5:
        return "rock and alpine"
    return "open"


class Rasters:
    """Values of the 90 m terrain layers at points (UTM 11N), when the layers are at hand."""

    LAYERS = {"forest": "frac_forest_90m.tif", "bare": "frac_bare_90m.tif", "ice": "frac_snowice_90m.tif",
              "sun_dec": "sun_hours_dec21_90m.tif", "sun_feb": "sun_hours_feb01_90m.tif",
              "sun_mar": "sun_hours_mar21_90m.tif", "sun_ratio_dec": "sun_ratio_dec21_90m.tif",
              "tpi": "tpi_500m_90m.tif", "sx_w": "sx_300m_W_90m.tif", "sx_sw": "sx_300m_SW_90m.tif",
              "sx_nw": "sx_300m_NW_90m.tif"}

    def __init__(self, folder: Path | None):
        self.folder = folder if folder and (folder / "elev_90m.tif").is_file() else None
        self._open: dict[str, Any] = {}
        if self.folder:
            from pyproj import Transformer

            self.to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32611", always_xy=True)

    def at(self, lat: float, lon: float) -> dict[str, float | None]:
        if not self.folder:
            return {}
        import rasterio

        x, y = self.to_utm.transform(lon, lat)
        out: dict[str, float | None] = {}
        for k, name in self.LAYERS.items():
            p = self.folder / name
            if not p.is_file():
                continue
            if k not in self._open:
                self._open[k] = rasterio.open(p)
            src = self._open[k]
            v = float(next(src.sample([(x, y)]))[0])
            out[k] = None if (src.nodata is not None and v == src.nodata) or math.isnan(v) else v
        return out


def map_picture(folder: Path, dest: Path, width: int = 1400) -> dict[str, Any] | None:
    """Shaded relief of the 90 m elevation, tinted by height, as a JPEG; its UTM bounds."""
    p = folder / "elev_90m.tif" if folder else None
    if not p or not p.is_file():
        return None
    import numpy as np
    import rasterio
    from PIL import Image

    with rasterio.open(p) as s:
        z = s.read(1).astype(float)
        b = s.bounds
        if s.nodata is not None:
            z[z == s.nodata] = np.nan
    step = max(1, z.shape[1] // width)
    z = z[::step, ::step]
    z = np.where(np.isnan(z), np.nanmin(z), z)
    cell = 90.0 * step
    gy, gx = np.gradient(z, cell)
    slope = np.arctan(np.hypot(gx, gy))
    aspect = np.arctan2(-gx, gy)
    az, alt = math.radians(315), math.radians(40)
    shade = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    shade = np.clip(shade, 0, 1)
    stops = [(900, (176, 196, 160)), (1500, (196, 208, 170)), (1900, (214, 214, 186)), (2200, (226, 220, 204)),
             (2500, (236, 232, 226)), (2900, (248, 248, 248)), (3600, (255, 255, 255))]
    rgb = np.zeros(z.shape + (3,))
    for c in range(3):
        rgb[..., c] = np.interp(z, [s_[0] for s_ in stops], [s_[1][c] for s_ in stops])
    rgb = rgb * (0.45 + 0.6 * shade[..., None])
    img = Image.fromarray(np.clip(rgb, 0, 255).astype("uint8"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, quality=78, optimize=True, progressive=True)
    return {"file": dest.name, "crs": "EPSG:32611", "bounds": [b.left, b.bottom, b.right, b.top],
            "px": [img.width, img.height]}


def build(columns: Path | list[Path], archives: dict[str, Path | list[Path]], out: Path, terrain: Path | None = None,
          model_config: Path | None = None, source: str | None = None, named: Path | None = None,
          roads: Path | None = None, model: dict | None = None) -> dict[str, Any]:
    """Write index.json and the spot files; return the index. ``named``: the named spots (highway start zones and
    touring slopes, scripts/region_named_spots.py) in the same format, shown as their own map layer; their runs
    come in further archives of the same setting. ``roads``: highway lines (GeoJSON) drawn on the map. ``model``: the
    model named in ``model_config`` (name, genome hash, code version; scripts/build_region_map.py reads it, as this
    module stays outside snowagent.ops), recorded for traceability. ``columns``: one columns file or several
    (the main draw and the north end's, scripts/region_terrain/region_columns_north.json, ADR-289)."""
    col_files = [columns] if isinstance(columns, Path) else list(columns)
    cols = [c for f in col_files for c in json.loads(f.read_text())]
    named_cols = json.loads(named.read_text()) if named and named.is_file() else []
    cols = cols + named_cols
    out.mkdir(parents=True, exist_ok=True)
    rasters = Rasters(terrain)
    pic = map_picture(terrain, out / "map.jpg") if terrain else None
    to_xy = None
    if pic:
        from pyproj import Transformer

        to_xy = Transformer.from_crs("EPSG:4326", "EPSG:32611", always_xy=True)

    def xy(lat: float, lon: float) -> list[float] | None:
        if not to_xy or not pic:
            return None
        x, y = to_xy.transform(lon, lat)
        x0, y0, x1, y1 = pic["bounds"]
        return [round((x - x0) / (x1 - x0), 5), round((y1 - y) / (y1 - y0), 5)]

    spots = []
    for c in cols:
        u = c.get("unit") or {}
        t = rasters.at(c["lat"], c["lon"])
        sx = [t[k] for k in ("sx_w", "sx_sw", "sx_nw") if t.get(k) is not None]
        sx_mean = sum(sx) / len(sx) if sx else None
        spots.append({
            "id": c["id"], "zone": c["band"], "z_band": c["z_band"], "steep": c["steep"], "aspect": c["aspect"],
            "lat": round(c["lat"], 5), "lon": round(c["lon"], 5), "xy": xy(c["lat"], c["lon"]),
            "elev": round(c["elev_m"]), "era5_elev": _round(c.get("era5_elev_m"), 0),
            "slope": _round(u.get("slope_deg"), 1), "aspect_deg": _round(u.get("aspect_deg"), 0),
            "sky": _round(u.get("sky_view_factor"), 2), "cover": cover_word(t) or u.get("land_cover"),
            "forest": _pct(t.get("forest")), "bare": _pct(t.get("bare")), "ice": _pct(t.get("ice")),
            "sun_dec": _round(t.get("sun_dec"), 1), "sun_feb": _round(t.get("sun_feb"), 1),
            "sun_mar": _round(t.get("sun_mar"), 1), "sun_ratio_dec": _round(t.get("sun_ratio_dec"), 2),
            "tpi": _round(t.get("tpi"), 0), "wind_sx": _round(sx_mean, 1), "wind": wind_word(sx_mean),
            "station": c.get("station"), "station_km": c.get("station_km"), "season": {},
        })
        if c.get("name"):
            spots[-1]["named"] = {k: c.get(k) for k in ("name", "kind", "park", "role", "note")}
        spots[-1]["file"] = chunk_name(spots[-1])
        spots[-1]["alpine"] = c["z_band"] in ("2500-2800", "2800-3600") or spots[-1]["cover"] in ("rock and alpine",
                                                                                "glacier or snowfield")
    by_id = {s["id"]: s for s in spots}
    winters: set[str] = set()
    variants = {}
    for variant, paths in archives.items():
        paths = [paths] if isinstance(paths, Path) else list(paths)
        recs: dict[str, list[dict]] = defaultdict(list)
        for path in paths:
            for sid, rs in read_archive(path).items():
                recs[sid] += rs
        vdir = out / "spots" / variant
        vdir.mkdir(parents=True, exist_ok=True)
        for old in vdir.glob("*.json*"):
            old.unlink()
        n = 0
        chunks: dict[str, dict] = defaultdict(dict)
        for sid, rs in recs.items():
            if sid not in by_id:
                continue
            f = spot_file(rs) | {"variant": variant}  # the setting it is filed under (overlaid archives carry older labels)
            chunks[chunk_name(by_id[sid])][sid] = f
            by_id[sid]["season"][variant] = {w: [v[k] for k in ("peak", "mar15", "crusts", "facet", "melt")]
                                             for w, v in f["winters"].items()}
            by_id[sid].setdefault("boost", {})[variant] = f["boost"]
            winters |= set(f["winters"])
            n += len(f["winters"])  # one per spot and winter, also when archives overlay each other
        for name, spots_ in chunks.items():
            blob = json.dumps({"format": FORMAT, "variant": variant, "spots": spots_}, separators=(",", ":"))
            (vdir / f"{name}.json.gz").write_bytes(gzip.compress(blob.encode(), compresslevel=9, mtime=0))
        variants[variant] = {"name": VARIANT_NAMES.get(variant, variant), "runs": n,
                             "archive": ", ".join(p_.name for p_ in paths),
                             "sha256": ", ".join(sha256(p_)[:16] for p_ in paths)}
    instab = {}
    for old in out.glob("instability_*.json.gz"):
        old.unlink()
    for variant in variants:
        f = instability_file(out, variant, by_id)
        if f:
            instab[variant] = f
    pslab = {}
    for old in out.glob("ps_signal_*.json.gz"):
        old.unlink()
    for variant in instab:  # the settings whose runs carry instability (the signal's constants are combined_v2's)
        f = ps_signal_file(out, variant, by_id)
        if f:
            pslab[variant] = f
    default = next((v for v in DEFAULT_ORDER if v in variants), next(iter(variants), None))
    if default:
        variants = {default: variants[default], **{k: v for k, v in variants.items() if k != default}}
    index = {
        "format": FORMAT, "default_variant": default, "label": LABEL, "built_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        **provenance(col_files, model_config, named if named_cols else None, variants, model),
        "source": source, "model_config_sha256": sha256(model_config) if model_config and model_config.is_file()
        else None, "columns_sha256": ", ".join(sha256(f) for f in col_files),
        "season_keys": ["peak", "mar15", "crusts", "facet", "melt"], "variants": variants,
        "winters": sorted(winters), "zones": ZONE_NAMES, "aspects": ASPECTS,
        "z_bands": sorted({s["z_band"] for s in spots if not s.get("named")}), "map": pic,
        "zones_in": {v: sorted({s["zone"] for s in by_id.values() if not s.get("named") and v in s["season"]})
                     for v in variants},
        "named_sha256": sha256(named) if named_cols else None, "instability": instab, "ps_signal": pslab,
        "ps_signal_label": PS_LABEL,
        "likely_unstable": 0.77, "roads": road_lines(roads, xy),
        "stations": [{"id": k, "name": n, "xy": xy(la, lo), "lat": la, "lon": lo} for k, (n, la, lo) in STATIONS.items()],
        "places": [{"name": n, "xy": xy(la, lo), "plot": False} for n, (la, lo) in PLACES.items()]
        + [{"name": n, "xy": xy(la, lo), "plot": True} for n, (la, lo) in PLOTS.items()],
        "spots": spots,
    }
    (out / "index.json").write_text(json.dumps(index, separators=(",", ":")))
    return index


def provenance(columns: Path | list[Path], model_config: Path | None, named: Path | None, variants: dict,
               model: dict | None) -> dict[str, Any]:
    """Traceability (CLAUDE.md principle 2, ADR-232): a run id from the inputs' hashes and the model the build was
    given. The map's runs carry no SNOWPACK version: they are the lab's column model; ``engine`` says so."""
    h = hashlib.sha256()
    files = [columns] if isinstance(columns, Path) else list(columns)
    for part in [*[sha256(f) for f in files], sha256(model_config) if model_config and model_config.is_file() else "",
                 sha256(named) if named else "", *[v["sha256"] for v in variants.values()]]:
        h.update(part.encode())
    return {"run_id": f"region-map-{h.hexdigest()[:16]}", "engine": "lab column model (no SNOWPACK)", "model": model}


def instability_file(out: Path, variant: str, by_id: dict) -> str | None:
    """The heat map's data for one setting: each spot's largest layer instability per week from 1 November
    (``instability_<variant>.json.gz``: weeks as day offsets, values in whole percent). None when no run carries
    instability."""
    vdir = out / "spots" / variant
    data: dict[str, dict[str, list]] = {}
    offsets: set[int] = set()
    for f in sorted(vdir.glob("*.json.gz")):
        for sid, sp in json.loads(gzip.decompress(f.read_bytes()))["spots"].items():
            for w, wv in sp["winters"].items():
                pm = wv.get("pmax")
                if not pm:
                    continue
                nov1 = date(int(w[:4]), 11, 1)
                row = {}
                for d, v in pm.items():
                    k = (date.fromisoformat(d) - nov1).days
                    if k >= 0 and k % 7 == 0 and v and v[0] is not None:
                        row[k] = int(round(100 * v[0]))
                        offsets.add(k)
                if row:
                    data.setdefault(sid, {})[w] = row
    if not data:
        return None
    weeks = sorted(offsets)
    blob = {"format": FORMAT, "variant": variant, "weeks": weeks,
            "spots": {sid: {w: [r.get(k) for k in weeks] for w, r in ws.items()} for sid, ws in data.items()}}
    name = f"instability_{variant}.json.gz"
    (out / name).write_bytes(gzip.compress(json.dumps(blob, separators=(",", ":")).encode(), 9, mtime=0))
    return name


def ps_signal_file(out: Path, variant: str, by_id: dict) -> str | None:
    """The persistent-slab signal (web.ps_signal, ADR-206, experimental) per spot and week from 1 November, treeline
    and alpine spots only, in the instability file's layout (``ps_signal_<variant>.json.gz``, values 0-100)."""
    from snowagent.web import ps_signal

    vdir = out / "spots" / variant
    data: dict[str, dict[str, dict[int, int]]] = {}
    offsets: set[int] = set()
    for f in sorted(vdir.glob("*.json.gz")):
        for sid, sp in json.loads(gzip.decompress(f.read_bytes()))["spots"].items():
            if sid not in by_id or not ps_signal.applies(by_id[sid].get("elev")):
                continue
            for w, wv in sp["winters"].items():
                if not wv.get("start"):
                    continue
                d0 = date.fromisoformat(wv["start"])
                hs = {str(d0 + timedelta(days=i)): v for i, v in enumerate(wv["hs"]) if v is not None}
                nov1 = date(int(w[:4]), 11, 1)
                weekly = {d: lay for d, lay in wv.get("profiles", {}).items()
                          if (date.fromisoformat(d) - nov1).days >= 0 and (date.fromisoformat(d) - nov1).days % 7 == 0}
                row = {}
                for d, v in ps_signal.signals(weekly, hs).items():
                    if v is not None:
                        k = (date.fromisoformat(d) - nov1).days
                        row[k] = v
                        offsets.add(k)
                if row:
                    data.setdefault(sid, {})[w] = row
    if not data:
        return None
    weeks = sorted(offsets)
    blob = {"format": FORMAT, "variant": variant, "weeks": weeks, "label": PS_LABEL,
            "spots": {sid: {w: [r.get(k) for k in weeks] for w, r in ws.items()} for sid, ws in data.items()}}
    name = f"ps_signal_{variant}.json.gz"
    (out / name).write_bytes(gzip.compress(json.dumps(blob, separators=(",", ":")).encode(), 9, mtime=0))
    return name


def road_lines(roads: Path | None, xy) -> list[dict]:
    """Highway lines in map fractions, for drawing."""
    if not roads or not roads.is_file():
        return []
    out = []
    for f in json.loads(roads.read_text())["features"]:
        g = f["geometry"]
        lines = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        pts = [[xy(la, lo) for lo, la in line] for line in lines]
        if pts and pts[0] and pts[0][0] is not None:
            out.append({"road": f["properties"]["road"], "lines": pts})
    return out


def _round(v: Any, nd: int) -> float | None:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return round(float(v), nd) if nd else int(round(float(v)))


def _pct(v: Any) -> int | None:
    if v is None:
        return None
    v = float(v)
    return int(round(100 * v if v <= 1.0 else v))
