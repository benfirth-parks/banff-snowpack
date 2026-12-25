"""The checks: the model against InfoEx records (ADR-280). Each returns (summary, details).

``summary`` holds aggregates only: every block carries ``n``, the number of records (or days) behind it, so an
export can suppress small cells. ``details`` is one row per record with its match; it never leaves the vault.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict

import numpy as np
import pandas as pd

from snowagent.infoex import layerlink
from snowagent.infoex.exclude import day_left_out
from snowagent.infoex.match import place
from snowagent.infoex.model import ModelData, hs_on, layers_on
from snowagent.infoex.settings import Settings
from snowagent.infoex.terms import (
    date_in_name,
    grain_family,
    likelihood,
    natural,
    persistent,
    problem_kind,
    season_of,
    test_outcome,
)

DORMANT = ("dormant", "inactive", "retired", "removed", "no longer")
RNG_SEED = 280
SHIFTS = 200
SEASON_MONTHS = (12, 1, 2, 3, 4)


def _rate(k: int, n: int) -> float | None:
    return None if n == 0 else round(k / n, 3)


def auc(scores: np.ndarray, labels: np.ndarray) -> float | None:
    """Area under the ROC curve (Mann-Whitney, ties count half); None without both classes."""
    pos, neg = scores[labels], scores[~labels]
    if len(pos) == 0 or len(neg) == 0:
        return None
    order = np.argsort(np.concatenate([pos, neg]), kind="mergesort")
    allv = np.concatenate([pos, neg])[order]
    ranks = np.empty(len(allv))
    i = 0
    while i < len(allv):
        j = i
        while j + 1 < len(allv) and allv[j + 1] == allv[i]:
            j += 1
        ranks[i:j + 1] = (i + j) / 2 + 1
        i = j + 1
    r = np.empty(len(allv))
    r[order] = ranks
    rp = r[: len(pos)].sum()
    return round(float((rp - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))), 3)


def auc_by_winter(df: pd.DataFrame, col: str, label: str) -> dict:
    """AUC with a 90% range from resampling whole winters (needs 3 or more winters)."""
    out = {"n": int(len(df)), "events": int(df[label].sum()), "auc": auc(df[col].to_numpy(float), df[label].to_numpy(bool))}
    seasons = sorted(df["season"].unique())
    if len(seasons) >= 3 and out["auc"] is not None:
        rng = np.random.default_rng(RNG_SEED)
        groups = {s: g for s, g in df.groupby("season")}
        vals = []
        for _ in range(SHIFTS):
            pick = pd.concat([groups[s] for s in rng.choice(seasons, len(seasons))])
            a = auc(pick[col].to_numpy(float), pick[label].to_numpy(bool))
            if a is not None:
                vals.append(a)
        if vals:
            out["auc_90"] = [round(float(np.percentile(vals, 5)), 3), round(float(np.percentile(vals, 95)), 3)]
    out["winters"] = len(seasons)
    return out


# ---------------------------------------------------------------- persistent weak layer tracking vs model tracker

def _depths(g: pd.DataFrame) -> dict:
    """The layer's first and last recorded depth (cm, middle of the range) and how many entries give one."""
    d = g[g["depth_cm"].notna() & g["date_local"].notna()].sort_values("date_local") if "date_local" in g else g.iloc[:0]
    return {"depth_entries": int(len(d)), "depth_first_cm": None if d.empty else float(d["depth_cm"].iloc[0]),
            "depth_last_cm": None if d.empty else float(d["depth_cm"].iloc[-1])}


def _history(g: pd.DataFrame) -> list[tuple]:
    """The layer's entries in date order: (date, "active", "dormant" or None without a status, depth from, depth to in cm)."""
    def cm(v):
        return None if v is None or pd.isna(v) else float(v)

    out = []
    for r in g.to_dict("records"):
        d = r.get("date_local")
        if d is not None and not pd.isna(d):
            has = r.get("status") is not None and not pd.isna(r["status"]) and str(r["status"]).strip()
            state = None if not has else "dormant" if r["dormant"] else "active"
            out.append((d, state, cm(r.get("depth_min_cm")), cm(r.get("depth_max_cm"))))
    return sorted(out, key=lambda x: (x[0], str(x[1:])))


