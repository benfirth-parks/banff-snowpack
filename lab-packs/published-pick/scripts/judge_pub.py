"""Does keeping the run with the best PUBLISHED score on other hidden winters give a better model than today's way
(the best training score)? Written before any run of this test. Pits are the unit; judge.py does the choosing.
  python judge_pub.py TABLE.parquet TRAINING.csv BLOCKS.json      the verdict
  python judge_pub.py TABLE.parquet TRAINING.csv BLOCKS.json --power   chance of passing if new runs vary as these did"""
import json
import sys

import numpy as np
import pandas as pd

import judge

SHOW = [("banff", "hide", "herla"), ("banff", "pits", "herla"), ("banff", "hide", "composite"), ("banff", "pits", "composite"),
        ("parker", "hide", "herla"), ("parker", "pits", "herla"), ("parker", "hide", "composite"), ("parker", "pits", "composite")]
FLOOR = {"banff": -0.5, "parker": -1.0}
MAIN = SHOW[0]


def marks(tab: dict, train: dict, by: tuple = MAIN, boot: int = 2000, seed: int = 7) -> tuple[dict, dict]:
    g = {k: judge.gains(tab[by], tab[k], train) for k in SHOW}
    rng = np.random.default_rng(seed)
    bs = [judge.gains(tab[by], tab[MAIN], train, rng) for _ in range(boot)]
    m = g[MAIN]
    low = np.percentile([x["vs_average"] for x in bs], 5)
    ok = {"1 published, weather only, vs average run": m["vs_average"] >= 1 and low > 0 and min(m["vs_average_blocks"]) > 0,
          "2 same, vs today's way": m["vs_training"] >= .5 and min(m["vs_training_blocks"]) >= 0,
          "3 Banff guards vs today's way": all(g[k]["vs_training"] >= FLOOR["banff"] for k in SHOW[1:4]),
          "4 Parker guards vs today's way": all(g[k]["vs_training"] >= FLOOR["parker"] for k in SHOW[4:])}
    return ok, g


def load(table: str, training: str, blocks: str) -> tuple[pd.DataFrame, dict]:
    d = pd.read_parquet(table)
    d["half"] = (d.composite + d.herla) / 2
    where = {s: (b, g) for b, gs in json.load(open(blocks))["blocks"].items() for g, ss in gs.items() for s in ss}
    if any(where.get(s) != (b, g) for b, g, s in d[["block", "group", "season"]].drop_duplicates().itertuples(index=False)):
        raise SystemExit("a scored winter is not in its block and group")
    t = pd.read_csv(training, dtype={"block": str})
    return d, {(b, s): x for b, s, x in t[["block", "seed", "score"]].itertuples(index=False)}


def report(d: pd.DataFrame, train: dict) -> None:
    tab = {k: judge.tables(judge.pits(d, k[2], k[0], k[1])) for k in SHOW}
    for name, by in (("PUBLISHED (the test)", MAIN), ("half and half (shown only)", "half")):
        if by == "half":
            tab["half"] = judge.tables(judge.pits(d, "half", "banff", "hide"))
        ok, g = marks(tab, train, by)
        print("== choose on", name)
        for k in SHOW:
            rng = np.random.default_rng(7)
            bs = [judge.gains(tab[by], tab[k], train, rng) for _ in range(1000)]
            line = [f"{c} {g[k][c]:+.2f} ({np.percentile([x[c] for x in bs], 5):+.2f} to {np.percentile([x[c] for x in bs], 95):+.2f})"
                    f" blocks {'/'.join(f'{x:+.2f}' for x in g[k][c + '_blocks'])}" for c in ("vs_average", "vs_training")]
            print(" ", *k, "|", " | ".join(line))
        for m, v in ok.items():
            print("  mark", m, "MET" if v else "not met")
        print("  VERDICT", "PASS" if all(ok.values()) else "FAIL")


def power(d: pd.DataFrame, train: dict, sims: int = 300) -> None:
    """Redraw ten runs a block from the stored ten; 'no link' gives every other group another run's scores."""
    tab = {k: judge.tables(judge.pits(d, k[2], k[0], k[1])) for k in SHOW}
    rng = np.random.default_rng(5)
    hits = []
    for _ in range(sims):
        new, tr = {k: {} for k in SHOW}, {}
        for b in tab[MAIN]:
            seeds = tab[MAIN][b]["seeds"]
            i = rng.integers(0, len(seeds), len(seeds))
            for k in SHOW:
                x = tab[k][b]
                cols = [x["seeds"].index(seeds[j]) for j in i]
                new[k][b] = x | {"seeds": list(range(len(i))), "sum": x["sum"][:, cols]}
            tr |= {(b, n): train[(b, seeds[j])] + rng.normal(0, 1e-6) for n, j in enumerate(i)}
        ok, _ = marks(new, tr, boot=150)
        hits.append(list(ok.values()))
    h = np.array(hits)
    print("chance each mark is met", dict(zip(ok, h.mean(0).round(2))), "all", h.all(1).mean().round(2))


if __name__ == "__main__":
    sys.path.insert(0, ".")
    df, tr = load(*sys.argv[1:4])
    power(df, tr) if "--power" in sys.argv else report(df, tr)
