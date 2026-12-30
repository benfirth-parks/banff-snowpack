"""The Mac queue (ADR-148): entries are validated, the runner sets its own options, a queued job starts only when
nothing else runs and the Mac is on mains power, a cut job resumes, and an ended job's small outputs reach the
mac-results branch without touching the checkout."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from snowagent.lab.services import mac_queue as mq


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                               "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin:/usr/local/bin",
                               "HOME": str(cwd)}).stdout.strip()


# --------------------------------------------------------------------------------------------- entries


def test_parse_entry_accepts_a_training_and_sets_the_runner_options():
    e = mq.parse_entry({"id": "night-r6-p8", "kind": "train", "args": ["--rounds", "6", "--population", "8"]})
    args = e.command_args(6, Path("/d"), Path("/c.yaml"))
    assert args[0] == "train"
    assert args[args.index("--run-id") + 1] == "night-r6-p8"
    assert args[args.index("--workers") + 1] == "6"
    assert args[args.index("--data-root") + 1] == "/d"
    assert e.ref_ids() == ["night-r6-p8"]


def test_a_hardness_fit_entry_names_its_fit_and_takes_no_config():
    # ADR-246: the refit a promotion check needs without the draw's winters (ADR-245)
    e = mq.parse_entry({"id": "fit-draw5296", "kind": "hardness-fit",
                        "args": ["--exclude-season", "2000-2001", "--exclude-season", "2003-2004"]})
    args = e.command_args(6, Path("/d"), Path("/c.yaml"))
    assert args[0] == "hardness-fit"
    assert args[args.index("--fit-id") + 1] == "fit-draw5296"
    assert args[args.index("--workers") + 1] == "6"
    assert "--config" not in args
    assert e.ref_ids() == ["fit-draw5296"]


def test_a_bank_training_entry_gives_only_its_block_and_seed():
    # ADR-950: the recipe is fixed in config/model_bank; the entry names which training of it to run
    e = mq.parse_entry({"id": "bank-b1-s401", "kind": "bank-train", "args": ["--block", "1", "--seed", "401"]})
    args = e.command_args(6, Path("/d"), Path("/c.yaml"))
    assert args[:5] == ["bank-train", "--block", "1", "--seed", "401"]
    assert args[args.index("--run-id") + 1] == "bank-b1-s401" and args[args.index("--workers") + 1] == "6"
    assert e.ref_ids() == ["bank-b1-s401"]


def test_an_entry_that_names_its_own_id_keeps_it():
    e = mq.parse_entry({"id": "q1", "kind": "check-loso", "args": ["--genome", "r/6/1", "--check-id", "r-loso"]})
    args = e.command_args(4, Path("d"), Path("c"))
    assert args.count("--check-id") == 1 and "r-loso" in args
    assert e.ref_ids() == ["r-loso"]


def test_build_cases_takes_no_workers():
    args = mq.parse_entry({"id": "b", "kind": "build-cases"}).command_args(4, Path("d"), Path("c"))
    assert "--workers" not in args and "--config" in args


@pytest.mark.parametrize("data, reason", [
    ({"id": "x", "kind": "app"}, "cannot be queued"),
    ({"id": "x", "kind": "update"}, "cannot be queued"),
    ({"id": "x", "kind": "train", "args": ["--workers", "16"]}, "set by the runner"),
    ({"id": "x", "kind": "train", "args": ["--data-root=/tmp"]}, "set by the runner"),
    ({"id": "x", "kind": "train", "args": "--rounds 6"}, "list of strings"),
    ({"id": "../x", "kind": "train"}, "must be"),
    ({"id": "x", "kind": "train", "args": ["a\nb"]}, "line break"),
])
def test_parse_entry_refuses(data, reason):
    with pytest.raises(mq.QueueError, match=reason):
        mq.parse_entry(data)


def test_gentle_lowers_priority(monkeypatch):
    monkeypatch.setattr(mq.shutil, "which", lambda c: f"/usr/bin/{c}")
    assert mq.gentle(["x"]) == ["nice", "-n", "10", "caffeinate", "-i", "-s", "x"]


def test_worker_cap_override(monkeypatch):
    monkeypatch.setenv("SNOWAGENT_MAC_WORKERS", "3")
    assert mq.worker_cap() == 3


# --------------------------------------------------------------------------------------------- the tick


class FakeJobs:
    """Stands in for services.jobs: records starts, and reports the states the test sets."""

    ACTIVE = ("starting", "running")

    class JobBusy(RuntimeError):
        pass

    def __init__(self, root: Path):
        self.root, self.started, self.states, self.resumed = root, [], {}, []

    def lab_command(self, *args):
        return ["snowagent", "lab", *args]

    def step(self, name, command, stopped_codes=()):
        return {"name": name, "command": command}

    def start_job(self, paths, kind, title, steps, **kw):
        jid = f"job-{len(self.started) + 1}"
        self.started.append({"job_id": jid, "kind": kind, "steps": steps, **kw})
        self.states[jid] = "running"
        log = self.root / f"{jid}.log"
        log.write_text("engine runs...\nround 6 done\n")
        return {"job_id": jid}

    def resume_job(self, paths, job_id):
        self.resumed.append(job_id)
        return self.start_job(paths, "train", "resume", [])

    def stop_job(self, paths, job_id):
        return "stopped"

    def list_jobs(self, paths):
        return list(self.states)

    def job_info(self, paths, job_id):
        return {"job_id": job_id, "state": self.states[job_id], "log": str(self.root / f"{job_id}.log"),
                "exit_code": 0 if self.states[job_id] == "finished" else None, "finished_at": None,
                "step_states": []}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", str(origin))
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "remote", "add", "origin", str(origin))
    (repo / "README.md").write_text("x")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "init")
    _git(repo, "push", "-q", "origin", "main")
    # the cloud's side: a queue entry on the mac-queue branch
    cloud = tmp_path / "cloud"
    _git(tmp_path, "clone", "-q", str(origin), str(cloud))
    _git(cloud, "checkout", "-q", "--orphan", "mac-queue")
    _git(cloud, "rm", "-rqf", "--ignore-unmatch", ".")
    (cloud / "queue").mkdir()
    (cloud / "queue" / "night1.json").write_text(json.dumps(
        {"id": "night1", "kind": "train", "args": ["--rounds", "6"], "created_at": "2026-11-23T18:00:00Z"}))
    (cloud / "queue" / "bad.json").write_text(json.dumps({"id": "bad", "kind": "update"}))
    _git(cloud, "add", ".")
    _git(cloud, "commit", "-qm", "queue")
    _git(cloud, "push", "-q", "origin", "mac-queue")

    data = repo / "data" / "lab"
    fake = FakeJobs(tmp_path)
    import snowagent.lab.services as services

    monkeypatch.setattr(services, "jobs", fake, raising=False)
    monkeypatch.setitem(__import__("sys").modules, "snowagent.lab.services.jobs", fake)
    monkeypatch.setattr(mq, "vault_open", lambda: False)  # never ask the real computer
    monkeypatch.setattr(mq, "on_mains_power", lambda: True)
    monkeypatch.setattr(mq, "worker_cap", lambda: 6)
    monkeypatch.setattr(mq, "free_gb", lambda p: 200.0)
    monkeypatch.setenv("TMPDIR", os.environ.get("TMPDIR", "/tmp"))  # a tick sets TMPDIR; undo it after each test
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                 "GIT_COMMITTER_EMAIL": "t@t"}.items():
        monkeypatch.setenv(k, v)
    q = mq.Queue(repo=repo, data_root=data, config=repo / "config" / "lab.yaml")
    return q, fake, origin, data


def _results(origin: Path, path: str) -> str:
    return subprocess.run(["git", "--git-dir", str(origin), "show", f"mac-results:{path}"], capture_output=True,
                          text=True).stdout


def test_tick_starts_publishes_and_refuses(setup):
    q, fake, origin, data = setup
    status = q.tick()
    assert "night1: started" in status
    cmd = fake.started[0]["steps"][0]["command"]
    assert cmd[cmd.index("--workers") + 1] == "6" and cmd[cmd.index("--run-id") + 1] == "night1"
    assert "--resume" in fake.started[0]["resume"][0]["command"]
    assert "cannot be queued" in _results(origin, "results/bad/result.json")

    # a second tick while it runs starts nothing
    assert "night1: running" in q.tick() and len(fake.started) == 1

    # the run writes its outputs, then ends
    run = data / "outputs" / "training" / "night1"
    (run / "rounds" / "6").mkdir(parents=True)
    (run / "summary.json").write_text('{"winner": "night1/6/1"}')
    (run / "rounds" / "6" / "round.json").write_text("{}")
    (data / "outputs" / "cache").mkdir(parents=True)
    (data / "outputs" / "cache" / "big.json").write_text("{}")
    fake.states["job-1"] = "finished"
    q.tick()
    result = json.loads(_results(origin, "results/night1/result.json"))
    assert result["state"] == "finished" and result["exit_code"] == 0
    assert "winner" in _results(origin, "results/night1/outputs/training/night1/summary.json")
    assert "round 6 done" in _results(origin, "results/night1/log_tail.txt")
    assert _results(origin, "results/night1/outputs/cache/big.json") == ""
    assert q.load_state()["entries"]["night1"]["published"] is True
    # the checkout itself is untouched: still on main, nothing staged
    assert _git(q.repo, "branch", "--show-current") == "main"
    assert _git(q.repo, "status", "--porcelain", "--untracked-files=no") == ""


def test_tick_starts_on_battery_and_waits_for_other_jobs(setup, monkeypatch):
    q, fake, origin, data = setup
    monkeypatch.setattr(mq, "on_mains_power", lambda: False)  # on battery: starts anyway (ADR-151)
    fake.states["owner-job"] = "running"  # the owner's own job in the lab app
    assert "waiting for the running job" in q.tick() and not fake.started


def test_a_cut_job_resumes(setup):
    q, fake, origin, data = setup
    q.tick()
    fake.states["job-1"] = "interrupted"
    assert "night1: resumed" in q.tick()
    assert fake.resumed == ["job-1"]
    assert q.load_state()["entries"]["night1"]["attempts"] == 2


def test_one_tick_at_a_time(tmp_path):
    lock = mq.acquire_lock(tmp_path)
    assert lock is not None and mq.acquire_lock(tmp_path) is None
    lock.unlink()
    lock.write_text("999999999")  # a stale lock whose process is gone is taken over
    assert mq.acquire_lock(tmp_path) is not None


def test_overview_lists_running_waiting_and_ended(setup):
    q, fake, origin, data = setup
    # a second entry queued by the cloud, waiting behind the first
    cloud = origin.parent / "cloud"
    (cloud / "queue" / "night2.json").write_text(json.dumps(
        {"id": "night2", "kind": "check-loso", "args": ["--genome", "night1/6/1"], "note": "check the winner",
         "created_at": "2026-11-23T19:00:00Z"}))
    _git(cloud, "add", ".")
    _git(cloud, "commit", "-qm", "queue 2")
    _git(cloud, "push", "-q", "origin", "mac-queue")
    q.tick()
    view = mq.overview(q, fetch=True)
    states = {r["id"]: r["state"] for r in view["rows"]}
    assert states == {"night1": "running", "night2": "waiting", "bad": "rejected"}
    assert [r["id"] for r in view["rows"]][:2] == ["night1", "night2"]  # running first, then the queue in order
    assert next(r for r in view["rows"] if r["id"] == "night2")["note"] == "check the winner"
    assert view["issue_url"].endswith("/issues/104") and view["workers"] == 6
    fake.states["job-1"] = "finished"
    q.tick()  # night1 ends and is published; night2 starts
    states = {r["id"]: r["state"] for r in mq.overview(q)["rows"]}
    assert states["night1"] == "finished" and states["night2"] == "running"


def test_an_empty_queue_is_reported_at_once(setup):
    q, fake, origin, data = setup
    q.tick()  # night1 starts: not idle
    hb = json.loads(_results(origin, "heartbeat.json"))
    assert hb["idle"] is False
    fake.states["job-1"] = "finished"
    q.tick()  # night1 ends and nothing else waits: the heartbeat says so straight away
    hb = json.loads(_results(origin, "heartbeat.json"))
    assert hb["idle"] is True and hb["idle_since"]
    assert q.load_state()["idle"] is True


# ------------------------------------------------------------------ disk guard (ADR-158)


def test_no_job_starts_when_the_disk_is_low(setup, monkeypatch):
    q, fake, origin, data = setup
    monkeypatch.setattr(mq, "free_gb", lambda p: 10.0)
    status = q.tick()
    assert "not started" in status and "10.0 GB free" in status and not fake.started


def test_a_running_job_is_stopped_with_its_workers_and_resumed_when_there_is_room(setup, monkeypatch):
    q, fake, origin, data = setup
    q.tick()
    assert fake.started
    stopped = []
    monkeypatch.setattr(q, "disk_stop", lambda info: stopped.append(info["job_id"]) or True)
    monkeypatch.setattr(mq, "free_gb", lambda p: 5.0)
    assert "stopped for low disk" in q.tick() and stopped == ["job-1"]
    fake.states["job-1"] = "interrupted"
    assert "held for low disk" in q.tick() and not fake.resumed
    monkeypatch.setattr(mq, "free_gb", lambda p: 200.0)
    assert "resumed" in q.tick() and fake.resumed == ["job-1"]
    rec = q.load_state()["entries"]["night1"]
    assert rec["attempts"] == 1 and "disk_hold" not in rec  # a disk stop is not an attempt


def test_temporary_files_and_a_big_cache_are_cleared_when_idle(setup, monkeypatch):
    q, fake, origin, data = setup
    (q.tmp / "sp_case_1").mkdir(parents=True)
    (q.tmp / "sp_case_1" / "out.pro").write_bytes(b"x" * 1000)
    (q.cache / "predictions").mkdir(parents=True)
    (q.cache / "predictions" / "a.json").write_text("{}")
    monkeypatch.setattr(mq, "cache_max_gb", lambda: 1e-9)  # any cache is "too big"
    fake.states["owner-job"] = "running"  # something runs: nothing is cleared
    q.tick()
    assert (q.tmp / "sp_case_1").exists() and (q.cache / "predictions" / "a.json").exists()
    fake.states["owner-job"] = "finished"
    q.tick()
    assert not any(q.tmp.iterdir()) and not any(q.cache.iterdir())  # emptied at once; the old ones go in the background
    import time

    for _ in range(50):
        if not list(q.cache.parent.glob(".cache-trash-*")) and not list(q.tmp.parent.glob(".tmp-trash-*")):
            break
        time.sleep(0.1)
    assert not list(q.cache.parent.glob(".cache-trash-*")) and not list(q.tmp.parent.glob(".tmp-trash-*"))


def test_the_cache_is_measured_at_most_every_six_hours(setup, monkeypatch):
    q, fake, origin, data = setup
    (q.cache / "predictions").mkdir(parents=True)
    (q.cache / "predictions" / "a.json").write_text("{}")
    calls = []
    real = mq.du_bytes
    monkeypatch.setattr(mq, "du_bytes", lambda p, timeout=120: calls.append(Path(p).name) or real(p, timeout))
    q.tick()
    q.tick()
    assert calls.count("cache") == 1 and (q.cache / "predictions" / "a.json").exists()  # small: kept


def test_jobs_get_the_queue_tmp_folder_as_tmpdir(setup):
    q, fake, origin, data = setup
    q.tick()
    assert os.environ["TMPDIR"] == str(q.tmp.resolve())


def test_a_sharp_fall_in_free_space_gets_a_disk_report_kept_on_the_mac(setup, monkeypatch):
    q, fake, origin, data = setup
    q.tick()  # remembers 200 GB free
    assert not (q.root / "disk").exists()
    monkeypatch.setattr(mq, "free_gb", lambda p: 180.0)  # 20 GB gone in one tick
    q.tick()
    reports = list((q.root / "disk").glob("*.txt"))
    assert len(reports) == 1 and "fell 20.0 GB" in reports[0].read_text()
    assert _published(origin) and not [p for p in _published(origin) if p.startswith("disk")]
    monkeypatch.setattr(mq, "free_gb", lambda p: 150.0)  # another fall within the hour: no second report
    q.tick()
    assert len(list((q.root / "disk").glob("*.txt"))) == 1


# --------------------------------------------------------------------------------------------- ADR-168


def test_the_real_system_temp_dir_is_captured_before_tmpdir_is_set(setup, tmp_path, monkeypatch):
    q, fake, origin, data = setup
    system = tmp_path / "var" / "folders" / "ab" / "xyz" / "T"
    system.mkdir(parents=True)
    monkeypatch.setattr(mq, "START_TMPDIR", str(system))
    q.tick()
    assert os.environ["TMPDIR"] == str(q.tmp.resolve())  # jobs still get their own folder
    assert q.system_tmp == system.resolve()  # but the report and the sweep look at the system's
    assert mq.system_temp_dir(q.tmp) == system.resolve()


def test_a_tmpdir_that_points_into_the_jobs_folder_falls_back_to_getconf(tmp_path, monkeypatch):
    own = tmp_path / "mac_queue" / "tmp"
    own.mkdir(parents=True)
    darwin = tmp_path / "T"
    darwin.mkdir()
    monkeypatch.setattr(mq, "START_TMPDIR", str(own))  # inherited from a job, say
    monkeypatch.setenv("TMPDIR", str(own))
    monkeypatch.setattr(mq, "darwin_dir", lambda name: darwin if name == "DARWIN_USER_TEMP_DIR" else None)
    assert mq.system_temp_dir(own) == darwin
    monkeypatch.setattr(mq, "darwin_dir", lambda name: None)  # not a Mac
    assert mq.system_temp_dir(own) == Path("/tmp").resolve()


def test_the_sp_sweep_clears_old_work_folders_in_the_real_temp_dir_only(setup, tmp_path):
    q, fake, origin, data = setup
    system = tmp_path / "systmp"
    system.mkdir()
    q.system_tmp = system
    old, new, other = system / "sp_old", system / "sp_new", system / "com.apple.thing"
    for d in (old, new, other):
        d.mkdir()
        (d / "f").write_bytes(b"x" * 100)
    two_h_ago = __import__("time").time() - 3 * 3600
    os.utime(old, (two_h_ago, two_h_ago))
    os.utime(other, (two_h_ago, two_h_ago))
    q.tick()
    assert not old.exists() and new.exists() and other.exists()  # only old sp_* folders; other apps' files stay


PS = """\
  100   100     1   {uid} Sat Nov 28 00:10:00 2026 /venv/bin/python -m snowagent.lab.services.jobs /d/jobs/job-a
  101   100   100   {uid} Sat Nov 28 00:10:01 2026 /venv/bin/python -m snowagent.cli lab train --run-id a
  201   200     1   {uid} Fri Nov 27 21:00:05 2026 /venv/bin/python -m snowagent.cli lab compete --workers 6
  202   200   201   {uid} Fri Nov 27 21:00:06 2026 /opt/snowpack/bin/snowpack -c io.ini -e NOW
  301   300     1   {uid} Fri Nov 27 21:30:00 2026 /usr/local/bin/meteoio_timeseries -c io.ini
  401   400   399   {uid} Sat Nov 28 01:00:00 2026 /Users/b/banff-snowpack/.venv/bin/python -m streamlit run /Users/b/banff-snowpack/lab_app/Home.py
  402   400   401   {uid} Sat Nov 28 01:00:00 2026 /usr/bin/vim /Users/b/banff-snowpack/README.md
  501   500     1   999999 Fri Nov 27 21:00:05 2026 /opt/snowpack/bin/snowpack -c other.ini
  600   600   599   {uid} Sat Nov 28 01:00:00 2026 /venv/bin/snowagent lab check-loso
  701   700   600   {uid} Sat Nov 28 01:00:00 2026 /venv/bin/snowagent lab mac-queue tick