def infoex_layers(pwl: pd.DataFrame, join: bool = True) -> pd.DataFrame:
    """One row per InfoEx persistent weak layer: name, burial date, grain family, last active and dormant dates.
    ``join`` first gives unnamed layers their date from the other tables (ADR-795)."""
    if pwl.empty:
        return pd.DataFrame()
    if join:
        pwl, _ = layerlink.join(pwl)
    rows = []
    for r in pwl.to_dict("records"):
        ref = r.get("burial_date") or r.get("date_local")
        if ref is None or pd.isna(ref):
            continue
        season = season_of(ref)
        burial = r.get("burial_date")
        if burial is None or pd.isna(burial):
            burial = date_in_name(r.get("layer_name"), season)
        if burial is None:
            continue
        fam = grain_family(r.get("grain")) or grain_family(r.get("layer_name"))
        lid = r.get("layer_id")
        status = str(r.get("status") or "").lower()
        joined = None if pd.isna(r.get("joined")) else r["joined"]
        deep = [x for x in (r.get("depth_min_cm"), r.get("depth_max_cm")) if x is not None and not pd.isna(x)]
        rows.append({**r, "burial": burial, "season": season_of(burial), "family": fam,
                     "basal": "basal" in str(r.get("layer_name") or "").lower(),
                     "dormant": any(w in status for w in DORMANT),
                     "joined": joined, "depth_cm": sum(deep) / len(deep) if deep else None,
                     # a joined layer goes by its date: the same layer can have an ID in each of several areas
                     "key": lid if lid is not None and not pd.isna(lid) and not joined else f"{burial}|{fam or '?'}"})
    if not rows:
        return pd.DataFrame()
    # layers other tables only name stand in where the layer table itself has no dated name for them
    mine = [r for r in rows if r.get("mention") is not True]
    own = {r["season"] for r in mine if not r["joined"]}
    have = {(r["burial"], f) for r in mine if r["joined"] for f in (r["family"], None)}
    df = pd.DataFrame(mine + [r for r in rows if r.get("mention") is True and r["season"] not in own
                              and (r["burial"], r["family"]) not in have])
    out = []
    for key, g in df.groupby("key"):
        dates = g["date_local"].dropna() if "date_local" in g else pd.Series(dtype=object)
        act = g.loc[~g["dormant"], "date_local"].dropna() if "date_local" in g else pd.Series(dtype=object)
        dor = g.loc[g["dormant"], "date_local"].dropna() if "date_local" in g else pd.Series(dtype=object)
        first = g.iloc[0]
        out.append({"key": key, "layer_name": first.get("layer_name"), "burial": first["burial"],
                    "season": first["season"], "family": next(iter(g["family"].dropna()), None), "basal": bool(g["basal"].any()),
                    "location": first.get("location"), "lat": first.get("lat"), "lon": first.get("lon"),
                    "elev_m": first.get("elev_m"), "date_local": first["burial"],
                    "entries": int(len(g)), "last_active": max(act) if len(act) else None,
                    "dormant_from": min(dor) if len(dor) else None,
                    "last_entry": max(dates) if len(dates) else None, "joined": next(iter(g["joined"].dropna()), None),
                    "history": _history(g), **_depths(g)})
    return pd.DataFrame(out)


def _model_tracks(md: ModelData, plot: str, season: str) -> list[dict]:
    tr = md.trackers.get((plot, season))
    if not tr:
        return []
    return [{**t, "burial": dt.date.fromisoformat(t["buried"])} for t in tr.get("tracks", [])]


def _fits(fam: str | None, t: dict, same_grain: bool) -> bool:
    if fam == "CR":
        return t["kind"] == "CR"
    if fam in ("FC", "DH", "SH"):
        return t["kind"] == fam if same_grain else (t["kind"] in ("FC", "DH", "SH") and t["weak"])
    return t["kind"] != "CR" and t["weak"]  # grain not given: any model weak layer


def _found(layer: dict, tracks: list[dict], tol: int, same_grain: bool, shift: int = 0) -> dict | None:
    best = None
    for t in tracks:
        if t["basal"] != layer["basal"] or not _fits(layer["family"], t, same_grain):
            continue
        err = (t["burial"] + dt.timedelta(days=shift) - layer["burial"]).days
        if abs(err) <= tol and (best is None or abs(err) < abs(best[0])):
            best = (err, t)
    return None if best is None else {"err": best[0], "track": best[1]}


