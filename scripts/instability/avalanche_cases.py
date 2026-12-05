"""Step 5 of ADR-190: model instability at the lab's case dates against Avalanche Canada's daily avalanche reports.

usage: python avalanche_cases.py DAILY_CSV OUT_DIR [--workers 4]
"""
import csv
import json
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import timedelta
from pathlib import Path

import numpy as np

from snowagent.lab.benchmark.loader import case_dirs, read_manifest
from snowagent.lab.services import instability as ins
from snowagent.lab.services import stability as st
from snowagent.lab.storage.paths import LabPaths

daily_csv, out = Path(sys.argv[1]), Path(sys.argv[2])
workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 4
out.mkdir(parents=True, exist_ok=True)
paths = LabPaths(Path("data/lab"))
WINTERS = {f"{y}-{y + 1}" for y in range(2012, 2023)}  # the archive's winters, all open (locked are 2023-24 on)


def job(args):
    cid, cdir, which, payload = args
    f = out / "profiles" / which / f"{cid}.json"
    if f.is_file():
        return cid, which, json.loads(f.read_text())
    try:
        if which == "carver":
            prof = st.forecast_profile(Path(cdir), payload)
        else:
            with tempfile.TemporaryDirectory() as td:
                prof = st.engine_profile(Path(cdir), payload, Path(td), Path(td) / "seg", "x")
        rec = {"ok": True, "profile": prof}
    except Exception as e:  # noqa: BLE001
        rec = {"ok": False, "error": str(e)[:300]}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(rec))
    return cid, which, rec


def signals(layers):
    """Highest punstable below ski penetration and its depth; lowest SK38 and its depth; count of layers >= 0.77."""
    if not layers:
        return {}
    dz = np.array([x["bottom_m"] - x["top_m"] for x in layers])
    rho = np.array([x.get("density") or 0.0 for x in layers], dtype=float)
    pk = ins.penetration_depth(dz, rho)
    below = [x for x in layers if x["top_m"] >= pk and x.get("punstable") is not None]
    s = {"hs_m": float(dz.sum()), "pk_m": pk}
    if below:
        b = max(below, key=lambda x: x["punstable"])
        s |= {"pmax": b["punstable"], "pmax_depth_m": b["top_m"],
              "n_unstable": sum(x["punstable"] >= ins.LIKELY_UNSTABLE for x in below),
              "pmax_deep": max((x["punstable"] for x in below if x["top_m"] >= 0.5), default=None)}
    sk = [x for x in layers if x.get("sk38") is not None]
    if sk:
        m = min(sk, key=lambda x: x["sk38"])
        s |= {"sk38_min": m["sk38"], "sk38_depth_m": m["top_m"]}
    return s


def auc(pos, neg):
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    if not len(pos) or not len(neg):
        return None
    allv = np.concatenate([pos, neg])
    ranks = allv.argsort().argsort() + 1.0
    # average ties
    for v in np.unique(allv):
        m = allv == v
        ranks[m] = ranks[m].mean()
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


if __name__ == "__main__":
    daily = {(r["date"], r["area"]): r for r in csv.DictReader(open(daily_csv))}
    from snowagent.lab.genome import named_genome
    from snowagent.ops.main_model import load_main

    main = load_main(Path("config/site_main_model.json"))
    carver_json = main.checked_genome(None).model_dump(mode="json")
    sp_genes = dict(named_genome("snowpack-era5-fix").genes)
    cases = []
    for d in case_dirs(paths, "all"):
        m = read_manifest(d)
        site = str(getattr(m.site_code, "value", m.site_code))
        if m.season in WINTERS and site in ("BOW", "GOAT", "SIMP"):
            cases.append({"case_id": m.case_id, "dir": str(d), "site": site, "season": m.season,
                          "valid": m.valid_time})
    todo = [(c["case_id"], c["dir"], "carver", carver_json) for c in cases] + \
           [(c["case_id"], c["dir"], "snowpack", sp_genes) for c in cases]
    got = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, fut in enumerate(as_completed([pool.submit(job, t) for t in todo])):
            cid, which, rec = fut.result()
            got[(cid, which)] = rec
            if i % 50 == 0:
                print(f"{i}/{len(todo)}", flush=True)
    rows = []
    for c in cases:
        d0 = c["valid"].date()
        days = [daily.get(((d0 + timedelta(days=k)).isoformat(), "BYK")) for k in (0, 1)]
        days = [x for x in days if x]
        if not days:
            continue
        row = {"case_id": c["case_id"], "site": c["site"], "season": c["season"], "date": d0.isoformat(),
               "slab2": int(any(x["slab_size2"] == "1" for x in days)),
               "quiet": int(all(x["no_avalanches"] == "1" for x in days)),
               "persistent_problem": int(days[0]["persistent_problem"] == "1"),
               "danger_tln": days[0]["danger_tln"],
               "crowns_cm": ";".join(x["crowns_cm"] for x in days if x["crowns_cm"])}
        for which in ("carver", "snowpack"):
            rec = got.get((c["case_id"], which))
            if rec and rec["ok"]:
                prof = rec["profile"]
                L = prof.get("elements") if which == "carver" else prof["layers"]
                row |= {f"{which}_{k}": v for k, v in signals(L).items()}
        rows.append(row)
    (out / "case_rows.json").write_text(json.dumps(rows, indent=0, default=str))
    res = {"cases": len(rows), "slab2_days": sum(r["slab2"] for r in rows)}
    for which in ("carver", "snowpack"):
        for sig, way in (("pmax", 1), ("pmax_deep", 1), ("n_unstable", 1), ("sk38_min", -1)):
            k = f"{which}_{sig}"
            sel = [r for r in rows if r.get(k) is not None]
            pos = [way * r[k] for r in sel if r["slab2"]]
            neg = [way * r[k] for r in sel if not r["slab2"]]
            a = auc(pos, neg)
            # by-winter resampling of the AUC
            ws = sorted({r["season"] for r in sel})
            rng = np.random.default_rng(0)
            bs = []
            for _ in range(1000):
                pick = rng.choice(ws, len(ws))
                ss = [r for w in pick for r in sel if r["season"] == w]
                v = auc([way * r[k] for r in ss if r["slab2"]], [way * r[k] for r in ss if not r["slab2"]])
                if v is not None:
                    bs.append(v)
            pers = auc([way * r[k] for r in sel if r["persistent_problem"]],
                       [way * r[k] for r in sel if not r["persistent_problem"]])
            res[k] = {"n": len(sel), "auc_slab2": a, "range90": [float(np.percentile(bs, 5)), float(np.percentile(bs, 95))]
                      if bs else None, "auc_persistent_problem": pers}
        # crown depth agreement: is the model's pick within 20 cm of a reported crown depth?
        for sig in ("pmax_depth_m", "sk38_depth_m"):
            k = f"{which}_{sig}"
            hits, chance, n = 0, 0.0, 0
            for r in rows:
                cr = [int(x) / 100 for x in r["crowns_cm"].split(";") if x]
                if not cr or r.get(k) is None:
                    continue
                n += 1
                hits += any(abs(r[k] - x) <= 0.2 for x in cr)
                hs = max(r.get(f"{which}_hs_m") or 1.0, 0.5)
                grid = np.linspace(0, hs, 200)
                chance += float(np.mean([any(abs(g - x) <= 0.2 for x in cr) for g in grid]))
            res[f"{k}_crown"] = {"n": n, "hit": hits / n if n else None, "chance": chance / n if n else None}
    (out / "avalanche_check.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
