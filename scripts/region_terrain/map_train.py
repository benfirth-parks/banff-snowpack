"""Regional map: settings trained just for the map on Parks field pits of the training winters 2015-16..2022-23
(exploratory, 2026-12-22, third list item 14). Locked and blind winters are not touched. Test card:
lab/analysis/map-only-training-2026-12-22/test-card.md (project files), written before any candidate was run.

  check            the start setting M0 against the saved "s1" layers of rule_fix_pits.py (must be identical)
  train            round 1 (one setting moved at a time), then the greedy rounds for each leave-one-winter-out fold
                   and for all winters together; every evaluated setting is cached in data/raw/region_terrain/map_train
  report           hidden-winter scores against the map as it is and the learned guess

One evaluation = the map's column (rule casr_valley, weather only, real slope) at every pit spot with map-only gene
overrides, read on each pit day. Pits that share a spot and winter share one run.
"""
import argparse
import hashlib
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).parent))
from facet_check import pits  # noqa: E402

OUT = Path("data/raw/region_terrain/map_train")
RULE = "casr_valley"
M0 = {"col_albedo_refresh_mm": 5.0}  # the map's own setting on past winters after ADR-402 (no open-slope slow-down)
# round 1: (gene, kind, values); "x" multiplies today's value, "=" sets it
ROUND1 = [
    ("col_facet_gradient_k_m", "x", (0.8, 1.25)), ("col_facet_hours", "x", (0.5, 2.0)),
    ("col_round_hours", "x", (0.5, 2.0)), ("col_dh_gradient_k_m", "x", (0.75, 1.33)),
    ("col_dh_hours", "x", (0.5, 2.0)), ("col_pp_hours", "x", (0.5, 2.0)), ("col_df_hours", "x", (0.5, 2.0)),
    ("col_df_facet_frac", "=", (0.6, 1.0)), ("col_slow_facet_mult", "=", (4.0, 25.0)),
    ("col_slow_facet_frac", "=", (0.35, 0.75)), ("proc_crust_boost_below", "=", (1.5, 4.5)),
    ("proc_facet_excess_cap", "=", (0.1, 0.5)), ("col_temp_coeff", "=", (0.0, 0.1)),
    ("proc_cg_sun_wm2", "=", (300.0, 400.0)), ("proc_cg_sun_days", "=", (4.0,)),
    ("col_albedo_refresh_mm", "=", (2.0, 10.0)), ("col_dh_base_frac", "=", (0.3, 0.7)),
    ("proc_sw_newsnow", "=", ("hedstrom",)), ("proc_facet_density_max", "x", (0.8, 1.2)),
    ("col_viscosity_mult", "x", (0.7, 1.4)), ("proc_drift_wind_ms", "x", (0.7, 1.4)),
]
MIN_GAIN, MAX_STEPS = 0.3, 5
RETRY_GAIN = 0.1  # later rounds retry only settings that gained at least this alone on the training winters


def main_genes() -> dict:
    return json.load(open("config/site_main_model.json"))["genome"]["genes"] | M0


def bounds() -> dict:
    out = {}

    def walk(d):
        for k, v in d.items():
            if isinstance(v, dict):
                if "min" in v and "max" in v:
                    out[k] = (float(v["min"]), float(v["max"]))
                else:
                    walk(v)
    walk(yaml.safe_load(open("config/lab.yaml")))
    return out


def key(genes: dict) -> str:
    g = {k: v for k, v in sorted(genes.items()) if M0.get(k) != v}
    return hashlib.sha1(json.dumps(g).encode()).hexdigest()[:10] if g else "m0"


def groups() -> list:
    by = defaultdict(list)
    for p in pits():
        by[(p["lat"], p["lon"], p["season0"])].append(p)
    return sorted(by.values(), key=lambda v: -len(v))


