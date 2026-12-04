"""The branch accessor (`worktrees.run_checkout`, `run_branch`), the review range of a sprint in its worktree and
`create_sprint_worktree`, on real git repositories: one test per path (run worktree, sprint worktree, none).
"""

import os
import sys
from types import SimpleNamespace

import pytest

from ccpr.engine import gitops, worktrees
from ccpr.engine.worktrees import WorktreeError, WorktreeSetupError

from _cli_engine_test_helpers import commit_all, git, init_repo

RUN = "software-project-ab12"
SPRINT = "APP Sprint 1"
BRANCH = "sprint/APP-Sprint-1"
MARKER_SETUP = f'{sys.executable} -c \'import os; open("setup-ran", "a").write(os.getcwd() + chr(10))\''
FAILING_SETUP = f"{sys.executable} -c 'import sys; print(\"boom\"); sys.exit(3)'"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    (root / ".gitignore").write_text("setup-ran\n", encoding="utf-8")
    commit_all(root, "base")
    return root


def _state(*, worktree=False, sprint_worktree=False, sprint=SPRINT, run_base="abc123"):
    return SimpleNamespace(
        run=RUN, run_base=run_base, worktree=worktree, sprint_worktree=sprint_worktree, sprint=sprint
    )


def _wt(project):
    return worktrees.worktrees_dir(project) / RUN


