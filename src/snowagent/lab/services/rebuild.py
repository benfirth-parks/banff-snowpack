"""``snowagent lab rebuild-scores`` (ADR-760): from the raw files to the main model's scores in one command, then a
comparison, number by number, with the stored reference scores.

``scripts/rebuild_scores.sh`` is the entry point on a clean machine: it makes the Python environment with the package
versions the reference was made with, then calls this. Steps, each the ordinary command of the same name:

1. ``obs pits-restore`` and ``lab prepare``: pit files, station files, observed profiles, ERA5 months (Banff plots).
2. For the Banff plots and for Parker Ridge at the same time: ``lab prepare-area`` (Parker Ridge), ``lab init``,
   ``lab import`` and ``lab build-cases``.
3. The site's main model (``config/site_main_model.json``) forecasts every case of the open past winters twice, from
   the last pit and weather-only (ADR-173), and each forecast is scored against its withheld pit.
4. Every score is compared with ``config/rebuild_reference.csv.gz``.

The locked check winters and the blind winter are never scored here. The reference holds case ids (plot and time) and
scores, no pit content and no names.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
import os
import platform
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

REFERENCE = Path("config/rebuild_reference.json")
REFERENCE_SCORES = Path("config/rebuild_reference.csv.gz")
MAIN_MODEL = Path("config/site_main_model.json")
LABEL = "Research and decision support only, not an avalanche forecast."
AREAS = {"banff": ("Banff plots", Path("data/lab"), Path("config/lab.yaml")),
         "parker": ("Parker Ridge", Path("data/lab_jasper"), Path("config/lab_jasper.yaml"))}
MODES = {"pits": "from a pit", "hide": "weather-only"}
DERIVED = (Path("data/interim"), Path("data/raw"), *(root for _, root, _ in AREAS.values()))
# per-row fields that say how or when a row was made, not what it scored
NOT_SCORES = {"agent_id", "family", "label", "genome_hash", "site_code", "season", "split", "case_type",
              "forecast_source", "weather_source", "target_scope", "reason", "runtime_s", "engine_s",
              "snowpack_version", "engine_source", "structure_from", "physics_key"}
KEYS = ("area", "mode", "case_id")
PACKAGES = ("numpy", "pandas", "scipy", "pyarrow", "pydantic", "pyproj", "scikit-learn")


class RebuildError(RuntimeError):
    pass


# --------------------------------------------------------------------------------------------- the steps


def clean_env() -> dict[str, str]:
    """The environment without switches that change a score or the pit store's place in a hidden way."""
    return {k: v for k, v in os.environ.items() if k != "SNOWAGENT_HARDFIX"}


def leftovers(root: Path = Path(".")) -> list[str]:
    """Derived folders already here: a rebuild on top of them would not start from the raw files."""
    return [str(p) for p in DERIVED if (root / p).is_dir() and any((root / p).iterdir())]


def _run(args: list[str], log: Path) -> None:
    with log.open("a") as f:
        f.write(f"$ snowagent {' '.join(args)}\n")
        f.flush()
        code = subprocess.run([sys.executable, "-c", "from snowagent.cli import app; app()", *args], stdout=f,
                              stderr=subprocess.STDOUT, env=clean_env(), check=False).returncode
    if code:
        tail = "\n".join(log.read_text(errors="replace").splitlines()[-8:])
        raise RebuildError(f"`snowagent {' '.join(args)}` failed (exit {code}); log {log}\n{tail}")


def area_steps(area: str) -> list[list[str]]:
    """The commands that turn one area's inputs into its cases."""
    _, root, config = AREAS[area]
    where = ["--data-root", str(root), "--config", str(config)]
    imp = ["lab", "import", *where]
    steps = [["lab", "init", *where], imp, ["lab", "build-cases", *where]]
    if area == "parker":
        steps.insert(0, ["lab", "prepare-area", "jasper"])
        imp += ["--profiles-file", str(root / "observed_profiles.jsonl")]
    return steps


