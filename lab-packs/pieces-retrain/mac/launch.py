"""Start the two chains detached from whatever started them, so quitting that app does not stop them. Resumable."""
import os
import subprocess
import sys
from pathlib import Path

H = Path.home()
OUT = H / "pieces-retrain"
CHAINS = {
    "P": "P-1-41 P-2-41 P-1-42 P-2-42 P-1-43 P-2-43 P-1-44 P-2-44 P-1-45",
    "W": "W-1-44 W-2-44 W-1-45 W-2-45 W-1-46 W-2-46 P-2-45 P-1-46 P-2-46",
}
(OUT / "tmp").mkdir(parents=True, exist_ok=True)
for name in CHAINS:
    f = OUT / f"chain-{name}.pid"
    if f.exists() and subprocess.run(["ps", "-p", f.read_text().strip()], capture_output=True).returncode == 0:
        sys.exit(f"chain {name} is already running (pid {f.read_text().strip()})")
for name, runs in CHAINS.items():
    env = {"HOME": str(H), "USER": os.environ.get("USER", ""), "LANG": "en_US.UTF-8", "TMPDIR": str(OUT / "tmp"),
           "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
           "PY": str(H / "banff-snowpack/.venv/bin/python"), "W": "6", "RUNS": runs}
    with open(OUT / f"chain-{name}.log", "a") as log:
        p = subprocess.Popen(["/usr/bin/nice", "-n", "10", "/usr/bin/caffeinate", "-is", "/usr/bin/nohup", "/bin/bash",
                              "lab-packs/pieces-retrain/mac/chain.sh"], cwd=H / f"banff-pieces-{name}", env=env,
                             stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (OUT / f"chain-{name}.pid").write_text(str(p.pid))
    print(name, p.pid)
