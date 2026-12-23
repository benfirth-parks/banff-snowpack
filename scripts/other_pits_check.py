"""Weekly check of this winter's Parks pits dug away from the study plots (check B9 of the spring pass rules).

Each pit is set beside the regional map exactly as published before the pit was dug (the first run of a day, kept as
issued, ADR-470), with two simple guesses beside it. Check only: nothing trains, tunes or picks on these pits. Pits
filed under a study plot are the official blind test and are never opened here.

Everything is read from git refs, so no data checkout is needed. A pit's first result is never rewritten; a corrected
transcription adds a row beside it.

Usage: python scripts/other_pits_check.py --out <folder> --guess <blend_tables.json> --ref <ref> [--ref <ref> ...]
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import subprocess
from pathlib import Path

import pandas as pd

from snowagent.obs import region_check as rc

MAX_AGE_H = 36.0  # a published map older than this at the time of the pit is not used
MIN_PITS = 10  # no conclusion below this many pits
CODE = {"new": "DF", "rounded": "RG", "facets": "FC", "melt": "MF", "crust": "MFcr"}
GUESS_MONTH = {9: 12, 10: 12, 11: 12, 5: 4, 6: 4}  # months without past pits use the nearest one with them


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def ref_files(ref: str, folder: str) -> list[str]:
    return git("ls-tree", "--name-only", ref, f"{folder}/").decode().split()


def is_other_pit(tr: dict) -> bool:
    """A readable profile filed by the daily run as a test profile, not under a study plot."""
    return (bool(tr.get("readable", True)) and bool(tr.get("is_snow_profile", True))
            and "/Test profiles/" in str(tr.get("source_file")))


def load_issued(refs: list[str], season: str) -> dict[str, tuple[str, dict]]:
    """Day -> (nowcast hour, record) of the first run kept that day, over all refs."""
    names: dict[str, tuple[str, str]] = {}
    for ref in refs:
        for f in ref_files(ref, f"archive/region_live/{season}/issued"):
            hour = Path(f).name.removesuffix(".json.gz")
            if hour[:10] not in names or hour < names[hour[:10]][0]:
                names[hour[:10]] = (hour, f"{ref}:{f}")
    out = {d: (h, json.loads(gzip.decompress(git("show", p)))) for d, (h, p) in names.items()}
    # a day without a full record: the snapshot the daily region check keeps (ADR-262), same layers and depth, with
    # the spots' places taken from the newest full record
    places = max(out.values(), key=lambda x: x[0])[1]["spots"] if out else {}
    for ref in refs:
        for f in ref_files(ref, f"archive/region_live/{season}"):
            hour = Path(f).name.removesuffix(".json.gz").replace(":", "")
            if f.endswith(".json.gz") and hour[:10] not in out:
                out[hour[:10]] = (hour, from_snapshot(json.loads(gzip.decompress(git("show", f"{ref}:{f}"))), places))
    return dict(sorted(out.items()))


def from_snapshot(snap: dict, places: dict[str, dict]) -> dict:
    spots = {i: places[i] | {"nowcast": {"layers": v["layers"], "hs_cm_day": v.get("hs_cm_day")}}
             for i, v in snap["spots"].items() if i in places}
    return {"run": {k: v for k, v in snap.items() if k != "spots"}, "spots": spots}


def issued_before(issued: dict[str, tuple[str, dict]], t: pd.Timestamp) -> tuple[str, dict] | None:
    """The newest published map from before the pit, at most ``MAX_AGE_H`` old."""
    ok = [(h, r) for h, r in issued.values() if 0 <= (t - rc._key_time(h)).total_seconds() / 3600 <= MAX_AGE_H]
    return max(ok, key=lambda x: x[0]) if ok else None


def unpack(d: dict | list) -> list:
    if isinstance(d, list):  # a snapshot's layers are kept unpacked
        return d
    grains = [g for g, n in d["g"] for _ in range(n)]
    return [[cm, g, p] for cm, g, p in zip(d["cm"], grains, d["p"], strict=True)]


def learned_guess(table: dict[str, dict[str, float]], month: int) -> list:
    """Ten equal layers, bottom first, each the usual pit grain type at that height and month in past winters."""
    m = GUESS_MONTH.get(month, month)
    out = []
    for band in range(10):
        cell = table[json.dumps([band, m])]
        out.append([10.0, CODE[max(cell, key=cell.get)], None])
    return out


def check(tr: dict, issued: dict[str, tuple[str, dict]], table: dict) -> dict:
    h, t = tr.get("header") or {}, rc.pit_time(tr)
    row = {"record_id": tr["record_id"], "place": h.get("site_name_as_written") or "unnamed pit",
           "t": t.isoformat() if t is not None else None, "elev_m": h.get("elevation_m"), "aspect": h.get("aspect")}
    if h.get("lat") is None or h.get("lon") is None or t is None:
        return row | {"not_compared": "no location or time on the pit"}
    found = issued_before(issued, t)
    if found is None:
        return row | {"not_compared": f"no published map kept from the {MAX_AGE_H:.0f} hours before it"}
    hour, rec = found
    spots = [s | {"id": i} for i, s in rec["spots"].items()]
    flat = (h.get("slope_deg") == 0) if h.get("slope_deg") is not None else None
    m = rc.match_spot(float(h["lat"]), float(h["lon"]), h.get("elevation_m"), h.get("aspect"), flat, spots)
    if m is None or m["km"] > rc.MAX_KM:
        return row | {"not_compared": "no map spot within 10 km"}
    now = m["spot"]["nowcast"]
    res = rc.compare_pit(tr, unpack(now["layers"]), now.get("hs_cm_day"))
    if res.get("layer_type_match") is None:
        return row | {"not_compared": "no layers to compare"}
    guess = rc.compare_pit(tr, learned_guess(table, t.month))
    return row | {"map": {"hour": hour, "run_id": rec["run"].get("run_id"), "model": rec["run"].get("model"),
                          "config_sha256": rec["run"].get("config_sha256"),
                          "forcing_hash": rec["run"].get("forcing_hash"), "spot": rc.spot_label(m["spot"]),
                          "km": m["km"], "dz_m": m["dz_m"], "close": m["close"]},
                  "compare": res, "learned_guess_match": guess["layer_type_match"]}


def report(rows: list[dict], season: str) -> str:
    firsts: dict[str, dict] = {}
    for r in rows:
        firsts.setdefault(r["record_id"], r)
    first = sorted(firsts.values(), key=lambda r: r["t"] or "")
    done = [r for r in first if "compare" in r]
    out = [f"# This winter's other Parks pits against the map as published, {season}", "",
           "Research and decision support only, not an avalanche forecast. Check only: nothing trains, tunes or picks "
           "on these pits. Rules: test-card.md.", ""]
    if done:
        n = len(done)
        c = [r["compare"] for r in done]
        gm = [r["learned_guess_match"] for r in done]

        def mean(v: list[float]) -> float:
            return sum(v) / len(v)

        won = sum(a["layer_type_match"] > b for a, b in zip(c, gm, strict=True))
        tied = sum(a["layer_type_match"] == b for a, b in zip(c, gm, strict=True))
        dd = [a["depth_diff_cm"] for a in c if a["depth_diff_cm"] is not None]
        out += [f"{n} of {len(first)} pits compared." + (f" Too few for a conclusion (needs {MIN_PITS})."
                                                        if n < MIN_PITS else ""), "",
                "| | Same layer type, share of depth |", "|---|---|",
                f"| Map as published | {mean([a['layer_type_match'] for a in c]):.0%} |",
                f"| Learned guess | {mean(gm):.0%} |",
                f"| Plain guess | {mean([a['plain_guess_match'] for a in c]):.0%} |", "",
                f"- Map ahead of the learned guess at {won}, level at {tied}, behind at {n - won - tied}.",
                f"- Snow depth: map {mean(dd):+.0f} cm on average, typical miss {mean([abs(x) for x in dd]):.0f} cm.",
                f"- Weak layers: {sum(a['weak_layers']['found'] for a in c)} of "
                f"{sum(a['weak_layers']['pit'] for a in c)} found, {sum(a['weak_layers']['map_extra'] for a in c)} "
                "invented.",
                f"- Surface hoar layers: pits {sum(a['surface_hoar']['pit'] for a in c)}, map "
                f"{sum(a['surface_hoar']['map'] for a in c)}. Crusts: pits {sum(a['crusts']['pit'] for a in c)}, map "
                f"{sum(a['crusts']['map'] for a in c)}.", ""]
    out += ["## Pit by pit", ""]
    for r in first:
        head = f"- **{(r['t'] or '?')[:10]} {r['place']}** ({r['elev_m']} m)"
        if "compare" not in r:
            out.append(f"{head}: not compared, {r['not_compared']}")
            continue
        a, m = r["compare"], r["map"]
        out += [f"{head} against {m['spot']}, {m['km']:.1f} km away" + ("" if m["close"] else " (not a close match)")
                + f", map of {m['hour']} UTC",
                f"  - same layer type: map {a['layer_type_match']:.0%}, learned guess {r['learned_guess_match']:.0%}, "
                f"plain guess {a['plain_guess_match']:.0%}",
                f"  - depth: pit {a['pit_hs_cm']:.0f} cm, map {a['map_hs_cm']:.0f} cm",
                f"  - weak layers: pit {a['weak_layers']['pit_words']}; map {a['weak_layers']['map_words']}",
                f"  - surface hoar layers: pit {a['surface_hoar']['pit']}, map {a['surface_hoar']['map']}; crusts: pit "
                f"{a['crusts']['pit_words']}, map {a['crusts']['map_words']}"]
    revised = [r for r in rows if firsts[r["record_id"]] is not r]
    if revised:
        out += ["", "## Results after a corrected transcription (beside, not counted)", ""]
        out += [f"- {r['record_id']}: " + (f"map {r['compare']['layer_type_match']:.0%}" if "compare" in r
                                          else r["not_compared"]) for r in revised]
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ref", action="append", required=True, help="git ref holding pits and/or published maps")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--guess", type=Path, required=True, help="blend_tables.json of 2026-12-22 (key G2)")
    ap.add_argument("--season", default="2026-2027")
    a = ap.parse_args()
    table = json.loads(a.guess.read_text())["G2"]
    issued = load_issued(a.ref, a.season)
    ledger = a.out / "results.jsonl"
    rows = [json.loads(x) for x in ledger.read_text().splitlines()] if ledger.exists() else []
    have = {(r["record_id"], r["transcription_sha256"]) for r in rows}
    new, waiting, seen = [], [], set()
    for ref in a.ref:
        for f in ref_files(ref, f"observations/transcriptions/{a.season}"):
            if not f.endswith(".json") or Path(f).name in seen:
                continue
            raw = git("show", f"{ref}:{f}")
            tr = json.loads(raw)
            seen.add(Path(f).name)
            key = (tr.get("record_id"), hashlib.sha256(raw).hexdigest())
            if not is_other_pit(tr) or key in have:
                continue
            row = check(tr, issued, table) | {"transcription_sha256": key[1]}
            if str(row.get("not_compared", "")).startswith("no published map"):
                waiting.append(row)  # shown, not recorded: the day's map can still be recovered (ADR-470)
            else:
                new.append(row)
    if new:
        a.out.mkdir(parents=True, exist_ok=True)
        with ledger.open("a") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in new)
    text = report(rows + new + waiting, a.season)
    (a.out / "summary.md").write_text(text)
    print(f"maps kept: {len(issued)} days, {min(issued, default='-')} to {max(issued, default='-')}; "
          f"new pits: {len(new)}; waiting for a map: {len(waiting)}\n\n{text}")


if __name__ == "__main__":
    main()
