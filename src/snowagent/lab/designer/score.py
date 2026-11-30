"""Score one version of the rules on the training winters. Run in a subprocess whose PYTHONPATH points at the
candidate's own ``src`` copy, so a candidate's code never touches the checkout.

usage: python -m snowagent.lab.designer.score --genome G.json --out scores.parquet [--workers 4]
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

# Never scored by the designer: the locked test winters (ADR-083) and this winter's blind test and anything later.
FORBIDDEN_SEASONS = frozenset({"2023-2024", "2024-2025", "2025-2026"})
FIRST_BLIND = "2026-2027"


def allowed_season(season: str) -> bool:
    return season not in FORBIDDEN_SEASONS and season < FIRST_BLIND


def training_cases(paths) -> list:
    from snowagent.lab.competition.runner import select_cases

    return [(p, m) for p, m in select_cases(paths, "all") if allowed_season(m.season)]


def main(argv: list[str] | None = None) -> None:
    from snowagent.lab.competition.runner import EngineSpec, run_competition
    from snowagent.lab.genome import load_genome
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.storage.paths import LabPaths

    ap = argparse.ArgumentParser()
    ap.add_argument("--genome", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--data-root", default="data/lab")
    ap.add_argument("--config", default="config/lab.yaml")
    ap.add_argument("--run-id", default=None)
    ap.add_argument(
        "--limit",
        type=int,
        default=None,
        help="first N training cases (a quick smoke test)",
    )
    a = ap.parse_args(argv)
    cfg = load_lab_config(Path(a.config))
    paths = LabPaths(Path(a.data_root))
    genome = load_genome(Path(a.genome), cfg.genome)
    cases = training_cases(paths)
    if a.limit:
        cases = cases[: a.limit]
    meta = {m.case_id: m for _, m in cases}
    t0 = time.time()
    res = run_competition(
        paths,
        cfg,
        [genome],
        case_ids=list(meta),
        workers=a.workers,
        run_id=a.run_id,
        engine=EngineSpec(kind="none"),
    )
    df = res.scores.copy()
    df = df[df["case_id"].isin(meta)]
    df["season"] = df["case_id"].map(lambda c: meta[c].season)
    df["site"] = df["case_id"].map(
        lambda c: getattr(meta[c], "site_id", None) or getattr(meta[c], "site", None)
    )
    assert all(
        allowed_season(s) for s in df["season"]
    ), "a forbidden winter reached the designer"
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out)
    comp = float(df["composite"].mean()) if "composite" in df else math.nan
    print(
        json.dumps(
            {
                "cases": int(len(df)),
                "composite": comp,
                "seconds": round(time.time() - t0, 1),
                "run_dir": str(res.run_dir),
            }
        )
    )


if __name__ == "__main__":
    main()
