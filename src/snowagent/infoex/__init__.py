"""InfoEx local-only verification tools (ADR-280).

Owner rule (2026-12-05): InfoEx reports must never be sent to AI. These tools are written and tested by an AI coding
assistant on invented sample files only. The owner runs them on his own computer, on records kept in an encrypted
folder (the "vault") that no AI tool or cloud service can reach. Nothing here uploads, syncs or prints records.

Design rules, enforced in code (``guard.py``):

- Real records are read only from a vault on an encrypted volume, outside the repository and outside cloud-synced
  folders, from an interactive terminal, with no AI coding agent detected in the environment.
- Fake sample vaults (``make-samples``) relax the run checks so the code can be tested anywhere, but then every
  file must carry the FAKE SAMPLE marker: a real export dropped into a sample vault is refused.
- Dates the owner lists as fatality-related are dropped before any check (``exclude.py``); nothing is scored until he
  has filled in the list.
- Results are written inside the vault only. The terminal shows nothing about them unless ``--show`` is given.
- A shareable summary (aggregates only, small counts suppressed) exists only if the owner turns
  ``allow_summary_export`` on in the vault's own settings. It too stays in the vault until he moves it himself.
- Error messages name a file, row and column, never a cell's value.

Research and decision support only. Not an avalanche forecast.
"""

TOOL_VERSION = "infoex-local-13"
FAKE_MARKER = "# FAKE SAMPLE - invented for software testing, not InfoEx data"
