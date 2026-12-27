"""One side's scores -> TABLE-<SIDE>.parquet and TRAINING-<SIDE>.csv. python table.py RUNS_DIR SIDE  (from that side's worktree; needs R + Herla).
Reads the finished runs named SIDE-BLOCK-SEED of that side only (each side keeps its competitions in its own data copy)."""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "src")
from snowagent.lab.benchmark.loader import read_manifest  # noqa: E402,F401
from snowagent.lab.competition.truth import load_hidden_truth  # noqa: E402
from snowagent.lab.training import published as pub  # noqa: E402


def main(runs: Path, only: str) -> None:
    blocks = json.loads((Path(__file__).parent.parent / "blocks.json").read_text())
    rows, train, pairs = [], [], []
    for name in sorted(p.parent.name for p in runs.glob(f"{only}-*-*/done")):
        side, b, seed = name.split("-")
        train.append({"side": side, "block": b, "seed": int(seed), "score": json.loads((runs / name / "training.json").read_text())["score"]})
        where = {s: g for g, ss in blocks["blocks"][b].items() for s in ss}
        cs = "loso_" + "+".join(sorted(where))
        for area, root in (("banff", Path("data/lab")), ("parker", Path("data/lab_jasper"))):
            for mode in ("hide", "pits"):
                rid = f"lr-{name}-{area}-{mode}"
                d = root / "outputs/competitions" / rid
                for r in pd.read_parquet(d / "scores.parquet").to_dict("records"):
                    rows.append({"side": side, "block": b, "group": where[r["season"]], "seed": int(seed), "area": area, "mode": mode,
                                 "season": r["season"], "case_id": r["case_id"], "status": r["status"],
                                 "composite": r["composite"], "key": f"{rid}|{r['case_id']}"})
                for f in sorted((d / "cases").glob("*.json")):
                    c = json.loads(f.read_text())
                    cd = root / "benchmark" / (f"{cs}/holdout" if area == "banff" else "all/training") / c["case_id"]
                    try:
                        ref = pub.truth_profile(load_hidden_truth(cd).truth_profile)
                    except Exception as e:  # noqa: BLE001
                        print("no truth profile", rid, c["case_id"], e)
                        continue
                    for pred in (c.get("predictions") or {}).values():
                        q = pub.forecast_profile(pred)
                        if ref and q:
                            pairs.append({"id": f"{rid}|{c['case_id']}", "ref": ref, "query": q})
    df = pd.DataFrame(rows)
    sim = {k: v.get("sim") for k, v in pub.align(pairs, chunks=6).items()}
    df["herla"] = df.key.map(sim)
    print(df.groupby(["side", "block", "area", "mode"]).agg(n=("key", "size"), failed=("composite", lambda x: x.isna().sum()),
                                                    no_herla=("herla", lambda x: x.isna().sum())).to_string())
    df.drop(columns="key").to_parquet(runs / f"TABLE-{only}.parquet")
    pd.DataFrame(train).to_csv(runs / f"TRAINING-{only}.csv", index=False)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2])
