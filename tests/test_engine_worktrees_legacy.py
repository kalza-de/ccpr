"""A run or item whose worktree is still in the old sibling directory `<project>.worktrees` is refused with the
two commands that move it into `.ccpr-worktrees/`; the engine functions that use a run's or an item's worktree.
"""

import shlex
import subprocess
from types import SimpleNamespace

import pytest

from ccpr.engine import worktrees
from ccpr.engine.worktrees import WorktreeError

from _cli_engine_test_helpers import commit_all, git, init_repo

RUN = "change-ab12"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    commit_all(root, "base")
    return root


def move_to_the_old_location(root, name):
    """What an older ccpr left: the worktree `name` in the sibling directory, git knowing it there."""
    old = worktrees.legacy_worktrees_dir(root) / name
    old.parent.mkdir(exist_ok=True)
    git(root, "worktree", "move", str(worktrees.worktrees_dir(root) / name), str(old))
    return old


def follow_the_move_commands(refusal):
    """Run the backticked commands of a refusal, in order, as the message gives them."""
    commands = [part for index, part in enumerate(str(refusal).split("`")) if index % 2 == 1]
    assert [shlex.split(c)[0] for c in commands] == ["mkdir", "git"], refusal
    for command in commands:
        subprocess.run(shlex.split(command), check=True, capture_output=True)


def legacy_run(root):
    worktrees.create_run_worktree(root, RUN)
    old = move_to_the_old_location(root, RUN)
    state = SimpleNamespace(run=RUN, run_base="abc", worktree=True, sprint_worktree=False, sprint=None)
    return state, old


def test_no_reason_without_an_old_worktree(project):
    assert worktrees.legacy_location_reason(project, RUN) is None


def test_no_reason_for_a_worktree_in_the_new_location(project):
    worktrees.create_run_worktree(project, RUN)

    assert worktrees.legacy_location_reason(project, RUN) is None


def test_the_reason_names_both_locations_and_the_two_move_commands(project):
    _state, old = legacy_run(project)

    reason = worktrees.legacy_location_reason(project, RUN)

    root, new = shlex.quote(str(project.resolve())), worktrees.worktrees_dir(project) / RUN
    assert f"mkdir -p {root}/.ccpr-worktrees" in reason
    assert f"git -C {root} worktree move {shlex.quote(str(old))} {shlex.quote(str(new))}" in reason


def test_a_path_with_a_space_is_quoted_in_the_move_commands(tmp_path):
    root = init_repo(tmp_path / "my project")
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    commit_all(root, "base")
    legacy_run(root)

    reason = worktrees.legacy_location_reason(root, RUN)

    assert "'" in reason and shlex.quote(str(root.resolve())) in reason
    follow_the_move_commands(reason)
    assert (worktrees.worktrees_dir(root) / RUN).is_dir()


def test_run_checkout_refuses_a_run_in_the_old_location_and_moving_it_makes_it_work(project):
    state, _old = legacy_run(project)

    with pytest.raises(WorktreeError) as refusal:
        worktrees.run_checkout(project, state)

    follow_the_move_commands(refusal.value)
    assert worktrees.run_checkout(project, state).path == worktrees.worktrees_dir(project) / RUN


def test_run_checkout_of_a_run_without_a_worktree_is_none_whatever_is_in_the_sibling_directory(project):
    legacy_run(project)
    plain = SimpleNamespace(run=RUN, run_base="abc", worktree=False, sprint_worktree=False, sprint=None)

    assert worktrees.run_checkout(project, plain) is None


def test_review_range_or_reason_returns_the_refusal_without_the_git_switch_suffix(project):
    state, _old = legacy_run(project)

    run_range, reason = worktrees.review_range_or_reason(project, state)

    assert run_range is None
    assert reason == worktrees.legacy_location_reason(project, RUN)
    assert "git switch main" not in reason


def test_an_item_worktree_in_the_old_location_is_refused_before_anything_changes(project):
    worktrees.prepare_item_worktree(project, "IC-1")
    old = move_to_the_old_location(project, "IC-1")
    branches = git(project, "for-each-ref", "refs/heads")

    with pytest.raises(WorktreeError) as refusal:
        worktrees.prepare_item_worktree(project, "IC-1")

    assert str(old) in str(refusal.value) or shlex.quote(str(old)) in str(refusal.value)
    assert git(project, "for-each-ref", "refs/heads") == branches
    assert not (worktrees.worktrees_dir(project) / "IC-1").exists()
    follow_the_move_commands(refusal.value)
    assert worktrees.prepare_item_worktree(project, "IC-1").created is False


def test_the_old_location_is_checked_before_the_ignore_requirement(tmp_path):
    root = init_repo(tmp_path / "unignored", ignore_worktrees=False)
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    commit_all(root, "base")
    old = worktrees.legacy_worktrees_dir(root) / "IC-1"
    git(root, "worktree", "add", "-q", "-b", "item/IC-1", str(old))

    with pytest.raises(WorktreeError, match="worktree move"):
        worktrees.prepare_item_worktree(root, "IC-1")


def test_no_reason_when_the_worktree_is_in_both_places(project):
    worktrees.create_run_worktree(project, RUN)
    (worktrees.legacy_worktrees_dir(project) / RUN).mkdir(parents=True)

    assert worktrees.legacy_location_reason(project, RUN) is None
