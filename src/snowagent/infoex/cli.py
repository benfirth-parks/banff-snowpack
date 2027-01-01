"""``snowagent-infoex``: InfoEx local-only checks (ADR-280). Run it yourself, in your own terminal.

    snowagent-infoex vault create ~/InfoEx.sparsebundle   # once: an encrypted disk image (macOS asks a password)
    snowagent-infoex vault open ~/InfoEx.sparsebundle     # mounts it at /Volumes/InfoEx
    snowagent-infoex vault init /Volumes/InfoEx           # once: folders and settings.yaml inside it
    (put the InfoEx CSV exports in /Volumes/InfoEx/incoming/)
    snowagent-infoex check /Volumes/InfoEx                # which tables were recognised (headings only)
    snowagent-infoex score /Volumes/InfoEx                # results written inside the vault, nothing shown
    snowagent-infoex score /Volumes/InfoEx --show         # ... and the summary printed on your screen
    snowagent-infoex bank /Volumes/InfoEx --pack PACK --models FILE   # do the records rank models as hidden pits do?
    snowagent-infoex run-all /Volumes/InfoEx              # every queued test in one go, then closes the vault
    snowagent-infoex answers /Volumes/InfoEx              # reads you the answers that stayed in the vault
    snowagent-infoex run-export /Volumes/InfoEx Fx        # later: copies out one more finished side's settings
    snowagent-infoex pieces /Volumes/InfoEx --versions FILE           # do the records favour the freeze pieces?
    snowagent-infoex instability /Volumes/InfoEx --show   # does the instability measure learn from your avalanche days?
    snowagent-infoex reports /Volumes/InfoEx              # private reports: wrong depths, worst winters, missed layers
    snowagent-infoex patterns /Volumes/InfoEx             # which mistakes from a fixed list does the model keep repeating?
    snowagent-infoex second-judge /Volumes/InfoEx --show  # from 1 July 2027: did the measure pick out the winter's avalanche days?
    snowagent-infoex second-judge /Volumes/InfoEx --earlier --show   # the same for 2022-23 to 2025-26, open now
    snowagent-infoex sk38-evolve /Volumes/InfoEx --show   # once: can SK38-CCL be evolved to pick out the recorded avalanche days?
    snowagent-infoex ratings /Volumes/InfoEx --columns    # which hazard rating columns would be read (names and counts only)
    snowagent-infoex ratings /Volumes/InfoEx --show       # once: do our readings follow your own hazard ratings, beside weather?
    snowagent-infoex vault close /Volumes/InfoEx          # unmount when done

``make-samples`` writes an invented sample vault to try every step without real data.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import numpy as np
import typer

from snowagent.infoex import (
    TOOL_VERSION,
    exclude,
    formats,
    guard,
    layerlink,
    model,
    plotlike,
    report,
    samples,
    settings,
    terms,
)
from snowagent.infoex import checks as C
from snowagent.infoex.download import count_names, location_names

app = typer.Typer(add_completion=False, help=__doc__, no_args_is_help=True, pretty_exceptions_enable=False)
vault_app = typer.Typer(add_completion=False, help="Create, open, set up and close the encrypted vault.",
                        no_args_is_help=True)
app.add_typer(vault_app, name="vault")


def _fail(msg: str) -> None:
    typer.echo(msg, err=True)
    raise typer.Exit(2)


def _open(path: Path) -> guard.Vault:
    try:
        return guard.open_vault(path)
    except guard.VaultError as e:
        _fail(str(e))
        raise


def _settings(v: guard.Vault) -> settings.Settings:
    try:
        return settings.load(v.settings_file)
    except guard.VaultError as e:
        _fail(str(e))
        raise


def _mac() -> None:
    if platform.system() != "Darwin":
        _fail("This step uses macOS disk images. On other systems, make an encrypted folder yourself.")


@vault_app.command("create")
def vault_create(image: Annotated[Path, typer.Argument(help="Disk image to create, e.g. ~/InfoEx.sparsebundle")],
                 size: Annotated[str, typer.Option(help="Largest size the image may grow to")] = "4g") -> None:
    """Create an AES-256 encrypted disk image. macOS asks you for its password (keep it out of any AI chat)."""
    _mac()
    image = image.expanduser()
    probs = guard.path_problems(image)
    if probs:
        _fail("Choose another place for the image: " + "; ".join(probs) + ".")
    subprocess.run(["hdiutil", "create", "-size", size, "-fs", "APFS", "-encryption", "AES-256", "-type",
                    "SPARSEBUNDLE", "-volname", "InfoEx", str(image)], check=True)
    typer.echo(f"Created {image}. Next: snowagent-infoex vault open {image}")


@vault_app.command("open")
def vault_open(image: Path) -> None:
    """Mount the encrypted image (macOS asks for its password). It appears at /Volumes/InfoEx."""
    _mac()
    subprocess.run(["hdiutil", "attach", str(image.expanduser())], check=True)


@vault_app.command("close")
def vault_close(mount: Annotated[Path, typer.Argument()] = Path("/Volumes/InfoEx")) -> None:
    """Unmount the vault, so nothing on the computer can read it until it is opened again."""
    _mac()
    subprocess.run(["hdiutil", "detach", str(mount)], check=True)


@vault_app.command("init")
def vault_init(path: Path) -> None:
    """Set up a vault folder for real records: marker, incoming/, results/, settings.yaml."""
    path = path.expanduser()
    if (path / guard.MARKER).exists():
        _fail(f"{path} is already a vault.")
    path.mkdir(parents=True, exist_ok=True)
    (path / guard.MARKER).write_text(json.dumps({"kind": "real"}) + "\n")
    for d in ("incoming", "results"):
        (path / d).mkdir(exist_ok=True)
    if not (path / "settings.yaml").exists():
        (path / "settings.yaml").write_text(settings.TEMPLATE)
    _open(path)  # runs every check now, so a bad place is reported at once
    typer.echo(f"Vault ready. Put InfoEx CSV exports in {path / 'incoming'} and edit {path / 'settings.yaml'}.")


@app.command("make-samples")
def make_samples(out: Annotated[Path, typer.Argument(help="Folder for the invented sample vault")]) -> None:
    """Write an invented sample vault (no real data) to try the tools on."""
    if (out / guard.MARKER).exists() and guard.read_marker(out) == "real":
        _fail("That folder is a real vault.")
    samples.make(out.expanduser())
    typer.echo(f"Sample vault written to {out}. Try: snowagent-infoex score {out} --show")


@app.command("check")
def check(path: Path) -> None:
    """Which table each CSV was read as, how many rows, and any headings not used. Shows no record content."""
    v = _open(path)
    st = _settings(v)
    try:
        tables = formats.read_folder(v.incoming, v.fake, st.columns)
    except guard.VaultError as e:
        _fail(str(e))
    downloads = [t for t in tables if t.frame.empty or "rec" in t.frame]
    if downloads:
        _say_download(downloads, st)
    for t in [t for t in tables if t not in downloads]:
        typer.echo(f"{t.file}: read as {t.kind}, {len(t.frame)} rows")
        if t.unknown_headings:
            typer.echo(f"  headings not used (skipped): {', '.join(t.unknown_headings)}")
        for f, n in t.bad_cells.items():
            typer.echo(f"  {n} cells in field '{f}' could not be read")
    if tables:
        try:
            data, counts, undated = exclude.apply(formats.combine(tables), st)
        except guard.VaultError as e:
            _fail(str(e))
        _say_exclusions(counts, undated)
        _say_joined(data)
    if not tables:
        typer.echo(f"No CSV files in {v.incoming}.")


def _say_joined(data: dict) -> None:
    """How many layers of the layer table have a date now, as counts only."""
    n = layerlink.join(data["pwl"])[1] if "pwl" in data else {"layers": 0}
    if n["layers"]:
        typer.echo(f"Layer table: {n['layers']} layers. Dated by their own name: {n['own']}. Joined to a dated name by ID: "
                   f"{n['ID']}, by the days they were in use: {n['days']}. Left without a date: {n['none']}.")


def _say_download(tables: list[formats.Table], st: settings.Settings) -> None:
    """What was understood in InfoEx's own download, as counts and shares only."""
    typer.echo(f"InfoEx download files read: {len({t.file for t in tables})}")
    joined = formats.combine(tables)
    for kind, df in joined.items():
        parts = [t for t in tables if t.kind == kind]
        n = sum(len(t.frame) for t in parts)
        typer.echo(f"{kind}: {len(df)} rows" + (f" ({n - len(df)} repeats across files dropped)" if n > len(df) else ""))
        for label, share in checks_of(kind, df, st):
            typer.echo(f"  {label}: {'none filled in' if share is None else f'{share:.0%} understood'}")
    bad: dict[tuple[str, str], int] = {}
    for t in tables:
        for f, k in t.bad_cells.items():
            bad[(t.kind, f)] = bad.get((t.kind, f), 0) + k
    for (kind, f), k in bad.items():
        typer.echo(f"  {kind}: {k} not readable in '{f}' (repeats counted)")
    shapes: dict[str, dict[str, int]] = {}
    for t in tables:
        for col, c in t.shapes.items():
            have = shapes.setdefault(col, {})
            for k, n in c.items():
                have[k] = have.get(k, 0) + n
    typer.echo("How the layer and test columns are filled in (counts only, repeats counted):")
    for col, c in shapes.items():
        rest = ", ".join(f"{n} {k}" for k, n in c.items() if k not in ("records", "filled") and n)
        typer.echo(f"  {col}: {c['filled']} filled in, {c['records']} records" + (f" ({rest})" if rest else ""))


