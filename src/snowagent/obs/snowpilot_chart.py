"""Read a SnowPilot profile chart image (the 994 x 840 "graph" export) into layers, by pixels (ADR-299).

Some Avalanche Canada MIN reports carry the observer's full SnowPilot profile as a photo, and many of the lab's
older pits exist only as the same SnowPilot export. The export is drawn by a program at a fixed size and layout, so
it can be read exactly, without a vision model:

- the height axis labels (OCR) give the height scale (linear fit, so partial pits with a broken axis work);
- layer boundaries are the connector lines between the height axis and the layer table (their left ends are
  drawn to scale; the table rows are stretched so thin layers stay legible);
- hardness is the left edge of the blue bar in each layer (F, 4F, 1F, P, K, I sit at fixed x positions);
- grain forms are the glyphs in the Form column, matched against a table of known SnowPilot glyph bitmaps
  (``config/snowpilot_glyphs.json``); an unknown glyph is left empty and listed as uncertain, never guessed;
- grain size, moisture and density are OCR'd from their table cells, tests and layer comments from the right
  column, header fields from the top block. OCR uses the ``tesseract`` command (free, apt/brew package); without it
  only the parts that need no text are read and the record says so.

The output is a ``transcription-1``-shaped dict (``obs.transcription``) whose ``transcriber`` names this reader,
plus a ``reader`` block with the checks it ran. It is DERIVED data with reader error, like any transcription.
This winter's MIN profiles are check data only (the 2026-27 blind test): nothing here feeds training.
The observer's name (the header's second column) is never read.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

READER = "snowpilot-chart-1"
SIZE = (994, 840)
# fixed layout of the export (x of vertical rules, y of the plot frame)
COLS = {"plot_l": 14, "axis": 447, "conn_l": 483, "form": 511, "size": 575, "moist": 617, "dens": 667,
        "comm": 707, "right": 979}
Y_TOP, Y_BOT = 140, 751
HARD_NAMES = {1: "F", 2: "4F", 3: "1F", 4: "P", 5: "K", 6: "I"}
GLYPHS = Path("config/snowpilot_glyphs.json")
MOISTURE_CODES = {"D", "M", "W", "V", "S"}


@dataclass
class Img:
    rgb: np.ndarray  # H x W x 3 int
    gray: np.ndarray  # H x W int

    @classmethod
    def load(cls, data: bytes | Path) -> Img:
        from PIL import Image

        im = Image.open(io.BytesIO(data) if isinstance(data, bytes | bytearray) else data).convert("RGB")
        a = np.asarray(im).astype(int)
        return cls(a, a.mean(axis=2))


def _dark(g: np.ndarray, thr: int = 130) -> np.ndarray:
    return g < thr


def is_snowpilot_chart(img: Img) -> bool:
    """The export's size and its nine long vertical rules at their fixed x positions."""
    h, w = img.gray.shape
    if (w, h) != SIZE:
        return False
    d = _dark(img.gray)
    for x in COLS.values():
        if d[Y_TOP + 5:Y_BOT - 5, x - 1:x + 2].any(axis=1).mean() < 0.95:
            return False
    return True


# ---------------------------------------------------------------- OCR (tesseract command, optional)

def have_ocr() -> bool:
    return shutil.which("tesseract") is not None


def _ocr_words(img: Img, box: tuple[int, int, int, int], psm: int = 6, whitelist: str | None = None,
               scale: int = 3, pad: int = 0) -> list[dict]:
    """Words with their boxes (image pixels) from ``tesseract ... tsv``; ``pad`` adds a white border (px after
    scaling), which tesseract needs to read short texts such as "3-6" (without it: "36")."""
    from PIL import Image

    x0, y0, x1, y1 = box
    crop = Image.fromarray(img.rgb[y0:y1, x0:x1].astype(np.uint8)).convert("L")
    crop = crop.resize((crop.width * scale, crop.height * scale), Image.BICUBIC if pad else Image.LANCZOS)
    if pad:
        bg = Image.new("L", (crop.width + 2 * pad, crop.height + 2 * pad), 255)
        bg.paste(crop, (pad, pad))
        crop = bg
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "c.png"
        crop.save(p)
        args = ["tesseract", str(p), "-", "--psm", str(psm)]
        if whitelist:
            args += ["-c", "tessedit_char_whitelist=" + whitelist]
        env = {**os.environ, "OMP_THREAD_LIMIT": "1"}  # tesseract's own threads only slow small crops down
        out = subprocess.run(args + ["tsv"], capture_output=True, text=True, timeout=60, env=env).stdout
    words = []
    for line in out.splitlines()[1:]:
        f = line.split("\t")
        if len(f) < 12 or not f[11].strip():
            continue
        words.append({"text": f[11].strip(), "x": x0 + (int(f[6]) - pad) / scale, "y": y0 + (int(f[7]) - pad) / scale,
                      "w": int(f[8]) / scale, "h": int(f[9]) / scale, "conf": float(f[10]),
                      "line": (int(f[2]), int(f[3]), int(f[4]))})
    return words


def _ocr_text(img: Img, box: tuple[int, int, int, int], psm: int = 7, whitelist: str | None = None) -> str:
    """One short text in a table cell: cropped tight around the ink first (tesseract misreads small text in a
    tall empty cell, e.g. "0.5-1" as "0.5-4")."""
    x0, y0, x1, y1 = box
    ink = _dark(img.gray[y0:y1, x0:x1], 160)
    if not ink.any():
        return ""
    ys, xs = np.nonzero(ink)
    m = 3
    box = (max(x0, x0 + xs.min() - m), max(y0, y0 + ys.min() - m), min(x1, x0 + xs.max() + 1 + m),
           min(y1, y0 + ys.max() + 1 + m))
    return " ".join(w["text"] for w in _ocr_words(img, box, psm, whitelist, scale=6, pad=30))


ARROW = re.compile(r"^[^0-9A-Za-z(]+")


