"""Gate criteria of a run whose sprint lives in its worktree: `command` runs there, `fresh_head` compares with the
sprint branch, `unchanged` and `read-only` look at both trees, and `sprint-branch` asks for the landed sprint
branch (the paths the phase commits on the base branch itself do not count as the base having moved).
"""

import sys

import pytest

from ccpr.engine import gitops, landing, runs, worktrees
from ccpr.schema.config import ProjectConfig, WorkItemsConfig
from ccpr.schema.criteria import ArtifactCriterion, CommandCriterion, SprintBranchCriterion, UnchangedCriterion

from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG, commit_all, evaluate_report, init_repo, make_resolution

PRINT_CWD = f'{sys.executable} -c "import os; print(os.getcwd())"'
BRANCH = "sprint/APP-Sprint-1"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    (root / "guarded").mkdir()
    (root / "guarded" / "keep.md").write_text("keep\n")
    (root / ".ccpr-custom").mkdir()
    (root / ".ccpr-custom" / "recipe.md").write_text("recipe\n")
    (root / ".gitignore").write_text(".ccpr-state/workitems.lock\n")
    commit_all(root, "initial project state")
    return root


def _wt(project, run_id):
    return worktrees.run_worktree_path(project, run_id)


def _config(**commands):
    return ProjectConfig(
        version=1, work_items=WorkItemsConfig(provider="files"), companion_level="phase", commands=commands
    )


