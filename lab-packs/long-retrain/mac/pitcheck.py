"""After the pit rebuild: python pitcheck.py OLD.jsonl NEW.jsonl. Counts records, how many differ (PR 308 changed about 30),
and the layer count of the Parker Ridge 2009-03-05 pit (empty before PR 308). Prints no pit content."""
import json
import sys


def load(p):
    out = {}
    for line in open(p):
        if line.strip():
            r = json.loads(line)
            out[r.get("profile_id") or json.dumps(r, sort_keys=True)[:200]] = r
    return out


old, new = (load(p) for p in sys.argv[1:3])
diff = [k for k in new if k in old and old[k] != new[k]]
print("records old", len(old), "new", len(new), "only old", len(set(old) - set(new)), "only new", len(set(new) - set(old)),
      "changed", len(diff))
for k, r in new.items():
    s = json.dumps(r)
    if "2009-03-05" in s and "arker" in s:
        print("Parker 2009-03-05 layers:", len(r.get("layers") or []))