def _text_lines(img: Img, box: tuple[int, int, int, int], arrow_w: int = 20) -> list[dict]:
    """Each text line of the comments column, found by its ink rows and OCR'd on its own (tight crop,
    single-line mode). Rows are found right of the leader arrows (the first ``arrow_w`` px), which can join two
    lines; a line that starts with an arrow (an unbroken thin stroke of 10+ px) is read after it."""
    x0, y0, x1, y1 = box
    ink = _dark(img.gray[y0:y1, x0:x1], 160)
    rows = ink[:, arrow_w:].any(axis=1)
    out, y = [], 0
    while y < len(rows):
        if not rows[y]:
            y += 1
            continue
        start = y
        while y < len(rows) and rows[y]:
            y += 1
        band = ink[start:y]
        colink = band.any(axis=0)
        cols = np.nonzero(colink)[0]
        left = int(cols.min())
        run = left
        while run < len(colink) and colink[run]:
            run += 1
        thin = run - left >= 10 and np.median(band[:, left:run].sum(axis=0)) <= 3
        arrow = left < arrow_w - 8 and thin  # an unbroken thin stroke of 10+ px from the left: a leader arrow
        if arrow:
            after = np.nonzero(colink[run:])[0]
            left = run + int(after.min()) if len(after) else left
        text = _ocr_text(img, (x0 + max(0, left - 1), y0 + start - 1, x0 + int(cols.max()) + 2, y0 + y + 1), 7)
        text = ARROW.sub("", text.replace("\u2014", "-")).strip()
        if text:
            out.append({"text": text, "y": y0 + (start + y) / 2, "x": x0 + left, "arrow": bool(arrow)})
    return out


def arrow_tip(img: Img, y_line: float, x_text: int, window: int = 160) -> tuple[int, float] | None:
    """Where the leader arrow of a comments line points: the row at the column's left edge reached by the
    straightest dark segment from the line's start; (y, fit 0..1)."""
    d = _dark(img.gray, 150)
    xa, xb = COLS["comm"] + 3, x_text - 3
    if xb - xa < 6:
        return None
    xs = np.arange(xa, xb + 1)
    best = None
    for yt in range(max(Y_TOP + 1, int(y_line) - window), min(Y_BOT - 1, int(y_line) + window) + 1):
        ys = np.rint(yt + (y_line - yt) * (xs - xa) / (xb - xa)).astype(int)
        sc = float((d[ys, xs] | d[ys - 1, xs] | d[ys + 1, xs]).mean())
        if best is None or sc > best[1] + 1e-9:
            best = (yt, sc)
    return best


def _lines(words: list[dict]) -> list[dict]:
    out: dict[tuple, dict] = {}
    for w in words:
        ln = out.setdefault(w["line"], {"words": [], "y": w["y"] + w["h"] / 2})
        ln["words"].append(w)
    res = []
    for ln in out.values():
        ws = sorted(ln["words"], key=lambda w: w["x"])
        res.append({"text": " ".join(w["text"] for w in ws), "y": ln["y"], "x": ws[0]["x"]})
    return sorted(res, key=lambda r: r["y"])


# ---------------------------------------------------------------- height scale

def height_scale(img: Img) -> tuple[float, float, list[tuple[float, float]], bool] | None:
    """(a, b) with cm = a + b * y from the axis labels; the labels used; True if the axis is broken (partial pit).

    The label at the bottom frame is 0 only when the pit reaches the ground: a partial pit's axis is broken
    (zigzag) and its 0 sits below the break, off the linear scale, so it is dropped as an outlier."""
    words = _ocr_words(img, (449, Y_TOP + 2, COLS["conn_l"] - 1, Y_BOT + 14), psm=6, whitelist="0123456789")
    pts = [(w["y"] + w["h"] / 2, float(w["text"])) for w in words if w["text"].isdigit() and w["h"] > 5]
    if len(pts) < 3:
        return None
    best = None
    for drop0 in (False, True):
        use = [p for p in pts if not (drop0 and p[1] == 0)]
        if len(use) < 3:
            continue
        y = np.array([p[0] for p in use])
        v = np.array([p[1] for p in use])
        for _ in range(3):  # drop OCR misreads: refit without the worst point while it is far off
            b, a = np.polyfit(y, v, 1)
            res = np.abs(a + b * y - v)
            k = int(res.argmax())
            if res[k] <= max(1.0, abs(b) * 3) or len(y) <= 3:
                break
            y, v = np.delete(y, k), np.delete(v, k)
        b, a = np.polyfit(y, v, 1)
        err = float(np.abs(a + b * y - v).max())
        if best is None or err < best[0] - 0.5:
            best = (err, float(a), float(b), list(zip(y.tolist(), v.tolist(), strict=True)), drop0)
    err, a, b, used, broken = best
    if err > max(1.0, abs(b) * 3) or len(used) < 3:
        return None
    return a, b, used, broken


# ---------------------------------------------------------------- boundaries

def table_lines(img: Img) -> list[int]:
    """y of the horizontal rules across the Form/Size/Moisture table (bottom frame included)."""
    d = _dark(img.gray)
    ys = [y for y in range(Y_TOP + 1, Y_BOT + 1)
          if d[y, COLS["form"] + 2:COLS["size"] - 1].mean() > 0.9 and d[y, COLS["moist"] + 2:COLS["dens"] - 1].mean() > 0.9]
    merged: list[int] = []
    for y in ys:
        if merged and y - merged[-1] <= 1:
            continue
        merged.append(y)
    return merged


def _connector_scores(img: Img, y_row: int, window: int = 160) -> tuple[np.ndarray, np.ndarray]:
    """For the table rule at ``y_row``: candidate heights y_true and how well a connector fits each.

    A connector is a short horizontal stub at y_true from the axis side (drawn to scale), then a straight
    slant up or down to the table rule at y_row (the table stretches thin layers). Candidates are the rows
    where a stub is drawn; the score is how dark the slant from (stub end, y_true) to (form, y_row) is."""
    d = _dark(img.gray, 150)
    stub = d[:, COLS["conn_l"] + 1] | d[:, COLS["conn_l"] + 3]
    x0, x1 = COLS["conn_l"] + 9, COLS["form"] - 1
    xs = np.arange(x0, x1 + 1)
    cand = np.array([y for y in range(max(Y_TOP + 1, y_row - window), min(Y_BOT - 1, y_row + window) + 1)
                     if stub[y]], dtype=int)
    if not len(cand):
        return np.array([y_row]), np.array([0.0])
    sc = np.empty(len(cand))
    for i, yt in enumerate(cand):
        ys = np.rint(yt + (y_row - yt) * (xs - (x0 - 1)) / (x1 + 1 - (x0 - 1))).astype(int)
        sc[i] = (d[ys, xs] | d[ys - 1, xs] | d[ys + 1, xs]).mean() - 1e-4 * abs(yt - y_row)
    return cand, sc


