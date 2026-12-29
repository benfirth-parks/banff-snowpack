"""Agent genome (milestone 3, ADR-061): an agent family plus that family's bounded genes, and nothing else.

The owner (2026-10-05): "each agent needs a 'genome'" and "we need to ensure agents just dont memorize these
snowpacks". So a genome is a few dozen numbers or categories from one allow-list, ``config/lab.yaml`` ``genome``:
blocks of genes, each gene with its kind (float, int or choice), range, unit and default, and per family the blocks
it carries. Validation rejects an unknown gene, a missing gene, a value out of range or of the wrong type, and a
genome larger than the size guard (``max_genes``, ``max_bytes``): no profile, layer, date or case data fits.

The genome hash identifies behaviour: family and genes only (canonical JSON, floats rounded to 12 significant
digits), not the label or lineage. Mutation and crossover are in ``snowagent.lab.genome``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field, PrivateAttr, ValidationInfo, field_validator, model_validator

from snowagent.lab.schemas.common import LabModel

GENOME_SCHEMA = "lab-genome-8"  # 3: SNOWPACK physics genes (milestone 5, ADR-070); 4: weak-layer genes (ADR-092);
# 5: depth hoar genes (ADR-096); 6: snowfall source (ADR-100); 7: weak layers in new snow (ADR-103); 8: reanalysis
# precipitation factor (ADR-106)
# Blocks a genome of an earlier schema version does not carry: its records (milestone-3/4 runs, lineage) still
# validate, with their hashes unchanged, and such a genome runs the incumbent's physics. ``upgrade_genome`` (in
# ``snowagent.lab.genome``) gives it the new blocks at their defaults.
LEGACY_BLOCKS: dict[str, tuple[str, ...]] = {
    "lab-genome-2": ("snowpack_physics", "snowpack_weak_layers", "snowpack_depth_hoar", "snowpack_snowfall",
                     "snowpack_new_weak", "snowpack_era5_precip"),
    "lab-genome-3": ("snowpack_weak_layers", "snowpack_depth_hoar", "snowpack_snowfall", "snowpack_new_weak",
                     "snowpack_era5_precip"),
    "lab-genome-4": ("snowpack_depth_hoar", "snowpack_snowfall", "snowpack_new_weak", "snowpack_era5_precip"),
    "lab-genome-5": ("snowpack_snowfall", "snowpack_new_weak", "snowpack_era5_precip"),
    "lab-genome-6": ("snowpack_new_weak", "snowpack_era5_precip"),
    "lab-genome-7": ("snowpack_era5_precip",)}
DEFAULT_LAB_CONFIG = Path(__file__).resolve().parents[4] / "config" / "lab.yaml"
FREE_GENES_ENV = "SNOWAGENT_FREE_GENES"  # ADR-950: comma-separated fixed genes to free, set only by `lab bank-train`
LABEL = re.compile(r"^[A-Za-z0-9_.:+-]{1,64}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
GeneValue = float | int | str


class AgentFamily(StrEnum):
    persistence = "persistence"  # last available pit carried forward, adjusted for depth change
    weather_rule = "weather_rule"  # layers built from the visible weather by bounded rules
    analogue = "analogue"  # nearest past cases of other seasons by weather features
    snowpack = "snowpack"  # the SNOWPACK engine (the incumbent)
    hybrid = "hybrid"  # SNOWPACK structure blended with pit and rule adjustments
    column = "column"  # the lab's own layered snowpack model, no SNOWPACK (ADR-118)
    process = "process"  # the column model with eight switchable named processes (ADR-120)
    process_melt = "process_melt"  # process switches with the melt, refreeze and water settings free (ADR-136)
    process_settle = "process_settle"  # process switches with the settling (compaction) settings free (ADR-169)
    recipe = "recipe"  # weather recipes on the latest pit, no heat physics (ADR-120)
    story = "story"  # the column model with grain forms from each layer's weighted history (ADR-120)
    scorecard = "scorecard"  # the column model steered by weighted fixed site traits, no per-plot gene (ADR-122)


# ADR-118: the families of a default population and of family slots. The column family is opt-in (choose it as the
# initial population), so runs started before it, and their resumes, keep exactly their populations.
STANDARD_FAMILIES: tuple[AgentFamily, ...] = (AgentFamily.persistence, AgentFamily.weather_rule, AgentFamily.analogue,
                                              AgentFamily.snowpack, AgentFamily.hybrid)


class GeneSpec(LabModel):
    """One allow-listed gene: kind, range (or choices), default, unit and meaning."""

    kind: Literal["float", "int", "choice"] = "float"
    min: float | None = None
    max: float | None = None
    choices: list[str] | None = None
    default: GeneValue
    unit: str
    doc: str
    # ADR-128: a fixed gene is a run-level switch, not a setting to evolve: mutation, crossover, the sensitivity
    # screen and the drift measure leave it alone, so a run keeps the value its starting genomes carry. A genome
    # file without it takes the default, and at its default it is left out of the genome hash, so every genome
    # made before the gene existed keeps its id and its cached scores.
    fixed: bool = False
    # ADR-172: a gene that serves only another area's plot (``jasper``: Parker Ridge's snowfall). It is set fixed in
    # the configuration, so a run moves it only when its --genes list names it and it trains on that area
    # (``--train-area``); like a fixed gene it is optional in a genome file and left out of the hash at its default.
    area: str | None = None

    @model_validator(mode="after")
    def _check(self) -> GeneSpec:
        if self.kind == "choice":
            if not self.choices or len(set(self.choices)) != len(self.choices):
                raise ValueError("a choice gene lists distinct choices")
            if self.default not in self.choices:
                raise ValueError(f"default {self.default!r} is not one of {self.choices}")
            return self
        if self.min is None or self.max is None or not self.min < self.max:
            raise ValueError("a numeric gene needs min < max")
        self.validate_value(self.default)
        return self

    def validate_value(self, v: Any) -> GeneValue:
        """The value as the gene's type, or ValueError (wrong type, out of range, not a choice)."""
        if self.kind == "choice":
            if not isinstance(v, str) or v not in (self.choices or []):
                raise ValueError(f"{v!r} is not one of {self.choices}")
            return v
        if isinstance(v, bool) or not isinstance(v, int | float):
            raise ValueError(f"{v!r} is not a number")
        if self.kind == "int":
            if float(v) != int(v):
                raise ValueError(f"{v!r} is not an integer")
            v = int(v)
        else:
            v = float(v)
            if v != v or v in (float("inf"), float("-inf")):
                raise ValueError("not a finite number")
        if not self.min <= v <= self.max:  # type: ignore[operator]
            raise ValueError(f"{v} is outside [{self.min:g}, {self.max:g}]")
        return v


