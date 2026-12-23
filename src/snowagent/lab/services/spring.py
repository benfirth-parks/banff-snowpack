"""Spring retrain tools (ADR-291): close a winter's pit set, and give the blind winter's one official verdict.

Owner plan (2026-12-22, card "Two steps, then new blind"): after the season, (1) the blind winter's pits are
fingerprinted so the set cannot change afterwards, (2) the frozen model gets its one official score under ADR-271's
pass mark, and only then (3) the winter may be used to train. These tools only read pits and stored scores; they
never train, tune or pick anything.

``close_season`` writes ``archive/season_close/<season>.json`` once: every pit of the winter in the observed-profile
file with a fingerprint of its record. ``verify_season`` lists pits added, removed or changed since.

``blind_verdict`` reads the blind test's append-only store (``archive/blind_test/<season>/scores.jsonl``), pairs the
frozen entry with standard SNOWPACK case by case (a failed or missing score counts 0, as ADR-271 says) and applies
the pass mark. The published measure (Herla similarity) is read from a file made beside it; without it a "pass"
cannot be given (it needs "no worse than -1.0 on the published measure"), so the verdict says it is pending.
``final_result`` refuses to run before 1 July after the winter (unless it is a rehearsal on a past winter) and
writes ``final.json`` once."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

CLOSE_DIR = Path("archive/season_close")
BLIND_DIR = Path("archive/blind_test")
OBSERVED = Path("data/interim/obs/observed_profiles.jsonl")
LABEL = "Research and decision support only, not an avalanche forecast."

# ADR-271 pass mark (points out of 100; the store's composite is 0-1, so differences are multiplied by 100)
MIN_CASES = 15
PASS_GAIN = 2.0
FAIL_LOSS = -2.0
PUB_PASS_FLOOR = -1.0
PUB_FAIL = -3.0


def _season_of(t: pd.Timestamp, season_start: str = "09-15") -> str:
    from snowagent.lab.settings import season_key

    return season_key(t.to_pydatetime(), season_start)


def fingerprint(record: dict) -> str:
    """sha256 of a pit record as canonical JSON (sorted keys, no spaces), so key order or spacing never counts."""
    return hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def season_records(season: str, observed: Path = OBSERVED, season_start: str = "09-15") -> list[dict]:
    """The winter's pit records from the observed-profile file (undated records are left out, as the blind test
    does), sorted by time then id."""
    out = []
    p = Path(observed)
    if not p.is_file():
        return out
    for line in p.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        t = pd.Timestamp(r.get("obs_time_utc")) if r.get("obs_time_utc") else pd.NaT
        if pd.isna(t):
            continue
        t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
        if _season_of(t, season_start) == season:
            out.append(r | {"_t": t.isoformat()})
    return sorted(out, key=lambda r: (r["_t"], str(r.get("profile_id"))))


def season_manifest(season: str, observed: Path = OBSERVED, season_start: str = "09-15",
                    now: datetime | None = None) -> dict:
    pits = []
    for r in season_records(season, observed, season_start):
        t = r.pop("_t")
        pits.append({"profile_id": r.get("profile_id"), "plot": r.get("site_key"), "obs_time_utc": t,
                     "sha256": fingerprint(r)})
    by_plot: dict[str, int] = {}
    for p in pits:
        by_plot[str(p["plot"])] = by_plot.get(str(p["plot"]), 0) + 1
    return {"season": season, "closed_utc": (now or datetime.now(UTC)).isoformat(timespec="seconds"),
            "source": str(observed), "pits": len(pits), "by_plot": dict(sorted(by_plot.items())),
            "set_sha256": hashlib.sha256("".join(p["sha256"] for p in pits).encode()).hexdigest(),
            "pit_list": pits, "label": LABEL}


def close_season(season: str, observed: Path = OBSERVED, out_dir: Path = CLOSE_DIR, season_start: str = "09-15",
                 now: datetime | None = None) -> Path:
    """Write the winter's pit fingerprints once. Refuses to overwrite: a closed season stays closed."""
    f = Path(out_dir) / f"{season}.json"
    if f.exists():
        raise FileExistsError(f"{f} exists: {season} is already closed (verify it instead)")
    m = season_manifest(season, observed, season_start, now)
    if not m["pits"]:
        raise ValueError(f"no dated pit of {season} in {observed}")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(m, indent=1) + "\n")
    return f


