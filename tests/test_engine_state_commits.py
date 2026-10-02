"""The engine's boundary commits take the whole of `.ccpr-state/` with them.

The state guard denies every Bash command naming `.ccpr-state`, so nobody
but the engine can commit `sprints.yml`, work items, inbox entries or the
`.gitkeep` placeholders. Every commit the engine makes (run start, each
boundary, close) therefore sweeps them in, and nothing else: no file
outside `.ccpr-state/`, no other run's run file (its integrity check
trusts HEAD and the subject of the last commit), no symlink, no lock or
temp file.
"""

import os
import subprocess
import warnings

import pytest

from ccpr.engine import gitops, integrity, readonly, runs

from _engine_test_helpers import commit_all, git, init_repo, make_resolution, make_work_item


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


def _state_status(project):
    return git(project, "status", "--porcelain", "--untracked-files=all", "--", ".ccpr-state").splitlines()


def _write_state_files(project):
    """One of each kind of state file nobody but the engine may commit."""
    state = project / ".ccpr-state"
    (state / "inbox" / "incoming").mkdir(parents=True, exist_ok=True)
    (state / "inbox" / "entries").mkdir(parents=True, exist_ok=True)
    (state / "inbox" / "incoming" / ".gitkeep").write_text("")
    (state / "inbox" / "entries" / "note.md").write_text("an inbox entry\n")
    (state / "sprints.yml").write_text("sprints: []\n")
    make_work_item(project)
    return [".ccpr-state/sprints.yml", ".ccpr-state/inbox/entries/note.md", ".ccpr-state/inbox/incoming/.gitkeep"]


def _run_file_status(project, run_id):
    return git(project, "status", "--porcelain", "--", f".ccpr-state/runs/{run_id}.md").strip()


def test_start_commits_the_other_state_files(project, ccpr_root, resolution):
    swept = _write_state_files(project)

    runs.start(resolution, "bugfix", project, ccpr_root)

    tracked = git(project, "ls-files", ".ccpr-state").splitlines()
    assert all(path in tracked for path in swept)
    assert [line for line in _state_status(project) if not line.endswith(".lock")] == []


