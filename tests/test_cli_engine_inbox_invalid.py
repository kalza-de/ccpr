"""An invalid file in `.ccpr-state/inbox/entries/` is named, never read as absent.

A name matching `*.md` there is invalid when it cannot be loaded as an entry
(bad YAML, schema, conflict markers, not UTF-8, no permission, a symlink, a
directory, a FIFO) or its `fingerprint` is missing or differs from the file name.
Every case runs through the real command entry points on throwaway projects with
the shipped recipes, each state alone and next to one healthy open entry.
"""

import json
import re
import shutil
import subprocess

import pytest
from _cli_engine_test_helpers import (
    SHIPPED_DATA_ROOT,
    ccpr_argv,
    ccpr_env,
    copy_src_root,
    git,
    launch_kwargs,
    make_project,
)
from _inbox_entry_states import (
    ENTRIES,
    NAME,
    NEEDS_ROOT_SKIP,
    STATE_PARAMS,
    damage,
    restore_permissions,
    state_by_id,
    valid_text,
)
from hooks.context_helpers import run_context_hook_case

COMMAND_TIMEOUT_SECONDS = 60
TRIAGE_STEPS = ["ingest", "sight", "decide", "transfer"]
CHECK = f"`ccpr check {ENTRIES}`"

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

TOGETHER = pytest.mark.parametrize("together", [False, True], ids=["alone", "next-to-a-healthy-entry"])


def run(root, *args):
    return subprocess.run(
        ccpr_argv(*args),
        capture_output=True,
        text=True,
        timeout=COMMAND_TIMEOUT_SECONDS,
        **launch_kwargs(root),
    )


class Project:
    """A project with a healthy inbox that a test damages."""

    def __init__(self, root, scratch):
        self.root = root
        self.scratch = scratch
        self.entries = root / ENTRIES
        self.healthy_ids = []

    def seed_healthy(self):
        incoming = self.root / ".ccpr-state" / "inbox" / "incoming"
        incoming.mkdir(parents=True, exist_ok=True)
        (incoming / "seed.md").write_text(FINDING, encoding="utf-8")
        ingested = run(self.root, "inbox", "ingest", "--json")
        assert ingested.returncode == 0, ingested.stderr
        self.healthy_ids += json.loads(ingested.stdout)["created"]

    def triage_run(self):
        """Start inbox-triage and do its four steps, so that the gate is due."""
        assert run(self.root, "runs", "start", "inbox-triage").returncode == 0
        for step in TRIAGE_STEPS:
            assert run(self.root, "step", "done", step).returncode == 0
        self.commit_all()

    def commit_all(self):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "state before the damage", "--allow-empty")

    def damage(self, state):
        self.entries.mkdir(parents=True, exist_ok=True)
        return damage(self.entries, state, self.scratch)

    def head(self):
        return git(self.root, "rev-parse", "HEAD")

    def open_ids(self, state):
        """The ids of the open entries that must still be listed, in file-name order."""
        extra = ["ffffffffffffffff"] if state.opens else []
        return sorted([*self.healthy_ids, *extra])


@pytest.fixture
def project(tmp_path):
    root = make_project(tmp_path, source_root=SHIPPED_DATA_ROOT)
    yield Project(root, tmp_path)
    restore_permissions(root / ENTRIES)


def _prepared(project, state, together, *, triage):
    if together:
        project.seed_healthy()
    if triage:
        project.triage_run()
    path = project.damage(state)
    return path, len(project.healthy_ids) + state.opens


def _advice(path):
    return f"invalid entry {path} -- see why with {CHECK}"


def _notice(path):
    return f"inbox: {_advice(path)}, then repair or delete it; the counts above may be too low"


# --- ccpr inbox / ccpr status -------------------------------------------------


@TOGETHER
@pytest.mark.parametrize("state", STATE_PARAMS)
def test_inbox_names_the_invalid_file_after_the_counts_and_exits_0(project, state, together):
    path, opens = _prepared(project, state, together, triage=False)

    plain = run(project.root, "inbox")
    shown = run(project.root, "inbox", "--json")

    assert plain.returncode == 0
    lines = plain.stdout.splitlines()
    assert lines[0] == f"inbox: open={opens} high=0 new={opens}"
    assert lines[1] == _notice(path)
    assert shown.returncode == 0
    payload = json.loads(shown.stdout)
    assert payload["counts"]["invalid"] == [path]
    assert payload["counts"]["open"] == opens
    assert sorted(e["fingerprint"] for e in payload["entries"]) == project.open_ids(state)