def verify_season(season: str, observed: Path = OBSERVED, out_dir: Path = CLOSE_DIR,
                  season_start: str = "09-15") -> dict:
    """Pits added, removed or changed since the season was closed (all empty: unchanged)."""
    f = Path(out_dir) / f"{season}.json"
    if not f.is_file():
        raise FileNotFoundError(f"{f} not found: close {season} first")
    then = {p["profile_id"]: p["sha256"] for p in json.loads(f.read_text())["pit_list"]}
    now = {p["profile_id"]: p["sha256"] for p in season_manifest(season, observed, season_start)["pit_list"]}
    res = {"season": season, "closed_file": str(f),
           "added": sorted(set(now) - set(then)), "removed": sorted(set(then) - set(now)),
           "changed": sorted(k for k in set(then) & set(now) if then[k] != now[k])}
    res["unchanged"] = not (res["added"] or res["removed"] or res["changed"])
    return res


def paired(store: pd.DataFrame, entry: str, standard: str = "standard", scoring_version: str | None = None,
           after_utc: str | None = None, value: str = "composite") -> pd.DataFrame:
    """Case-by-case pairs of ``entry`` and ``standard``: every case either has (after ``after_utc``, one scoring
    version), a missing or failed score counting 0 (ADR-271). Columns case_id, site_code, entry, standard."""
    d = store
    if scoring_version is not None and "scoring_version" in d:
        d = d[d["scoring_version"] == scoring_version]
    if after_utc is not None and "pit_utc" in d:
        d = d[pd.to_datetime(d["pit_utc"], utc=True) > pd.Timestamp(after_utc)]
    d = d[d["agent_id"].isin([entry, standard])]
    if d.empty:
        return pd.DataFrame(columns=["case_id", "site_code", "entry", "standard"])
    ok = d.get("status", pd.Series("ok", index=d.index)).fillna("ok").astype(str).isin(["ok", "scored"])
    v = pd.to_numeric(d[value], errors="coerce").where(ok)
    d = d.assign(_v=v.fillna(0.0))
    wide = d.pivot_table(index="case_id", columns="agent_id", values="_v", aggfunc="first")
    for c in (entry, standard):
        if c not in wide:
            wide[c] = 0.0
    wide = wide.fillna(0.0)
    site = d.drop_duplicates("case_id").set_index("case_id").get("site_code")
    out = pd.DataFrame({"case_id": wide.index, "entry": wide[entry].values, "standard": wide[standard].values})
    out["site_code"] = site.reindex(out["case_id"]).values if site is not None else None
    return out.sort_values("case_id").reset_index(drop=True)


def verdict(n: int, diff_pts: float | None, won: int, lost: int, pub_diff_pts: float | None) -> tuple[str, str]:
    """ADR-271's pass mark. Returns (verdict, reason)."""
    if n < MIN_CASES:
        return "inconclusive", f"{n} cases, fewer than {MIN_CASES}"
    if diff_pts is None or (isinstance(diff_pts, float) and math.isnan(diff_pts)):
        return "inconclusive", "no paired score"
    if diff_pts <= FAIL_LOSS:
        return "fail", f"{diff_pts:+.2f} on our score is {FAIL_LOSS:+.1f} or worse"
    if pub_diff_pts is not None and pub_diff_pts <= PUB_FAIL and lost > n / 2:
        return "fail", f"{pub_diff_pts:+.2f} on the published measure with {lost} of {n} cases lost"
    if diff_pts >= PASS_GAIN and won > n / 2:
        if pub_diff_pts is None:
            return "pending", "passes on our score; the published measure is still to be added"
        if pub_diff_pts >= PUB_PASS_FLOOR:
            return "pass", (f"{diff_pts:+.2f} on our score, {won} of {n} cases won, published {pub_diff_pts:+.2f}")
        return "tie", (f"{diff_pts:+.2f} on our score with {won} of {n} won, but {pub_diff_pts:+.2f} on the published "
                       f"measure is below the {PUB_PASS_FLOOR:+.1f} a pass needs: keep the model, read nothing into it")
    return "tie", f"{diff_pts:+.2f} on our score, {won} won and {lost} lost of {n}: keep the model, read nothing into it"


