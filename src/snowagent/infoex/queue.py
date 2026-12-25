"""Several InfoEx tests in one vault opening (ADR-835): ``snowagent-infoex run-all``.

The owner opens the vault once and starts one command. It checks everything first, runs the tests in ``run.json`` one after
the other, copies out the trained settings of the finished trainings, and closes the vault. A test that stops with an error
does not hold up the next one. Ctrl-C stops the whole run in the same tidy way, and the same command carries on later.

A test is a function of a ``Context``. It may write only to ``ctx.out`` (in the vault), says progress only through
``ctx.say``, and returns the place of its answer in the vault, or None. ``leaves`` states what may come out:
"settings" (model settings, through ``clean``) or "nothing" (the owner reads the answer in the vault).
"""

from __future__ import annotations

import json
import math
import os
import secrets
import signal
import subprocess
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

import pandas as pd

from snowagent.infoex import guard, sides, storms
from snowagent.infoex import train as T
from snowagent.infoex.guard import Stopped, Vault, VaultError
from snowagent.infoex.settings import Settings

PLAN_FILE = "run.json"
STATUS_DIR = "run-all"
FINISHED = "finished.json"  # in the training's folder under STATUS_DIR: which trainings are whole, and where they are
DIGITS = 3  # figures kept of each trained setting that leaves the vault
WHAT = "Trained snowpack model settings. No InfoEx record, score or count is in this file."


@dataclass
class Context:
    vault: Vault
    settings: Settings
    data: dict[str, pd.DataFrame]  # records past the fatality list; never passed to a worker process
    inputs: str                    # name for these files, places and exclusions: results of others are not mixed in
    pack: Path                     # training pack (public)
    files: Path                    # folder of run.json and the other public files
    opts: dict                     # this test's entry in run.json
    workers: int
    say: Callable[[str], None]
    out: Path                      # this test's folder in the vault
    settings_out: dict[str, dict] = field(default_factory=dict)  # finished trainings, for the export

    def file(self, name: str) -> Path:
        return self.files / self.opts[name]


@dataclass(frozen=True)
class Test:
    title: str
    leaves: str  # "settings" or "nothing"
    run: Callable[[Context], Path | None]
    check: Callable[[Path, Path, dict], None]  # (pack, files, opts): raises VaultError before anything is started


# ------------------------------------------------------------------------------------------------------- the trainings

def _finished(f: Path, rounds: int) -> dict | None:
    if not f.is_file():
        return None
    st = json.loads(f.read_text())
    return st if st["round"] >= rounds else None


def _training_folder(ctx: Context, pool, pack: dict, spec) -> Path:
    """Where these trainings are kept: with the ones of the first training, unless the model code has changed since. The
    test is the pit score of one stored start, which must come out the same."""
    base = ctx.vault.root / "training"
    name = T.pack_id(ctx.pack)
    for f in sorted(base.glob(f"{name}-*/*.json")):
        group = f.name.split("-")[0]
        if "-code-" in f.parent.name or group not in pack["groups"]:
            continue
        now, = T.pit_scores(pool, pack, group, [T._plain(T.start_genome(ctx.pack, group, spec))])
        if abs(now - json.loads(f.read_text())["start_pit"]) > 1e-6:
            from snowagent.lab.training.cache import code_hash

            ctx.say("The model code has changed since the first training, so nothing of it is reused.")
            return base / f"{name}-{ctx.inputs}-code-{code_hash()[:8]}"
        break
    return base / f"{name}-{ctx.inputs}"


HIDDEN = "h"  # start label of the trainings whose random draws are known to the vault only


def hidden_start(folder: Path) -> int:
    """A random start drawn once in the vault and kept there: never printed, never exported. With a public start, anyone
    could replay every version a training tried and see which ones the records chose."""
    f = folder / "hidden-start"
    if not f.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        f.write_text(str(secrets.randbits(128)))
    return int(f.read_text())


def _reuse_pits_only(folder: Path, name: str, rounds: int) -> None:
    """A finished pits-only training does not depend on the records, so one kept under other records counts too."""
    code = folder.name.partition("-code-")[2]
    if (folder / name).is_file():
        return
    for f in sorted(folder.parent.glob(f"{folder.name.split('-')[0]}-*/{name}")):
        if f.parent.name.partition("-code-")[2] == code and (st := _finished(f, rounds)):
            T._save(folder / name, st)
            return


