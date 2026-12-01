"""Claude proposes the next version of the rules (ADR-174).

The key is read from ``SNOWAGENT_CLAUDE_KEY`` (a name of its own, so a key added for the lab never changes how a
Claude Code session is billed). Without it the proposer refuses to start; there is no fallback key.

Claude sees: the two editable files of the parent version, the parent's fit-winter breakdown, the ideas already
tried with their outcomes, and the rules below. It never sees a case id, a pit, a check winter, a locked winter or
the blind test. It returns an idea and exact text edits; the loop applies them, scores the result and decides.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

MODEL = "claude-opus-5-5"
KEY_ENV = "SNOWAGENT_CLAUDE_KEY"
PRICE_IN, PRICE_OUT, PRICE_CACHE_READ, PRICE_CACHE_WRITE = (
    4.0,
    20.0,
    0.20,
    5.0,
)  # USD per million tokens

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
    cost_usd: float
    usage: dict


def cost_of(u) -> float:
    return (
        (u.input_tokens or 0) * PRICE_IN
        + (u.output_tokens or 0) * PRICE_OUT
        + (getattr(u, "cache_read_input_tokens", 0) or 0) * PRICE_CACHE_READ
        + (getattr(u, "cache_creation_input_tokens", 0) or 0) * PRICE_CACHE_WRITE
    ) / 1e6


def client():
    key = os.environ.get(KEY_ENV)
    if not key:
        raise RuntimeError(
            f"no Claude API key: set {KEY_ENV} (the owner adds it; there is no fallback)"
        )
    import anthropic

    return anthropic.Anthropic(api_key=key)


def propose(
    files: dict[str, str],
    breakdown: dict,
    history: list[dict],
    focus: str = "",
    effort: str = "high",
    retry_note: str = "",
) -> Proposal:
    code = "\n\n".join(
        f"=== {name.rsplit('/', 1)[-1]} ===\n{text}"
        for name, text in sorted(files.items())
    )
    turn = (
        f"Current version's score on the training winters (points out of 100):\n{json.dumps(breakdown, indent=1)}"
        f"\n\nIdeas tried so far, oldest first (gain in points vs its parent; kept or rejected):\n"
        f"{json.dumps(history, indent=1) if history else 'none yet'}"
    )
    if focus:
        turn += f"\n\nWhere the points are being lost (from an analysis of the training winters):\n{focus}"
    if retry_note:
        turn += f"\n\nYour last answer could not be applied: {retry_note}. Copy 'old' text exactly."
    with client().messages.stream(
        model=MODEL,
        max_tokens=64000,
        system=[
            {"type": "text", "text": RULES},
            {"type": "text", "text": code, "cache_control": {"type": "ephemeral"}},
        ],
        messages=[{"role": "user", "content": turn}],
        thinking={"type": "adaptive"},
        output_config={
            "effort": effort,
            "format": {"type": "json_schema", "schema": SCHEMA},
        },
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        raise RuntimeError("the model declined")
    text = next(b.text for b in msg.content if b.type == "text")
    d = json.loads(text)
    return Proposal(
        d["idea"],
        d["rationale"],
        d["edits"],
        cost_of(msg.usage),
        msg.usage.model_dump(),
    )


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