def blind_verdict(store: pd.DataFrame, entry: str, standard: str = "standard", scoring_version: str | None = None,
                  after_utc: str | None = None, published: pd.DataFrame | None = None,
                  plots: list[str] | None = None) -> dict:
    """The official comparison: paired means (points), cases won/lost, per plot, published measure if given
    (columns case_id, agent_id, similarity on 0-1), and the verdict."""
    p = paired(store, entry, standard, scoring_version, after_utc)
    if plots:
        p = p[p["site_code"].isin(plots)]
    n = len(p)
    diff = round(100 * float((p["entry"] - p["standard"]).mean()), 3) if n else None
    won, lost = int((p["entry"] > p["standard"]).sum()), int((p["entry"] < p["standard"]).sum())
    pub = None
    if published is not None and not published.empty and n:
        q = published[published["case_id"].isin(p["case_id"])]
        w = q.pivot_table(index="case_id", columns="agent_id", values="similarity", aggfunc="first")
        if entry in w and standard in w:
            # a pit the published measure cannot read (no typed layer) scores for nobody and is left out; a forecast
            # it cannot read counts 0, as a failed forecast does on our score
            w = w.reindex(p["case_id"])[[entry, standard]].dropna(how="all").fillna(0.0)
            pub = {"cases": int(len(w)), "entry": round(100 * float(w[entry].mean()), 3),
                   "standard": round(100 * float(w[standard].mean()), 3)}
            pub["difference"] = round(pub["entry"] - pub["standard"], 3)
    v, why = verdict(n, diff, won, lost, pub["difference"] if pub else None)
    by_plot = {str(k): {"cases": len(g), "entry": round(100 * float(g["entry"].mean()), 3),
                        "standard": round(100 * float(g["standard"].mean()), 3)}
               for k, g in p.groupby("site_code")} if n else {}
    return {"entry": entry, "standard": standard, "scoring_version": scoring_version, "after_utc": after_utc,
            "cases": n, "entry_score": round(100 * float(p["entry"].mean()), 3) if n else None,
            "standard_score": round(100 * float(p["standard"].mean()), 3) if n else None,
            "difference": diff, "won": won, "lost": lost, "published": pub, "by_plot": by_plot,
            "verdict": v, "reason": why, "pass_mark": "ADR-271", "label": LABEL}


def earliest_final(season: str) -> date:
    """ADR-271: scored once after 30 June of the winter's second year."""
    return date(int(season[5:]), 7, 1)


def final_result(season: str, entry: str, store_path: Path | None = None, out_dir: Path | None = None,
                 published_path: Path | None = None, standard: str = "standard", scoring_version: str | None = None,
                 after_utc: str | None = None, plots: list[str] | None = None, rehearsal: bool = False,
                 today: date | None = None) -> tuple[dict, Path]:
    """Score the blind winter once and write ``final.json`` (never overwritten). A rehearsal must name a winter
    before the live blind winter and writes to ``out_dir`` (required)."""
    from snowagent.lab.training.loop import BLIND_FROM

    today = today or datetime.now(UTC).date()
    if rehearsal:
        if season >= BLIND_FROM:
            raise ValueError(f"a rehearsal must use a past winter, not {season} (the blind winter is {BLIND_FROM})")
        if out_dir is None:
            raise ValueError("a rehearsal needs --out (it never writes into archive/)")
    elif today < earliest_final(season):
        raise ValueError(f"the official {season} result is scored once after {earliest_final(season)} (ADR-271); "
                         f"today is {today}")
    store_path = Path(store_path or BLIND_DIR / season / "scores.jsonl")
    out = Path(out_dir or BLIND_DIR / season) / "final.json"
    if out.exists():
        raise FileExistsError(f"{out} exists: the official result is written once")
    rows = [json.loads(x) for x in store_path.read_text().splitlines() if x.strip()]
    store = pd.DataFrame(rows)
    pub = pd.read_csv(published_path) if published_path else None
    res = blind_verdict(store, entry, standard, scoring_version, after_utc, pub, plots)
    res |= {"season": season, "rehearsal": rehearsal, "store": str(store_path),
            "store_sha256": hashlib.sha256(store_path.read_bytes()).hexdigest(),
            "generated_utc": datetime.now(UTC).isoformat(timespec="seconds")}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, default=str) + "\n")
    return res, out