def checks_of(kind: str, df, st: settings.Settings) -> list[tuple[str, float | None]]:
    """(field, share of its filled-in cells the checks can use) for the fields that matter; None when all are blank."""
    def share(col, ok):
        cells = [] if col not in df else [v for v in df[col] if not exclude._blank(v)]
        return None if not cells else sum(bool(ok(v)) for v in cells) / len(cells)

    placed = ("place matched to a plot", share("location", lambda v: any(n in st.locations for n in location_names(v))))
    if kind == "avalanche":
        return [placed, ("character", share("character", terms.known_character))]
    if kind == "test":
        return [placed, ("depth found in the test", None if df.empty else float(df["depth_cm"].notna().mean()))]
    if kind == "weather":
        return [placed]
    if kind == "pwl":
        if "mention" in df:  # layers named in other tables are listed with the columns below
            df = df[df["mention"].isna()]
        return [("burial date in the layer name", share("layer_name", lambda v: terms.date_in_name(v, "2000-2001"))),
                ("layer type", share("grain", terms.grain_family))]
    if kind == plotlike.KIND:
        return [("how widespread", share("distribution", lambda v: re.search("isolated|specific|widespread", str(v), re.I))),
                ("aspects at treeline", share("treeline", plotlike.aspects))]
    if kind == "hazard":
        named = df[df["problem"].notna()]
        return [("problem type", share("problem", terms.known_character)),
                ("sensitivity and distribution", float(named["likelihood_rank"].notna().mean()) if len(named) else None)]
    return []