@TOGETHER
@pytest.mark.parametrize("state", STATE_PARAMS)
def test_status_names_the_invalid_file_after_the_counts_and_exits_0(project, state, together):
    path, opens = _prepared(project, state, together, triage=True)

    plain = run(project.root, "status")
    shown = run(project.root, "status", "--json")

    assert plain.returncode == 0
    lines = plain.stdout.splitlines()
    index = next(i for i, line in enumerate(lines) if line.startswith("inbox: open="))
    assert lines[index] == f"inbox: open={opens} high=0 new={opens}"
    assert lines[index + 1] == _notice(path)
    assert shown.returncode == 0
    assert json.loads(shown.stdout)["inbox"]["invalid"] == [path]


@pytest.mark.parametrize("state", STATE_PARAMS)
def test_the_notice_prints_no_error_text_and_no_absolute_path(project, state):
    _prepared(project, state, False, triage=False)

    result = run(project.root, "inbox")

    assert str(project.root) not in result.stdout + result.stderr
    assert "Errno" not in result.stdout + result.stderr


def test_the_notice_comes_after_the_cannot_read_line(project):
    project.seed_healthy()
    path = project.damage(state_by_id("empty-file"))
    incoming = project.root / ".ccpr-state" / "inbox" / "incoming"
    shutil.rmtree(incoming)
    incoming.write_text("not a directory", encoding="utf-8")

    lines = run(project.root, "inbox").stdout.splitlines()

    assert lines[1] == "inbox: cannot read .ccpr-state/inbox/incoming -- repair it; the counts above may be too low"
    assert lines[2] == _notice(path)


def test_several_invalid_files_are_joined_by_a_comma_in_name_order(project):
    entries = project.root / ENTRIES
    entries.mkdir(parents=True)
    (entries / "bbbbbbbbbbbbbbbb.md").write_text("", encoding="utf-8")
    (entries / "aaaaaaaaaaaaaaaa.md").write_text("", encoding="utf-8")

    plain = run(project.root, "inbox")
    shown = json.loads(run(project.root, "inbox", "--json").stdout)

    paths = [f"{ENTRIES}/aaaaaaaaaaaaaaaa.md", f"{ENTRIES}/bbbbbbbbbbbbbbbb.md"]
    assert plain.stdout.splitlines()[1] == _notice(", ".join(paths))
    assert shown["counts"]["invalid"] == paths


def test_a_high_entry_with_the_wrong_fingerprint_is_not_counted_high_or_new(project):
    entries = project.root / ENTRIES
    entries.mkdir(parents=True)
    high = valid_text("aaaaaaaaaaaaaaaa").replace("severity: low", "severity: high\nhigh_condition: data_loss")
    (entries / f"{NAME}.md").write_text(high, encoding="utf-8")

    counts = json.loads(run(project.root, "inbox", "--json").stdout)["counts"]

    assert counts == {"open": 0, "high": 0, "new": 0, "incoming": 0, "invalid": [f"{ENTRIES}/{NAME}.md"]}


# --- the controls: what stays valid or ignored --------------------------------


def test_a_healthy_inbox_json_has_exactly_the_four_keys(project):
    project.seed_healthy()

    counts = json.loads(run(project.root, "inbox", "--json").stdout)["counts"]

    assert counts == {"open": 1, "high": 0, "new": 1, "incoming": 0}


@NEEDS_ROOT_SKIP
@pytest.mark.parametrize("mode", [0o444, 0o644])
def test_a_valid_entry_stays_valid_whatever_its_write_permission(project, mode):
    project.seed_healthy()
    (project.entries / f"{project.healthy_ids[0]}.md").chmod(mode)

    plain = run(project.root, "inbox")
    shown = json.loads(run(project.root, "inbox", "--json").stdout)

    assert plain.returncode == 0
    assert "invalid" not in plain.stdout
    assert shown["counts"]["open"] == 1
    assert "invalid" not in shown["counts"]


