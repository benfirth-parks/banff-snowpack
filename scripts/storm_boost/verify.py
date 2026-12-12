"""Score real runs of candidate rules (engine.py --rules) per winter against raw, with the forecast check's scoring.
    python scripts/storm_boost/verify.py DIR
"""
import importlib.util
import json
import sys
from pathlib import Path

_s = importlib.util.spec_from_file_location("fit", Path(__file__).with_name("fit.py"))
fit = importlib.util.module_from_spec(_s)
_s.loader.exec_module(fit)

recs = fit.load(sys.argv[1])
names = sorted({k for r in recs for k in r["runs"]})
seasons = sorted({r["season"] for r in recs})
out = {}
for n in names:
    df = fit.rows_for(recs, run=n)
    out[n] = {"all": fit.fc.summarize(df), "loss": fit.loss(df),
              "by_season": {int(s): fit.loss(d) for s, d in df.groupby("season")},
              "by_plot": {p: fit.loss(d) for p, d in df.groupby("plot")}}
    print(n, round(out[n]["loss"], 3), {k: round(v, 3) for k, v in out[n]["by_season"].items()},
          {k: round(v, 3) for k, v in out[n]["by_plot"].items()}, flush=True)
Path(sys.argv[1], "verify.json").write_text(json.dumps(out, indent=1))