def connector_ends(img: Img, rules: list[int]) -> list[tuple[int, float]]:
    """Left ends of the connectors of all table rules but the bottom frame, kept in order (top to bottom): the
    best-scoring non-decreasing sequence (connectors can converge on nearly the same height; two boundaries
    less than a pixel apart, such as "113-112.9cm", share one row)."""
    cs = [_connector_scores(img, y) for y in rules]
    if not cs:
        return []
    # dynamic programme over rules: best total score with non-decreasing y_true
    prev_y, prev_best = cs[0][0], cs[0][1].copy()
    back = []
    for cand, sc in cs[1:]:
        order = np.argsort(prev_y)
        py, pb = prev_y[order], prev_best[order]
        runmax = np.maximum.accumulate(pb)
        runarg = np.array([order[int(np.argmax(pb[:k + 1]))] for k in range(len(pb))])
        idx = np.searchsorted(py, cand, side="right") - 1  # previous y not larger
        ok = idx >= 0
        best = np.full(len(cand), -1e9)
        arg = np.full(len(cand), -1)
        best[ok] = runmax[idx[ok]] + sc[ok]
        arg[ok] = runarg[idx[ok]]
        back.append(arg)
        prev_y, prev_best = cand, best
    k = int(np.argmax(prev_best))
    path = [k]
    for arg in reversed(back):
        k = int(arg[k])
        path.append(k)
    path.reverse()
    return [(int(cs[i][0][k]), float(cs[i][1][k])) for i, k in enumerate(path)]


# ---------------------------------------------------------------- hardness

def _bar_left(img: Img, y: int) -> int | None:
    """Left edge of the hardness bar on row y (None when the row has no bar). Scans left from the axis: blue
    pixels are bar; white pixels count towards a gap that ends the bar; anything else (the red temperature line,
    drawn half-transparent over the bar, dots, outlines, the watermark) neither extends nor ends it."""
    px = img.rgb[y]
    r, g, b = px[:, 0], px[:, 1], px[:, 2]
    bar = (b - r > 30) & (b - g > 30)  # the blue fill and its dark-blue outline
    white = px.min(axis=1) > 225
    gap, left = 0, None
    for x in range(COLS["axis"] - 1, COLS["plot_l"], -1):
        if bar[x]:
            left, gap = x, 0
        elif white[x]:
            gap += 1
            if gap > 4:
                break
    return left


DEFAULT_HARD_TICKS = [39, 111, 183, 255, 327, 399]  # x of I, K, P, 1F, 4F, F on the usual (even) scale


def hardness_ticks(img: Img) -> tuple[list[float], bool]:
    """x of the I, K, P, 1F, 4F, F tick marks along the plot's bottom edge (black, not the blue bar outlines);
    exports can use an even scale or a stretched one. (ticks, found)."""
    band = img.rgb[743:750, COLS["plot_l"] + 2:COLS["axis"] - 1]
    black = (band.max(axis=2) < 110) & (np.abs(band[..., 2] - band[..., 0]) < 40)
    xs = [COLS["plot_l"] + 2 + x for x in range(black.shape[1]) if black[:, x].sum() >= 5]
    ticks: list[float] = []
    for x in xs:
        if ticks and x - ticks[-1] <= 2:
            continue
        ticks.append(float(x))
    if len(ticks) == 6 and all(b - a > 15 for a, b in zip(ticks, ticks[1:], strict=False)):
        return ticks, True
    return [float(x) for x in DEFAULT_HARD_TICKS], False


def hardness_at(x_left: int | None, ticks: list[float] | None = None) -> tuple[str | None, float | None]:
    """Hand-hardness class at a bar's left edge, in thirds (F=1 ... I=6; "+" one third harder, "-" softer),
    interpolated between the tick marks (extrapolated past F with the F-4F spacing)."""
    if x_left is None:
        return None, None
    t = ticks or [float(x) for x in DEFAULT_HARD_TICKS]
    idx = [6.0, 5.0, 4.0, 3.0, 2.0, 1.0]  # I ... F, left to right
    if x_left >= t[-1]:
        v = 1 - (x_left - t[-1]) / (t[-1] - t[-2])
    elif x_left <= t[0]:
        v = 6 + (t[0] - x_left) / (t[1] - t[0])
    else:
        v = float(np.interp(x_left, t, idx))
    thirds = round(v * 3) / 3
    base = int(round(thirds))
    base = min(max(base, 1), 6)
    suffix = "+" if thirds > base + 0.1 else "-" if thirds < base - 0.1 else ""
    return HARD_NAMES[base] + suffix, v


def _no_hardness_band(img: Img, y0: int, y1: int) -> bool:
    """SnowPilot's 'No Hardness specified' band: a red-outlined white strip across the plot (a solid red line
    is a 'problematic layer' mark instead, drawn over a bar)."""
    rgb = img.rgb[max(Y_TOP + 1, y0):min(Y_BOT, y1 + 1), 60:440]
    red = ((rgb[..., 0] - rgb[..., 1]) > 80).mean(axis=1) > 0.5
    white = (rgb.min(axis=2) > 225).mean(axis=1) > 0.8
    return bool(red.any() and white.any())


# ---------------------------------------------------------------- grain glyphs