@pytest.mark.parametrize("name", [".gitkeep", "notes.txt", f"{NAME}.md.reason"])
def test_a_name_that_is_not_an_md_file_stays_ignored(project, name):
    project.seed_healthy()
    (project.entries / name).write_text("not an entry", encoding="utf-8")

    plain = run(project.root, "inbox")
    shown = run(project.root, "inbox", "--json")

    assert "invalid" not in plain.stdout
    assert "invalid" not in json.loads(shown.stdout)["counts"]


@pytest.mark.parametrize("how", ["empty", "missing"])
def test_an_empty_or_missing_entries_directory_means_empty_without_a_warning(project, how):
    if how == "empty":
        project.entries.mkdir(parents=True)

    plain = run(project.root, "inbox")
    shown = json.loads(run(project.root, "inbox", "--json").stdout)

    assert plain.returncode == 0
    assert "invalid" not in plain.stdout
    assert shown["counts"] == {"open": 0, "high": 0, "new": 0, "incoming": 0}


@NEEDS_ROOT_SKIP
def test_an_unreadable_entries_directory_does_not_also_list_its_files_as_invalid(project):
    project.seed_healthy()
    project.entries.chmod(0o444)

    counts = json.loads(run(project.root, "inbox", "--json").stdout)["counts"]

    assert counts["unreadable"] == [ENTRIES]
    assert "invalid" not in counts


# --- file names are free text --------------------------------------------------

HOSTILE_NAME = "bad\nname\x1b[31m.md"
HOSTILE_SHOWN = "bad\\x0aname\\x1b[31m.md"


def _hostile(project):
    project.seed_healthy()
    project.triage_run()
    project.entries.mkdir(parents=True, exist_ok=True)
    (project.entries / HOSTILE_NAME).write_text("", encoding="utf-8")
    return f"{ENTRIES}/{HOSTILE_SHOWN}"


def test_inbox_and_status_escape_control_characters_in_the_file_name(project):
    shown = _hostile(project)

    for command in (("inbox",), ("status",)):
        out = run(project.root, *command).stdout
        assert "\x1b" not in out
        assert f"invalid entry {shown} -- see why with" in out
        assert [line for line in out.splitlines() if line.startswith("inbox: invalid entry")] == [_notice(shown)]


def test_the_gate_detail_escapes_control_characters_in_the_file_name(project):
    shown = _hostile(project)

    result = run(project.root, "gate", "--non-interactive")
    detail = next(
        c
        for c in json.loads(run(project.root, "gate", "--non-interactive", "--json").stdout)["criteria"]
        if c["type"] == "inbox"
    )["detail"]

    assert "\x1b" not in result.stdout + result.stderr
    assert detail.startswith(f"invalid entry {shown} -- see why with")
    assert "\n" not in detail


def test_the_start_refusal_escapes_control_characters_in_the_file_name(project):
    project.entries.mkdir(parents=True)
    (project.entries / HOSTILE_NAME).write_text("", encoding="utf-8")

    result = run(project.root, "runs", "start", "backlog-review")

    assert result.returncode == 1
    assert result.stderr == _refusal(f"{ENTRIES}/{HOSTILE_SHOWN}")


def test_the_session_start_hook_escapes_control_characters_in_the_file_name(project):
    project.entries.mkdir(parents=True)
    (project.entries / HOSTILE_NAME).write_text("", encoding="utf-8")

    result = _session_start(project)

    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "\x1b" not in context
    assert f"inbox invalid entry: {ENTRIES}/{HOSTILE_SHOWN} -- see why with {CHECK}" in context


# --- the gate -------------------------------------------------------------------


def _gate(project):
    result = run(project.root, "gate-manual", "--judge", "exit[1]=pass", "--non-interactive", "--json")
    return result, json.loads(result.stdout)


def _gate_detail(path, ids):
    detail = f"{_advice(path)}, then repair or delete it"
    if ids:
        detail += f"; {len(ids)} open: {', '.join(ids)}"
    return detail


