"""Once, in the ~/banff-spring-rehearsal worktree: free the recipe's genes in the gene list and write the start (today's
main model, exactly as on the site). Run from the repo root: python $PACK/mac/prepare.py"""
import json
import re
from pathlib import Path

P = Path(__file__).parent
plan = json.loads((P / "gene-plan.json").read_text())
src = Path("config/lab.yaml").read_text()
if "wind_from" not in src or not Path("src/snowagent/lab/agents/fastcol.py").is_file():
    raise SystemExit("this checkout lacks the plot-level wind (ADR-410) or the faster model code (ADR-545)")
for g in plan["unfixed"]:
    src, n = re.subn(rf"(?m)^(\s+{g}: \{{.*?)fixed: true, ", r"\1", src)
    if n not in (0, 1) or re.search(rf"(?m)^\s+{g}: \{{.*fixed: true", src):
        raise SystemExit(f"could not free {g}")
    print("free", g, "changed" if n else "already free")
Path("config/lab.yaml").write_text(src)
Path("config/lab-heldout.yaml").write_text(src)  # hfx.py reads this name
main = json.loads(Path("config/site_main_model.json").read_text())["genome"]
(P / "main-start.json").write_text(json.dumps(main, indent=1))
print("start:", main["label"], len(main["genes"]), "genes")
