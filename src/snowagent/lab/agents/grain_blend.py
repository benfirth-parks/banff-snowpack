"""ADR-801: the steady grain blend, a small network's second opinion on the bulk grain type of the drawn layers.

A recurrent network reads the visible weather day by day, and the latest pit of the season when the case has one, and
gives for 40 equal height bands the share of each bulk grain type (new snow, fragments, rounds, facets, depth hoar, melt
forms). A drawn layer takes another bulk type when the network's share for it, averaged over the layer's height, is at
least ``THRESHOLD``. Depth, boundaries, hardness, presence and depth ranges stay the column's own; crusts, surface hoar
and ice are never relabelled, and no layer is added or removed.

``config/grain_blend_v1.npz`` holds 21 trainings (seven groups of winters left out, three starts each) as plain numbers;
their shares are averaged. In the lab tests each past winter was read only by the three networks that had it left out
(``steady-grain-blend-2026-12-24``). A winter after 2022-23 was seen by none of them, so all 21 are used. On a past open
winter this agent is therefore NOT a fair test: 18 of the 21 networks have seen its pits.

The gene ``proc_grain_blend`` (fixed, default off) names the version. A version's file never changes (its hash is checked);
new networks are a new version. Only numpy is needed.

``v1-cuts`` (ADR-900): the same networks, but their shares are used while the layers are cut (``layer_cuts.Naming``), so a
layer's name and its boundaries are chosen together and nothing is relabelled afterwards.
"""

from __future__ import annotations

import hashlib
import io
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from snowagent.lab.agents import column as cm
from snowagent.lab.agents.common import latest_season_pit, pit_snow_depth
from snowagent.lab.schemas.benchmark import VisibleBenchmarkCase
from snowagent.lab.schemas.prediction import SnowpackPrediction

ROOT = Path(__file__).resolve().parents[4]
VERSIONS = {"v1": ("config/grain_blend_v1.npz", "7bf8540eb3e6093acd689f32c8299a27be008e1a1b041cef6ace1216adb44114")}
THRESHOLD = 0.60
JOINT = "-cuts"
BANDS = 40
BULK = ("PP", "DF", "RG", "FC", "DH", "MF")
PLOTS = ("BOW", "GOAT", "SIMP", "PARK")  # the plots the networks were trained on; any other has none marked
PIT_FEATURES = len(BULK) + 5


def is_on(g: dict) -> bool:
    return str(g.get("proc_grain_blend", "off")) != "off"


def joint(g: dict) -> bool:
    """ADR-900: the shares go into the search for the cuts (``col_layer_cuts`` must be on)."""
    if not str(g.get("proc_grain_blend", "off")).endswith(JOINT):
        return False
    if g.get("col_layer_cuts", "off") != "on":
        raise ValueError("proc_grain_blend v1-cuts needs col_layer_cuts on")
    return True


def case_shares(case: VisibleBenchmarkCase, bare: VisibleBenchmarkCase, version: str) -> np.ndarray | None:
    """The networks' mean shares (bands from the ground up, bulk types) for ``case``; None without a day of weather."""
    days, pit, hs, age = case_inputs(case, bare)
    if not len(days):
        return None
    return grain_shares(networks(version.removesuffix(JOINT)), days, pit, hs, age).mean(0)


@lru_cache(maxsize=2)
def networks(version: str) -> dict[str, np.ndarray]:
    """The stored weights, one leading axis over the networks."""
    name, want = VERSIONS[version]
    blob = (ROOT / name).read_bytes()
    got = hashlib.sha256(blob).hexdigest()
    if got != want:
        raise ValueError(f"{name} is not the file of grain blend {version} (sha256 {got[:12]}, expected {want[:12]})")
    with np.load(io.BytesIO(blob), allow_pickle=False) as z:
        return {k: z[k].astype(np.float32) for k in z.files if k != "names"}


def bulk_of(code: str | None) -> tuple[int, int]:
    """Bulk type index (or -1) and 0 for plain snow, 1 for a crust or ice, 2 for surface hoar."""
    if not code or code in ("UNKNOWN", "?"):
        return -1, 0
    if code.startswith(("MFcr", "IF")):
        return BULK.index("MF"), 1
    if code.startswith("SH"):
        return BULK.index("FC"), 2
    for i, k in enumerate(BULK):
        if code.startswith(k):
            return i, 0
    return (BULK.index("RG"), 0) if code.startswith("MM") else (-1, 0)