def form_units(img: Img, y0: int, y1: int) -> list[dict]:
    """The marks drawn in the Form cell between table rules y0 and y1, split into units left to right.

    A unit is a group of 8-connected components with no empty column between them; marks touching the cell's
    edges (rules, connector stubs) are dropped. Each unit: x, a binary bitmap and its exact key."""
    x0, x1 = COLS["form"] + 2, COLS["size"] - 1
    d = _dark(img.gray, 140)[y0 + 1:y1, x0:x1]
    comps = [c for c in _components(d) if len(c[0]) >= 3
             and not (c[1].min() == 0 or c[1].max() == d.shape[1] - 1 or c[0].min() == 0 or c[0].max() == d.shape[0] - 1)]
    comps.sort(key=lambda c: c[1].min())
    groups: list[list] = []
    for c in comps:
        if groups and c[1].min() <= max(g[1].max() for g in groups[-1]) + 1:
            groups[-1].append(c)
        else:
            groups.append([c])
    units = []
    for g in groups:
        ys, xs = np.concatenate([c[0] for c in g]), np.concatenate([c[1] for c in g])
        bm = np.zeros((np.ptp(ys) + 1, np.ptp(xs) + 1), int)
        bm[ys - ys.min(), xs - xs.min()] = 1
        units.append({"x": int(xs.min()), "y": int(ys.min()), "bitmap": bm.tolist(),
                      "key": f"{bm.shape[0]}x{bm.shape[1]}:" + hashlib.sha1(np.packbits(bm).tobytes()).hexdigest()[:10]})
    return units


def load_glyphs(path: Path = GLYPHS) -> list[dict]:
    """The Form-column glyph table, plus the Moisture letters (``kind`` "moisture")."""
    if not Path(path).exists():
        return []
    d = json.loads(Path(path).read_text())
    return (d["glyphs"] + [m | {"kind": "moisture"} for m in d.get("moisture", [])]
            + [c | {"kind": "size_char"} for c in d.get("size_chars", [])])


def read_moisture_cell(img: Img, box: tuple[int, int, int, int], glyphs: list[dict]) -> tuple[str | None, bool]:
    """Moisture letter(s) by matching each mark to the known letter bitmaps; (code, uncertain). A range such as
    "D-M" keeps its first letter (the schema holds one code)."""
    x0, y0, x1, y1 = box
    ink = _dark(img.gray[y0:y1, x0:x1], 140)
    comps = sorted(_components(ink), key=lambda c: c[1].min())
    if not comps:
        return None, False
    letters = [g for g in glyphs if g.get("kind") == "moisture"]
    out = ""
    for ys, xs in comps:
        bm = np.zeros((np.ptp(ys) + 1, np.ptp(xs) + 1), int)
        bm[ys - ys.min(), xs - xs.min()] = 1
        m = match_glyph(bm.tolist(), letters)
        if m is None:
            return None, True
        out += m["letter"]
    code = out[:1]
    return (code, False) if code in MOISTURE_CODES else (None, True)


def _hamming(a: np.ndarray, b: np.ndarray) -> float:
    if a.shape != b.shape:
        h, w = max(a.shape[0], b.shape[0]), max(a.shape[1], b.shape[1])
        if abs(a.shape[0] - b.shape[0]) > 2 or abs(a.shape[1] - b.shape[1]) > 2:
            return 1.0
        pa, pb = np.zeros((h, w), int), np.zeros((h, w), int)
        pa[:a.shape[0], :a.shape[1]], pb[:b.shape[0], :b.shape[1]] = a, b
        a, b = pa, pb
    return float((a != b).sum() / max(1, (a | b).sum()))


def match_glyph(bitmap: list, glyphs: list[dict], max_dist: float = 0.25) -> dict | None:
    if not bitmap:
        return None
    a = np.array(bitmap, int)
    best = min(((_hamming(a, np.array(g["bitmap"], int)), g) for g in glyphs), key=lambda t: t[0], default=None)
    if best is None or best[0] > max_dist:
        return None
    return best[1] | {"dist": best[0]}


def read_form_cell(units: list[dict], glyphs: list[dict]) -> dict:
    """Grain forms from a Form cell's units: ``P(S)`` = primary with secondary, ``Pr`` = rimed, two glyphs without
    parentheses = first is primary. Unknown or unmapped glyphs give an empty form listed as uncertain."""
    glyphs = [g for g in glyphs if g.get("kind") not in ("moisture", "size_char")]
    by_key = {g["key"]: g for g in glyphs}
    toks: list[dict] = []
    for u in units:
        g = by_key.get(u["key"]) or match_glyph(u["bitmap"], glyphs)
        if g is None:
            toks.append({"kind": "glyph", "grain_form": None, "name": "unknown glyph " + u["key"], "unknown": True})
        elif g["kind"] == "glyph_part" and toks and toks[-1].get("kind") == "glyph_part":
            continue  # the two dashes of a broken slash
        else:
            toks.append(g)
    out = {"grain_form": None, "grain_form_2": None, "seen": None, "uncertain": False, "rimed": False}
    if not toks:
        return out
    inside, prim, sec = False, [], []
    for t in toks:
        if t["kind"] == "paren_open":
            inside = True
        elif t["kind"] == "paren_close":
            inside = False
        elif t["kind"] == "suffix":
            out["rimed"] = True
        else:
            (sec if inside else prim).append(t)
    if len(prim) > 1 and not sec:
        prim, sec = prim[:1], prim[1:2]
    names = [t["name"] for t in prim[:1]] + ([f"({sec[0]['name']})"] if sec else [])
    out["seen"] = " ".join(names) or None
    if prim:
        out["grain_form"] = prim[0]["grain_form"]
        out["uncertain"] = prim[0]["grain_form"] is None
    if sec:
        out["grain_form_2"] = sec[0]["grain_form"]
        out["uncertain"] = out["uncertain"] or sec[0]["grain_form"] is None
    return out


# ---------------------------------------------------------------- text fields

def _stroke_run(cols: np.ndarray, rows: list[int]) -> int:
    """Length of a run of single-pixel columns all on the same row (a hyphen stroke)."""
    n = 0
    for c, r in zip(cols, rows, strict=True):
        if c != 1 or (n and r != rows[0]):
            break
        n += 1
    return n