def one(job):
    import region_rules
    from carver_at_point import run_point
    from slope_unit import slope_unit

    from snowagent.baseline.assemble import era5_cell_series
    ps, genes = job
    lat, lon, y = ps[0]["lat"], ps[0]["lon"], ps[0]["season0"]
    snaps = {str(p["t"].date()): pd.Timestamp(p["t"].date()).tz_localize("UTC") + pd.Timedelta(hours=18) for p in ps}
    rows = [{k: (str(v.date()) if k == "t" else v) for k, v in p.items()} for p in ps]
    try:
        fn, _ = region_rules.setup(RULE, lat, lon)
        unit, z = slope_unit(lat, lon)
        _, ez = era5_cell_series(lat, lon, pd.date_range("2016-01-01", periods=2, freq="h", tz="UTC"),
                                 Path("data/interim/era5"))
        d: dict = {}
        end = str((max(snaps.values()) + pd.Timedelta(days=2)).date())
        run_point(lat, lon, z, y, fn(lat, lon, z, ez), unit=unit, detail=d, genes=dict(genes),
                  snaps=list(snaps.values()), end_date=end)
    except Exception as e:  # noqa: BLE001
        return [r | {"error": str(e)[:80]} for r in rows]
    prof = d.get("profiles", {})
    return [r | ({"layers": [[float(a), b, None] for a, b in prof[r["t"]]]} if prof.get(r["t"]) else {"error": "no profile"})
            for r in rows]


def score_rows(rows: list) -> pd.DataFrame:
    import glob

    from snowagent.obs.region_check import _class_at, _spans, compare_pit, grain_class, model_rows, pit_rows
    out = []
    for r in rows:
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
        n = fr = rf = 0  # 1 cm steps: map rounded where the pit has facets, and the reverse
        zz = 0.5
        while zz < hs:
            a, b = _class_at(prow, zz), _class_at(mrow, zz / hs * hm)
            if a is not None:
                n += 1
                fr += a == "facets" and b == "rounded"
                rf += a == "rounded" and b == "facets"
            zz += 1.0
        w = c["weak_layers"]
        out.append({"id": r["id"], "winter": r["season0"], "month": int(r["t"][5:7]), "elev": r["elev"],
                    "group": "plot" if r["group"] == "plot" else "away", "match": 100 * c["layer_type_match"],
                    "depth_miss": abs(c["depth_diff_cm"]), "weak_found": w["found"], "weak_false": w["map_extra"],
                    "weak_pit": w["pit"], "crust_map": len(mc), "crust_hit": hit, "crust_false": len(mc) - hit,
                    "crust_pit": len(pc), "sh_map": c["surface_hoar"]["map"],
                    "pit_fac_map_round": 100 * fr / max(n, 1), "pit_round_map_fac": 100 * rf / max(n, 1)})
    return pd.DataFrame(out).set_index("id")


_EX = None
_CACHE: dict = {}


def evaluate(genes: dict, workers: int = 4) -> pd.DataFrame:
    """Per-pit scores of the map with these overrides (cached on disk by setting)."""
    global _EX
    k = key(genes)
    if k in _CACHE:
        return _CACHE[k]
    f = OUT / f"{k}.csv"
    if not f.exists():
        OUT.mkdir(parents=True, exist_ok=True)
        _EX = _EX or ProcessPoolExecutor(workers)
        rows = [r for part in _EX.map(one, [(g, genes) for g in groups()]) for r in part]
        (OUT / f"{k}.layers.json").write_text(json.dumps(rows))
        (OUT / f"{k}.genes.json").write_text(json.dumps(genes))
        score_rows(rows).to_csv(f)
        print("ran", k, {a: b for a, b in genes.items() if M0.get(a) != b}, sum("error" in r for r in rows), "errors",
              flush=True)
    _CACHE[k] = pd.read_csv(f).set_index("id")
    return _CACHE[k]


def stats(d: pd.DataFrame, winters) -> dict:
    d = d[d.winter.isin(winters)]
    return {"match": d.match.mean(), "found": d.weak_found.sum(), "false": d.weak_false.sum(),
            "depth": d.depth_miss.median()}