def pwl_check(pwl: pd.DataFrame, md: ModelData, st: Settings) -> tuple[dict, pd.DataFrame]:
    lay = infoex_layers(pwl)
    if lay.empty:
        return {"n": 0}, pd.DataFrame()
    placed = place(lay, st, region_wide=True)
    tol = st.matching.burial_tol_days
    det = []
    for r in placed.to_dict("records"):
        tracks = _model_tracks(md, r["plot"], r["season"])
        if (r["plot"], r["season"]) not in md.trackers:
            continue
        same = _found(r, tracks, tol, True)
        anyp = _found(r, tracks, tol, False)
        life = None
        if anyp and r.get("dormant_from") is not None:
            end = anyp["track"].get("gone") or anyp["track"].get("last")
            life = (dt.date.fromisoformat(end) - r["dormant_from"]).days
        det.append({**{k: r[k] for k in ("key", "layer_name", "burial", "season", "family", "basal", "plot", "joined",
                                       "last_active", "dormant_from", "depth_entries", "depth_first_cm", "depth_last_cm")},
                    "found_same_grain": same is not None, "found_any_weak": anyp is not None,
                    "burial_error_days": None if anyp is None else anyp["err"],
                    "model_name": None if anyp is None else anyp["track"]["name"],
                    "model_minus_infoex_end_days": life})
    det_df = pd.DataFrame(det)
    if det_df.empty:
        return {"n": 0, "note": "no InfoEx layer fell in a winter the model files cover"}, det_df
    per_layer = det_df.groupby("key").agg(same=("found_same_grain", "any"), anyw=("found_any_weak", "any"),
                                          family=("family", "first"), basal=("basal", "first"))
    # chance: every model burial date in a winter shifted by the same random number of days (kept within +-45 d)
    rng = np.random.default_rng(RNG_SEED)
    chance = []
    for _ in range(SHIFTS):
        hits = defaultdict(bool)
        shifts = {k: int(rng.integers(-45, 46)) for k in md.trackers}
        for r in placed.to_dict("records"):
            if (r["plot"], r["season"]) not in md.trackers:
                continue
            tracks = _model_tracks(md, r["plot"], r["season"])
            s = shifts[(r["plot"], r["season"])]
            s = s if abs(s) > tol else s + 2 * tol + 1
            hits[r["key"]] |= _found(r, tracks, tol, False, shift=s) is not None
        chance.append(np.mean(list(hits.values())) if hits else 0.0)
    # model weak layers no InfoEx layer names (winters and plots with InfoEx tracking only)
    seen = set(zip(det_df["plot"], det_df["season"], strict=True))
    lays = {k: g for k, g in placed.groupby(["plot", "season"])}
    false_n = model_n = 0
    for (plot, season) in seen:
        g = lays[(plot, season)].to_dict("records")
        for t in _model_tracks(md, plot, season):
            if not t["weak"] or t["basal"]:
                continue
            model_n += 1
            if not any(abs((t["burial"] - x["burial"]).days) <= tol and x["family"] != "CR" and not x["basal"]
                       for x in g):
                false_n += 1
    errs = det_df["burial_error_days"].dropna()
    life = det_df["model_minus_infoex_end_days"].dropna()
    summ = {
        "n": int(len(per_layer)),
        "found_any_weak_layer": _rate(int(per_layer["anyw"].sum()), len(per_layer)),
        "found_same_grain": _rate(int(per_layer["same"].sum()), len(per_layer)),
        "found_by_chance": round(float(np.mean(chance)), 3),
        "burial_error_days_median": None if errs.empty else float(errs.abs().median()),
        "end_date_model_minus_infoex_days_median": None if life.empty else float(life.median()),
        "end_date_n": int(len(life)),
        "model_weak_layers": {"n": model_n, "share_not_named_by_infoex": _rate(false_n, model_n)},
        "by_grain": {f: {"n": int(len(g)), "found_any_weak_layer": _rate(int(g["anyw"].sum()), len(g)),
                         "found_same_grain": _rate(int(g["same"].sum()), len(g))}
                     for f, g in per_layer.groupby(per_layer["family"].fillna("unknown"))},
        "by_plot": {p: {"n": int(len(g)), "found_any_weak_layer": _rate(int(g["found_any_weak"].sum()), len(g))}
                    for p, g in det_df.groupby("plot")},
    }
    return summ, det_df


