"""Claude proposes the next version of the rules (ADR-186, ADR-187).

Claude is asked through Claude Code headless (``claude -p``, see ``claude_cli``) on the owner's Claude subscription;
there is no API key and no paid API call. ``budget.Governor`` decides how often.

Claude sees: the two editable files of the parent version, the parent's fit-winter breakdown, the ideas already
tried with their outcomes, and the rules below. It never sees a case id, a pit, a check winter, a locked winter or
the blind test. It returns an idea and exact text edits; the loop applies them, scores the result and decides.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from snowagent.lab.designer import claude_cli

MODEL = "opus"  # Claude Code's alias for the newest Opus

RULES = """You are improving the rules of Carver, a one-dimensional snowpack column model that forecasts the layers
an observer will find in the next snow pit at three plots in Banff National Park (Bow Summit, Goat's Eye, Simpson),
from hourly weather and the last pit. Carver is scored per forecast out of 100 on snow depth, layer structure,
critical (weak) layers, and how honest its probabilities are. Its score is in the low 60s; the goal is the best forecast these sites allow (pit-to-pit agreement suggests 70-75 is a realistic ceiling).

You change code, not settings. Propose ONE focused change to the physics or the layer rules in the two files below.
Hard rules:
- Physical, general rules only. Never key a rule on a date, a winter, a case, a plot name, or an observer. Rules may
  use weather, snow state, depth, density, temperature, gradients, grain type, time since an event.
- Prefer published snow science (cite it in the idea) or a clear physical argument. Keep it small: a change you can
  explain in two sentences beats a tangle of special cases.
- Keep the agent's interface: ProcessAgent.predict, ProcessExt hooks, column.simulate, column_layers. The model must
  never invent a layer it did not simulate; probabilities come from the model's own state.
- Do not touch scoring, data loading, or anything outside these two files. No imports beyond the standard library
  and numpy. No file, network or clock access.
- Each forecast must stay under about one second of compute.
- Change how the snow evolves or how layers are drawn, not only how confident the model is. Do not propose a change
  whose main effect is raising or lowering the presence probability of weak layers (facets, depth hoar, surface
  hoar): such changes fitted the older winters and failed the newer ones every time they were tried.
- A change is also judged at another site you never see; site-specific tuning will be rejected.
- Learn from the history: do not repeat an idea that was rejected unless you change it materially.
Return JSON: idea (one line, plain words), rationale (why it should help these scores, with the source), and edits:
exact replacements, each with file, old (text copied exactly from the file, unique in it) and new."""

SCHEMA = {
    "type": "object",
    "properties": {
        "idea": {"type": "string"},
        "rationale": {"type": "string"},
        "edits": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "file": {"type": "string", "enum": ["process.py", "column.py"]},
                    "old": {"type": "string"},
                    "new": {"type": "string"},
                },
                "required": ["file", "old", "new"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["idea", "rationale", "edits"],
    "additionalProperties": False,
}


@dataclass
class Proposal:
    idea: str
    rationale: str
    edits: list[dict]
    call: claude_cli.Call


def build_prompt(files: dict[str, str], breakdown: dict, history: list[dict], focus: str = "",
                 retry_note: str = "") -> str:
    code = "\n\n".join(
        f"=== {name.rsplit('/', 1)[-1]} ===\n{text}" for name, text in sorted(files.items())
    )
    turn = (
        f"{code}\n\n"
        f"Current version's score on the training winters (points out of 100):\n{json.dumps(breakdown, indent=1)}"
        f"\n\nIdeas tried so far, oldest first (gain in points vs its parent; kept or rejected):\n"
        f"{json.dumps(history, indent=1) if history else 'none yet'}"
    )
    if focus:
        turn += f"\n\nWhere the points are being lost (from an analysis of the training winters):\n{focus}"
    if retry_note:
        turn += f"\n\nYour last answer could not be applied: {retry_note}. Copy 'old' text exactly."
    turn += "\n\nAnswer with the JSON object only."
    return turn


def propose(
    files: dict[str, str],
    breakdown: dict,
    history: list[dict],
    focus: str = "",
    effort: str = "high",
    retry_note: str = "",
    model: str = MODEL,
) -> Proposal:
    call = claude_cli.ask(build_prompt(files, breakdown, history, focus, retry_note), RULES, SCHEMA,
                          model=model, effort=effort)
    d = call.structured
    if not isinstance(d, dict) or not all(k in d for k in ("idea", "rationale", "edits")):
        raise ValueError(f"reply was not the JSON asked for: {call.text[:300]}")
    return Proposal(d["idea"], d["rationale"], d["edits"], call)


def apply_edits(files: dict[str, str], edits: list[dict]) -> dict[str, str]:
    """The edited files (full text, keyed like ``files``); raises ValueError naming the first edit that fails."""
    out = dict(files)
    by_short = {k.rsplit("/", 1)[-1]: k for k in files}
    for n, e in enumerate(edits, 1):
        key = by_short.get(e["file"])
        if key is None:
            raise ValueError(f"edit {n}: unknown file {e['file']}")
        hits = out[key].count(e["old"])
        if hits != 1:
            raise ValueError(
                f"edit {n} ({e['file']}): old text found {hits} times, needs exactly 1"
            )
        out[key] = out[key].replace(e["old"], e["new"])
    return {k: v for k, v in out.items() if v != files[k]}
