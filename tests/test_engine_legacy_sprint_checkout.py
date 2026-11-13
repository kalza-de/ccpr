"""`runs.sprint_checked_out_for_an_open_run`: whether the main checkout is on the sprint branch of an open run that
started its sprint there (the old layout), which lifts the refusal of writing commands on a `sprint/*` checkout.
"""

import pytest

from ccpr.engine import runs

from _engine_test_helpers import commit_all, git, init_repo, make_resolution

BRANCH = "sprint/APP-Sprint-1"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _run_on_the_sprint_branch(project, **record):
    state = runs.start(make_resolution("software-project", ["sprint"]), "software-project", project)
    git(project, "checkout", "-q", "-b", BRANCH)
    if record:
        runs.update(project, state.run, "sprint", **record)
    return state.run


def test_an_open_run_with_a_sprint_and_no_worktree_record_on_its_branch_finishes_the_old_way(project):
    _run_on_the_sprint_branch(project, sprint="APP Sprint 1", sprint_base="main")

    assert runs.sprint_checked_out_for_an_open_run(project) is True


def test_a_run_with_the_worktree_record_does_not(project):
    _run_on_the_sprint_branch(project, sprint="APP Sprint 1", sprint_base="main", sprint_worktree=True)

    assert runs.sprint_checked_out_for_an_open_run(project) is False


def test_a_run_without_a_sprint_does_not(project):
    _run_on_the_sprint_branch(project)

    assert runs.sprint_checked_out_for_an_open_run(project) is False


def test_a_sprint_that_is_not_the_checked_out_branch_does_not(project):
    _run_on_the_sprint_branch(project, sprint="APP Sprint 2", sprint_base="main")

    assert runs.sprint_checked_out_for_an_open_run(project) is False


def test_a_detached_head_does_not(project):
    _run_on_the_sprint_branch(project, sprint="APP Sprint 1", sprint_base="main")
    git(project, "checkout", "-q", "--detach")

    assert runs.sprint_checked_out_for_an_open_run(project) is False
