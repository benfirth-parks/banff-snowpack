"""Report for map_train.py: hidden-winter scores of the map-only trained settings against the map as it is (M0) and
the learned guess of the region-blend test (exploratory, 2026-12-22)."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from map_train import M0, OUT, evaluate, round1_candidates

GUESS = Path("data/raw/region_terrain/blend_pits.csv")  # region-blend results (project files); v == "G2"


def boot(d: pd.DataFrame, col: str = "gain", n: int = 2000) -> tuple[float, float]:
    """90% range of the mean of d[col] over pits, resampling whole winters."""
    rng = np.random.default_rng(14)
    ws = sorted(d.winter.unique())
    by = {w: d[d.winter == w][col].to_numpy() for w in ws}
    m = [np.concatenate([by[w] for w in rng.choice(ws, len(ws))]).mean() for _ in range(n)]
    return float(np.percentile(m, 5)), float(np.percentile(m, 95))


def summary(name: str, d: pd.DataFrame, b: pd.DataFrame) -> str:
    j = d.join(b[["match"]], rsuffix="_b")
    j["gain"] = j.match - j.match_b
    lo, hi = boot(j)
    dw = j.groupby("winter").gain.mean()
    return (f"{name:28} match {d.match.mean():5.1f} ({j.gain.mean():+.1f}, 90% {lo:+.1f}..{hi:+.1f})  away "
            f"{d[d.group == 'away'].match.mean():5.1f} plots {d[d.group == 'plot'].match.mean():5.1f}  winters better "
            f"{(dw > 0).sum()}/{len(dw)}  weak found {d.weak_found.sum()} false {d.weak_false.sum()}  crusts hit "
            f"{d.crust_hit.sum()} false {d.crust_false.sum()}  depth miss {d.depth_miss.median():.1f}  pit facets/map "
            f"rounded {d.pit_fac_map_round.mean():.1f}%  pit rounded/map facets {d.pit_round_map_fac.mean():.1f}%")


def report() -> None:
    b = evaluate(M0)
    folds = json.loads((OUT / "folds.json").read_text())
    print("ROUND 1, all eight winters (seen, for reading only): gain over the map as it is")
    for g, kind, v, o in round1_candidates():
        d = evaluate(M0 | o)
        print(f"  {g:26} {kind}{v!s:9} {d.match.mean() - b.match.mean():+5.2f}  away "
              f"{d[d.group == 'away'].match.mean() - b[b.group == 'away'].match.mean():+5.2f}  false weak "
              f"{d.weak_false.sum():3d}  crust false {d.crust_false.sum():3d}  depth {d.depth_miss.median():.1f}")
    print("\nFOLDS (settings chosen without the hidden winter)")
    parts = []
    for w, f in folds.items():
        ch = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in f["genes"].items() if M0.get(k) != v}
        print(f"  hidden {w}: {ch}")
        if w != "all":
            d = evaluate(f["genes"])
            parts.append(d[d.winter == int(w)])
    lowo = pd.concat(parts)
    print()
    print(summary("map as it is (M0)", b, b))
    print(summary("TRAINED, hidden winters", lowo, b))
    full = evaluate(folds["all"]["genes"])
    print(summary("trained on all 8 (seen)", full, b))
    if GUESS.exists():
        g = pd.read_csv(GUESS)
        g = g[g.v == "G2"].set_index("id")
        g2 = b.copy()
        g2["match"] = 100 * g.match.reindex(b.index)
        for name, d in (("map as it is", b), ("TRAINED, hidden winters", lowo)):
            j = d.join(g2[["match"]], rsuffix="_g")
            j["gain"] = j.match - j.match_g
            lo, hi = boot(j)
            dw = j.groupby("winter").gain.mean()
            print(f"vs learned guess ({g2.match.mean():.1f}; away {g2[g2.group == 'away'].match.mean():.1f}, plots "
                  f"{g2[g2.group == 'plot'].match.mean():.1f}): {name} {j.gain.mean():+.1f} (90% {lo:+.1f}..{hi:+.1f}), "
                  f"winters better {(dw > 0).sum()}/{len(dw)}")
    j = lowo.join(b[["match"]], rsuffix="_b")
    j["gain"] = j.match - j.match_b
    j["band"] = pd.cut(j.elev, [0, 1900, 2250, 4000], labels=["<1900", "1900-2250", ">=2250"])
    print("\nBy winter:", j.groupby("winter").gain.mean().round(1).to_dict())
    print("By month:", j.groupby("month").gain.agg(["mean", "size"]).round(1).to_dict("index"))
    print("By height:", j.groupby(["group", "band"], observed=True).gain.agg(["mean", "size"]).round(1).to_dict("index"))
    print("Pits better / worse / same:", int((j.gain > 0.5).sum()), int((j.gain < -0.5).sum()),
          int((j.gain.abs() <= 0.5).sum()), " SH map:", int(lowo.sh_map.sum()), "vs", int(b.sh_map.sum()))
    lowo.to_csv(OUT / "lowo_pits.csv")


if __name__ == "__main__":
    report()
