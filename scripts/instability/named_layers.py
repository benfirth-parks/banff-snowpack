"""Named weak layers in Avalanche Canada's archived bulletins (Banff Yoho Kootenay): for each day, the layers the
text names by burial date ("the Dec 10 surface hoar"), with grain words and any depth range nearby.
usage: python named_layers.py ARCHIVE_DIR OUT_JSONL"""
import gzip, json, re, sys
from datetime import date
from pathlib import Path

MON = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
DATE = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*(\d{1,2})(?:st|nd|rd|th)?\b", re.I)
GRAIN = {"SH": r"surface hoar", "FC": r"facet", "CR": r"crust", "DH": r"depth hoar"}
DEPTH = re.compile(r"(\d{2,3})\s*(?:-|to|–)\s*(\d{2,3})\s*cm|(\d{2,3})\s*cm", re.I)


def texts(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from texts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from texts(v)


def layers(text, day):
    out = []
    t = re.sub(r"<[^>]+>", " ", text)
    for sent in re.split(r"(?<=[.!?])\s+", t):
        for m in DATE.finditer(sent):
            mon, d = MON[m.group(1)[:3].lower()], int(m.group(2))
            if not 1 <= d <= 31:
                continue
            y = day.year if mon <= day.month else day.year - 1
            try:
                bur = date(y, mon, d)
            except ValueError:
                continue
            if not 0 < (day - bur).days < 200:
                continue
            g = [k for k, p in GRAIN.items() if re.search(p, sent, re.I)]
            if not g and not re.search(r"layer|interface|weak|persistent|buried", sent, re.I):
                continue
            dm = DEPTH.search(sent)
            dep = None
            if dm:
                a = [int(x) for x in dm.groups() if x]
                dep = [min(a), max(a)]
            out.append({"buried": bur.isoformat(), "grains": g, "depth_cm": dep, "text": sent.strip()[:240]})
    return out


if __name__ == "__main__":
    rows = {}
    for f in sorted(Path(sys.argv[1]).glob("*.jsonl.gz")):
        for line in gzip.open(f, "rt"):
            r = json.loads(line)
            s = json.dumps(r)
            if not str(r.get("area", "")).startswith("Banff"):
                continue
            day = date.fromisoformat(r.get("_date") or r.get("date") or re.search(r"\d{4}-\d{2}-\d{2}", s).group(0))
            found = {}
            for t in texts(r):
                for ly in layers(t, day):
                    k = ly["buried"]
                    found.setdefault(k, ly)
                    found[k]["grains"] = sorted(set(found[k]["grains"]) | set(ly["grains"]))
                    if found[k]["depth_cm"] is None:
                        found[k]["depth_cm"] = ly["depth_cm"]
            rows[day.isoformat()] = list(found.values())
    with open(sys.argv[2], "w") as fo:
        for d in sorted(rows):
            fo.write(json.dumps({"date": d, "layers": rows[d]}) + "\n")
    n = sum(1 for v in rows.values() if v)
    print(len(rows), "days,", n, "with named layers,", sum(len(v) for v in rows.values()), "layer mentions")