@app.command("locations")
def locations(path: Path) -> None:
    """List the place names in your files in <vault>/locations.yaml, for you to match to plots. Prints no names."""
    v = _open(path)
    st = _settings(v)
    try:
        tables = formats.read_folder(v.incoming, v.fake, st.columns)
        data = formats.combine(tables)
        exclude.require_list(st)
        cells = [c for k in ("avalanche", "test", "weather", "profile") if k in data and "location" in data[k]
                 for c in data[k]["location"].dropna()]
        names = count_names(cells)
        settings.write_locations(v.root, names)
    except guard.VaultError as e:
        _fail(str(e))
    typer.echo(f"{len(names)} place names listed in {v.root / settings.LOCATIONS_FILE}. Open it, write a plot after the "
               "places that stand for one, and save.")


def _say_exclusions(counts: list[int], undated: int) -> None:
    """Entry numbers and counts for the owner's own screen: no dates or places."""
    for i, n in enumerate(counts, 1):
        typer.echo(f"Fatality exclusion entry {i}: {n} records left out"
                   + ("" if n else " (check its dates and place, unless you already removed those records)"))
    if not counts:
        typer.echo("Fatality exclusion list: empty, nothing left out")
    if undated:
        typer.echo(f"  {undated} records without a readable date left out (they cannot be checked against the list)")


def _inputs(tables: list[formats.Table], folder: Path) -> dict:
    return {"files": [{"file": t.file, "kind": t.kind, "rows": len(t.frame),
                       "sha256": hashlib.sha256((folder / t.file).read_bytes()).hexdigest()
                       if (folder / t.file).exists() else None} for t in tables]}


