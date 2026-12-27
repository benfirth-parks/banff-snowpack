"""python swap.py  (from ~/banff-four-A, after analyse.py wrote ~/four-pieces/swaps.json). Scores Parker for each picked Q training with
the snowfall setting (snow_mult_park) of the training that the training score picks. The picked training's own hardness fix is used."""
import json, os, subprocess, sys
from pathlib import Path
import pandas as pd
from snowagent.lab.benchmark.loader import read_manifest
H = Path.home() / "four-pieces"; O = H / "swap"; O.mkdir(exist_ok=True); inp = H / "inputs-A"; rows = []
blocks = json.loads((Path(__file__).parent.parent / "blocks.json").read_text())["blocks"]
for b, new, old in json.loads((H / "swaps.json").read_text()):
    g = json.loads((H / f"runs/Q-{b}-{new}/winner.json").read_text()); k = json.loads((H / f"runs/Q-{b}-{old}/winner.json").read_text())
    g["genes"]["snow_mult_park"] = k["genes"]["snow_mult_park"]; g.pop("genome_hash", None)
    f = O / f"Q-{b}-{new}-with-{old}.json"; f.write_text(json.dumps(g)); where = {s: x for x, ss in blocks[b].items() for s in ss}
    ids = [d.name for d in sorted(Path("data/lab_jasper/benchmark/all/training").iterdir()) if d.is_dir() and read_manifest(d).season in where]
    env = os.environ | {"SNOWAGENT_HARDFIX": str(H / f"runs/Q-{b}-{new}/winner-fix.json"), "SNOWAGENT_LAYER_ODDS": str(inp / f"odds-b{b}.json"),
                        "SNOWAGENT_BLEND_FOLDS": str(inp / "folds.json"), "SNOWAGENT_BLEND_CACHE": str(inp / "blend-cache")}
    for m in ("hide", "pits"):
        rid = f"fpswap-{b}-{new}-{old}-{m}"
        subprocess.run([sys.executable, "-m", "snowagent.cli", "lab", "compete", "--agents", str(f), "--workers", "6", "--run-id", rid, "--seed", "21",
                        *(["--hide-pits"] if m == "hide" else []), "--data-root", "data/lab_jasper", "--config", "config/lab_jasper.yaml",
                        *[a for i in ids for a in ("--case-id", i)]], check=True, env=env, stdout=subprocess.DEVNULL)
        s = pd.read_parquet(f"data/lab_jasper/outputs/competitions/{rid}/scores.parquet"); assert not (s.status == "error").any()
        rows.append(pd.DataFrame({"block": b, "new": new, "old": old, "mode": m, "group": s.season.map(where), "case_id": s.case_id, "ours": 100 * s.composite}))
pd.concat(rows).to_parquet(O / "TABLE-swap.parquet"); print("scored", len(rows), "Parker sets")