def test_commit_boundary_commits_sprints_and_work_items_in_the_boundary_commit(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.update(project, state.run, milestone="write-tests")
    _write_state_files(project)

    runs.commit_boundary(project, state.run, "gate-pass")

    assert [line for line in _state_status(project) if not line.endswith(".lock")] == []
    committed = git(project, "show", "--stat", "--format=%s", "HEAD")
    assert f"chore(ccpr): {state.run} gate-pass" in committed
    assert ".ccpr-state/sprints.yml" in committed


def test_commit_boundary_commits_a_modified_and_a_deleted_tracked_state_file(project, ccpr_root, resolution):
    state_dir = project / ".ccpr-state"
    state_dir.mkdir()
    (state_dir / "sprints.yml").write_text("one\n")
    (state_dir / "milestones.yml").write_text("m\n")
    commit_all(project, "state")
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.update(project, state.run, milestone="write-tests")
    (state_dir / "sprints.yml").write_text("two\n")
    (state_dir / "milestones.yml").unlink()

    runs.commit_boundary(project, state.run, "gate-pass")

    assert [line for line in _state_status(project) if not line.endswith(".lock")] == []
    assert git(project, "show", "HEAD:.ccpr-state/sprints.yml") == "two\n"
    assert git(project, "ls-tree", "--name-only", "HEAD", ".ccpr-state/milestones.yml") == ""


def test_close_commits_the_other_state_files(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    _write_state_files(project)

    runs.close(project, state.run, "done")

    assert [line for line in _state_status(project) if not line.endswith(".lock")] == []
    assert ".ccpr-state/sprints.yml" in git(project, "show", "--stat", "--format=%s", "HEAD")


def test_boundary_leaves_files_outside_the_state_dir_exactly_as_they_were(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.update(project, state.run, milestone="write-tests")
    _write_state_files(project)
    (project / "README.md").write_text("modified by the human\n")
    (project / "staged.txt").write_text("staged\n")
    git(project, "add", "staged.txt")
    (project / "untracked.txt").write_text("untracked\n")

    runs.commit_boundary(project, state.run, "gate-pass")

    outside = git(project, "status", "--porcelain", "--untracked-files=all", "--", ".", ":(exclude).ccpr-state")
    assert sorted(outside.splitlines()) == [" M README.md", "?? untracked.txt", "A  staged.txt"]
    assert (project / "README.md").read_text() == "modified by the human\n"


def test_boundary_does_not_commit_the_run_file_of_another_open_run(project, ccpr_root, resolution):
    run_a = runs.start(resolution, "bugfix", project, ccpr_root)
    run_b = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.update(project, run_b.run, milestone="write-tests")
    runs.update(project, run_a.run, milestone="write-tests")

    runs.commit_boundary(project, run_a.run, "gate-pass")

    assert _run_file_status(project, run_b.run) == f"M .ccpr-state/runs/{run_b.run}.md"
    subject = git(project, "log", "-1", "--format=%s", "--", f".ccpr-state/runs/{run_b.run}.md").strip()
    assert subject == f"chore(ccpr): {run_b.run} start"


def test_a_boundary_does_not_launder_the_other_runs_unrecorded_edit_into_head(project, ccpr_root, resolution):
    run_a = runs.start(resolution, "bugfix", project, ccpr_root)
    run_b = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.update(project, run_b.run, milestone="write-tests")
    runs.update(project, run_a.run, milestone="write-tests")
    runs.commit_boundary(project, run_a.run, "gate-pass")
    (integrity._hashes_dir(project) / run_b.run).unlink()  # no local record: HEAD is the only witness

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        # B's edit is not in HEAD, so without a record it must be refused, not laundered.
        with pytest.raises(integrity.RunTamperedError):
            runs.load_run(project, run_b.run)


def test_a_tampered_run_file_of_another_run_is_not_committed(project, ccpr_root, resolution):
    run_a = runs.start(resolution, "bugfix", project, ccpr_root)
    run_b = runs.start(resolution, "bugfix", project, ccpr_root)
    b_path = project / ".ccpr-state" / "runs" / f"{run_b.run}.md"
    committed_b = git(project, "show", f"HEAD:.ccpr-state/runs/{run_b.run}.md")
    b_path.write_text(b_path.read_text().replace("iteration: 0", "iteration: 7"))
    runs.update(project, run_a.run, milestone="write-tests")

    runs.commit_boundary(project, run_a.run, "gate-pass")

    assert git(project, "show", f"HEAD:.ccpr-state/runs/{run_b.run}.md") == committed_b
    assert _run_file_status(project, run_b.run) == f"M .ccpr-state/runs/{run_b.run}.md"


def test_a_deleted_run_file_of_another_run_is_not_committed(project, ccpr_root, resolution):
    run_a = runs.start(resolution, "bugfix", project, ccpr_root)
    run_b = runs.start(resolution, "bugfix", project, ccpr_root)
    (project / ".ccpr-state" / "runs" / f"{run_b.run}.md").unlink()
    runs.update(project, run_a.run, milestone="write-tests")

    runs.commit_boundary(project, run_a.run, "gate-pass")

    assert git(project, "ls-tree", "--name-only", "HEAD", f".ccpr-state/runs/{run_b.run}.md").strip()


def test_a_symlink_planted_in_the_state_dir_is_never_committed(project, ccpr_root, resolution, tmp_path):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.update(project, state.run, milestone="write-tests")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("secret\n")
    state_dir = project / ".ccpr-state"
    os.symlink(outside / "secret.txt", state_dir / "leaf-link.yml")
    os.symlink(outside, state_dir / "dir-link")
    (state_dir / "sprints.yml").write_text("sprints: []\n")

    runs.commit_boundary(project, state.run, "gate-pass")

    tracked = git(project, "ls-files", ".ccpr-state").splitlines()
    assert ".ccpr-state/sprints.yml" in tracked
    assert not any("leaf-link" in path or "dir-link" in path for path in tracked)


def test_lock_and_temp_files_are_never_committed(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.update(project, state.run, milestone="write-tests")
    (project / ".ccpr-state" / "workitems.lock").write_text("")
    (project / ".ccpr-state" / "sprints.yml.tmp").write_text("half")

    runs.commit_boundary(project, state.run, "gate-pass")

    tracked = git(project, "ls-files", ".ccpr-state").splitlines()
    assert not any(path.endswith((".lock", ".tmp")) for path in tracked)


def test_a_boundary_without_a_change_to_the_run_file_still_fails(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    (project / ".ccpr-state" / "sprints.yml").write_text("sprints: []\n")
    head = gitops.rev_parse_head(project)

    with pytest.raises(gitops.GitError):
        runs.commit_boundary(project, state.run, "gate-pass")

    assert gitops.rev_parse_head(project) == head


def test_a_merge_in_progress_still_fails_the_boundary(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.update(project, state.run, milestone="write-tests")
    (project / ".ccpr-state" / "sprints.yml").write_text("sprints: []\n")
    git_dir = git(project, "rev-parse", "--absolute-git-dir").strip()
    (project / git_dir / "MERGE_HEAD").write_text(gitops.rev_parse_head(project) + "\n")
    (project / ".ccpr-state" / "other.yml").write_text("other\n")
    before = git(project, "status", "--porcelain", "--untracked-files=all")

    with pytest.raises(gitops.GitError):
        runs.commit_boundary(project, state.run, "gate-pass")

    after = git(project, "status", "--porcelain", "--untracked-files=all").splitlines()
    unchanged = [line for line in before.splitlines() if "runs/" not in line]
    assert [line for line in after if "runs/" not in line] == unchanged


def test_a_conflicted_state_file_stays_conflicted_when_the_boundary_fails(project, ccpr_root, resolution):
    state_dir = project / ".ccpr-state"
    state_dir.mkdir()
    (state_dir / "sprints.yml").write_text("base\n")
    commit_all(project, "state")
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.update(project, state.run, milestone="write-tests")
    sprints = ".ccpr-state/sprints.yml"
    branch = git(project, "rev-parse", "--abbrev-ref", "HEAD").strip()
    git(project, "checkout", "-q", "-b", "other")
    (state_dir / "sprints.yml").write_text("other\n")
    git(project, "commit", "-q", "-m", "other", "--", sprints)
    git(project, "checkout", "-q", branch)
    (state_dir / "sprints.yml").write_text("mine\n")
    git(project, "commit", "-q", "-m", "mine", "--", sprints)
    subprocess.run(["git", "-C", str(project), "merge", "other"], capture_output=True)

    with pytest.raises(gitops.GitError):
        runs.commit_boundary(project, state.run, "gate-pass")

    assert f"UU {sprints}" in git(project, "status", "--porcelain").splitlines()


def test_a_boundary_sweep_does_not_move_the_read_only_baseline(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.update(project, state.run, milestone="write-tests")
    baseline = readonly.compute_baseline(project)
    _write_state_files(project)

    runs.commit_boundary(project, state.run, "gate-pass")

    assert readonly.baseline_changed(project, baseline) is False