def _train_check(pack: Path, files: Path, opts: dict) -> None:
    T.load_pack(pack)
    if not opts.get("sides"):
        raise VaultError(f"{PLAN_FILE}: the training has no sides.")
    if not _may_leave(opts) <= set(opts["sides"]):
        raise VaultError(f"{PLAN_FILE} exports a side that is not trained.")
    for k in opts["sides"]:
        sd = sides.side(k)
        for ref in (sd.observe, sd.score, sd.prepare):
            if ref:
                sides.load(ref)


def run_training(ctx: Context) -> None:
    """Every side in ``sides`` over every start, one side after the other, so that a short night still finishes some."""
    pack = T.load_pack(ctx.pack)
    rounds = pack["rounds"]
    todo = [sides.side(k) for k in ctx.opts["sides"]]
    may_leave = _may_leave(ctx.opts)
    hidden = ctx.opts.get("hidden_start", True)
    # idea 64: more than one random start for every side, the second only after every side has had its first
    starts = [HIDDEN + (str(i) if i > 1 else "") for i in range(1, int(ctx.opts.get("starts", 1)) + 1)] if hidden else pack["seeds"]
    runs = [(sd, g, s) for s in starts for sd in todo for g in sorted(pack["groups"])]
    spec = T._spec(ctx.pack, pack["free"])
    seen: dict[str, T.Observed] = {}
    unusable: set[str] = set()
    folder = None
    pool = ProcessPoolExecutor(ctx.workers, initializer=T._worker, initargs=(str(ctx.pack),))
    try:
        folder = _training_folder(ctx, pool, pack, spec)
        secret = hidden_start(ctx.vault.root / "training") if hidden else None
        seeds = {s: secret + i if hidden else s for i, s in enumerate(starts)}
        for i, (sd, g, s) in enumerate(runs, 1):
            name = T._name(g, s, sd.key)
            f = folder / f"{name}.json"
            if sd.observe is None:
                _reuse_pits_only(folder, f.name, rounds)
            st = _finished(f, rounds)
            if st is None and sd.key not in unusable:
                try:
                    if sd.observe and sd.observe not in seen:
                        seen[sd.observe] = sides.load(sd.observe)(ctx.data, ctx.settings)
                    obs = sides.records_for(sd, seen[sd.observe], pack, g, seeds[s] if hidden else 835) if sd.observe else None
                    ctx.say(f"  training {i} of {len(runs)}: {sd.title}")
                    if sd.prepare:
                        start = T.start_runs(pool, pack, g, T._plain(T.start_genome(ctx.pack, g, spec)))
                        obs = sides.load(sd.prepare)(obs, start)
                    st = T.train_one(pool, ctx.pack, pack, g, seeds[s], sd.key, obs, f, lambda m: ctx.say("  " + m),
                                     sides.load(sd.score), sd.weight, sd.way)
                except Stopped:
                    raise
                except VaultError as e:  # a side that cannot use these records does not hold up the others
                    unusable.add(sd.key)
                    ctx.say(f"  left out: {sd.title}. {e}")
            elif st:
                ctx.say(f"  training {i} of {len(runs)}: already finished")
            if st:
                ctx.settings_out[name] = clean(st["pool"][0]["g"], ctx.pack, g, pack, spec, ctx.opts.get("digits", DIGITS))
    except KeyboardInterrupt:
        raise Stopped("Stopped.") from None
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        # an unfinished side is not read, so it does not leave the vault
        whole = {(sd.key, str(s)) for sd in todo for s in starts
                 if all(T._name(g, s, sd.key) in ctx.settings_out for g in pack["groups"])}
        for k in [k for k in ctx.settings_out if (k.split("-")[2], k.split("-")[1]) not in whole]:
            del ctx.settings_out[k]
        if folder:  # for `run-export`, which has no records to work the folder's name out from
            T._save(ctx.out / FINISHED, {"folder": folder.name, "pack": T.pack_id(ctx.pack), "runs": sorted(ctx.settings_out)})
        stay = sorted({k.split("-")[2] for k in ctx.settings_out} - may_leave)
        if stay:
            ctx.say(f"  finished, and kept in the vault: {', '.join(stay)}")
        for k in [k for k in ctx.settings_out if k.split("-")[2] in stay]:
            del ctx.settings_out[k]


