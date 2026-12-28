"""Step 2: the two answer keys, one row per winter day, from Avalanche Canada's public past bulletins for Banff, Yoho and
Kootenay (2012-13 to 2021-22). usage: python labels.py ARCHIVE_DIR OUT_CSV [AREA, default Banff]

Key A, the forecaster's own list: for each part (storm, persistent, deep) and storm sub-part, the likelihood (1 unlikely
to 5 almost certain, middle of the range) and size of the listed problem; 0 = not listed.
Key B, avalanches reported: the "avalanche summary" text of the NEXT bulletin (it describes the day just gone) searched
for avalanches and the words that name each part. Text that says nothing was seen counts as none."""
import csv
import gzip
import html
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

LIK = {"unlikely": 1, "possible": 2, "likely": 3, "verylikely": 4, "certain": 5, "almostcertain": 5}
PART = {"stormslab": "storm_slab", "windslab": "wind_slab", "dryloose": "dry_loose", "persistentslab": "persistent",
        "deeppersistentslab": "deep"}
NOTHING = re.compile(r"\b(no|nothing|nil)\b[^.]{0,40}\b(new|avalanche|observ|report|significant|activity)[^.]*", re.I)
WORDS = {
    "storm_slab": r"storm (slab|snow)|new snow (slab|avalanche)|within the (storm|new|recent)|soft slab|touchy new slab|"
                  r"(recent|new) storm|last storm|during the storm",
    "wind_slab": r"wind ?-?slab|wind-?loaded|wind load|windloaded|soft slab in (lee|the lee)|pockets of wind",
    "dry_loose": r"loose dry|dry loose|sluff|loose snow|loose avalanche|point release|dry,? loose|loose,? dry",
    "persistent": r"persistent|facet|surface hoar|(january|february|december|november|march|jan|feb|dec|nov|mar)\.? ?\d{0,2}(st|nd|rd|th)? "
                  r"(crust|layer|interface|facets|surface hoar)|weak layer|mid ?-?pack|depth hoar|basal",
    "deep": r"basal|to (the )?ground|depth hoar|deep persistent|november (crust|facet|layer)|october (crust|facet|layer)|"
            r"deep slab|deeper (weak )?layer|full depth|near the ground|bottom of the snowpack|step(ped|ping)? down",
}
WORDS = {k: re.compile(v, re.I) for k, v in WORDS.items()}
WET = re.compile(r"\bwet\b|solar|\bsun\b|sunny|warm", re.I)  # not "Sunshine", the ski area
SIZE = re.compile(r"size\s*(\d(?:\.\d)?)|(?:sz|class)\s*(\d(?:\.\d)?)|to\s+(\d\.\d)", re.I)


def text(rep):
    t = " ".join(s["content"] or "" for s in rep.get("summaries") or [] if s["type"]["value"] == "avalanche-summary")
    return re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", t))).strip()


def main(src, out, area="Banff"):
    rep = {}
    for f in sorted(Path(src).glob("*.jsonl.gz")):
        if f.name.startswith("2022"):  # one November bulletin repeated all winter
            continue
        for line in gzip.open(f, "rt"):
            r = json.loads(line)
            if area in r["area"] and r["report"]:
                rep[r["date"]] = r["report"]
    rows = []
    for d, r in sorted(rep.items()):
        if d[5:7] not in ("11", "12", "01", "02", "03", "04"):
            continue
        row = {"date": d, "winter": int(d[:4]) - (d[5:7] < "09")}
        for v in PART.values():
            row[v + "_lik"] = 0.0
            row[v + "_size"] = 0.0
        for p in r.get("problems") or []:
            k = PART.get(p["type"]["value"])
            if not k:
                continue
            q = p.get("data") or {}
            lv = [LIK[x.lower()] for x in ((q.get("likelihood") or {}).get("value") or "").split("_") if x.lower() in LIK]
            es = q.get("expectedSize") or {}
            try:
                size = (float(es["min"]) + float(es["max"])) / 2
            except (KeyError, TypeError, ValueError):
                size = 0.0
            row[k + "_lik"] = max(row[k + "_lik"], sum(lv) / len(lv) if lv else 1.0)
            row[k + "_size"] = max(row[k + "_size"], size)
        row["storm_lik"] = max(row["storm_slab_lik"], row["wind_slab_lik"], row["dry_loose_lik"])
        dr = ((r.get("dangerRatings") or [{}])[0].get("ratings") or {})
        lev = {"low": 1, "moderate": 2, "considerable": 3, "high": 4, "extreme": 5}
        for b in ("alp", "tln"):
            row["danger_" + b] = lev.get(((dr.get(b) or {}).get("rating") or {}).get("value"), "")
        # key B: the next bulletin's summary, if it is the next day's
        n = rep.get(str(date.fromisoformat(d) + timedelta(days=1)))
        t = text(n) if n else ""
        same = bool(n) and t and t == text(r)  # an unchanged text is not a new report
        row["text_ok"] = int(bool(t) and not same)
        u = NOTHING.sub(" ", t)
        sent = [s for s in re.split(r"(?<=[.!?])\s+", u) if len(s) > 8]
        for k, rx in WORDS.items():
            row[k + "_seen"] = int(any(rx.search(s) and not (k in ("dry_loose", "storm_slab") and WET.search(s)) for s in sent))
        sizes = [float(next(x for x in m if x)) for m in SIZE.findall(u)]
        sizes = [s for s in sizes if s <= 5]
        row["max_size"] = max(sizes) if sizes else ""
        rows.append(row)
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return rows


if __name__ == "__main__":
    import collections
    rows = main(*sys.argv[1:4])
    print(len(rows), "days")
    for k in WORDS:
        ok = [r for r in rows if r["text_ok"]]
        a = [r for r in ok if r[k + "_seen"]]
        print(f"{k:11s} listed {sum(r[k + '_lik'] > 0 for r in rows)}  likely+ {sum(r[k + '_lik'] >= 2.5 for r in rows)}"
              f"  seen {len(a)}/{len(ok)}  size2+ seen {sum((r['max_size'] or 0) >= 2 for r in a)}"
              f"  listed when seen {sum(r[k + '_lik'] > 0 for r in a) / max(len(a), 1):.2f}, when not "
              f"{sum(r[k + '_lik'] > 0 for r in ok if not r[k + '_seen']) / max(len(ok) - len(a), 1):.2f}")
    print(collections.Counter(r["winter"] for r in rows))
