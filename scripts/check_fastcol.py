"""Bit-for-bit check of the compiled column model against the Python reference (ADR-545).

    python scripts/check_fastcol.py                          # 40 random genomes on 60 random open-winter cases
    python scripts/check_fastcol.py --genome FILE --all      # one genome on every open-winter case
    ... --data-root data/lab_jasper    # Parker Ridge

Each case runs weather-only and, when it has one, from its start pit. Every array of the final column, the grain
classes and codes, the second types and the run notes must be equal. Reads visible cases only, never a pit's truth,
and leaves the locked and blind winters out. Exits 1 on any difference, on a case the compiled version declined, and
on a stale ``REFERENCE_SHA`` (after printing the new one: set it only once every case agrees).
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from snowagent.lab.agents import column as cm
from snowagent.lab.agents import fastcol
from snowagent.lab.agents import process as pr
from snowagent.lab.agents.common import latest_season_pit
from snowagent.lab.benchmark.loader import load_visible_case
from snowagent.lab.competition.runner import select_cases, without_pits
from snowagent.lab.genome import load_genome
from snowagent.lab.schemas.genome import AgentFamily, AgentGenome, default_spec
from snowagent.lab.storage.paths import LabPaths
from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS


def random_genome(rng: np.random.Generator, family: str) -> AgentGenome:
    """Every gene of the family drawn anew over its whole range, fixed switches included."""
    genes = {}
    for name, (_block, s) in default_spec().family_genes(family).items():
        if s.kind == "choice":
            genes[name] = str(rng.choice(s.choices))
        elif s.kind == "int":
            genes[name] = int(rng.integers(int(s.min), int(s.max) + 1))
        else:
            genes[name] = s.default if s.fixed and rng.random() < 0.5 else float(rng.uniform(s.min, s.max))
    return AgentGenome(family=AgentFamily(family), genes=genes, label="random")


def check_case(task: tuple) -> list[dict]:
    case_dir, genomes = task
    case = load_visible_case(Path(case_dir))
    out = []
    for hide in (True, False):
        c = without_pits(case) if hide else case
        pit = latest_season_pit(c)
        if not hide and pit is None:
            continue
        try:
            wx = cm.column_forcing(c, pit.t_rel_h if pit is not None else -math.inf)
        except ValueError:
            continue  # no forcing: no run in either version
        plot = str(getattr(c.site_code, "value", c.site_code))
        for raw in genomes:
            gen = AgentGenome.model_validate(raw)
            process = gen.family != AgentFamily.column
            g = pr.genes_of(gen) if process else dict(gen.genes)

            def ext(process=process, g=g):
                x = pr.ProcessExt(g) if process else cm.ColumnExt()
                x.doy = float(case.as_of_day_of_year)  # as column.simulate sets it
                return x

            t0 = time.perf_counter()
            *_, (col, notes, _i) = cm.run_hours(wx, pit, g, ext(), plot, c.horizon_hours)
            t1 = time.perf_counter()
            e = ext()
            fast = fastcol.run(cm.begin_run(wx, pit, g, e, plot), g, e, c.horizon_hours)
            t2 = time.perf_counter()
            diff = "declined" if fast is None else fastcol.same((col, notes), fast)
            if not diff and cm.element_second(col) != cm.element_second(fast[0]):
                diff = "second-type marks"
            out.append({"case": Path(case_dir).name, "hide": hide, "genome": gen.agent_id, "python_s": t1 - t0,
                        "fast_s": t2 - t1,
                        "diff": diff, "pit_second": any(col.code2), "second": any(cm.element_second(col))})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", default="data/lab")
    ap.add_argument("--genome", action="append", help="genome file(s) instead of random genomes")
    ap.add_argument("--genomes", type=int, default=40)
    ap.add_argument("--cases", type=int, default=60)
    ap.add_argument("--per-case", type=int, default=4, help="random genomes tried on each case")
    ap.add_argument("--all", action="store_true", help="every open-winter case")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if fastcol.library() is None:
        print("no compiled version on this computer: nothing to check")
        return 1
    rng = np.random.default_rng(a.seed)
    if a.genome:
        pool = [load_genome(Path(f)) for f in a.genome]
    else:
        pool = [random_genome(rng, ("process_settle", "process_melt", "column")[k % 3]) for k in range(a.genomes)]
    raw = [g.model_dump(mode="json") for g in pool]
    cases = [d for d, m in select_cases(LabPaths(Path(a.data_root)))
             if m.season not in LOCKED_TEST_WINTERS and m.season < BLIND_FROM]
    if not a.all:
        cases = [cases[k] for k in sorted(rng.choice(len(cases), min(a.cases, len(cases)), replace=False))]
    tasks = []
    for n, d in enumerate(cases):
        pick = raw if a.genome else [raw[(n * a.per_case + k) % len(raw)] for k in range(a.per_case)]
        tasks.append((str(d), pick))
    rows: list[dict] = []
    with ProcessPoolExecutor(a.workers) as ex:
        for r in ex.map(check_case, tasks, chunksize=1):
            rows += r
    bad = [r for r in rows if r["diff"]]
    for r in bad[:20]:
        print("DIFFERENT", r)
    py, fast = sum(r["python_s"] for r in rows), sum(r["fast_s"] for r in rows)
    print(f"{len(rows)} runs ({sum(r['hide'] for r in rows)} weather-only) of {len({r['genome'] for r in rows})} "
          f"genomes on {len(cases)} cases: {len(rows) - len(bad)} identical, {len(bad)} not")
    print(f"runs whose final snowpack holds a pit's second grain type: {sum(r['pit_second'] for r in rows)}; "
          f"with a second-type mark drawn: {sum(r['second'] for r in rows)}")
    if rows:
        print(f"python {1000 * py / len(rows):.0f} ms a run, compiled {1000 * fast / len(rows):.1f} ms: "
              f"{py / fast:.0f} times faster")
    sha = fastcol.reference_sha()
    if sha != fastcol.REFERENCE_SHA:
        print(f"REFERENCE_SHA is {fastcol.REFERENCE_SHA}, the rules now give {sha}")
    return int(bool(bad) or not rows or sha != fastcol.REFERENCE_SHA)


if __name__ == "__main__":
    sys.exit(main())