def era5(workers: int, from_mirror: bool, say=print, fetch=None) -> None:  # noqa: ANN001 - prepare._fetch's shape
    """The Banff ERA5 months the open winters read: the repository's extracted copy, then the public mirror for any it
    lacks (all of them with ``from_mirror``). Later months are not fetched: no scored case reads them. A month that
    cannot be had stops the rebuild, because its gaps would change scores."""
    from snowagent.lab.services import prepare as P
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.training.loop import LOCKED_TEST_WINTERS

    cfg = load_lab_config(AREAS["banff"][2])
    folder = Path(cfg.weather.era5_dir)
    if not from_mirror:
        P.restore_era5_bundle(folder, log=say)
    end = (int(min(LOCKED_TEST_WINTERS)[:4]), 8)
    todo = [(y, m, str(folder)) for y, m in P.era5_months(cfg, last_pit=P.last_pit_months(cfg, P.OBSERVED))
            if (y, m) <= end and not (folder / f"era5_box_{y}{m:02d}.npz").is_file()]
    if not todo:
        return
    say(f"    {len(todo)} ERA5 months from the public mirror, about 5 to 10 minutes each, {workers} at a time")
    folder.mkdir(parents=True, exist_ok=True)
    if fetch:
        done = [fetch(t) for t in todo]
    else:
        with ProcessPoolExecutor(workers) as ex:  # h5py serialises threads: processes
            done = list(ex.map(P._fetch, todo))
    failed = [f"{y}-{m:02d}: {err}" for y, m, err in done if err]
    if failed:
        raise RebuildError(f"{len(failed)} ERA5 months could not be fetched, run it again: " + "; ".join(failed[:5]))


def build(out: Path, workers: int, era5_from_mirror: bool, say=print) -> dict[str, float]:
    """Raw files to cases. Returns seconds per step."""
    took: dict[str, float] = {}
    t0 = time.time()
    say("1/4 raw files: pits, stations, weather")
    if not era5_from_mirror:  # first: `lab prepare` asks the mirror for the grid heights unless the copy is here
        from snowagent.lab.services import prepare as P
        from snowagent.lab.settings import load_lab_config

        P.restore_era5_bundle(Path(load_lab_config(AREAS["banff"][2]).weather.era5_dir), log=say)
    _run(["obs", "pits-restore"], out / "inputs.log")
    _run(["lab", "prepare", "--no-era5"], out / "inputs.log")
    era5(workers, era5_from_mirror, say)
    took["raw files"] = round(time.time() - t0, 1)
    t0 = time.time()
    say("2/4 test cases: Banff plots and Parker Ridge")

    def one(area: str) -> None:
        for step in area_steps(area):
            _run(step, out / f"cases-{area}.log")

    with ThreadPoolExecutor(len(AREAS)) as ex:
        for f in [ex.submit(one, a) for a in AREAS]:
            f.result()
    took["test cases"] = round(time.time() - t0, 1)
    return took


def open_cases(root: Path) -> list[str]:
    """Case ids of the open past winters: never a locked check winter, never the blind winter."""
    from snowagent.lab.competition.runner import select_cases
    from snowagent.lab.storage.paths import LabPaths
    from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS

    return [m.case_id for _, m in select_cases(LabPaths(root))
            if m.season not in LOCKED_TEST_WINTERS and m.season < BLIND_FROM]


def score(workers: int, run_tag: str, say=print):  # noqa: ANN201 - a pandas DataFrame
    """The main model's score rows on every open case, both areas, from a pit and weather-only."""
    import pandas as pd

    from snowagent.lab.competition.runner import EngineSpec, run_competition
    from snowagent.lab.genome import load_genome
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.storage.paths import LabPaths

    os.environ.pop("SNOWAGENT_HARDFIX", None)
    frames = []
    for area, (name, root, config) in AREAS.items():
        cfg = load_lab_config(config)
        ids = open_cases(root)
        if not ids:
            raise RebuildError(f"{name}: no case was built")
        for mode, words in MODES.items():
            say(f"3/4 scoring: {name}, {words}, {len(ids)} forecasts")
            res = run_competition(LabPaths(root), cfg, [load_genome(MAIN_MODEL, cfg.genome)], case_ids=ids,
                                  workers=workers, run_id=f"rebuild-{run_tag}-{area}-{mode}",
                                  engine=EngineSpec(kind="none", hide_pits=mode == "hide"))
            frames.append(res.scores.assign(area=area, mode=mode))
    return pd.concat(frames, ignore_index=True)


# --------------------------------------------------------------------------------------------- the comparison


def table(df) -> dict[tuple[str, str, str], dict[str, str]]:  # noqa: ANN001 - score rows
    """(area, mode, case id) -> score name -> value as text that reads back to the same number ('' when missing)."""
    cols = sorted(c for c in df.columns if c not in NOT_SCORES and c not in KEYS)
    out: dict[tuple[str, str, str], dict[str, str]] = {}
    for row in df.to_dict("records"):
        key = tuple(str(row[k]) for k in KEYS)
        if key in out:
            raise RebuildError(f"two score rows for {key}")
        out[key] = {c: _text(row[c]) for c in cols}  # type: ignore[index]
    return out


def _text(v) -> str:  # noqa: ANN001
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    if isinstance(v, str):
        return v
    f = float(v)
    return "" if math.isnan(f) else repr(f)


def write_scores(path: Path, scores: dict) -> None:
    cols = sorted({c for r in scores.values() for c in r})
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([*KEYS, *cols])
    for key in sorted(scores):
        w.writerow([*key, *(scores[key].get(c, "") for c in cols)])
    path.write_bytes(gzip.compress(buf.getvalue().encode(), mtime=0))