def _may_leave(opts: dict) -> set[str]:
    """Sides whose settings are copied out: those under "export", or else all but the controls. Every export on the same
    records gives away a little more about them, so the rest wait in the vault until the owner asks for one."""
    return set(opts.get("export", [k for k in opts["sides"] if not sides.side(k).control]))


def export_sides(root: Path, pack: Path, keys: list[str], digits: int = DIGITS) -> dict[str, dict]:
    """Settings of the named finished sides of the last run, through the same gate."""
    f = root / STATUS_DIR / "train" / FINISHED
    if not f.is_file():
        raise VaultError("No finished training of `run-all` in this vault yet.")
    done = json.loads(f.read_text())
    p = T.load_pack(pack)
    if done["pack"] != T.pack_id(pack):
        raise VaultError("The last run used another training pack.")
    spec, out = T._spec(pack, p["free"]), {}
    for key in keys:
        names = [n for n in done["runs"] if n.split("-")[2] == key]
        if not names:
            raise VaultError(f"No finished side called {key} in the last run.")
        for n in names:
            st = json.loads((root / "training" / done["folder"] / f"{n}.json").read_text())
            out[n] = clean(st["pool"][0]["g"], pack, n.split("-")[0], p, spec, digits)
    return out


def add_to_export(file: Path, pack: Path, runs: dict[str, dict]) -> None:
    old = json.loads(file.read_text()) if file.is_file() else {}
    before = old.get("runs", {}) if old.get("pack") == T.pack_id(pack) else {}
    T._save(file, {"what": WHAT, "pack": T.pack_id(pack), "runs": before | runs})


def _round(v, digits: int):
    return float(f"{v:.{digits}g}") if isinstance(v, float) and math.isfinite(v) else v


def clean(genome: dict, folder: Path, group: str, pack: dict, spec, digits: int = DIGITS) -> dict:
    """The gate for what leaves the vault: a known set of settings, each a plain value the model accepts, only the trained
    ones different from the stored start, and those rounded, so that they say less about the records."""
    from snowagent.lab.genome import make_genome

    genes = {k: _round(v, digits) if k in pack["free"] else v for k, v in genome["genes"].items()}
    out = {"schema_version": genome["schema_version"], "family": genome["family"], "genes": genes}
    start = T.start_genome(folder, group, spec)
    ok = set(out["genes"]) == set(start.genes) and T._plain(make_genome(out["family"], out["genes"], spec)) == out
    ok = ok and all(isinstance(v, int | float | str | bool) for v in out["genes"].values())
    if not ok or any(out["genes"][k] != v for k, v in start.genes.items() if k not in pack["free"]):
        raise VaultError("The trained settings did not pass the check on what may leave the vault, so none were copied out.")
    return out


# ------------------------------------------------------------------------------------------- the stored models' ranking

def _bank_check(pack: Path, files: Path, opts: dict) -> None:
    from snowagent.infoex import bank

    T.load_pack(pack)
    bank.load_models(files / opts.get("models", ""))


def run_bank(ctx: Context) -> Path:
    from snowagent.infoex import bank

    obs = T.observed(ctx.data, ctx.settings, join=True)
    if not obs.layers and not obs.depth:
        raise VaultError("No record in the open winters could be matched to a plot.")
    base = ctx.vault.root / "bank" / T.pack_id(ctx.pack)  # as the `bank` command, so either carries on the other's work
    return bank.answer(ctx.pack, ctx.file("models"), obs, base / "runs", base / ctx.inputs, ctx.workers, lambda m: ctx.say("  " + m))


def _pieces_check(pack: Path, files: Path, opts: dict) -> None:
    from snowagent.infoex import pieces

    pieces.load(files / pieces.FILE)


def run_pieces(ctx: Context) -> Path:
    from snowagent.infoex import pieces

    return pieces.run(replace(ctx, pack=ctx.files, say=lambda m: ctx.say("  " + m)))


TESTS = {
    "pieces": Test("do your records favour the freeze pieces?", "nothing", run_pieces, _pieces_check),
    "bank": Test("do models that fit your records also fit hidden pits?", "nothing", run_bank, _bank_check),
    "storms": Test("when a layer sits at the wrong depth, is new snow or settling to blame?", "nothing", storms.run, storms.check),
    "train": Test("train with your records in different ways", "settings", run_training, _train_check),
}


