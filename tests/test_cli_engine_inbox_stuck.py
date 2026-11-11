"""A `*.md` in `incoming/` that `ingest` skips for good is named with its reason and
the advice is to repair or remove it by hand, never to run `ingest` again.

Each reader runs once through its real entry point with a directory named `x.md`
(`ccpr inbox`, `status`, `gate`, `runs start backlog-review`, the session-start
hook); a symlink pins the same wording through `ccpr inbox`.
"""

import json

import pytest
from hooks.context_helpers import run_context_hook_case

from _cli_engine_test_helpers import SHIPPED_DATA_ROOT, ccpr_env, copy_src_root, git, make_project, run_ccpr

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

STUCK_DIRECTORY = "incoming/x.md (not a regular file)"
ADVICE = "-- repair or remove it by hand -- ingest cannot read it"
STUCK_PART = f"1 stuck in incoming/: {STUCK_DIRECTORY} {ADVICE}"
WAITING_PART = "1 incoming, not yet ingested -- run `ccpr inbox ingest`"


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path, source_root=SHIPPED_DATA_ROOT)


def _incoming(project):
    path = project / ".ccpr-state" / "inbox" / "incoming"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _stick_directory(project):
    (_incoming(project) / "x.md").mkdir()


def _commit(project):
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "state", "--allow-empty")


def test_inbox_names_a_stuck_directory_and_does_not_advise_ingest(project):
    _stick_directory(project)

    result = run_ccpr(project, "inbox")

    assert result.returncode == 0
    assert STUCK_PART in result.stdout
    assert "run `ccpr inbox ingest`" not in result.stdout


def test_inbox_names_a_stuck_symlink_with_the_same_advice(project, tmp_path):
    target = tmp_path / "outside.md"
    target.write_text(FINDING, encoding="utf-8")
    (_incoming(project) / "x.md").symlink_to(target)

    result = run_ccpr(project, "inbox")

    assert f"1 stuck in incoming/: incoming/x.md (a symlink) {ADVICE}" in result.stdout
    assert "run `ccpr inbox ingest`" not in result.stdout


def test_inbox_json_has_the_stuck_list_only_when_a_file_is_stuck(project):
    healthy = json.loads(run_ccpr(project, "inbox", "--json").stdout)["counts"]
    _stick_directory(project)
    stuck = json.loads(run_ccpr(project, "inbox", "--json").stdout)["counts"]

    assert "stuck" not in healthy
    assert (stuck["incoming"], stuck["stuck"]) == (0, [STUCK_DIRECTORY])


def test_inbox_after_ingest_still_names_the_stuck_file(project):
    _stick_directory(project)
    ingest = run_ccpr(project, "inbox", "ingest")

    assert ingest.returncode == 0
    assert "skipped" in ingest.stdout
    assert STUCK_PART in run_ccpr(project, "inbox").stdout


def test_one_waiting_and_one_stuck_file_show_both_parts(project):
    (_incoming(project) / "a.md").write_text(FINDING, encoding="utf-8")
    _stick_directory(project)

    result = run_ccpr(project, "inbox")

    assert f"{WAITING_PART}; {STUCK_PART}" in result.stdout


def test_status_names_the_stuck_file(project):
    assert run_ccpr(project, "runs", "start", "bugfix").returncode == 0
    _stick_directory(project)

    result = run_ccpr(project, "status")

    assert STUCK_PART in result.stdout
    assert "run `ccpr inbox ingest`" not in result.stdout


def test_session_start_hook_line_names_the_stuck_file(project):
    _stick_directory(project)
    env = ccpr_env(copy_src_root(project))
    env["CLAUDE_PROJECT_DIR"] = str(project)
    payload = json.dumps({"session_id": "s1", "cwd": str(project), "hook_event_name": "SessionStart"})

    result = run_context_hook_case("session-start", payload, env=env)

    assert result.returncode == 0
    assert f"Inbox: {STUCK_PART}" in result.stdout


def test_gate_inbox_criterion_fails_naming_the_stuck_file(project):
    assert run_ccpr(project, "runs", "start", "inbox-triage").returncode == 0
    for step in ["ingest", "sight", "decide", "transfer"]:
        assert run_ccpr(project, "step", "done", step).returncode == 0
    _stick_directory(project)

    result = run_ccpr(project, "gate-manual", "--judge", "exit[1]=pass", "--non-interactive", "--json")

    report = json.loads(result.stdout)
    inbox_result = next(c for c in report["criteria"] if c["type"] == "inbox")
    assert inbox_result["status"] == "fail"
    assert inbox_result["detail"] == STUCK_PART
    assert report["verdict"] == "failed"


def test_start_of_an_inbox_empty_recipe_is_refused_naming_the_stuck_file(project):
    _stick_directory(project)
    _commit(project)

    result = run_ccpr(project, "runs", "start", "backlog-review")

    assert result.returncode == 1
    assert (
        result.stderr
        == f"ccpr runs: error: recipe 'backlog-review' starts only with an empty inbox, but {STUCK_PART}\n"
    )
    assert "inbox-triage" not in result.stderr
    assert not (project / ".ccpr-state" / "runs").exists()


def test_start_refusal_with_a_waiting_and_a_stuck_file_has_both_parts(project):
    (_incoming(project) / "a.md").write_text(FINDING, encoding="utf-8")
    _stick_directory(project)
    _commit(project)

    result = run_ccpr(project, "runs", "start", "backlog-review")

    assert result.returncode == 1
    assert (
        "but 0 open and 1 waiting in incoming/ -- work them off first with `ccpr runs start inbox-triage`; "
        f"{STUCK_PART}\n"
    ) in result.stderr


HOSTILE_NAME = "bad\nname\x1b[31m.md"
HOSTILE_SHOWN = "bad\\x0aname\\x1b[31m.md"
HOSTILE_STUCK_PART = f"1 stuck in incoming/: incoming/{HOSTILE_SHOWN} (not a regular file) {ADVICE}"


def _stick_hostile_directory(project):
    (_incoming(project) / HOSTILE_NAME).mkdir()


def test_inbox_escapes_control_characters_in_a_stuck_file_name(project):
    _stick_hostile_directory(project)

    out = run_ccpr(project, "inbox").stdout

    assert "\x1b" not in out
    assert "bad\nname" not in out
    assert HOSTILE_STUCK_PART in out


def test_session_start_hook_line_escapes_control_characters_in_a_stuck_file_name(project):
    _stick_hostile_directory(project)
    env = ccpr_env(copy_src_root(project))
    env["CLAUDE_PROJECT_DIR"] = str(project)
    payload = json.dumps({"session_id": "s1", "cwd": str(project), "hook_event_name": "SessionStart"})

    result = run_context_hook_case("session-start", payload, env=env)

    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "\x1b" not in context
    assert "bad\nname" not in context
    assert f"Inbox: {HOSTILE_STUCK_PART}" in context
