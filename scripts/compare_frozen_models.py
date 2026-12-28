"""Do the frozen blind-test models forecast the same on two computers? (owner's ask of 2026-12-28)

  python scripts/compare_frozen_models.py run OUT.csv.gz [--workers 4]
      forecasts every case of the open past winters (never a locked or blind winter) with both frozen 2026-27 entries
      of the lab's own model, from the last pit and weather-only, and stores every score. Run from a repository root
      whose cases were built by scripts/rebuild_scores.sh.
  python scripts/compare_frozen_models.py compare A.csv.gz B.csv.gz
      says whether every number is the same. Exit 0: exact, or the same to rounding (1e-9).

The scores are not a test of the models, which were trained on these winters: only their equality is of interest.
Research and decision support only, not an avalanche forecast."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRIES = {"main": "process_settle-991196ba50", "candidate": "process_settle-eca70207d4"}


def run(out: Path, workers: int) -> None:
    import pandas as pd

    from snowagent.lab.competition.runner import EngineSpec, run_competition
    from snowagent.lab.genome import make_genome
    from snowagent.lab.services.rebuild import AREAS, MODES, open_cases, table, write_scores
    from snowagent.lab.settings import load_lab_config
    from snowagent.lab.storage.paths import LabPaths
    from snowagent.ops.blind_test import frozen_fix, frozen_odds

    tag = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    frames = []
    for entry, agent in ENTRIES.items():
        rec = json.loads((ROOT / f"tests/fixtures/blind_frozen_2026-27_{entry}.json").read_text())
        for area, (name, root, config) in AREAS.items():
            cfg = load_lab_config(config)
            genome = make_genome(rec["genome"]["family"], rec["genome"]["genes"], cfg.genome)
            os.environ["SNOWAGENT_HARDFIX"] = str(frozen_fix(ROOT, rec["season"], agent, genome))
            os.environ.pop("SNOWAGENT_LAYER_ODDS", None)
            if (odds := frozen_odds(ROOT, rec["season"], agent, genome)) is not None:
                os.environ["SNOWAGENT_LAYER_ODDS"] = str(odds)
            ids = open_cases(root)
            for mode, words in MODES.items():
                print(f"{entry}: {name}, {words}, {len(ids)} forecasts", flush=True)
                res = run_competition(LabPaths(root), cfg, [genome], case_ids=ids, workers=workers,
                                      run_id=f"frozen-{tag}-{entry}-{area}-{mode}",
                                      engine=EngineSpec(kind="none", hide_pits=mode == "hide"))
                frames.append(res.scores.assign(area=area, mode=f"{entry}-{mode}"))
    write_scores(out, table(pd.concat(frames, ignore_index=True)))
    print(f"wrote {out}")


def compare_files(a: Path, b: Path) -> bool:
    from snowagent.lab.services.rebuild import compare, read_scores

    rep = compare(read_scores(b), read_scores(a))
    print(json.dumps(rep, indent=1))
    return rep["verdict"] != "different"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("out", type=Path)
    r.add_argument("--workers", type=int, default=4)
    c = sub.add_parser("compare")
    c.add_argument("a", type=Path)
    c.add_argument("b", type=Path)
    ns = ap.parse_args(argv)
    if ns.cmd == "run":
        run(ns.out, ns.workers)
        return 0
    return 0 if compare_files(ns.a, ns.b) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
