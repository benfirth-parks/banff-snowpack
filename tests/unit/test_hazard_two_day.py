"""The locked two-day rating model (ADR-990): no look-ahead, and the verdict words follow the written marks."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("two_day", ROOT / "scripts/hazard_two_day/two_day.py")
T = importlib.util.module_from_spec(spec)
spec.loader.exec_module(T)


def weather(n=60):
    rng, idx = np.random.default_rng(0), pd.date_range("2020-09-16", periods=n, tz="UTC")
    cols = ["p", "v", "sw", "drift", "tcc", "dew", "vmax", "rate"] + [k + b for b in T.BANDS for k in ("s_", "r_", "T_", "X_", "N_", "pd_")]
    return pd.DataFrame(rng.random((n, len(cols))) * 5, index=idx, columns=cols)


def test_features_never_use_a_later_day():
    d = weather()
    changed = d.copy()
    changed.iloc[40:] = 99.0
    pd.testing.assert_frame_equal(T.features(d, "alp").iloc[:40], T.features(changed, "alp").iloc[:40])


def scored(err_wl, caught_wl):
    days = pd.date_range("2027-01-01", periods=100, tz="UTC")
    t = pd.concat([pd.DataFrame({"date": days, "band": b}) for b in ("alp", "tln")], ignore_index=True)
    up = np.arange(len(t)) % 5 == 0
    t["last"], t["y"], t["outlook"] = 2, np.where(up, 3, 2), 2
    t["e_L"], t["e_LS"], t["e_WL"] = 0.3, 0.3, err_wl
    t[["x_L", "x_LS", "x_WL"]] = True
    t["a_LS"], t["a_WL"] = up & (np.arange(len(t)) < 100), up & (np.arange(len(t)) < caught_wl)
    return t


def test_verdict_follows_the_marks():
    assert T.verdict(scored(0.27, 120))["verdict"] == "holds"
    assert T.verdict(scored(0.29, 120))["verdict"] == "unclear"
    assert T.verdict(scored(0.31, 120))["verdict"] == "fails"
    assert T.verdict(scored(0.27, 60))["verdict"] == "fails"
