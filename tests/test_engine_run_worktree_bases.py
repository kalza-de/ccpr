"""A run in a worktree records the worktree's own content bases wherever the main checkout's are
recorded (run start, every transition into a phase or iteration), pinned like them, and leaves
them out of the run file while unset.
"""

import shutil
import sys

import pytest

from ccpr.engine import flow, gitops, readonly, runs, worktrees

from _engine_test_helpers import commit_all, decide_repeat, git, init_repo, make_resolution

UNIGNORED_SETUP = f'{sys.executable} -c \'open("setup-ran", "w").write("ok")\''


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _wt(project, run_id):
    return worktrees.run_worktree_path(project, run_id)


def _two_phases(worktree=True):
    return make_resolution(
        "change",
        ["fix", "review"],
        step_groups={"fix": [["implement"]], "review": [["code-review"]]},
        worktree=worktree,
    )


def _sprints():
    return make_resolution(
        "software-project",
        ["sprint"],
        step_groups={"sprint": [["iterate"]]},
        repeats={"sprint": "per-sprint"},
        worktree=True,
    )


def _run_file_text(project, run_id):
    return (project / ".ccpr-state" / "runs" / f"{run_id}.md").read_text()


def _pinned_refs(project):
    return git(project, "for-each-ref", "--format=%(refname)", "refs/ccpr/").splitlines()


def test_start_records_the_worktrees_content_tree_after_its_setup_as_both_bases(project):
    (project / "dirty.txt").write_text("uncommitted in the main checkout only\n")

    state = runs.start(_two_phases(), "change", project, setup_command=UNIGNORED_SETUP)

    in_worktree = readonly.compute_content_base(_wt(project, state.run))
    assert (_wt(project, state.run) / "setup-ran").exists()
    assert state.worktree_iteration_content_base == in_worktree
    assert state.worktree_run_content_base == in_worktree
    assert in_worktree != state.iteration_content_base
    loaded = runs.load_run(project, state.run)
    assert loaded.worktree_iteration_content_base == in_worktree
    assert loaded.worktree_run_content_base == in_worktree


def test_start_of_a_run_without_a_worktree_records_no_worktree_bases_and_writes_none(project):
    state = runs.start(_two_phases(worktree=False), "change", project)

    assert state.worktree_iteration_content_base is None
    assert state.worktree_run_content_base is None
    text = _run_file_text(project, state.run)
    assert "worktree_iteration_content_base" not in text
    assert "worktree_run_content_base" not in text


def test_the_run_file_of_a_worktree_run_names_both_worktree_bases(project):
    state = runs.start(_two_phases(), "change", project)

    text = _run_file_text(project, state.run)
    assert f"worktree_iteration_content_base: {state.worktree_iteration_content_base}" in text
    assert f"worktree_run_content_base: {state.worktree_run_content_base}" in text


def test_start_keeps_the_worktree_bases_reachable_until_the_run_closes(project):
    state = runs.start(_two_phases(), "change", project, setup_command=UNIGNORED_SETUP)
    assert state.worktree_run_content_base != state.run_content_base

    git(project, "gc", "--prune=now", "-q")

    assert git(project, "cat-file", "-t", state.worktree_run_content_base).strip() == "tree"
    runs.close(project, state.run, "done")
    assert _pinned_refs(project) == []


def test_a_failed_start_commit_of_a_worktree_run_leaves_no_pinned_refs(project, monkeypatch):
    def refuse(*args, **kwargs):
        raise gitops.GitError("commit refused")

    monkeypatch.setattr(gitops, "commit_only", refuse)

    with pytest.raises(gitops.GitError):
        runs.start(_two_phases(), "change", project, setup_command=UNIGNORED_SETUP)

    assert _pinned_refs(project) == []


def test_gate_passed_into_the_next_phase_records_the_worktrees_fresh_iteration_base_only(project):
    resolution = _two_phases()
    state = runs.start(resolution, "change", project)
    flow.step_done(resolution, project, state.run, "implement")
    (_wt(project, state.run) / "CHANGE.md").write_text("work in the worktree\n")
    in_worktree = readonly.compute_content_base(_wt(project, state.run))
    assert in_worktree != state.worktree_iteration_content_base

    updated = flow.gate_passed(resolution, project, state.run)

    assert updated.worktree_iteration_content_base == in_worktree
    assert updated.worktree_run_content_base == state.worktree_run_content_base
    assert updated.iteration_content_base == state.iteration_content_base


def test_the_next_phases_worktree_base_survives_a_pruning_gc(project):
    resolution = _two_phases()
    state = runs.start(resolution, "change", project)
    flow.step_done(resolution, project, state.run, "implement")
    (_wt(project, state.run) / "CHANGE.md").write_text("work in the worktree\n")
    updated = flow.gate_passed(resolution, project, state.run)

    git(project, "gc", "--prune=now", "-q")

    assert git(project, "cat-file", "-t", updated.worktree_iteration_content_base).strip() == "tree"


