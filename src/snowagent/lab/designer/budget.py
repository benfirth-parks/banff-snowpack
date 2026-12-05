"""The usage governor: how often the designer loop may ask Claude, on the owner's Max plan (ADR-187).

What it can see: after every call, Claude Code's ``rate_limit_event`` for the subscription's 5-hour and weekly
windows: whether the window is ok, nearly full or full, when it resets, and (when Claude Code includes it) the
fraction used. It sees nothing between calls, and nothing of what the owner's own sessions use except through those
shared windows. It cannot see the plan's limits in tokens.

What it does, in order:
1. A full window (``rejected``) or a usage-limit error: no call until that window resets (at least ``backoff_s``).
2. Weekly fraction known and at or above ``weekly_ceiling``, or 5-hour fraction at or above ``session_ceiling``:
   no call until that window resets. A ``allowed_warning`` status without a fraction counts as at the ceiling.
3. Weekly fraction known and below the ceiling: spread the remaining headroom over the time to the weekly reset,
   using the measured share of the week one call costs. Plenty of headroom near a reset means calls as fast as
   ``min_gap_s`` allows; little headroom far from a reset means long gaps.
4. Always: at most ``max_per_day`` calls in any 24 hours and ``max_per_week`` in any 7 days, and ``min_gap_s``
   between calls. Errors back off 5, 10, 20 ... minutes.
Every call is logged in ``<work>/usage.jsonl``.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

DAY, WEEK = 86400.0, 7 * 86400.0
FRESH_S = 6 * 3600  # a usage reading older than this is not trusted for pacing


@dataclass
class Decision:
    ok: bool
    wait_s: float  # 0 when ok; else seconds until it is worth asking again (inf: stop)
    reason: str


class Governor:
    def __init__(
        self,
        work: Path,
        max_per_day: int = 24,
        max_per_week: int = 80,
        min_gap_s: float = 300.0,
        weekly_ceiling: float = 0.80,
        session_ceiling: float = 0.70,
        backoff_s: float = 300.0,
        clock=time.time,
    ) -> None:
        self.path = Path(work) / "usage.jsonl"
        self.max_per_day, self.max_per_week = max_per_day, max_per_week
        self.min_gap_s, self.backoff_s = min_gap_s, backoff_s
        self.weekly_ceiling, self.session_ceiling = weekly_ceiling, session_ceiling
        self.clock = clock
        self.max_wait_s = 12 * 3600.0  # the loop ends rather than wait longer than this

    # -- ledger --------------------------------------------------------------------------------------------------
    def entries(self) -> list[dict]:
        if not self.path.is_file():
            return []
        return [json.loads(x) for x in self.path.read_text().splitlines() if x.strip()]

    def log(self, **entry) -> None:
        entry.setdefault("t", self.clock())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps(entry) + "\n")

    def record_call(self, usage: dict, rate_limits: list[dict], seconds: float, notional_usd: float, model) -> None:
        self.log(kind="call", usage=_slim(usage), rate_limits=rate_limits, seconds=seconds,
                 notional_usd=round(notional_usd, 4), model=model, windows=windows(rate_limits))

    def record_limit(self, msg: str, resets_at: int | None, rate_limits: list[dict] | None = None) -> None:
        self.log(kind="limit", msg=msg, resets_at=resets_at, windows=windows(rate_limits or []))

    def record_error(self, msg: str) -> None:
        self.log(kind="error", msg=msg[:500])

    # -- state ---------------------------------------------------------------------------------------------------
    def latest_windows(self) -> dict:
        """Newest reading of each window: {'seven_day': {...}, 'five_hour': {...}} with 'at' = reading time."""
        out: dict = {}
        for e in self.entries():
            for name, w in (e.get("windows") or {}).items():
                out[name] = {**w, "at": e["t"]}
        return out

    def cost_per_call(self) -> float | None:
        """Measured share of the weekly window one call uses: median rise between consecutive calls in one week."""
        prev, rises = None, []
        for e in self.entries():
            if e.get("kind") != "call":
                continue
            w = (e.get("windows") or {}).get("seven_day") or {}
            u, r = w.get("utilization"), w.get("resetsAt")
            if u is None:
                continue
            if prev and prev[1] == r and u >= prev[0]:
                rises.append(u - prev[0])
            prev = (u, r)
        if not rises:
            return None
        rises.sort()
        return max(rises[len(rises) // 2], 0.001)

    def apply_overrides(self) -> None:
        """``<work>/governor.json`` may change the limits of a running loop, e.g. {"weekly_ceiling": 0.9}."""
        f = self.path.parent / "governor.json"
        if not f.is_file():
            return
        try:
            d = json.loads(f.read_text())
        except json.JSONDecodeError:
            return
        for k in ("max_per_day", "max_per_week", "min_gap_s", "weekly_ceiling", "session_ceiling",
                  "backoff_s", "max_wait_s"):
            if isinstance(d.get(k), (int, float)):
                setattr(self, k, float(d[k]) if k.endswith(("_s", "ceiling")) else int(d[k]))

    def check(self) -> Decision:
        self.apply_overrides()
        now = self.clock()
        es = self.entries()
        calls = [e for e in es if e.get("kind") == "call"]
        # 1. a full window, or a usage-limit error
        for e in reversed(es):
            if e.get("kind") == "limit":
                until = max(float(e.get("resets_at") or 0), e["t"] + self.backoff_s)
                if until > now:
                    return Decision(False, until - now, f"usage limit reached: {e.get('msg', '')[:80]}")
                break
            if e.get("kind") == "call":
                break
        # 2. ceilings on a fresh reading
        lw = self.latest_windows()
        for name, ceiling in (("seven_day", self.weekly_ceiling), ("five_hour", self.session_ceiling)):
            w = lw.get(name)
            if not w or now - w["at"] > FRESH_S or (w.get("resetsAt") or now + 1) <= now:
                continue
            u = w.get("utilization")
            full = (u is not None and u >= ceiling) or (u is None and w.get("status") in ("allowed_warning", "rejected"))
            if full:
                wait = max(float(w.get("resetsAt") or 0) - now, self.backoff_s)
                return Decision(False, wait, f"{name} window at {_pct(u)} (ceiling {ceiling:.0%}); waits for its reset")
        # 4. hard caps and spacing (checked before pacing so the reasons stay simple)
        n_day = sum(1 for e in calls if now - e["t"] < DAY)
        n_week = sum(1 for e in calls if now - e["t"] < WEEK)
        if n_day >= self.max_per_day:
            oldest = min(e["t"] for e in calls if now - e["t"] < DAY)
            return Decision(False, oldest + DAY - now, f"{n_day} calls in 24 h (cap {self.max_per_day})")
        if n_week >= self.max_per_week:
            oldest = min(e["t"] for e in calls if now - e["t"] < WEEK)
            return Decision(False, oldest + WEEK - now, f"{n_week} calls in 7 days (cap {self.max_per_week})")
        errs = 0
        for e in reversed(es):
            if e.get("kind") == "error":
                errs += 1
            elif e.get("kind") == "call":
                break
        last_t = es[-1]["t"] if es else None
        gap = self.min_gap_s
        if errs:
            gap = max(gap, self.backoff_s * 2 ** (errs - 1))
            if errs >= 6:
                return Decision(False, float("inf"), f"{errs} errors in a row; stopped")
        # 3. pace the weekly headroom over the time left in the week
        w = lw.get("seven_day")
        if w and w.get("utilization") is not None and now - w["at"] <= FRESH_S and (w.get("resetsAt") or 0) > now:
            per = self.cost_per_call()
            if per:
                left_calls = (self.weekly_ceiling - w["utilization"]) / per
                if left_calls < 1:
                    wait = max(float(w["resetsAt"]) - now, self.backoff_s)
                    return Decision(False, wait, f"one more call would pass the weekly ceiling {self.weekly_ceiling:.0%}")
                gap = max(gap, (float(w["resetsAt"]) - now) / left_calls)
        if last_t is not None and now - last_t < gap:
            return Decision(False, last_t + gap - now, f"spacing calls {gap / 60:.0f} min apart")
        return Decision(True, 0.0, "ok")

    def summary(self) -> str:
        now = self.clock()
        calls = [e for e in self.entries() if e.get("kind") == "call"]
        lw = self.latest_windows()
        parts = [f"{sum(1 for e in calls if now - e['t'] < DAY)} calls in 24 h, "
                 f"{sum(1 for e in calls if now - e['t'] < WEEK)} in 7 days"]
        for name in ("seven_day", "five_hour"):
            w = lw.get(name)
            if w:
                rs = w.get("resetsAt")
                when = time.strftime("%a %H:%M UTC", time.gmtime(rs)) if rs else "?"
                parts.append(f"{name} {_pct(w.get('utilization'))} {w.get('status', '')} (resets {when})")
        per = self.cost_per_call()
        if per:
            parts.append(f"one call ~{per:.1%} of the week")
        return "; ".join(parts)


def windows(rate_limits: list[dict]) -> dict:
    """The newest reading of each window from a call's rate_limit_info messages."""
    out: dict = {}
    for info in rate_limits:
        for name, w in (info.get("unifiedWindows") or {}).items():
            if isinstance(w, dict):
                out[name] = {k: w.get(k) for k in ("utilization", "resetsAt", "status")}
        t = info.get("rateLimitType")
        if t:
            cur = out.get(t, {})
            out[t] = {
                "utilization": info.get("utilization", cur.get("utilization")),
                "resetsAt": info.get("resetsAt", cur.get("resetsAt")),
                "status": info.get("status", cur.get("status")),
            }
    return out


def _slim(u: dict) -> dict:
    keys = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return {k: u.get(k) for k in keys if k in u}


def _pct(u) -> str:
    return "?%" if u is None else f"{u:.0%}"
