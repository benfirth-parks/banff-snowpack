"""One training of stage 2. SIDE=O|P|R BLOCK=1|2 SEED=41 HF=<start fix> python train2.py. The outside-pick recipe (train.py) with
the side's start: O as then; P with the physics fix on (fixed); R with the eight shelved rules on and free to move or switch off."""
import json
import os
import sys
from pathlib import Path

P = Path(__file__).parent
SIDE = os.environ["SIDE"]
src = (P / "train.py").read_text()
src = src.replace('"plain-start.json"', f'"start-{SIDE}.json"').replace('"gene-plan.json"', f'"gene-plan-{SIDE}.json"')
src = src.replace('check_id=f"outpick-b{BLOCK}-s{SEED}"', f'check_id=f"rs{SIDE}-b{{BLOCK}}-s{{SEED}}"')
assert f"start-{SIDE}.json" in src and f"gene-plan-{SIDE}.json" in src and f"rs{SIDE}-b" in src
exec(compile(src, str(P / "train.py"), "exec"))
