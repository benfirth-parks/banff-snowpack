"""Step 2 of ADR-192: punstable on SNOWPACK's own inputs vs the pits' stability tests, the cost of estimated grains
(leave-one-winter-out grain table), and whether easier test breaks get higher instability.

usage: python analyze_sp.py CHECK_DIR OUT_DIR [--table-out PATH]
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from snowagent.lab.services import instability as ins
from snowagent.lab.services import stability as st
from snowagent.lab.services.column_stability import shear_strength
from snowagent.lab.storage.paths import LabPaths

cdir, out = Path(sys.argv[1]), Path(sys.argv[2])
table_out = Path(sys.argv[sys.argv.index("--table-out") + 1]) if "--table-out" in sys.argv else None
out.mkdir(parents=True, exist_ok=True)
cases, locked = st.eligible_cases(LabPaths(Path("data/lab")))
assert not set(locked) & {c["season"] for c in cases}
st.INDICATORS["punstable_est"] = ("Punstable, estimated grains", "high", 0.77)
st.INDICATORS["punstable_carverlike"] = ("Punstable, estimated grains + formula strength", "high", 0.77)
CLS = {1: "PP", 2: "DF", 3: "RG", 4: "FC", 5: "DH", 6: "SH", 7: "MF", 8: "IF", 9: "FC"}


def load(agent):
    recs = {}
    for c in cases:
        f = cdir / "runs" / st._slug(agent) / f"{c['case_id']}.json"
        if f.is_file():
            r = json.loads(f.read_text())
            if r.get("ok"):
                recs[c["case_id"]] = r["profile"]
    return recs


def grain_rows(profiles, seasons_of, keep):
    rows = []
    for cid, prof in profiles.items():
        if seasons_of[cid] not in keep:
            continue
        for ly in prof["layers"]:
            rows.append((ins.snowpack_key(ly.get("grain_code")), ly.get("age_h") if ly.get("age_h") is not None
                         else np.nan, ly.get("grain_size_mm") or np.nan, ly.get("sphericity")
                         if ly.get("sphericity") is not None else np.nan))
    return rows


def add_estimates(prof, table):
    L = prof["layers"]
    if not L:
        return
    dz = np.array([x["bottom_m"] - x["top_m"] for x in L])
    rho = np.array([np.nan if x.get("density") is None else x["density"] for x in L], dtype=float)
    vdr = np.array([np.nan if x.get("viscdefrate") is None else x["viscdefrate"] for x in L], dtype=float)
    tau = np.array([np.nan if x.get("shear_kpa") is None else x["shear_kpa"] for x in L], dtype=float)
    keys = [ins.snowpack_key(x.get("grain_code")) for x in L]
    age = np.array([np.nan if x.get("age_h") is None else x["age_h"] for x in L], dtype=float)
    gs, sph = ins.estimate_grains(keys, age, table)
    p_est = ins.punstable(dz, rho, gs, sph, vdr, tau)
    # strength by SNOWPACK's published formula from class and density, as a model without SNOWPACK gets it
    load = (np.cumsum(np.nan_to_num(rho) * dz) - 0.5 * np.nan_to_num(rho) * dz) * 9.81 / 1000 * np.cos(np.radians(38)) ** 2
    depth = np.cumsum(dz) - dz
    tc = [x.get("temp_c") or 0.0 for x in L]
    cls_ = ["MFcr" if k == "MFcr" else (k or "RG") for k in keys]
    tau_f = np.array([shear_strength(c, float(r) if np.isfinite(r) else 250.0, float(s), age_d=(a if np.isfinite(a) else 0) / 24,
                                     depth_m=float(d), hs_m=float(dz.sum()), thick_m=float(t), temp_c=float(T))[0]
                      for c, r, s, a, d, t, T in zip(cls_, rho, load, age, depth, dz, tc, strict=True)])
    p_cl = ins.punstable(dz, rho, gs, sph, vdr, tau_f)
    for x, a, b, t in zip(L, p_est, p_cl, tau_f, strict=True):
        x["punstable_est"] = None if not np.isfinite(a) else float(a)
        x["punstable_carverlike"] = None if not np.isfinite(b) else float(b)
        x["shear_formula"] = float(t)


seasons_of = {c["case_id"]: c["season"] for c in cases}
winters = sorted(set(seasons_of.values()))
report = {"cases": len(cases), "winters": winters, "locked_left_out": locked, "agents": {}}
names = ["punstable", "punstable_est", "punstable_carverlike", "sk38", "depth_only", "crack", "rta", "lemons4"]
for agent in ("standard", "snowpack-era5-fix"):
    profs = load(agent)
    if not profs:
        continue
    # leave one winter out: the grain table never sees the winter it estimates
    for w in winters:
        table = ins.fit_grain_table(grain_rows(profs, seasons_of, set(winters) - {w}))
        for cid, prof in profs.items():
            if seasons_of[cid] == w:
                add_estimates(prof, table)
    rows = []
    for c in cases:
        if c["case_id"] not in profs:
            continue
        rows.append({k: c[k] for k in ("case_id", "site", "season")}
                    | {"score": st.score_pit(profs[c["case_id"]], st._breaks(c["breaks"]), c["pit_hs_m"])})
    res = {}
    for subset in ("all", "easy_sudden"):
        res[subset] = {}
        for n in names:
            r = st._rate(rows, subset, n)
            if r:
                r["range_vs_chance"] = st._by_winter_range(rows, subset, n)
                res[subset][n] = r
        # paired differences, resampled by winter
        for a, b in (("punstable", "depth_only"), ("punstable", "sk38"), ("punstable_est", "punstable"),
                     ("punstable_carverlike", "punstable"), ("punstable_carverlike", "depth_only")):
            sel = [r for r in rows if subset in r["score"] and a in r["score"][subset] and b in r["score"][subset]]
            per = defaultdict(list)
            for r in sel:
                per[r["season"]].append(r["score"][subset][a]["hit"] - r["score"][subset][b]["hit"])
            ws = sorted(per)
            rng = np.random.default_rng(0)
            stats = [float(np.mean(np.concatenate([per[x] for x in rng.choice(ws, len(ws))]))) for _ in range(2000)]
            res[subset][f"{a}-{b}"] = {"diff": float(np.mean([v for x in ws for v in per[x]])),
                                      "range90": [float(np.percentile(stats, 5)), float(np.percentile(stats, 95))],
                                      "winters_better": sum(np.mean(per[x]) > 0 for x in ws), "winters": len(ws)}
    # test scores: the highest punstable within 10 cm of each compression/deep-tap break, by taps and break type
    by = defaultdict(list)
    for c in cases:
        prof = profs.get(c["case_id"])
        if not prof:
            continue
        hs = float(prof.get("snow_depth_m") or 0)
        stretch = c["pit_hs_m"] / hs if c["pit_hs_m"] and hs > 0.05 else 1.0
        for b in c["breaks"]:
            if b["kind"] not in ("CT", "DT") or b["taps"] is None:
                continue
            near = [x for x in prof["layers"] if x["top_m"] * stretch - 0.10 <= b["depth_m"] <= x["bottom_m"] * stretch + 0.10]
            for n in ("punstable", "punstable_carverlike", "sk38"):
                v = [x.get(n) for x in near if x.get(n) is not None]
                if v:
                    key = "easy (<=10)" if b["taps"] <= 10 else "moderate (11-20)" if b["taps"] <= 20 else "hard (21-30)"
                    by[(n, key)].append(max(v) if n != "sk38" else min(v))
                    by[(n, "sudden" if b["sudden"] else "not sudden" if b["sudden"] is False else "type unknown")].append(
                        max(v) if n != "sk38" else min(v))
    res["by_test_score"] = {f"{n} | {k}": {"n": len(v), "median": float(np.median(v)), "mean": float(np.mean(v))}
                            for (n, k), v in sorted(by.items())}
    # shear strength: SNOWPACK's own vs the formula a model without SNOWPACK uses
    pairs = [(x["shear_kpa"], x["shear_formula"]) for p in profs.values() for x in p["layers"]
             if x.get("shear_kpa") is not None and "shear_formula" in x]
    a = np.array(pairs)
    res["shear_check"] = {"n": len(a), "median_snowpack": float(np.median(a[:, 0])), "median_formula": float(np.median(a[:, 1])),
                          "corr": float(np.corrcoef(a[:, 0], a[:, 1])[0, 1])}
    vd = np.array([x["viscdefrate"] for p in profs.values() for x in p["layers"] if x.get("viscdefrate") is not None])
    res["viscdefrate_pcts"] = {str(q): float(np.percentile(vd, q)) for q in (1, 5, 25, 50, 75, 95, 99)}
    report["agents"][agent] = res
    if table_out and agent == "standard":
        table = ins.fit_grain_table(grain_rows(profs, seasons_of, set(winters)))
        table["source"] = (f"standard SNOWPACK elements of the stability check {cdir.name} (open winters "
                           f"{winters[0]} to {winters[-1]}, {len(profs)} profiles); median grain size and sphericity by "
                           "class and age (ADR-192)")
        table_out.write_text(json.dumps(table, indent=1))
(out / "step2.json").write_text(json.dumps(report, indent=1, default=str))
for agent, res in report["agents"].items():
    print(f"== {agent}")
    for subset in ("all", "easy_sudden"):
        print(f"-- {subset}")
        for n in names:
            r = res[subset].get(n)
            if r:
                print(f"  {n:22s} hit {r['hit']:.3f} chance {r['chance']:.3f} found {r['found_share'] or 0:.2f} "
                      f"also {r['false_flag_share']:.2f} range {r['range_vs_chance']}")
        for k, v in res[subset].items():
            if "-" in k and isinstance(v, dict) and "diff" in v:
                print(f"  {k:40s} {v['diff']:+.3f} {v['range90']} better {v['winters_better']}/{v['winters']}")
    for k, v in res["by_test_score"].items():
        print(f"  {k:45s} n {v['n']:4d} median {v['median']:.3f}")
    print("  shear", res["shear_check"], "\n  vdr", res["viscdefrate_pcts"])