@TOGETHER
@pytest.mark.parametrize("state", STATE_PARAMS)
def test_gate_fails_on_the_inbox_criterion_naming_the_file_and_records_the_attempt(project, state, together):
    path, _ = _prepared(project, state, together, triage=True)
    before = json.loads(run(project.root, "status", "--json").stdout)["gate_attempts"]

    result, report = _gate(project)

    assert "TypeError" not in result.stderr
    assert report["verdict"] == "failed"
    inbox_result = next(c for c in report["criteria"] if c["type"] == "inbox")
    assert inbox_result["status"] == "fail"
    assert inbox_result["detail"] == _gate_detail(path, project.open_ids(state))
    status = json.loads(run(project.root, "status", "--json").stdout)
    assert status["gate_attempts"] == before + 1
    assert inbox_result["id"] in status["last_gate"]["failed"]
    run_file = project.root / ".ccpr-state" / "runs" / f"{status['run']}.md"
    assert "gate_attempts: 1" in run_file.read_text(encoding="utf-8")


@pytest.mark.parametrize("state", STATE_PARAMS)
def test_plain_gate_shows_the_inbox_criterion_failing_with_the_file(project, state):
    path, _ = _prepared(project, state, False, triage=True)

    result = run(project.root, "gate", "--non-interactive", "--json")

    inbox_result = next(c for c in json.loads(result.stdout)["criteria"] if c["type"] == "inbox")
    assert (inbox_result["status"], inbox_result["detail"]) == ("fail", _gate_detail(path, project.open_ids(state)))


def test_gate_with_an_entry_without_a_fingerprint_does_not_end_in_a_type_error(project):
    project.entries.mkdir(parents=True)
    project.triage_run()
    (project.entries / f"{NAME}.md").write_text(valid_text().replace(f"fingerprint: {NAME}\n", ""), encoding="utf-8")

    result = run(project.root, "gate", "--non-interactive", "--json")

    assert "TypeError" not in result.stderr
    assert "unexpected" not in result.stderr
    assert next(c for c in json.loads(result.stdout)["criteria"] if c["type"] == "inbox")["status"] == "fail"


def test_gate_puts_the_cannot_read_problem_before_the_invalid_file_before_the_open_ones(project):
    project.seed_healthy()
    project.triage_run()
    project.damage(state_by_id("empty-file"))
    incoming = project.root / ".ccpr-state" / "inbox" / "incoming"
    shutil.rmtree(incoming)
    incoming.write_text("not a directory", encoding="utf-8")

    _, report = _gate(project)

    detail = next(c for c in report["criteria"] if c["type"] == "inbox")["detail"]
    assert detail == (
        "cannot read .ccpr-state/inbox/incoming -- repair it; "
        f"{_gate_detail(f'{ENTRIES}/{NAME}.md', project.healthy_ids)}"
    )


# --- runs start with requires: [inbox-empty] -----------------------------------


def _refusal(path):
    return (
        "ccpr runs: error: recipe 'backlog-review' starts only with an empty inbox, "
        f"but found an invalid entry {path} -- see why with {CHECK}, repair or delete it, then start again\n"
    )


@TOGETHER
@pytest.mark.parametrize("state", STATE_PARAMS)
def test_start_is_refused_with_the_exact_message_and_writes_nothing(project, state, together):
    if together:
        project.seed_healthy()
    project.commit_all()
    path = project.damage(state)
    head = project.head()

    result = run(project.root, "runs", "start", "backlog-review")

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == _refusal(path)
    assert "inbox-triage" not in result.stderr
    assert not (project.root / ".ccpr-state" / "runs").exists()
    assert project.head() == head


@TOGETHER
@pytest.mark.parametrize("state", STATE_PARAMS)
def test_start_at_a_phase_is_refused_with_the_same_message(project, state, together):
    if together:
        project.seed_healthy()
    path = project.damage(state)
    head = project.head()

    result = run(project.root, "runs", "start", "backlog-review", "--at-phase", "retro", "--reason", "mid-flow")

    assert (result.returncode, result.stderr) == (1, _refusal(path))
    assert "inbox-triage" not in result.stderr
    assert not (project.root / ".ccpr-state" / "runs").exists()
    assert project.head() == head


def test_start_names_cannot_read_before_the_invalid_file(project):
    project.damage(state_by_id("empty-file"))
    incoming = project.root / ".ccpr-state" / "inbox" / "incoming"
    incoming.write_text("not a directory", encoding="utf-8")

    result = run(project.root, "runs", "start", "backlog-review")

    assert result.stderr == (
        "ccpr runs: error: recipe 'backlog-review' starts only with an empty inbox, "
        "but cannot read .ccpr-state/inbox/incoming -- repair it, then start again\n"
    )


