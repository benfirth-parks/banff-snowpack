"""Run checks that keep InfoEx records away from AI tools, the repository and the cloud (ADR-280).

A vault is a folder holding a marker file, ``.infoex-vault.json``. Its ``kind`` is ``real`` (the owner's records)
or ``fake-samples`` (invented test files from ``make-samples``). Real vaults pass every check below before a single
record is read; sample vaults skip the run checks but every data file in them must carry the FAKE SAMPLE marker.
"""

from __future__ import annotations

import json
import os
import platform
import plistlib
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from snowagent.infoex import FAKE_MARKER

MARKER = ".infoex-vault.json"
KINDS = ("real", "fake-samples")

# Environment variables that AI coding agents set in the shells they run. Any one of them means the command is being
# run by an agent, whose output goes back to an AI model: real records are then refused.
AI_ENV_VARS = (
    "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_REMOTE", "AI_AGENT",
    "CODEX_SANDBOX", "CODEX_SANDBOX_NETWORK_DISABLED", "CODEX_THREAD_ID", "CURSOR_AGENT", "CURSOR_TRACE_ID",
    "GEMINI_CLI", "CLINE_ACTIVE", "AIDER_MODEL", "OPENHANDS", "COPILOT_AGENT",
)
AI_ENV_PREFIXES = ("CLAUDE_CODE_", "CODEX_", "GEMINI_CLI_")

# Folders that sync to a cloud service (relative to the home folder).
CLOUD_DIRS = (
    "Library/Mobile Documents", "Library/CloudStorage", "iCloud Drive", "Dropbox", "Google Drive", "OneDrive",
    "Box", "Box Sync", "pCloud Drive", "Sync",
)


class VaultError(Exception):
    """A refusal with a message that is safe to print (it never contains a record's content)."""


class Stopped(VaultError):
    """The owner pressed Ctrl-C."""


@dataclass
class Vault:
    root: Path
    kind: str

    @property
    def fake(self) -> bool:
        return self.kind == "fake-samples"

    @property
    def incoming(self) -> Path:
        return self.root / "incoming"

    @property
    def results(self) -> Path:
        return self.root / "results"

    @property
    def settings_file(self) -> Path:
        return self.root / "settings.yaml"


def ai_agent_signs(env: dict[str, str] | None = None) -> list[str]:
    """Names (never values) of environment variables that show an AI agent is running this command."""
    env = dict(os.environ) if env is None else env
    found = [k for k in AI_ENV_VARS if env.get(k)]
    found += [k for k in env if k.startswith(AI_ENV_PREFIXES) and k not in found and env.get(k)]
    return sorted(found)


def interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def repo_root() -> Path:
    """This checkout's root (the folder holding ``pyproject.toml`` above this file)."""
    here = Path(__file__).resolve()
    for p in here.parents:
        if (p / "pyproject.toml").exists() and (p / "src" / "snowagent").exists():
            return p
    return here.parents[3]


def _inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def path_problems(path: Path, home: Path | None = None, repo: Path | None = None) -> list[str]:
    """Reasons a folder may not hold real records: inside the code repository, inside a cloud-synced folder."""
    home = home or Path.home()
    repo = repo or repo_root()
    out = []
    if _inside(path, repo):
        out.append(f"it is inside the code repository ({repo}), which is public and which AI tools work in")
    for c in CLOUD_DIRS:
        if _inside(path, home / c):
            out.append(f"it is inside a cloud-synced folder (~/{c})")
    return out


def _mac_plist(*cmd: str) -> dict | None:
    """The answer of a macOS disk command that writes a plist, or None when it cannot be had."""
    try:
        out = subprocess.run(list(cmd), capture_output=True, timeout=30, check=True)
        info = plistlib.loads(out.stdout)
    except (OSError, subprocess.SubprocessError, plistlib.InvalidFileException, ValueError):
        return None
    return info if isinstance(info, dict) else None


def _mount_point(path: Path) -> Path:
    """The top folder of the volume holding ``path``."""
    path = path.resolve()
    while not path.is_mount() and path != path.parent:
        path = path.parent
    return path


def _image_of(mount: Path, node: str | None) -> dict | None:
    """macOS's entry for the disk image open at ``mount`` (or on device ``node``), None when it is not an image."""
    info = _mac_plist("hdiutil", "info", "-plist") or {}
    for img in info.get("images") or []:
        for e in img.get("system-entities") or []:
            if e.get("mount-point") == str(mount) or (node and e.get("dev-entry") == node):
                return img
    return None


