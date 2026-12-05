"""ADR-187: Claude Code headless on the subscription, and the usage governor."""

from __future__ import annotations

import json

import pytest

from snowagent.lab.designer import budget, claude_cli, core


class Clock:
    def __init__(self, t: float = 1_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def _limits(week: float | None, reset: float, status: str = "allowed", five: float | None = None):
    uw = {}
    if week is not None:
        uw["seven_day"] = {"utilization": week, "resetsAt": int(reset), "status": status}
    if five is not None:
        uw["five_hour"] = {"utilization": five, "resetsAt": int(reset - 1000), "status": "allowed"}
    return [{"status": status, "rateLimitType": "seven_day", "resetsAt": int(reset), "unifiedWindows": uw}]


def test_env_drops_api_billing_and_parent_session():
    env = claude_cli.clean_env({
        "ANTHROPIC_API_KEY": "x", "ANTHROPIC_BASE_URL": "x", "SNOWAGENT_CLAUDE_KEY": "x", "CLAUDECODE": "1",
        "CLAUDE_CODE_SIMPLE": "1", "CLAUDE_CODE_OAUTH_TOKEN": "keep", "HOME": "/h", "PATH": "/bin",
    })
    assert env == {"CLAUDE_CODE_OAUTH_TOKEN": "keep", "HOME": "/h", "PATH": "/bin"}


def test_subscription_sign_in_required():
    with pytest.raises(claude_cli.NotSubscription, match="not signed in"):
        claude_cli.require_subscription({"loggedIn": False, "authMethod": "none"})
    with pytest.raises(claude_cli.NotSubscription, match="bills the API"):
        claude_cli.require_subscription({"loggedIn": True, "authMethod": "console_api_key"})
    claude_cli.require_subscription({"loggedIn": True, "authMethod": "claude.ai"})


def test_stream_parsing_and_limits():
    lines = [
        json.dumps({"type": "system", "subtype": "init", "apiKeySource": "none", "model": "m"}),
        json.dumps({"type": "rate_limit_event", "rate_limit_info": _limits(0.6, 2e6)[0]}),
        json.dumps({"type": "result", "is_error": False, "result": "{}", "usage": {"output_tokens": 5}}),
    ]
    init, result, limits = claude_cli.parse_stream(lines)
    assert init["apiKeySource"] == "none" and result["usage"]["output_tokens"] == 5
    assert budget.windows(limits)["seven_day"]["utilization"] == 0.6
    hit = claude_cli._limit_hit(result, [{"status": "rejected", "rateLimitType": "five_hour", "resetsAt": 5}])
    assert hit and hit.resets_at == 5
    assert claude_cli._limit_hit({"is_error": True, "result": "Claude usage limit reached"}, [])


def test_governor_self_metered_caps(tmp_path):
    clk = Clock()
    g = budget.Governor(tmp_path, max_per_day=2, max_per_week=10, min_gap_s=60, clock=clk)
    assert g.check().ok
    g.record_call({}, [], 10, 0.0, "m")
    assert not g.check().ok and "spacing" in g.check().reason
    clk.t += 61
    g.record_call({}, [], 10, 0.0, "m")
    clk.t += 61
    d = g.check()
    assert not d.ok and "24 h" in d.reason
    clk.t += budget.DAY
    assert g.check().ok


def test_governor_weekly_ceiling_and_pacing(tmp_path):
    clk = Clock()
    reset = clk.t + 3 * budget.DAY
    g = budget.Governor(tmp_path, min_gap_s=60, weekly_ceiling=0.8, clock=clk)
    g.record_call({}, _limits(0.60, reset), 10, 0, "m")
    clk.t += 120
    g.record_call({}, _limits(0.62, reset), 10, 0, "m")  # one call ~2% of the week
    clk.t += 120
    d = g.check()  # 18% left = 9 calls over ~3 days: about 8 h apart
    assert not d.ok and "spacing" in d.reason and d.wait_s > 6 * 3600
    clk.t += 9 * 3600
    assert g.check().ok
    g.record_call({}, _limits(0.81, reset), 10, 0, "m")
    d = g.check()
    assert not d.ok and "ceiling" in d.reason and d.wait_s == pytest.approx(reset - clk.t)


def test_governor_near_reset_uses_headroom(tmp_path):
    clk = Clock()
    reset = clk.t + 3600
    g = budget.Governor(tmp_path, min_gap_s=300, weekly_ceiling=0.8, clock=clk)
    g.record_call({}, _limits(0.40, reset), 10, 0, "m")
    clk.t += 60
    g.record_call({}, _limits(0.41, reset), 10, 0, "m")
    clk.t += 300
    assert g.check().ok  # 39 calls of headroom in an hour: only the 5-minute gap applies


def test_governor_limit_hit_waits_for_reset(tmp_path):
    clk = Clock()
    g = budget.Governor(tmp_path, clock=clk)
    g.record_limit("full", int(clk.t + 7200))
    d = g.check()
    assert not d.ok and d.wait_s == pytest.approx(7200)
    clk.t += 7201
    assert g.check().ok


def test_governor_warning_without_fraction_pauses(tmp_path):
    clk = Clock()
    g = budget.Governor(tmp_path, clock=clk, min_gap_s=0)
    g.record_call({}, [{"status": "allowed_warning", "rateLimitType": "five_hour", "resetsAt": int(clk.t + 900)}],
                  1, 0, "m")
    d = g.check()
    assert not d.ok and "five_hour" in d.reason


def test_confidence_only_change_is_rejected():
    flat = {"fit_gain": 0.5, "fit_layer_structure": 0.0, "fit_snow_depth": 0.01,
            "fit_critical_layers": 1.5, "fit_uncertainty": 0.5}
    assert core.probability_only(flat)
    assert not core.probability_only({**flat, "fit_layer_structure": 0.4})


def test_overrides_file_changes_a_running_governor(tmp_path):
    clk = Clock()
    g = budget.Governor(tmp_path, weekly_ceiling=0.8, clock=clk, min_gap_s=0)
    g.record_call({}, _limits(0.85, clk.t + 3600), 1, 0, "m")
    assert not g.check().ok
    (tmp_path / "governor.json").write_text('{"weekly_ceiling": 0.93}')
    assert g.check().ok and g.weekly_ceiling == 0.93