# --- the session-start hook ------------------------------------------------------


def _session_start(project):
    env = ccpr_env(copy_src_root(project.root))
    env["CLAUDE_PROJECT_DIR"] = str(project.root)
    payload = json.dumps({"session_id": "s1", "cwd": str(project.root), "hook_event_name": "SessionStart"})
    return run_context_hook_case("session-start", payload, env=env)


@TOGETHER
@pytest.mark.parametrize("state", STATE_PARAMS)
def test_session_start_names_the_invalid_file_and_exits_0(project, state, together):
    path, opens = _prepared(project, state, together, triage=False)

    result = _session_start(project)

    assert result.returncode == 0
    part = f"inbox invalid entry: {path} -- see why with {CHECK}"
    assert part in result.stdout
    if together:
        assert f"| {part}" in result.stdout
        assert f"Inbox: {opens} open (0 high), {opens} new since last time | " in result.stdout


def test_session_start_has_no_invalid_line_for_a_healthy_inbox(project):
    project.seed_healthy()

    result = _session_start(project)

    assert result.returncode == 0
    assert "inbox invalid entry:" not in result.stdout


# --- the way out named in the message ----------------------------------------------


def _command_in(message):
    quoted = re.search(r"`ccpr (check [^`]+)`", message)
    assert quoted, message
    return quoted.group(1).split()


def _delete(path):
    if path.is_dir() and not path.is_symlink():
        path.rmdir()
    else:
        path.unlink()


def _track(project, relative):
    """Commit the damaged file if git can; some states (a FIFO, no permission) are not trackable."""
    subprocess.run(["git", "-C", str(project.root), "add", "-A"], capture_output=True)
    tracked = (
        subprocess.run(
            ["git", "-C", str(project.root), "ls-files", "--error-unmatch", relative], capture_output=True
        ).returncode
        == 0
    )
    if tracked:
        git(project.root, "commit", "-q", "-m", "the damaged file", "--allow-empty")
    return tracked


@pytest.mark.parametrize("state", STATE_PARAMS)
def test_the_printed_check_names_the_file_and_deleting_it_gets_past_the_gate_and_ingest_commits(project, state):
    project.triage_run()
    path = project.damage(state)
    tracked = _track(project, path)
    notice = run(project.root, "inbox").stdout.splitlines()[1]

    shown = run(project.root, *_command_in(notice))
    _delete(project.root / path)
    again = run(project.root, *_command_in(notice))
    ingest = run(project.root, "inbox", "ingest")
    tree = git(project.root, "status", "--porcelain")
    committed = git(project.root, "log", "-1", "--format=%s")
    listed = git(project.root, "ls-files").splitlines()
    _, report = _gate(project)

    assert shown.returncode == 1
    assert path in shown.stdout
    assert again.returncode != 1
    assert path not in again.stdout
    assert ingest.returncode == 0, ingest.stderr
    assert tree == ""
    if tracked:
        assert committed == "chore(ccpr): inbox ingest\n"
        assert path not in listed
    detail = next(c for c in report["criteria"] if c["type"] == "inbox")["detail"]
    assert "invalid entry" not in detail
    if not state.opens:
        assert detail == "no open inbox entry, nothing waiting in incoming/"


@pytest.mark.parametrize("state", STATE_PARAMS)
def test_deleting_the_file_as_the_start_refusal_says_lets_the_start_through(project, state):
    path = project.damage(state)
    refusal = run(project.root, "runs", "start", "backlog-review").stderr
    assert "repair or delete it, then start again" in refusal
    _command_in(refusal)

    _delete(project.root / path)
    started = run(project.root, "runs", "start", "backlog-review")

    if state.opens:
        assert started.returncode == 1
        assert "invalid entry" not in started.stderr
    else:
        assert started.returncode == 0, started.stderr