@app.command("score")
def score(path: Path,
          show: Annotated[bool, typer.Option("--show", help="Also print the summary on this screen")] = False,
          model_dir: Annotated[Path | None, typer.Option(help="Model files folder (default: settings, then the "
                                                         "repository's web/research-data)")] = None) -> None:
    """Check the model against the vault's records. Results go to <vault>/results/<time>/ and nowhere else."""
    v = _open(path)
    st = _settings(v)
    try:
        tables = formats.read_folder(v.incoming, v.fake, st.columns)
        data, counts, undated = exclude.apply(formats.combine(tables), st)
    except guard.VaultError as e:
        _fail(str(e))
    _say_exclusions(counts, undated)
    mdir = model_dir or (Path(st.model_dir).expanduser() if st.model_dir else guard.repo_root() / "web" / "research-data")
    md = model.load(mdir, st.plots)
    if not md.trackers:
        _fail(f"No model weak layer files in {mdir / 'weak_layers'}.")
    summary, details = {}, {}
    for kind, fn in C.CHECKS.items():
        if kind in data:
            try:
                summary[kind], details[kind] = fn(data[kind], md, st)
            except Exception as e:  # never print a message that could quote a record
                _fail(f"The {kind} check stopped ({type(e).__name__}). No results were written.")
    out = report.write_results(v.results, summary, details, _inputs(tables, v.incoming), md.traceability, st)
    typer.echo(f"Done. Results are in {out} (summary.md). Nothing about them is shown here"
               + (":" if show else "; add --show to print the summary on this screen."))
    if show:
        typer.echo((out / "summary.md").read_text())


Pack = Annotated[Path, typer.Option("--pack", help="the unzipped training pack")]


def _records(v: guard.Vault, pack: Path):
    """(settings, records past the fatality list, name of these inputs, exclusion counts)."""
    from snowagent.infoex import train as T

    st = _settings(v)
    try:
        T.load_pack(pack)
        tables = formats.read_folder(v.incoming, v.fake, st.columns)
        data, counts, undated = exclude.apply(formats.combine(tables), st)
    except guard.VaultError as e:
        _fail(str(e))
    # assessment rows repeat what is in the problem tables: leaving them out keeps the names of trainings already done
    files = sorted(x["sha256"] or "" for x in _inputs([t for t in tables if t.kind != plotlike.KIND], v.incoming)["files"])
    keep = st.model_dump(mode="json", include={"plots", "region_wide_plots", "locations", "matching", "first_season", "last_season"})
    name = hashlib.sha256(json.dumps([files, keep, exclude.list_hash(st)], sort_keys=True).encode()).hexdigest()[:12]
    return st, data, name, counts, undated


def _training(path: Path, pack: Path, need_data: bool = True, join: bool = False):
    """(vault, records for training or None, this training's folder name)."""
    from snowagent.infoex import train as T

    v = _open(path)
    st, data, name, counts, undated = _records(v, pack)
    return v, (T.observed(data, st, join) if need_data else None), name, counts, undated


@app.command("train")
def train(path: Path, pack: Pack,
          workers: Annotated[int, typer.Option(help="model runs at a time (default: all cores but two)")] = 0) -> None:
    """Train the snowpack model against the pits and the vault's records. Every score stays in <vault>/training/."""
    from snowagent.infoex import train as T

    pack = pack.expanduser()
    v, obs, name, counts, undated = _training(path, pack)
    _say_exclusions(counts, undated)
    if not obs.layers and not obs.depth:
        _fail("No dated weak layer or snow depth in the open winters could be matched to a plot. Run `check` first.")
    typer.echo(f"Records used: weak layers in {len({s for _, s in obs.layers})} winters, snow depth in "
               f"{len({s for _, s in obs.depth})}. 2023-24 onward is left out.")
    try:
        T.run(pack, v.root, obs, name, workers or max(1, (os.cpu_count() or 4) - 2), typer.echo)
    except guard.VaultError as e:
        _fail(str(e))
    typer.echo("Training finished. Next: snowagent-infoex train-export (the settings only).")


@app.command("train-export")
def train_export(path: Path, pack: Pack,
                 out: Annotated[Path, typer.Option("--out", help="file for the settings, outside the vault")]) -> None:
    """Copy out the trained model settings only: no record, score or count."""
    from snowagent.infoex import train as T

    pack, out = pack.expanduser(), out.expanduser()
    v, _, name, _, _ = _training(path, pack, need_data=False)
    try:
        res = T.export(v.root / "training" / f"{T.pack_id(pack)}-{name}", pack)
    except guard.VaultError as e:
        _fail(str(e))
    out.write_text(json.dumps(res, indent=1))
    typer.echo(f"{len(res['runs'])} sets of model settings written to {out}. It holds no InfoEx record, score or count.")