# ---------------------------------------------------------------- stability tests vs model weak layer depths

def _covered(layers: list[dict], hs: float, tol: float) -> float:
    """Share of the column (0 .. hs cm below the surface) within tol of a buried model weak layer."""
    if hs <= 0:
        return 0.0
    iv = sorted((max(0.0, x["depth"] - tol), min(hs, x["depth"] + x["dz"] + tol)) for x in layers)
    tot, cur = 0.0, None
    for a, b in iv:
        if cur is None or a > cur[1]:
            if cur:
                tot += cur[1] - cur[0]
            cur = [a, b]
        else:
            cur[1] = max(cur[1], b)
    if cur:
        tot += cur[1] - cur[0]
    return min(1.0, tot / hs)


def _weak(layers: list[dict]) -> list[dict]:
    return [x for x in layers if x.get("weak") and x.get("status") != "at surface"]


def _hit(z: float, layers: list[dict], tol: float) -> bool:
    return any(x["depth"] - tol <= z <= x["depth"] + x["dz"] + tol for x in layers)


def tests_check(tests: pd.DataFrame, md: ModelData, st: Settings) -> tuple[dict, pd.DataFrame]:
    placed = place(tests, st)
    tol = st.matching.depth_tol_cm
    det = []
    for r in placed.to_dict("records"):
        failed, reactive = test_outcome(r.get("test_type"), r.get("result"), r.get("fracture"))
        z = r.get("depth_cm")
        layers = layers_on(md, r["plot"], r["date_local"])
        hs = hs_on(md, r["plot"], r["date_local"])
        if not failed or z is None or pd.isna(z) or layers is None or not hs:
            continue
        weak = _weak(layers)
        zs = z * hs / r["hs_cm"] if r.get("hs_cm") and not pd.isna(r["hs_cm"]) and r["hs_cm"] > 0 else None
        det.append({"plot": r["plot"], "season": r["season"], "date_local": r["date_local"],
                    "test_type": r.get("test_type"), "reactive": reactive,
                    "persistent_grain": persistent(r.get("layer_grain")),
                    "hit": _hit(z, weak, tol), "hit_scaled": None if zs is None else _hit(zs, weak, tol),
                    "chance": _covered(weak, hs, tol), "model_hs": hs})
    df = pd.DataFrame(det)
    if df.empty:
        return {"n": 0}, df

    def block(g: pd.DataFrame) -> dict:
        sc = g["hit_scaled"].dropna()
        return {"n": int(len(g)), "hit": _rate(int(g["hit"].sum()), len(g)), "chance": round(float(g["chance"].mean()), 3),
                "hit_depth_scaled_to_model_hs": _rate(int(sc.sum()), len(sc)), "n_scaled": int(len(sc))}

    summ = {"n": int(len(df)), "all_failures": block(df), "reactive": block(df[df["reactive"]]),
            "persistent_grain_failures": block(df[df["persistent_grain"]]),
            "by_plot": {p: block(g) for p, g in df.groupby("plot")}}
    return summ, df


# ---------------------------------------------------------------- daily signals vs avalanches and hazard

def _season_days(sig: pd.DataFrame) -> pd.DataFrame:
    sig = sig.copy()
    sig["season"] = sig["date"].map(season_of)
    return sig[sig["date"].map(lambda d: d.month in SEASON_MONTHS)]