def test_deleting_a_tracked_file_not_yet_ingested_lets_the_start_through(project):
    path = project.damage(state_by_id("invalid-yaml"))
    assert _track(project, path)

    _delete(project.root / path)
    started = run(project.root, "runs", "start", "backlog-review")

    assert git(project.root, "status", "--porcelain", "--", path).startswith(" D ")
    assert started.returncode == 0, started.stderr


@NEEDS_ROOT_SKIP
@pytest.mark.parametrize(
    "state_id",
    [
        "invalid-yaml",
        "no-frontmatter",
        "missing-field",
        "no-fingerprint",
        "fingerprint-differs-from-the-name",
        "mode-000",
    ],
)
def test_repairing_the_file_as_the_message_says_reads_it_as_an_open_entry_again(project, state_id):
    state = state_by_id(state_id)
    path = project.damage(state)
    tracked = _track(project, path)
    assert run(project.root, "inbox", "--json").returncode == 0

    (project.root / path).chmod(0o644)
    (project.root / path).write_text(valid_text(), encoding="utf-8")
    plain = run(project.root, "inbox")
    start = run(project.root, "runs", "start", "backlog-review")
    ingest = run(project.root, "inbox", "ingest")

    assert plain.stdout.splitlines()[0] == "inbox: open=1 high=0 new=1"
    assert "invalid" not in plain.stdout
    assert "invalid entry" not in start.stderr
    assert ingest.returncode == 0, ingest.stderr
    if tracked:
        assert git(project.root, "log", "-1", "--format=%s") == "chore(ccpr): inbox ingest\n"
        assert git(project.root, "show", f"HEAD:{path}") == valid_text()


def _conflict(project):
    """An entry resolved differently on two branches, merged: the file holds conflict markers."""
    project.seed_healthy()
    project.triage_run()
    entry = project.healthy_ids[0]
    base = git(project.root, "rev-parse", "--abbrev-ref", "HEAD").strip()
    git(project.root, "checkout", "-q", "-b", "side")
    assert run(project.root, "inbox", "resolve", entry, "--ref", "IC-1").returncode == 0
    git(project.root, "checkout", "-q", base)
    assert run(project.root, "inbox", "resolve", entry, "--reject", "no action needed").returncode == 0
    merge = subprocess.run(["git", "-C", str(project.root), "merge", "side"], capture_output=True, text=True)
    assert merge.returncode == 1
    return f"{ENTRIES}/{entry}.md"


def test_a_merge_conflict_in_an_entry_is_named_while_the_merge_runs_and_resolving_it_lets_the_gate_read_the_entry(
    project,
):
    path = _conflict(project)
    assert "<<<<<<<" in (project.root / path).read_text(encoding="utf-8")

    notice = run(project.root, "inbox").stdout.splitlines()[1]
    shown = run(project.root, *_command_in(notice))
    git(project.root, "checkout", "--ours", "--", path)
    git(project.root, "add", path)
    git(project.root, "commit", "-q", "--no-edit")
    _, report = _gate(project)

    assert notice == _notice(path)
    assert shown.returncode == 1
    assert path in shown.stdout
    inbox_result = next(c for c in report["criteria"] if c["type"] == "inbox")
    assert (inbox_result["status"], inbox_result["detail"]) == (
        "pass",
        "no open inbox entry, nothing waiting in incoming/",
    )
    entry = json.loads(run(project.root, "inbox", "--json", "--all").stdout)["entries"][0]
    assert (entry["status"], entry["reason"]) == ("rejected", "no action needed")


def test_committed_conflict_markers_keep_the_gate_failing_until_the_file_is_deleted_and_ingest_commits_it(project):
    path = _conflict(project)
    git(project.root, "add", "-A")
    git(project.root, "commit", "-q", "--no-edit")

    failing = _gate(project)[1]
    (project.root / path).unlink()
    ingest = run(project.root, "inbox", "ingest")
    tree = git(project.root, "status", "--porcelain")
    committed = git(project.root, "log", "-1", "--format=%s")
    passing = _gate(project)[1]

    detail = next(c for c in failing["criteria"] if c["type"] == "inbox")["detail"]
    assert detail == _gate_detail(path, [])
    assert ingest.returncode == 0, ingest.stderr
    assert tree == ""
    assert committed == "chore(ccpr): inbox ingest\n"
    assert next(c for c in passing["criteria"] if c["type"] == "inbox")["status"] == "pass"
