"""An inbox directory that cannot be read is named, never read as empty.

Every case runs through the real command entry points (`ccpr inbox`, `status`,
`gate`, `runs start`, `inbox ingest`, `hook session-start`) on throwaway
projects with the shipped recipes. A missing directory still means empty.
"""

import json
import os
import shutil

import pytest
from hooks.context_helpers import run_context_hook_case

from _cli_engine_test_helpers import SHIPPED_DATA_ROOT, ccpr_env, copy_src_root, git, make_project, run_ccpr

ENTRIES = ".ccpr-state/inbox/entries"
REJECTED = ".ccpr-state/inbox/rejected"
INCOMING = ".ccpr-state/inbox/incoming"
TRIAGE_STEPS = ["ingest", "sight", "decide", "transfer"]

FINDING = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a small finding outside the assignment
---
Details go here.
"""

NEEDS_ROOT_SKIP = pytest.mark.skipif(os.geteuid() == 0, reason="root can read a chmod 000 directory")

# "chmod444": can be listed, but not searched, so the files behind it cannot be opened.
# (directory, how it is broken) -> the unreadable paths in the order entries, incoming
CASES = [
    pytest.param("entries", "symlink", [ENTRIES], id="entries-symlink"),
    pytest.param("entries", "file", [ENTRIES], id="entries-file"),
    pytest.param("entries", "chmod", [ENTRIES], id="entries-chmod", marks=NEEDS_ROOT_SKIP),
    pytest.param("incoming", "symlink", [INCOMING], id="incoming-symlink"),
    pytest.param("incoming", "file", [INCOMING], id="incoming-file"),
    pytest.param("incoming", "chmod", [INCOMING], id="incoming-chmod", marks=NEEDS_ROOT_SKIP),
    pytest.param("inbox", "symlink", [ENTRIES, INCOMING], id="inbox-symlink"),
    pytest.param("inbox", "chmod", [ENTRIES, INCOMING], id="inbox-chmod", marks=NEEDS_ROOT_SKIP),
    pytest.param("entries", "chmod444", [ENTRIES], id="entries-chmod444", marks=NEEDS_ROOT_SKIP),
    pytest.param("incoming", "chmod444", [INCOMING], id="incoming-chmod444", marks=NEEDS_ROOT_SKIP),
]
INCOMING_CASES = [c for c in CASES if c.values[0] != "entries"]


def _warning(paths):
    return f"inbox: cannot read {', '.join(paths)} -- repair it; the counts above may be too low"


class Inbox:
    """A project with a healthy inbox that a test breaks and repairs."""

    def __init__(self, project_root, scratch):
        self.root = project_root
        self.scratch = scratch
        self.base = project_root / ".ccpr-state" / "inbox"
        self.target = None
        self.how = None
        self._restore = []

    def seed(self, name):
        """Put a real finding behind `name`: an entry (`entries`), a pending file (`incoming`), both (`inbox`)."""
        incoming = self.base / "incoming"
        incoming.mkdir(parents=True, exist_ok=True)
        if name in ("entries", "inbox"):
            (incoming / "seed.md").write_text(FINDING, encoding="utf-8")
            assert run_ccpr(self.root, "inbox", "ingest").returncode == 0
        if name in ("incoming", "inbox"):
            other = FINDING.replace("a small finding", "another small finding")
            (incoming / "pending.md").write_text(other, encoding="utf-8")

    def break_it(self, name, how):
        self.target = self.base if name == "inbox" else self.base / name
        self.how = how
        if how == "symlink":
            outside = self.scratch / "outside" / name
            outside.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(self.target, outside)
            self.target.symlink_to(outside)
            self.outside = outside
        elif how == "file":
            shutil.rmtree(self.target)
            self.target.write_text("not a directory", encoding="utf-8")
        else:
            self.target.chmod({"chmod444": 0o444, "chmod555": 0o555}.get(how, 0))
            self._restore.append(self.target)

    def repair(self):
        if self.how == "symlink":
            self.target.unlink()
            shutil.move(self.outside, self.target)
        elif self.how == "file":
            self.target.unlink()
        else:
            self.target.chmod(0o755)

    def restore_permissions(self):
        for path in self._restore:
            path.chmod(0o755)


@pytest.fixture
def project(tmp_path):
    project_root = make_project(tmp_path, source_root=SHIPPED_DATA_ROOT)
    inbox = Inbox(project_root, tmp_path)
    yield inbox
    inbox.restore_permissions()


def _triage_run(inbox):
    """Start inbox-triage on the healthy inbox and do its four steps, so that the gate is due."""
    assert run_ccpr(inbox.root, "runs", "start", "inbox-triage").returncode == 0
    for step in TRIAGE_STEPS:
        assert run_ccpr(inbox.root, "step", "done", step).returncode == 0


def _broken(inbox, name, how):
    inbox.seed(name)
    _triage_run(inbox)
    git(inbox.root, "add", "-A")
    git(inbox.root, "commit", "-q", "-m", "state before the break", "--allow-empty")
    inbox.break_it(name, how)
    return inbox


def _head(inbox):
    return git(inbox.root, "rev-parse", "HEAD")


# --- controls -------------------------------------------------------------


def test_a_healthy_inbox_json_has_no_unreadable_key(project):
    project.seed("entries")

    shown = json.loads(run_ccpr(project.root, "inbox", "--json").stdout)

    assert shown["counts"] == {"open": 1, "high": 0, "new": 1, "incoming": 0}


def test_a_missing_inbox_means_empty_without_a_warning(project):
    plain = run_ccpr(project.root, "inbox")
    shown = json.loads(run_ccpr(project.root, "inbox", "--json").stdout)

    assert plain.returncode == 0
    assert "cannot read" not in plain.stdout
    assert shown["counts"] == {"open": 0, "high": 0, "new": 0, "incoming": 0}


def test_a_missing_incoming_alone_means_empty_without_a_warning(project):
    project.seed("entries")
    shutil.rmtree(project.base / "incoming")

    plain = run_ccpr(project.root, "inbox")
    ingest = run_ccpr(project.root, "inbox", "ingest")

    assert plain.returncode == 0
    assert "cannot read" not in plain.stdout
    assert (ingest.returncode, ingest.stdout) == (0, "ingest: nothing incoming\n")


def test_a_missing_inbox_does_not_stop_the_backlog_review_start(project):
    result = run_ccpr(project.root, "runs", "start", "backlog-review")

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name", ["entries", "incoming"])
@pytest.mark.parametrize("mode", [0o555, 0o755])
@NEEDS_ROOT_SKIP
def test_a_directory_with_read_and_search_permission_stays_readable_without_a_warning(project, name, mode):
    project.seed(name)
    target = project.base / name
    target.chmod(mode)
    project._restore.append(target)

    plain = run_ccpr(project.root, "inbox")
    shown = json.loads(run_ccpr(project.root, "inbox", "--json").stdout)

    assert plain.returncode == 0
    assert "cannot read" not in plain.stdout
    assert "unreadable" not in shown["counts"]
    assert shown["counts"]["open" if name == "entries" else "incoming"] == 1


# --- ccpr inbox / ccpr status ---------------------------------------------


@pytest.mark.parametrize("name, how, paths", CASES)
def test_inbox_plain_names_the_unreadable_paths_after_the_counts_and_exits_0(project, name, how, paths):
    _broken(project, name, how)

    result = run_ccpr(project.root, "inbox")

    assert result.returncode == 0
    lines = result.stdout.splitlines()
    assert lines[0].startswith("inbox: open=0 high=0 new=0")
    assert lines[1] == _warning(paths)


@pytest.mark.parametrize("name, how, paths", CASES)
def test_inbox_json_carries_the_unreadable_paths_in_counts(project, name, how, paths):
    _broken(project, name, how)

    result = run_ccpr(project.root, "inbox", "--json")

    assert result.returncode == 0
    assert json.loads(result.stdout)["counts"]["unreadable"] == paths


@pytest.mark.parametrize("name, how, paths", CASES)
def test_status_plain_names_the_unreadable_paths_after_the_counts_and_exits_0(project, name, how, paths):
    _broken(project, name, how)

    result = run_ccpr(project.root, "status")

    assert result.returncode == 0
    lines = result.stdout.splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("inbox: open="))
    assert lines[index + 1] == _warning(paths)


@pytest.mark.parametrize("name, how, paths", CASES)
def test_status_json_exposes_the_unreadable_paths_through_its_inbox_counts(project, name, how, paths):
    _broken(project, name, how)

    result = run_ccpr(project.root, "status", "--json")

    assert result.returncode == 0
    assert json.loads(result.stdout)["inbox"]["unreadable"] == paths


@pytest.mark.parametrize("name, how, paths", CASES)
def test_the_warning_prints_no_error_text_or_home_path(project, name, how, paths):
    _broken(project, name, how)

    result = run_ccpr(project.root, "inbox")

    assert str(project.root) not in result.stdout + result.stderr
    assert "Errno" not in result.stdout + result.stderr


# --- the gate -------------------------------------------------------------


def _cannot_read_detail(paths, how):
    """The gate detail; a directory that lists (mode 444) still shows what waits in it."""
    detail = f"cannot read {', '.join(paths)} -- repair it"
    if how == "chmod444" and paths == [INCOMING]:
        detail += "; 1 waiting in incoming/ -- run `ccpr inbox ingest`"
    return detail


def _gate(inbox):
    result = run_ccpr(inbox.root, "gate-manual", "--judge", "exit[1]=pass", "--non-interactive", "--json")
    return result, json.loads(result.stdout)


@pytest.mark.parametrize("name, how, paths", CASES)
def test_gate_fails_on_the_inbox_criterion_naming_the_paths_and_records_the_attempt(project, name, how, paths):
    _broken(project, name, how)
    before = json.loads(run_ccpr(project.root, "status", "--json").stdout)["gate_attempts"]

    result, report = _gate(project)

    assert report["verdict"] == "failed"
    inbox_result = next(c for c in report["criteria"] if c["type"] == "inbox")
    assert inbox_result["status"] == "fail"
    assert inbox_result["detail"] == _cannot_read_detail(paths, how)
    status = json.loads(run_ccpr(project.root, "status", "--json").stdout)
    assert status["gate_attempts"] == before + 1
    assert inbox_result["id"] in status["last_gate"]["failed"]
    run_file = project.root / ".ccpr-state" / "runs" / f"{status['run']}.md"
    assert "gate_attempts: 1" in run_file.read_text(encoding="utf-8")


@pytest.mark.parametrize("name, how, paths", CASES)
def test_plain_gate_shows_the_inbox_criterion_failing_with_the_paths(project, name, how, paths):
    _broken(project, name, how)

    result = run_ccpr(project.root, "gate", "--non-interactive", "--json")

    inbox_result = next(c for c in json.loads(result.stdout)["criteria"] if c["type"] == "inbox")
    assert (inbox_result["status"], inbox_result["detail"]) == ("fail", _cannot_read_detail(paths, how))


def test_gate_puts_the_cannot_read_problem_before_the_open_entries(project):
    project.seed("entries")
    _triage_run(project)
    project.break_it("incoming", "file")

    _, report = _gate(project)

    detail = next(c for c in report["criteria"] if c["type"] == "inbox")["detail"]
    assert detail.startswith(f"cannot read {INCOMING} -- repair it; 1 open: ")


@pytest.mark.parametrize("name, how, paths", CASES)
def test_gate_after_the_repair_gets_past_the_cannot_read_failure(project, name, how, paths):
    _broken(project, name, how)
    assert _gate(project)[1]["verdict"] == "failed"
    project.repair()

    _, report = _gate(project)

    detail = next(c for c in report["criteria"] if c["type"] == "inbox")["detail"]
    assert "cannot read" not in detail
    if how == "file":
        assert detail == "no open inbox entry, nothing waiting in incoming/"
    else:
        assert "open" in detail or "waiting in incoming/" in detail


# --- runs start with requires: [inbox-empty] -------------------------------


def _refusal(paths):
    return (
        "ccpr runs: error: recipe 'backlog-review' starts only with an empty inbox, "
        f"but cannot read {', '.join(paths)} -- repair it, then start again\n"
    )


@pytest.mark.parametrize("name, how, paths", CASES)
def test_start_is_refused_with_the_exact_message_and_writes_nothing(project, name, how, paths):
    project.seed(name)
    git(project.root, "add", "-A")
    git(project.root, "commit", "-q", "-m", "inbox content", "--allow-empty")
    project.break_it(name, how)
    head = _head(project)

    result = run_ccpr(project.root, "runs", "start", "backlog-review")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == _refusal(paths)
    assert "inbox-triage" not in result.stderr
    assert not (project.root / ".ccpr-state" / "runs").exists()
    assert _head(project) == head


@pytest.mark.parametrize("name, how, paths", CASES)
def test_start_at_a_phase_is_refused_with_the_same_message(project, name, how, paths):
    project.seed(name)
    project.break_it(name, how)
    head = _head(project)

    result = run_ccpr(project.root, "runs", "start", "backlog-review", "--at-phase", "retro", "--reason", "mid-flow")

    assert (result.returncode, result.stderr) == (1, _refusal(paths))
    assert not (project.root / ".ccpr-state" / "runs").exists()
    assert _head(project) == head


@pytest.mark.parametrize("name, how, paths", CASES)
def test_start_after_the_repair_gets_past_the_refusal(project, name, how, paths):
    project.seed(name)
    project.break_it(name, how)
    assert run_ccpr(project.root, "runs", "start", "backlog-review").returncode == 1
    project.repair()

    result = run_ccpr(project.root, "runs", "start", "backlog-review")

    if how == "file":
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode == 1
        assert "cannot read" not in result.stderr
        assert "ccpr runs start inbox-triage" in result.stderr


# --- the session-start hook -------------------------------------------------


def _session_start(inbox):
    env = ccpr_env(copy_src_root(inbox.root))
    env["CLAUDE_PROJECT_DIR"] = str(inbox.root)
    payload = json.dumps({"session_id": "s1", "cwd": str(inbox.root), "hook_event_name": "SessionStart"})
    return run_context_hook_case("session-start", payload, env=env)


@pytest.mark.parametrize("name, how, paths", CASES)
def test_session_start_names_the_unreadable_paths_and_exits_0(project, name, how, paths):
    _broken(project, name, how)

    result = _session_start(project)

    assert result.returncode == 0
    assert f"inbox unavailable: cannot read {', '.join(paths)} -- repair it" in result.stdout


def test_session_start_has_no_inbox_line_for_a_missing_inbox(project):
    result = _session_start(project)

    assert result.returncode == 0
    assert "inbox unavailable" not in result.stdout


# --- ccpr inbox ingest --------------------------------------------------------


def _named_by_ingest(name, paths):
    """The paths ingest names: those `unreadable_paths` lists, plus `rejected/` when the whole inbox is broken."""
    return ", ".join([*paths, REJECTED] if name == "inbox" else paths)


def _ingest_error(path):
    return f"ccpr inbox: error: cannot read {path} -- repair it; nothing was ingested\n"


@pytest.mark.parametrize("name, how, paths", INCOMING_CASES)
def test_ingest_exits_1_naming_the_incoming_path_and_leaves_the_pending_file(project, name, how, paths):
    project.seed(name)
    git(project.root, "add", "-A")
    git(project.root, "commit", "-q", "-m", "pending", "--allow-empty")
    project.break_it(name, how)
    head = _head(project)

    result = run_ccpr(project.root, "inbox", "ingest")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == _ingest_error(_named_by_ingest(name, paths))
    assert _head(project) == head
    if how == "symlink":
        assert (
            project.outside / "incoming" / "pending.md" if name == "inbox" else project.outside / "pending.md"
        ).exists()


@pytest.mark.parametrize("name, how, paths", INCOMING_CASES)
def test_ingest_error_with_json_is_the_same_error_on_stderr(project, name, how, paths):
    project.seed(name)
    project.break_it(name, how)

    result = run_ccpr(project.root, "inbox", "ingest", "--json")

    assert (result.returncode, result.stdout, result.stderr) == (1, "", _ingest_error(_named_by_ingest(name, paths)))


@pytest.mark.parametrize("name, how, paths", INCOMING_CASES)
def test_ingest_after_the_repair_runs_again(project, name, how, paths):
    project.seed(name)
    project.break_it(name, how)
    assert run_ccpr(project.root, "inbox", "ingest").returncode == 1
    project.repair()

    result = run_ccpr(project.root, "inbox", "ingest")

    assert result.returncode == 0, result.stderr
    if how == "file":
        assert result.stdout == "ingest: nothing incoming\n"
    else:
        assert "pending.md: created" in result.stdout


def test_ingest_with_a_dangling_incoming_symlink_exits_1(project):
    project.seed("entries")
    shutil.rmtree(project.base / "incoming")
    (project.base / "incoming").symlink_to(project.scratch / "nowhere")

    result = run_ccpr(project.root, "inbox", "ingest")

    assert (result.returncode, result.stderr) == (1, _ingest_error(INCOMING))


@pytest.mark.parametrize("name, how, paths", [c for c in CASES if c.values[0] == "entries"])
def test_ingest_with_unreadable_entries_and_a_healthy_incoming_keeps_the_pending_file(project, name, how, paths):
    project.seed("incoming")
    (project.base / "entries").mkdir()
    project.break_it("entries", how)
    head = _head(project)

    result = run_ccpr(project.root, "inbox", "ingest")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == _ingest_error(", ".join(paths))
    assert (project.base / "incoming" / "pending.md").exists()
    assert not (project.base / "rejected" / "pending.md").exists()
    assert _head(project) == head


REJECTED_CASES = [
    pytest.param("symlink", id="rejected-symlink"),
    pytest.param("file", id="rejected-file"),
    pytest.param("chmod555", id="rejected-no-write", marks=NEEDS_ROOT_SKIP),
]


@pytest.mark.parametrize("how", REJECTED_CASES)
def test_ingest_with_an_unusable_rejected_dir_refuses_and_keeps_the_pending_file(project, how):
    project.seed("incoming")
    (project.base / "rejected").mkdir()
    project.break_it("rejected", how)
    head = _head(project)

    result = run_ccpr(project.root, "inbox", "ingest")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == _ingest_error(REJECTED)
    assert (project.base / "incoming" / "pending.md").exists()
    assert not list((project.base / "entries").glob("*.md"))
    assert _head(project) == head


@NEEDS_ROOT_SKIP
def test_ingest_refusal_leaves_an_uncommitted_leftover_uncommitted(project):
    project.seed("entries")
    (project.base / "rejected").mkdir(exist_ok=True)
    (project.base / "incoming" / "pending.md").unlink(missing_ok=True)
    [committed] = (project.base / "entries").glob("*.md")
    leftover = project.base / "entries" / "0000000000000000.md"
    leftover.write_text(committed.read_text(encoding="utf-8"), encoding="utf-8")
    project.break_it("rejected", "chmod555")
    head = _head(project)
    leftover_status = "?? .ccpr-state/inbox/entries/0000000000000000.md"
    assert leftover_status in git(project.root, "status", "--porcelain", "--untracked-files=all").splitlines()

    result = run_ccpr(project.root, "inbox", "ingest")

    assert result.returncode == 1
    assert _head(project) == head
    assert leftover_status in git(project.root, "status", "--porcelain", "--untracked-files=all").splitlines()


def test_ingest_with_an_unusable_rejected_dir_names_it_after_the_other_paths(project):
    project.seed("incoming")
    (project.base / "entries").mkdir()
    (project.base / "rejected").mkdir()
    project.break_it("entries", "file")
    (project.base / "rejected").rmdir()
    (project.base / "rejected").write_text("not a directory", encoding="utf-8")

    result = run_ccpr(project.root, "inbox", "ingest")

    assert result.stderr == _ingest_error(f"{ENTRIES}, {REJECTED}")


def test_ingest_with_a_healthy_inbox_still_ingests(project):
    project.seed("incoming")
    (project.base / "entries").mkdir()
    (project.base / "rejected").mkdir()

    result = run_ccpr(project.root, "inbox", "ingest")

    assert result.returncode == 0, result.stderr
    assert "pending.md: created" in result.stdout
    assert not (project.base / "incoming" / "pending.md").exists()


def test_ingest_with_a_malformed_file_and_a_writable_rejected_dir_still_rejects_it(project):
    project.seed("incoming")
    (project.base / "incoming" / "bad.md").write_text("no frontmatter\n", encoding="utf-8")
    (project.base / "rejected").mkdir()

    result = run_ccpr(project.root, "inbox", "ingest")

    assert result.returncode == 1
    assert "bad.md: rejected" in result.stdout
    assert (project.base / "rejected" / "bad.md").exists()
