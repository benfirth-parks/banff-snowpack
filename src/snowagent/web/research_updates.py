"""Latest updates on the research notes page (ADR-340): ``web/research-data/updates.json``, one entry a day.

Each morning the daily update writes that day's entry (docs/operations.md step 4c): what changed in the main model
and on the site, which tests ran and how they came out (the ideas that failed included), the main model and its
settings, and the day's scores. The daily run writes the items in an academic register (precise, quantitative, with
published sources cited author-year in the text and listed in full in the day's references) from main's changelog and
the day's lab reports; this module checks them, adds the main model's name, its ids and the settings that changed since the last
entry, and keeps the file newest first. The page (web/research.js) only displays the file.

The file is written by the daily run alone. Re-running a day replaces that day's entry; earlier days are never
rewritten. Items carry no internal identifiers: no decision numbers, run ids, gene keys or file names
(``UpdateItem``).

``web/research-data/model_changes.json`` (ADR-530) holds the scores measured before and after each change of the site's
main model, on our score and on the published measure. The change that swaps the main model adds its entry, with
numbers from that change's own report; nothing is calculated here.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from datetime import date as Date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

VERSION = "research-updates-1"
DECISION = "ADR-340"
UPDATES = Path("web/research-data/updates.json")
CHANGES = Path("web/research-data/model_changes.json")
CHANGES_DECISION = "ADR-530"
MAIN = Path("config/site_main_model.json")
PREVIOUS = Path("config/site_main_model_previous.json")
LABELS = Path("docs/lab/genome_labels.json")
LABEL = "EXPERIMENTAL research. Decision support only: not an avalanche forecast."

Kind = Literal["model", "settings", "site", "score", "check", "data", "test"]
Verdict = Literal["kept", "no gain", "worse", "info", "running"]
# decision numbers, run or genome ids, gene keys and file names are internal identifiers, not for readers
JARGON = re.compile(r"ADR-?\d|\b[0-9a-f]{7,}\b|[a-z]_[a-z]|\.(json|py|md|csv)\b", re.I)


class UpdateItem(BaseModel):
    """One line of a day's entry: a change, test or finding, stated without internal identifiers."""

    model_config = ConfigDict(extra="forbid")

    kind: Kind
    text: str = Field(min_length=10, max_length=600)
    verdict: Verdict | None = None  # for tests: kept, no gain, worse, info (a finding) or running
    important: bool = False  # shown before the fold
    source: str | None = Field(default=None, max_length=120)  # the lab report folder it came from (not shown)

    @field_validator("text")
    @classmethod
    def _plain(cls, v: str) -> str:
        v = " ".join(v.split())
        m = JARGON.search(v)
        if m:
            raise ValueError(f"internal identifier in a research page item: {m.group(0)!r} in {v[:60]!r}")
        return v


class SettingChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    label: str
    before: str | float | int | None
    after: str | float | int | None


class MainModelNote(BaseModel):
    """The site's main model on the day: name, ids, and the settings changed since the last entry."""

    model_config = ConfigDict(extra="forbid")

    name: str
    genome_id: str = Field(pattern=r"^[0-9a-f]{10}$")  # the lab genome id the site's data files carry
    settings_fingerprint: str = Field(pattern=r"^[0-9a-f]{10}$")  # the genes hash shown under "The model's settings"
    chosen_utc: str
    changed: bool  # a different genome from the previous entry's
    previous_id: str | None = None
    settings_changed: list[SettingChange] = Field(default_factory=list)


class UpdateDay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: Date
    written_utc: str
    main_model: MainModelNote
    items: list[UpdateItem] = Field(min_length=1, max_length=80)
    references: list[str] = Field(default_factory=list, max_length=30)  # full references for the works cited

    @field_validator("references")
    @classmethod
    def _refs(cls, v: list[str]) -> list[str]:
        v = [" ".join(r.split()) for r in v]
        if any(not 20 <= len(r) <= 400 for r in v):
            raise ValueError("a reference must be 20 to 400 characters")
        return v


class UpdatesFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal["research-updates-1"] = VERSION
    decision: str = DECISION
    label: str = LABEL
    days: list[UpdateDay] = Field(default_factory=list)

    @field_validator("days")
    @classmethod
    def _newest_first(cls, v: list[UpdateDay]) -> list[UpdateDay]:
        dates = [d.date for d in v]
        if dates != sorted(set(dates), reverse=True):
            raise ValueError("days must be newest first, one entry per date")
        return v


Plot = Literal["Banff", "Parker Ridge"]
Run = Literal["pit", "weather"]
ROUNDING = 0.016  # two scores and their difference, each rounded to two decimals


class ScorePair(BaseModel):
    """One score before and after a change, out of 100, on the same forecasts."""

    model_config = ConfigDict(extra="forbid")

    plot: Plot
    run: Run  # started from the last pit, or from weather alone
    winters: Literal["past", "check", "all"]  # up to 2022-23, the three check winters 2023-26, or both together
    measure: Literal["ours", "published"]  # the project composite, or the similarity of Herla et al. (2021)
    n: int = Field(gt=0)  # forecasts scored
    before: float | None = Field(default=None, ge=0, le=100)  # None when the report gives only the difference
    after: float | None = Field(default=None, ge=0, le=100)
    change: float

    @model_validator(mode="after")
    def _agrees(self) -> ScorePair:
        if (self.before is None) != (self.after is None):
            raise ValueError("give both scores or neither")
        if self.before is not None and abs(self.after - self.before - self.change) > ROUNDING:
            raise ValueError(f"change {self.change} does not match {self.before} to {self.after}")
        return self


class UnchangedRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plot: Plot
    run: Run


class ModelChange(BaseModel):
    """One change of the site's main model, with the scores measured for it at the time."""

    model_config = ConfigDict(extra="forbid")

    date: Date
    title: str = Field(min_length=10, max_length=90)
    text: str = Field(min_length=10, max_length=300)
    genome_id: str = Field(pattern=r"^[0-9a-f]{10}$")  # the main model after the change
    before_label: str = "Previous version"
    scores: list[ScorePair] = Field(min_length=1)
    unchanged: list[UnchangedRun] = Field(default_factory=list)  # runs the change cannot affect
    note: str | None = Field(default=None, max_length=200)
    source: str = Field(max_length=120)  # the lab report folder the numbers came from (not shown)

    @field_validator("title", "text", "note")
    @classmethod
    def _plain(cls, v: str | None) -> str | None:
        return None if v is None else UpdateItem._plain(v)

    @model_validator(mode="after")
    def _one_value_each(self) -> ModelChange:
        cells = [(s.plot, s.run, s.winters, s.measure) for s in self.scores]
        if len(cells) != len(set(cells)):
            raise ValueError("a score is given twice")
        if {(u.plot, u.run) for u in self.unchanged} & {c[:2] for c in cells}:
            raise ValueError("a run is both scored and listed as unchanged")
        return self


class ModelChangesFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal["model-changes-1"]
    decision: str = CHANGES_DECISION
    label: str = LABEL
    changes: list[ModelChange] = Field(min_length=1)

    @field_validator("changes")
    @classmethod
    def _newest_first(cls, v: list[ModelChange]) -> list[ModelChange]:
        dates = [c.date for c in v]
        if dates != sorted(dates, reverse=True):
            raise ValueError("changes must be newest first")
        if len({c.genome_id for c in v}) != len(v):
            raise ValueError("a main model appears twice")
        return v


def load_changes(path: Path = CHANGES) -> ModelChangesFile:
    return ModelChangesFile.model_validate_json(Path(path).read_text())


def settings_fingerprint(genes: dict) -> str:
    """The genes hash of scripts/build_research_genome.py (shown on the page beside the genome picture)."""
    return hashlib.sha256(json.dumps(genes, sort_keys=True).encode()).hexdigest()[:10]


def _genome(path: Path):
    """(the main model config, its genome's short id: the first 10 characters of the lab genome hash)."""
    from snowagent.ops.main_model import load_main

    model = load_main(path)
    if model is None:
        raise FileNotFoundError(f"{path}: no main model configured")
    return model, model.checked_genome().genome_hash[:10]


def main_model_note(day: Date, previous: UpdateDay | None, main: Path = MAIN, prior: Path = PREVIOUS,
                    labels: Path = LABELS) -> MainModelNote:
    """The day's main model against the last entry's (with no earlier entry: changed if it was chosen that day).
    Changed settings are listed when the swapped-out genome is the one kept in ``site_main_model_previous.json``
    (the usual swap, ADR-137); otherwise only the change is noted."""
    model, gid = _genome(main)
    genes = dict(model.genome.get("genes", {}))
    old = _genome(prior) if Path(prior).is_file() else None
    if previous is not None:
        last = previous.main_model.genome_id
    else:  # the first entry
        last = old[1] if old and model.chosen_utc[:10] == day.isoformat() else None
    changed = last is not None and last != gid
    diffs: list[SettingChange] = []
    if changed and old:
        old_model, old_id = old
        if old_id == last:
            names = {g["k"]: g["l"] for g in json.loads(Path(labels).read_text())["genes"]} if Path(labels).is_file() else {}
            was = dict(old_model.genome.get("genes", {}))
            diffs = [SettingChange(key=k, label=names.get(k, k), before=was.get(k), after=genes.get(k))
                     for k in sorted(set(was) | set(genes)) if was.get(k) != genes.get(k)]
    return MainModelNote(name=model.name, genome_id=gid, settings_fingerprint=settings_fingerprint(genes),
                         chosen_utc=model.chosen_utc, changed=changed, previous_id=last if changed else None,
                         settings_changed=diffs)


def load(path: Path = UPDATES) -> UpdatesFile:
    return UpdatesFile.model_validate_json(Path(path).read_text()) if Path(path).is_file() else UpdatesFile()


def add_day(day: Date, items: list[dict], path: Path = UPDATES, now: datetime | None = None, main: Path = MAIN,
            prior: Path = PREVIOUS, labels: Path = LABELS, references: list[str] | None = None) -> UpdatesFile:
    """Write ``day``'s entry (replacing an earlier run's entry for the same day) and return the whole file."""
    data = load(path)
    others = [d for d in data.days if d.date != day]
    before = [d for d in others if d.date < day]
    note = main_model_note(day, before[0] if before else None, main, prior, labels)
    stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry = UpdateDay(date=day, written_utc=stamp, main_model=note, items=[UpdateItem.model_validate(i) for i in items], references=list(references or []))
    data = UpdatesFile(days=sorted([*others, entry], key=lambda d: d.date, reverse=True))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data.model_dump(mode="json"), ensure_ascii=False, indent=1) + "\n")
    return data


def changelog_since(since: Date | None, changelog: Path = Path("docs/changelog.md")) -> list[str]:
    """Changelog headings dated on or after ``since`` (the last entry's day): the merged changes to cover."""
    out = []
    for line in Path(changelog).read_text().splitlines():
        m = re.match(r"^## (\d{4}-\d{2}-\d{2})\b", line)
        if m and (since is None or Date.fromisoformat(m.group(1)) >= since):
            out.append(line[3:].strip())
    return out
