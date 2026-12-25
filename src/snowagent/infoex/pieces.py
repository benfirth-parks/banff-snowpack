"""Do the records favour the pieces proposed for the next frozen model? (ADR-866)

The pieces (new-snow density, eight rules, grain blend, layer cuts) were judged on pits only. Here the same past winters, already run in
every combination from public weather (``freeze-pieces.json``), are compared with the vault's weak layers and snow depths. Nothing is
trained and no model runs here. The answer is written in the vault and shown only with ``--show``.

Two versions are always compared on the same winters and the same records. The range comes from redrawing whole winters. As a control, each
comparison is repeated with every other winter's records put on this winter's dates, and what those give is taken off: a version that draws fewer
layers loses against any records, right or wrong, and that says nothing about which layers are real.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from collections.abc import Callable
from pathlib import Path

import numpy as np

from snowagent.infoex import train as T
from snowagent.infoex.guard import VaultError

FORMAT = 1
FILE = "freeze-pieces.json"
SEED = 866
DRAWS = 1000
MARK = 1.0  # smallest gain (points of 100) that counts, set on invented records before the real ones were read
MIN_WINTERS = 5
FULL, SITE = "HEBC", "E"
STORED = "stored"  # the rebuild and the stored trainings together, each on winters hidden from it
PIECES = {"H": "New-snow density (Hedstrom)", "E": "Eight rules", "B": "Grain blend", "C": "New layer cuts"}

Runs = dict[tuple[str, str], dict]


def load(f: Path) -> dict[str, dict[str, Runs]]:
    """Base -> version -> (plot, winter) -> its weak layers and daily depths."""
    if not f.is_file():
        raise VaultError(f"No freeze pieces file at {f}.")
    d = json.loads(f.read_text())
    if d.get("format") != FORMAT:
        raise VaultError("This freeze pieces file is for another version of the tools. Update them first.")
    late = sorted({s for _, s in d["seasons"].values() if s > T.LAST_OPEN})
    if late:
        raise VaultError(f"The freeze pieces file holds winters that must stay out: {', '.join(late)}.")
    day = dt.date.fromisoformat

    def run(r: dict) -> dict:
        d0 = day(r["from"])
        return {"layers": [(day(b), k) for b, k in r["layers"]],
                "hs": {d0 + dt.timedelta(days=i): float(z) for i, z in enumerate(r["hs"]) if z is not None}}

    return {b: {v: {tuple(d["seasons"][n]): run(r) for n, r in rs.items()} for v, rs in vs.items()} for b, vs in d["runs"].items()}


# ------------------------------------------------------------------------------------------------ one version's score

class Tally:
    """One version against the records, kept per winter so that winters can be redrawn quickly. For one model ``score`` is the training's own
    score against the records (``train.record_score``; a test checks it). Several models that ran the same version share each plot-winter's
    weight equally, so a winter counts the same however many models have it."""

    def __init__(self, models: list[Runs], obs: T.Observed, winters: list[str]):
        self.n = np.zeros((len(winters), 4))  # found, recorded, model layers a record names, model layers
        rows: dict[str, list] = {}
        for (plot, season), r in (kr for m in models for kr in m.items()):
            if season not in winters:
                continue
            i, share = winters.index(season), 1.0 / sum((plot, season) in m for m in models)
            if rec := obs.layers.get((plot, season)):
                self.n[i] += share * np.array(_count(rec, r["layers"]))
            rows.setdefault(plot, []).extend((i, z, r["hs"][d], share) for d, z in obs.depth.get((plot, season), {}).items() if d in r["hs"])
        self.depth = [(a[:, 0].astype(int), *a[:, 1:].T) for a in (np.array(x, float) for x in rows.values() if x)]

    def parts(self, w: np.ndarray) -> tuple[float | None, float | None]:
        got, seen, backed, made = w @ self.n
        layers = None
        if seen:
            r, p = got / seen, backed / made if made else 0.0
            layers = 0.0 if r + p == 0 else 2 * r * p / (r + p)
        vals = []
        for i, obs, mod, share in self.depth:
            k = w[i] * share
            so, sm = k @ obs, k @ mod
            if so > 0:
                vals.append((max(0.0, 1.0 - k @ np.abs((so / sm if sm > 0 else 0.0) * mod - obs) / so), k.sum()))
        return layers, sum(v * n for v, n in vals) / sum(n for _, n in vals) if vals else None

    def score(self, w: np.ndarray) -> float | None:
        layers, depth = self.parts(w)
        p = [(v, s) for v, s in ((layers, T.LAYER_SHARE), (depth, 1 - T.LAYER_SHARE)) if v is not None]
        return 100.0 * sum(v * s for v, s in p) / sum(s for _, s in p) if p else None


def _count(rec: list, mod: list) -> tuple[float, int, int, int]:
    got = 0.0
    for d, fam in rec:
        near = [k for b, k in mod if abs((b - d).days) <= T.TOL_DAYS]
        got += 0.0 if not near else 1.0 if fam is None or fam in near else 0.5
    return got, len(rec), sum(any(abs((b - d).days) <= T.TOL_DAYS for d, _ in rec) for b, _ in mod), len(mod)


def _moved(d: dt.date, years: int) -> dt.date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return dt.date(d.year + years, 2, 28)


def wrong_winters(obs: T.Observed, winters: list[str]) -> list[T.Observed]:
    """The records with every winter given another winter's, on this winter's dates: one set per step round the winters."""
    out = []
    for step in range(1, len(winters)):
        take = {w: winters[(i + step) % len(winters)] for i, w in enumerate(winters)}
        lay, dep = {}, {}
        for plot in {p for p, _ in (*obs.layers, *obs.depth)}:
            for w, src in take.items():
                y = int(w[:4]) - int(src[:4])
                if (plot, src) in obs.layers:
                    lay[(plot, w)] = [(_moved(d, y), f) for d, f in obs.layers[(plot, src)]]
                if (plot, src) in obs.depth:
                    dep[(plot, w)] = {_moved(d, y): z for d, z in obs.depth[(plot, src)].items()}
        out.append(T.Observed(lay, dep))
    return out


# ---------------------------------------------------------------------------------------------------- the comparisons

def comparisons(runs: dict) -> list[dict]:
    """What is compared with what: ``pairs`` of (with, without), each (base, version); several pairs are averaged. The rows that matter
    use every stored model; the pieces alone were run on the rebuild only."""
    def c(key: str, name: str, *pairs) -> dict:
        return {"key": key, "name": name, "pairs": list(pairs)}

    out = [c("set", "All the pieces, against today's site rules", ((STORED, FULL), (STORED, SITE)))]
    for p, name in PIECES.items():
        out.append(c(f"in-{p}", name, ((STORED, FULL), (STORED, FULL.replace(p, "")))))
    out.append(c("alone-E", PIECES["E"], (("rebuild", "E"), ("rebuild", ""))))
    for p in "HBC":
        out.append(c(f"alone-{p}", PIECES[p], (("rebuild", "".join(x for x in FULL if x in p + "E")), ("rebuild", "E"))))
    out.append(c("site", "All the pieces on today's site model", (("site", FULL), ("site", SITE))))
    blocks = sorted(b[5:] for b in runs if b.startswith("pick-"))
    out.append(c("pick", "Banff published pick, against today's way of choosing", *(((f"pick-{b}", FULL), (f"today-{b}", FULL)) for b in blocks)))
    return out


def _mean_gap(pairs: list, scores: dict) -> np.ndarray:
    """With minus without, one value per draw, averaged over the pairs that have one (NaN where none has)."""
    d = np.array([scores[a] - scores[b] for a, b in pairs])
    n = np.isfinite(d).sum(0)
    return np.where(n > 0, np.nansum(d, 0) / np.maximum(n, 1), np.nan)


def verdict(net: float | None, rng: list[float] | None) -> str:
    if net is None or rng is None:
        return "no answer"
    if net >= MARK and rng[0] > 0:
        return "for"
    return "against" if net <= -MARK and rng[1] < 0 else "can't tell"


def compare(runs: dict, obs: T.Observed, draws: int = DRAWS) -> dict:
    """Every comparison, on the same redrawn winters. The net gain is the gain less what the wrong winters' records give."""
    have = {s for vs in runs.values() for r in vs.values() for _, s in r}
    winters = sorted(obs.winters() & have)
    layered = sorted({s for (_, s), v in obs.layers.items() if v} & have)
    res = {"mark": MARK, "winters": len(winters), "winters_with_layers": len(layered), "rows": []}
    if len(layered) < MIN_WINTERS:
        return res | {"answer": "no answer"}
    comps, n = comparisons(runs), len(winters)

    def models(base: str, version: str) -> list[Runs]:
        bases = [b for b in runs if b == "rebuild" or b.startswith("run-")] if base == STORED else [base]
        return [runs[b][version] for b in bases]

    need = sorted({x for c in comps for pair in c["pairs"] for x in pair})
    rng = np.random.default_rng(SEED)
    # the winters as they are, each winter alone, then the redrawn sets
    w = np.array([np.ones(n), *np.eye(n), *(np.bincount(rng.integers(0, n, n), minlength=n) for _ in range(draws))], float)

    def scores(o: T.Observed, part: int | None = None, rows: slice = slice(None)) -> dict:
        def one(t: Tally, x: np.ndarray) -> float:
            v = t.score(x) if part is None else t.parts(x)[part]
            return np.nan if v is None else v if part is None else 100.0 * v

        return {(b, v): np.array([one(t, x) for x in w[rows]]) for b, v in need for t in (Tally(models(b, v), o, winters),)}

    def num(x: float) -> float | None:
        return float(x) if np.isfinite(x) else None

    real, wrong = scores(obs), [scores(o) for o in wrong_winters(obs, winters)]
    parts = [scores(obs, i, slice(0, 1)) for i in (0, 1)]
    for c in comps:
        g = _mean_gap(c["pairs"], real)
        alt = np.array([_mean_gap(c["pairs"], x) for x in wrong])
        k = np.isfinite(alt).sum(0)
        ctl = np.where(k > 0, np.nansum(alt, 0) / np.maximum(k, 1), np.nan)
        net = g - ctl
        boot = net[1 + n:][np.isfinite(net[1 + n:])]
        span = [float(x) for x in np.percentile(boot, [5, 95])] if len(boot) and np.isfinite(net[0]) else None
        single = net[1:1 + n][np.isfinite(net[1:1 + n])]
        res["rows"].append({"key": c["key"], "name": c["name"], "net": num(net[0]), "range_90": span, "gain": num(g[0]), "wrong_winter": num(ctl[0]),
                            "layers": num(_mean_gap(c["pairs"], parts[0])[0]), "depth": num(_mean_gap(c["pairs"], parts[1])[0]),
                            "ahead": int((single > 0).sum()), "winters": len(single), "reading": verdict(num(net[0]), span)})
    return res | {"answer": res["rows"][0]["reading"]}


