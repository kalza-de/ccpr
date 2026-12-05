"""`runs.take_over`: continue an open run with `worktree: true` in this clone: refusals first (nothing changes),
then the worktree and its setup, then the tracker (`in-progress`, assignee = the acting login).
"""

import sys
from pathlib import Path

import pytest

from ccpr.engine import runs, worktrees
from ccpr.engine.worktrees import WorktreeError, WorktreeSetupError

from _claiming_test_helpers import AssigneeProvider
from _engine_test_helpers import (
    FILES_WORK_ITEMS_CONFIG,
    commit_all,
    git,
    init_repo,
    make_resolution,
    make_work_item,
)

MARKER_SETUP = f'{sys.executable} -c \'open("setup-ran", "w").write("ok")\''
FAILING_SETUP = f"{sys.executable} -c 'import sys; sys.exit(3)'"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    (root / ".gitignore").write_text("setup-ran\n")
    commit_all(root, "initial project state")
    return root


def _resolution(worktree=True):
    return make_resolution("change", ["build", "review"], worktree=worktree, work_item_mode="optional")


@pytest.fixture
def tracker(project, monkeypatch):
    provider = AssigneeProvider(project)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: provider)
    return provider


def _wt(project, run_id):
    return worktrees.worktrees_dir(project) / run_id


