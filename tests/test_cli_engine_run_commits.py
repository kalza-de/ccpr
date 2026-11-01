"""Every engine command that changes run state commits exactly the run file,
right away (IC-122): afterwards the run store is clean, history grew by one
commit with the engine's subject, and a user's `git commit -am` never finds a
run file to sweep into its own commit.
"""

import json

import pytest
from _cli_engine_test_helpers import commit_all, git, make_project, run_ccpr
from ccpr.install.layout import STATE_GITIGNORE

PASS = ("gate-manual", "--judge", "exit[0]=pass")
FAIL = ("gate-manual", "--judge", "exit[0]=fail:not ready")

# triage -> fix -> review -> retro, each gated; every phase has one step
TO_FIX = [
    ("runs", "start", "bugfix"),
    ("step", "done", "investigate"),
    ("outcome", "bug"),
    PASS,
]
TO_RETRO = [
    *TO_FIX,
    ("step", "done", "implement"),
    PASS,
    ("step", "done", "code-review"),
    PASS,
]
THREE_FAILURES = [
    ("runs", "start", "bugfix"),
    ("step", "done", "investigate"),
    ("outcome", "bug"),
    FAIL,
    FAIL,
]
SPRINT_PHASE_PASSED = [
    ("runs", "start", "sprint-loop"),
    ("sprint", "start"),
    ("step", "done", "implement"),
    PASS,
]

# (id, setup, command, event)
SCENARIOS = [
    ("start", [], ("runs", "start", "bugfix"), "start"),
    ("step-done", TO_FIX[:1], ("step", "done", "investigate"), "step-done"),
    ("outcome", TO_FIX[:2], ("outcome", "bug"), "outcome"),
    ("gate-fail", TO_FIX[:3], FAIL, "gate-fail"),
    ("gate-fail-opens-decision", THREE_FAILURES, FAIL, "gate-fail"),
    ("gate-pass", TO_FIX[:3], PASS, "gate-pass"),
    ("gate-pass-final", [*TO_RETRO, ("step", "done", "write-retro")], PASS, "gate-pass"),
    ("gate-pass-opens-repeat-decision", SPRINT_PHASE_PASSED[:3], PASS, "gate-pass"),
    ("decide-retry", [*THREE_FAILURES, FAIL], ("decide", "DECISION", "retry"), "gate-decision"),
    ("decide-repeat", SPRINT_PHASE_PASSED, ("decide", "DECISION", "next-iteration"), "decision"),
    ("sprint-start", SPRINT_PHASE_PASSED[:1], ("sprint", "start"), "sprint"),
]


def _run_json(project_root, command):
    result = run_ccpr(project_root, *command)
    expected = 1 if command == FAIL else 0  # a failed gate is reported with exit 1
    assert result.returncode == expected, (command, result.stderr)
    return result


def _open_decision(project_root):
    [decision_id] = json.loads(run_ccpr(project_root, "status", "--json").stdout)["decisions_open"]
    return decision_id


def _commands_with_decision(project_root, command):
    if "DECISION" not in command:
        return command
    return tuple(_open_decision(project_root) if arg == "DECISION" else arg for arg in command)


def _commit_count(project_root):
    return int(git(project_root, "rev-list", "--count", "HEAD"))


def _run_id(project_root):
    return json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"][0]["run"]


def _assert_one_engine_commit(project_root, before, event, *, other_commits=0, run_commit="HEAD"):
    """The run file's commit (`run_commit`) holds only the run file; `other_commits`
    are the commits of the state files the same command wrote (a sprint list, a
    mirrored work item).
    """
    assert git(project_root, "status", "--porcelain", "--", ".ccpr-state/runs") == ""
    assert _commit_count(project_root) == before + 1 + other_commits
    subject = git(project_root, "log", "-1", "--format=%s", run_commit).strip()
    assert subject == f"chore(ccpr): {_run_id(project_root)} {event}"
    assert git(project_root, "show", "--name-only", "--format=", run_commit).split() == [
        f".ccpr-state/runs/{_run_id(project_root)}.md"
    ]


@pytest.mark.parametrize("setup, command, event", [s[1:] for s in SCENARIOS], ids=[s[0] for s in SCENARIOS])
def test_an_engine_command_commits_exactly_the_run_file_and_leaves_the_run_store_clean(tmp_path, setup, command, event):
    project_root = make_project(tmp_path)
    state = project_root / ".ccpr-state"  # as `ccpr init` leaves it: the store's lock file is ignored
    state.mkdir(exist_ok=True)
    (state / ".gitignore").write_text(STATE_GITIGNORE, encoding="utf-8")
    commit_all(project_root, "ignore state locks")
    for step in setup:
        _run_json(project_root, _commands_with_decision(project_root, step))
    before = _commit_count(project_root)

    _run_json(project_root, _commands_with_decision(project_root, command))

    # `sprint start` first commits the sprint list it creates; `decide` on the sprint branch
    # records the decision there and then adds the merge commit on the base branch
    if event == "decision":
        _assert_one_engine_commit(project_root, before, event, other_commits=1, run_commit="HEAD^2")
        return
    _assert_one_engine_commit(project_root, before, event, other_commits=1 if event == "sprint" else 0)


def test_runs_bind_commits_exactly_the_run_file_and_leaves_the_run_store_clean(tmp_path):
    project_root = make_project(tmp_path)
    added = _run_json(project_root, ("item", "add", "--title", "e", "--type", "epic", "--priority", "medium", "--json"))
    epic = json.loads(added.stdout)["fields"]["id"]
    _run_json(project_root, ("runs", "start", "planning-later"))
    before = _commit_count(project_root)

    _run_json(project_root, ("runs", "bind", epic))

    # the mirror then sets the epic in-progress: its own commit, after the run file's
    _assert_one_engine_commit(project_root, before, "bind", other_commits=1, run_commit="HEAD~1")


def test_a_user_commit_of_all_tracked_changes_after_engine_commands_contains_no_run_file(tmp_path):
    project_root = make_project(tmp_path)
    _run_json(project_root, ("runs", "start", "bugfix"))
    _run_json(project_root, ("step", "done", "investigate"))
    (project_root / "ccpr.config.yml").write_text(
        (project_root / "ccpr.config.yml").read_text() + "# touched\n", encoding="utf-8"
    )

    git(project_root, "commit", "-q", "-am", "user work")

    assert git(project_root, "show", "--name-only", "--format=", "HEAD").split() == ["ccpr.config.yml"]
