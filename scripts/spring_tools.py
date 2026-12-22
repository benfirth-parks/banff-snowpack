"""Helpers for the spring retrain and its dress rehearsal (ADR-291). Read only: nothing here trains or picks.

  python scripts/spring_tools.py case-ids --season 2025-2026 [--data-root data/lab] [--plots bow,goat,simp]
      [--types next_pit,forecast_h72] > ids.txt
      the winter's scorable case ids (never sealed-test), one per line, for `lab compete --case-id`.
  python scripts/spring_tools.py store RUN_DIR OUT.jsonl --role GENOME_OR_LABEL=NAME [...] [--data-root data/lab]
      a competition run's scores as blind-test store rows (archive/blind_test/<season>/scores.jsonl columns), so
      `snowagent lab spring blind-final --store OUT.jsonl` can rehearse the official verdict on a past winter.
      --role maps an agent (its id, genome hash prefix or label) to the store's agent id, e.g. standard / frozen.
  python scripts/spring_tools.py published RUN_DIR OUT.csv --role ... [--data-root data/lab]
      the published measure (Herla similarity, ADR-237) of the same run, as case_id,agent_id,similarity.

Research and decision support only, not an avalanche forecast."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd


def _cases(root: Path):
    from snowagent.lab.competition.runner import select_cases
    from snowagent.lab.storage.paths import LabPaths

    return select_cases(LabPaths(root), "all")


def case_ids(season: str, root: Path, plots: list[str] | None, types: list[str] | None) -> list[str]:
    out = []
    for _, m in _cases(root):
        site = str(getattr(m.site_code, "value", m.site_code))
        if m.season != season or (plots and site not in plots) or (types and m.case_type.value not in types):
            continue
        out.append(m.case_id)
    return sorted(out)


def _role(row: dict, roles: dict[str, str]) -> str | None:
    for key, name in roles.items():
        aid, gh = str(row.get("agent_id", "")), str(row.get("genome_hash", ""))
        if key in (row.get("agent_id"), row.get("label"), row.get("family")) or aid.startswith(key) \
                or gh.startswith(key):
            return name
    return None


def store(run_dir: Path, out: Path, roles: dict[str, str], root: Path) -> int:
    from snowagent.lab.competition.scoring import SCORING_VERSION

    man = {m.case_id: m for _, m in _cases(root)}
    df = pd.read_parquet(run_dir / "scores.parquet")
    rows = []
    for r in df.to_dict("records"):
        name = _role(r, roles)
        if name is None:
            continue
        m = man[r["case_id"]]
        rec = {"case_id": r["case_id"], "agent_id": name, "name": r.get("label"), "scoring_version": SCORING_VERSION,
               "site_code": str(getattr(m.site_code, "value", m.site_code)), "case_type": m.case_type.value,
               "pit_utc": pd.Timestamp(m.valid_time).isoformat(), "status": r.get("status", "ok")}
        for k in ("composite", "snow_depth", "layer_structure", "critical_layers", "uncertainty", "robustness"):
            v = r.get(k)
            rec[k] = None if v is None or (isinstance(v, float) and v != v) else float(v)
        rows.append(rec)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(x, sort_keys=True, default=str) + "\n" for x in rows))
    return len(rows)


def published(run_dir: Path, out: Path, roles: dict[str, str], root: Path) -> int:
    from snowagent.lab.competition.truth import scoring_truth
    from snowagent.lab.training import published as P

    why = P.unavailable_reason()
    if why:
        raise SystemExit(f"published measure unavailable: {why}")
    dirs = {m.case_id: (d, m) for d, m in _cases(root)}
    payload, meta = [], {}
    for f in sorted((run_dir / "cases").glob("*.json")):
        rec = json.loads(f.read_text())
        if not rec.get("truth_used"):
            continue
        d, m = dirs[rec["case_id"]]
        ref = P.truth_profile(scoring_truth(d, m).truth_profile)
        for row in rec["rows"]:
            name = _role(row, roles)
            if name is None:
                continue
            key = f"{rec['case_id']}|{name}"
            meta[key] = (rec["case_id"], name)
            q = P.forecast_profile(rec["predictions"].get(row["agent_id"]))
            if ref and q:
                payload.append({"id": key, "ref": ref, "query": q})
    res = P.align(payload)
    rows = [{"case_id": c, "agent_id": a, "similarity": (res.get(k) or {}).get("sim")} for k, (c, a) in meta.items()]
    pd.DataFrame(rows).to_csv(out, index=False)  # a forecast with no layers to align stays empty and counts 0
    return len(rows)


def main(argv: list[str]) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("case-ids")
    a.add_argument("--season", required=True)
    a.add_argument("--data-root", type=Path, default=Path("data/lab"))
    a.add_argument("--plots", default="")
    a.add_argument("--types", default="")
    for name in ("store", "published"):
        b = sub.add_parser(name)
        b.add_argument("run_dir", type=Path)
        b.add_argument("out", type=Path)
        b.add_argument("--role", action="append", default=[], help="AGENT=NAME")
        b.add_argument("--data-root", type=Path, default=Path("data/lab"))
    ns = ap.parse_args(argv)
    if ns.cmd == "case-ids":
        split = lambda s: [x for x in s.split(",") if x] or None  # noqa: E731
        for c in case_ids(ns.season, ns.data_root, split(ns.plots), split(ns.types)):
            print(c)
        return
    roles = dict(r.split("=", 1) for r in ns.role)
    n = (store if ns.cmd == "store" else published)(ns.run_dir, ns.out, roles, ns.data_root)
    print(f"wrote {n} rows to {ns.out}", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])