def _sprint(project, *, exit=(), read_only=False, outputs=(), may_change=(), started=True):
    resolution = make_resolution(
        "software-project", ["sprint"], repeats={"sprint": "per-sprint"}, exit_criteria={"sprint": list(exit)}
    )
    manifest = resolution.recipes["software-project"].phases[0].manifest
    manifest.outputs, manifest.may_change, manifest.read_only = list(outputs), list(may_change), read_only
    resolution.recipes["software-project"].phases[0].team = ["senior-developer"]
    state = runs.start(resolution, "software-project", project)
    if started:
        runs.start_sprint(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP")
    return resolution, state


def _result(resolution, project, run_id, criterion_id, config=None):
    report = evaluate_report(resolution, project, run_id, config)
    return next(c for c in report.criteria if c.id == criterion_id)


def _commit(tree, name, text="x\n"):
    path = tree / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    commit_all(tree, f"add {name}")
    return gitops.rev_parse_head(tree)


# -- command ---------------------------------------------------------------------------------------------------------


def test_a_phase_exit_command_runs_in_the_sprint_worktree(project):
    resolution, state = _sprint(project, exit=[CommandCriterion(type="command", run="where")])

    result = _result(resolution, project, state.run, "exit[0]", _config(where=PRINT_CWD))

    assert result.status == "pass", result.detail
    assert result.detail.splitlines()[2] == str(_wt(project, state.run).resolve())


def test_a_phase_exit_command_of_a_run_without_a_started_sprint_runs_in_the_main_checkout(project):
    resolution, state = _sprint(project, exit=[CommandCriterion(type="command", run="where")], started=False)

    result = _result(resolution, project, state.run, "exit[0]", _config(where=PRINT_CWD))

    assert result.detail.splitlines()[2] == str(project.resolve())


# -- fresh_head ------------------------------------------------------------------------------------------------------


def _fresh_head_run(project):
    resolution, state = _sprint(project, exit=[ArtifactCriterion(type="artifact", path="report.md", fresh_head=True)])
    return resolution, state, _wt(project, state.run)


def _write_report(project, reviewed_head):
    (project / "report.md").write_text(f"---\nreviewed_head: {reviewed_head}\n---\nbody\n")


def test_fresh_head_of_a_sprint_passes_when_reviewed_head_is_the_sprint_branch_tip_even_if_the_base_moved(project):
    resolution, state, worktree = _fresh_head_run(project)
    _commit(worktree, "own.txt")
    _write_report(project, gitops.rev_parse_head(worktree))
    _commit(project, "other.txt")

    assert _result(resolution, project, state.run, "exit[0]").status == "pass"


def test_fresh_head_of_a_sprint_is_stale_when_the_sprint_branch_moved_after_the_review(project):
    resolution, state, worktree = _fresh_head_run(project)
    _write_report(project, gitops.rev_parse_head(worktree))
    _commit(worktree, "after-the-review.txt")

    result = _result(resolution, project, state.run, "exit[0]")

    assert result.status == "fail"
    assert "stale review" in result.detail and "after-the-review.txt" in result.detail
    assert f"the sprint branch {BRANCH}" in result.detail


def test_fresh_head_of_a_sprint_fails_naming_the_branch_when_it_is_missing(project):
    resolution, state, worktree = _fresh_head_run(project)
    _write_report(project, gitops.rev_parse_head(project))
    gitops.run(project, ["worktree", "remove", "--force", str(worktree)])
    gitops.run(project, ["branch", "-D", BRANCH])

    result = _result(resolution, project, state.run, "exit[0]")

    assert result.status == "fail"
    assert f"the sprint branch {BRANCH} does not exist" in result.detail


# -- unchanged and read-only -----------------------------------------------------------------------------------------


def test_unchanged_fails_on_a_write_into_the_sprint_worktree_and_names_the_tree(project):
    resolution, state = _sprint(project, exit=[UnchangedCriterion(type="unchanged", paths=["guarded/"])])
    (_wt(project, state.run) / "guarded" / "keep.md").write_text("edited\n")

    result = _result(resolution, project, state.run, "exit[0]")

    assert result.status == "fail"
    assert "worktree: changed since the phase began: guarded/keep.md" in result.detail
    assert "main checkout" not in result.detail


def test_unchanged_fails_on_a_write_into_the_main_checkout_and_names_the_tree(project):
    resolution, state = _sprint(project, exit=[UnchangedCriterion(type="unchanged", paths=["guarded/"])])
    (project / "guarded" / "keep.md").write_text("edited\n")

    result = _result(resolution, project, state.run, "exit[0]")

    assert result.status == "fail"
    assert "main checkout: changed since the phase began: guarded/keep.md" in result.detail


def test_unchanged_passes_when_neither_tree_changed(project):
    resolution, state = _sprint(project, exit=[UnchangedCriterion(type="unchanged", paths=["guarded/"])])

    assert _result(resolution, project, state.run, "exit[0]").status == "pass"


def test_the_default_unchanged_fails_on_a_protected_path_written_into_the_sprint_worktree(project):
    resolution, state = _sprint(project)
    (_wt(project, state.run) / ".ccpr-custom" / "recipe.md").write_text("edited\n")

    result = _result(resolution, project, state.run, "unchanged")

    assert (
        result.status == "fail" and "worktree: changed since the phase began: .ccpr-custom/recipe.md" in result.detail
    )


def test_the_default_unchanged_does_not_count_a_protected_path_the_landing_brought_into_the_sprint_branch(project):
    resolution, state = _sprint(project)
    _commit(project, ".ccpr-custom/recipe.md", "changed by a human on the base branch\n")
    landing.land(project, runs.load_run(project, state.run))

    result = _result(resolution, project, state.run, "unchanged")

    assert "worktree:" not in result.detail  # the main checkout's own change is a different matter


def test_read_only_fails_on_a_write_into_the_sprint_worktree(project):
    resolution, state = _sprint(project, read_only=True)
    (_wt(project, state.run) / "edited.md").write_text("oops\n")

    result = _result(resolution, project, state.run, "read-only")

    assert result.status == "fail" and "worktree: changed since the phase began: edited.md" in result.detail


def test_unchanged_of_a_run_without_a_started_sprint_looks_at_the_main_checkout_only(project):
    resolution, state = _sprint(project, exit=[UnchangedCriterion(type="unchanged", paths=["guarded/"])], started=False)
    (project / "guarded" / "keep.md").write_text("edited\n")

    result = _result(resolution, project, state.run, "exit[0]")

    assert (result.status, result.detail) == ("fail", "changed since the phase began: guarded/keep.md")


# -- sprint-branch ---------------------------------------------------------------------------------------------------

SPRINT_BRANCH_EXIT = [SprintBranchCriterion(type="sprint-branch")]


def _sprint_branch(project, **kwargs):
    resolution, state = _sprint(project, exit=SPRINT_BRANCH_EXIT, **kwargs)
    return resolution, state, lambda: _result(resolution, project, state.run, "exit[0]")


def test_the_sprint_branch_criterion_passes_for_a_landed_sprint_in_its_worktree(project):
    _resolution_, state, result = _sprint_branch(project)

    outcome = result()

    assert outcome.status == "pass"
    assert outcome.detail == (
        f"the sprint worktree {_wt(project, state.run)} is on {BRANCH}, it has everything the base branch 'main' changed in code, "
        "no merge is in progress, nothing is uncommitted"
    )


def test_the_sprint_branch_criterion_fails_while_the_base_branch_moved_in_code(project):
    _resolution_, _state, result = _sprint_branch(project)
    _commit(project, "src/code.py")

    outcome = result()

    assert outcome.status == "fail"
    assert outcome.detail == (
        f"the integration branch main has changes the run branch {BRANCH} lacks -- run `ccpr runs land`, then the "
        "holistic review again (`holistic-review/review`), then the gate again"
    )


def test_the_sprint_branch_criterion_passes_once_the_landing_brought_the_move_in(project):
    _resolution_, state, result = _sprint_branch(project)
    _commit(project, "src/code.py")
    landing.land(project, runs.load_run(project, state.run))

    assert result().status == "pass"


def test_the_sprint_branch_criterion_ignores_what_the_phase_commits_on_the_base_branch_itself(project):
    _resolution_, state, result = _sprint_branch(
        project, outputs=[".ccpr-docs/project/sprint.md", ".ccpr-docs/reviews/{run}-{phase}-{iteration}.md"]
    )
    _commit(project, ".ccpr-docs/project/sprint.md")
    _commit(project, f".ccpr-docs/reviews/{state.run}-sprint-0.md")

    assert result().status == "pass"


def test_the_sprint_branch_criterion_ignores_what_the_phase_may_change_on_the_base_branch(project):
    _resolution_, _state, result = _sprint_branch(project, may_change=[".claude/rules/constitution.md"])
    _commit(project, ".claude/rules/constitution.md")

    assert result().status == "pass"


def test_the_sprint_branch_criterion_ignores_the_agent_memory_committed_on_the_base_branch(project):
    _resolution_, _state, result = _sprint_branch(project)
    _commit(project, ".claude/agent-memory/senior-developer/MEMORY.md")

    assert result().status == "pass"


def test_the_sprint_branch_criterion_still_fails_for_a_code_change_next_to_the_phases_own_paths(project):
    _resolution_, _state, result = _sprint_branch(project, outputs=[".ccpr-docs/project/sprint.md"])
    _commit(project, ".ccpr-docs/project/sprint.md")
    _commit(project, "src/code.py")

    assert result().status == "fail"


def test_the_sprint_branch_criterion_fails_for_a_report_path_of_another_run_on_the_base_branch(project):
    _resolution_, _state, result = _sprint_branch(project, outputs=[".ccpr-docs/reviews/{run}-{phase}-{iteration}.md"])
    _commit(project, ".ccpr-docs/reviews/another-run-sprint-0.md")

    assert result().status == "fail"


def test_the_sprint_branch_criterion_fails_naming_the_wrong_checkout_of_the_worktree(project):
    _resolution_, state, result = _sprint_branch(project)
    gitops.run(_wt(project, state.run), ["switch", "-q", "-c", "elsewhere"])

    outcome = result()

    assert outcome.status == "fail" and f"not {BRANCH}" in outcome.detail


def test_the_sprint_branch_criterion_fails_for_an_uncommitted_change_in_the_worktree(project):
    _resolution_, state, result = _sprint_branch(project)
    (_wt(project, state.run) / "dirty.txt").write_text("x\n")

    outcome = result()

    assert outcome.status == "fail" and "uncommitted changes: dirty.txt" in outcome.detail


def test_the_sprint_branch_criterion_errors_closed_when_git_cannot_tell(project, monkeypatch):
    _resolution_, _state, result = _sprint_branch(project)

    def broken(*_args, **_kwargs):
        raise RuntimeError("git is gone")

    monkeypatch.setattr(landing, "not_landed_reason", broken)

    outcome = result()

    assert outcome.status == "error"
    assert outcome.detail == "cannot tell whether the sprint is landed: git is gone"


def test_the_sprint_branch_criterion_fails_for_a_run_without_a_sprint(project):
    _resolution_, _state, result = _sprint_branch(project, started=False)

    outcome = result()

    assert outcome.status == "fail" and "start one with `ccpr sprint start`" in outcome.detail


def test_the_sprint_branch_criterion_without_a_phase_entry_ignores_no_path(project):
    from ccpr.engine import gate

    _resolution_, state = _sprint(project)
    _commit(project, ".ccpr-docs/project/sprint.md")

    result = gate._evaluate_sprint_branch("exit[0]", project, runs.load_run(project, state.run))

    assert result.status == "fail" and "ccpr runs land" in result.detail