def read_size_cell(img: Img, box: tuple[int, int, int, int], glyphs: list[dict] | None = None) -> str:
    """A grain-size cell ("1-2(0.3)"). Each mark is first matched to the known glyphs of the size font
    (``size_chars``, exact bitmaps); only when one is unknown (touching marks, another font) is the cell
    OCR'd. Tesseract sometimes drops the thin hyphen or the decimal point ("3-6" -> "36", "1.5" -> "15"); the cell's own marks say where they are (a hyphen is a short one-pixel stroke at
    mid-height, alone or touching a digit; a point is a speck on the baseline). When the text, less its hyphens
    and points, has exactly one character per other mark, the hyphens and points are put back at their places."""
    x0, y0, x1, y1 = box
    ink = _dark(img.gray[y0:y1, x0:x1], 160)
    comps = sorted(_components(ink), key=lambda c: c[1].min())
    if not comps:
        return ""
    base = max(int(c[0].max()) for c in comps)
    chars_t = [g for g in glyphs or [] if g.get("kind") == "size_char"]
    by_key = {g["key"]: g["char"] for g in chars_t}
    exact: list[str] | None = []
    seq: list[str] = []  # "c" = a character, "-" = a hyphen, "." = a point
    for ys, xs in comps:
        h, w = int(np.ptp(ys)) + 1, int(np.ptp(xs)) + 1
        if h <= 2 and 2 <= w <= 6 and base - ys.max() >= 2:
            seq.append("-")
            if exact is not None:
                exact.append("-")
            continue
        if h <= 2 and w <= 2 and base - ys.max() <= 1:
            seq.append(".")
            if exact is not None:
                exact.append(".")
            continue
        m = np.zeros((h, w), int)
        m[ys - ys.min(), xs - xs.min()] = 1
        if exact is not None:  # a known glyph of the size font, matched exactly (marks that touch are unknown)
            key = f"{m.shape[0]}x{m.shape[1]}:" + hashlib.sha1(np.packbits(m).tobytes()).hexdigest()[:10]
            ch = by_key.get(key)
            exact = exact + [ch] if ch else None
        cnt = m.sum(axis=0)
        first = [int(np.argmax(m[:, j])) if cnt[j] else -1 for j in range(w)]
        right = _stroke_run(cnt[::-1], first[::-1])
        left = _stroke_run(cnt, first)
        y0 = int(ys.min())
        lead = left >= 2 and 2 <= first[0] + y0 and base - (first[0] + y0) >= 2
        trail = right >= 2 and 2 <= first[-1] + y0 and base - (first[-1] + y0) >= 2
        seq += (["-"] if lead else []) + ["c"] + (["-"] if trail else [])
    if exact:
        return "".join(exact)
    text = _ocr_text(img, box, 7, "0123456789.-()")
    if not text:
        return text
    core = [ch for ch in text if ch not in "-."]
    if len(core) != seq.count("c"):
        return text
    out = []
    for t in seq:
        out.append(t if t in "-." else core.pop(0))
    return "".join(out)


SIZE_RE = re.compile(r"^\s*([\d.]+)(?:\s*-\s*([\d.]+))?\s*(?:\(\s*([\d.]+)(?:\s*-\s*([\d.]+))?\s*\))?\s*$")


def repair_size(s: str) -> tuple[str, bool]:
    """Put back a lost point or hyphen where the digits cannot be right as read; (text, guessed).

    "05" -> "0.5" and "1-15" / "2(25)" -> "1-1.5" / "2(2.5)" (a size range never jumps from x to 1x when the
    next digit is the same) are safe; a lone two-digit size over 20 mm ("36") is read as a range ("3-6") and
    flagged as a guess."""
    guessed = False
    s = re.sub(r"(?<![\d.])0(\d)", r"0.\1", s)

    def same_start(m: re.Match) -> str:
        a, b = m.group(1), m.group(3)
        return f"{a}{m.group(2)}{b[0]}.{b[1]}" if b[0] == a and b[1] in "05" else m.group(0)

    s = re.sub(r"(?<![\d.])(\d)([-(])(\d\d)(?![\d.])", same_start, s)
    m2 = re.fullmatch(r"(\d\.\d)(\d{1,2})", s)
    if m2 and float(m2.group(2)) > float(m2.group(1)):
        return f"{m2.group(1)}-{m2.group(2)}", True
    m = re.fullmatch(r"(\d)(\d)", s)
    if m and int(s) > 20:
        s = f"{m.group(1)}-{m.group(2)}" if m.group(1) < m.group(2) else f"{m.group(1)}.{m.group(2)}"
        guessed = True
    return s, guessed


def parse_size(s: str) -> tuple[list[float] | None, list[float] | None]:
    m = SIZE_RE.match(s.replace(" ", ""))
    if not m:
        return None, None
    try:
        main = [float(m.group(1))] + ([float(m.group(2))] if m.group(2) else [])
        sec = ([float(m.group(3))] + ([float(m.group(4))] if m.group(4) else [])) if m.group(3) else None
    except ValueError:
        return None, None
    return main, sec


TEST_RE = re.compile(r"(?P<res>ECT(?:PV|P|N|X)?\s*\d*|CTV|CTN|DTN|CT\s*\d+|PST\s*[\d/]+\s*\(?\w*\)?|RB\s*\d|DT\s*\d*|"
                     r"SB\s*\w*|STV|STN|ST\s*\d*)(?:\s*,?\s*(?P<fc>SP|SC|RP|PC|BRK|SDN|RES|Q[123]|END|SF|ARR))?"
                     r"(?:\s*@\s*(?P<h>[\d.]+)\s*c\w{0,2}m?)?")


def clean_test_text(line: str) -> str:
    """Undo tesseract's usual slips in test codes: "CIN" -> "CTN", "CTS" -> "CT5", junk before the code."""
    t = line.replace("\u2014", "-").strip()
    t = re.sub(r"^\W*[a-z]{1,2}\s+(?=(?:EC|C)[TIl1])", "", t)
    t = re.sub(r"^[^A-Z0-9]?[A-Z]?(?=ECT)", "", t)
    t = re.sub(r"^(EC|C)[Il1](?=[A-Z0-9])", r"\1T", t)
    m = re.match(r"^(ECT[PN]?|CT|DT|ST)([0-9SOoBlI]{1,2})(?=\W|$)", t)
    if m:
        digits = m.group(2).translate(str.maketrans("SOoBlI", "500811"))
        t = m.group(1) + digits + t[m.end():]
    # "@8icm" -> "@81cm": letters that stand for digits in the height
    t = re.sub(r"@\s*([\dilIoO.]*\d[\dilIoO.]*)(?=\s*cm)",
               lambda h: "@" + h.group(1).translate(str.maketrans("ilIoO", "11100")), t)
    return t