class GenomeSpec(LabModel):
    """The allow-list (``config/lab.yaml`` ``genome``): gene blocks and each family's blocks."""

    max_genes: int = Field(default=64, ge=1, le=256)
    max_bytes: int = Field(default=4096, ge=256, le=65536)
    blocks: dict[str, dict[str, GeneSpec]]
    families: dict[AgentFamily, list[str]]
    # ADR-123: family -> the short list of genes a trimmed training run evolves (the rest keep their starting values)
    trimmed: dict[AgentFamily, list[str]] = Field(default_factory=dict)
    # set on a trimmed run's own copy of the spec (``trimmed_spec``), never in the configuration file
    trim: bool = False

    @model_validator(mode="after")
    def _check(self) -> GenomeSpec:
        seen: dict[str, str] = {}
        for block, genes in self.blocks.items():
            for g in genes:
                if g in seen:
                    raise ValueError(f"gene {g} is in blocks {seen[g]} and {block}: gene names are unique")
                seen[g] = block
        missing = set(AgentFamily) - set(self.families)
        if missing:
            raise ValueError(f"genome.families lacks {sorted(missing)}")
        for fam, blocks in self.families.items():
            unknown = [b for b in blocks if b not in self.blocks]
            if unknown or len(set(blocks)) != len(blocks):
                raise ValueError(f"family {fam}: unknown or repeated blocks {unknown or blocks}")
            if sum(len(self.blocks[b]) for b in blocks) > self.max_genes:
                raise ValueError(f"family {fam} has more than max_genes {self.max_genes} genes")
        for fam, genes in self.trimmed.items():
            unknown = sorted(set(genes) - set(self.family_genes(fam)))
            if unknown or not genes or len(set(genes)) != len(genes):
                raise ValueError(f"genome.trimmed {fam}: empty, repeated or not genes of the family {unknown}")
        return self

    def family_genes(self, family: AgentFamily | str) -> dict[str, tuple[str, GeneSpec]]:
        """Gene -> (block, spec) of a family, in block order."""
        return {g: (b, s) for b in self.families[AgentFamily(family)] for g, s in self.blocks[b].items()}

    def free_genes(self, family: AgentFamily | str) -> frozenset[str] | None:
        """The genes mutation may change: every gene (None), or on a trimmed run's spec the family's short list."""
        if not self.trim:
            return None
        genes = self.trimmed.get(AgentFamily(family))
        return frozenset(genes) if genes else None

    def trimmed_spec(self, lists: dict | None) -> GenomeSpec:
        """This allow-list for a trimmed run (ADR-123): ``lists`` (family -> genes, as the run's plan holds them)
        are the only genes mutation changes. None or empty: this spec unchanged."""
        if not lists:
            return self
        raw = self.model_dump() | {"trimmed": dict(lists), "trim": True}
        named = {g for genes in lists.values() for g in genes}
        for genes in raw["blocks"].values():  # ADR-172: an area gene the run names is free on its copy of the spec
            for g, gs in genes.items():
                if gs.get("area") and g in named:
                    gs["fixed"] = False
        return self.model_validate(raw)

    def with_free_genes(self, names: list[str]) -> GenomeSpec:
        """This allow-list with the named fixed genes free (ADR-950: the model bank's recipe evolves some the lab
        keeps fixed). A freed gene also counts in genome hashes, exactly as if the file did not say ``fixed``."""
        if not names:
            return self
        raw, left = self.model_dump(), set(names)
        for genes in raw["blocks"].values():
            for g in left & set(genes):
                genes[g]["fixed"] = False
        if unknown := left - {g for genes in raw["blocks"].values() for g in genes}:
            raise ValueError(f"cannot free unknown genes {sorted(unknown)}")
        return self.model_validate(raw)

    def spec_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()

    def for_version(self, schema_version: str) -> GenomeSpec:
        """The allow-list as a genome of ``schema_version`` saw it (without the blocks added later)."""
        drop = LEGACY_BLOCKS.get(schema_version, ())
        if not drop:
            return self
        return self.model_copy(update={"families": {f: [b for b in bl if b not in drop]
                                                    for f, bl in self.families.items()}})


