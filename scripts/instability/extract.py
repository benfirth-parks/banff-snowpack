"""Rockies instability model (ADR-192 option B), step 1: Carver's elements with rich features at every open-winter
pit-test case and every avalanche-archive case. usage: python extract.py OUT_DIR [--workers 4]"""
import json, sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
import numpy as np

from snowagent.lab.benchmark.loader import case_dirs, read_manifest, load_visible_case
from snowagent.lab.services import stability as st
from snowagent.lab.storage.paths import LabPaths

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 4
AV_WINTERS = {f"{y}-{y + 1}" for y in range(2012, 2023)}
CLASSES = ["PP", "DF", "RG", "FC", "DH", "SH", "MF", "IF", "MFcr"]


def features(col, g):
    from snowagent.lab.agents.column import CRUST_MIN_HARD
    from snowagent.lab.agents.common import hardness_from_density
    from snowagent.lab.services import instability as ins
    from snowagent.lab.services.column_stability import sk38, depth_only, shear_strength
    n = len(col)
    idx = np.arange(n - 1, -1, -1)
    dz = col.dz[idx].astype(float); rho = col.rho[idx].astype(float)
    cls_ = [col.cls[i] for i in idx]
    hard = []
    for i in idx:
        c = col.cls[i]
        if np.isfinite(col.hard0[i]):
            base = col.rho0[i] if np.isfinite(col.rho0[i]) else col.rho[i]
            h = col.hard0[i] + (hardness_from_density(col.rho[i]) - hardness_from_density(base))
        else:
            h = hardness_from_density(col.rho[i]) + (g["col_hard_facet_offset"] if c in ("FC", "DH") else 0.0)
            if c == "SH":
                h = 1.0
        if c == "MFcr":
            h = max(h, CRUST_MIN_HARD)
        hard.append(float(np.clip(h, 1.0, 6.0)))
    hard = np.array(hard)
    top = np.concatenate([[0.0], np.cumsum(dz)[:-1]]); bot = top + dz
    load = np.concatenate([[0.0], np.cumsum(rho * dz)[:-1]])  # kg m-2 above the element's top
    slab_rho = np.where(top > 0, load / np.maximum(top, 1e-6), rho)
    age = col.age[idx].astype(float); T = col.T[idx].astype(float)
    sk = np.array(sk38(dz, rho, cls_, age_h=age, temp_c=T), dtype=float)
    base = np.array(depth_only(dz, rho), dtype=float)
    pk = ins.penetration_depth(dz, rho)
    vdr = ins.column_viscdefrate(col, g)[idx] if hasattr(ins, "column_viscdefrate") else np.full(n, np.nan)
    pu = np.array(ins.column_punstable(col, g), dtype=float)
    sig = (np.cumsum(rho * dz) - 0.5 * rho * dz) * 9.81 / 1000.0 * np.cos(np.radians(38.0)) ** 2
    hs_ = float(dz.sum())
    tau = np.array([shear_strength(c, float(r), float(s), age_d=float(a) / 24.0, depth_m=float(d), hs_m=hs_,
                                   thick_m=float(t), temp_c=float(tc))[0]
                    for c, r, s, a, d, t, tc in zip(cls_, rho, sig, age, top, dz, T, strict=True)])
    gs, sph = ins.estimate_grains([ins.CARVER_KEY.get(c) for c in cls_], age, None)
    rcf = ins.rc_flat(dz, rho, np.asarray(gs, float), tau)
    hab = np.concatenate([[np.nan], hard[:-1]]); hbe = np.concatenate([hard[1:], [np.nan]])
    pers = np.array([c in ("FC", "DH", "SH") for c in cls_], float)
    pab = np.concatenate([[0.0], pers[:-1]]); pbe = np.concatenate([pers[1:], [0.0]])
    F = {"top_m": top, "bottom_m": bot, "dz": dz, "rho": rho, "hard": hard,
         "dhard_above": hard - hab, "dhard_below": hard - hbe, "load": load, "slab_rho": slab_rho,
         "age_h": age, "T": T, "gbar": col.gbar[idx].astype(float), "fac": col.fac[idx].astype(float),
         "dhp": col.dhp[idx].astype(float), "rnd": col.rnd[idx].astype(float), "wet_h": col.wet_h[idx].astype(float),
         "frz": col.frz[idx].astype(float), "new": col.new[idx].astype(float), "vdr": np.asarray(vdr, float),
         "tau": tau, "sig": sig, "stress_ratio": sig / np.maximum(tau, 1e-3), "gs": np.asarray(gs, float), "rcflat": rcf, "sph": np.asarray(sph, float), "sk38": sk, "depth_only": base, "punstable": pu, "below_pk": (top >= pk).astype(float),
         "top_minus_pk": top - pk, "hs": np.full(n, float(dz.sum())), "rel_depth": top / max(float(dz.sum()), 1e-6),
         "pers_above": pab, "pers_below": pbe}
    for c in CLASSES:
        F["is_" + c] = np.array([x == c for x in cls_], float)
    return {k: [None if not np.isfinite(v) else round(float(v), 5) for v in np.asarray(a, float)] for k, a in F.items()}