def test_the_next_iteration_records_the_worktrees_fresh_iteration_base_only(project):
    resolution = _sprints()
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id
    (_wt(project, state.run) / "SPRINT-1.md").write_text("sprint 1 work in the worktree\n")
    in_worktree = readonly.compute_content_base(_wt(project, state.run))

    updated = decide_repeat(resolution, project, state.run, decision_id, "next-iteration")

    assert updated.worktree_iteration_content_base == in_worktree
    assert updated.worktree_run_content_base == state.worktree_run_content_base


def test_a_transition_of_a_run_without_a_worktree_records_no_worktree_base(project):
    resolution = _two_phases(worktree=False)
    state = runs.start(resolution, "change", project)
    flow.step_done(resolution, project, state.run, "implement")

    updated = flow.gate_passed(resolution, project, state.run)

    assert updated.worktree_iteration_content_base is None
    assert "worktree_iteration_content_base" not in _run_file_text(project, state.run)


def test_a_worktree_whose_base_cannot_be_computed_is_removed_again_and_leaves_no_run(project, monkeypatch):
    real = readonly.compute_content_base

    def fail_in_the_worktree(root):
        if root != project:
            raise gitops.GitError("git write-tree failed")
        return real(root)

    monkeypatch.setattr(readonly, "compute_content_base", fail_in_the_worktree)
    branches = git(project, "for-each-ref", "--format=%(refname)", "refs/heads").split()

    with pytest.raises(gitops.GitError, match="write-tree"):
        runs.start(_two_phases(), "change", project)

    assert git(project, "for-each-ref", "--format=%(refname)", "refs/heads").split() == branches
    assert not worktrees.worktrees_dir(project).exists() or list(worktrees.worktrees_dir(project).iterdir()) == []
    assert not (project / ".ccpr-state" / "runs").exists() or list((project / ".ccpr-state" / "runs").iterdir()) == []
    assert _pinned_refs(project) == []


def _assert_start_left_nothing_behind(project, branches_before):
    assert git(project, "for-each-ref", "--format=%(refname)", "refs/heads").split() == branches_before
    assert not worktrees.worktrees_dir(project).exists() or list(worktrees.worktrees_dir(project).iterdir()) == []
    assert git(project, "worktree", "list", "--porcelain").count("worktree ") == 1
    assert not (project / ".ccpr-state" / "runs").exists() or list((project / ".ccpr-state" / "runs").iterdir()) == []
    assert _pinned_refs(project) == []


def test_a_run_state_that_cannot_be_built_after_its_worktree_exists_leaves_no_run_and_no_worktree(project, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("state cannot be built")

    monkeypatch.setattr(runs, "RunState", fail)
    branches_before = git(project, "for-each-ref", "--format=%(refname)", "refs/heads").split()

    with pytest.raises(RuntimeError, match="state cannot be built"):
        runs.start(_two_phases(), "change", project)

    _assert_start_left_nothing_behind(project, branches_before)


def test_a_run_state_that_fails_validation_after_its_worktree_exists_leaves_no_run_and_no_worktree(
    project, monkeypatch
):
    def invalid(run_state):
        raise runs.RunFileError("run state is invalid")

    monkeypatch.setattr(runs, "_validate", invalid)
    branches_before = git(project, "for-each-ref", "--format=%(refname)", "refs/heads").split()

    with pytest.raises(runs.RunFileError, match="run state is invalid"):
        runs.start(_two_phases(), "change", project)

    _assert_start_left_nothing_behind(project, branches_before)


def test_phase_complete_records_the_worktrees_fresh_iteration_base_and_pins_it(project):
    resolution = make_resolution(
        "software-project",
        ["sprint", "review"],
        step_groups={"sprint": [["iterate"]], "review": [["code-review"]]},
        repeats={"sprint": "per-sprint"},
        worktree=True,
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id
    (_wt(project, state.run) / "SPRINT-1.md").write_text("sprint 1 work in the worktree\n")
    in_worktree = readonly.compute_content_base(_wt(project, state.run))
    assert in_worktree != state.worktree_iteration_content_base

    updated = decide_repeat(resolution, project, state.run, decision_id, "phase-complete")

    assert updated.phase == "review"
    assert updated.worktree_iteration_content_base == in_worktree
    assert updated.worktree_run_content_base == state.worktree_run_content_base
    assert any(ref.endswith(f"/{in_worktree}") for ref in _pinned_refs(project))


def test_a_transition_whose_worktree_base_cannot_be_computed_raises_and_pins_nothing_new(project):
    resolution = _two_phases()
    state = runs.start(resolution, "change", project)
    flow.step_done(resolution, project, state.run, "implement")
    (project / "main-only.txt").write_text("a change that would make a new main base\n")
    shutil.rmtree(_wt(project, state.run))
    pinned_before = _pinned_refs(project)

    with pytest.raises(gitops.GitError):
        flow.gate_passed(resolution, project, state.run)

    assert _pinned_refs(project) == pinned_before


def test_abandoning_a_worktree_run_releases_the_pinned_trees_of_the_main_checkout_and_the_worktree(project):
    state = runs.start(_two_phases(), "change", project, setup_command=UNIGNORED_SETUP)
    assert len(_pinned_refs(project)) == 2

    runs.abandon(project, state.run, "no longer needed")

    assert _pinned_refs(project) == []
