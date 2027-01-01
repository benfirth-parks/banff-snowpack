"""Write observed pit records as CAAML v6 snow profiles (ADR-1020).

Input: the observed records (``obs.observed``, the JSON lines file ``snowagent obs profiles`` writes), whatever they
were read from: SnowPro and CAAML files (exact) or charts read by eye. Output: one ``SnowProfile`` file a pit, in the
v6.0.3 namespace niViz reads, laid out as the published v6 schema (http://caaml.org/Schemas/SnowProfileIACS/).

Nothing is invented. A value the record lacks is left out; one CAAML has no place or code for (a deep tap or shovel
shear test, a test without a depth, a GPS position under doubt) is written as a comment. The file says which record it
came from. Observer names are never written: the records do not carry them, and free text goes through
``obs.redact``. The files still belong in private storage, because the free text is the observers' own.

Depths are from the snow surface (CAAML "top down"). The surface is HS, or the top of the highest layer when that is
higher or HS is unknown.
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from snowagent.obs.localtime import to_local
from snowagent.obs.redact import strip_observer_text
from snowagent.obs.snowpro import sheet_details
from snowagent.obs.transcription import GRAIN_FORMS, load_all

NS_V6 = "http://caaml.org/Schemas/SnowProfileIACS/v6.0.3"
NS_GML = "http://www.opengis.net/gml"
CRS84 = "urn:ogc:def:crs:OGC:1.3:CRS84"
MANIFEST = "manifest.csv"
CORRECTIONS = Path("observations/caaml_corrections.json")
HARDNESS = {f"{h}{s}" for h in ("F", "4F", "1F", "P", "K") for s in ("-", "", "+")} | {
    "I", "F-4F", "4F-1F", "1F-P", "P-K", "K-I"}
WETNESS = {"D", "D-M", "M", "M-W", "W", "W-V", "V", "V-S", "S"}
FRACTURE = {"SDN", "SP", "SC", "RES", "PC", "RP", "BRK", "Q1", "Q2", "Q3"}
COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
SKY = {"CLR": "CLR", "CLEAR": "CLR", "FEW": "FEW", "SCT": "SCT", "SCATTERED": "SCT", "BKN": "BKN", "BROKEN": "BKN",
       "OVC": "OVC", "OVERCAST": "OVC", "X": "X", "OBSCURED": "X", "OBSCURE": "X"}
ROUGHNESS = {"smooth": "rsm", "sfrsm": "rsm", "wavy": "rwa", "concave furrows": "rcv", "convex furrows": "rcx",
             "random furrows": "rrd"}
BOILERPLATE = re.compile(r":?\s*enter title \d here|banff yoho kootenay:?\s*(national parks)?", re.I)
CT_TAPS = {"E": (1, 10), "M": (11, 20), "H": (21, 30)}
NO_RESULT = re.compile(r"NO ?(RESULTS?|FRACTURES?|FAILURES?)|NR|NF", re.I)

ET.register_namespace("caaml", NS_V6)
ET.register_namespace("gml", NS_GML)


def _n(v: float) -> str:
    return f"{round(float(v), 2):g}" if abs(v) < 1e5 else str(round(float(v), 2))


def _text(*parts: str | None, sep: str = "; ") -> str:
    """Comment parts joined, without observer names or characters XML cannot hold."""
    s = sep.join(p.strip() for p in parts if p and p.strip())
    return strip_observer_text(re.sub(r"[^\t\n\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", " ", s)) or ""


def _el(parent: ET.Element, path: str, text: str | None = None, **attrs: str) -> ET.Element:
    """Append ``a/b/c`` under ``parent``; text and attributes go on the last one."""
    for tag in path.split("/"):
        parent = ET.SubElement(parent, f"{{{NS_V6}}}{tag}")
    parent.text = text
    for k, v in attrs.items():
        parent.set(k, v)
    return parent


def _comment(parent: ET.Element, text: str) -> None:
    if text:
        _el(parent, "metaData/comment", text)


def aspect(value: str | None, slope: float | None = None) -> str | None:
    """CAAML aspect: one of eight compass points, whole degrees, or ``n/a`` (flat). None when not recognised."""
    if value is None:
        return None
    s = str(value).strip()
    if s.lower() in {"inapplicable", "n/a", "na", "flat"}:
        return "n/a"
    words = {"north": "N", "south": "S", "east": "E", "west": "W"}
    compact = "".join(words.get(w, w) for w in re.split(r"[\s-]+", s.lower())).upper()
    if compact in COMPASS:
        i = COMPASS.index(compact)
        return compact if i % 2 == 0 else str(round(i * 22.5))
    m = re.search(r"(\d{1,3})(?:\.\d+)?\s*°?", s)
    if m and int(m[1]) <= 360:
        return "n/a" if slope == 0 else m[1]
    return None


def ct_score(t: dict) -> str | None:
    """Compression test: tap count, else CTV/CTE/CTM/CTH; ``none`` for no failure; None when it cannot be told.

    Old SnowPro files hold a category and a number that may be the count within it ("Hard 6"); a number more than one tap
    outside its category is not written as the tap count. The comment keeps both as recorded."""
    result = re.sub(r"[\s()]", "", t.get("result") or "").upper()
    raw = t.get("raw") or ""
    if NO_RESULT.fullmatch(t.get("result") or "") or re.match(r"CTN|NORESULT", result):
        return "none"
    m = re.match(r"CT([VEMH])?(\d+)?", result)
    letter, taps = (m[1], m[2]) if m else (None, None)
    if letter is None and (m2 := re.match(r"Compression\s+([VEMHN])\b", raw)):
        letter = m2[1]
        if letter == "N":
            return "none"
    n = int(taps) if taps else int(t["score"]) if t.get("score") else 0
    if letter == "V":
        return "CTV"
    if letter:
        lo, hi = CT_TAPS[letter]
        return str(n) if n and lo - 1 <= n <= hi + 1 else f"CT{letter}"
    return str(n) if 1 <= n <= 30 else None


def ect_score(t: dict) -> str | None:
    result = re.sub(r"\s", "", t.get("result") or "").upper()
    if result.startswith("ECTX") or result == "ECTNR" or NO_RESULT.fullmatch(t.get("result") or ""):
        return "none"
    m = re.fullmatch(r"ECT(PV|[PN])(\d+)?", result)
    if not m:
        return None
    if m[1] == "PV":
        return "ECTPV"
    n = int(m[2] or t.get("score") or 0)
    return f"ECT{m[1]}{n}" if 1 <= n <= 30 else None


def _test_note(t: dict) -> str:
    """The parts of a test record its CAAML element has no place for."""
    raw = t.get("raw") or ""
    if raw.lstrip().startswith("<"):  # SnowPro Plus: the raw text is an XML snippet, its comment is the observer's
        m = re.search(r"<comment[^>]*>(.*?)(</comment>|$)", raw, re.S)
        raw = html.unescape(html.unescape(m[1])) if m else ""
        score = _n(t["score"]) if t.get("score") else None
        return _text(f"as written: {_text(t.get('result'), score, t.get('comment'), sep=' ')}", raw,
                     t.get("layer_date_tag"))
    return _text(f"as written: {raw}" if raw.strip(" ,") else None, t.get("layer_date_tag"))


def _add_test(stb: list[ET.Element], t: dict, surface: float, bottom: float) -> str | None:
    """Add the test to ``stb``, or return the sentence to put in the profile's comment instead.

    Failures of one kind of test at different depths share one element, as in niViz's own files (it draws only the
    first element of a kind); a second result at the same depth starts another. The records do not say which column a
    result came from, so the grouping carries no meaning."""
    kind = (t.get("type") or "").lower()
    old_rb = re.match(r"[\d.\s]*,\s*R\s*,\s*([1-7])\s*(,|$)", t.get("raw") or "") if not kind else None
    if old_rb:  # SnowPro 2.1 keeps tests as "height,kind,result,comment"; R is the rutschblock
        kind = "rb"
        t = {**t, "result": "no failure" if old_rb[1] == "7" else f"RB{old_rb[1]}"}
    h = t.get("height_cm")
    depth = None if h is None else round(surface - h, 2)
    if depth is not None and not 0 <= depth <= bottom + 0.5:
        depth = None
    tag, score = None, None
    if kind in {"ct", "compression"}:
        tag, score = "ComprTest", ct_score(t)
    elif kind in {"ect", "extendedcolumn"}:
        tag, score = "ExtColumnTest", ect_score(t)
    elif kind in {"rb", "rutschblock"}:
        m = re.fullmatch(r"RB([1-6])", re.sub(r"\s", "", t.get("result") or ""))
        tag, score = "RBlockTest", m[0] if m else "none" if NO_RESULT.fullmatch(t.get("result") or "") else None
    elif kind in {"pst", "propagationsaw"}:
        m = re.fullmatch(r"PST(\d+)/(\d+)\s*\(?(End|Arr|SF)\)?", t.get("result") or "")
        tag, score = "PropSawTest", m if m and int(m[1]) <= int(m[2]) else None
    note = _test_note(t)
    if tag is None or score is None or (depth is None and score != "none"):
        name = "" if note.startswith("as written") else _text(t.get("result") or t.get("type"),
                                                                  t.get("fracture_character"), sep=" ")
        body = _text(name, note)
        where = f"{_n(depth)} cm below the surface" if depth is not None else "no depth recorded"
        return f"Test not in the CAAML test list ({where}): {body}" if body else None
    fc = next((x for x in (t.get("fracture_character"), t.get("shear_quality")) if x in FRACTURE), None)
    no_place = fc if fc and (score == "none" or tag in {"ExtColumnTest", "PropSawTest"}) and fc not in note else None
    note = _text(note, f"fracture character {no_place}" if no_place else None)
    if score == "none":
        e = ET.Element(f"{{{NS_V6}}}{tag}")
        _comment(e, note)
        _el(e, "noFailure")
        stb.append(e)
        return None
    e = next((x for x in stb if x.tag == f"{{{NS_V6}}}{tag}" and tag != "PropSawTest"  # one failure a saw test
              and (tops := [d.text for d in x.iterfind(f"{{{NS_V6}}}failedOn/{{{NS_V6}}}Layer/{{{NS_V6}}}depthTop")])
              and _n(depth) not in tops), None)
    if e is None:
        e = ET.Element(f"{{{NS_V6}}}{tag}")
        stb.append(e)
    failed = _el(e, "failedOn")
    layer = _el(failed, "Layer")
    _comment(layer, note)
    _el(layer, "depthTop", _n(depth), uom="cm")
    res = _el(failed, "Results")
    if tag == "PropSawTest":
        _el(res, "fracturePropagation", score[3])
        _el(res, "cutLength", score[1], uom="cm")
        _el(res, "columnLength", score[2], uom="cm")
    else:
        if fc and tag != "ExtColumnTest":
            _el(res, "fractureCharacter", fc)
        _el(res, "testScore", score)
    return None


def _add_layer(strat: ET.Element, ly: dict, depth: float, thickness: float | None, note: str | None) -> None:
    e = _el(strat, "Layer")
    notes = [ly.get("date_tag"), ly.get("comment") or note]
    if ly.get("grain_size_2_mm"):
        notes.append(f"second grain size {'-'.join(_n(x) for x in ly['grain_size_2_mm'])} mm")
    hard, hard2 = ly.get("hardness"), ly.get("hardness_bottom")
    if hard in {"I-", "I+"}:
        notes.append(f"hardness written {hard}")
        hard = "I"
    if hard2 and hard2 != hard:  # niViz draws a wrong bar from the schema's hardnessTop/hardnessBottom pair
        notes.append(f"hardness {hard} at the top of the layer, {hard2} at the bottom")
    size = ly.get("grain_size_mm") or []
    if len(size) == 2 and size[0] > size[1]:
        notes.append(f"grain size written {_n(size[0])}-{_n(size[1])}")
        size = sorted(size)
    if ly.get("uncertain_fields"):
        notes.append("uncertain: " + ", ".join(f.replace("_", " ") for f in ly["uncertain_fields"]))
    if thickness is None:
        notes.append("bottom of the layer not recorded")
    _comment(e, _text(*notes))
    _el(e, "depthTop", _n(depth), uom="cm")
    if thickness is not None:
        _el(e, "thickness", _n(thickness), uom="cm")
    for tag, g in (("grainFormPrimary", ly.get("grain_form")), ("grainFormSecondary", ly.get("grain_form_2"))):
        if g in GRAIN_FORMS:
            _el(e, tag, g)
    if size:
        comp = _el(e, "grainSize", uom="mm")
        comp = _el(comp, "Components")
        _el(comp, "avg", _n(size[0]))
        if len(size) == 2:
            _el(comp, "avgMax", _n(size[1]))
    if hard in HARDNESS:
        _el(e, "hardness", hard, uom="")
    if ly.get("moisture") in WETNESS:
        _el(e, "wetness", ly["moisture"], uom="")


def _precip_code(text: str | None) -> str | None:
    """CAAML precipitation: nil, or snow, rain or both when the text opens with them; light when it says so
    or gives a rate of 1 cm an hour or less (S1)."""
    s = (text or "").strip().lower()
    if re.fullmatch(r"no|none|no precipitation|nil\b.*", s):  # "Nil Very Light": a rate left over in the menu
        return "Nil"
    if s.startswith("mixed rain and snow"):
        return "RASN"
    kind = "SN" if re.match(r"snow\b|s-?\d", s) else "RA" if re.match(r"rain\b", s) else None
    return f"-{kind}" if kind and re.search(r"\blight\b|\bs-?1\b|<|\b1 ?cm", s) else kind


def with_sheet_details(o: dict, source: Path | None = None) -> tuple[dict, dict]:
    """(record, header) with what the pit's SnowPro file holds and the record does not; the record is not changed.
    (record, {}) for other sources, and when the original is missing or is not the file the record was read from."""
    fmt = (o.get("provenance") or {}).get("source_format") or ""
    path = source or Path(o.get("source_file") or "")
    if not fmt.startswith("snowpro") or not path.is_file() or \
            hashlib.sha256(path.read_bytes()).hexdigest() != o["source_sha256"]:
        return o, {}
    d = sheet_details(path)
    o, notes = {**o}, [d.get("notes")]
    if fmt == "snowpro_plus_xml":  # the record's site name is the printed title, often the program's own words
        title = BOILERPLATE.sub("", o.get("site_name_as_written") or "").strip(" :") or None
        o["site_name_as_written"] = d["site"] or title or (None if o.get("site_key") else path.stem)
        if title and d["site"] and title.lower() != d["site"].lower():
            notes.append(f"Title on the sheet: {title}.")
    for k in ("aspect", "slope_deg"):
        if o.get(k) is None:
            o[k] = d.get(k)
    extra = d["layers"]
    if [ly["top_cm"] for ly in o["layers"]] == [e["top_cm"] for e in extra]:
        all_rimed = len(extra) > 1 and all(e["rimed"] for e in extra)
        if all_rimed:
            notes.append("The file marks every layer as rimed, most likely a program default; left out.")
        layers = []
        for i, (ly, e) in enumerate(zip(o["layers"], extra, strict=True)):
            ly = {**ly, "grain_size_2_mm": e["grain_size_2_mm"], "moisture": ly.get("moisture") or e["moisture"]}
            if all_rimed:
                parts = (ly.get("comment") or "").split("; ")
                parts.remove("rimed")
                ly["comment"] = "; ".join(parts) or None
            if i == len(extra) - 1 and e["bottom_cm"] is not None and ly["bottom_cm"] < e["bottom_cm"] < ly["top_cm"]:
                ly["bottom_cm"] = e["bottom_cm"]  # the pit stopped here; the record runs the layer to the ground
                notes.append(f"Nothing recorded below {_n(e['bottom_cm'])} cm above the ground.")
            layers.append(ly)
        o["layers"] = layers
    return o, {**d, "notes": " ".join(n for n in notes if n) or None}


def corrected(o: dict, fix: dict | None) -> tuple[dict, str | None]:
    """The record with misread hardness values put right, grain types and second grain sizes the chart reading left
    blank filled, and tests it missed added, and a sentence for the file. A value that is no longer the misread one is left alone, and so is a test the record now holds.
    ValueError for a second copy of a pit under a wrong date."""
    if not fix:
        return o, None
    if fix.get("same_pit_as"):
        raise ValueError(f"same pit as {fix['same_pit_as']}, with a wrong printed date")
    layers, notes = [dict(ly) for ly in o["layers"]], []
    for h in fix.get("hardness", []):
        for ly in layers:
            if (ly["top_cm"], ly["bottom_cm"], ly.get("hardness")) == (h["top_cm"], h["bottom_cm"], h["was"]):
                ly["hardness"] = h["is"]
                notes.append(f"{_n(h['top_cm'])}-{_n(h['bottom_cm'])} cm is {h['is']}, first read as {h['was']}")
    said = [f"Hardness corrected against the sheet: {'; '.join(notes)}."] if notes else []
    forms = []
    for g in fix.get("grain_form", []):  # a symbol the first reading left blank; only a blank is filled
        key = "grain_form_2" if g.get("secondary") else "grain_form"
        for ly in layers:
            if (ly["top_cm"], ly["bottom_cm"]) == (g["top_cm"], g["bottom_cm"]) and not ly.get(key):
                ly[key] = g["is"]
                forms.append(f"{_n(g['top_cm'])}-{_n(g['bottom_cm'])} cm {'second type ' if g.get('secondary') else ''}"
                             f"is {g['is']}")
    if forms:
        said.append(f"Grain type filled from the sheet's symbol, left blank in the first reading: {'; '.join(forms)}.")
    for g in fix.get("grain_size_2", []):  # the size in brackets on the sheet, for the layer's note
        for ly in layers:
            if (ly["top_cm"], ly["bottom_cm"]) == (g["top_cm"], g["bottom_cm"]) and not ly.get("grain_size_2_mm"):
                ly["grain_size_2_mm"] = g["mm"]
    tests = list(o.get("tests") or [])
    for t in fix.get("tests_missed", []):
        if not any((x.get("result"), x.get("height_cm")) == (t["result"], t["height_cm"]) for x in tests):
            tests.append({"shear_quality": None, "layer_date_tag": None, "comment": None, **t})
            said.append(f"Test added from the sheet, missed in the first reading: {t['raw']} at {_n(t['height_cm'])} cm "
                        "above the ground.")
    return {**o, "layers": layers, "tests": tests}, " ".join(said) or None


def _date_notes(flags: list[str]) -> list[str]:
    """How the date was settled when the file did not give it plainly."""
    out = []
    for f in flags:
        kind, _, rest = f.partition(":")
        if kind.startswith("date_order_resolved_by_"):
            out.append(f"The file writes the date as {rest}; the file's name settled the order of day and month.")
        elif kind == "date_ambiguous":
            out.append(f"Date doubtful: the file says {rest.split(':')[0]}, which does not fit the file's name.")
        elif f.startswith(("printed_date_", "printed_site_name_", "file_date_")):
            out.append(f"To check: {f.replace('_', ' ')}.")
    if any(f in flags for f in ("date_from_filename", "time_from_file_date_from_filename")):
        out.append("The date is from the file's name.")
    return out


def _add_weather(meas: ET.Element, head: dict) -> None:
    sky, precip, wind, air = (head.get(k) for k in ("sky", "precipitation", "wind", "air_temp_c"))
    coded = head.get("weather_notes") or []
    if not any(x not in (None, "") for x in (sky, precip, wind, air)) and not coded:
        return
    w = _el(meas, "weatherCond")
    _comment(w, _text(*(f"{k} as written: {v}" for k, v in (("sky", sky), ("precipitation", precip), ("wind", wind))
                        if v), *coded))
    code = SKY.get(re.split(r"[\s/]", sky.strip().upper().lstrip("-"))[0]) if sky else None
    if code:
        _el(w, "skyCond", code)
    if _precip_code(precip):
        _el(w, "precipTI", _precip_code(precip))
    if air is not None and -110 <= air <= 60:
        _el(w, "airTempPres", _n(air), uom="degC")
    if wind:
        words = re.split(r"[\s,/]+", wind.strip().upper())
        if "CALM" in words:  # other speeds stay in the comment: niViz shows CAAML's letter classes as "NaN km/h"
            _el(w, "windSpd", "0", uom="ms-1")
        named = {"NORTH", "SOUTH", "EAST", "WEST"}
        direction = aspect(" ".join(x for x in words if x in named)) or next((x for x in words if x in COMPASS), None)
        if direction and "CALM" not in words:
            _el(w, "windDir/AspectPosition/position", aspect(direction))


def to_caaml(o: dict, tz: str, transcription: dict | None = None) -> bytes:
    """One observed record as a CAAML v6 document. ``transcription``: the chart reading it came from, for the weather
    and comments the observed record does not carry. Raises ValueError when a profile cannot be written."""
    if not o.get("obs_time_utc"):
        raise ValueError("no observation date")
    layers = [(ly, i) for i, ly in enumerate(o["layers"]) if ly["top_cm"] is not None]
    if not layers:
        raise ValueError("no layers recorded")
    head = (transcription or {}).get("header") or {}
    t_layers = (transcription or {}).get("layers") or []
    hs, notes = o.get("hs_cm"), []
    if o.get("height_reference") == "depth_from_surface":  # positions are depths already (HS unknown)
        surface = None
        spans = [(ly["top_cm"], ly["bottom_cm"], ly, i) for ly, i in layers]
        depth_of = lambda v: v  # noqa: E731
    else:
        top = max(ly["top_cm"] for ly, _ in layers)
        surface = top if hs is None else max(hs, top)
        spans = [(surface - ly["top_cm"], None if ly["bottom_cm"] is None else surface - ly["bottom_cm"], ly, i)
                 for ly, i in layers]
        depth_of = lambda v: surface - v  # noqa: E731
        if hs is not None and abs(top - hs) > 0.01:
            notes.append(f"The top layer is at {_n(top)} cm but the snow depth is {_n(hs)} cm; both as recorded.")
    spans.sort(key=lambda s: s[0])
    bottom = max(b if b is not None else d for d, b, _, _ in spans)

    pid = re.sub(r"[^A-Za-z0-9_.-]", "_", o["profile_id"])
    prov = o.get("provenance") or {}
    read = "exact values from the observer's file" if prov.get("confidence") == "exact" else \
        f"read by eye from the pit chart (confidence {prov.get('confidence')})"
    flags = o.get("flags") or []
    if "time_unknown_date_only" in flags:
        notes.append("Time of day not recorded.")
    if o.get("location_qc"):
        notes.append("The recorded GPS position is doubtful: " + ", ".join(o["location_qc"]) + ".")
    notes += _date_notes(flags)
    if hs is None:
        notes.append("Snow depth not recorded.")

    root = ET.Element(f"{{{NS_V6}}}SnowProfile", {f"{{{NS_GML}}}id": f"pit-{pid}"})
    general = _el(root, "metaData/comment")
    local = to_local(o["obs_time_utc"], tz)
    stamp = local.date().isoformat() if "time_unknown_date_only" in flags else local.isoformat(timespec="seconds")
    _el(root, "timeRef/recordTime/TimeInstant/timePosition", stamp)
    _el(_el(root, "srcRef/Operation", **{f"{{{NS_GML}}}id": f"op-{pid}"}), "name", "Observer not listed")

    loc = _el(root, "locRef", **{f"{{{NS_GML}}}id": f"loc-{pid}"})
    site = o.get("site_name_as_written") or (o.get("site_key") or "").replace("_", " ").title()
    _el(loc, "name", _text(site) or "Site not named")
    _el(loc, "obsPointSubType", "study plot" if o.get("category") == "study_plot" else "snow pit")
    if o.get("elevation_m") is not None and -500 <= o["elevation_m"] <= 9000:
        _el(loc, "validElevation/ElevationPosition", uom="m")
        _el(loc[-1][0], "position", str(round(o["elevation_m"])))
    slope = o.get("slope_deg")
    asp = aspect(o.get("aspect"), slope)
    if asp:
        _el(loc, "validAspect/AspectPosition/position", asp)
    elif o.get("aspect"):
        notes.append(f"Aspect as written: {o['aspect']}.")
    if slope is not None and 0 <= slope <= 90:
        _el(loc, "validSlopeAngle/SlopeAnglePosition", uom="deg")
        _el(loc[-1][0], "position", str(round(slope)))
    if o.get("lat") is not None and o.get("lon") is not None:
        pt = ET.SubElement(_el(loc, "pointLocation"), f"{{{NS_GML}}}Point",
                           {f"{{{NS_GML}}}id": f"pt-{pid}", "srsName": CRS84, "srsDimension": "2"})
        ET.SubElement(pt, f"{{{NS_GML}}}pos").text = f"{o['lon']:.6f} {o['lat']:.6f}"

    meas = _el(root, "snowProfileResultsOf/SnowProfileMeasurements", dir="top down")
    pit = o.get("profile_depth_cm")
    _el(meas, "profileDepth", _n(pit if pit and pit >= bottom - 0.5 else bottom), uom="cm")
    _add_weather(meas, head)
    if hs is not None:
        _el(meas, "snowPackCond/hS/Components/height", _n(hs), uom="cm")
    foot, ski = head.get("foot_pen_cm"), head.get("ski_pen_cm")
    rough, grains = head.get("surface_roughness"), head.get("surface_grains")
    if any(x is not None for x in (foot, ski, rough, grains)):
        surf = _el(meas, "surfCond")
        code = ROUGHNESS.get((rough or "").lower())
        _comment(surf, _text(f"surface grains: {grains}" if grains else None,
                             f"surface roughness as written: {rough}" if rough and not code else None))
        if code:
            _el(surf, "surfFeatures/Components/surfRoughness", code)
        for tag, v in (("penetrationFoot", foot), ("penetrationSki", ski)):
            if v is not None:
                _el(surf, tag, _n(v), uom="cm")
    strat = _el(meas, "stratProfile")
    _el(strat, "stratMetaData")
    for d, b, ly, i in spans:
        _add_layer(strat, ly, d, None if b is None else b - d,
                   t_layers[i].get("comment") if i < len(t_layers) else None)

    temps = []
    for t in o.get("temperatures") or []:
        d = round(depth_of(t["height_cm"]), 2)
        if d < 0 or t["t_c"] > 0:  # above the surface, or warmer than snow can be: not a snow temperature
            notes.append(f"Temperature not in the list: {_n(t['t_c'])} C at {_n(abs(d))} cm "
                         f"{'above' if d < 0 else 'below'} the surface.")
        else:
            temps.append((d, t["t_c"]))
    if len(temps) > 2:
        (d0, t0), (d1, t1) = min(temps), max(temps)
        if hs is not None and d1 >= surface - 5 and d1 - d0 > 30 and t1 < t0 - 3:
            notes.append(f"To check: the ground ({_n(t1)} C) is colder than the surface ({_n(t0)} C); the temperatures "
                         "may have been entered the other way up. As recorded.")
    if temps:
        prof = _el(meas, "tempProfile")
        _el(prof, "tempMetaData")
        for d, v in sorted(temps, key=lambda x: x[0]):
            ob = _el(prof, "Obs")
            _el(ob, "depth", _n(d), uom="cm")
            _el(ob, "snowTemp", _n(v), uom="degC")

    dens = [(d, b, ly["density_kg_m3"]) for d, b, ly, _ in spans if ly.get("density_kg_m3")]
    if dens:
        prof = _el(meas, "densityProfile")
        _el(prof, "densityMetaData/methodOfMeas", "unknown")
        for d, b, rho in dens:
            e = _el(prof, "Layer")
            _el(e, "depthTop", _n(d), uom="cm")
            if b is not None:
                _el(e, "thickness", _n(b - d), uom="cm")
            _el(e, "density", _n(rho), uom="kgm-3")

    tests: list[ET.Element] = []
    for t in o.get("tests") or []:
        # depth-only records hold test depths; a surface of 0 with negated positions gives the same arithmetic
        rec = t if surface is not None else {**t, "height_cm": None if t["height_cm"] is None else -t["height_cm"]}
        left = _add_test(tests, rec, surface if surface is not None else 0.0, bottom)
        if left:
            notes.append(left)
    if tests:
        no_failure = f"{{{NS_V6}}}noFailure"
        _el(meas, "stbTests").extend(sorted(tests, key=lambda e: e.find(no_failure) is not None))

    general.text = _text(o.get("comments"), head.get("notes"), *notes,
                         f"Converted from pit record {o['profile_id']} (source sha256 {o['source_sha256'][:12]}), {read}.",
                         sep="\n")
    _el(root, "application", "snowagent obs caaml")
    ET.indent(root)
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True) + b"\n"


def read_back_problems(path: Path, o: dict, tz: str) -> list[str]:
    """What the CAAML reader finds different from the record: layers (position, grains, size, hardness), depth, time."""
    from snowagent.obs.caaml import parse_caaml_v6

    r = parse_caaml_v6(path, tz)
    out = []
    if r["obs_time_utc"] != o["obs_time_utc"]:
        out.append(f"time {r['obs_time_utc']} != {o['obs_time_utc']}")
    if r["hs_cm"] != o.get("hs_cm") and o.get("hs_cm") is not None:
        out.append(f"snow depth {r['hs_cm']} != {o['hs_cm']}")
    src = [ly for ly in o["layers"] if ly["top_cm"] is not None and ly["bottom_cm"] is not None]
    if len(src) != len(r["layers"]):
        return [*out, f"{len(r['layers'])} layers != {len(src)}"]
    sign = 1 if o.get("height_reference") == "depth_from_surface" else -1
    src.sort(key=lambda ly: sign * ly["top_cm"])
    for a, b in zip(src, r["layers"], strict=True):
        same = (abs(abs(a["top_cm"] - a["bottom_cm"]) - (b["top_cm"] - b["bottom_cm"])) < 0.02
                and abs(abs(a["top_cm"] - src[0]["top_cm"]) - (r["layers"][0]["top_cm"] - b["top_cm"])) < 0.02
                and all(a.get(k) == b.get(k) for k in ("grain_form", "grain_form_2", "density_kg_m3"))
                and sorted(a.get("grain_size_mm") or []) in (
                    b.get("grain_size_mm") or [], (b.get("grain_size_mm") or []) * 2)
                and (a.get("hardness") or "").replace("I-", "I").replace("I+", "I") == (b.get("hardness") or "")
                or a.get("hardness") == "K-I" == b.get("hardness"))
        if not same:
            out.append(f"layer at {a['top_cm']}")
    return out


def export(observed: list[dict], out: Path, tz: str, transcriptions: Path | None = None,
           zip_path: Path | None = None, corrections: Path | None = None) -> dict:
    """Write ``<season>/<profile_id>.caaml`` for every pit (one file for repeated exports of the same pit) and
    ``manifest.csv``, which also lists the pits not converted and why. Unchanged files are left alone; a file an earlier
    run wrote whose pit is gone or renamed is removed. Every file written is read back and compared."""
    readings = {d.get("source_sha256"): d for _p, d in load_all(transcriptions)} if transcriptions else {}
    fixes = json.loads(corrections.read_text())["pits"] if corrections else {}
    out.mkdir(parents=True, exist_ok=True)
    before = {r["file"] for r in csv.DictReader(open(out / MANIFEST, newline=""))
              if r["file"]} if (out / MANIFEST).is_file() else set()
    rows, new, changed, problems = [], [], [], {}
    for o in observed:
        if o.get("duplicate_of"):
            continue
        row = {"profile_id": o["profile_id"], "file": "", "site": o.get("site_key") or "",
               "date": (o.get("obs_time_utc") or "")[:10], "layers": len(o["layers"]), "not_converted": ""}
        rows.append(row)
        try:
            o, sheet = with_sheet_details(o)
            o, said = corrected(o, fixes.get(o["source_sha256"]))
            reading = readings.get(o["source_sha256"]) or {"header": sheet}
            if said:
                head = reading.get("header") or {}
                reading = {**reading, "header": {**head, "notes": " ".join(x for x in (head.get("notes"), said) if x)}}
            doc = to_caaml(o, tz, reading)
        except ValueError as exc:
            row["not_converted"] = str(exc)
            continue
        local = to_local(o["obs_time_utc"], tz)
        start = local.year - (local.month < 8)
        row["date"] = local.date().isoformat()
        row["file"] = f"{start}-{start + 1}/{re.sub(r'[^A-Za-z0-9_.-]', '_', o['profile_id'])}.caaml"
        path = out / row["file"]
        old = path.read_bytes() if path.is_file() else None
        if old != doc:
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(doc)
            (new if old is None else changed).append(row["file"])
        if bad := read_back_problems(path, o, tz):
            problems[o["profile_id"]] = bad
    files = sorted(r["file"] for r in rows if r["file"])
    gone = sorted(f for f in before - set(files) if (out / f).is_file())
    for f in gone:
        (out / f).unlink()
    with open(out / MANIFEST, "w", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]) if rows else ["profile_id", "file"])
        w.writeheader()
        w.writerows(rows)
    if zip_path:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
            for f in [MANIFEST, *files]:
                z.write(out / f, f"pits-caaml/{f}")
    return {"pits": len(rows), "files": len(files), "new": len(new), "changed": len(changed), "removed": len(gone),
            "new_files": new[:20], "not_converted": {r["profile_id"]: r["not_converted"] for r in rows
                                                     if r["not_converted"]}, "read_back_problems": problems}


def load_observed(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
