"""While git is stopped in the middle of a merge, rebase, cherry-pick, revert or
am, no writing `ccpr` command touches anything (IC-122): it refuses up front,
before it changes a file or asks a tracker. Read-only commands keep working. A
leftover `index.lock` is refused the same way, with the way out named.
"""

import json
import shutil
import subprocess
import sys

import pytest
from ccpr import cli
from _cli_engine_test_helpers import git, make_project, run_ccpr
from _git_operation_helpers import OPERATION_NAMES, add_conflicting_branches, start_stopped_operation

WRITING_COMMANDS = [
    ("runs", "start", "bugfix"),
    ("step", "done", "investigate"),
    ("outcome", "bug"),
    ("gate", "--judge", "exit[0]=pass"),
    ("item", "set", "ITEM", "--state", "done"),
    ("item", "add", "--title", "t", "--type", "task", "--priority", "medium"),
    ("milestone", "add", "--name", "m", "--due", "2030-01-01"),
    ("inbox", "ingest"),
    ("decide", "d-1", "abort"),
]


@pytest.fixture
def project_with_run(tmp_path):
    """A project with an open `bugfix` run and one work item, everything committed,
    and two diverged branches ready for a conflicting operation.
    """
    project_root = make_project(tmp_path)
    added = run_ccpr(
        project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json"
    )
    assert added.returncode == 0, added.stderr
    item = json.loads(added.stdout)["fields"]["id"]
    assert run_ccpr(project_root, "runs", "start", "bugfix").returncode == 0
    git(project_root, "add", "-A", "--", ".ccpr-state")
    if subprocess.run(["git", "-C", str(project_root), "diff", "--cached", "--quiet"]).returncode != 0:
        git(project_root, "commit", "-q", "-m", "state")
    add_conflicting_branches(project_root)
    return project_root, item


def _snapshot(project_root):
    state = project_root / ".ccpr-state"
    files = {str(p.relative_to(project_root)): p.read_bytes() for p in sorted(state.rglob("*")) if p.is_file()}
    return {
        "files": files,
        "log": git(project_root, "log", "--all", "--format=%H"),
        "head": git(project_root, "rev-parse", "HEAD"),
        "index": git(project_root, "ls-files", "-s"),
        "cached": git(project_root, "diff", "--cached"),
    }


def _arguments(command, item):
    return [item if arg == "ITEM" else arg for arg in command]


@pytest.mark.parametrize("operation", list(OPERATION_NAMES))
def test_every_writing_command_refuses_and_changes_nothing_while_git_is_stopped_in_an_operation(project_with_run, operation):
    project_root, item = project_with_run
    start_stopped_operation(project_root, operation)
    before = _snapshot(project_root)

    for command in WRITING_COMMANDS:
        result = run_ccpr(project_root, *_arguments(command, item))

        assert result.returncode != 0, command
        assert f"a {OPERATION_NAMES[operation]} is in progress" in result.stderr, (command, result.stderr)
        assert "--abort" in result.stderr, command
        assert _snapshot(project_root) == before, command


def test_a_read_only_command_still_works_during_a_merge(project_with_run):
    project_root, item = project_with_run
    start_stopped_operation(project_root, "merge")

    for command in (("status",), ("next",), ("runs",), ("inbox",), ("item", "list"), ("item", "show", item), ("milestone", "list"), ("sprint", "list"), ("roadmap",)):
        result = run_ccpr(project_root, *command)

        assert result.returncode == 0, (command, result.stderr)


def test_check_and_help_work_during_a_merge(project_with_run):
    project_root, _item = project_with_run
    start_stopped_operation(project_root, "merge")

    assert run_ccpr(project_root, "--help").returncode == 0
    assert run_ccpr(project_root, "check", ".ccpr/recipes").returncode == 0


def test_a_command_in_a_project_that_is_not_a_git_repository_is_not_blocked_by_the_check(tmp_path):
    project_root = make_project(tmp_path)
    # Not a repo: the precondition has nothing to look at and the command runs its own course.
    shutil.rmtree(project_root / ".git")

    result = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium")

    assert "in progress" not in result.stderr and "index is locked" not in result.stderr


def test_a_leftover_index_lock_is_refused_with_the_fix_named_and_the_command_works_once_it_is_gone(project_with_run):
    project_root, item = project_with_run
    lock = project_root / ".git" / "index.lock"
    lock.write_text("")

    refused = run_ccpr(project_root, "item", "set", item, "--state", "done")

    assert refused.returncode != 0
    assert f"git index is locked: {lock}" in refused.stderr
    assert "If no git process is running, delete it." in refused.stderr
    assert lock.exists()

    lock.unlink()
    assert run_ccpr(project_root, "item", "set", item, "--state", "done").returncode == 0


def test_the_project_flag_picks_the_repository_that_is_checked(project_with_run, tmp_path):
    project_root, _item = project_with_run
    start_stopped_operation(project_root, "merge")
    ccpr_bin = project_root / ".ccpr" / "bin" / "ccpr"

    result = subprocess.run(
        [sys.executable, str(ccpr_bin), "item", "add", "--project", str(project_root), "--title", "t", "--type", "task", "--priority", "medium"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
    )

    assert result.returncode != 0
    assert "a merge is in progress" in result.stderr


@pytest.mark.parametrize(
    "argv, read_only",
    [
        (["status"], True),
        (["runs", "--json"], True),
        (["runs", "select", "x"], True),
        (["runs", "start", "bugfix"], False),
        (["runs", "bind", "x"], False),
        (["inbox"], True),
        (["inbox", "resolve", "x"], False),
        (["item", "list"], True),
        (["item", "set", "x"], False),
        (["item"], False),
        (["config", "show"], True),
        (["config", "write"], False),
        (["gate"], False),
        (["gate", "--help"], True),
        (["a-command-added-later"], False),
    ],
)
def test_only_the_listed_commands_and_subcommands_count_as_read_only(argv, read_only):
    assert cli._is_read_only(argv) is read_only
