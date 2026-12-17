"""ADR-237: the published profile similarity (Herla et al. 2021, DTW alignment) beside our score in checks.

Reporting only: nothing here feeds a pass/fail rule, a pick or a training round. Each held-out (case, genome) pair's
cached forecast is aligned with the case's withheld pit through ``r/dtw_similarity.R`` (sarp.snowprofile.alignment,
package defaults, ADR-029) and gets a ``published_sim`` value from 0 to 1. Where R or the package is missing, or
``SNOWAGENT_PUBLISHED=off``, the column is left empty and the check reports why; the check itself is unchanged.

The conversion follows the 13 Dec 2026 study (lab/analysis/scoring-standards-2026-12-13): pit layers without a grain
type are dropped (the package needs one); forecast layers with presence below 0.5 are dropped; grain types reduce
to the main class with melt-freeze crusts (MFcr) kept apart; heights are above ground in cm.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from snowagent.obs.dtw import SCRIPT

NOTE = "published measure (Herla et al. 2021), shown for comparison, not used for picking (ADR-237)"
_UNKNOWN = {None, "", "UNKNOWN", "?"}


def gtype(g: str | None) -> str | None:
    if g in _UNKNOWN:
        return None
    return "MFcr" if g.startswith("MFcr") else g[:2]


def truth_profile(p) -> dict | None:  # noqa: ANN001 - a scoring SnowProfile
    """A withheld pit as the R script's profile (heights above ground, cm), or None if it has no typed layer."""
    from snowagent.lab.competition import scoring as S

    hs = S.truth_depth(p)
    if not hs:
        return None
    ly = [{"top": round((hs - lyr.top_depth_m) * 100, 2), "gtype": gtype(lyr.grain_primary),
           "hardness": lyr.hardness_index if lyr.hardness_index is not None else S.hardness_index(lyr.hardness)}
          for lyr in p.layers]
    ly = [x for x in ly if x["gtype"] and x["top"] > 0]
    return {"hs": round(hs * 100, 2), "layers": ly} if ly else None


def forecast_profile(pred: dict | None) -> dict | None:
    """A cached forecast as the R script's profile: median depths, layers present at 0.5 or more."""
    from snowagent.lab.competition import scoring as S

    if not pred or pred.get("status") != "ok" or not pred.get("bulk_state"):
        return None
    hs = (pred["bulk_state"].get("snow_depth_m") or {}).get("p50")
    if not hs or hs <= 0:
        return None
    ly = []
    for lyr in pred.get("layers") or []:
        if lyr.get("probability_present", 1) < 0.5:
            continue
        g = gtype(lyr["grain_form"][0] if lyr.get("grain_form") else None)
        top = (hs - lyr["top_depth_m"]["p50"]) * 100
        if g and top > 0:
            ly.append({"top": round(top, 2), "gtype": g, "hardness": S.hardness_index(lyr.get("hardness"))})
    seen, out = set(), []  # R needs strictly increasing heights
    for x in sorted(ly, key=lambda x: -x["top"]):
        if x["top"] not in seen:
            seen.add(x["top"])
            out.append(x)
    return {"hs": round(hs * 100, 2), "layers": out} if out else None


@lru_cache(maxsize=1)
def unavailable_reason() -> str | None:
    """None when the published measure can run here; otherwise why not (the check goes on without it)."""
    if os.environ.get("SNOWAGENT_PUBLISHED", "").lower() in ("off", "0", "no", "false"):
        return "switched off (SNOWAGENT_PUBLISHED=off)"
    if not shutil.which("Rscript"):
        return "R is not installed (Rscript not found)"
    probe = '.libPaths(c("/root/R/library", .libPaths())); suppressMessages(library(sarp.snowprofile.alignment))'
    try:
        r = subprocess.run(["Rscript", "-e", probe], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"R could not start ({exc})"
    if r.returncode != 0:
        return "R package sarp.snowprofile.alignment is not installed"
    return None


def align(payload: list[dict], chunks: int = 4, timeout: int = 7200) -> dict[str, dict]:
    """{id: {"sim", "sim_rescaled", "error"}} for [{"id", "ref", "query"}], in ``chunks`` parallel R processes."""
    parts = [p for p in (payload[i::chunks] for i in range(chunks)) if p]

    def one(part: list[dict]) -> list[dict]:
        with tempfile.TemporaryDirectory() as d:
            fi, fo = Path(d) / "in.json", Path(d) / "out.json"
            fi.write_text(json.dumps(part))
            subprocess.run(["Rscript", str(SCRIPT), str(fi), str(fo)], check=True, capture_output=True, text=True,
                           timeout=timeout)
            return json.loads(fo.read_text())

    if not parts:
        return {}
    with ThreadPoolExecutor(len(parts)) as ex:
        return {r["id"]: r for rs in ex.map(one, parts) for r in rs}


def score_pairs(refs: list, genomes: list, ctx, keys: dict | None = None) -> tuple[dict, str | None]:  # noqa: ANN001
    """``({(case_id, genome_hash): sim}, reason)`` for every held-out case and genome, from the evaluation cache.
    ``reason`` is None when the measure ran, else why it did not (and the dict is empty)."""
    from snowagent.lab.competition.truth import scoring_truth

    why = unavailable_reason()
    if why:
        return {}, why
    payload = []
    for r in refs:
        try:
            ref = truth_profile(scoring_truth(r.case_dir, r.manifest).truth_profile)
        except Exception:  # noqa: BLE001 - a case without a scorable pit has no published score
            continue
        if not ref:
            continue
        for g in genomes:
            k = keys[(g.genome_hash, r.case_hash)] if keys else ctx.key(g, r)
            e = ctx.cache.get(k) or {}
            q = forecast_profile(e.get("prediction"))
            if q:
                payload.append({"id": f"{r.case_id}|{g.genome_hash}", "ref": ref, "query": q})
    try:
        res = align(payload)
    except (OSError, subprocess.SubprocessError) as exc:
        return {}, f"R run failed ({exc.__class__.__name__})"
    out = {}
    for pid, v in res.items():
        if v.get("sim") is not None:
            case_id, gh = pid.rsplit("|", 1)
            out[(case_id, gh)] = float(v["sim"])
    return out, None


def summarise(holdout, seed: int = 0) -> dict:  # noqa: ANN001 - the check's held-out rows (pandas)
    """Per role: mean published similarity (x100) and cases; differences evolved minus each bar over the cases
    both have, with a 90% range from resampling cases. Empty when no row has the measure."""
    import numpy as np

    if "published_sim" not in holdout or holdout["published_sim"].notna().sum() == 0:
        return {}
    d = holdout.dropna(subset=["published_sim"])
    piv = d.pivot_table(index="case_id", columns="role", values="published_sim", aggfunc="mean")
    out: dict = {"note": NOTE, "roles": {}}
    for role in piv.columns:
        v = piv[role].dropna()
        out["roles"][role] = {"mean": round(float(v.mean()) * 100, 2), "cases": int(len(v))}
    rng = np.random.default_rng(seed)
    for bar in ("incumbent", "main", "start"):
        if "evolved" not in piv or bar not in piv:
            continue
        diff = (piv["evolved"] - piv[bar]).dropna().to_numpy() * 100
        if not len(diff):
            continue
        boot = rng.choice(diff, size=(2000, len(diff)), replace=True).mean(axis=1)
        out[f"evolved_minus_{bar}"] = {"mean": round(float(diff.mean()), 2), "cases": int(len(diff)),
                                       "range90": [round(float(np.percentile(boot, 5)), 2),
                                                   round(float(np.percentile(boot, 95)), 2)]}
    return out