def parse_test(line: str) -> dict | None:
    t = clean_test_text(line)
    m = TEST_RE.search(t)
    if not m or "@" not in t and not t.upper().startswith(("ECT", "CT", "PST", "RB", "DT", "SB")):
        return None
    res = re.sub(r"\s+", "", m.group("res"))
    typ = re.match(r"ECT|CT|PST|RB|DT|SB|ST", res)
    score = re.search(r"(\d+)", res) if typ and typ.group(0) in ("ECT", "CT", "DT", "ST") else None
    no_fracture = res in ("ECTX", "CTN", "STN") or res.startswith("ECTN") and not score
    return {"raw": t, "type": typ.group(0) if typ else None, "result": res,
            "score": float(score.group(1)) if score else None, "fracture_character": m.group("fc"),
            "shear_quality": m.group("fc") if m.group("fc") and m.group("fc").startswith("Q") else None,
            "height_cm": None if no_fracture or not m.group("h") else float(m.group("h")),
            "layer_date_tag": None, "comment": None}


def parse_header(text: str) -> dict:
    h: dict = {}
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})\s*-\s*(\d{1,2}):(\d{2})", text)
    if m:
        h["date_local"] = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
        h["time_local"] = f"{int(m.group(4)):02d}:{m.group(5)}"
    for key, pat, conv in [("hs_cm", r"HS:\s*(\d+)", float),
                           ("aspect", r"Aspect:\s*([NESW]{1,3})\b", str), ("slope_deg", r"Slope Angle:\s*(\d+)", float),
                           ("air_temp_c", r"Air Temperature:\s*(-?[\d.]+)", float),
                           ("sky", r"Sky Cover:\s*([A-Z]{3})", str), ("foot_pen_cm", r"PF:\s*(\d+)", float),
                           ("ski_pen_cm", r"PS:\s*(\d+)", float), ("precipitation", r"Precipitation:\s*(\S+)", str)]:
        m = re.search(pat, text)
        if m:
            try:
                h[key] = conv(m.group(1))
            except ValueError:
                pass
    m = re.search(r"Elevation:\s*([\d,]+)\s*(m|ft)?", text)
    if m:
        v = float(m.group(1).replace(",", ""))
        h["elevation_m"] = round(v * 0.3048) if m.group(2) == "ft" else v
    m = re.search(r"Aspect:\s*(\d{1,3})\s*[°o]?", text)
    if "aspect" not in h and m and int(m.group(1)) <= 360:
        names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
        h["aspect"] = names[int((int(m.group(1)) % 360 + 22.5) // 45) % 8]
    m = re.search(r"Co-ord:\s*([\d.]+)\s*N,\s*(-?[\d.]+)\s*W", text)
    if m:
        h["lat"], lon = float(m.group(1)), float(m.group(2))
        h["lon"] = lon if lon < 0 else -lon
    else:
        from snowagent.obs.observed import utm_text_to_latlon

        m = re.search(r"Co-ord:\s*(\d{1,2}[A-Z]\s+\d+\s*[EW]\s+\d+\s*N)", text)
        ll = utm_text_to_latlon(m.group(1)) if m else None
        if ll:
            h["lat"], h["lon"] = ll
    m = re.search(r"Wind:\s*([^\n]+)", text)
    if m:
        h["wind"] = m.group(1).strip()
    return h


# ---------------------------------------------------------------- temperatures

def temperatures(img: Img, cm_of_y) -> list[dict]:
    """Red dots of the temperature profile, with the top axis (OCR) for degrees."""
    words = _ocr_words(img, (COLS["plot_l"] - 6, 112, COLS["axis"] + 8, Y_TOP - 2), psm=6, whitelist="-0123456789")
    pts = []
    for w in words:
        try:
            pts.append((w["x"] + w["w"] / 2, float(w["text"])))
        except ValueError:
            continue
    pts = [p for p in pts if -60 < p[1] <= 0]
    if len(pts) < 3:
        return []
    x = np.array([p[0] for p in pts])
    v = np.array([p[1] for p in pts])
    b, a = np.polyfit(x, v, 1)
    if np.abs(a + b * x - v).max() > 0.6:
        return []
    r, g, bl = img.rgb[..., 0], img.rgb[..., 1], img.rgb[..., 2]
    red = (r > 150) & (g < 80) & (bl < 80)
    red[:Y_TOP + 1] = False
    red[Y_BOT:] = False
    red[:, :COLS["plot_l"] + 1] = False
    red[:, COLS["axis"]:] = False
    out = []
    for ys, xs in _components(red):
        if not 20 <= len(ys) <= 80 or np.ptp(xs) > 9 or np.ptp(ys) > 9:  # dots only, not the line or red bands
            continue
        out.append({"height_cm": round(float(cm_of_y(ys.mean())), 1), "t_c": round(float(a + b * xs.mean()), 1)})
    return sorted(out, key=lambda t: -t["height_cm"])


def _components(mask: np.ndarray) -> list[tuple[np.ndarray, np.ndarray]]:
    """8-connected components of a sparse mask (simple flood fill; the masks here hold a few hundred pixels)."""
    todo = set(zip(*np.nonzero(mask), strict=True))
    comps = []
    while todo:
        stack = [todo.pop()]
        pix = []
        while stack:
            y, x = stack.pop()
            pix.append((y, x))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    q = (y + dy, x + dx)
                    if q in todo:
                        todo.remove(q)
                        stack.append(q)
        comps.append((np.array([p[0] for p in pix]), np.array([p[1] for p in pix])))
    return comps


# ---------------------------------------------------------------- the reader

def read_chart(data: bytes | Path, glyphs: list[dict] | None = None, source: str = "",
               record_id: str = "") -> dict:
    """Read one chart. Returns a transcription-1-shaped dict plus a ``reader`` block (checks and failures)."""
    img = Img.load(data)
    raw = data if isinstance(data, bytes | bytearray) else Path(data).read_bytes()
    glyphs = load_glyphs() if glyphs is None else glyphs
    rec: dict = {"schema_version": "transcription-1", "record_id": record_id, "source_file": source,
                 "source_sha256": hashlib.sha256(raw).hexdigest(), "source_format": "snowpilot",
                 "transcriber": {"method": READER, "agent": READER, "reviewed": False, "reviewer": None},
                 "readable": False, "unreadable_reason": None, "is_snow_profile": True, "header": {},
                 "height_reference": "height_above_ground", "layers": [], "temperatures": [], "tests": [],
                 "confidence": "low", "transcriber_notes": None,
                 "reader": {"version": READER, "checks": {}, "problems": [], "glyph_keys": []}}
    rd = rec["reader"]
    if not is_snowpilot_chart(img):
        rec["is_snow_profile"] = False
        rec["unreadable_reason"] = "not a SnowPilot chart export (size or layout differs)"
        return rec
    if not have_ocr():
        rec["unreadable_reason"] = "tesseract not installed: the height axis cannot be read"
        return rec
    sc = height_scale(img)
    if sc is None:
        rec["unreadable_reason"] = "height axis labels not read"
        return rec
    a, b, used, broken = sc
    broken = broken or (b < 0 and a + b * Y_BOT > 3)  # the scale does not reach 0 at the frame: axis break
    rd["checks"]["axis_labels"] = len(used)
    if b > 0:  # values grow downward: depth axis
        rec["height_reference"] = "depth_from_surface"

    def cm(y: float) -> float:
        return a + b * y

    # header (observer column 193..440 on the first line is skipped)
    words = [w for w in _ocr_words(img, (0, 0, SIZE[0], 108), psm=6, scale=2)
             if not (190 <= w["x"] < 440 and w["y"] < 20)]
    htext = "\n".join(ln["text"] for ln in _lines(words))
    head = parse_header(htext)
    site = [ln for ln in _lines([w for w in words if w["x"] < 190 and w["y"] < 20])]
    head["site_name_as_written"] = site[0]["text"] if site else None
    notes_words = [w for w in words if w["x"] >= 675 and w["y"] > 18]
    layer_notes = [ln["text"] for ln in _lines(notes_words)]
    rec["header"] = head

    hticks, found = hardness_ticks(img)
    if not found:
        rd["problems"].append("hardness tick marks not found; the usual even scale assumed")
    rd["checks"]["hardness_ticks"] = hticks
    tl = table_lines(img)
    if len(tl) < 2:
        rec["unreadable_reason"] = "layer table rules not found"
        return rec
    rows = list(zip(tl[:-1], tl[1:], strict=True))
    ends = connector_ends(img, tl[:-1]) + [(Y_BOT, 1.0)]
    weak = [i for i, e in enumerate(ends) if e[1] < 0.85]
    if weak:
        rd["problems"].append(f"connector lines unclear at {len(weak)} rules")
    surface_row = (Y_TOP + 1, tl[0]) if tl[0] - Y_TOP > 8 else None
    if broken:  # the bottom row of a partial pit is the unobserved part below the axis break
        rows = rows[:-1]
        head["profile_depth_cm"] = None
    comm_lines = _text_lines(img, (COLS["comm"] + 2, Y_TOP + 2, COLS["right"] - 1, Y_BOT - 1))
    dd = _dark(img.gray)
    own_density_rules = any(dd[y, COLS["dens"] + 2:COLS["comm"] - 1].mean() > 0.9 for y in range(Y_TOP + 2, Y_BOT - 1)
                            if all(abs(y - t) > 1 for t in tl))
    if own_density_rules:  # densities measured in their own layers: not tied to the table rows, not read
        rd["problems"].append("density column has its own layers; densities not read")
    layers = []
    for i, (y0, y1) in enumerate(rows):
        t_top, t_bot = ends[i][0], ends[i + 1][0] if i + 1 < len(ends) else Y_BOT
        top, bot = round(cm(t_top), 1), round(cm(t_bot), 1)
        unc: list[str] = []
        # hardness from the bar, sampled just inside the layer's top and bottom
        if t_bot - t_top >= 7:
            off = min(4, (t_bot - t_top) // 3)
            hx_top, hx_bot = _bar_left(img, t_top + off), _bar_left(img, t_bot - off)
        else:  # a thin layer: its bar is the row in its range that differs most from the bars just outside it
            out = [v for v in (_bar_left(img, max(Y_TOP + 1, t_top - 3)), _bar_left(img, min(Y_BOT - 1, t_bot + 3)))
                   if v is not None]
            cands = [_bar_left(img, y) for y in range(max(Y_TOP + 1, t_top - 1), min(Y_BOT - 1, t_bot + 1) + 1)]
            cands = [v for v in cands if v is not None]
            hx_top = max(cands, key=lambda v: min((abs(v - o) for o in out), default=0)) if cands else None
            hx_bot = hx_top
        if _no_hardness_band(img, t_top - 1, t_bot + 1) and t_bot - t_top < 12:
            hx_top = hx_bot = None
        h_top, v_top = hardness_at(hx_top, hticks)
        h_bot, v_bot = hardness_at(hx_bot, hticks)
        if h_top is None and not _no_hardness_band(img, t_top - 1, t_bot + 1) and t_bot - t_top >= 3:
            unc.append("hardness")
        hard_bottom = h_bot if h_bot and v_top is not None and abs(v_bot - v_top) > 0.2 else None
        cell = read_form_cell(form_units(img, y0, y1), glyphs)
        g1, g2, seen = cell["grain_form"], cell["grain_form_2"], cell["seen"]
        if cell["uncertain"]:
            unc.append("grain_form")
            rd["glyph_keys"].append({"layer": i, "seen": seen})
        size_txt = read_size_cell(img, (COLS["size"] + 2, y0 + 2, COLS["moist"] - 1, y1 - 1), glyphs)
        size_txt, size_guess = repair_size(size_txt) if size_txt else ("", False)
        size, size2 = parse_size(size_txt) if size_txt else (None, None)
        if size_txt and size is None or size_guess:
            unc.append("grain_size_mm")
        moist, m_unc = read_moisture_cell(img, (COLS["moist"] + 2, y0 + 2, COLS["dens"] - 1, y1 - 1), glyphs)
        if m_unc:
            unc.append("moisture")
        dens = None
        if not own_density_rules:
            dens_txt = _ocr_text(img, (COLS["dens"] + 2, y0 + 2, COLS["comm"] - 1, y1 - 1), 7, "0123456789")
            dens = float(dens_txt) if dens_txt.isdigit() and 20 <= float(dens_txt) <= 917 else None
        layers.append({"top_cm": top, "bottom_cm": bot, "grain_form": g1, "grain_form_2": g2,
                       "grain_symbol_as_seen": seen, "grain_size_mm": size, "grain_size_2_mm": size2,
                       "hardness": h_top, "hardness_bottom": hard_bottom, "moisture": moist,
                       "density_kg_m3": dens, "date_tag": None, "comment": "rimed" if cell["rimed"] else None,
                       "uncertain_fields": unc})
    if rec["height_reference"] == "depth_from_surface":
        layers = sorted(layers, key=lambda ly: ly["top_cm"])
    rec["layers"] = layers
    if surface_row:
        m = read_form_cell(form_units(img, *surface_row), glyphs)
        sz = _ocr_text(img, (COLS["size"] + 2, surface_row[0] + 2, COLS["moist"] - 1, surface_row[1] - 1), 7,
                       "0123456789.-()")
        head["notes"] = "surface: " + (m["seen"] or "?") + (f" / {sz} mm" if sz else "")
    tests, comments = [], []
    for ln in comm_lines:
        tst = parse_test(ln["text"])
        if tst and tst["result"] and re.match(r"^(ECT|CT|PST|RB|DT|SB|ST)", tst["result"]):
            no_fracture = tst["result"] in ("ECTX", "CTN", "CTV", "STN", "STV", "DTN", "ECTN")
            tip = arrow_tip(img, ln["y"], int(ln["x"])) if ln.get("arrow") and not no_fracture else None
            if tip and tip[1] >= 0.9:
                h_arrow = round(cm(tip[0]))
                if tst["height_cm"] is None:
                    tst["height_cm"] = float(h_arrow)
                    tst["comment"] = "height from the leader arrow (text unreadable)"
                elif abs(tst["height_cm"] - h_arrow) > 3:
                    rd["problems"].append(f"test '{tst['raw']}': text height {tst['height_cm']:g} cm, arrow points "
                                          f"at {h_arrow} cm; arrow used")
                    tst["height_cm"] = float(h_arrow)
            tests.append(tst)
        else:
            comments.append(ln["text"])
    rec["tests"] = tests
    kept = []
    for c in comments:  # "190-189cm: Jan 24 Surface hoar" -> that layer's comment (and date tag if it names a date)
        m = re.match(r"^([\d.]+)\s*-\s*([\d.]+)\s*cm\s*:\s*(.+)$", c)
        ly = None
        if m:
            try:
                top, bot = float(m.group(1)), float(m.group(2))
            except ValueError:
                top = bot = None
            if top is not None:
                ly = min(layers, key=lambda L: abs(L["top_cm"] - top) + abs(L["bottom_cm"] - bot), default=None)
                if ly is not None and abs(ly["top_cm"] - top) + abs(ly["bottom_cm"] - bot) > 3:
                    ly = None
        if ly is None:
            kept.append(c)
            continue
        text = m.group(3).strip()
        ly["comment"] = "; ".join(x for x in (ly["comment"], text) if x)
        if re.search(r"\b(Jan|Feb|Mar|Apr|May|Oct|Nov|Dec)[a-z]*\.?\s*\d", text, re.I):
            ly["date_tag"] = text
    comments = kept
    note_bits = []
    if layer_notes and not any(ly["comment"] for ly in layers):  # the header copy of the layer comments
        note_bits.append("layer notes: " + " | ".join(layer_notes))
    if comments:
        note_bits.append("comments: " + " | ".join(comments))
    rec["transcriber_notes"] = "; ".join(note_bits) or None
    try:
        rec["temperatures"] = temperatures(img, cm)
    except Exception as exc:  # pragma: no cover - temperatures are optional
        rd["problems"].append(f"temperatures not read: {exc}")
    hs = head.get("hs_cm")
    if rec["height_reference"] == "depth_from_surface" and hs is not None and abs(cm(Y_BOT) - hs) <= 2:
        # a depth axis that reaches the ground: give heights above ground like the other charts
        def to_h(v: float | None) -> float | None:
            return None if v is None else round(hs - v, 1)

        for ly in layers:
            ly["top_cm"], ly["bottom_cm"] = to_h(ly["top_cm"]), to_h(ly["bottom_cm"])
        for tst in tests:
            tst["height_cm"] = to_h(tst["height_cm"])
        rec["temperatures"] = [t | {"height_cm": to_h(t["height_cm"])} for t in rec["temperatures"]]
        rec["height_reference"] = "height_above_ground"
        rd["checks"]["depth_axis_converted"] = True
    # checks
    if layers and hs is not None and rec["height_reference"] == "height_above_ground":
        rd["checks"]["top_vs_hs_cm"] = round(layers[0]["top_cm"] - hs, 1)
        if abs(layers[0]["top_cm"] - hs) > 2:
            rd["problems"].append(f"top of layers {layers[0]['top_cm']} cm vs HS {hs} cm")
    if broken and layers:
        head["profile_depth_cm"] = round((hs or layers[0]["top_cm"]) - layers[-1]["bottom_cm"], 1)
    n_unc = sum(len(ly["uncertain_fields"]) for ly in layers)
    rec["readable"] = bool(layers)
    rec["confidence"] = "high" if not rd["problems"] and n_unc == 0 else "medium" if len(rd["problems"]) <= 1 else "low"
    return rec
