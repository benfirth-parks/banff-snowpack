"""The vault's own settings file (``settings.yaml``, kept inside the vault, never in the repository)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from snowagent.infoex.guard import VaultError

# Study plots (from config/plot_forcing.yaml and config/new_sites.yaml): lat, lon, elevation m.
PLOTS = {
    "bow_summit": (51.70946, -116.47950, 2040),
    "goats_eye": (51.08953, -115.75462, 2280),
    "simpson": (50.98516, -115.98430, 2115),
    "parker_ridge": (52.19587, -117.10408, 2010),
}
BANFF_PLOTS = ["bow_summit", "goats_eye", "simpson"]


class Matching(BaseModel):
    radius_km: float = 15.0          # a record with coordinates belongs to the nearest plot within this distance
    elev_tol_m: float = 400.0        # ... and within this height of the plot (when the record has a height)
    burial_tol_days: int = 3         # weak layer burial dates this close count as the same layer
    depth_tol_cm: float = 10.0       # a test failure this close to a model weak layer counts as a hit
    lead_days: int = 1               # avalanche days: the signal on day d is matched to avalanches on d .. d+lead
    min_size: float = 2.0            # avalanches this size or bigger count as events
    deep_min_size: float = 2.5
    deep_min_cm: float = 100.0       # deep persistent: slab at least this thick, or so labelled


class FatalityExclusion(BaseModel):
    """Days to leave out because records on them relate to a fatality (ADR-780)."""

    model_config = ConfigDict(extra="forbid")
    first: dt.date
    last: dt.date
    place: str | None = Field(None, min_length=1)  # plot or InfoEx location name; none = the whole day everywhere

    @model_validator(mode="before")
    @classmethod
    def _one_date(cls, v):
        """``date: X`` is short for ``first: X, last: X``."""
        if isinstance(v, dict) and "date" in v and not {"first", "last"} & set(v):
            v = {**v, "first": v["date"], "last": v["date"]}
            del v["date"]
        return v

    @model_validator(mode="after")
    def _in_order(self):
        if self.last < self.first:
            raise ValueError("last is before first")
        return self


class Settings(BaseModel):
    fatality_exclusions: list[FatalityExclusion] | None = None  # None = not filled in yet: nothing is scored
    allow_summary_export: bool = False   # owner's open decision: off until he chooses otherwise
    min_cell: int = Field(10, ge=5)      # aggregate cells built from fewer records are suppressed in an export
    first_season: str = "2012-2013"
    last_season: str = "2025-2026"       # 2026-27 is the blind test winter: not scored until it is over
    include_current_season: bool = False
    profile_heights: str = "from_ground"  # InfoEx profile layer heights: from_ground (OGRS) or from_surface
    plots: list[str] = Field(default_factory=lambda: list(BANFF_PLOTS))
    region_wide_plots: list[str] = Field(default_factory=lambda: list(BANFF_PLOTS))  # where unmapped PWL/hazard rows apply
    locations: dict[str, str | list[str]] = Field(default_factory=dict)  # InfoEx location name -> plot(s) or "all"
    matching: Matching = Field(default_factory=Matching)
    columns: dict[str, dict[str, list[str]]] = Field(default_factory=dict)  # extra headings per record type
    model_dir: str | None = None         # folder of model files (weak_layers/, deep_slab/, signals/)

    def seasons_ok(self, season: str) -> bool:
        last = "9999-9999" if self.include_current_season else self.last_season
        return self.first_season <= season <= last


TEMPLATE = """# InfoEx vault settings (ADR-280). This file stays in the vault. Nothing here is ever sent anywhere.
#
# Your open decision: may aggregate summary scores ever be shared with the AI assistant? Off by default.
# Turning it on only lets `snowagent-infoex export-summary` write a suppressed aggregate summary INSIDE the vault;
# you would still have to copy it out yourself.
allow_summary_export: false
min_cell: 10

# Fatality-related records are always left out (ADR-780). The tools cannot recognise them, so list the dates here, or
# write [] if there are none; nothing is scored until you do. Everything on a listed date is left out, in every table.
# Include the days of any site investigation. Add a place (a plot name or an InfoEx location name) to leave out only
# that place; records whose place is unclear are left out too. Example:
# fatality_exclusions:
#   - date: 2001-01-01
#   - {first: 2001-02-01, last: 2001-02-04, place: "Example Location Name"}
fatality_exclusions:

# Winters to score. 2026-27 is the blind test winter: it stays out until the season is over.
first_season: 2012-2013
last_season: 2025-2026
include_current_season: false

# InfoEx profile layer heights are measured from the ground (OGRS). Change to from_surface if your export differs.
profile_heights: from_ground

plots: [bow_summit, goats_eye, simpson]
# Weak layer tracking and hazard assessments are usually for a whole operation, not one place: rows whose
# location is not listed below are checked against these plots.
region_wide_plots: [bow_summit, goats_eye, simpson]

# InfoEx location names -> plot (bow_summit, goats_eye, simpson, parker_ridge), a list of plots, or "all".
# Records with coordinates also match the nearest plot within matching.radius_km.
locations: {}
#  "Example Location Name": bow_summit

matching:
  radius_km: 15
  elev_tol_m: 400
  burial_tol_days: 3
  depth_tol_cm: 10
  lead_days: 1
  min_size: 2
  deep_min_size: 2.5
  deep_min_cm: 100

# Extra column headings, if `snowagent-infoex check` reports a heading it does not know. Example:
# columns:
#   avalanche:
#     slab_cm: ["My Slab Depth Heading"]
columns: {}

# Folder of model files (weak_layers/, deep_slab/, optional signals/). Empty = the repository's web/research-data.
model_dir:
"""


LOCATIONS_FILE = "locations.yaml"
LOCATIONS_HELP = """# InfoEx location names found in your files, most used first. This file stays in the vault.
# After the colon, write the plot a place stands for: bow_summit, goats_eye, simpson, parker_ridge or all.
# Leave the rest blank. Avalanches, tests and weather at a blank place are not scored.
"""


def load_locations(vault: Path) -> dict[str, str]:
    """The owner's place list (``snowagent-infoex locations`` writes it): name -> plot, blanks left out."""
    f = vault / LOCATIONS_FILE
    if not f.is_file():
        return {}
    try:
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        items = [(str(k), str(v).strip()) for k, v in data.items() if v is not None and str(v).strip()]
    except Exception as e:
        raise VaultError(f"{LOCATIONS_FILE} could not be read ({type(e).__name__}).") from None
    wrong = sorted({v for _, v in items} - {*PLOTS, "all"})
    if wrong:
        raise VaultError(f"{LOCATIONS_FILE}: {len(wrong)} plot name(s) not known. Use {', '.join(PLOTS)} or all.")
    return dict(items)


def write_locations(vault: Path, names: list[tuple[str, int]]) -> None:
    """List place names with how often each is used, keeping the plots already filled in."""
    have = load_locations(vault)
    rows = names + [(n, 0) for n in have if n not in dict(names)]
    body = "".join(f"{json.dumps(n, ensure_ascii=False)}: {have.get(n, '')}  # {c}\n" for n, c in rows)
    (vault / LOCATIONS_FILE).write_text(LOCATIONS_HELP + body, encoding="utf-8")


def load(path: Path) -> Settings:
    if not path.is_file():
        return Settings()
    try:
        data = yaml.safe_load(path.read_text()) or {}
        st = Settings.model_validate(data)
    except Exception as e:
        raise VaultError(f"{path.name} has a setting that could not be read ({type(e).__name__}).") from None
    st.locations = {**load_locations(path.parent), **st.locations}
    return st
