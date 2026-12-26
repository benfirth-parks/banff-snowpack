"""The models file for ``snowagent-infoex bank`` (ADR-795): stored models and their scores on hidden pits. All public.

usage: python scripts/build_infoex_model_bank.py BANK.json SCORES.parquet GENES.json OUT.json

BANK.json lists the stored models (id, family, genome, fix, groups, hidden, tags, count). SCORES.parquet has one row per model,
case and mode with the composite score on that model's hidden winters. GENES.json holds the settings the scores were made with
on top of each stored model: ``{"all": {...}, "unless_tag": {"<tag>": {...}}}``. The pit score is Banff, weather-only.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

from snowagent.infoex.bank import FORMAT
from snowagent.infoex.train import LAST_OPEN


def main() -> None:
    bank_f, scores_f, genes_f, out = (Path(x) for x in sys.argv[1:5])
    genes = json.loads(genes_f.read_text())
    d = pd.read_parquet(scores_f)
    d = d[(d["area"] == "banff") & (d["mode"] == "hide")]
    assert not d.duplicated(["model", "case_id"]).any(), "one variant only, please"
    pit = d["case_id"].str.rsplit("_", n=1).str[0]
    d = d.assign(half=pit.map(lambda p: "half_a" if hashlib.sha256(p.encode()).digest()[0] % 2 else "half_b"))
    models, fixes = [], {}
    for m in json.loads(bank_f.read_text()):
        x = d[d["model"] == m["id"]]
        if not m["count"] or x.empty:
            continue
        assert set(x["season"]) <= set(m["hidden"]) and max(m["hidden"]) <= LAST_OPEN, m["id"]
        g = json.loads((bank_f.parent / m["genome"]).read_text())
        g = g.get("genome", g)
        g = {"schema_version": g["schema_version"], "family": g["family"], "genes": g["genes"] | genes["all"]}
        for tag, extra in genes.get("unless_tag", {}).items():
            g["genes"] |= {} if tag in m["tags"] else extra
        fix = (bank_f.parent / m["fix"]).read_bytes()
        key = hashlib.sha256(fix).hexdigest()[:12]
        fixes[key] = json.loads(fix)
        halves = x.groupby("half")["composite"].mean() * 100
        models.append({"id": m["id"], "family": m["family"], "group": m["groups"], "hidden": m["hidden"], "fix": key, "genome": g,
                       "pits": round(float(x["composite"].mean() * 100), 3), **{k: round(float(halves[k]), 3) for k in ("half_a", "half_b")}})
    out.write_text(json.dumps({"format": FORMAT, "models": models, "fixes": fixes}))
    print(len(models), "models,", len(fixes), "hardness fixes,", round(out.stat().st_size / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