def daily_features(ta, rh, vw, sw, lw, psum, hs, end: int, plot: str, doy_end: float) -> np.ndarray:
    """One row per day, oldest first, from the hourly weather up to index ``end``; days end at that hour."""
    n = (end + 1) // 24
    if n <= 0:
        return np.zeros((0, 15 + len(PLOTS)), np.float32)
    part = slice(end + 1 - n * 24, end + 1)

    def day(x) -> np.ndarray:
        return np.asarray(x[part], float).reshape(n, 24)

    t, p, w = day(ta), np.nan_to_num(day(psum)), np.nan_to_num(day(vw), nan=2.0)
    t = np.where(np.isfinite(t), t, np.nanmean(t) if np.isfinite(t).any() else -5.0)
    snow = (p * np.clip((1.5 - t) / 2.0, 0, 1)).sum(1)
    if hs is not None:
        h = day(hs)
        have = np.isfinite(h).any(1)
        last = np.array([r[np.isfinite(r)][-1] if np.isfinite(r).any() else 0.0 for r in h])
    else:
        have, last = np.zeros(n, bool), np.zeros(n)
    prev = np.concatenate([[0.0], last[:-1]])
    gain = np.where(have & np.concatenate([[False], have[:-1]]), last - prev, 0.0)
    doy = doy_end - np.arange(n - 1, -1, -1)
    since_september = ((doy - 244) % 365) / 200.0
    rows = np.stack([t.mean(1) / 10, t.min(1) / 10, t.max(1) / 10, p.sum(1) / 10, snow / 10, (p.sum(1) - snow) / 10,
                     w.mean(1) / 5, w.max(1) / 10, np.nan_to_num(day(rh), nan=0.7).mean(1),
                     np.nan_to_num(day(sw)).mean(1) / 100, np.nan_to_num(day(lw), nan=250.0).mean(1) / 100 - 2.5, last,
                     have.astype(float), gain * 5, since_september], 1)
    where = np.zeros((n, len(PLOTS)))
    if plot in PLOTS:
        where[:, PLOTS.index(plot)] = 1
    return np.concatenate([rows, where], 1).astype(np.float32)


def pit_features(layers: list[tuple[float, float, str | None, float | None]], hs: float) -> np.ndarray:
    """A pit as bands from the ground up: grain shares, share known, crust, surface hoar, hardness / 3, hardness known.
    ``layers``: (top, bottom, grain, hand-hardness index), metres from the surface."""
    cls = np.zeros((BANDS, len(BULK)))
    known, crust, hoar, hard_sum, hard_share = (np.zeros(BANDS) for _ in range(5))
    width = 1.0 / BANDS
    for top, bottom, code, hard in layers:
        a, b = max(0.0, 1 - bottom / hs), min(1.0, 1 - top / hs)
        if b <= a:
            if code and code.startswith("SH"):  # a hoar note without a thickness
                hoar[min(int(b * BANDS), BANDS - 1)] = 1
            continue
        ci, special = bulk_of(code)
        for k in range(int(a * BANDS), min(int(np.ceil(b * BANDS - 1e-9)), BANDS)):
            overlap = min(b, (k + 1) * width) - max(a, k * width)
            if overlap <= 0:
                continue
            f = overlap / width
            if special == 1 and (overlap * hs >= 0.004 or f >= 0.2):
                crust[k] = 1
            if special == 2:
                hoar[k] = 1
            if ci >= 0:
                known[k] += f
                if special == 0 or f >= 0.5:
                    cls[k, ci] += f
            if hard is not None and np.isfinite(hard) and special == 0:
                hard_sum[k] += f * hard
                hard_share[k] += f
    s = cls.sum(1, keepdims=True)
    cls = np.divide(cls, s, out=np.zeros_like(cls), where=s > 0)
    hard = np.divide(hard_sum, hard_share, out=np.zeros(BANDS), where=hard_share > 0.3)
    return np.column_stack([cls, known, crust, hoar, hard / 3.0, hard_share > 0.3]).astype(np.float32)


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def _softplus(x: np.ndarray) -> np.ndarray:
    return np.logaddexp(0.0, x)


def _dense(net: dict, name: str, x: np.ndarray) -> np.ndarray:
    """A linear layer of every network: ``x`` (networks, n in) or (networks, rows, n in)."""
    w, b = net[f"{name}.weight"], net[f"{name}.bias"]
    if x.ndim == 2:
        return np.einsum("moi,mi->mo", w, x) + b
    return x @ w.transpose(0, 2, 1) + b[:, None, :]


def _relu(x: np.ndarray) -> np.ndarray:
    return np.maximum(x, 0.0)


