"""Daily avalanche signals from Avalanche Canada's archived forecasts (ADR-190 step 5): one row per area and day."""
import csv, gzip, json, re, sys
from pathlib import Path
src, out = Path(sys.argv[1]), Path(sys.argv[2])
LEVEL = {"low": 1, "moderate": 2, "considerable": 3, "high": 4, "extreme": 5}
SIZE = re.compile(r"\b(?:size|sz)\.?\s*(\d(?:\.\d)?)(?:\s*(?:-|to)\s*(\d(?:\.\d)?))?", re.I)
CM = re.compile(r"(\d{2,3})\s*(?:(?:-|to)\s*(\d{2,3})\s*)?cm", re.I)
M = re.compile(r"(\d(?:\.\d)?)\s*(?:(?:-|to)\s*(\d(?:\.\d)?)\s*)?m\b(?!\w)", re.I)
def text(h): return re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", h or "")).replace("\xa0", " ").strip()
rows = []
for f in sorted(src.glob("*.jsonl.gz")):
    seen = set()
    for line in gzip.open(f, "rt"):
        r = json.loads(line); rep = r["report"] or {}
        key = (r["date"], r["area"])
        if key in seen: continue
        seen.add(key)
        av = " ".join(text(s["content"]) for s in rep.get("summaries", []) if s["type"]["value"] == "avalanche-summary")
        probs = [p["type"]["value"] for p in rep.get("problems") or []]
        dr = (rep.get("dangerRatings") or [{}])[0].get("ratings", {})
        sizes = [float(x) for m in SIZE.finditer(av) for x in m.groups() if x]
        sentences = re.split(r"(?<=[.!?])\s+", av)
        slab_s = [s for s in sentences if (re.search(r"slab|crown|fracture|persistent|deep|propagat|step(ped)? down|failed on|failing on", s, re.I)
                  or (re.search(r"avalanche|slide|release", s, re.I) and SIZE.search(s) and not re.search(r"loose|sluff|point release", s, re.I)))
                  and not re.search(r"\bno (new )?(slab )?avalanches\b", s, re.I)]
        slab_sizes = [float(x) for s in slab_s for m in SIZE.finditer(s) for x in m.groups() if x]
        crowns = []
        for s in slab_s:
            if not re.search(r"crown|deep|thick|fracture|failed|failing|down", s, re.I): continue
            for m in CM.finditer(s): crowns += [int(x) for x in m.groups() if x]
            for m in M.finditer(s): crowns += [int(float(x) * 100) for x in m.groups() if x and float(x) <= 4]
        crowns = [c for c in crowns if 10 <= c <= 400]
        rows.append({"date": r["date"], "area": "BYK" if r["area"].startswith("Banff") else "JASPER",
                     "danger_alp": LEVEL.get(dr.get("alp", {}).get("rating", {}).get("value")),
                     "danger_tln": LEVEL.get(dr.get("tln", {}).get("rating", {}).get("value")),
                     "danger_btl": LEVEL.get(dr.get("btl", {}).get("rating", {}).get("value")),
                     "persistent_problem": int(any(p in ("persistentslab", "deeppersistentslab") for p in probs)),
                     "deep_persistent_problem": int("deeppersistentslab" in probs),
                     "problems": ";".join(probs), "no_avalanches": int(bool(re.search(r"\bno (new )?avalanches\b|\bno avalanche activity\b", av, re.I))),
                     "max_size": max(sizes) if sizes else None, "slab_max_size": max(slab_sizes) if slab_sizes else None,
                     "slab_size2": int(bool(slab_sizes) and max(slab_sizes) >= 2),
                     "crowns_cm": ";".join(map(str, crowns)), "avalanche_summary": av[:1500]})
with open(out, "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
import collections
c = collections.Counter((r["area"], r["slab_size2"]) for r in rows); print(len(rows), c)
print(sum(1 for r in rows if r["crowns_cm"] and r["area"] == "BYK"), "BYK days with crown depths")
