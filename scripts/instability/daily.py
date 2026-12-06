"""Rockies model step 3: Carver's daily (18 UTC) columns as the site runs them, 2012-13..2022-23, with features.
usage: python daily.py OUT_DIR [--workers 4]"""
import json, sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 4
PLOTS = sys.argv[sys.argv.index("--plots") + 1].split(",") if "--plots" in sys.argv else ["bow_summit", "goats_eye", "simpson"]


def job(a):
    plot, y = a
    f = out / f"{plot}_{y}.json"
    if f.is_file():
        return a, "cached"
    sys.argv = ["x", "/tmp/unused"]
    src = open(str(Path(__file__).with_name("extract.py"))).read().split("def job")[0]
    ns = {}
    exec(src, ns)
    from snowagent.ops import main_model as mm
    mm._instability = lambda col, g, ts: {"f": ns["features"](col, g)} if len(col) else None
    try:
        r = mm.run_main_season(plot, y, mm.load_main(Path("config/site_main_model.json")))
        days = {p["t"]: p["I"]["f"] for p in r["nowcast"] if p.get("I")}
        f.write_text(json.dumps({"plot": plot, "season": f"{y}-{y+1}", "mode": r["mode"], "days": days},
                                separators=(",", ":")))
        return a, f"{len(days)} days ({r['mode']})"
    except Exception:  # noqa: BLE001
        import traceback
        return a, "FAILED " + traceback.format_exc()[-600:]


if __name__ == "__main__":
    todo = [(p, y) for y in range(2012, 2023) for p in PLOTS]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for fu in as_completed([pool.submit(job, t) for t in todo]):
            print(*fu.result(), flush=True)