# --------------------------------------------------------------------------------------------------------- the answer

ANSWER = {
    "for": "**Your records favour the freeze pieces.** With all of them on, the model fits your weak layers and snow depths better.",
    "against": "**Your records speak against the freeze pieces.** With all of them on, the model fits your weak layers and snow depths worse.",
    "can't tell": "**Your records can't tell.** Any difference the pieces make is too small or too uneven to see. This is not a vote against them.",
    "no answer": "**No answer.** Too few winters have dated weak layers that could be matched to a plot."}
SECTIONS = [("The set (this row decides)", ("set",)), ("Each piece: the full set with it, against the full set without it", tuple(f"in-{p}" for p in PIECES)),
            ("Each piece alone: rules on the plain model, the others on top of the rules", ("alone-E", "alone-H", "alone-B", "alone-C")),
            ("Other checks", ("site", "pick"))]


def markdown(s: dict) -> str:
    def n(x: float | None) -> str:
        return "-" if x is None else f"{x:+.1f}"

    out = ["# Do your records favour the freeze pieces?", "", "Research and decision support only, not an avalanche forecast.", "", ANSWER[s["answer"]], ""]
    if not s["rows"]:
        return "\n".join(out)
    by = {r["key"]: r for r in s["rows"]}
    for title, keys in SECTIONS:
        out += [f"## {title}", "", "| | Net gain | 90% range | Before the correction | Weak layers | Snow depth | Wrong winters | Winters better | Reading |", "|---|---|---|---|---|---|---|---|---|"]
        for r in (by[k] for k in keys):
            span = "-" if r["range_90"] is None else f"{n(r['range_90'][0])} to {n(r['range_90'][1])}"
            out.append(f"| {r['name']} | {n(r['net'])} | {span} | {n(r['gain'])} | {n(r['layers'])} | {n(r['depth'])} | {n(r['wrong_winter'])} | "
                       f"{r['ahead']} of {r['winters']} | {r['reading']} |")
        out.append("")
    out += ["## How to read it", "",
            "- Points out of 100. Plus means the pieces fit your records better. The score is 70% weak layers and 30% snow depth.",
            "- **Net gain** is the gain less what other winters' records give. The pieces draw fewer weak layers, which costs points against any records. "
            "The net gain takes that off.",
            f"- **For** needs a net gain of at least {s['mark']:.0f} and a range wholly above 0. **Against** needs a net loss of at least {s['mark']:.0f} and a "
            "range wholly below 0. Anything else is **can't tell**.",
            "- Only the first row decides. With ten more rows, one can read for or against by luck.",
            f"- {s['winters']} winters had records to compare, {s['winters_with_layers']} of them with dated weak layers. 2023-24 onward and your fatality list are left out.",
            "- Your records name the layers people were watching over a wide area, not every layer at the plots. Pits still decide.", ""]
    return "\n".join(out)


def answer(versions: Path, obs: T.Observed, out: Path, say: Callable[[str], None]) -> Path:
    """The whole test; returns the answer's place in the vault and says nothing about it."""
    runs = load(versions)
    say("Comparing the freeze pieces with your records (under a minute).")
    s = compare(runs, obs) | {"versions_file": hashlib.sha256(versions.read_bytes()).hexdigest()[:12]}
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(s, indent=1))
    (out / "summary.md").write_text(markdown(s))
    return out / "summary.md"


def run(ctx) -> Path:
    """For the one-command vault run: ``ctx`` has data (past the fatality list), settings, pack (public files), out and say."""
    return answer(Path(ctx.pack) / FILE, T.observed(ctx.data, ctx.settings, True), Path(ctx.out), ctx.say)
