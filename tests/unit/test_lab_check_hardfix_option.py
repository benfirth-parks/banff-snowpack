"""ADR-245: check-loso --hardfix makes the whole check use that hardness-fix file (as SNOWAGENT_HARDFIX does), so a
queued check, which cannot set environment variables, can use a fit made without its held-out winters."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

from typer.testing import CliRunner


def test_hardfix_option_sets_the_fit_for_the_check(tmp_path, monkeypatch):
    from snowagent.lab import cli
    from snowagent.lab.training import loso

    fit = tmp_path / "hardfix-honest.json"
    fit.write_text(json.dumps({"excluded": ["2016-2017"]}))
    seen = {}

    def fake_check(*a, **k):
        seen["env"] = os.environ.get("SNOWAGENT_HARDFIX")
        return SimpleNamespace(result={"estimate": {}}, check_id="x")

    monkeypatch.setattr(loso, "check_loso", fake_check)
    monkeypatch.delenv("SNOWAGENT_HARDFIX", raising=False)
    r = CliRunner().invoke(cli.lab_app, ["check-loso", "--genome", "g.json", "--hardfix", str(fit),
                                         "--estimate-only"])
    assert r.exit_code == 0, r.output
    assert seen["env"] == str(fit.resolve())
    # the CLI set it outside monkeypatch: drop it here (a monkeypatch.delenv would restore it at teardown and the
    # bogus fit would leak into later tests)
    os.environ.pop("SNOWAGENT_HARDFIX", None)


def test_missing_hardfix_file_stops_the_check(tmp_path, monkeypatch):
    from snowagent.lab import cli

    monkeypatch.delenv("SNOWAGENT_HARDFIX", raising=False)
    r = CliRunner().invoke(cli.lab_app, ["check-loso", "--genome", "g.json", "--hardfix", str(tmp_path / "no.json")])
    assert r.exit_code == 2 and "no file" in r.output
    assert "SNOWAGENT_HARDFIX" not in os.environ
