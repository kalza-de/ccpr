"""`worktrees.review_range`: the commits that are a run's own, on real git repositories."""

from types import SimpleNamespace

import pytest

from ccpr.engine import gitops, worktrees

from _engine_test_helpers import commit_all, git, init_repo


@pytest.fixture
def repo(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial")
    git(root, "branch", "run/r1")
    return root


def _state(*, worktree, run_base="abc123"):
    return SimpleNamespace(run="r1", run_base=run_base, worktree=worktree)


def test_a_run_without_a_worktree_has_run_base_to_head(repo):
    assert worktrees.review_range(repo, _state(worktree=False)) == worktrees.ReviewRange("abc123", "HEAD")


def test_a_run_without_a_worktree_needs_neither_a_branch_nor_a_run_branch(repo):
    git(repo, "branch", "-D", "run/r1")
    git(repo, "checkout", "-q", "--detach")

    assert worktrees.review_range(repo, _state(worktree=False, run_base=None)) == worktrees.ReviewRange(None, "HEAD")


def test_a_run_in_a_worktree_has_the_run_branch_against_the_checked_out_branch(repo):
    branch = gitops.current_branch(repo)

    assert worktrees.review_range(repo, _state(worktree=True)) == worktrees.ReviewRange(
        f"refs/heads/{branch}", "refs/heads/run/r1"
    )


def test_a_tag_named_like_the_integration_branch_does_not_take_its_place(repo):
    branch = gitops.current_branch(repo)
    (repo / "later.txt").write_text("x\n")
    commit_all(repo, "later")
    git(repo, "tag", "-f", branch, "HEAD~1")

    review_range = worktrees.review_range(repo, _state(worktree=True))

    resolved = git(repo, "rev-parse", review_range.base).strip()
    assert resolved == git(repo, "rev-parse", f"refs/heads/{branch}").strip()


def test_a_detached_head_in_the_main_checkout_is_refused_naming_it(repo):
    git(repo, "checkout", "-q", "--detach")

    with pytest.raises(worktrees.WorktreeError, match="detached HEAD"):
        worktrees.review_range(repo, _state(worktree=True))


def test_a_missing_run_branch_is_refused_naming_it(repo):
    git(repo, "branch", "-D", "run/r1")

    with pytest.raises(worktrees.WorktreeError, match=r"branch run/r1 of run r1 does not exist"):
        worktrees.review_range(repo, _state(worktree=True))


def test_a_run_branch_checked_out_in_the_main_checkout_is_refused(repo):
    git(repo, "checkout", "-q", "run/r1")

    with pytest.raises(gitops.RunBranchCheckedOutError):
        worktrees.review_range(repo, _state(worktree=True))


def test_an_item_branch_checked_out_in_the_main_checkout_is_refused(repo):
    git(repo, "checkout", "-q", "-b", "item/IC-1")

    with pytest.raises(gitops.ItemBranchCheckedOutError):
        worktrees.review_range(repo, _state(worktree=True))


@pytest.mark.parametrize(
    ("setup", "error"),
    [
        (["checkout", "-q", "--detach"], worktrees.WorktreeError),
        (["checkout", "-q", "run/r1"], gitops.RunBranchCheckedOutError),
        (["checkout", "-q", "-b", "item/IC-1"], gitops.ItemBranchCheckedOutError),
    ],
)
def test_the_reason_of_a_refused_range_is_the_refusal_and_one_way_out(repo, setup, error):
    git(repo, *setup)
    with pytest.raises(error) as refusal:
        worktrees.review_range(repo, _state(worktree=True))

    review_range, reason = worktrees.review_range_or_reason(repo, _state(worktree=True))

    assert review_range is None
    assert reason == f"{refusal.value} (for example `git switch main` in the main checkout)"
    assert "<integration branch>" not in reason
    assert reason.split("`")[1] == "git switch main"


def test_the_reason_of_a_missing_run_branch_is_its_own_message(repo):
    git(repo, "branch", "-D", "run/r1")
    with pytest.raises(worktrees.RunBranchMissingError) as refusal:
        worktrees.review_range(repo, _state(worktree=True))

    assert worktrees.review_range_or_reason(repo, _state(worktree=True)) == (None, str(refusal.value))