@app.command("bank")
def bank(path: Path, pack: Pack,
         models: Annotated[Path, typer.Option("--models", help="the models file (public)")],
         show: Annotated[bool, typer.Option("--show", help="Also print the answer on this screen")] = False,
         workers: Annotated[int, typer.Option(help="model runs at a time (default: all cores but two)")] = 0) -> None:
    """Do stored models that fit the records better also score better on hidden pits? The answer stays in <vault>/bank/."""
    from snowagent.infoex import bank as B
    from snowagent.infoex import train as T

    pack, models = pack.expanduser(), models.expanduser()
    v, obs, name, counts, undated = _training(path, pack, join=True)
    _say_exclusions(counts, undated)
    if not obs.layers and not obs.depth:
        _fail("No dated weak layer or snow depth in the open winters could be matched to a plot. Run `check` first.")
    base = v.root / "bank" / T.pack_id(pack)
    try:
        out = B.answer(pack, models, obs, base / "runs", base / name, workers or max(1, (os.cpu_count() or 4) - 2), typer.echo)
    except guard.VaultError as e:
        _fail(str(e))
    typer.echo(f"Done. The answer is in {out}." + ("" if show else " Add --show to print it on this screen."))
    if show:
        typer.echo(out.read_text())


@app.command("run-all")
def run_all(path: Path,
            pack: Annotated[Path, typer.Option("--pack", help="the unzipped training pack")] = Path("~/infoex-training-pack"),
            files: Annotated[Path, typer.Option("--files", help="the unzipped folder with run.json")] = Path("~/infoex-run"),
            out: Annotated[Path, typer.Option("--out", help="file for the settings, outside the vault")] = Path("~/infoex-run-settings.json"),
            keep_open: Annotated[bool, typer.Option("--keep-open", help="do not close the vault at the end")] = False,
            only_check: Annotated[bool, typer.Option("--only-check", help="check that everything is ready, then stop")] = False,
            workers: Annotated[int, typer.Option(help="model runs at a time (default: all cores but two)")] = 0) -> None:
    """Run every queued test, copy out the trained settings, close the vault. Answers and scores stay in the vault."""
    from snowagent.infoex import queue as Q

    pack, files, out = (p.expanduser().resolve() for p in (pack, files, out))
    v, say = _open(path), Q.quiet_say(typer.echo)
    if guard._inside(out, v.root):
        _fail("Choose a place outside the vault for --out: the settings are the part you share.")
    try:
        plan = Q.load_plan(files, pack)
    except guard.VaultError as e:
        _fail(str(e))
    st, data, name, counts, undated = _records(v, pack)
    _say_exclusions(counts, undated)
    say(f"Everything is in place for {len(plan)} tests: " + "; ".join(Q.TESTS[t["test"]].title for t in plan))
    if only_check:
        say("Checked only: nothing was run, and the vault is still open.")
        return
    say("You can leave it now. Ctrl-C stops it tidily, and the same command carries on later.")
    n = workers or max(1, (os.cpu_count() or 4) - 2)

    def ctx_of(opts: dict, place: Path) -> Q.Context:
        return Q.Context(v, st, data, name, pack, files, opts, n, say, place)

    Q.hangup_as_ctrl_c()
    if out.is_file():
        out.replace(out.with_suffix(".old.json"))  # so that an earlier file is not taken for this run's
    try:
        status = Q.run_all(ctx_of, plan, v.root, pack, out, say)
    finally:
        if keep_open:
            say("The vault is still open, as you asked.")
        else:
            Q.close_vault(v, say)
    done = sum(t["status"] == "finished" for t in status)
    say(f"{done} of {len(plan)} tests finished." + (f" Settings to share: {out} (no record, score or count in it)."
        if out.is_file() else " No settings were copied out."))
    if any(t["answer"] for t in status):
        say("Some answers stayed in the vault for you alone: open it with every AI tool closed, then `snowagent-infoex answers`.")
    if done < len(plan):
        raise typer.Exit(1)


@app.command("run-export")
def run_export(path: Path, sides: Annotated[list[str], typer.Argument(help="sides to copy out, for example Fx")],
               pack: Annotated[Path, typer.Option("--pack", help="the unzipped training pack")] = Path("~/infoex-training-pack"),
               out: Annotated[Path, typer.Option("--out", help="file for the settings, outside the vault")] = Path("~/infoex-run-settings.json"),
               keep_open: Annotated[bool, typer.Option("--keep-open", help="do not close the vault at the end")] = False) -> None:
    """Add finished sides that `run-all` kept in the vault to the settings file, then close the vault."""
    from snowagent.infoex import queue as Q

    pack, out = pack.expanduser().resolve(), out.expanduser().resolve()
    v = _open(path)
    if guard._inside(out, v.root):
        _fail("Choose a place outside the vault for --out: the settings are the part you share.")
    try:
        runs = Q.export_sides(v.root, pack, sides)
        Q.add_to_export(out, pack, runs)
    except guard.VaultError as e:
        _fail(str(e))
    typer.echo(f"{len(runs)} sets of model settings added to {out} (no record, score or count in it).")
    if not keep_open:
        Q.close_vault(v, typer.echo)