def read_scores(path: Path) -> dict:
    rows = csv.DictReader(io.StringIO(gzip.decompress(Path(path).read_bytes()).decode()))
    return {tuple(r[k] for k in KEYS): {c: v for c, v in r.items() if c not in KEYS} for r in rows}


def compare(new: dict, ref: dict) -> dict:
    """Every score of every forecast, exactly. ``largest`` is the largest numeric difference; a score that is text or
    missing on one side only counts as different and has no size."""
    missing, extra = sorted(set(ref) - set(new)), sorted(set(new) - set(ref))
    values = different = 0
    largest = 0.0
    unsized = False
    examples: list[dict] = []
    cases = set()
    for key in sorted(set(ref) & set(new)):
        for c in sorted(set(ref[key]) | set(new[key])):
            a, b = ref[key].get(c, ""), new[key].get(c, "")
            values += 1
            if a == b:
                continue
            different += 1
            cases.add(key)
            try:
                largest = max(largest, abs(float(a) - float(b)))
            except ValueError:
                unsized = True
            if len(examples) < 20:
                examples.append({"forecast": "/".join(key), "score": c, "reference": a, "rebuilt": b})
    if missing or extra or unsized:
        verdict = "different"
    elif different:
        verdict = "same to rounding" if largest <= 1e-9 else "different"
    else:
        verdict = "exact" if values else "different"
    return {"verdict": verdict, "forecasts": len(set(ref) & set(new)), "values": values, "values_different": different,
            "forecasts_different": len(cases), "largest_difference": largest,
            "missing": ["/".join(k) for k in missing[:20]], "missing_n": len(missing),
            "extra": ["/".join(k) for k in extra[:20]], "extra_n": len(extra), "examples": examples}


def headline(scores: dict) -> list[dict]:
    """Mean overall score (0-100) per area and way of running."""
    out = []
    for area in AREAS:
        for mode in MODES:
            v = [float(r["composite"]) for (a, m, _), r in sorted(scores.items())
                 if a == area and m == mode and r.get("composite")]
            if v:
                out.append({"area": area, "mode": mode, "n": len(v), "score": round(100 * math.fsum(v) / len(v), 3)})
    return out


