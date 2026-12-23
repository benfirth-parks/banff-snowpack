"""Pick a training run on hidden winters, score the pick on other hidden winters (outside-pick test, 23 Dec 2026).

python judge.py TABLE.parquet TRAINING.csv   judge the real runs
python judge.py --set-c ANALYSIS_DIR         the three stored set C rebuilds, one winter tested at a time (rehearsal)
python judge.py --power RUNS                    how often the pass marks are met on made-up runs

TABLE: one row per forecast: block, group, seed, area, mode (hide|pits), season, case_id, composite, herla (0-1).
TRAINING.csv: block, seed, score (the run's own training score, from its log).
Unit = pit (the forecasts of one pit averaged). Picks use Banff, weather only, our score and nothing else."""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

BOOT = 2000
CHOOSE_FROM = 5  # the method under test: train this many, keep one


def rank_weights(runs: int, k: int = CHOOSE_FROM) -> np.ndarray:
    """Chance that the run ranked r-th of ``runs`` is the best of a random ``k`` of them: the average over every
    possible set of k runs, so one lucky or unlucky set of five does not decide the test."""
    k = min(k, runs)
    return np.array([math.comb(runs - 1 - r, k - 1) for r in range(runs)]) / math.comb(runs, k)


def pits(df: pd.DataFrame, value: str, area: str, mode: str) -> pd.DataFrame:
    """Pits x seeds (points out of 100), indexed by block, group, season, pit; pits missing for any seed dropped."""
    d = df[(df.area == area) & (df["mode"] == mode)].copy()
    d["pit"] = d.case_id.str.rsplit("_", n=1).str[0]
    w = d.groupby(["block", "group", "season", "pit", "seed"])[value].mean().unstack("seed") * 100
    return w.dropna()


def tables(w: pd.DataFrame) -> dict:
    """Per block: seed totals and pit counts by winter, with the group of each winter."""
    out = {}
    for b, x in w.groupby(level="block"):
        g = x.groupby(level=["group", "season"])
        s, n = g.sum(), g.size()
        out[b] = {"seeds": list(x.columns), "group": s.index.get_level_values("group").to_numpy(),
                  "season": s.index.get_level_values("season").to_numpy(), "sum": s.to_numpy(), "n": n.to_numpy(float)}
    return out


def gains(pick: dict, test: dict, train: dict, rng=None) -> dict:
    """Each group in turn is the test; of any five runs, the one with the best mean on the block's OTHER groups is kept.
    ``rng``: resample whole winters within each group first (the same winters for picking and testing)."""
    rows = {}
    for b, p in pick.items():
        t = test[b]
        mult = {}
        for g in np.unique(p["group"]):
            ss = p["season"][p["group"] == g]
            draw = ss if rng is None else rng.choice(ss, len(ss))
            mult |= {s: float((draw == s).sum()) for s in ss}
        pm = np.array([mult[s] for s in p["season"]])
        tm = np.array([mult.get(s, 0.0) for s in t["season"]])
        by_train = np.argsort([-train[(b, s)] for s in p["seeds"]], kind="stable")
        wt = rank_weights(len(p["seeds"]))
        acc = np.zeros(4)
        for g in np.unique(t["group"]):
            o, i = p["group"] != g, t["group"] == g
            sel = (p["sum"][o] * pm[o, None]).sum(0) / (p["n"][o] * pm[o]).sum()
            n = (t["n"][i] * tm[i]).sum()
            if n == 0:
                continue
            y = (t["sum"][i] * tm[i, None]).sum(0)
            by_sel = np.argsort(-sel, kind="stable")
            out, tra = float(wt @ y[by_sel]), float(wt @ y[by_train])
            acc += [out, tra, y.mean(), n]
            if rng is None:
                rows[(b, g)] = {"top_outside": p["seeds"][by_sel[0]], "top_training": p["seeds"][by_train[0]], "pits": int(n),
                                "outside": out / n, "training": tra / n, "average_run": y.mean() / n,
                                "best_possible": y.max() / n}
        rows[(b, "all")] = {"n": acc[3], "vs_average": (acc[0] - acc[2]) / acc[3], "vs_training": (acc[0] - acc[1]) / acc[3],
                            "training_vs_average": (acc[1] - acc[2]) / acc[3]}
    n = sum(rows[(b, "all")]["n"] for b in pick)
    for k in ("vs_average", "vs_training", "training_vs_average"):
        rows[k] = sum(rows[(b, "all")][k] * rows[(b, "all")]["n"] for b in pick) / n
        rows[k + "_blocks"] = [rows[(b, "all")][k] for b in pick]
    return rows


