"""The unattended designer loop and the hand-pilot commands (ADR-186, ADR-187).

  python -m snowagent.lab.designer.loop init   --work W --genome G.json       # score the starting rules (v000)
  python -m snowagent.lab.designer.loop try    --work W --parent v000 --vid v001 --idea "..." --files F.py ...
  python -m snowagent.lab.designer.loop run    --work W --tries 20            # Claude proposes, via `claude -p`
  python -m snowagent.lab.designer.loop status --work W
  python -m snowagent.lab.designer.loop usage  --work W                       # what the governor sees

``run`` asks Claude through Claude Code headless on the owner's subscription (no API key, no paid call), paced by
``budget.Governor``. ``try`` is the hand pilot: a version written by hand goes through the same scoring and rule.
A kept version is a candidate only: locked winters once, then the random-winter promotion check, then the owner.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import UTC
from pathlib import Path

from snowagent.lab.designer import budget, core


def history(ws: core.Workspace) -> list[dict]:
    out = []
    for v in sorted(ws.versions().values(), key=lambda v: v.created):
        if v.parent is None:
            continue
        c = v.vs_parent or {}
        out.append(
            {
                "id": v.vid,
                "parent": v.parent,
                "idea": v.idea.split("\n\n")[0][
                    :400
                ],  # the one-line idea, not the rationale (keeps prompts small)
                "status": v.status,
                "gain": c.get("fit_gain"),
                "winters_better_share": c.get("fit_winter_share"),
                **{
                    k[4:]: c[k]
                    for k in c
                    if k.startswith("fit_") and k[4:] in core.COMPONENTS
                },
                **({"error": (v.error or "")[-300:]} if v.status == "failed" else {}),
            }
        )
    return out


def report(v: core.Version) -> str:
    c = v.vs_parent or {}
    return (
        f"{v.vid} [{v.status}] fit {100 * (v.fit or 0):.2f} check {100 * (v.check or 0):.2f} "
        f"gain {c.get('fit_gain')} (90% {c.get('fit_gain_90')}) winters+ {c.get('fit_winter_share')} "
        f"check {c.get('check_gain')} parker {c.get('parker_gain')} {v.seconds}s :: {v.idea[:90]}"
        + (f"\n      why: {v.reason}" if v.reason else "")
    )


def _ask(gov, files, bd, hist, focus, effort, note, model):
    """One governed call. Returns a Proposal, or None when the governor says stop."""
    from snowagent.lab.designer import claude_cli, proposer

    while True:
        d = gov.check()
        if d.ok:
            break
        if d.wait_s == float("inf") or d.wait_s > gov.max_wait_s:
            print(f"governor stops the run: {d.reason}; {gov.summary()}", flush=True)
            return None
        print(f"governor waits {d.wait_s / 60:.0f} min: {d.reason}", flush=True)
        time.sleep(min(d.wait_s, 3600))
    try:
        prop = proposer.propose(files, bd, hist, focus, effort, note, model=model)
    except claude_cli.UsageLimit as exc:
        gov.record_limit(str(exc), exc.resets_at, getattr(exc, "rate_limits", None))
        print(f"usage limit: {exc}", flush=True)
        return _ask(gov, files, bd, hist, focus, effort, note, model)
    except claude_cli.NotSubscription:
        raise
    except (RuntimeError, ValueError) as exc:
        gov.record_error(str(exc))
        print(f"call failed: {str(exc)[:200]}", flush=True)
        return _ask(gov, files, bd, hist, focus, effort, note, model)
    c = prop.call
    gov.record_call(c.usage, c.rate_limits, c.seconds, c.notional_usd, c.model)
    return prop


def run(ws: core.Workspace, tries: int, gov, focus: str, effort: str, model: str = "opus",
        until: float | None = None) -> None:
    from snowagent.lab.designer import claude_cli, proposer

    claude_cli.require_subscription(claude_cli.auth_status())
    n = len(ws.versions())
    print(f"start: {gov.summary()}", flush=True)
    for _ in range(tries):
        if until and time.time() >= until:
            print("reached --until; stopping", flush=True)
            break
        parent = ws.best()
        files = ws.files(parent.vid)
        bd = core.breakdown(ws.scores(parent.vid))
        note, prop, edited = "", None, None
        for _attempt in range(2):
            prop = _ask(gov, files, bd, history(ws), focus, effort, note, model)
            if prop is None:
                return
            try:
                edited = proposer.apply_edits(files, prop.edits)
                break
            except ValueError as exc:
                note = str(exc)
        vid = f"v{n:03d}"
        n += 1
        if not edited:
            v = ws.create(vid, parent.vid, prop.idea, {}, "claude")
            v.status, v.error = "failed", f"edits did not apply: {note}"
            ws.record(v)
            print(report(v), flush=True)
            continue
        ws.create(vid, parent.vid, f"{prop.idea}\n\n{prop.rationale}", edited, "claude-code")
        v = ws.score(vid)
        if v.status == "scored":
            v = ws.decide(vid)
        print(report(v), flush=True)
        print(f"  usage: {gov.summary()}", flush=True)
    print(f"done: {gov.summary()}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["init", "try", "run", "status", "usage"])
    ap.add_argument("--work", required=True)
    ap.add_argument("--genome", default=None)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--parent")
    ap.add_argument("--vid")
    ap.add_argument("--idea", default="")
    ap.add_argument(
        "--files", nargs="*", default=[], help="edited copies of process.py / column.py"
    )
    ap.add_argument("--tries", type=int, default=10)
    ap.add_argument("--model", default="opus", help="Claude Code model alias for proposals")
    ap.add_argument("--max-per-day", type=int, default=24, help="Claude calls in any 24 hours")
    ap.add_argument("--max-per-week", type=int, default=80, help="Claude calls in any 7 days")
    ap.add_argument("--min-gap-min", type=float, default=5.0, help="minutes between Claude calls")
    ap.add_argument("--weekly-ceiling", type=float, default=0.80,
                    help="stop asking when the plan's weekly window is this full (0-1)")
    ap.add_argument("--session-ceiling", type=float, default=0.70,
                    help="pause when the plan's 5-hour window is this full (0-1)")
    ap.add_argument("--max-wait-h", type=float, default=12.0,
                    help="end the run rather than wait longer than this for the governor")
    ap.add_argument("--until", default=None, help="stop starting new tries after this UTC time (ISO 8601)")
    ap.add_argument("--data-root", default=None, help="Banff lab data root (default data/lab)")
    ap.add_argument("--parker-root", default=None, help="Parker Ridge data root (default data/lab_jasper)")
    ap.add_argument("--focus", default="", help="text file: where the points are lost")
    ap.add_argument("--effort", default="high")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args(argv)
    work = Path(a.work)
    Path(a.genome) if a.genome else work / "genome.json"
    if a.cmd == "init":
        work.mkdir(parents=True, exist_ok=True)
        if a.genome:
            (work / "genome.json").write_text(Path(a.genome).read_text())
    ws = core.Workspace(work, work / "genome.json", workers=a.workers,
                        data_root=Path(a.data_root) if a.data_root else None,
                        parker_root=Path(a.parker_root) if a.parker_root else None)
    gov = budget.Governor(work, a.max_per_day, a.max_per_week, a.min_gap_min * 60, a.weekly_ceiling,
                          a.session_ceiling)
    gov.max_wait_s = a.max_wait_h * 3600
    if a.cmd == "init":
        ws.create("v000", None, "the starting rules (site Carver)")
        print(report(ws.score("v000", limit=a.limit)))
    elif a.cmd == "try":
        files = {}
        for f in a.files:
            rel = next(r for r in core.EDITABLE if r.endswith("/" + Path(f).name))
            files[rel] = Path(f).read_text()
        ws.create(a.vid, a.parent, a.idea, files)
        v = ws.score(a.vid, limit=a.limit)
        if v.status == "scored":
            v = ws.decide(a.vid)
        print(report(v))
        print(json.dumps(v.vs_parent, indent=1))
    elif a.cmd == "run":
        focus = Path(a.focus).read_text() if a.focus else ""
        until = None
        if a.until:
            from datetime import datetime

            until = datetime.fromisoformat(a.until).replace(tzinfo=UTC).timestamp()
        run(ws, a.tries, gov, focus, a.effort, a.model, until)
    elif a.cmd == "usage":
        print(gov.summary())
        print(gov.check())
    else:
        for v in sorted(ws.versions().values(), key=lambda v: v.created):
            print(report(v))
        b = ws.best()
        if b:
            print("best:", b.vid, json.dumps(core.breakdown(ws.scores(b.vid))))


if __name__ == "__main__":
    sys.exit(main())
