"""Write check results inside the vault, and (only if the owner allows it) a suppressed aggregate summary."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

import pandas as pd

from snowagent.infoex import TOOL_VERSION
from snowagent.infoex.exclude import list_hash
from snowagent.infoex.guard import VaultError
from snowagent.infoex.settings import Settings

LABEL = ("Research and decision support only, not an avalanche forecast. Built from InfoEx records under a "
         "data-use agreement: do not share outside the vault.")
TITLES = {"pwl": "Persistent weak layers (InfoEx tracking vs model weak layer tracker)",
          "test": "Stability test failures vs model weak layer depths",
          "avalanche": "Avalanche days vs daily model signals (area under ROC curve, 0.5 = no skill)",
          "hazard": "Persistent problems in hazard assessments vs daily model signals",
          "profile": "InfoEx profiles vs model profiles",
          "weather": "Snow depth at InfoEx weather plots vs model"}


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    if hasattr(o, "item"):
        return o.item()
    return o


def write_results(results_root: Path, summary: dict, details: dict[str, pd.DataFrame], inputs: dict,
                  traceability: list[dict], st: Settings) -> Path:
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    out = results_root / stamp
    k = 1
    while out.exists():
        k += 1
        out = results_root / f"{stamp}-{k}"
    out.mkdir(parents=True)
    meta = {"tool": TOOL_VERSION, "run_utc": stamp, "label": LABEL, "settings": st.model_dump(exclude={"locations", "fatality_exclusions"}),
            "inputs": inputs, "model_files": traceability, "fatality_list": list_hash(st)}
    meta["run_id"] = "infoex-" + hashlib.sha256(json.dumps(_clean(meta), sort_keys=True).encode()).hexdigest()[:12]
    (out / "summary.json").write_text(json.dumps(_clean({"meta": meta, "checks": summary}), indent=2))
    (out / "summary.md").write_text(to_markdown(summary, meta))
    for k, df in details.items():
        if df is not None and not df.empty:
            df.to_csv(out / f"details_{k}.csv", index=False)
    return out


def to_markdown(summary: dict, meta: dict) -> str:
    lines = [f"# InfoEx check {meta['run_utc']}", "", f"_{meta['label']}_", "",
             f"Run {meta['run_id']}, tool {meta['tool']}. Winters {meta['settings']['first_season']} to "
             f"{meta['settings']['last_season']}. Fatality-related records are excluded.", ""]
    for k, title in TITLES.items():
        if k not in summary:
            continue
        lines += [f"## {title}", "", "```", json.dumps(_clean(summary[k]), indent=2), "```", ""]
    return "\n".join(lines)


def suppress(o, min_cell: int):
    """Blocks with ``n`` (or ``n_records``) below min_cell become "suppressed"; everything else is kept."""
    if isinstance(o, dict):
        n = o.get("n", o.get("n_records"))
        if isinstance(n, (int, float)) and n < min_cell:
            return "suppressed (fewer than the minimum number of records)"
        return {k: suppress(v, min_cell) for k, v in o.items()}
    if isinstance(o, list):
        return [suppress(v, min_cell) for v in o]
    return o


def shareable(summary_file: Path, st: Settings) -> dict:
    """Aggregates only: per-plot blocks dropped unless big enough, no settings, locations or file names."""
    data = json.loads(summary_file.read_text())
    if data["meta"].get("fatality_list") != list_hash(st):
        raise VaultError("These results were made without today's fatality exclusion list. Run `snowagent-infoex score` again.")
    return {"label": "Aggregate InfoEx verification summary. Small counts suppressed. No records, locations or "
                     "operations. Fatality-related records are excluded.", "tool": data["meta"]["tool"], "run_id": data["meta"]["run_id"],
            "min_cell": st.min_cell, "checks": suppress(data["checks"], st.min_cell)}
