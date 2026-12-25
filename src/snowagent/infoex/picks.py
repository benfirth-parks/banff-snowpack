"""Do the records choose better ways of drawing layers? (twelfth list ideas 67, 68, 70 and 72, ADR-897)

Each idea is a menu of ready versions of the drawing step, run beforehand on public weather (``picks.json``): the weak layers each version
follows through past winters, and its scores on the pits a start may see. No model runs here. For every start the version with the best pit score
plus ``train.WEIGHT`` x the fair weak-layer score (ADR-812) is chosen, once with the right records and once with another winter's (the control,
as in ``sides.wrong_winter``). The pits-only choice needs no records and is made in public.

What leaves the vault: one version number per idea, start and side (right or wrong winter). Scores and counts are neither written nor shown.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np

from snowagent.infoex import sides
from snowagent.infoex import train as T
from snowagent.infoex.fair import HALF_DAYS, MAX_DAYS, WINDOW
from snowagent.infoex.guard import VaultError

FORMAT = 1
FILE = "picks.json"
MIN_LAYERS, MIN_WINTERS = 15, 5  # fewer than this cannot choose anything

Layers = dict[tuple[str, str], list[tuple[dt.date, str, float]]]  # (plot, winter) -> burial date, grain, trust (0-1)


def load(f: Path) -> dict:
    if not f.is_file():
        raise VaultError(f"No drawing versions file at {f}.")
    d = json.loads(f.read_text())
    if d.get("format") != FORMAT:
        raise VaultError("This drawing versions file is for another version of the tools. Update them first.")
    seen = {w for m in d["menus"].values() for g in m["pits"].values() for w in g} | {
        k.rsplit("_", 1)[1] for m in d["menus"].values() for g in m["layers"].values() for v in g for k in v}
    late = sorted(w for w in seen if w > T.LAST_OPEN)
    if late:
        raise VaultError(f"The drawing versions file holds winters that must stay out: {', '.join(late)}.")
    return d


# ------------------------------------------------------------------------------------------------------- the menus

def skill(winters: list[tuple[str, list, list]]) -> float | None:
    """``fair.layer_skill`` for model layers that carry a trust (0-1): a layer earns credit times its trust, on its day and on random days."""
    got = luck = 0.0
    seen = 0
    for season, obs, mod in winters:
        seen += len(obs)
        if not obs or not mod:
            continue
        first, last = (dt.date(int(season[:4]) + i, *WINDOW[i]).toordinal() for i in (0, 1))
        day = np.r_[np.arange(first, last + 1), [d.toordinal() for d, _ in obs]]
        gap = np.abs(day[:, None] - np.array([b.toordinal() for b, _, _ in mod]))
        near = np.where(gap <= MAX_DAYS, 0.5 ** (gap / HALF_DAYS), 0.0) * np.array([t for _, _, t in mod])
        n = last + 1 - first
        for fam in {f for _, f in obs}:
            c = (near * np.array([1.0 if fam is None or k == fam else 0.5 for _, k, _ in mod])).max(axis=1)
            mine = [n + i for i, (_, f) in enumerate(obs) if f == fam]
            got += float(c[mine].sum())
            luck += len(mine) * float(c[:n].mean())
    return max(0.0, (got - luck) / (seen - luck)) if seen else None


def version_layers(entry: dict) -> Layers:
    out = {}
    for k, rows in entry.items():
        plot, season = k.rsplit("_", 1)
        out[(plot, season)] = [(dt.date.fromisoformat(b), g, float(t)) for b, g, t in rows]
    return out


def choose(menu: dict, group: str, obs: T.Observed | None) -> int:
    """The number of the best version for one start; a tie goes to today's version. ``obs`` None: on the pits alone."""
    pits = menu["pits"][group]  # winter -> [number of pits, sum of scores per version]; only winters the start may see
    total = np.sum([v[1] for v in pits.values()], axis=0) / sum(v[0] for v in pits.values())
    if obs is not None:
        rec = []
        for entry in menu["layers"][group]:
            mod = version_layers(entry)
            rec.append(skill([(k[1], obs.layers[k], mod[k]) for k in mod if obs.layers.get(k)]) or 0.0)
        total = total + T.WEIGHT * 100.0 * np.array(rec)
    today = menu["today"]
    return today if total[today] >= total.max() - 1e-9 else int(total.argmax())


# ------------------------------------------------------------------------------------------------------ in the vault

def check(pack: Path, files: Path, opts: dict) -> None:
    load(files / FILE)


def run(ctx) -> None:
    from snowagent.infoex.queue import hidden_start

    d = load(ctx.files / FILE)
    obs = T.observed(ctx.data, ctx.settings, join=True)
    keys = sorted({k for m in d["menus"].values() for g in m["layers"].values() for v in g for k in version_layers(v)})
    weak = [(k[1], x) for k in keys for x in obs.layers.get(k, [])]
    if len(weak) < MIN_LAYERS or len({w for w, _ in weak}) < MIN_WINTERS:
        raise VaultError("Too few dated weak layers could be matched to the plots to choose anything.")
    seed = hidden_start(ctx.vault.root / "training")
    for i, (g, hidden) in enumerate(sorted(d["groups"].items())):
        want = [k for k in keys if k[1] not in hidden]
        right = T.Observed({k: obs.layers[k] for k in want if k in obs.layers}, {})
        both = {"version": right, "control": sides.wrong_winter(right, want, seed + i)}
        for idea, menu in sorted(d["menus"].items()):
            ctx.settings_out[f"pick-{idea}-{g}"] = {k: choose(menu, g, o) for k, o in both.items()}
        ctx.say(f"  start {i + 1} of {len(d['groups'])} done")