def eligible(s: dict, b: dict) -> bool:
    return s["found"] >= 0.95 * b["found"] and s["false"] <= 1.10 * b["false"] and s["depth"] <= b["depth"] + 2.0


def round1_candidates() -> list:
    g0 = main_genes()
    return [(g, kind, v, {g: (float(g0[g]) * v if kind == "x" else v)}) for g, kind, vals in ROUND1 for v in vals]


def further(gene: str, kind: str, v, cur) -> float | None:
    """One more step the same way for the setting just accepted, inside the gene's allowed range."""
    if isinstance(v, str):
        return None
    g0 = float(main_genes()[gene])
    nxt = cur * v if kind == "x" else cur + (v - g0)
    if gene not in bounds():  # no declared range: no further step (5 -> 2 -> -1 mm was tried once, never accepted)
        return None
    lo, hi = bounds()[gene]
    nxt = min(max(nxt, lo), hi)
    return None if abs(nxt - cur) < 1e-9 else nxt


def greedy(train: list, log) -> dict:
    """Greedy training on the given winters only; returns the final overrides."""
    base = stats(evaluate(M0), train)
    cur, cur_s = dict(M0), base
    r1 = round1_candidates()
    gain1 = {(g, v): stats(evaluate(M0 | o), train)["match"] - base["match"] for g, _, v, o in r1}
    cands = [(g, kind, v, o) for g, kind, v, o in r1]
    for step in range(MAX_STEPS):
        best = None
        for g, kind, v, o in cands:
            if step > 0 and gain1.get((g, v), 1.0) < RETRY_GAIN:  # later rounds: only settings that gained alone
                continue
            if all(cur.get(a) == b for a, b in o.items()):
                continue
            s = stats(evaluate(cur | o), train)
            if eligible(s, base) and (best is None or s["match"] > best[0]["match"]):
                best = (s, g, kind, v, o)
        if best is None or best[0]["match"] - cur_s["match"] < MIN_GAIN:
            break
        s, g, kind, v, o = best
        log(f"  step {step + 1}: {g} -> {o[g]}  train match {cur_s['match']:.2f} -> {s['match']:.2f}")
        cur, cur_s = cur | o, s
        cands = [c for c in cands if c[0] != g]
        nxt = further(g, kind, v, o[g])
        if nxt is not None:
            cands.append((g, kind, v, {g: nxt}))
            gain1[(g, v)] = 1.0
    return cur


def train(workers: int) -> None:
    evaluate(M0, workers)
    for _, _, _, o in round1_candidates():
        evaluate(M0 | o, workers)
    winters = sorted(evaluate(M0).winter.unique())
    res = {}
    lines: list = []

    def log(s):
        print(s, flush=True)
        lines.append(s)
    for w in [*winters, None]:
        log(f"fold hidden={w}")
        g = greedy([x for x in winters if x != w], log)
        res["all" if w is None else str(int(w))] = {"genes": g, "key": key(g)}
        (OUT / "folds.json").write_text(json.dumps(res, indent=1))
    (OUT / "train-log.txt").write_text("\n".join(lines) + "\n")


def check() -> None:
    ref = {r["id"]: r for r in json.loads(Path("data/raw/region_terrain/rule_fix/s1.json").read_text())}
    rows = [r for g in groups()[:12] for r in one((g, M0))]
    same = sum(r.get("layers") == ref[r["id"]].get("layers") for r in rows)
    print(len(rows), "pits checked,", same, "identical to rule_fix s1")
    for r in rows:
        if r.get("layers") != ref[r["id"]].get("layers"):
            print(" differs", r["id"], r.get("error"), len(r.get("layers") or []), len(ref[r["id"]].get("layers") or []))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["check", "train", "report", "groups"])
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.cmd == "check":
        check()
    elif a.cmd == "groups":
        g = groups()
        print(len(g), "runs for", sum(len(x) for x in g), "pits")
    elif a.cmd == "train":
        train(a.workers)
    else:
        from map_train_report import report
        report()