@app.command("spring")
def spring(path: Path,
           model_file: Annotated[Path, typer.Option("--model", help="the frozen model's weak layers of the test winter (public)")],
           show: Annotated[bool, typer.Option("--show", help="Also print the answer on this screen")] = False) -> None:
    """After the season, once: do the frozen model's weak layers fit the 2026-27 records better than other winters'? Stays in <vault>/spring/."""
    from snowagent.infoex import spring as S

    v = _open(path)
    st = _settings(v)
    try:
        S.may_open(v.fake)
        out = S.existing(v.root)
        if out is None:
            data, counts, undated = exclude.apply(formats.combine(formats.read_folder(v.incoming, v.fake, st.columns)), st)
            _say_exclusions(counts, undated)
            out = S.answer(v.root, data, st, model_file.expanduser())
        else:
            typer.echo("This check is read once, and it has been. This is the same answer.")
    except guard.VaultError as e:
        _fail(str(e))
    typer.echo(f"Done. The answer is in {out}." + ("" if show else " Add --show to print it on this screen."))
    if show:
        typer.echo(out.read_text())


@app.command("second-judge")
def second_judge(path: Path,
                 earlier: Annotated[bool, typer.Option("--earlier", help="the four winters 2022-23 to 2025-26 instead (open now)")] = False,
                 file: Annotated[Path | None, typer.Option("--file", help="the public readings file (default: in Downloads)")] = None,
                 show: Annotated[bool, typer.Option("--show", help="Also print the answer on this screen")] = False) -> None:
    """After the season, once: did the locked instability measure pick out the 2026-27 avalanche days? Stays in the vault."""
    from snowagent.infoex import second_judge as J
    from snowagent.infoex.spring import may_open

    v = _open(path)
    st = _settings(v)
    check = J.EARLIER if earlier else J.JULY
    file = file or Path(f"~/Downloads/infoex-{check.folder}.json")
    try:
        if not earlier:
            may_open(v.fake)
        exclude.require_list(st)
        out = J.existing(v.root, st, check)
        if out is None:
            data, counts, undated = exclude.apply(formats.combine(formats.read_folder(v.incoming, v.fake, st.columns)), st)
            _say_exclusions(counts, undated)
            out = J.answer(v.root, data, st, file.expanduser(), check)
        else:
            typer.echo("This check is read once, and it has been. This is the same answer.")
    except guard.VaultError as e:
        _fail(str(e))
    typer.echo(f"Done. The answer is in {out}." + ("" if show else " Add --show to print it on this screen."))
    if show:
        typer.echo(out.read_text())


@app.command("sk38-evolve")
def sk38_evolve(path: Path,
                file: Annotated[Path | None, typer.Option("--file", help="the public snow columns file (default: in Downloads)")] = None,
                workers: Annotated[int, typer.Option("--workers", help="processor cores to use")] = 4,
                show: Annotated[bool, typer.Option("--show", help="Also print the answer on this screen")] = False) -> None:
    """Once: can the SK38-CCL settings be evolved to pick out your recorded avalanche days? Answer and settings stay in the vault."""
    from snowagent.infoex import sk38_evolve as E

    v = _open(path)
    st = _settings(v)
    file = file or Path("~/Downloads/infoex-sk38-columns.npz")
    try:
        exclude.require_list(st)
        out = E.existing(v.root, st)
        if out is None:
            data, counts, undated = exclude.apply(formats.combine(formats.read_folder(v.incoming, v.fake, st.columns)), st)
            _say_exclusions(counts, undated)
            typer.echo("Evolving. This takes about half an hour; leave the window open.")
            out = E.answer(v.root, data, st, file.expanduser(), workers=max(1, workers))
        else:
            typer.echo("This is run once, and it has been. This is the same answer.")
    except guard.VaultError as e:
        _fail(str(e))
    typer.echo(f"Done. The answer is in {out}." + ("" if show else " Add --show to print it on this screen."))
    if show:
        typer.echo(out.read_text())