def _gru_last(net: dict, x: np.ndarray, layer: int, keep_all: bool) -> np.ndarray:
    """One GRU layer over ``x`` (networks, days, n in): every day's state, or the last."""
    wi, wh = net[f"gru.weight_ih_l{layer}"], net[f"gru.weight_hh_l{layer}"]
    bi, bh = net[f"gru.bias_ih_l{layer}"], net[f"gru.bias_hh_l{layer}"]
    n = wh.shape[2]
    inp = x @ wi.transpose(0, 2, 1) + bi[:, None, :]
    h, out = np.zeros((x.shape[0], n), x.dtype), []
    for d in range(x.shape[1]):
        rec = (wh @ h[:, :, None])[:, :, 0] + bh
        reset, update = _sigmoid(inp[:, d, :n] + rec[:, :n]), _sigmoid(inp[:, d, n:2 * n] + rec[:, n:2 * n])
        new = np.tanh(inp[:, d, 2 * n:] + reset * rec[:, 2 * n:])
        h = (1.0 - update) * new + update * h
        if keep_all:
            out.append(h)
    return np.stack(out, 1) if keep_all else h


def day_states(net: dict, days: np.ndarray) -> np.ndarray:
    """Every network's memory at the end of each day: (networks, days, n). A day's state depends on that day and the ones
    before it only, so one pass serves every profile of a run that ends at the same hour of the day (the site, ADR-960)."""
    m = net["inp.weight"].shape[0]
    x = _relu(_dense(net, "inp", np.broadcast_to(days, (m, *days.shape))))
    return _gru_last(net, _gru_last(net, x, 0, True), 1, True)


def grain_shares(net: dict, days: np.ndarray | None, pit: np.ndarray | None = None, pit_hs: float = 0.0,
                 pit_age_days: float = 0.0, state: np.ndarray | None = None) -> np.ndarray:
    """Share of each bulk grain type per band from the ground up, for every network: (networks, bands, types).
    ``state``: the last day's ``day_states``, when the caller has them; ``days`` is then not read."""
    m = net["inp.weight"].shape[0]
    has = 0.0 if pit is None else 1.0
    if pit is None:
        pit, pit_hs, pit_age_days = np.zeros((BANDS, PIT_FEATURES), np.float32), 0.0, 0.0
    if state is None:
        x = _relu(_dense(net, "inp", np.broadcast_to(days, (m, *days.shape))))
        h = _gru_last(net, _gru_last(net, x, 0, True), 1, False)
    else:
        h = state
    age = min(max(pit_age_days / 30.0, 0.0), 4.0)

    def with_(*v: float) -> np.ndarray:
        return np.concatenate([h, np.broadcast_to(np.array(v, h.dtype), (m, len(v)))], 1)

    depth = _softplus(_dense(net, "depth.2", _relu(_dense(net, "depth.0", with_(pit_hs, age, has))))[:, 0] + 0.5)
    squeeze = 0.6 + 0.45 * _sigmoid(_dense(net, "squeeze.2", _relu(_dense(net, "squeeze.0", with_(age))))[:, 0] + 1.5)
    z = (np.arange(BANDS, dtype=np.float32) + 0.5) / BANDS
    u = z[None, :] * depth[:, None] / (squeeze[:, None] * max(pit_hs, 0.05))  # the band's height in the pit
    inside = (u < 1.0) * has
    pos = np.clip(np.clip(u, 0, 1) * BANDS - 0.5, 0, BANDS - 1)
    lo = np.clip(np.floor(pos).astype(int), 0, BANDS - 1)
    hi = np.minimum(lo + 1, BANDS - 1)
    w = (pos - lo)[..., None]
    aligned = (pit[lo] * (1 - w) + pit[hi] * w) * inside[..., None]
    ctx = np.broadcast_to(_relu(_dense(net, "ctx", h))[:, None, :], (m, BANDS, net["ctx.bias"].shape[1]))
    flat = np.ones((m, BANDS))
    extra = np.stack([inside, np.clip(u, 0, 2) * has, flat * z, flat * age, flat * has], -1)
    band = np.concatenate([ctx, aligned, extra], -1).astype(np.float32)
    band = _dense(net, "band.5", _relu(_dense(net, "band.3", _relu(_dense(net, "band.0", band)))))
    out = _dense(net, "head.3", _relu(_dense(net, "head.0", h))).reshape(m, BANDS, len(BULK) + 3) + band
    e = np.exp(out[..., :len(BULK)] - out[..., :len(BULK)].max(-1, keepdims=True))
    return e / e.sum(-1, keepdims=True)


