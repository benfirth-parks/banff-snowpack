"""Run Claude Code headless (``claude -p``) on the owner's Claude subscription, never the paid API (ADR-175).

One call = one ``claude -p`` process with no tools, no MCP servers, no hooks, no saved session. The prompt goes in on
stdin; the reply is read from ``--output-format stream-json``, which also carries Claude Code's ``rate_limit_event``
messages: the subscription's 5-hour and weekly windows (status, reset time and, when Claude Code includes it, the
fraction used). Those are the only usage numbers Claude Code exposes to a script; ``budget.Governor`` reads them.

Billing guard: every variable that could switch Claude Code to API billing or to the desktop app's own session is
removed from the child's environment, ``claude auth status`` must report a subscription sign-in before the first
call, and a call whose init message names an API key source is refused.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

BIN_ENV = "SNOWAGENT_CLAUDE_BIN"
# Never passed to the child: API billing, a gateway, or the parent Claude Code session's own wiring.
_DROP_EXACT = {
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_MODEL",
    "SNOWAGENT_CLAUDE_KEY",
    "CLAUDECODE",
    "CLAUDE_PID",
    "CLAUDE_EFFORT",
    "AI_AGENT",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
}
_DROP_PREFIX = ("CLAUDE_CODE_", "CLAUDE_AGENT_SDK_", "CLAUDE_PREVIEW_")
_KEEP = {"CLAUDE_CODE_OAUTH_TOKEN"}  # a `claude setup-token` subscription token is fine
_API_SOURCES = {"ANTHROPIC_API_KEY", "apiKeyHelper", "ANTHROPIC_AUTH_TOKEN"}


class UsageLimit(RuntimeError):
    """The subscription said no (a usage window is full). ``resets_at`` is epoch seconds when known."""

    def __init__(self, msg: str, resets_at: int | None = None) -> None:
        super().__init__(msg)
        self.resets_at = resets_at


class NotSubscription(RuntimeError):
    """Claude Code is not signed in to a Claude subscription (or would bill an API key)."""


@dataclass
class Call:
    text: str
    structured: dict | None
    usage: dict
    notional_usd: float  # what Claude Code says the call would cost on the API; not charged on a subscription
    seconds: float
    model: str | None
    api_key_source: str | None
    rate_limits: list[dict] = field(default_factory=list)


def find_binary() -> str:
    """``$SNOWAGENT_CLAUDE_BIN``, else ``claude`` on PATH, else the newest copy bundled with the Claude desktop app."""
    if os.environ.get(BIN_ENV):
        return os.environ[BIN_ENV]
    on_path = shutil.which("claude")
    if on_path:
        return on_path
    pat = os.path.expanduser(
        "~/Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude"
    )
    found = sorted(glob.glob(pat), key=lambda p: os.path.getmtime(p))
    if not found:
        raise FileNotFoundError(f"no claude command found: set {BIN_ENV}")
    return found[-1]


def clean_env(base: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if base is None else base)
    for k in list(env):
        if k in _KEEP:
            continue
        if k in _DROP_EXACT or k.startswith(_DROP_PREFIX):
            del env[k]
    return env


def auth_status(binary: str | None = None) -> dict:
    p = subprocess.run(
        [binary or find_binary(), "auth", "status"],
        capture_output=True,
        text=True,
        env=clean_env(),
        timeout=60,
    )
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"loggedIn": False, "raw": (p.stdout + p.stderr)[-500:]}


def require_subscription(status: dict) -> None:
    method = str(status.get("authMethod", "none"))
    if not status.get("loggedIn") or method == "none":
        raise NotSubscription(
            "Claude Code is not signed in on this machine: run `claude auth login --claudeai` once"
        )
    if any(w in method.lower() for w in ("console", "api_key", "apikey")):
        raise NotSubscription(
            f"Claude Code is signed in with {method}, which bills the API; sign in with the subscription"
        )


def parse_stream(lines: list[str]) -> tuple[dict | None, dict | None, list[dict]]:
    """(init message, result message, rate_limit_info list) from stream-json output lines."""
    init = result = None
    limits: list[dict] = []
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = d.get("type")
        if t == "system" and d.get("subtype") == "init":
            init = d
        elif t == "rate_limit_event" and isinstance(d.get("rate_limit_info"), dict):
            limits.append({**d["rate_limit_info"], "seen_at": time.time()})
        elif t == "result":
            result = d
    return init, result, limits


def _limit_hit(result: dict | None, limits: list[dict]) -> UsageLimit | None:
    for info in limits:
        if info.get("status") == "rejected":
            return UsageLimit(
                f"usage window full ({info.get('rateLimitType')})", info.get("resetsAt")
            )
    if result and result.get("is_error"):
        text = str(result.get("result", "")) + " " + str(result.get("api_error_status", ""))
        low = text.lower()
        if "429" in low or "usage limit" in low or "rate limit" in low or "limit reached" in low:
            return UsageLimit(text.strip()[:300])
    return None


def ask(
    prompt: str,
    system: str,
    schema: dict | None = None,
    model: str = "opus",
    effort: str = "high",
    timeout_s: int = 1800,
    binary: str | None = None,
    cwd: str | Path | None = None,
) -> Call:
    cmd = [
        binary or find_binary(),
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        model,
        "--effort",
        effort,
        "--system-prompt",
        system,
        "--tools",
        "",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--setting-sources",
        "user",  # sign-in and plan only; project and local settings (and their hooks) are not read
    ]
    if schema is not None:
        cmd += ["--json-schema", json.dumps(schema)]
    t0 = time.time()
    try:
        p = subprocess.run(
            cmd,
            input=prompt,
            capture_output=True,
            text=True,
            env=clean_env(),
            timeout=timeout_s,
            cwd=str(cwd) if cwd else None,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"claude -p timed out after {timeout_s} s") from exc
    init, result, limits = parse_stream(p.stdout.splitlines())
    src = (init or {}).get("apiKeySource")
    if src in _API_SOURCES:
        raise NotSubscription(f"Claude Code used an API key ({src}); refusing")
    hit = _limit_hit(result, limits)
    if hit:
        hit.rate_limits = limits  # type: ignore[attr-defined]
        raise hit
    if result is None:
        raise RuntimeError(f"claude -p gave no result (exit {p.returncode}): {(p.stderr or p.stdout)[-800:]}")
    if result.get("is_error"):
        msg = str(result.get("result", ""))
        if "not logged in" in msg.lower() or "/login" in msg:
            raise NotSubscription("Claude Code is not signed in: run `claude auth login --claudeai`")
        raise RuntimeError(f"claude -p error: {msg[:500]} ({result.get('terminal_reason')})")
    structured = result.get("structured_output")
    text = str(result.get("result", ""))
    if schema is not None and structured is None:
        structured = _json_from_text(text)
    model_used = next(iter((result.get("modelUsage") or {}).keys()), None) or (init or {}).get("model")
    return Call(
        text=text,
        structured=structured,
        usage=result.get("usage") or {},
        notional_usd=float(result.get("total_cost_usd") or 0.0),
        seconds=round(time.time() - t0, 1),
        model=model_used,
        api_key_source=src,
        rate_limits=limits,
    )


def _json_from_text(text: str) -> dict | None:
    s = text.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1].rsplit("```", 1)[0]
    a, b = s.find("{"), s.rfind("}")
    if a < 0 or b < a:
        return None
    try:
        return json.loads(s[a : b + 1])
    except json.JSONDecodeError:
        return None