def avalanche_check(av: pd.DataFrame, md: ModelData, st: Settings) -> tuple[dict, pd.DataFrame]:
    placed = place(av, st)
    if placed.empty or md.signals.empty:
        return {"n": 0}, pd.DataFrame()
    m = st.matching
    kinds = placed["character"].map(problem_kind) if "character" in placed else pd.Series(None, index=placed.index)
    pers = kinds.isin(["persistent", "deep persistent"])
    if "layer_grain" in placed:
        pers |= placed["layer_grain"].map(persistent)
    if "layer_name" in placed:
        pers |= placed["layer_name"].map(persistent)
    slab = placed["slab_cm"] if "slab_cm" in placed else pd.Series(np.nan, index=placed.index)
    placed = placed.assign(
        persistent=(placed["size"] >= m.min_size) & pers,
        deep=(placed["size"] >= m.deep_min_size) & ((kinds == "deep persistent") | (pers & (slab >= m.deep_min_cm))),
        large_natural=(placed["size"] >= m.min_size) & placed["trigger"].map(natural))
    events = {e: set(zip(placed.loc[placed[e], "plot"], placed.loc[placed[e], "date_local"], strict=True))
              for e in ("persistent", "deep", "large_natural")}
    covered = set(zip(placed["plot"], placed["season"], strict=True))  # winters and plots with any InfoEx avalanche record
    sig = _season_days(md.signals)
    sig = sig[[(p, s) in covered for p, s in zip(sig["plot"], sig["season"], strict=True)]]
    sig = sig[[not day_left_out(p, d, m.lead_days, st) for p, d in zip(sig["plot"], sig["date"], strict=True)]]
    if sig.empty:
        return {"n": 0, "note": "no model days in winters with InfoEx avalanche records"}, pd.DataFrame()
    for e, ev in events.items():
        sig[e] = [any((p, d + dt.timedelta(days=k)) in ev for k in range(m.lead_days + 1))
                  for p, d in zip(sig["plot"], sig["date"], strict=True)]
    summ: dict = {"n_records": int(len(placed)), "lead_days": m.lead_days}
    for e in events:
        summ[e] = {name: auc_by_winter(g, "value", e) for name, g in sig.groupby("signal")}
    return summ, sig


def hazard_check(hz: pd.DataFrame, md: ModelData, st: Settings) -> tuple[dict, pd.DataFrame]:
    placed = place(hz, st, region_wide=True)
    if placed.empty or md.signals.empty:
        return {"n": 0}, pd.DataFrame()
    placed["kind"] = placed["problem"].map(problem_kind)
    placed["lik"] = placed["likelihood"].map(likelihood) if "likelihood" in placed else np.nan
    if "likelihood_rank" in placed:  # InfoEx's own download: sensitivity and distribution instead of a likelihood
        placed["lik"] = placed["lik"].astype(float).fillna(placed["likelihood_rank"].astype(float))
        named = set(placed.loc[placed["kind"].notna(), "season"])
        placed = placed[placed["season"].isin(named)]  # a winter that never names a problem says nothing about them
        if placed.empty:
            return {"n": 0}, pd.DataFrame()
    bands = ["all"] + sorted(b for b in placed.get("elev_band", pd.Series(dtype=object)).dropna().unique())
    summ: dict = {"n_records": int(len(placed))}
    sig = _season_days(md.signals)
    det = []
    for band in bands:
        g = placed if band == "all" else placed[placed["elev_band"] == band]
        g = g.assign(plik=g["lik"].where(g["kind"].isin(["persistent", "deep persistent"])))
        days = g.groupby(["plot", "date_local"]).agg(
            persistent=("kind", lambda k: bool(k.isin(["persistent", "deep persistent"]).any())),
            deep=("kind", lambda k: bool((k == "deep persistent").any())),
            lik=("plik", "max"))
        days = days.reset_index().rename(columns={"date_local": "date"})
        j = sig.merge(days, on=["plot", "date"], how="inner")
        if j.empty:
            continue
        j["band"] = band
        det.append(j)
        out = {}
        for name, s in j.groupby("signal"):
            blk = {"persistent_problem": auc_by_winter(s, "value", "persistent"),
                   "deep_persistent_problem": auc_by_winter(s, "value", "deep")}
            lk = s.dropna(subset=["lik"])
            blk["likelihood_rank_corr"] = {"n": int(len(lk)), "spearman": None if len(lk) < 3 or lk["lik"].nunique() < 2 or lk["value"].nunique() < 2
                                           else round(float(lk["value"].rank().corr(lk["lik"].rank())), 3)}
            out[name] = blk
        summ[band] = out
    return summ, (pd.concat(det, ignore_index=True) if det else pd.DataFrame())


# ---------------------------------------------------------------- profiles and snow depth

