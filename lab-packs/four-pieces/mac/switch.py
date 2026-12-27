"""python switch.py IN.json OUT.json ARM   An already trained winner with pieces switched on. W0: as trained; WS, PS: all four pieces.
Every arm has the site's pit second-opinion rule on."""
import json, sys
src, out, arm = sys.argv[1:]; start = json.load(open(__file__.rsplit("/", 1)[0] + "/start-Q.json")); q = start.get("genome", start)["genes"]
base = json.load(open(__file__.rsplit("/", 1)[0] + "/../../pieces-retrain/mac/start-W.json")); w = base.get("genome", base)["genes"]
g = json.load(open(src)); second = {k: v for k, v in q.items() if k.startswith("proc_pit_second")}; assert len(second) == 4
evolve = set(json.load(open(__file__.rsplit("/", 1)[0] + "/gene-plan.json"))["evolve"])
pieces = {k: v for k, v in q.items() if w.get(k) != v}; assert not set(pieces) & evolve, set(pieces) & evolve
g["genes"].update(second if arm == "W0" else pieces); g.pop("genome_hash", None)
json.dump(g, open(out, "w"), indent=1); print(arm, len(pieces), "settings differ between the plain start and all four pieces")
