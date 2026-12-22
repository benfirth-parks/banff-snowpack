"""Scores for rule_fix_pits.py: layer-type match, weak layers, crusts (matched / false) and depth per variant, and
the leave-one-winter-out choice among variants (exploratory, 2026-12-22)."""
import glob
import json
from pathlib import Path

import pandas as pd

from snowagent.obs.region_check import _spans, compare_pit, grain_class, model_rows, pit_rows

OUT = Path("data/raw/region_terrain/rule_fix")


def score(variant: str) -> pd.DataFrame:
    rows = []
    for r in json.loads((OUT / f"{variant}.json").read_text()):
        if "error" in r or not r.get("layers"):
            continue
        tr = json.load(open(glob.glob(f"observations/transcriptions/*/{r['id']}.json")[0]))
        c = compare_pit(tr, r["layers"])
        if c.get("layer_type_match") is None:
            continue
        hs, prow = pit_rows(tr)
        mrow = model_rows(r["layers"])
        hm = mrow[-1]["top"]
        pc = _spans(prow, lambda x: x["crust"])
        mc = _spans(mrow, lambda x: grain_class(x["g"]) == "crust")
        tol = max(10.0, 0.15 * hs)
        hit = sum(any(m[0] * hs / hm - tol <= p[1] and p[0] <= m[1] * hs / hm + tol for p in pc) for m in mc)
        found = sum(any(m[0] * hs / hm - tol <= p[1] and p[0] <= m[1] * hs / hm + tol for m in mc) for p in pc)
        w = c["weak_layers"]
        rows.append({"id": r["id"], "winter": r["season0"], "group": "plot" if r["group"] == "plot" else "away",
                     "match": 100 * c["layer_type_match"], "depth_miss": abs(c["depth_diff_cm"]),
                     "weak_found": w["found"], "weak_false": w["map_extra"], "weak_pit": w["pit"],
                     "crust_map": len(mc), "crust_hit": hit, "crust_false": len(mc) - hit, "crust_pit": len(pc),
                     "pit_crust_found": found, "sh_map": c["surface_hoar"]["map"]})
    return pd.DataFrame(rows).set_index("id")


def line(name: str, d: pd.DataFrame, b: pd.DataFrame) -> str:
    d, b = d.loc[d.index.intersection(b.index)], b.loc[b.index.intersection(d.index)]
    dw = (d.groupby("winter").match.mean() - b.groupby("winter").match.mean())
    return (f"{name:14} n={len(d):3d} match {d.match.mean():5.1f} ({d.match.mean() - b.match.mean():+.1f})  away "
            f"{d[d.group == 'away'].match.mean():5.1f} plots {d[d.group == 'plot'].match.mean():5.1f}  winters better "
            f"{(dw > 0).sum()}/{len(dw)}  weak found {d.weak_found.sum()} false {d.weak_false.sum()}  crusts map "
            f"{d.crust_map.sum()} hit {d.crust_hit.sum()} false {d.crust_false.sum()} (pits {d.crust_pit.sum()}, "
            f"found {d.pit_crust_found.sum()})  depth miss {d.depth_miss.median():.1f}  SH {d.sh_map.sum()}")


def lowo(S: dict[str, pd.DataFrame], names: list[str], col: str = "match") -> tuple[pd.DataFrame, dict]:
    """For each winter the variant with the best mean on the other winters is scored on it."""
    base = S["base"]
    parts, picks = [], {}
    for w in sorted(base.winter.unique()):
        best = max(names, key=lambda v: S[v][S[v].winter != w][col].mean())
        picks[int(w)] = best
        parts.append(S[best][S[best].winter == w])
    return pd.concat(parts), picks


def report(variants: list[str] | None = None) -> None:
    names = variants or sorted(p.stem for p in OUT.glob("*.json"))
    S = {v: score(v) for v in names}
    b = S["base"]
    for v in names:
        print(line(v, S[v], b))
    for label, group in (("grain settings", [v for v in names if v == "base" or v.startswith("s")]),
                         ("all settings", names)):
        if len(group) > 1:
            d, picks = lowo(S, group)
            print(line(f"LOWO {label}", d, b), picks)


if __name__ == "__main__":
    report()