def job(a):
    cid, cdir, gj = a
    f = out / "cases" / f"{cid}.json"
    if f.is_file():
        return cid, True
    try:
        from snowagent.lab.schemas.genome import AgentGenome
        from snowagent.lab.services.column_stability import column_of, column_genes
        g = AgentGenome.model_validate(gj)
        col = column_of(load_visible_case(Path(cdir)), g)
        rec = {"ok": True, "f": features(col, column_genes(g)) if len(col) else None}
    except Exception as e:  # noqa: BLE001
        import traceback
        rec = {"ok": False, "error": traceback.format_exc()[-800:]}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(rec, separators=(",", ":")))
    return cid, rec["ok"]


if __name__ == "__main__":
    from snowagent.ops.main_model import load_main
    root = sys.argv[sys.argv.index("--data-root") + 1] if "--data-root" in sys.argv else "data/lab"
    paths = LabPaths(Path(root))
    gj = load_main(Path("config/site_main_model.json")).checked_genome(None).model_dump(mode="json")
    pits, locked = st.eligible_cases(paths)
    if root != "data/lab":  # out-of-area lab: the project's locked winters and its blind 2022-23 too, to be safe
        locked = sorted(set(locked) | {"2022-2023", "2023-2024", "2024-2025", "2025-2026"})
        pits = [c for c in pits if c["season"] not in locked]
    meta = {c["case_id"]: {"dir": c["case_dir"], "site": c["site"], "season": c["season"], "pit_hs_m": c["pit_hs_m"],
                           "breaks": c["breaks"]} for c in pits}
    for d in case_dirs(paths, "all"):
        m = read_manifest(d)
        site = str(getattr(m.site_code, "value", m.site_code))
        if root == "data/lab" and m.season in AV_WINTERS and site in ("BOW", "GOAT", "SIMP") and m.case_id not in meta:
            meta[m.case_id] = {"dir": str(d), "site": site, "season": m.season, "pit_hs_m": None, "breaks": []}
        if m.case_id in meta:
            meta[m.case_id]["valid"] = m.valid_time.isoformat()
    assert not set(locked) & {v["season"] for v in meta.values()}
    (out / "meta.json").write_text(json.dumps({"locked": locked, "cases": meta}))
    todo = [(cid, v["dir"], gj) for cid, v in meta.items()]
    print(len(todo), "cases", flush=True)
    bad = 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, fu in enumerate(as_completed([pool.submit(job, t) for t in todo])):
            bad += not fu.result()[1]
            if i % 100 == 0:
                print(i, "done, failed", bad, flush=True)
    print("finished, failed", bad, flush=True)
