"""How often each "changed since the last pit" line held at the next pit (ADR-420): web/research-data/since_pit.json.

For every past pair of pits at a plot the main model is run from the first pit to the second, on measured weather, and
drawn exactly as the site draws it (``ops.main_model.site_rows``), three hours after the first pit and at the second.
``scripts/since_pit_rates.js`` then runs the page's own ``web/since-pit.js`` on each pair and counts.

usage (needs the lab's next-pit cases: `snowagent lab build-cases`, and `lab prepare-area jasper` for Parker Ridge):
  python scripts/build_since_pit.py extract banff OUT.parquet [--genome G.json] [--seasons 2013-2014 ...]
  python scripts/build_since_pit.py extract parker OUT.parquet
  python scripts/build_since_pit.py rates --banff B.parquet --parker P.parquet --hidden H1.parquet H2.parquet

``--hidden``: extracts of models rebuilt without the winters they are run on (set SNOWAGENT_HARDFIX to that model's own
hardness fix, and --seasons to its hidden winters). Open winters only: the locked and blind winters are never run.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import subprocess
from datetime import UTC, datetime
from multiprocessing import Pool
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "research-data" / "since_pit.json"
MAIN = ROOT / "config" / "site_main_model.json"
DATA = {"banff": "data/lab", "parker": "data/lab_jasper"}
START_H = 3.0  # the site's first profile after a pit comes 0 to 6 h later
LAYER = ["top", "bot", "grain", "hard", "rho"]


def open_season(season: str) -> bool:
    from snowagent.lab.training.loop import BLIND_FROM, LOCKED_TEST_WINTERS

    return season not in LOCKED_TEST_WINTERS and season < BLIND_FROM


def load_genome(path: Path):
    from snowagent.lab.schemas.genome import AgentGenome

    d = json.loads(Path(path).read_text())
    return AgentGenome.model_validate(d.get("genome", d))


def _snapshots(wx, pit, g: dict, plot: str, hours: list[float]) -> dict[float, tuple]:
    """The column at the first step on or after each of ``hours`` (the last step for a later one)."""
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import process as pr

    out, todo, last = {}, sorted(hours), None
    for col, _notes, i in cm.run_hours(wx, pit, g, pr.ProcessExt(g), plot, max(hours)):
        if i < 0:
            break
        while todo and wx.t[i] >= todo[0] - 1e-6:
            out[todo.pop(0)] = copy.deepcopy(col)
        last = col
    return out | {t: copy.deepcopy(last) for t in todo}


def pair_rows(task: tuple[str, str]) -> tuple[list[dict], dict | None]:
    """The four profiles of one next-pit case (pit, start, now, next), heights in cm above the ground."""
    from snowagent.lab.agents import column as cm
    from snowagent.lab.agents import process as pr
    from snowagent.lab.agents.common import latest_season_pit, pit_snow_depth
    from snowagent.lab.benchmark.loader import read_manifest
    from snowagent.lab.competition import scoring as sc
    from snowagent.lab.competition.runner import visible_case, without_pits
    from snowagent.lab.competition.truth import scoring_truth
    from snowagent.ops.main_model import site_rows

    d, g = Path(task[0]), pr.genes_of(load_genome(Path(task[1])))
    m = read_manifest(d)
    case = visible_case(d, {})
    pit, truth = latest_season_pit(case), scoring_truth(d, m).truth_profile
    if pit is None or not pit_snow_depth(pit) or not sc.truth_depth(truth):
        return [], None
    plot, end = str(getattr(case.site_code, "value", case.site_code)), float(case.horizon_hours)
    start = min(pit.t_rel_h + START_H, end)
    wx = cm.column_forcing(case, pit.t_rel_h)
    cols = _snapshots(wx, pit, g, plot, [start, end])
    bare = without_pits(case)
    alone = _snapshots(cm.column_forcing(bare, -math.inf), None, g, plot, [start, end])
    rows: list[dict] = []

    def add(who: str, hs_cm: float, layers) -> None:
        rows.extend({"pair": m.case_id, "who": who, "hs": hs_cm, "flag": x[7]} | dict(zip(LAYER, x[:5], strict=True))
                    for x in layers)

    def observed(hs_m: float, layers) -> list[list]:
        return [[(hs_m - ly.top_depth_m) * 100, max(0.0, (hs_m - ly.bottom_depth_m) * 100), ly.grain_primary,
                 ly.hardness_index if ly.hardness_index is not None else sc.hardness_index(getattr(ly, "hardness", None)),
                 None, 0, 0, 0] for ly in layers]

    hs_a, hs_b = pit_snow_depth(pit), sc.truth_depth(truth)
    add("pit", hs_a * 100, observed(hs_a, pit.layers))
    add("next", hs_b * 100, observed(hs_b, truth.layers))
    for who, t in (("start", start), ("now", end)):
        doy = float(case.as_of_day_of_year) + t / 24.0
        add(who, cols[t].hs * 100, site_rows(cols[t], g, pit, (wx, t, plot, doy), (alone[t].dz, alone[t].cls)))
    return rows, {"pair": m.case_id, "plot": plot, "season": m.season, "lag_d": (end - pit.t_rel_h) / 24}


def extract(area: str, out: Path, genome: Path, seasons: list[str] | None, workers: int) -> int:
    from snowagent.lab.competition.runner import select_cases
    from snowagent.lab.storage.paths import LabPaths

    tasks = [(str(d), str(genome)) for d, m in select_cases(LabPaths(Path(DATA[area])), "all")
             if m.case_type.value == "next_pit" and open_season(m.season) and (not seasons or m.season in seasons)]
    with Pool(workers) as pool:
        res = [r for r in pool.map(pair_rows, tasks, chunksize=2) if r[1]]
    pd.DataFrame([x for r in res for x in r[0]]).to_parquet(out)
    pd.DataFrame([r[1] for r in res]).to_parquet(pairs_file(out))
    return len(res)


def pairs_file(f: Path) -> Path:
    return f.with_name(f.stem + "-pairs.parquet")


def as_pairs(files: list[Path]) -> list[dict]:
    """The extracts as ``since_pit_rates.js`` reads them; every pair must be of an open winter."""
    out = []
    for f in files:
        meta = pd.read_parquet(pairs_file(f)).set_index("pair")
        if not all(open_season(s) for s in meta["season"]):
            raise ValueError(f"{f}: a locked or blind winter")
        for pair, d in pd.read_parquet(f).groupby("pair", sort=False):
            prof = {}
            for who, x in d.groupby("who"):
                layers = [[None if pd.isna(v) else v for v in r] for r in x[LAYER].astype(object).itertuples(index=False)]
                prof[who] = {"hs": float(x["hs"].iloc[0]),
                             "L": [r + [0, 0, int(fl)] for r, fl in zip(layers, x["flag"], strict=True)]}
            if {"pit", "next", "start", "now"} <= set(prof):
                out.append({"pair": pair, "season": meta["season"][pair], "lag_d": float(meta["lag_d"][pair]), **prof})
    return out


def count(pairs: list[dict]) -> dict:
    r = subprocess.run(["node", str(ROOT / "scripts" / "since_pit_rates.js")], input=json.dumps(pairs),
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("area", choices=sorted(DATA))
    e.add_argument("out", type=Path)
    e.add_argument("--genome", type=Path, default=MAIN)
    e.add_argument("--seasons", nargs="*")
    e.add_argument("--workers", type=int, default=4)
    r = sub.add_parser("rates")
    r.add_argument("--banff", type=Path, required=True)
    r.add_argument("--parker", type=Path, required=True)
    r.add_argument("--hidden", type=Path, nargs="+", required=True)
    a = ap.parse_args()
    if a.cmd == "extract":
        print(extract(a.area, a.out, a.genome, a.seasons, a.workers), "pairs")
        return
    table = {"version": "since-pit-1", "decision": "ADR-420", "built_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ"),
             "label": "Research and decision support only, not an avalanche forecast. Counts of past pits, not a model output.",
             "model_genome_hash": load_genome(MAIN).genome_hash,
             "banff": count(as_pairs([a.banff])), "parker": count(as_pairs([a.parker])), "hidden": count(as_pairs(a.hidden))}
    OUT.write_text(json.dumps(table, indent=1) + "\n")
    print(OUT)


if __name__ == "__main__":
    main()