def software() -> dict[str, str]:
    out = {"python": platform.python_version(), "machine": f"{platform.system()} {platform.machine()}"}
    for p in PACKAGES:
        try:
            out[p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            out[p] = "missing"
    return out


def input_digests(root: Path = Path(".")) -> dict[str, dict]:
    """One fingerprint per group of raw files, so a difference in scores can be traced to its input. Pit files of the
    season under way are left out (they grow all winter and no open winter reads them). Only counts and hashes: no
    file name, because some hold a name."""
    from snowagent.lab.training.loop import BLIND_FROM

    groups = {"pit files": ("profiles", "**/*"), "pit transcriptions": ("observations/transcriptions", "**/*"),
              "Banff ERA5 weather": ("data/interim/era5", "era5_box_*.npz"),
              "Parker Ridge ERA5 weather": ("data/interim/era5_north_west", "era5_box_*.npz"),
              "Parker Ridge stations": ("data/interim/new_sites/stations", "**/*")}
    out = {}
    for name, (folder, pattern) in groups.items():
        base = root / folder
        files = sorted(p for p in base.glob(pattern) if p.is_file() and BLIND_FROM not in p.relative_to(base).parts)
        h = hashlib.sha256()
        for d in sorted(hashlib.sha256(p.read_bytes()).hexdigest() for p in files):
            h.update(d.encode())
        out[name] = {"files": len(files), "sha256": h.hexdigest()}
    return out


# --------------------------------------------------------------------------------------------- the report


def report_text(rep: dict) -> str:
    c, ref = rep["comparison"], rep["reference"]
    say = {"exact": "Every score came out exactly the same.",
           "same to rounding": "Every score is the same except for the last decimals (one part in a billion or less).",
           "different": "The scores are NOT all the same as the stored ones."}
    verdict = say[c["verdict"]]
    if rep.get("new_reference"):
        verdict = "This run's scores were stored as the new reference. They were not checked against anything."
    lines = ["# Rebuild from raw files to scores", "", LABEL, "", f"**{verdict}**", "",
             f"- Model: {rep['model']['name']} ({rep['model']['genome_hash'][:10]}), code version {rep['commit']}",
             f"- Compared: {c['forecasts']:,} forecasts, {c['values']:,} numbers; {c['values_different']:,} differ"
             + (f" (largest difference {c['largest_difference']:.3g})" if c["values_different"] else ""),
             f"- Forecasts missing: {c['missing_n']}; extra: {c['extra_n']}",
             f"- Time: {sum(rep['seconds'].values()) / 60:.0f} minutes ("
             + ", ".join(f"{k} {v / 60:.1f}" for k, v in rep["seconds"].items()) + ")", "",
             "| Plots | Run | Forecasts | Stored score | Rebuilt score |", "|---|---|---|---|---|"]
    old = {(h["area"], h["mode"]): h for h in ref["headline"]}
    for h in rep["headline"]:
        o = old.get((h["area"], h["mode"]), {})
        lines.append(f"| {AREAS[h['area']][0]} | {MODES[h['mode']]} | {h['n']} | {o.get('score', '-')} | {h['score']} |")
    lines += ["", "Scores are out of 100, on the open past winters only. The check winters (2023-26) and this winter "
              "are never scored here.", "", "## Inputs and software against the reference", ""]
    for name, d in rep["inputs"].items():
        same = ref.get("inputs", {}).get(name) == d
        lines.append(f"- {name}: {d['files']} files, {'same' if same else 'NOT the same as'} "
                     f"{'as ' if same else ''}the reference")
    for name, v in rep["software"].items():
        o = ref.get("software", {}).get(name)
        lines.append(f"- {name} {v}" + ("" if o == v else f" (reference: {o})"))
    if c["examples"]:
        lines += ["", "## First differences", "", "| Forecast | Score | Stored | Rebuilt |", "|---|---|---|---|"]
        lines += [f"| {e['forecast']} | {e['score']} | {e['reference']} | {e['rebuilt']} |" for e in c["examples"]]
    for k in ("missing", "extra"):
        if c[k]:
            lines += ["", f"## Forecasts {k}", "", *(f"- {x}" for x in c[k])]
    return "\n".join(lines) + "\n"


def rebuild(out: Path, *, workers: int = 4, reuse: bool = False, era5_from_mirror: bool = False,
            write_reference: bool = False, say=print) -> dict:
    """Run all four steps in the current folder (the repository root) and write ``report.md``, ``report.json`` and
    ``scores.csv.gz`` to ``out``. ``reuse`` scores the cases already built here (then it is not a rebuild and the
    report says so)."""
    from snowagent.lab.genome import load_genome
    from snowagent.lab.storage.provenance import git_commit

    genome = load_genome(MAIN_MODEL)
    ref = json.loads(REFERENCE.read_text()) if REFERENCE.is_file() else None
    if not write_reference:
        if ref is None or not REFERENCE_SCORES.is_file():
            raise RebuildError(f"no reference scores ({REFERENCE}, {REFERENCE_SCORES})")
        if ref["model"]["genome_hash"] != genome.genome_hash:
            raise RebuildError(f"the reference scores are for model {ref['model']['genome_hash'][:10]}, the site's main "
                               f"model is now {genome.genome_hash[:10]}: check out the commit the reference was made on, "
                               "or make a new reference with --write-reference")
    if not reuse and (found := leftovers()):
        raise RebuildError(f"built data from an earlier run is here ({', '.join(found)}), so this would not start from "
                           "the raw files. Use a fresh folder: bash scripts/rebuild_scores.sh --into <new folder>")
    out.mkdir(parents=True, exist_ok=True)
    started = datetime.now(UTC)
    seconds = {} if reuse else build(out, workers, era5_from_mirror, say)
    t0 = time.time()
    scores = table(score(workers, started.strftime("%Y%m%dT%H%M%SZ"), say))
    seconds["scoring"] = round(time.time() - t0, 1)
    write_scores(out / "scores.csv.gz", scores)
    say("4/4 comparing with the stored scores")
    rep = {"label": LABEL, "started_utc": started.isoformat(), "from_raw_files": not reuse,
           "era5": "mirror" if era5_from_mirror else "bundle branch", "commit": git_commit(Path(".")),
           "model": {"name": json.loads(MAIN_MODEL.read_text())["name"], "genome_hash": genome.genome_hash},
           "headline": headline(scores), "inputs": input_digests(), "software": software(), "seconds": seconds}
    if write_reference:
        write_scores(REFERENCE_SCORES, scores)
        ref = {k: rep[k] for k in ("label", "model", "commit", "headline", "inputs", "software")}
        ref["made_utc"] = rep["started_utc"]
        REFERENCE.write_text(json.dumps(ref, indent=1) + "\n")
    rep["reference"], rep["new_reference"] = ref, write_reference
    rep["comparison"] = compare(scores, read_scores(REFERENCE_SCORES))
    (out / "report.json").write_text(json.dumps(rep, indent=1) + "\n")
    text = report_text(rep)
    if reuse:
        text += "\nThis run scored test cases that were already built here. It did not start from the raw files.\n"
    (out / "report.md").write_text(text)
    return rep
