"""Spring retrain rehearsal: do the retrained models beat today's main model on hidden winters by more than luck?
python judge.py RUNS_DIR (TABLE.parquet from table.py) | python judge.py --selftest
Unit = pit (its forecasts averaged). Gain = mean of the three seeds minus main (seed 0), same pits. The 90% range redraws
whole winters within a block and the seeds. Written before any training."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

BOOT = 4000


def pits(df, value, area, mode):
    d = df[(df.area == area) & (df["mode"] == mode)].copy()
    d["pit"] = d.case_id.str.rsplit("_", n=1).str[0]
    w = d.groupby(["block", "season", "pit", "seed"])[value].mean().unstack("seed") * 100
    return w.dropna()


def gain(w, rng):
    """w: pits x seeds. Mean gain, 90% range, per block, per seed, winters ahead, share of pits better."""
    seeds = [s for s in w.columns if s != 0]
    g = w[seeds].sub(w[0], axis=0)
    per = g.groupby(level=["block", "season"]).sum()
    n = g.groupby(level=["block", "season"]).size()
    block = per.index.get_level_values("block").to_numpy()
    bs = []
    for _ in range(BOOT):
        tot = cnt = 0.0
        for b in np.unique(block):
            i = rng.choice(np.flatnonzero(block == b), (block == b).sum())
            k = rng.choice(len(seeds), len(seeds))
            tot += per.to_numpy()[i][:, k].mean(1).sum()
            cnt += n.to_numpy()[i].sum()
        bs.append(tot / cnt)
    m = g.mean(axis=1)
    moved = m[m.abs() > 1e-9]
    byb = g.groupby(level="block").mean()
    winters = m.groupby(level="season").mean()
    return {"main": w[0].mean(), "new": w[seeds].to_numpy().mean(), "gain": m.mean(), "lo": np.percentile(bs, 5),
            "hi": np.percentile(bs, 95), "blocks": byb.mean(axis=1).round(2).to_dict(),
            "seeds": {b: byb.loc[b].round(2).tolist() for b in byb.index}, "luck_sd": float(byb.std(axis=1, ddof=1).mean()),
            "winters_ahead": f"{(winters > 0).sum()} of {len(winters)}",
            "pits_better": float((moved > 0).mean()) if len(moved) else float("nan"), "pits": len(w)}


def judge(df):
    rng = np.random.default_rng(24)
    r = {}
    for area in ("banff", "parker"):
        for mode in ("hide", "pits"):
            for v in ("composite", "herla"):
                x = gain(pits(df, v, area, mode), rng)
                r[area, mode, v] = x
                print(f"{area:6} {mode:4} {v:9} main {x['main']:.1f} new {x['new']:.1f} gain {x['gain']:+.2f} "
                      f"({x['lo']:+.2f} to {x['hi']:+.2f}) blocks {x['blocks']} seeds {x['seeds']} luck sd {x['luck_sd']:.2f} "
                      f"winters ahead {x['winters_ahead']} pits better {x['pits_better']:.0%} of moved, n={x['pits']}")
    h, p = r["banff", "hide", "composite"], r["banff", "pits", "composite"]
    hh, ph = r["banff", "hide", "herla"], r["banff", "pits", "herla"]
    marks = {
        "1 weather-only +1.0, range above zero, both blocks ahead":
            h["gain"] >= 1 and h["lo"] > 0 and min(h["blocks"].values()) > 0,
        "2 from a pit (ours) and published (both ways) none below -0.5":
            min(p["gain"], hh["gain"], ph["gain"]) >= -.5,
        "3 Parker (ours, both ways) not below -1.0":
            min(r["parker", m, "composite"]["gain"] for m in ("hide", "pits")) >= -1}
    for k, v in marks.items():
        print("MARK", k, "->", "met" if v else "NOT met")
    c5 = p["gain"] >= 1 and p["pits_better"] > .5 and ph["gain"] >= -1 and h["gain"] >= -1
    f5 = p["gain"] <= -1 or ph["gain"] <= -2
    print("VERDICT", "PASS" if all(marks.values()) else "no pass")
    print("Spring check 5 (rehearsal reading only):", "pass" if c5 else "fail" if f5 else "tie")
    return all(marks.values())


def selftest():
    rng = np.random.default_rng(1)
    for add in (0.0, 2.0):
        rows = []
        for area in ("banff", "parker"):
            for mode in ("hide", "pits"):
                for b in "12":
                    for s in range(11):
                        for k in range(18):
                            base = rng.normal(.6, .07)
                            for seed in (0, 71, 72, 73):
                                y = base + (seed > 0) * (add / 100 + rng.normal(0, .03))
                                rows.append({"block": b, "season": f"{b}{s}", "case_id": f"{area}_{b}{s}{k}_h72", "area": area,
                                             "mode": mode, "seed": seed, "composite": y, "herla": y})
        assert judge(pd.DataFrame(rows)) == (add == 2.0)


if __name__ == "__main__":
    if sys.argv[1] == "--selftest":
        selftest()
    else:
        judge(pd.read_parquet(Path(sys.argv[1]) / "TABLE.parquet"))
