"""``snowagent-infoex``: InfoEx local-only checks (ADR-280). Run it yourself, in your own terminal.

    snowagent-infoex vault create ~/InfoEx.sparsebundle   # once: an encrypted disk image (macOS asks a password)
    snowagent-infoex vault open ~/InfoEx.sparsebundle     # mounts it at /Volumes/InfoEx
    snowagent-infoex vault init /Volumes/InfoEx           # once: folders and settings.yaml inside it
    (put the InfoEx CSV exports in /Volumes/InfoEx/incoming/)
    snowagent-infoex check /Volumes/InfoEx                # which tables were recognised (headings only)
    snowagent-infoex score /Volumes/InfoEx                # results written inside the vault, nothing shown
    snowagent-infoex score /Volumes/InfoEx --show         # ... and the summary printed on your screen
    snowagent-infoex vault close /Volumes/InfoEx          # unmount when done

``make-samples`` writes an invented sample vault to try every step without real data.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer

from snowagent.infoex import TOOL_VERSION, exclude, formats, guard, model, report, samples, settings
from snowagent.infoex import checks as C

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
    st = settings.load(v.settings_file)
    try:
        tables = formats.read_folder(v.incoming, v.fake, st.columns)
    except guard.VaultError as e:
        _fail(str(e))
    for t in tables:
        typer.echo(f"{t.file}: read as {t.kind}, {len(t.frame)} rows")
        if t.unknown_headings:
            typer.echo(f"  headings not used (skipped): {', '.join(t.unknown_headings)}")
        for f, n in t.bad_cells.items():
            typer.echo(f"  {n} cells in field '{f}' could not be read")
    if tables:
        try:
            _, counts, undated = exclude.apply(formats.combine(tables), st)
        except guard.VaultError as e:
            _fail(str(e))
        _say_exclusions(counts, undated)
    if not tables:
        typer.echo(f"No CSV files in {v.incoming}.")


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
    st = settings.load(v.settings_file)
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


@app.command("export-summary")
def export_summary(path: Path,
                   run: Annotated[str | None, typer.Option(help="Results folder name (default: latest)")] = None) -> None:
    """Write an aggregate summary (small counts suppressed) INSIDE the vault, only if settings allow it."""
    v = _open(path)
    st = settings.load(v.settings_file)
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