def _token_says(image: Path) -> bool | None:
    """Whether a sparse bundle's ``token`` file holds an encryption header (``encrcdsa`` first, or ``cdsaencr`` near the
    end in the older layout). The file is empty in a plain bundle. None when it cannot be read or is something else."""
    try:
        data = (image / "token").read_bytes()
    except OSError:
        return None
    if data.startswith(b"encrcdsa") or b"cdsaencr" in data[-4096:]:
        return True
    return None if data else False


def _image_encrypted(img: dict, notes: list[str]) -> bool | None:
    """Whether an open disk image is encrypted. ``hdiutil isencrypted`` may not answer while the image is open, so the
    list of open images and the image's own header are asked first. Any clear yes is enough."""
    path = str(img.get("image-path") or "")
    asked = {"open image list": img.get("image-encrypted"),
             "image header": _token_says(Path(path)) if path else None}
    if True not in asked.values() and path:
        asked["isencrypted"] = (_mac_plist("hdiutil", "isencrypted", "-plist", path) or {}).get("encrypted")
    notes += [f"{k}: {'yes' if v is True else 'no' if v is False else 'no answer'}" for k, v in asked.items()]
    if True in asked.values():
        return True
    return False if False in asked.values() else None


def volume_encrypted(path: Path, notes: list[str] | None = None) -> bool | None:
    """True when macOS reports the volume holding ``path``, or the disk image that volume was opened from, as
    encrypted; False when it reports neither is; None when this cannot be checked (not macOS, or no answer).

    An encrypted disk image encrypts the image file, not the volume inside it, so ``diskutil`` alone calls the
    vault's volume unencrypted: the image itself has to be asked about. ``notes`` collects what each question
    returned, for the refusal message (yes, no or no answer only)."""
    notes = notes if notes is not None else []
    if platform.system() != "Darwin":
        return None
    mount = _mount_point(path)
    vol = _mac_plist("diskutil", "info", "-plist", str(mount))
    if vol is None:
        notes.append("volume: no answer")
        return None
    if vol.get("Encryption") or vol.get("FileVault"):
        return True
    image = _image_of(mount, vol.get("DeviceNode"))
    if image is None:
        notes.append("volume: no; no open disk image found for it")
        return False
    return _image_encrypted(image, notes)


def read_marker(root: Path) -> str:
    f = root / MARKER
    if not f.is_file():
        raise VaultError(f"{root} is not an InfoEx vault (no {MARKER}). Run `snowagent-infoex vault init` there.")
    try:
        kind = json.loads(f.read_text()).get("kind")
    except (json.JSONDecodeError, AttributeError):
        kind = None
    if kind not in KINDS:
        raise VaultError(f"{f} is damaged: its kind must be one of {', '.join(KINDS)}.")
    return kind


def open_vault(root: Path, env: dict[str, str] | None = None, is_tty: bool | None = None,
               encrypted: bool | None | str = "check") -> Vault:
    """Open a vault after the run checks. ``env``, ``is_tty`` and ``encrypted`` exist for tests only."""
    root = Path(root).expanduser()
    kind = read_marker(root)
    vault = Vault(root.resolve(), kind)
    if vault.fake:
        return vault
    signs = ai_agent_signs(env)
    if signs:
        raise VaultError("Refused: this command is being run by an AI coding agent (environment has "
                         f"{', '.join(signs)}). Real InfoEx records are only read when you run the tool yourself, "
                         "in your own terminal, with no AI tool attached.")
    if not (interactive() if is_tty is None else is_tty):
        raise VaultError("Refused: real InfoEx records are only read from an interactive terminal (not a script, "
                         "pipe or remote tool). Open Terminal and run the command yourself.")
    probs = path_problems(vault.root)
    if probs:
        raise VaultError("Refused: the vault cannot be used because " + "; and ".join(probs) + ".")
    notes: list[str] = []
    enc = volume_encrypted(vault.root, notes) if encrypted == "check" else encrypted
    said = f" (macOS answers: {'; '.join(notes)})" if notes else ""
    if enc is None:
        raise VaultError("Refused: could not confirm the vault is on an encrypted volume (this check needs macOS). "
                         "Create the vault with `snowagent-infoex vault create`." + said)
    if not enc:
        raise VaultError("Refused: the vault's volume is not encrypted. Create it with `snowagent-infoex vault "
                         "create` (an encrypted disk image) and move the files there." + said)
    return vault


def check_fake_file(path: Path) -> None:
    """In a sample vault every data file must start with the FAKE SAMPLE marker."""
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        first = fh.readline().strip()
    if first != FAKE_MARKER:
        raise VaultError(f"Refused: {path.name} is in a sample vault but has no FAKE SAMPLE marker. Real records "
                         "belong in your encrypted real vault only.")