def _handed_over_run(project, work_item=None, worktree=True):
    """An open run whose worktree is gone (as in a clone that only has the run file) and whose local branch is there."""
    state = runs.start(
        _resolution(worktree), "change", project, work_item=work_item, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    if worktree:
        git(project, "worktree", "remove", "--force", str(_wt(project, state.run)))
    return state


def _snapshot(project):
    return (
        git(project, "rev-parse", "HEAD"),
        git(project, "for-each-ref", "refs"),
        git(project, "worktree", "list", "--porcelain"),
        git(project, "status", "--porcelain"),
    )


def _take_over(project, run_id, **kwargs):
    return runs.take_over(_resolution(), project, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG, **kwargs)


def _refused(project, run_id, error):
    before = _snapshot(project)
    with pytest.raises(error) as raised:
        _take_over(project, run_id)
    assert _snapshot(project) == before
    return str(raised.value)


def test_the_worktree_is_made_on_the_run_branch_and_the_setup_runs(project):
    state = _handed_over_run(project)

    result = _take_over(project, state.run, setup_command=MARKER_SETUP)

    assert result.run_state.run == state.run
    assert Path(result.worktree.worktree) == _wt(project, state.run)
    assert result.worktree.source == "local-branch"
    assert result.worktree.setup == {"command": MARKER_SETUP, "status": "ok"}
    assert (_wt(project, state.run) / "setup-ran").exists()
    assert result.assignee is None


def test_unknown_run(project):
    message = _refused(project, "change-0000", runs.RunNotFoundError)

    assert "change-0000" in message


def test_closed_run(project):
    state = _handed_over_run(project)
    runs.close(project, state.run, "aborted", work_items_config=FILES_WORK_ITEMS_CONFIG)

    message = _refused(project, state.run, runs.RunNotOpenError)

    assert f"run {state.run!r} is 'closed', not open" in message


def test_run_without_worktree(project):
    state = _handed_over_run(project, worktree=False)

    message = _refused(project, state.run, runs.TakeOverRefusedError)

    assert f"run {state.run} has no worktree of its own" in message


def test_sprint_worktree_run(project):
    state = _handed_over_run(project, worktree=False)
    runs.update(project, state.run, "test", sprint_worktree=True)

    message = _refused(project, state.run, runs.TakeOverRefusedError)

    assert "has its sprint in a sprint worktree" in message


def test_worktrees_not_ignored(project):
    state = _handed_over_run(project)
    (project / ".git" / "info" / "exclude").write_text("", encoding="utf-8")

    message = _refused(project, state.run, WorktreeError)

    assert "does not ignore .ccpr-worktrees/" in message


def test_a_worktree_still_in_the_old_location_is_refused(project):
    state = runs.start(_resolution(), "change", project)
    old = worktrees.legacy_worktrees_dir(project) / state.run
    old.parent.mkdir(exist_ok=True)
    git(project, "worktree", "move", str(_wt(project, state.run)), str(old))

    message = _refused(project, state.run, worktrees.LegacyWorktreeLocationError)

    assert "still in the old location" in message


def test_a_run_whose_recipe_is_gone_is_refused(project):
    state = _handed_over_run(project)
    before = _snapshot(project)
    other = make_resolution("other", ["build"], worktree=True)

    with pytest.raises(runs.CcprMismatchError) as raised:
        runs.take_over(other, project, state.run)

    assert "no longer has the recipe 'change'" in str(raised.value)
    assert _snapshot(project) == before


def test_a_failing_setup_leaves_the_tracker_alone_and_the_worktree_removed(project, tracker):
    item = make_work_item(project, state="open")
    state = _handed_over_run(project, work_item=item)
    tracker.assignees.clear()
    tracker.assignee_writes.clear()

    with pytest.raises(WorktreeSetupError):
        _take_over(project, state.run, setup_command=FAILING_SETUP)

    assert not _wt(project, state.run).exists()
    assert tracker.assignee_writes == []


def test_a_failing_login_lookup_is_raised_before_the_worktree_is_made(project, tracker, monkeypatch):
    item = make_work_item(project, state="open")
    state = _handed_over_run(project, work_item=item)

    def broken_login():
        raise runs.workitems.WorkItemError("credentials file is unreadable")

    monkeypatch.setattr(tracker, "acting_login", broken_login)
    before = _snapshot(project)

    with pytest.raises(runs.workitems.WorkItemError, match="credentials file is unreadable"):
        _take_over(project, state.run, setup_command=MARKER_SETUP)

    assert not _wt(project, state.run).exists()
    assert _snapshot(project) == before


def test_assignee_set_to_acting_login(project, tracker):
    item = make_work_item(project, state="open")
    state = _handed_over_run(project, work_item=item)
    tracker.assignees[item] = "someone-else"

    result = _take_over(project, state.run)

    assert result.assignee == "me"
    assert tracker.get_item(item).assignee == "me"
    assert tracker.get_item(item).fields.state == "in-progress"


def test_files_provider_sets_no_assignee(project):
    item = make_work_item(project, state="open")
    state = _handed_over_run(project, work_item=item)

    result = _take_over(project, state.run)

    assert result.assignee is None
    assert _wt(project, state.run).is_dir()


def test_run_without_work_item_skips_tracker(project, monkeypatch):
    state = _handed_over_run(project)

    def no_provider(*args, **kwargs):
        raise AssertionError("the tracker must not be asked for a run without a work item")

    monkeypatch.setattr(runs.workitems, "get_provider", no_provider)
    monkeypatch.setattr(runs.workitems, "get_checked_provider", no_provider)

    result = _take_over(project, state.run)

    assert result.assignee is None


def test_tracker_failure_keeps_worktree_and_names_item_set(project, tracker):
    item = make_work_item(project, state="open")
    state = _handed_over_run(project, work_item=item)
    tracker.rejected_logins = {"me"}

    with pytest.raises(runs.WorkItemMirrorError) as raised:
        _take_over(project, state.run)

    message = str(raised.value)
    assert f"run {state.run!r} was taken over" in message
    assert "rejected login 'me'" in message
    assert _wt(project, state.run).is_dir()
    command = next(part for index, part in enumerate(message.split("`")) if index % 2 == 1)
    assert command == f"ccpr item set {item} --state in-progress"
    tracker.rejected_logins = set()
    tracker.set_state(item, "in-progress")
    tracker.set_assignee(item, "me")
    assert tracker.get_item(item).assignee == "me"
