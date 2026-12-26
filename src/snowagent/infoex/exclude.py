"""Leave out fatality-related records (ADR-780): the owner lists dates in the vault, the tools drop them.

The tools cannot recognise such a record themselves (comments are never read), so the list is his. When it is unclear
whether a record falls under an entry, the record is left out.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json

import pandas as pd

from snowagent.infoex.download import location_names
from snowagent.infoex.guard import VaultError
from snowagent.infoex.match import plots_for
from snowagent.infoex.settings import FatalityExclusion, Settings


def _key(v) -> str:
    return " ".join(str(v).split()).casefold()


def _blank(v) -> bool:
    return v is None or bool(pd.isna(v)) or not str(v).strip()


def require_list(st: Settings) -> list[FatalityExclusion]:
    """The list, or a refusal when the owner has not filled it in yet (an empty list is an answer)."""
    if st.fatality_exclusions is None:
        raise VaultError("Fill in `fatality_exclusions:` in the vault's settings.yaml first: list the dates to leave out, "
                         "or write [] if there are none. See docs/infoex-local.md.")
    return st.fatality_exclusions


def list_hash(st: Settings) -> str:
    """Changes whenever the list changes, so old results can be told apart. Kept inside the vault only."""
    rows = [e.model_dump(mode="json") for e in st.fatality_exclusions or []]
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def _named_plots(place: str, st: Settings) -> set[str] | None:
    """Plots a listed place stands for; None when it is only an InfoEx location name with no plot."""
    if _key(place) in {_key(p) for p in st.plots}:
        return {p for p in st.plots if _key(p) == _key(place)}
    for name, v in st.locations.items():
        if _key(name) == _key(place):
            return set(st.plots) if v == "all" else {v} if isinstance(v, str) else set(v)
    return None


def _hit(row: dict, e: FatalityExclusion, plots: set[str] | None, st: Settings) -> bool:
    days = [row["date_local"], row.get("date_occurred")]  # reported on, and happened on where given
    if not any(e.first <= d <= e.last for d in days if not _blank(d)):
        return False
    if e.place is None or _blank(row.get("location")) or _key(e.place) in {_key(n) for n in location_names(row["location"])}:
        return True
    at = set(plots_for(row, st))
    return not at or plots is None or bool(at & plots)  # a place that cannot be told apart counts as a match


def apply(data: dict[str, pd.DataFrame], st: Settings) -> tuple[dict[str, pd.DataFrame], list[int], int]:
    """(records kept, records left out per entry, undated records left out). A record under two entries counts in both.

    With a list, a record without a readable date is left out too: it cannot be checked against the list."""
    entries = require_list(st)
    seen = {_key(v) for df in data.values() if "location" in df for cell in df["location"].dropna().unique()
            for v in location_names(cell)}
    plots = []
    for i, e in enumerate(entries, 1):
        plots.append(None if e.place is None else _named_plots(e.place, st))
        if e.place is not None and plots[-1] is None and _key(e.place) not in seen:
            raise VaultError(f"fatality_exclusions entry {i}: its place is not a plot name, a name under `locations:` or a "
                             "location in your files. Correct it, or remove the place to leave out the whole day.")
    if not entries:
        return data, [], 0
    counts, undated, out = [0] * len(entries), 0, {}
    for kind, df in data.items():
        keep = []
        for row in df.to_dict("records"):
            if _blank(row.get("date_local")):
                undated += 1
                keep.append(False)
                continue
            hits = [_hit(row, e, p, st) for e, p in zip(entries, plots, strict=True)]
            counts = [c + h for c, h in zip(counts, hits, strict=True)]
            keep.append(not any(hits))
        out[kind] = df[pd.Series(keep, index=df.index, dtype=bool)].reset_index(drop=True)
    return out, counts, undated


def day_left_out(plot: str, day: dt.date, lead_days: int, st: Settings) -> bool:
    """Whether a model day's avalanche window (day .. day + lead) touches a listed day at this plot. Such a day is
    unknown, not avalanche-free, so it must leave the comparison."""
    end = day + dt.timedelta(days=lead_days)
    for e in st.fatality_exclusions or []:
        if e.first <= end and day <= e.last:
            plots = None if e.place is None else _named_plots(e.place, st)
            if plots is None or plot in plots:
                return True
    return False