def case_inputs(case: VisibleBenchmarkCase, bare: VisibleBenchmarkCase) -> tuple:
    """The networks' inputs: daily weather (of ``bare``, the case without its pits), then the start pit's bands, depth
    and age, or None."""
    wx = cm.column_forcing(bare, -math.inf)
    end = int(np.searchsorted(wx.t, float(case.horizon_hours) + 1e-6, side="right")) - 1
    plot = str(getattr(case.site_code, "value", case.site_code))
    days = daily_features(wx.ta, wx.rh, wx.vw, wx.sw, wx.lw, wx.psum, wx.hs, end, plot,
                          float(case.as_of_day_of_year) + float(wx.t[end]) / 24.0)
    return days, *pit_inputs(latest_season_pit(case), float(case.horizon_hours))


def pit_inputs(pit, t_valid_h: float) -> tuple[np.ndarray | None, float, float]:
    """The start pit's bands, depth (m) and age (days) at hour ``t_valid_h`` of the pit's clock; None and zeros without."""
    from snowagent.lab.competition.scoring import hardness_index

    hs = pit_snow_depth(pit) if pit is not None else None
    if not hs:
        return None, 0.0, 0.0
    layers = [(x.top_depth_m, x.bottom_depth_m, x.grain_primary,
               x.hardness_index if x.hardness_index is not None else hardness_index(x.hardness)) for x in pit.layers]
    return pit_features(layers, hs), float(hs), float((t_valid_h - pit.t_rel_h) / 24.0)


_STATES: list[tuple] = []  # (forcing, plot, hour of the day, day of year at hour 0, version, states), newest last


def run_shares(wx, t_valid_h: float, pit, plot: str, doy: float, version: str) -> np.ndarray | None:
    """``case_shares`` for a site run (ADR-960): the networks' mean shares at hour ``t_valid_h`` of the forcing ``wx`` for a
    column started from ``pit``; ``doy``: the day of the year at that hour. Weather after the hour is never read: a day's
    state depends only on days up to it. None before the first full day."""
    end = int(np.searchsorted(wx.t, float(t_valid_h) + 1e-6, side="right")) - 1
    n, hour = (end + 1) // 24, (end + 1) % 24
    if n <= 0:
        return None
    net, origin = networks(version.removesuffix(JOINT)), round((doy - end / 24.0) % 365.0, 6)
    states = next((e[5] for e in _STATES if e[0] is wx and e[1:5] == (plot, hour, origin, version)), None)
    if states is None:
        last = hour - 1 + 24 * ((len(wx.t) - hour) // 24)
        days = daily_features(wx.ta, wx.rh, wx.vw, wx.sw, wx.lw, wx.psum, wx.hs, last, plot, doy + (last - end) / 24.0)
        states = day_states(net, days)
        _STATES.append((wx, plot, hour, origin, version, states))
        del _STATES[:-8]
    bands, hs, age = pit_inputs(pit, t_valid_h)
    return grain_shares(net, None, bands, hs, age, state=states[:, n - 1]).mean(0)


def relabel(pred: SnowpackPrediction, shares: np.ndarray, threshold: float = THRESHOLD) -> tuple[SnowpackPrediction, int]:
    """The prediction with the bulk grain types the ``shares`` (bands, types) are sure of, and how many changed."""
    from snowagent.lab.ingest.mapping import CONCERN_CLASSES, critical_class

    d = pred.model_dump()
    hs = d["bulk_state"]["snow_depth_m"]["p50"] if d.get("bulk_state") else None
    if not hs or hs <= 0:
        return pred, 0
    n, k = 0, np.arange(BANDS)
    for ly in d["layers"]:
        ci, special = bulk_of(ly["grain_form"][0] if ly.get("grain_form") else None)
        if ci < 0 or special:
            continue
        a, b = max(0.0, 1 - ly["bottom_depth_m"]["p50"] / hs), min(1.0, 1 - ly["top_depth_m"]["p50"] / hs)
        if b - a <= 1e-6:
            continue
        w = np.maximum(0.0, np.minimum(b, (k + 1) / BANDS) - np.maximum(a, k / BANDS))
        share = (shares * w[:, None]).sum(0) / w.sum()
        j = int(share.argmax())
        if j != ci and share[j] >= threshold:
            c = critical_class(BULK[j])[0]
            ly.update(grain_form=[BULK[j]], critical_class=c, is_layer_of_concern=c in CONCERN_CLASSES)
            n += 1
    return SnowpackPrediction.model_validate(d), n


def apply(pred: SnowpackPrediction, case: VisibleBenchmarkCase, bare: VisibleBenchmarkCase, version: str
          ) -> tuple[SnowpackPrediction, int]:
    """``pred`` for ``case`` after the blend ``version``, and how many layers changed grain type."""
    shares = case_shares(case, bare, version)
    return (pred, 0) if shares is None else relabel(pred, shares)