@app.command("ratings")
def ratings(path: Path,
            file: Annotated[Path | None, typer.Option("--file", help="the public readings file (default: in Downloads)")] = None,
            columns: Annotated[bool, typer.Option("--columns", help="Only say which rating columns would be read. No score is made.")] = False,
            show: Annotated[bool, typer.Option("--show", help="Also print the answer on this screen")] = False) -> None:
    """Once: do our instability readings follow your own hazard ratings, beside plain weather? The answer stays in the vault."""
    from snowagent.infoex import ratings as R

    v = _open(path)
    st = _settings(v)
    file = file or Path("~/Downloads/infoex-hazard-readings.npz")
    try:
        exclude.require_list(st)
        out = None if columns else R.existing(v.root, st)
        if out is None:
            tables = formats.read_folder(v.incoming, v.fake, st.columns)
            data, counts, undated = exclude.apply(formats.combine(tables), st)
            _say_exclusions(counts, undated)
            used = list(dict.fromkeys(h for t in tables for h in t.used))
            typer.echo("Rating and size columns read from InfoEx's download, by name: " + (", ".join(used) if used else "none found by name"))
            readings, _ = R.load(file.expanduser())
            ys = R.rated_days(data, readings.dates, st)
            for k, title in R.RULERS.items():
                typer.echo(f"  Days in the readings file with a value for the {title}: {int(np.isfinite(ys[k]).sum())}")
            if not np.isfinite(ys[R.LEAD]).any():
                other = sorted({h for t in tables if t.kind == "rating" for h in t.unknown_headings})
                _fail("No hazard rating was found, so nothing was scored and the single look is not used up. "
                      + ("The hazard table's other column names are: " + ", ".join(other) + ". Put the right ones under `columns: hazard: rating_alp:` "
                         "in settings.yaml." if other else "Is the hazard assessment table in the vault's incoming folder?"))
            if columns:
                typer.echo("Nothing was scored. If the columns and counts look right, run it again with --show instead of --columns.")
                return
            out = R.answer(v.root, data, st, file.expanduser())
        else:
            typer.echo("This check is read once, and it has been. This is the same answer.")
    except guard.VaultError as e:
        _fail(str(e))
    typer.echo(f"Done. The answer is in {out}." + ("" if show else " Add --show to print it on this screen."))
    if show:
        typer.echo(out.read_text())


@app.command("answers")
def answers(path: Path) -> None:
    """Print the last run's private answers on this screen. They are for you, not for any AI tool."""
    from snowagent.infoex import queue as Q

    v = _open(path)
    try:
        for title, text in Q.answers(v.root):
            typer.echo(f"\n===== {title} =====\n{text}")
    except guard.VaultError as e:
        _fail(str(e))


@app.command("pieces")
def pieces(path: Path,
           versions: Annotated[Path, typer.Option("--versions", help="freeze-pieces.json (public)")],
           show: Annotated[bool, typer.Option("--show", help="Also print the answer on this screen")] = False) -> None:
    """Do the records favour the pieces in the frozen model? The answer stays in <vault>/pieces/."""
    from snowagent.infoex import pieces as P
    from snowagent.infoex import train as T

    v = _open(path)
    st = _settings(v)
    try:
        data, counts, undated = exclude.apply(formats.combine(formats.read_folder(v.incoming, v.fake, st.columns)), st)
        _say_exclusions(counts, undated)
        out = P.answer(versions.expanduser(), T.observed(data, st, True), v.root / "pieces", typer.echo)
    except guard.VaultError as e:
        _fail(str(e))
    typer.echo(f"Done. The answer is in {out}." + ("" if show else " Add --show to print it on this screen."))
    if show:
        typer.echo(out.read_text())


@app.command("instability")
def instability(path: Path,
                file: Annotated[Path, typer.Option("--file", help="infoex-instability-pack.npz (public)")] = Path("~/Downloads/infoex-instability-pack.npz"),
                show: Annotated[bool, typer.Option("--show", help="Also print the answer on this screen")] = False) -> None:
    """Does the instability measure get better when it learns from your avalanche days? The answer stays in <vault>/instability/."""
    from snowagent.infoex import instability as I

    v = _open(path)
    st = _settings(v)
    try:
        data, counts, undated = exclude.apply(formats.combine(formats.read_folder(v.incoming, v.fake, st.columns)), st)
        _say_exclusions(counts, undated)
        out = I.answer(file.expanduser(), data, st, v.root / "instability", typer.echo)
    except guard.VaultError as e:
        _fail(str(e))
    typer.echo(f"Done. The answer is in {out}." + ("" if show else " Add --show to print it on this screen."))
    if show:
        typer.echo(out.read_text())


