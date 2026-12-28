"""The spring check of the frozen model against the records of the blind test winter, 2026-27 (ADR-893).

Its rules were fixed on 25 December 2026, before anyone looked at that winter's records: one question, one number, one look.

Do the frozen model's weak layers fit this winter's records better than they fit other winters' records put on the same dates? The number is the
fairer layer score (``fair.layer_skill``) over the plots. The model passes only if it beats every one of the open winters, which luck does about
one time in eleven. On invented records a good model passed only 18 to 32% of the time, so either answer is weak. The check does not compare models, because one winter can't tell two versions apart. The owner runs it after the season and
reads the answer in the vault; nothing about it is shown without ``--show``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

import pandas as pd

from snowagent.infoex import train as T
from snowagent.infoex.fair import layer_skill
from snowagent.infoex.guard import VaultError
from snowagent.infoex.pieces import _moved
from snowagent.infoex.settings import Settings

WINTER = "2026-2027"
FIRST_DAY = dt.date(2027, 7, 1)  # the winter's own scores against pits are final after 30 June 2027
MIN_LAYERS = 5   # recorded weak layers in the test winter; fewer cannot answer the question
MIN_OTHERS = 9   # other winters with records: beating fewer than this many by luck is too easy
FORMAT = 1


def may_open(fake: bool, today: dt.date | None = None) -> None:
    if not fake and (today or dt.date.today()) < FIRST_DAY:
        raise VaultError(f"This check opens on {FIRST_DAY}, after the season. The 2026-27 records stay unread until then.")


def existing(root: Path) -> Path | None:
    f = root / "spring" / "answer.md"
    return f if f.is_file() else None


def load_model(f: Path) -> tuple[dict[str, list[tuple[dt.date, str]]], str]:
    """(plot -> the model's buried weak layers of the test winter, the file's fingerprint)."""
    if not f.is_file():
        raise VaultError(f"No model file at {f}.")
    d = json.loads(f.read_text())
    if d.get("format") != FORMAT or d.get("season") != WINTER:
        raise VaultError(f"This model file is not for the {WINTER} check.")
    return ({p: [(dt.date.fromisoformat(b), k) for b, k in rows] for p, rows in d["layers"].items()},
            hashlib.sha256(f.read_bytes()).hexdigest()[:12])


def compare(obs: T.Observed, model: dict[str, list]) -> tuple[float, dict[str, float], int]:
    """(score on the winter's own records, score on each other winter's records moved to it, distinct layers recorded)."""
    def score(season: str) -> float | None:
        years = int(WINTER[:4]) - int(season[:4])
        return layer_skill([(WINTER, [(_moved(b, years), k) for b, k in obs.layers.get((p, season), [])], mod)
                            for p, mod in model.items() if obs.layers.get((p, season))])

    n = len({x for p in model for x in obs.layers.get((p, WINTER), [])})
    if n < MIN_LAYERS:
        raise VaultError("Too few dated weak layers are recorded for this winter to answer the question. The check ends here.")
    others = {s: v for s in sorted({s for _, s in obs.layers} - {WINTER}) if (v := score(s)) is not None}
    if len(others) < MIN_OTHERS:
        raise VaultError("Too few other winters have dated weak layers to compare with. The check ends here.")
    return score(WINTER), others, n


def answer(root: Path, data: dict[str, pd.DataFrame], st: Settings, model_file: Path) -> Path:
    model, name = load_model(model_file)
    # the blind winter and the open ones; the locked winters 2023-26 are not read
    st = st.model_copy(update={"last_season": WINTER, "plots": [p for p in st.plots if p in model],
                               "region_wide_plots": [p for p in st.region_wide_plots if p in model]})
    own, others, n = compare(T.observed(data, st, join=True, ok=lambda s: s <= T.LAST_OPEN or s == WINTER), model)
    better = sum(v >= own for v in others.values())
    passed = own > 0 and better == 0
    out = root / "spring" / "answer.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join([
        f"# Does the frozen model fit the {WINTER} records?", "",
        "**" + ("Yes: it fits them better than any other winter's records." if passed else
                "Not shown: other winters' records fit it as well or better.") + "**", "",
        f"- Score on this winter's records: {100 * own:.0f} of 100 (0 = no better than random dates), from {n} recorded weak layers.",
        f"- Other winters that fit as well or better: {better} of {len(others)} (needed: none). Their average score: "
        f"{100 * sum(others.values()) / len(others):.0f}.",
        "- By luck alone a model passes about one time in eleven. On invented records a good model passed only 2 to 3 times in ten, so "
        "'not shown' is not a fail, and 'yes' is weak evidence.",
        "- This says nothing about which model is better, and changes nothing by itself. The pits decide.",
        f"- Model file {name}. Read once, on {dt.date.today()}. For you alone: nothing asks you to share it.", ""]))
    return out