# ------------------------------------------------------------------------------------------------------------- the run

def load_plan(files: Path, pack: Path) -> list[dict]:
    """The tests to run, each checked now: a missing file should show up before the owner goes to bed."""
    f = files / PLAN_FILE
    if not f.is_file():
        raise VaultError(f"No {PLAN_FILE} in {files}.")
    plan = json.loads(f.read_text())
    if plan.get("format") != 1 or not plan.get("tests"):
        raise VaultError(f"This {PLAN_FILE} is for another version of the tools. Update them first.")
    for t in plan["tests"]:
        if t.get("test") not in TESTS:
            raise VaultError(f"{PLAN_FILE} names a test this copy of the tools doesn't have. Update the tools first.")
        TESTS[t["test"]].check(pack, files, t)
    return plan["tests"]


def quiet_say(echo: Callable[[str], None]) -> Callable[[str], None]:
    """Printing must not stop the run when the Terminal window has gone."""
    def say(msg: str) -> None:
        try:
            echo(msg)
        except OSError:
            pass
    return say


def run_all(ctx_of: Callable[[dict, Path], Context], plan: list[dict], root: Path, pack: Path, export_to: Path,
            say: Callable[[str], None]) -> list[dict]:
    """Runs the plan; returns one line per test (kept in the vault too). Settings are copied out after every test."""
    status, runs = [], {}
    for i, opts in enumerate(plan, 1):
        t = TESTS[opts["test"]]
        say(f"Test {i} of {len(plan)}: {t.title}")
        t0, row = time.time(), {"test": opts["test"], "title": t.title, "leaves": t.leaves, "answer": None}
        ctx = None
        try:
            ctx = ctx_of(opts, root / STATUS_DIR / opts["test"])
            place = t.run(ctx)
            row |= {"status": "finished", "answer": str(place.relative_to(root)) if place else None}
        except (Stopped, KeyboardInterrupt):
            row["status"] = "stopped"
        except VaultError as e:
            row["status"] = "not finished"
            say(f"  This test could not finish. {e}")
        except Exception as e:  # its message could quote a record: the type only
            row["status"] = "not finished"
            say(f"  This test stopped with an unexpected {type(e).__name__}. The next one goes on.")
        row["minutes"] = round((time.time() - t0) / 60, 1)
        status.append(row)
        if ctx and t.leaves == "settings" and ctx.settings_out:
            runs |= ctx.settings_out
            T._save(export_to, {"what": WHAT, "pack": T.pack_id(pack), "runs": runs})
        T._save(root / STATUS_DIR / "last.json", {"tests": status})
        say(f"  {row['status']} after {row['minutes']:.0f} min")
        if row["status"] == "stopped":
            break
    return status


def answers(root: Path) -> list[tuple[str, str]]:
    """(title, text) of the last run's answers that stay in the vault."""
    f = root / STATUS_DIR / "last.json"
    if not f.is_file():
        raise VaultError("No finished run in this vault yet.")
    return [(t["title"], (root / t["answer"]).read_text()) for t in json.loads(f.read_text())["tests"]
            if t["answer"] and (root / t["answer"]).is_file()]


def close_vault(vault: Vault, say: Callable[[str], None], tries: int = 5, wait: float = 5.0) -> bool:
    """Unmount the vault's disk image. Never forced: a forced close could damage it."""
    if vault.fake:
        say("This is a sample vault, so there is nothing to close.")
        return True
    mount = guard._mount_point(vault.root)
    if guard._image_of(mount, None) is None:
        say("THE VAULT IS STILL OPEN: it is not on a disk image this command can close. Close it yourself.")
        return False
    os.chdir(Path.home())  # a program standing in the vault would keep it open
    for i in range(tries):
        if subprocess.run(["hdiutil", "detach", str(mount)], capture_output=True).returncode == 0:
            say("The vault is closed.")
            return True
        if i < tries - 1:
            time.sleep(wait)
    say("THE VAULT IS STILL OPEN: another window or program is using it. Close those, then run:\n"
        f"  snowagent-infoex vault close {mount}")
    return False


def hangup_as_ctrl_c() -> None:
    """Closing the Terminal window ends the run as Ctrl-C does, so the vault is closed as well."""
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, signal.default_int_handler)
