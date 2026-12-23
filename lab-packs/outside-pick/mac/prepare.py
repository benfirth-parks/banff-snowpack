"""Once, in the outside-pick worktree on the merged main (needs ADR-410 and ADR-545): the gene list with the recipe's
17 genes free, and today's plain start. Run from the repo root: python $PACK/prepare.py"""
import json
import re
from pathlib import Path

P = Path(__file__).parent
plan = json.loads((P / "gene-plan.json").read_text())
src = Path("config/lab.yaml").read_text()
if "wind_from" not in src:
    raise SystemExit("config/lab.yaml has no wind_from: the plot-level wind change (ADR-410) is not in this checkout")
if not Path("src/snowagent/lab/agents/fastcol.py").is_file():
    raise SystemExit("no fastcol.py: the faster model code (ADR-545) is not in this checkout")
for g in plan["unfixed"]:
    src, n = re.subn(rf"(?m)^(\s+{g}: \{{.*?)fixed: true, ", r"\1", src)
    if n not in (0, 1) or re.search(rf"(?m)^\s+{g}: \{{.*fixed: true", src):
        raise SystemExit(f"could not free {g}")
    print("free", g, "changed" if n else "already free")
Path("config/lab.yaml").write_text(src)
Path("config/lab-heldout.yaml").write_text(src)  # hfx.py reads this name
start = json.loads((P / "plain-start-21dec.json").read_text())
main = json.loads(Path("config/site_main_model.json").read_text())
main = main.get("genome", main)["genes"]
g = start["genes"]
# rules on or off as on the site today: ADR-450 dropped three (still free to come back), ADR-506 keeps the step
for k in ("proc_sw_wind", "proc_sw_hoar", "proc_sw_wet", "proc_hardfix_step"):
    print(k, g.get(k), "->", main[k])
    g[k] = main[k]
(P / "plain-start.json").write_text(json.dumps(start, indent=1))
