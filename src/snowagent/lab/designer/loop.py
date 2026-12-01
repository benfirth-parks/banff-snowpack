"""The unattended designer loop and the hand-pilot commands (ADR-174).

  python -m snowagent.lab.designer.loop init   --work W --genome G.json       # score the starting rules (v000)
  python -m snowagent.lab.designer.loop try    --work W --parent v000 --vid v001 --idea "..." --files F.py ...
  python -m snowagent.lab.designer.loop run    --work W --tries 20 --budget-usd 10   # Claude proposes (needs key)
  python -m snowagent.lab.designer.loop status --work W

``try`` is the hand pilot: a version written by hand (or by this repository's Claude Code thread) goes through the
same scoring and accept rule as one the API proposes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from snowagent.lab.designer import core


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
        f"check {c.get('check_gain')} {v.seconds}s ${v.cost_usd:.2f} :: {v.idea[:90]}"
    )


def run(ws: core.Workspace, tries: int, budget: float, focus: str, effort: str) -> None:
    from snowagent.lab.designer import proposer

    spent = sum(v.cost_usd for v in ws.versions().values())
    n = len(ws.versions())
    for _ in range(tries):
        if spent >= budget:
            print(f"budget reached: ${spent:.2f}")
            return
        parent = ws.best()
        files = ws.files(parent.vid)
        bd = core.breakdown(ws.scores(parent.vid))
        note, prop, edited = "", None, None
        for _attempt in range(2):
            prop = proposer.propose(files, bd, history(ws), focus, effort, note)
            spent += prop.cost_usd
            try:
                edited = proposer.apply_edits(files, prop.edits)
                break
            except ValueError as exc:
                note = str(exc)
        vid = f"v{n:03d}"
        n += 1
        if not edited:
            v = ws.create(vid, parent.vid, prop.idea, {}, "claude", prop.cost_usd)
            v.status, v.error = "failed", f"edits did not apply: {note}"
            ws.record(v)
            print(report(v), flush=True)
            continue
        ws.create(
            vid,
            parent.vid,
            f"{prop.idea}\n\n{prop.rationale}",
            edited,
            "claude",
            prop.cost_usd,
        )
        v = ws.score(vid)
        if v.status == "scored":
            v = ws.decide(vid)
        print(report(v), flush=True)
    print(f"spent ${spent:.2f}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["init", "try", "run", "status"])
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
    ap.add_argument("--budget-usd", type=float, default=10.0)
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
    ws = core.Workspace(work, work / "genome.json", workers=a.workers)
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
        run(ws, a.tries, a.budget_usd, focus, a.effort)
    else:
        for v in sorted(ws.versions().values(), key=lambda v: v.created):
            print(report(v))
        b = ws.best()
        if b:
            print("best:", b.vid, json.dumps(core.breakdown(ws.scores(b.vid))))


if __name__ == "__main__":
    sys.exit(main())
