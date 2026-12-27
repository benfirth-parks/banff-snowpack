"""The wind slab number fixed on 2026-12-27 for one test on the 2026-27 bulletins (ADR-935). Kept apart from the persistent and
deep numbers (spring.py, ADR-882), whose files this never writes. Rules: docs/lab/wind_slab_spring_2027.md.
fit:      python wind_slab.py fit FEATURES_NPZ LABELS_CSV OUT_JSON            (done once, winters 2012-13 to 2021-22)
rehearse: python wind_slab.py rehearse FEATURES_NPZ LABELS_CSV FROZEN_JSON    (each past winter hidden and judged as July will be)
score:    python wind_slab.py score FEATURES_NPZ LABELS_CSV FROZEN_JSON       (2026-27, once)

Plain weather, and plain weather plus five numbers about blown snow, all from ERA5. Research only: decision support, not an avalanche
forecast."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import measure as M  # noqa: E402
import spring  # noqa: E402

PART = "wind_slab"
SETTLE_D, FADE_D = 3.0, 1.5  # loose snow stops being blowable, and blown snow stops mattering, over these many days


def blown(winter, d, w24, drift24, ta24, scale):
    """Snow moved in the last day and over the last days (mm water): a store of loose snow, filled by snowfall and emptied by drift."""
    moved, recent = np.zeros(len(d)), np.zeros(len(d))
    for w in np.unique(winter):
        store = kept = 0.0
        last = None
        i_w = np.flatnonzero(winter == w)
        for i in i_w[np.argsort(d[i_w])]:
            gap = 1 if last is None else d[i] - last
            store = store * np.exp(-gap / SETTLE_D) + w24[i]
            mv = store * (1 - np.exp(-drift24[i] / scale)) * (ta24[i] < 0)
            store -= mv
            kept = kept * np.exp(-gap / FADE_D) + mv
            moved[i], recent[i], last = mv, kept, d[i]
    return moved, recent


def inputs(D, scale=None):
    """Per day: spring.py's weather columns and the five numbers. scale: the middle daily drift of the fitting winters."""
    day, nd = D["day"], len(D["lab"])
    n = np.bincount(day, minlength=nd)
    m = lambda c: np.bincount(day, D["S"][:, M.S_[c]].astype(float), nd) / n  # noqa: E731
    d = D["lab"]["d"].to_numpy()
    wx = np.column_stack([*(m(c) for c in spring.WX), d, (d - 135.0) ** 2 / 1000])
    d24, d72 = m("drift24_3"), m("drift72_3")
    if scale is None:
        scale = float(np.median(d24[d24 > 0]))
    a, b = blown(D["winter"], d, m("w24"), d24, m("ta24"), scale)
    lg = np.log1p
    return {"wx": wx, PART: np.column_stack([m("vmax24"), lg(d24), lg(d72), lg(a), lg(b)])}, scale


def main():
    mode, path = sys.argv[1], Path(sys.argv[4])
    sys.argv = [sys.argv[0], *sys.argv[2:]]
    import evolve as E

    E.load()
    spring.PARTS = (PART,)
    D, keys, win = E.D, E.D["keys"], E.D["winter"]
    d, every = D["lab"]["d"].to_numpy(), np.ones(len(win), bool)
    if mode == "fit":
        assert win.max() <= 2021, "never fit on a kept-aside or blind winter"
        inp, scale = inputs(D)
        path.write_text(json.dumps({"fixed": "2026-12-27", "winters": np.unique(win).tolist(), "drift_scale": scale,
                                    "weather": [*spring.WX, "d", "d2"], "added": ["vmax24", "log drift 24 h", "log drift 72 h",
                                                                                  "log snow moved 24 h", "log snow moved, fading"],
                                    "models": spring.models(inp, keys, every)}, indent=1))
        return
    frozen = json.loads(path.read_text())
    inp, _ = inputs(D, frozen["drift_scale"])
    if mode == "score":
        print(json.dumps(spring.judge(frozen["models"], inp, keys, every, d), indent=1))
        return
    got = [spring.judge(spring.models(inp, keys, win != w), inp, keys, win == w, d, draws=500)[PART] for w in np.unique(win)]
    for w, r in zip(np.unique(win), got, strict=True):
        print(w, json.dumps(r))
    g = np.array([r["gain"] for r in got])
    print("mean gain", g.mean().round(3), "| 0.02 or more:", int((g >= 0.02).sum()), "| holds:",
          sum(r["gain"] >= 0.02 and r["range"][0] > 0 for r in got), "| fails:", int((g <= 0).sum()))


if __name__ == "__main__":
    main()
