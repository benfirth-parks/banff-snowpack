"""Workspaces, scoring and the archive of rule versions for the designer loop (ADR-174).

A *version* is a full copy of the two editable files (the process agent and the column model it extends) plus a
note of the idea behind it. Each version lives in ``<work>/versions/<id>/src`` (a copy of the package source with
the edited files dropped in), is scored there in a subprocess on the training winters only, and is recorded in
``<work>/archive.jsonl``.

Selection guard against fitting the training winters by luck: the training winters are split into *fit* winters,
whose numbers the designer sees, and *check* winters, which only the accept rule reads. A version is kept when it
beats its parent on the fit winters by at least ``min_gain`` points, wins in at least ``min_share`` of the fit
winters, and does not lose more than ``check_tol`` points on the check winters.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[4]
SRC = REPO / "src"
EDITABLE = ("snowagent/lab/agents/process.py", "snowagent/lab/agents/column.py")
COMPONENTS = ("snow_depth", "layer_structure", "critical_layers", "uncertainty")
PARKER_ROOT = REPO / "data/lab_jasper"  # Parker Ridge (ADR-117), open winters only
PARKER_CONFIG = REPO / "config/lab_jasper.yaml"
CHECK_EVERY = 4  # every 4th training winter (by name) is a check winter


@dataclass
class Version:
    vid: str
    parent: str | None
    idea: str
    status: str = "new"  # new, scored, kept, rejected, failed
    created: float = field(default_factory=time.time)
    seconds: float | None = None
    fit: float | None = None
    check: float | None = None
    vs_parent: dict | None = None
    error: str | None = None
    proposer: str = "hand"
    cost_usd: float = 0.0  # paid-API cost (ADR-174); 0 for subscription calls
    reason: str | None = None  # why it was kept or rejected


def check_winters(seasons: list[str]) -> set[str]:
    s = sorted(set(seasons))
    return {w for i, w in enumerate(s) if i % CHECK_EVERY == CHECK_EVERY - 1}


class Workspace:
    def __init__(
        self,
        work: Path,
        genome: Path,
        workers: int = 4,
        data_root: Path | None = None,
        config: Path | None = None,
        parker: bool = True,
        parker_root: Path | None = None,
    ) -> None:
        self.work = Path(work)
        self.genome = Path(genome)
        self.workers = workers
        self.data_root = Path(data_root or REPO / "data/lab").resolve()
        self.config = Path(config or REPO / "config/lab.yaml").resolve()
        self.parker_root = Path(parker_root or PARKER_ROOT).resolve()
        self.parker = parker and self.parker_root.is_dir()
        (self.work / "versions").mkdir(parents=True, exist_ok=True)

    # -- archive -------------------------------------------------------------------------------------------------
    @property
    def archive_path(self) -> Path:
        return self.work / "archive.jsonl"

    def versions(self) -> dict[str, Version]:
        out: dict[str, Version] = {}
        if self.archive_path.is_file():
            for line in self.archive_path.read_text().splitlines():
                if line.strip():
                    d = json.loads(line)
                    out[d["vid"]] = Version(**d)  # later lines replace earlier ones
        return out

    def record(self, v: Version) -> None:
        with self.archive_path.open("a") as f:
            f.write(json.dumps(asdict(v)) + "\n")

    def vdir(self, vid: str) -> Path:
        return self.work / "versions" / vid

    def files(self, vid: str) -> dict[str, str]:
        return {rel: (self.vdir(vid) / "src" / rel).read_text() for rel in EDITABLE}

    def scores(self, vid: str) -> pd.DataFrame:
        return pd.read_parquet(self.vdir(vid) / "scores.parquet")

    # -- versions ------------------------------------------------------------------------------------------------
    def create(
        self,
        vid: str,
        parent: str | None,
        idea: str,
        files: dict[str, str] | None = None,
        proposer: str = "hand",
        cost_usd: float = 0.0,
    ) -> Version:
        """A new version: the parent's source (or the checkout's for the first) with ``files`` dropped in."""
        d = self.vdir(vid)
        if d.exists():
            raise ValueError(f"version {vid} exists")
        base = self.vdir(parent) / "src" if parent else SRC
        shutil.copytree(
            base, d / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info")
        )
        # config/ is copied (from the parent, else the checkout) so a version's code and settings stay in step;
        # other folders beside src/ (data, r, ...) are linked read-only
        shutil.copytree((self.vdir(parent) if parent else REPO) / "config", d / "config")
        for item in REPO.iterdir():
            if item.name not in ("src", ".git", ".venv", "config") and not (d / item.name).exists():
                (d / item.name).symlink_to(item)
        for rel, text in (files or {}).items():
            if rel not in EDITABLE:
                raise ValueError(f"{rel} is not an editable file")
            (d / "src" / rel).write_text(text)
        (d / "idea.md").write_text(idea + "\n")
        v = Version(
            vid=vid, parent=parent, idea=idea, proposer=proposer, cost_usd=cost_usd
        )
        self.record(v)
        return v

    def diff(self, vid: str) -> str:
        v = self.versions()[vid]
        if not v.parent:
            return ""
        out = subprocess.run(
            [
                "diff",
                "-u",
                "-r",
                str(self.vdir(v.parent) / "src/snowagent/lab/agents"),
                str(self.vdir(vid) / "src/snowagent/lab/agents"),
            ],
            capture_output=True,
            text=True,
        )
        return out.stdout

    def _run(self, vid: str, area: str, timeout_s: int, limit: int | None) -> str | None:
        """Score ``vid`` on one area's training winters in a subprocess; None when it worked, else the error."""
        d = self.vdir(vid)
        banff = area == "banff"
        out = d / ("scores.parquet" if banff else f"scores_{area}.parquet")
        cmd = [sys.executable, "-m", "snowagent.lab.designer.score", "--genome", str(self.genome.resolve()),
               "--out", str(out), "--workers", str(self.workers),
               "--data-root", str(self.data_root if banff else self.parker_root),
               "--config", str(d / "config" / ("lab.yaml" if banff else "lab_jasper.yaml")),
               "--run-id", f"design-{d.parent.parent.name}-{vid}" + ("" if banff else f"-{area}")]
        if limit:
            cmd += ["--limit", str(limit)]
        env = dict(os.environ, PYTHONPATH=str(d / "src"))
        try:
            p = subprocess.run(cmd, cwd=REPO, env=env, capture_output=True, text=True, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            return f"{area}: timed out after {timeout_s} s"
        return None if p.returncode == 0 else f"{area}: " + (p.stderr or p.stdout)[-3000:]

    def parker_scores(self, vid: str) -> pd.DataFrame | None:
        f = self.vdir(vid) / "scores_parker.parquet"
        return pd.read_parquet(f) if f.is_file() else None

    def score(self, vid: str, timeout_s: int = 3600, limit: int | None = None) -> Version:
        """Banff training winters (shown to the designer), then Parker Ridge's open winters (ADR-174 update: read
        only by the accept rule, never shown; a site the rules were not written for)."""
        v = self.versions()[vid]
        d = self.vdir(vid)
        t0 = time.time()
        err = self._run(vid, "banff", timeout_s, limit)
        if err is None and self.parker and not limit:
            if v.parent and self.parker_scores(v.parent) is None:
                err = self._run(v.parent, "parker", timeout_s, None)
            if err is None:
                err = self._run(vid, "parker", timeout_s, None)
        v.seconds = round(time.time() - t0, 1)
        (d / "score.log").write_text(err or "ok")
        if err:
            v.status, v.error = "failed", err
            self.record(v)
            return v
        df = self.scores(vid)
        chk = check_winters(list(df["season"]))
        v.fit = float(df[~df.season.isin(chk)]["composite"].mean())
        v.check = float(df[df.season.isin(chk)]["composite"].mean())
        v.status = "scored"
        if v.parent:
            v.vs_parent = compare(self.scores(v.parent), df)
            pp, pc = self.parker_scores(v.parent), self.parker_scores(vid)
            if pp is not None and pc is not None:
                m = pp[["case_id", "composite"]].merge(pc[["case_id", "composite"]], on="case_id")
                v.vs_parent["parker_gain"] = round(float((m.composite_y - m.composite_x).mean() * 100), 3)
        self.record(v)
        return v

    def decide(self, vid: str, min_gain: float = 0.15, min_share: float = 0.55, check_tol: float = 0.2,
               parker_min: float = 0.0, structure_min: float = 0.05) -> Version:
        """Kept only when every rule holds (ADR-174, ADR-175 after the Dec 1 failure):
        - fit gain at least ``min_gain`` points, at least ``min_share`` of fit winters better;
        - check winters lose no more than ``check_tol``;
        - Parker Ridge was scored and gains more than ``parker_min`` (no Parker score, no keep);
        - not a confidence-only change: snow depth or layer structure must move by at least ``structure_min``
          points, or the gain must not come mostly from the critical-layer and probability parts."""
        v = self.versions()[vid]
        c = v.vs_parent or {}
        why = []
        if v.status != "scored":
            why.append(f"not scored ({v.status})")
        if c.get("fit_gain", -1) < min_gain:
            why.append(f"fit gain {c.get('fit_gain')} < {min_gain}")
        if c.get("fit_winter_share", 0) < min_share:
            why.append(f"winters better {c.get('fit_winter_share')} < {min_share}")
        if c.get("check_gain", -9) < -check_tol:
            why.append(f"check {c.get('check_gain')} < -{check_tol}")
        if "parker_gain" not in c:
            why.append("no Parker Ridge score")
        elif c["parker_gain"] <= parker_min:
            why.append(f"Parker {c['parker_gain']} <= {parker_min}")
        if probability_only(c, structure_min):
            why.append("confidence-only change (structure and depth flat, gain from weak-layer/probability parts)")
        v.status = "rejected" if why else "kept"
        v.reason = "; ".join(why) or "all rules hold"
        self.record(v)
        return v

    def best(self) -> Version | None:
        kept = [
            v
            for v in self.versions().values()
            if v.status == "kept" or (v.parent is None and v.fit is not None)
        ]
        return max(kept, key=lambda v: v.fit or -1) if kept else None


def compare(parent: pd.DataFrame, child: pd.DataFrame) -> dict:
    """Paired comparison on the cases both scored, in points (x100). Fit and check winters apart."""
    cols = [
        "case_id",
        "season",
        "composite",
        *[c for c in COMPONENTS if c in parent and c in child],
    ]
    m = parent[cols].merge(child[cols], on=["case_id", "season"], suffixes=("_p", "_c"))
    chk = check_winters(list(m["season"]))
    fit = m[~m.season.isin(chk)]
    out: dict = {"cases": int(len(m)), "fit_cases": int(len(fit))}
    d = (fit.composite_c - fit.composite_p) * 100
    out["fit_gain"] = round(float(d.mean()), 3)
    out["fit_better"], out["fit_worse"] = int((d > 1e-6).sum()), int((d < -1e-6).sum())
    by_w = fit.assign(d=d).groupby("season")["d"].mean()
    out["fit_winter_share"] = round(float((by_w > 0).mean()), 3) if len(by_w) else 0.0
    rng = np.random.default_rng(0)  # winter bootstrap: draw winters with replacement
    ws = list(by_w.index)
    if ws:
        sums = fit.assign(d=d).groupby("season")["d"].agg(["sum", "count"])
        boots = []
        for _ in range(500):
            pick = rng.choice(ws, len(ws))
            boots.append(sums.loc[pick, "sum"].sum() / sums.loc[pick, "count"].sum())
        out["fit_gain_90"] = [
            round(float(np.percentile(boots, 5)), 3),
            round(float(np.percentile(boots, 95)), 3),
        ]
    ck = m[m.season.isin(chk)]
    out["check_gain"] = (
        round(float(((ck.composite_c - ck.composite_p) * 100).mean()), 3)
        if len(ck)
        else 0.0
    )
    for c in COMPONENTS:
        if f"{c}_p" in fit:
            out[f"fit_{c}"] = round(
                float(((fit[f"{c}_c"] - fit[f"{c}_p"]) * 100).mean()), 3
            )
    return out


def probability_only(c: dict, structure_min: float = 0.05) -> bool:
    """A gain that comes from how sure the model is about weak layers, not from different snow: snow depth and layer
    structure both move less than ``structure_min`` points and most of the gain is critical layers + uncertainty."""
    gain = c.get("fit_gain") or 0.0
    if gain <= 0:
        return False
    ls, sd = abs(c.get("fit_layer_structure") or 0.0), abs(c.get("fit_snow_depth") or 0.0)
    prob = (c.get("fit_critical_layers") or 0.0) + (c.get("fit_uncertainty") or 0.0)
    return ls < structure_min and sd < structure_min and prob >= 0.5 * gain


def breakdown(df: pd.DataFrame) -> dict:
    """What the designer is shown about a version: fit winters only, in points."""
    chk = check_winters(list(df["season"]))
    f = df[~df.season.isin(chk)].copy()
    out = {"composite": round(float(f.composite.mean() * 100), 2), "cases": int(len(f))}
    for c in COMPONENTS:
        if c in f:
            out[c] = round(float(f[c].mean() * 100), 2)
    for c in ("match_f1", "grain_agreement", "hardness_agreement"):
        if c in f:
            out[c] = round(float(f[c].mean() * 100), 2)
    if "predicted_layers" in f:
        out["layers_per_forecast"] = {
            "model": round(float(f.predicted_layers.mean()), 2),
            "pit": round(float(f.observed_layers.mean()), 2),
        }
    wl = {}
    for k in ("facets", "depth_hoar", "surface_hoar", "crust"):
        cols = [f"wl_{k}_{x}" for x in ("forecast", "observed", "found", "false")]
        if all(c in f for c in cols):
            wl[k] = {
                x: int(f[c].sum())
                for x, c in zip(
                    ("forecast", "observed", "found", "false"), cols, strict=False
                )
            }
    if wl:
        out["weak_layer_counts"] = wl
    if "site_code" in f:
        out["by_plot"] = {
            str(k): round(float(v * 100), 2)
            for k, v in f.groupby("site_code")["composite"].mean().items()
        }
    return out