def verdict(pick: dict, train: dict, seed: int = 7, boot: int = BOOT) -> dict:
    """Marks 1 and 4 on the picking measure (Banff, weather only, ours)."""
    r = gains(pick, pick, train)
    rng = np.random.default_rng(seed)
    bs = [gains(pick, pick, train, rng) for _ in range(boot)]
    rg = {k: np.percentile([x[k] for x in bs], [5, 95]) for k in ("vs_average", "vs_training", "training_vs_average")}
    works = r["vs_average"] >= 1.0 and rg["vs_average"][0] > 0 and min(r["vs_average_blocks"]) > 0
    better = r["vs_training"] >= 0.5 and min(r["vs_training_blocks"]) >= 0
    return {"rows": r, "ranges": rg, "works": bool(works), "better_than_training_pick": bool(better)}


def report(df: pd.DataFrame, train: dict) -> None:
    pick = tables(pits(df, "composite", "banff", "hide"))
    v = verdict(pick, train)
    print(pd.DataFrame({k: x for k, x in v["rows"].items() if isinstance(k, tuple) and k[1] != "all"}).T.to_string())
    for k in ("vs_average", "vs_training", "training_vs_average"):
        print(f"{k}: {v['rows'][k]:+.2f} (90% {v['ranges'][k][0]:+.2f} to {v['ranges'][k][1]:+.2f}), "
              f"blocks {[round(x, 2) for x in v['rows'][k + '_blocks']]}")
    print("mark 1 met:", v["works"], "| better than the training pick:", v["better_than_training_pick"])
    for area, mode, val in (("banff", "pits", "composite"), ("banff", "hide", "herla"), ("banff", "pits", "herla"),
                            ("parker", "hide", "composite"), ("parker", "pits", "composite")):
        w = pits(df, val, area, mode)
        if len(w):
            g = gains(pick, tables(w), train)
            print(f"guard {area} {mode} {val}: vs average {g['vs_average']:+.2f}, vs training pick {g['vs_training']:+.2f}, "
                  f"{len(w)} pits")


def set_c(root: Path) -> None:
    """Rehearsal: seeds 21-23 on set C, each winter in turn as the test group."""
    f = [(21, root / "fresh-hidden-winters-2026-12-22/results/scores/scores-all.parquet")]
    f += [(s, root / f"winter-rotation-2026-12-22/mac-results/C-s{s}/scores-all.parquet") for s in (22, 23)]
    out = []
    for s, p in f:
        d = pd.read_parquet(p)
        out.append(d[(d.model == "winner") & d["set"].isin(["C", f"Cs{s}"]) & (d.area == "banff")].assign(seed=s))
    df = pd.concat(out).assign(block="C", group=lambda x: x.season)
    report(df, {("C", 21): 61.95, ("C", 22): 60.02, ("C", 23): 58.65})


def power(k: int, sims: int = 200, boot: int = 200) -> None:
    lay = {"1": {"B": [21, 18, 20], "D": [18, 19, 21, 24, 14], "F": [15, 21, 20, 9]},
           "2": {"C": [19, 18, 15], "E": [20, 20, 23, 20], "G": [17, 17, 16]}}
    rng = np.random.default_rng(3)
    for k in (k,):
        for sd, rho in ((0, 0), (1, .5), (2, 0), (2, .5), (2, .8)):
            hit, bet, va, vt = 0, 0, [], []
            for _ in range(sims):
                pick, train = {}, {}
                for b, gs in lay.items():
                    skill = rng.normal(0, sd, k) if sd else np.zeros(k)
                    n = np.array([x for g in gs.values() for x in g], float)
                    grp = np.array([g for g, x in gs.items() for _ in x])
                    mean = 60 + skill + rng.normal(size=(len(n), k)) * np.sqrt(6.5**2 / n + .7**2)[:, None]
                    pick[b] = {"seeds": list(range(k)), "group": grp, "season": np.arange(len(n)), "n": n,
                               "sum": mean * n[:, None]}
                    z = rho * skill / (sd or 1) + np.sqrt(1 - rho**2) * rng.normal(size=k)
                    train |= {(b, i): z[i] for i in range(k)}
                v = verdict(pick, train, boot=boot)
                hit += v["works"]
                bet += v["better_than_training_pick"]
                va.append(v["rows"]["vs_average"])
                vt.append(v["rows"]["vs_training"])
            print(f"{k} runs a block, true spread {sd}, training score tracks skill {rho}: mark 1 met {hit / sims:.0%} "
                  f"(gain {np.mean(va):+.1f}); beats training pick {bet / sims:.0%} (gain {np.mean(vt):+.1f})", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--set-c":
        set_c(Path(sys.argv[2]))
    elif sys.argv[1] == "--power":
        power(int(sys.argv[2]))
    else:
        t = pd.read_csv(sys.argv[2], dtype={"block": str})
        cfg = json.loads((Path(__file__).parent.parent / "blocks.json").read_text())
        d = pd.read_parquet(sys.argv[1])
        where = {s: (b, g) for b, gs in cfg["blocks"].items() for g, ss in gs.items() for s in ss}
        if any(where.get(s) != (b, g) for b, g, s in d[["block", "group", "season"]].drop_duplicates().itertuples(index=False)):
            raise SystemExit("a scored winter is not in its block and group of blocks.json")
        report(d, {(b, s): x for b, s, x in t[["block", "seed", "score"]].itertuples(index=False)})