def _branches(project):
    return git(project, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()


# -- the accessor ---------------------------------------------------------------------------------------------------


def test_a_run_with_a_worktree_has_its_run_branch_and_its_path(project):
    checkout = worktrees.run_checkout(project, _state(worktree=True))

    assert checkout == worktrees.RunCheckout(f"run/{RUN}", worktrees.worktrees_dir(project) / RUN)
    assert worktrees.run_branch(_state(worktree=True)) == f"run/{RUN}"


def test_a_run_with_a_sprint_worktree_has_the_sprint_branch_and_its_path(project):
    checkout = worktrees.run_checkout(project, _state(sprint_worktree=True))

    assert checkout == worktrees.RunCheckout(BRANCH, worktrees.worktrees_dir(project) / RUN)
    assert worktrees.run_branch(_state(sprint_worktree=True)) == BRANCH


def test_the_sprint_worktree_is_inside_the_project(project):
    checkout = worktrees.run_checkout(project, _state(sprint_worktree=True))

    assert checkout.path == project.resolve() / ".ccpr-worktrees" / RUN


def test_a_run_without_either_worktree_has_no_checkout_and_no_branch(project):
    assert worktrees.run_checkout(project, _state()) is None
    assert worktrees.run_branch(_state()) is None


def test_a_sprint_worktree_record_without_a_sprint_has_no_checkout(project):
    assert worktrees.run_checkout(project, _state(sprint_worktree=True, sprint=None)) is None


# -- the review range of a sprint -----------------------------------------------------------------------------------


def test_a_sprint_in_its_worktree_has_the_sprint_branch_against_the_checked_out_branch(project):
    main = gitops.current_branch(project)
    git(project, "branch", BRANCH)

    assert worktrees.review_range(project, _state(sprint_worktree=True)) == worktrees.ReviewRange(
        f"refs/heads/{main}", f"refs/heads/{BRANCH}"
    )


def test_a_missing_sprint_branch_is_refused_naming_it(project):
    with pytest.raises(worktrees.RunBranchMissingError, match=rf"branch {BRANCH} of run {RUN} does not exist"):
        worktrees.review_range(project, _state(sprint_worktree=True))


def test_a_sprint_branch_checked_out_in_the_main_checkout_is_refused_for_a_sprint_in_a_worktree(project):
    git(project, "checkout", "-q", "-b", BRANCH)

    with pytest.raises(gitops.SprintBranchCheckedOutError, match=BRANCH):
        worktrees.review_range(project, _state(sprint_worktree=True))


def test_the_reason_of_a_refused_sprint_range_is_the_refusal_and_one_way_out(project):
    git(project, "checkout", "-q", "-b", BRANCH)
    with pytest.raises(gitops.SprintBranchCheckedOutError) as refusal:
        worktrees.review_range(project, _state(sprint_worktree=True))

    assert worktrees.review_range_or_reason(project, _state(sprint_worktree=True)) == (
        None,
        f"{refusal.value} (for example `git switch main` in the main checkout)",
    )


def test_a_run_without_a_sprint_worktree_keeps_run_base_to_head_on_a_sprint_branch_checkout(project):
    git(project, "checkout", "-q", "-b", BRANCH)

    assert worktrees.review_range(project, _state()) == worktrees.ReviewRange("abc123", "HEAD")


def test_a_sprint_range_whose_integration_branch_lacks_the_run_base_has_the_warning(project):
    git(project, "checkout", "-q", "-b", "elsewhere")
    (project / "elsewhere.txt").write_text("x\n")
    commit_all(project, "elsewhere")
    run_base = git(project, "rev-parse", "HEAD").strip()
    git(project, "checkout", "-q", "-")
    git(project, "branch", BRANCH)
    state = _state(sprint_worktree=True, run_base=run_base)

    warning = worktrees.review_range_warning(project, state, worktrees.review_range(project, state))

    assert warning is not None and f"{run_base}" in warning


# -- create_sprint_worktree -----------------------------------------------------------------------------------------


def test_a_sprint_gets_a_worktree_on_a_new_sprint_branch_from_the_integration_branch(project):
    main = gitops.current_branch(project)

    created = worktrees.create_sprint_worktree(project, RUN, SPRINT)

    assert created == worktrees.RunWorktree(str(_wt(project)), BRANCH, main)
    assert gitops.current_branch(_wt(project)) == BRANCH
    assert git(_wt(project), "rev-parse", "HEAD") == git(project, "rev-parse", main)
    assert gitops.current_branch(project) == main
    assert BRANCH in _branches(project)


def test_the_setup_runs_in_the_new_sprint_worktree_and_is_reported(project):
    created = worktrees.create_sprint_worktree(project, RUN, SPRINT, MARKER_SETUP)

    assert created.setup == {"command": MARKER_SETUP, "status": "ok"}
    assert (_wt(project) / "setup-ran").read_text(encoding="utf-8").strip() == str(_wt(project).resolve())


@pytest.mark.parametrize("kind", ["directory", "file"])
def test_anything_at_the_path_is_refused_and_left_as_it_was(project, kind):
    path = _wt(project)
    path.parent.mkdir(parents=True)
    path.mkdir() if kind == "directory" else path.write_text("keep\n", encoding="utf-8")
    before = _branches(project)

    with pytest.raises(WorktreeError, match=r"already exists") as caught:
        worktrees.create_sprint_worktree(project, RUN, SPRINT, MARKER_SETUP)

    assert str(path) in str(caught.value)
    assert _branches(project) == before
    assert os.path.lexists(path)


def test_a_path_registered_as_a_worktree_with_its_directory_missing_is_refused(project):
    import shutil

    git(project, "worktree", "add", "-q", "-b", "other", str(_wt(project)), "HEAD")
    shutil.rmtree(_wt(project))
    before = _branches(project)

    with pytest.raises(WorktreeError, match=r"is still registered as a git worktree -- remove it, or move it away"):
        worktrees.create_sprint_worktree(project, RUN, SPRINT)

    assert _branches(project) == before


def test_an_existing_sprint_branch_is_refused_and_left_as_it_was(project):
    git(project, "branch", BRANCH)
    tip = git(project, "rev-parse", BRANCH)

    with pytest.raises(WorktreeError, match=rf"branch {BRANCH} already exists"):
        worktrees.create_sprint_worktree(project, RUN, SPRINT)

    assert git(project, "rev-parse", BRANCH) == tip
    assert not _wt(project).exists()


def test_an_invalid_branch_name_is_refused_with_nothing_created(project):
    before = _branches(project)

    with pytest.raises(gitops.GitError, match="not a valid branch name"):
        worktrees.create_sprint_worktree(project, RUN, "A..B Sprint 1")

    assert _branches(project) == before
    assert not _wt(project).exists()


def test_a_detached_head_in_the_main_checkout_is_refused(project):
    git(project, "checkout", "-q", "--detach")

    with pytest.raises(WorktreeError, match="detached HEAD"):
        worktrees.create_sprint_worktree(project, RUN, SPRINT)

    assert BRANCH not in _branches(project)


def test_a_failing_setup_removes_the_sprint_worktree_and_branch_and_says_so(project):
    before = _branches(project)

    with pytest.raises(WorktreeSetupError) as caught:
        worktrees.create_sprint_worktree(project, RUN, SPRINT, FAILING_SETUP)

    message = str(caught.value)
    assert "exit status 3" in message and "boom" in message
    assert message.endswith(
        "\nthe worktree and branch were removed -- fix the setup, then run `ccpr sprint start` again"
    )
    assert "start the run again" not in message and "remove it" not in message
    assert _branches(project) == before
    assert not _wt(project).exists()


def test_a_sprint_worktree_is_refused_when_the_worktrees_directory_is_not_ignored_and_nothing_is_created(tmp_path):
    root = init_repo(tmp_path / "unignored", ignore_worktrees=False)
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    commit_all(root, "base")
    branches = _branches(root)

    with pytest.raises(WorktreeError, match=r"`ccpr init`.*\.gitignore"):
        worktrees.create_sprint_worktree(root, RUN, SPRINT)

    assert _branches(root) == branches
    assert not (root / ".ccpr-worktrees").exists()
    assert git(root, "worktree", "list", "--porcelain").count("worktree ") == 1