@lru_cache(maxsize=8)
def _spec_from(path: str, _mtime_ns: int, freed: str = "") -> GenomeSpec:
    raw = yaml.safe_load(Path(path).read_text()) or {}
    if "genome" not in raw:
        raise ValueError(f"{path} has no genome section")
    return GenomeSpec(**raw["genome"]).with_free_genes(_names(freed))


def _names(text: str) -> list[str]:
    return [n.strip() for n in text.split(",") if n.strip()]


def freed_genes() -> list[str]:
    """ADR-950: the fixed genes this process and its workers treat as free (``FREE_GENES_ENV``); normally none."""
    return _names(os.environ.get(FREE_GENES_ENV, ""))


def default_spec(path: Path = DEFAULT_LAB_CONFIG) -> GenomeSpec:
    """The repository's allow-list (``config/lab.yaml``); runs pass the loaded config's spec explicitly."""
    return _spec_from(str(path), Path(path).stat().st_mtime_ns, ",".join(freed_genes()))


def _canonical(v: GeneValue) -> GeneValue:
    return float(f"{v:.12g}") if isinstance(v, float) else v


class AgentGenome(LabModel):
    """A family and its genes. Validated against the spec passed as ``context={"spec": spec}`` (default: the
    repository's ``config/lab.yaml``)."""

    schema_version: Literal["lab-genome-2", "lab-genome-3", "lab-genome-4", "lab-genome-5",
                            "lab-genome-6", "lab-genome-7", "lab-genome-8"] = GENOME_SCHEMA
    family: AgentFamily
    genes: dict[str, GeneValue]
    label: str | None = None  # display name (letters, digits, _.:+-), never part of the hash
    origin: Literal["default", "file", "mutation", "crossover"] = "default"
    parents: list[str] = Field(default_factory=list, max_length=2)  # genome hashes (lineage)
    _hash_omit: frozenset[str] = PrivateAttr(default=frozenset())  # ADR-128: fixed genes at their default

    @field_validator("genes", mode="before")
    @classmethod
    def _scalars(cls, v: Any) -> Any:
        if isinstance(v, dict):
            bad = [k for k, x in v.items() if isinstance(x, bool) or not isinstance(x, int | float | str)]
            if bad:
                raise ValueError(f"genes {bad} are not scalar numbers or choices (a genome holds no data)")
        return v

    @model_validator(mode="after")
    def _check(self, info: ValidationInfo) -> AgentGenome:
        spec = ((info.context or {}).get("spec") or default_spec()).for_version(self.schema_version)
        allowed = spec.family_genes(self.family)
        unknown = sorted(set(self.genes) - set(allowed))
        missing = sorted(g for g in set(allowed) - set(self.genes)
                         if not (allowed[g][1].fixed or allowed[g][1].area))
        if unknown:
            raise ValueError(f"{self.family} genome: unknown genes {unknown} (not in the allow-list)")
        if missing:
            raise ValueError(f"{self.family} genome: missing genes {missing}")
        clean = {}
        for g, (_block, s) in allowed.items():
            try:
                clean[g] = s.validate_value(self.genes[g] if g in self.genes else s.default)
            except ValueError as exc:
                raise ValueError(f"{self.family} genome: gene {g}: {exc}") from None
        object.__setattr__(self, "genes", clean)  # typed (int genes as int), in allow-list order
        # ADR-128: fixed genes at their default stay out of the hash (genomes made before them keep their ids)
        # ADR-172: so are area genes at their default, also on a run's spec where they are free
        self._hash_omit = frozenset(g for g, (_b, s) in allowed.items()
                                    if (s.fixed or s.area) and clean[g] == s.default)
        if self.family == AgentFamily.hybrid and not any(
                clean[w] > 0 for w in ("snowpack_weight", "persistence_weight", "rule_weight")):
            raise ValueError("hybrid genome: at least one blend weight must be above 0")
        if self.label is not None and not LABEL.match(self.label):
            raise ValueError("label: 1-64 letters, digits or _.:+-")
        if any(not SHA256.match(p) for p in self.parents):
            raise ValueError("parents are genome hashes (sha256 hex)")
        if len(self.genes) > spec.max_genes:
            raise ValueError(f"genome has {len(self.genes)} genes, more than max_genes {spec.max_genes}")
        size = len(self.model_dump_json().encode())
        if size > spec.max_bytes:
            raise ValueError(f"genome is {size} bytes, more than max_bytes {spec.max_bytes} (a genome holds no data)")
        return self

    @property
    def genome_hash(self) -> str:
        """sha256 of the family and genes (canonical JSON); label and lineage excluded."""
        omit = self._hash_omit
        ident = {"schema_version": self.schema_version, "family": self.family.value,
                 "genes": {k: _canonical(v) for k, v in sorted(self.genes.items()) if k not in omit}}
        return hashlib.sha256(json.dumps(ident, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    @property
    def agent_id(self) -> str:
        """``<family>-<first 10 hex of the genome hash>``: the id scores and leaderboards use."""
        return f"{self.family.value}-{self.genome_hash[:10]}"

    @property
    def display_name(self) -> str:
        return self.label or self.agent_id

    def gene(self, name: str) -> GeneValue:
        return self.genes[name]