@app.command("reports")
def reports(path: Path,
            read: Annotated[bool, typer.Option("--read/--no-read", help="open the reports on this screen when they are written")] = True,
            last: Annotated[bool, typer.Option("--last", help="only open the newest reports again")] = False,
            keep_open: Annotated[bool, typer.Option("--keep-open", help="do not close the vault at the end")] = False) -> None:
    """Layers at the wrong depth, the worst winters and missed layers, for you alone. Written to <vault>/reports/; then the vault is closed."""
    from snowagent.infoex import queue as Q
    from snowagent.infoex import reports as R

    v = _open(path)
    try:
        if last:
            done = sorted(p for p in (v.root / "reports").glob("*") if (p / "0-summary.txt").is_file())
            if not done:
                _fail("No reports in this vault yet: run the command without --last.")
            out = done[-1]
        else:
            st = _settings(v)
            model = R.load_model()
            data, counts, undated = exclude.apply(formats.combine(formats.read_folder(v.incoming, v.fake, st.columns)), st)
            _say_exclusions(counts, undated)
            out = R.write(v.root, R.build(data, st, model, typer.echo))
            typer.echo("The reports are written. They are in the vault's reports folder.")
        if read:
            R.show(out)
    except guard.VaultError as e:
        _fail(str(e))
    except Exception as e:  # the place in the code is safe to show, the message is not
        _fail(f"The reports stopped: {R.where(e)}. The vault is still open. Nothing left it.")
    if keep_open:
        typer.echo("The vault is still open, as you asked.")
    else:
        Q.close_vault(v, typer.echo)


@app.command("patterns")
def patterns(path: Path,
             last: Annotated[bool, typer.Option("--last", help="only open the newest answer again")] = False,
             read: Annotated[bool, typer.Option("--read/--no-read", help="open the answer on this screen when it is written")] = True,
             keep_open: Annotated[bool, typer.Option("--keep-open", help="do not close the vault at the end")] = False) -> None:
    """Which of ten possible mistakes the model keeps repeating, for you alone. Written to <vault>/patterns/; then the vault is closed."""
    from snowagent.infoex import patterns as P
    from snowagent.infoex import queue as Q
    from snowagent.infoex import reports as R

    v = _open(path)
    try:
        if last:
            done = sorted(p.parent for p in (v.root / "patterns").glob("*/patterns.txt"))
            if not done:
                _fail("No answer in this vault yet: run the command without --last.")
            out = done[-1]
        else:
            st = _settings(v)
            data, counts, undated = exclude.apply(formats.combine(formats.read_folder(v.incoming, v.fake, st.columns)), st)
            _say_exclusions(counts, undated)
            out = R.write(v.root, {"patterns.txt": P.build(data, st, R.load_model())}, "patterns")
            typer.echo("The answer is written. It is in the vault's patterns folder.")
        if read:
            R.show(out)
    except guard.VaultError as e:
        _fail(str(e))
    except Exception as e:  # the place in the code is safe to show, the message is not
        _fail(f"The pattern finder stopped: {R.where(e)}. The vault is still open. Nothing left it.")
    if keep_open:
        typer.echo("The vault is still open, as you asked.")
    else:
        Q.close_vault(v, typer.echo)


@app.command("export-summary")
def export_summary(path: Path,
                   run: Annotated[str | None, typer.Option(help="Results folder name (default: latest)")] = None) -> None:
    """Write an aggregate summary (small counts suppressed) INSIDE the vault, only if settings allow it."""
    v = _open(path)
    st = _settings(v)
    if not st.allow_summary_export:
        _fail("Not allowed: allow_summary_export is off in the vault's settings.yaml (your decision; it stays off "
              "unless you change it).")
    runs = sorted(p for p in v.results.iterdir() if (p / "summary.json").exists())
    if not runs:
        _fail("No results yet: run `snowagent-infoex score` first.")
    src = (v.results / run) if run else runs[-1]
    try:
        exclude.require_list(st)
        out = report.shareable(src / "summary.json", st)
    except guard.VaultError as e:
        _fail(str(e))
    if sys.stdin.isatty() and not v.fake:
        typer.confirm("Write an aggregate summary file inside the vault for you to review?", abort=True)
    dest = v.root / "share" / f"summary-{src.name}.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(out, indent=2))
    typer.echo(f"Written to {dest}. Read it before deciding whether it leaves the vault.")


@app.command("version")
def version() -> None:
    typer.echo(TOOL_VERSION)


def main() -> None:
    """Entry point. An unexpected error prints its type only: a message or traceback could quote a record."""
    try:
        app()
    except SystemExit:
        raise
    except Exception as e:
        typer.echo(f"Stopped by an unexpected {type(e).__name__}. Nothing was sent anywhere. For details, run "
                   "the same step on the sample vault (make-samples).", err=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
