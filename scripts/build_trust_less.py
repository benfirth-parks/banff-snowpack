"""When to trust the main model's profile less (ADR-458): the numbers behind the note on the profiles page.

usage: python scripts/build_trust_less.py TESTS_PARQUET [--out web/research-data/trust_less.json]

TESTS_PARQUET is the table of stored test scores made by ``build.py`` in
``lab/analysis/trust-less-2026-12-23/scripts`` (project files): one row per past test, area, run type and model, with
the score against the withheld pit and what the model itself showed (snow depth, mean snow temperature, wet snow).
``model`` is ``heldout`` (a rebuild scored only on winters it never saw), ``main`` (the site's model, all open
winters) or ``best_snowpack``. Nothing is run or fitted here: the note's two conditions and their thresholds were
fixed on the test card before any score was split, and this file only counts. Locked and blind winters are dropped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS

ROOT = Path(__file__).resolve().parents[1]
DEEP_M = 1.5  # model's own snow depth, m
WARM_C = -3.0  # model's mean snow temperature, degC
THIN_M = 0.6  # below this depth warm snow is not flagged: early thin snow is warm near the ground, and scored no worse
LOW_SCORE = 50.0  # "a poor match": a test score under this
MODES = {"hide": "weather", "pits": "pit"}  # file tag -> the note's run type
SEED, DRAWS = 2312, 5000


def flags(df: pd.DataFrame) -> pd.DataFrame:
    """The card's conditions 1 and 4, from the model's own profile. Warm or wet snow is counted only at THIN_M or
    more (the card's thin-snow line): only 2 of the 80 warm tests were thinner, too few to say anything about."""
    warm = ((df["pack_T"] > WARM_C) | (df["wet_share"] > 0)) & (df["depth"] >= THIN_M)
    return df.assign(deep=df["depth"] >= DEEP_M, warm=warm)


def gap(df: pd.DataFrame, flag: pd.Series, rng: np.random.Generator) -> dict | None:
    """Flagged against the rest: mean scores, share of poor matches, and the 90% range of the gap (whole winters
    resampled, so a pit's two tests and a winter's pits stay together)."""
    f, y = flag.to_numpy(bool), df["score"].to_numpy(float)
    if f.sum() < 2 or (~f).sum() < 2:
        return None
    winters = df["season"].to_numpy()
    names = np.unique(winters)
    sums = np.array([[y[(winters == w) & f].sum(), f[winters == w].sum(), y[(winters == w) & ~f].sum(),
                      (~f[winters == w]).sum()] for w in names])
    pick = sums[rng.integers(0, len(names), (DRAWS, len(names)))].sum(axis=1)
    with np.errstate(all="ignore"):
        boot = pick[:, 0] / pick[:, 1] - pick[:, 2] / pick[:, 3]
    lo, hi = np.percentile(boot[np.isfinite(boot)], [5, 95])
    return {"n": int(f.sum()), "pits": int(df.loc[f, "pit"].nunique()), "n_rest": int((~f).sum()),
            "share": round(float(f.mean()), 3), "score": round(float(y[f].mean()), 1),
            "score_rest": round(float(y[~f].mean()), 1), "gap": round(float(y[f].mean() - y[~f].mean()), 1),
            "gap_lo": round(float(lo), 1), "gap_hi": round(float(hi), 1),
            "poor": round(float((y[f] < LOW_SCORE).mean()), 3), "poor_rest": round(float((y[~f] < LOW_SCORE).mean()), 3)}


def lead(df: pd.DataFrame, other: pd.DataFrame, flag: pd.Series) -> float | None:
    """Mean lead over another source on the flagged tests both have."""
    j = df.loc[flag, ["case_id", "score"]].merge(other[["case_id", "score"]], on="case_id", suffixes=("", "_o"))
    return round(float((j["score"] - j["score_o"]).mean()), 1) if len(j) else None


def build(tests: pd.DataFrame) -> dict:
    t = tests[~tests["season"].isin(LOCKED_TEST_WINTERS) & (tests["season"] < BLIND_FROM)]
    t = flags(t)
    rng = np.random.default_rng(SEED)
    out: dict = {}
    for area in ("banff", "parker"):
        out[area] = {}
        for tag, mode in MODES.items():
            sel = t[(t["area"] == area) & (t["mode"] == tag)]
            held, main, sp = (sel[sel["model"] == m] for m in ("heldout", "main", "best_snowpack"))
            entry: dict = {"tests": len(held), "winters": int(held["season"].nunique()), "tests_all": len(main)}
            for name, cols in (("any", ["deep", "warm"]), ("deep", ["deep"]), ("warm", ["warm"])):
                entry[name] = {"held_out": gap(held, held[cols].any(axis=1), rng),
                               "all_winters": gap(main, main[cols].any(axis=1), rng)}
                if entry[name]["held_out"]:
                    entry[name]["held_out"]["lead_over_snowpack"] = lead(held, sp, held[cols].any(axis=1))
            out[area][mode] = entry
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("tests", type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "web" / "research-data" / "trust_less.json")
    a = ap.parse_args()
    table = build(pd.read_parquet(a.tests))
    doc = {"schema": "trust-less/1", "adr": "ADR-458",
           "note": "Research and decision support only, not an avalanche forecast. Past tests of the main model "
                   "against withheld pits, open winters only. held_out: rebuilds scored on winters they never saw. "
                   "all_winters: the site's model on every open winter, which includes winters it learned from.",
           "rules": {"deep_m": DEEP_M, "warm_c": WARM_C, "thin_m": THIN_M, "low_score": LOW_SCORE},
           "built": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
           "source": f"{a.tests.name}:{hashlib.sha256(a.tests.read_bytes()).hexdigest()[:12]}", **table}
    a.out.write_text(json.dumps(doc, indent=1) + "\n")
    for area in ("banff", "parker"):
        for mode, e in table[area].items():
            print(area, mode, {k: (e[k]["held_out"] or {}).get("gap") for k in ("any", "deep", "warm")})


if __name__ == "__main__":
    main()
