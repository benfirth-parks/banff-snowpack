"""Once per worktree: python prep.py OUT_DIR. Writes folds.json (case key -> winter group) and odds-b1.json, odds-b2.json (layer thickness
odds fitted without any winter hidden in that block; locked and blind winters are never read). Also refits with every open winter
and compares with the site's config/layer_thickness_odds.json, to show this copy of the fit is the same one."""
import json, sys
from pathlib import Path
import numpy as np
from snowagent.lab.agents.layer_cuts import KINDS
from snowagent.lab.benchmark.loader import read_manifest
from snowagent.lab.competition import scoring as S
from snowagent.lab.competition.truth import scoring_truth
H = Path(__file__).parent; O = Path(sys.argv[1]); O.mkdir(parents=True, exist_ok=True)
NEVER = {"2023-2024", "2024-2025", "2025-2026", "2026-2027"}
G = {s: g for g, ss in json.loads((H / "groups.json").read_text())["folds"].items() for s in ss}; assert len(G) == 26 and not set(G) & NEVER
blocks = {b: sorted(s for ss in d.values() for s in ss) for b, d in json.loads((H.parent / "blocks.json").read_text())["blocks"].items()}
MAJ = {k: i for i, k in enumerate(("PP", "DF", "RG", "FC", "DH", "SH", "MF", "IF"))}
key, rows, seen = {}, [], set()
for area, root in (("banff", "data/lab"), ("parker", "data/lab_jasper")):
    for f in sorted(Path(root, "benchmark").glob("*/*/*/manifest.json")):
        d = f.parent; m = read_manifest(d); se = str(m.season)
        if se in NEVER: continue
        key[m.case_key] = G[se]
        if d.parent.parent.name != "all" or m.target_scope.value != "full_profile" or (area, m.target_profile_id) in seen or m.split.value == "sealed_test": continue
        t = scoring_truth(d, m).truth_profile; hs = S.truth_depth(t)
        if not t.layers or not hs: continue
        seen.add((area, m.target_profile_id))
        for c in S.truth_columns(t):
            k = MAJ.get((c.major or "?")[:2], 9)
            k = 8 if k == 6 and c.critical.value == "crust" else k
            if c.bottom > c.top: rows.append((area, se, k, (c.bottom - c.top) * hs, (c.top + c.bottom) / 2, hs, m.target_profile_id))
def fit(d):
    a = np.array([r[3:6] for r in d], float); X = np.c_[np.ones(len(a)), a[:, 1], np.log(a[:, 2])]; y = np.log(a[:, 0])
    w = np.linalg.solve(X.T @ X + np.diag([1e-6, 1., 1.]), X.T @ y); return [round(float(v), 5) for v in (*w, max(np.std(y - X @ w), .2))]
def table(out):
    r = [x for x in rows if x[1] not in out]; A = {}
    for ar in ("banff", "parker"):
        q = [x for x in r if x[0] == ar]; al = fit(q)
        A[ar] = {k: (fit(e) if len(e := [x for x in q if x[2] == i]) >= 40 else al) for i, k in enumerate(KINDS)}
    return {"about": "ADR-790 thickness odds, hidden winters left out", "left_out": sorted(out), "seasons": sorted({x[1] for x in r}),
            "pits": {ar: len({x[6] for x in r if x[0] == ar}) for ar in A}, "columns": ["a", "b", "c", "sd"], "areas": A}
(O / "folds.json").write_text(json.dumps({"case_group": key}))
for b, hid in blocks.items():
    t = table(set(hid)); assert not set(t["seasons"]) & (set(hid) | NEVER); (O / f"odds-b{b}.json").write_text(json.dumps(t, indent=1)); print("block", b, t["pits"], len(t["seasons"]), "winters used")
t = table(set()); ref = json.loads(Path("config/layer_thickness_odds.json").read_text())
gap = {ar: max(abs(x - y) for k in KINDS for x, y in zip(t["areas"][ar][k], ref["areas"][ar][k])) for ar in t["areas"]}
print("case keys", len(key), "| all winters:", t["pits"], "site's file:", ref["pits"], "largest gap in any number", gap)
