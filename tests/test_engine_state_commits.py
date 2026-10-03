"""The engine's run-file commits take the run file and nothing else.

Start, every update and close each commit exactly one path. Other state files
(sprints, work items, inbox entries), another run's run file, files outside
`.ccpr-state/` and whatever the user has staged stay as they were.
"""

import pytest

from ccpr.engine import runs

from _engine_test_helpers import commit_all, git, init_repo, make_resolution


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture
def ccpr_root(tmp_path):
    root = tmp_path / "ccpr"
    init_repo(root)
    (root / "README.md").write_text("ccpr\n")
    commit_all(root, "ccpr base")
    return root


@pytest.fixture
def resolution():
    return make_resolution("bugfix", ["p5-implementation"])


def _update(resolution, project, ccpr_root):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    _make_bystanders(project)
    runs.update(project, state.run, "test", milestone="write-tests")
    return state.run


def _close(resolution, project, ccpr_root):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    _make_bystanders(project)
    runs.close(project, state.run, "done")
    return state.run


def _make_bystanders(project):
    state_dir = project / ".ccpr-state"
    state_dir.mkdir(exist_ok=True)
    (state_dir / "sprints.yml").write_text("sprints: []\n")
    (project / "README.md").write_text("modified by the human\n")
    (project / "staged.txt").write_text("staged\n")
    git(project, "add", "staged.txt")
    (project / "untracked.txt").write_text("untracked\n")


def _bystander_status():
    return [" M README.md", "?? .ccpr-state/sprints.yml", "?? untracked.txt", "A  staged.txt"]


@pytest.mark.parametrize("write", [_update, _close], ids=["update", "close"])
def test_an_update_and_a_close_leave_every_other_file_exactly_as_it_was(project, ccpr_root, resolution, write):
    run_id = write(resolution, project, ccpr_root)

    assert git(project, "show", "--name-only", "--format=", "HEAD").split() == [f".ccpr-state/runs/{run_id}.md"]
    status = git(project, "status", "--porcelain", "--untracked-files=all")
    assert sorted(status.splitlines()) == sorted(_bystander_status())


def test_start_commits_only_the_run_file_when_other_state_files_are_waiting(project, ccpr_root, resolution):
    _make_bystanders(project)

    state = runs.start(resolution, "bugfix", project, ccpr_root)

    assert git(project, "show", "--name-only", "--format=", "HEAD").split() == [f".ccpr-state/runs/{state.run}.md"]
    assert sorted(git(project, "status", "--porcelain", "--untracked-files=all").splitlines()) == sorted(
        _bystander_status()
    )


def test_an_update_does_not_commit_the_edited_run_file_of_another_run(project, ccpr_root, resolution):
    run_a = runs.start(resolution, "bugfix", project, ccpr_root)
    run_b = runs.start(resolution, "bugfix", project, ccpr_root)
    b_path = project / ".ccpr-state" / "runs" / f"{run_b.run}.md"
    committed_b = git(project, "show", f"HEAD:.ccpr-state/runs/{run_b.run}.md")
    b_path.write_text(b_path.read_text().replace("iteration: 0", "iteration: 7"))

    runs.update(project, run_a.run, "test", milestone="write-tests")

    assert git(project, "show", f"HEAD:.ccpr-state/runs/{run_b.run}.md") == committed_b
    assert git(project, "status", "--porcelain", "--", f".ccpr-state/runs/{run_b.run}.md").strip() == (
        f"M .ccpr-state/runs/{run_b.run}.md"
    )