def profile_check(pr: pd.DataFrame, md: ModelData, st: Settings) -> tuple[dict, pd.DataFrame]:
    placed = place(pr, st)
    if placed.empty:
        return {"n": 0}, pd.DataFrame()
    tol = st.matching.depth_tol_cm
    if "profile_id" not in placed:
        placed["profile_id"] = None
    placed["pid"] = placed["profile_id"].fillna(placed["date_local"].astype(str) + "|" + placed.get("location", "").astype(str))
    det = []
    for (plot, _pid), g in placed.groupby(["plot", "pid"]):
        d = g["date_local"].iloc[0]
        layers, mhs = layers_on(md, plot, d), hs_on(md, plot, d)
        if layers is None:
            continue
        top = pd.concat([g["top_cm"], g["bottom_cm"]]).max()
        ohs = g["hs_cm"].dropna().max() if "hs_cm" in g and g["hs_cm"].notna().any() else top
        weak = _weak(layers)
        obs = []
        for r in g.to_dict("records"):
            if not persistent(r.get("grain")) or pd.isna(r.get("top_cm")) or pd.isna(r.get("bottom_cm")):
                continue
            hi, lo = max(r["top_cm"], r["bottom_cm"]), min(r["top_cm"], r["bottom_cm"])
            z0, z1 = (ohs - hi, ohs - lo) if st.profile_heights == "from_ground" else (lo, hi)
            obs.append((z0, z1))
        found = sum(any(x["depth"] - tol <= z1 and x["depth"] + x["dz"] + tol >= z0 for x in weak) for z0, z1 in obs)
        # chance: the same observed layer placed anywhere in the column would touch a model weak layer this often
        chance = sum(_covered(weak, ohs, tol + (z1 - z0)) for z0, z1 in obs)
        backed = sum(any(x["depth"] - tol <= z1 and x["depth"] + x["dz"] + tol >= z0 for z0, z1 in obs)
                     for x in weak if x["depth"] <= ohs)
        nmod = sum(1 for x in weak if x["depth"] <= ohs)
        det.append({"plot": plot, "season": g["season"].iloc[0], "date_local": d, "obs_hs": ohs, "model_hs": mhs,
                    "obs_persistent_layers": len(obs), "found": found, "found_chance": chance, "model_weak_layers": nmod, "backed": backed})
    df = pd.DataFrame(det)
    if df.empty:
        return {"n": 0}, df
    diff = (df["model_hs"] - df["obs_hs"]).dropna()

    def block(x: pd.DataFrame) -> dict:
        dd = (x["model_hs"] - x["obs_hs"]).dropna()
        return {"n": int(len(x)), "hs_bias_cm": round(float(dd.mean()), 1) if len(dd) else None,
                "hs_mae_cm": round(float(dd.abs().mean()), 1) if len(dd) else None,
                "observed_persistent_layers_found": _rate(int(x["found"].sum()), int(x["obs_persistent_layers"].sum())),
                "found_by_chance": (None if x["obs_persistent_layers"].sum() == 0 else
                                    round(float(x["found_chance"].sum() / x["obs_persistent_layers"].sum()), 3)),
                "model_weak_layers_seen_in_profile": _rate(int(x["backed"].sum()), int(x["model_weak_layers"].sum()))}

    summ = {**block(df), "n_hs": int(len(diff)), "by_plot": {p: block(g) for p, g in df.groupby("plot")}}
    return summ, df


def weather_check(wx: pd.DataFrame, md: ModelData, st: Settings) -> tuple[dict, pd.DataFrame]:
    placed = place(wx, st)
    rows = []
    for r in placed.to_dict("records"):
        mh = hs_on(md, r["plot"], r["date_local"])
        if mh is None or r.get("hs_cm") is None or pd.isna(r["hs_cm"]):
            continue
        rows.append({"plot": r["plot"], "season": r["season"], "date_local": r["date_local"], "obs_hs": r["hs_cm"],
                     "model_hs": mh})
    df = pd.DataFrame(rows)
    if df.empty:
        return {"n": 0}, df

    def block(x):
        d = x["model_hs"] - x["obs_hs"]
        return {"n": int(len(x)), "hs_bias_cm": round(float(d.mean()), 1), "hs_mae_cm": round(float(d.abs().mean()), 1)}

    return {**block(df), "by_plot": {p: block(g) for p, g in df.groupby("plot")}}, df


CHECKS = {"pwl": pwl_check, "test": tests_check, "avalanche": avalanche_check, "hazard": hazard_check,
          "profile": profile_check, "weather": weather_check}