"""


def _procs():
    procs = mq.parse_ps(PS.format(uid=os.getuid()))
    assert len(procs) == 10 and procs[3].started == "Fri Nov 27 21:00:06 2026"
    return procs


def test_orphan_detection_finds_groups_whose_leader_is_gone():
    procs = _procs()
    groups = mq.orphan_groups(procs, protected={100})
    # 200: the compete job's runner is gone, its command and SNOWPACK engine are left. 300: a stray MeteoIO tool.
    assert sorted(groups) == [200, 300]
    assert [p.pid for p in groups[200]] == [201, 202]
    strays = {p.pid for p in mq.stray_processes(procs, protected={100})}
    # the running job (group 100), the lab app and an editor on a repo file, another user's engine, and
    # Mac-queue ticks are never strays; a command the owner runs in a terminal (600) is listed but not orphaned
    assert strays == {201, 202, 301, 600}


def test_orphan_detection_never_includes_the_runner(monkeypatch):
    procs = _procs()
    monkeypatch.setattr(mq.os, "getpgrp", lambda: 200)  # the runner itself in group 200
    assert 200 not in mq.orphan_groups(procs, protected=set())
    monkeypatch.setattr(mq.os, "getpgrp", lambda: 1)
    monkeypatch.setattr(mq.os, "getpid", lambda: 301)
    assert 300 not in mq.orphan_groups(procs, protected=set())


def test_a_sharp_fall_while_idle_stops_orphans_and_clears_stray_work_folders(setup, tmp_path, monkeypatch):
    q, fake, origin, data = setup
    fake.states["owner-job"] = "finished"
    system = tmp_path / "systmp"
    (system / "sp_left").mkdir(parents=True)
    (system / "sp_left" / "out.pro").write_bytes(b"x" * 100)
    t = __import__("time").time() - 3 * 3600
    q.system_tmp = system
    killed = []
    monkeypatch.setattr(mq, "list_processes", _procs)
    monkeypatch.setattr(mq.os, "killpg", lambda pgid, sig: killed.append((pgid, sig)))
    monkeypatch.setattr(mq.Queue, "disk_report", lambda self, *a, **k: None)
    q.tick()  # remembers 200 GB, starts night1
    assert killed == []
    fake.states["job-1"] = "finished"  # night1 ends: nothing runs any more
    os.utime(system / "sp_left", (t, t))  # now a stray: older than two hours
    monkeypatch.setattr(mq, "free_gb", lambda p: 190.0)
    q.tick()
    assert sorted(killed) == [(200, mq.signal.SIGTERM), (300, mq.signal.SIGTERM)]
    assert os.getpgrp() not in {k[0] for k in killed}
    assert not (system / "sp_left").exists()
    log = (q.root / "runner.log").read_text()
    assert "stopped orphaned process group 200 (2 processes" in log and "removing 1 stray sp_* folders" in log


def test_no_recovery_while_a_job_runs(setup, monkeypatch):
    q, fake, origin, data = setup
    killed = []
    monkeypatch.setattr(mq, "list_processes", _procs)
    monkeypatch.setattr(mq.os, "killpg", lambda pgid, sig: killed.append(pgid))
    monkeypatch.setattr(mq.Queue, "disk_report", lambda self, *a, **k: None)
    q.tick()  # starts night1
    monkeypatch.setattr(mq, "free_gb", lambda p: 190.0)
    q.tick()
    assert killed == [] and "recovering" not in (q.root / "runner.log").read_text()


def _published(origin) -> list[str]:
    """Every path in every version of the public results branch."""
    r = subprocess.run(["git", "log", "--format=", "--name-only", "mac-results"], cwd=origin, capture_output=True)
    return sorted(set(r.stdout.decode().split("\n")) - {""})


def test_the_disk_report_never_looks_at_or_names_anything_private(setup, tmp_path, monkeypatch):
    q, fake, origin, data = setup
    home = tmp_path / "home"
    for d in ("Desktop/secret-one", "secret-two", ".secret-three", "Library/Application Support/Claude"):
        (home / d).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: pytest.fail("the report asked for the home folder"))
    (q.data_root / "outputs" / "training").mkdir(parents=True, exist_ok=True)
    (q.data_root / "outputs" / "secret-four.zip").write_text("x")
    monkeypatch.setattr(mq, "list_processes", _procs)
    commands, real_run = [], mq._run
    monkeypatch.setattr(mq, "_run", lambda cmd, **k: commands.append(cmd) or real_run(cmd, **k))
    text = q.disk_report(42.0, "test", protected={100}).read_text()

    allowed = {str(q.data_root / "outputs" / n) for n in mq.REPORT_FOLDERS}
    for cmd in commands:  # only sizes of the runner's own named folders, and swap: no shell, no listing, no push
        assert cmd[:2] == ["du", "-sk"] and cmd[2:] and set(cmd[2:]) <= allowed or cmd[0] == "sysctl", cmd
    for word in ("secret", "Desktop", "Library", "/opt/", str(home), str(tmp_path), "/Users"):
        assert word.lower() not in text.lower()
    assert "training: 0.0" in text and "orphaned" in text and "42.0 GB free" in text


def test_only_results_and_the_heartbeat_can_be_published(setup, tmp_path):
    q, fake, origin, data = setup
    q.tick()
    before = _published(origin)
    f = tmp_path / "x.txt"
    f.write_text("private")
    assert q.push_files({"disk/x.txt": f}, "no") is False
    assert q.push_files({"results/a/x.txt": f, "x.txt": f}, "no") is False
    assert _published(origin) == before
    assert q.push_files({"results/a/x.txt": f}, "yes") is True


# --------------------------------------------------------------------------------------------- ADR-952

REAL_VAULT_OPEN = mq.vault_open


def _image(path="/x/a.dmg", mount="/Volumes/a", **k):
    return {"image-path": path, "system-entities": [{"dev-entry": "/dev/disk5"}, {"mount-point": mount}]} | k


@pytest.mark.parametrize(("images", "want"), [
    ([], False),
    ([_image(**{"image-encrypted": False})], False),                            # an app installer or a simulator
    ([_image(**{"image-encrypted": False}), _image(**{"image-encrypted": True})], True),
    ([_image("/h/InfoEx.sparsebundle", "/Volumes/z", **{"image-encrypted": False})], True),
    ([_image(mount="/Volumes/InfoEx 1")], True),
    ([_image()], None),                                                        # macOS does not say
    (None, None),
])
def test_the_vault_is_recognised_from_the_list_of_open_images_only(monkeypatch, images, want):
    asked = []

    def run(cmd, **k):
        asked.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=mq.plistlib.dumps({} if images is None else {"images": images}))

    monkeypatch.setattr(mq.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(mq, "_run", run)
    assert REAL_VAULT_OPEN() is want
    assert asked == [["hdiutil", "info", "-plist"]]


@pytest.mark.parametrize("fail", ["exit", "garbage", "missing", "slow"])
def test_no_answer_from_macos_is_not_taken_for_closed(monkeypatch, fail):
    def run(cmd, **k):
        if fail == "missing":
            raise FileNotFoundError(cmd[0])
        if fail == "slow":
            raise subprocess.TimeoutExpired(cmd, 30)
        return subprocess.CompletedProcess(cmd, int(fail == "exit"), stdout=b"nonsense")

    monkeypatch.setattr(mq.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(mq, "_run", run)
    assert REAL_VAULT_OPEN() is None


@pytest.mark.parametrize("answer", [True, None])
def test_nothing_starts_or_is_looked_at_while_the_vault_may_be_open(setup, monkeypatch, answer):
    q, fake, origin, data = setup
    monkeypatch.setattr(mq, "vault_open", lambda: answer)
    monkeypatch.setattr(mq, "_run", lambda *a, **k: pytest.fail("a command ran"))
    monkeypatch.setattr(mq, "list_processes", lambda: pytest.fail("processes were listed"))
    assert q.tick().startswith("waiting") and q.tick().startswith("waiting")
    assert fake.states == {} and _published(origin) == []
    assert (q.root / "runner.log").read_text().count("waiting") == 1


def test_the_vault_opening_during_a_tick_stops_the_start(setup, monkeypatch):
    q, fake, origin, data = setup
    answers = iter([False, True])
    monkeypatch.setattr(mq, "vault_open", lambda: next(answers))
    assert q.tick().startswith("waiting") and fake.states == {}
    monkeypatch.setattr(mq, "vault_open", lambda: False)
    assert "night1: started" in q.tick()


def test_a_running_job_is_stopped_for_the_vault_and_resumed_without_costing_an_attempt(setup, monkeypatch):
    q, fake, origin, data = setup
    q.tick()
    job = q.load_state()["entries"]["night1"]["job_id"]
    stopped = []
    monkeypatch.setattr(mq.Queue, "disk_stop", lambda self, info: stopped.append(info["job_id"]) or True)
    monkeypatch.setattr(mq, "vault_open", lambda: None)
    q.tick()
    assert stopped == []  # no answer: nothing new starts, but a running job is left alone
    monkeypatch.setattr(mq, "vault_open", lambda: True)
    q.tick()
    assert stopped == [job]
    fake.states[job] = "interrupted"
    q.tick()
    monkeypatch.setattr(mq, "vault_open", lambda: False)
    assert "night1: resumed" in q.tick()
    state = q.load_state()
    rec = state["entries"]["night1"]
    assert rec["state"] == "running" and rec["job_id"] != job and rec["attempts"] == 1 and state["paused"] == []


def test_nothing_published_says_the_vault_was_open(setup, monkeypatch):
    q, fake, origin, data = setup
    q.tick()
    monkeypatch.setattr(mq.Queue, "disk_stop", lambda self, info: True)
    monkeypatch.setattr(mq, "vault_open", lambda: True)
    q.tick()
    job = q.load_state()["entries"]["night1"]["job_id"]
    fake.states[job] = "interrupted"
    monkeypatch.setattr(mq, "vault_open", lambda: False)
    q.tick()
    state = q.load_state()
    state.pop("heartbeat_at", None)
    q.save_state(state)
    q.tick()
    r = subprocess.run(["git", "log", "-p", "mac-results"], cwd=origin, capture_output=True, text=True).stdout
    assert "heartbeat.json" in r
    for word in ("vault", "infoex", "paused", "waiting:"):
        assert word not in r.lower()
