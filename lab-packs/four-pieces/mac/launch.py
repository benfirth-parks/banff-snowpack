"""Start both chains detached, so closing the Terminal window does not stop them. Resumable: run it again after a stop.
Run it from the Mac's Terminal app: a start made from inside Claude has died when Claude quit (24 Dec 2026)."""
import os
import subprocess
import sys
from pathlib import Path

H = Path.home()
OUT = H / "four-pieces"


def runs(seeds):
    return " ".join([f"Q-{b}-{s}" for s in seeds for b in (1, 2)] + [f"{a}-{b}-{s}" for a in ("WS", "W0", "PS") for s in seeds for b in (1, 2)])


CHAINS = {"A": runs((41, 42, 43)), "B": runs((44, 45, 46))}
ROUNDS = "rounds" in sys.argv[1:]  # launch.py rounds: no training, only scores earlier rounds of the finished trainings (rounds-card.md)
if ROUNDS:
    CHAINS = {n: " ".join(f"R{k}-{b}-{s}" for k in (12, 30) for s in ss for b in (1, 2)) for n, ss in (("A", (41, 42, 43)), ("B", (44, 45, 46)))}
HEAT = "heat" in sys.argv[1:]  # launch.py heat: 12 trainings with the past sky heat and sun put right (heat-card.md)
if HEAT:
    CHAINS = {n: " ".join([f"{k}-{b}-{s}" for k in ("H", "SH") for s in ss for b in (1, 2)]) for n, ss in (("A", (41, 42, 43)), ("B", (44, 45, 46)))}
NAMES = "names" in sys.argv[1:]  # launch.py names: 6 trainings with 22 settings free and 6 with all 65, new drawing on (names-card.md)
if NAMES:
    CHAINS = {"A": "N-1-44 P-1-44 N-2-44 P-2-44 N-1-45 P-1-45", "B": "P-2-45 N-2-45 P-1-46 N-1-46 P-2-46 N-2-46"}
KIND = "names" if NAMES else "heat" if HEAT else "rounds" if ROUNDS else "chain"
(OUT / "tmp").mkdir(parents=True, exist_ok=True)
for name in list(CHAINS):
    f = OUT / f"chain-{name}.pid"
    if f.exists() and subprocess.run(["ps", "-p", f.read_text().strip()], capture_output=True).returncode == 0:
        print(f"chain {name} is already running (pid {f.read_text().strip()})")
        CHAINS.pop(name)
for name, todo in CHAINS.items():
    env = {"HOME": str(H), "USER": os.environ.get("USER", ""), "LANG": "en_US.UTF-8", "TMPDIR": str(OUT / "tmp"),
           "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
           "PY": str(H / "banff-snowpack/.venv/bin/python"), "W": "6", "RUNS": todo, **({"TABLE": f"{KIND}-{name}"} if KIND != "chain" else {})}
    with open(OUT / f"{KIND}-{name}.log", "a") as log:
        p = subprocess.Popen(["/usr/bin/nice", "-n", "10", "/usr/bin/caffeinate", "-is", "/usr/bin/nohup", "/bin/bash",
                              "lab-packs/four-pieces/mac/chain.sh"], cwd=H / f"banff-four-{name}", env=env,
                             stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    (OUT / f"chain-{name}.pid").write_text(str(p.pid))
    print("started chain", name, "pid", p.pid)
