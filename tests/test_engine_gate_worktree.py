"""Gate criteria of a run in a worktree look at the tree their subject lives in: `read-only` and
`unchanged` at the main checkout and the worktree, `command` in the worktree, `artifact` in the
main checkout. A run without the record is judged as before.
"""

import dataclasses
import shutil
import sys
from pathlib import Path

import pytest

from ccpr.engine import flow, gitops, readonly, runs, worktrees
from ccpr.resolver import Resolution, ResolvedPhaseEntry, ResolvedRecipe, Source
from ccpr.schema.config import ProjectConfig, WorkItemsConfig
from ccpr.schema.criteria import ArtifactCriterion, CommandCriterion, UnchangedCriterion
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.recipe import MilestonePolicy, PhaseEntry, Recipe, WorkItemPolicy

from _engine_test_helpers import commit_all, evaluate_report, init_repo

PRINT_CWD = f'{sys.executable} -c "import os; print(os.getcwd())"'
MAIN = "main checkout"
WORKTREE = "worktree"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    (root / "guarded").mkdir()
    (root / "guarded" / "keep.md").write_text("keep\n")
    (root / ".ccpr-custom").mkdir()
    (root / ".ccpr-custom" / "recipe.md").write_text("recipe\n")
    (root / "ccpr.config.yml").write_text("version: 1\n")
    commit_all(root, "initial project state")
    return root


def _wt(project, run_id):
    return worktrees.run_worktree_path(project, run_id)


def _resolution(*, worktree=True, exit=(), read_only=False, team=(), may_change=(), dod=None):
    manifest = PhaseManifest(
        id="build",
        title="Build",
        tags=[],
        team=list(team),
        inputs=[],
        outputs=[],
        steps=[],
        exit=list(exit),
        read_only=read_only,
        may_change=list(may_change),
    )
    source = Source("ccpr", "ccpr", Path("/dev/null"))
    recipe = Recipe(
        id="pb",
        version=1,
        title="Pb",
        summary="test recipe",
        work_item=WorkItemPolicy(mode="none"),
        milestone=MilestonePolicy(mode="none"),
        phases=[PhaseEntry(use="build")],
        dod=dod,
        worktree=worktree,
    )
    entry = ResolvedPhaseEntry(
        use="build",
        manifest=manifest,
        steps=[],
        step_groups=[],
        team=list(team),
        gate_by=None,
        outcomes=None,
        repeat=None,
    )
    resolved = ResolvedRecipe(recipe=recipe, source=source, path=Path("/dev/null"), phases=[entry])
    return Resolution(sources=[source], recipes={"pb": resolved}, errors=[], warnings=[])


def _config(**commands):
    return ProjectConfig(
        version=1, work_items=WorkItemsConfig(provider="files"), companion_level="phase", commands=commands
    )


def _result(resolution, project, run_id, criterion_id, config=None):
    report = evaluate_report(resolution, project, run_id, config)
    return next(c for c in report.criteria if c.id == criterion_id)


def _start(project, **kwargs):
    resolution = _resolution(**kwargs)
    return resolution, runs.start(resolution, "pb", project)


def _read_only_run(project, **kwargs):
    resolution, state = _start(project, read_only=True, **kwargs)
    return resolution, state, lambda: _result(resolution, project, state.run, "read-only")


# --- read-only ---------------------------------------------------------------------------------


def test_read_only_passes_when_neither_the_main_checkout_nor_the_worktree_changed(project):
    _resolution_, _state, result = _read_only_run(project)

    assert (result().status, result().detail) == ("pass", "unchanged since the phase began")


def test_read_only_fails_on_a_write_into_the_main_checkout_and_names_the_tree(project):
    _resolution_, _state, result = _read_only_run(project)
    (project / "edited-in-main.md").write_text("oops\n")

    outcome = result()

    assert outcome.status == "fail"
    assert f"{MAIN}: changed since the phase began: edited-in-main.md" in outcome.detail
    assert WORKTREE not in outcome.detail


def test_read_only_fails_on_a_write_into_the_worktree_and_names_the_tree(project):
    _resolution_, state, result = _read_only_run(project)
    (_wt(project, state.run) / "edited-in-worktree.md").write_text("oops\n")

    outcome = result()

    assert outcome.status == "fail"
    assert f"{WORKTREE}: changed since the phase began: edited-in-worktree.md" in outcome.detail
    assert MAIN not in outcome.detail


def test_read_only_names_the_paths_of_both_trees_when_both_changed(project):
    _resolution_, state, result = _read_only_run(project)
    (project / "edited-in-main.md").write_text("oops\n")
    (_wt(project, state.run) / "edited-in-worktree.md").write_text("oops\n")

    outcome = result()

    assert outcome.status == "fail"
    assert f"{MAIN}: changed since the phase began: edited-in-main.md" in outcome.detail
    assert f"{WORKTREE}: changed since the phase began: edited-in-worktree.md" in outcome.detail


def test_read_only_yields_one_result_for_a_worktree_run(project):
    resolution, state, _result_ = _read_only_run(project)

    report = evaluate_report(resolution, project, state.run, None)

    assert [c.id for c in report.criteria] == ["read-only"]


def test_read_only_fails_closed_when_the_worktree_base_is_missing(project):
    _resolution_, state, result = _read_only_run(project)
    runs.update(project, state.run, "test", worktree_iteration_content_base=None)

    outcome = result()

    assert outcome.status == "error"
    assert f"{WORKTREE}: no base recorded" in outcome.detail


def test_read_only_fails_closed_when_git_cannot_compare_the_worktree(project, monkeypatch):
    _resolution_, state, result = _read_only_run(project)
    real = readonly.changed_path_ids

    def refuse_in_the_worktree(root, *args, **kwargs):
        if Path(root) == _wt(project, state.run):
            raise gitops.GitError("git diff-tree failed")
        return real(root, *args, **kwargs)

    monkeypatch.setattr(readonly, "changed_path_ids", refuse_in_the_worktree)

    outcome = result()

    assert outcome.status == "error"
    assert f"{WORKTREE}: cannot compare against the phase's base" in outcome.detail


def test_read_only_fails_closed_when_git_cannot_compare_the_main_checkout(project, monkeypatch):
    _resolution_, state, result = _read_only_run(project)
    real = readonly.changed_path_ids

    def refuse_in_the_main_checkout(root, *args, **kwargs):
        if Path(root) == project:
            raise gitops.GitError("git diff-tree failed")
        return real(root, *args, **kwargs)

    monkeypatch.setattr(readonly, "changed_path_ids", refuse_in_the_main_checkout)

    outcome = result()

    assert outcome.status == "error"
    assert f"{MAIN}: cannot compare against the phase's base" in outcome.detail


def test_an_error_in_one_tree_wins_over_a_change_in_the_other(project):
    _resolution_, state, result = _read_only_run(project)
    runs.update(project, state.run, "test", worktree_iteration_content_base=None)
    (project / "edited-in-main.md").write_text("oops\n")

    outcome = result()

    assert outcome.status == "error"
    assert f"{WORKTREE}: no base recorded" in outcome.detail
    assert f"{MAIN}: changed since the phase began: edited-in-main.md" in outcome.detail


def test_read_only_fails_closed_when_the_worktree_directory_is_gone(project):
    _resolution_, state, result = _read_only_run(project)
    shutil.rmtree(_wt(project, state.run))

    assert result().status == "error"


def _build_then_read_only_audit(project):
    resolution = _resolution()
    resolved = resolution.recipes["pb"]
    build = resolved.phases[0]
    audit = dataclasses.replace(
        build, use="audit", manifest=dataclasses.replace(build.manifest, id="audit", read_only=True)
    )
    resolved.phases.append(audit)
    resolved.recipe.phases.append(PhaseEntry(use="audit"))
    state = runs.start(resolution, "pb", project)
    (_wt(project, state.run) / "built-in-build-phase.md").write_text("allowed while the build phase runs\n")
    return resolution, state


def test_read_only_phase_entered_by_a_gate_measures_from_the_fresh_worktree_base(project):
    resolution, state = _build_then_read_only_audit(project)
    in_worktree = readonly.compute_content_base(_wt(project, state.run))

    updated = flow.gate_passed(resolution, project, state.run)

    assert updated.phase == "audit"
    assert updated.worktree_iteration_content_base == in_worktree
    assert updated.worktree_iteration_content_base != state.worktree_iteration_content_base
    assert _result(resolution, project, state.run, "read-only").status == "pass"


def test_read_only_phase_entered_by_a_gate_fails_on_a_worktree_write_and_names_the_tree(project):
    resolution, state = _build_then_read_only_audit(project)
    flow.gate_passed(resolution, project, state.run)
    (_wt(project, state.run) / "written-in-audit.md").write_text("oops\n")

    outcome = _result(resolution, project, state.run, "read-only")

    assert outcome.status == "fail"
    assert f"{WORKTREE}: changed since the phase began: written-in-audit.md" in outcome.detail
    assert "built-in-build-phase.md" not in outcome.detail
    assert MAIN not in outcome.detail


def test_read_only_phase_entered_by_a_gate_fails_on_a_main_checkout_write_and_names_the_tree(project):
    resolution, state = _build_then_read_only_audit(project)
    flow.gate_passed(resolution, project, state.run)
    (project / "written-in-main.md").write_text("oops\n")

    outcome = _result(resolution, project, state.run, "read-only")

    assert outcome.status == "fail"
    assert f"{MAIN}: changed since the phase began: written-in-main.md" in outcome.detail
    assert WORKTREE not in outcome.detail


def test_read_only_of_a_run_without_a_worktree_is_judged_as_before(project):
    _resolution_, _state, result = _read_only_run(project, worktree=False)
    assert result().status == "pass"
    (project / "edited-in-main.md").write_text("oops\n")

    outcome = result()

    assert (outcome.status, outcome.detail) == ("fail", "changed since the phase began: edited-in-main.md")


# --- unchanged -----------------------------------------------------------------------------------


def _unchanged_run(project, **kwargs):
    criterion = UnchangedCriterion(type="unchanged", paths=["guarded/"])
    resolution, state = _start(project, exit=[criterion], **kwargs)
    return resolution, state, lambda: _result(resolution, project, state.run, "exit[0]")


def test_unchanged_passes_when_neither_tree_changed_under_its_paths(project):
    _resolution_, _state, result = _unchanged_run(project)

    assert result().status == "pass"


def test_unchanged_fails_on_a_write_into_the_main_checkout_and_names_the_tree(project):
    _resolution_, _state, result = _unchanged_run(project)
    (project / "guarded" / "keep.md").write_text("edited\n")

    outcome = result()

    assert outcome.status == "fail"
    assert f"{MAIN}: changed since the phase began: guarded/keep.md" in outcome.detail
    assert WORKTREE not in outcome.detail


def test_unchanged_fails_on_a_write_into_the_worktree_and_names_the_tree(project):
    _resolution_, state, result = _unchanged_run(project)
    (_wt(project, state.run) / "guarded" / "new.md").write_text("new\n")

    outcome = result()

    assert outcome.status == "fail"
    assert f"{WORKTREE}: changed since the phase began: guarded/new.md" in outcome.detail
    assert MAIN not in outcome.detail


def test_unchanged_ignores_changes_in_both_trees_outside_its_paths(project):
    _resolution_, state, result = _unchanged_run(project)
    (project / "elsewhere.md").write_text("x\n")
    (_wt(project, state.run) / "elsewhere.md").write_text("x\n")

    assert result().status == "pass"


def test_unchanged_measures_the_worktree_from_the_phase_it_began_in_not_from_the_run_start(project):
    _resolution_, state, result = _unchanged_run(project)
    runs.update(project, state.run, "test", worktree_run_content_base=None)

    assert result().status == "pass"


def test_unchanged_fails_closed_when_the_worktree_base_is_missing(project):
    _resolution_, state, result = _unchanged_run(project)
    runs.update(project, state.run, "test", worktree_iteration_content_base=None)

    outcome = result()

    assert outcome.status == "error"
    assert f"{WORKTREE}: no base recorded" in outcome.detail


def test_unchanged_fails_closed_when_git_cannot_compare_the_worktree(project, monkeypatch):
    _resolution_, state, result = _unchanged_run(project)
    real = readonly.changed_path_ids

    def refuse_in_the_worktree(root, *args, **kwargs):
        if Path(root) == _wt(project, state.run):
            raise gitops.GitError("git diff-tree failed")
        return real(root, *args, **kwargs)

    monkeypatch.setattr(readonly, "changed_path_ids", refuse_in_the_worktree)

    assert result().status == "error"


def test_the_dod_unchanged_is_measured_in_both_trees_from_the_run_start(project):
    dod = [UnchangedCriterion(type="unchanged", paths=["guarded/"])]
    resolution, state = _start(project, dod=dod)
    flow.gate_passed(resolution, project, state.run)
    assert _result(resolution, project, state.run, "dod[0]").status == "pass"
    (_wt(project, state.run) / "guarded" / "keep.md").write_text("edited in the worktree\n")

    in_worktree = _result(resolution, project, state.run, "dod[0]")
    (_wt(project, state.run) / "guarded" / "keep.md").write_text("keep\n")
    (project / "guarded" / "keep.md").write_text("edited in the main checkout\n")
    in_main = _result(resolution, project, state.run, "dod[0]")

    assert in_worktree.status == "fail"
    assert f"{WORKTREE}: changed since the phase began: guarded/keep.md" in in_worktree.detail
    assert in_main.status == "fail"
    assert f"{MAIN}: changed since the phase began: guarded/keep.md" in in_main.detail


def test_the_dod_unchanged_fails_closed_when_the_worktree_run_base_is_missing(project):
    dod = [UnchangedCriterion(type="unchanged", paths=["guarded/"])]
    resolution, state = _start(project, dod=dod)
    flow.gate_passed(resolution, project, state.run)
    runs.update(project, state.run, "test", worktree_run_content_base=None)

    outcome = _result(resolution, project, state.run, "dod[0]")

    assert outcome.status == "error"
    assert f"{WORKTREE}: no base recorded" in outcome.detail


@pytest.mark.parametrize("relative_path", [".ccpr-custom/new.md", "ccpr.config.yml", ".claude/rules/new.md"])
def test_the_default_unchanged_of_a_phase_with_a_team_fails_on_a_protected_path_in_either_tree(project, relative_path):
    resolution, state = _start(project, team=["senior-developer"])
    unchanged = lambda: _result(resolution, project, state.run, "unchanged")  # noqa: E731
    assert unchanged().status == "pass"

    for label, root in ((MAIN, project), (WORKTREE, _wt(project, state.run))):
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("changed\n")

        outcome = unchanged()

        assert outcome.status == "fail", label
        assert f"{label}: changed since the phase began: {relative_path}" in outcome.detail
        target.unlink()


def test_the_default_unchanged_leaves_what_the_phase_may_change_alone_in_both_trees(project):
    resolution, state = _start(project, team=["senior-developer"], may_change=[".ccpr-custom/"])
    (project / ".ccpr-custom" / "new.md").write_text("x\n")
    (_wt(project, state.run) / ".ccpr-custom" / "new.md").write_text("x\n")

    assert _result(resolution, project, state.run, "unchanged").status == "pass"


def test_the_default_unchanged_fails_closed_when_the_worktree_base_is_missing(project):
    resolution, state = _start(project, team=["senior-developer"])
    runs.update(project, state.run, "test", worktree_iteration_content_base=None)

    outcome = _result(resolution, project, state.run, "unchanged")

    assert outcome.status == "error"
    assert f"{WORKTREE}: no base recorded" in outcome.detail


def test_unchanged_of_a_run_without_a_worktree_is_judged_as_before(project):
    _resolution_, _state, result = _unchanged_run(project, worktree=False)
    assert result().status == "pass"
    (project / "guarded" / "keep.md").write_text("edited\n")

    outcome = result()

    assert (outcome.status, outcome.detail) == ("fail", "changed since the phase began: guarded/keep.md")


# --- command -------------------------------------------------------------------------------------


def _printed_cwd(result):
    assert result.status == "pass", result.detail
    return Path(result.detail.splitlines()[2]).resolve()


def test_a_phase_exit_command_runs_in_the_worktree(project):
    resolution, state = _start(project, exit=[CommandCriterion(type="command", run="where")])

    result = _result(resolution, project, state.run, "exit[0]", _config(where=PRINT_CWD))

    assert _printed_cwd(result) == _wt(project, state.run).resolve()


def test_the_dod_command_runs_in_the_worktree(project):
    resolution, state = _start(project, dod=[CommandCriterion(type="command", run="where")])
    flow.gate_passed(resolution, project, state.run)

    result = _result(resolution, project, state.run, "dod[0]", _config(where=PRINT_CWD))

    assert _printed_cwd(result) == _wt(project, state.run).resolve()


def test_a_command_of_a_run_without_a_worktree_runs_in_the_main_checkout(project):
    resolution, state = _start(project, worktree=False, exit=[CommandCriterion(type="command", run="where")])

    result = _result(resolution, project, state.run, "exit[0]", _config(where=PRINT_CWD))

    assert _printed_cwd(result) == project.resolve()


def test_a_command_criterion_evaluated_without_a_run_state_runs_in_the_main_checkout(project):
    from ccpr.engine import gate

    criterion = CommandCriterion(type="command", run="where")

    result = gate._evaluate_criterion("exit[0]", criterion, project, _config(where=PRINT_CWD), None, run_state=None)

    assert _printed_cwd(result) == project.resolve()


def test_a_command_of_a_worktree_run_is_an_error_when_the_worktree_is_gone(project):
    resolution, state = _start(project, exit=[CommandCriterion(type="command", run="where")])
    shutil.rmtree(_wt(project, state.run))

    result = _result(resolution, project, state.run, "exit[0]", _config(where=PRINT_CWD))

    assert result.status == "error"


# --- artifact ------------------------------------------------------------------------------------


def test_an_artifact_is_looked_up_in_the_main_checkout(project):
    resolution, state = _start(project, exit=[ArtifactCriterion(type="artifact", path="report.md")])
    assert _result(resolution, project, state.run, "exit[0]").status == "fail"

    (_wt(project, state.run) / "report.md").write_text("only in the worktree\n")
    in_worktree_only = _result(resolution, project, state.run, "exit[0]")
    (project / "report.md").write_text("in the main checkout\n")
    in_main = _result(resolution, project, state.run, "exit[0]")

    assert in_worktree_only.status == "fail"
    assert in_main.status == "pass"


# --- artifact: fresh_head ------------------------------------------------------------------------


def _fresh_head_run(project):
    exit_ = [ArtifactCriterion(type="artifact", path="report.md", fresh_head=True)]
    resolution, state = _start(project, exit=exit_)
    return resolution, state, _wt(project, state.run)


def _commit_in_worktree(worktree, name):
    (worktree / name).write_text(f"{name}\n")
    gitops.run(worktree, ["add", name])
    gitops.run(worktree, ["commit", "-q", "-m", f"add {name}"])


def _write_report(project, reviewed_head):
    (project / "report.md").write_text(f"---\nreviewed_head: {reviewed_head}\n---\nbody\n")


def _fresh_head(resolution, project, state):
    return _result(resolution, project, state.run, "exit[0]")


def test_fresh_head_of_a_worktree_run_passes_when_reviewed_head_is_the_run_branch_tip(project):
    resolution, state, worktree = _fresh_head_run(project)
    _commit_in_worktree(worktree, "own.txt")
    _write_report(project, gitops.rev_parse_head(worktree))

    assert _fresh_head(resolution, project, state).status == "pass"


def test_fresh_head_of_a_worktree_run_ignores_code_another_run_put_on_the_integration_branch(project):
    resolution, state, worktree = _fresh_head_run(project)
    _commit_in_worktree(worktree, "own.txt")
    _write_report(project, gitops.rev_parse_head(worktree))
    (project / "other-runs-code.txt").write_text("x\n")
    commit_all(project, "another run lands")

    assert _fresh_head(resolution, project, state).status == "pass"


def test_fresh_head_of_a_worktree_run_is_stale_when_the_run_branch_moved_after_the_review(project):
    resolution, state, worktree = _fresh_head_run(project)
    _commit_in_worktree(worktree, "own.txt")
    _write_report(project, gitops.rev_parse_head(worktree))
    _commit_in_worktree(worktree, "after-the-review.txt")

    result = _fresh_head(resolution, project, state)

    assert result.status == "fail"
    assert "stale review" in result.detail and "after-the-review.txt" in result.detail
    assert f"run/{state.run}" in result.detail


def test_fresh_head_of_a_worktree_run_is_stale_for_a_review_made_before_the_runs_own_commit(project):
    resolution, state, worktree = _fresh_head_run(project)
    forked_from = gitops.rev_parse_head(worktree)
    _commit_in_worktree(worktree, "own.txt")
    _write_report(project, forked_from)

    result = _fresh_head(resolution, project, state)

    assert result.status == "fail"
    assert "own.txt" in result.detail


def test_fresh_head_of_a_worktree_run_is_stale_when_reviewed_head_is_not_in_the_run_branch(project):
    resolution, state, worktree = _fresh_head_run(project)
    (project / "unrelated.txt").write_text("x\n")
    commit_all(project, "a commit the run branch does not have")
    _write_report(project, gitops.rev_parse_head(project))

    result = _fresh_head(resolution, project, state)

    assert result.status == "fail"
    assert f"not a commit in the history of the run branch run/{state.run}" in result.detail


def test_fresh_head_of_a_worktree_run_fails_naming_the_branch_when_it_is_missing(project):
    resolution, state, worktree = _fresh_head_run(project)
    _write_report(project, gitops.rev_parse_head(project))
    gitops.run(project, ["worktree", "remove", "--force", str(worktree)])
    gitops.run(project, ["branch", "-D", f"run/{state.run}"])

    result = _fresh_head(resolution, project, state)

    assert result.status == "fail"
    assert f"the run branch run/{state.run} does not exist" in result.detail


def test_fresh_head_of_a_run_without_a_worktree_is_still_compared_with_the_projects_head(project):
    resolution, state = _start(
        project, worktree=False, exit=[ArtifactCriterion(type="artifact", path="report.md", fresh_head=True)]
    )
    _write_report(project, gitops.rev_parse_head(project))
    assert _fresh_head(resolution, project, state).status == "pass"

    (project / "later.txt").write_text("x\n")
    commit_all(project, "later")

    result = _fresh_head(resolution, project, state)
    assert result.status == "fail"
    assert "the project's HEAD" in result.detail


def test_fresh_head_without_a_run_state_is_compared_with_the_projects_head(project):
    from ccpr.engine import gate

    criterion = ArtifactCriterion(type="artifact", path="report.md", fresh_head=True)
    _write_report(project, gitops.rev_parse_head(project))

    result = gate._evaluate_artifact("exit[0]", criterion, project, None, run_state=None)

    assert result.status == "pass"


# --- the default unchanged check across the 0.6.0 layout move ------------------------------------

EMPTY_PLACEHOLDER = Path(".ccpr-custom") / "recipes" / ".gitkeep"


@pytest.fixture
def legacy_project(tmp_path):
    """A project as 0.4.x left it: its own recipes under `.ccpr-local/`, committed."""
    root = init_repo(tmp_path / "legacy")
    (root / ".ccpr-local" / "recipes").mkdir(parents=True)
    (root / ".ccpr-local" / "recipes" / ".gitkeep").write_text("")
    (root / ".ccpr-local" / "recipes" / "mine.md").write_text("my recipe\n")
    (root / "ccpr.config.yml").write_text("version: 1\n")
    commit_all(root, "project with the old layout")
    return root


def _move_layout(tree, *, edit=None):
    git = lambda *args: gitops.run(tree, list(args))  # noqa: E731
    git("mv", ".ccpr-local", ".ccpr-custom")
    if edit is not None:
        (tree / ".ccpr-custom" / edit).write_text("edited while moving\n")
    git("add", "-A")
    git("-c", "user.email=t@example.com", "-c", "user.name=T", "commit", "-q", "-m", "move the layout")


def _default_unchanged(project, **kwargs):
    resolution, state = _start(project, team=["senior-developer"], **kwargs)
    return lambda: _result(resolution, project, state.run, "unchanged"), state


def test_default_unchanged_passes_when_the_main_checkout_moved_ccpr_local_to_ccpr_custom(legacy_project):
    result, _state = _default_unchanged(legacy_project, worktree=False)
    _move_layout(legacy_project)

    outcome = result()

    assert (outcome.status, outcome.detail) == ("pass", "unchanged since the phase began")


def test_default_unchanged_fails_naming_a_moved_file_whose_content_was_edited_while_moving(legacy_project):
    result, _state = _default_unchanged(legacy_project, worktree=False)
    _move_layout(legacy_project, edit="recipes/mine.md")

    outcome = result()

    assert (outcome.status, outcome.detail) == (
        "fail",
        "changed since the phase began: .ccpr-custom/recipes/mine.md",
    )


def test_default_unchanged_fails_on_a_new_file_next_to_the_moved_ones(legacy_project):
    result, _state = _default_unchanged(legacy_project, worktree=False)
    _move_layout(legacy_project)
    (legacy_project / ".ccpr-custom" / "recipes" / "new.md").write_text("new\n")

    outcome = result()

    assert (outcome.status, outcome.detail) == (
        "fail",
        "changed since the phase began: .ccpr-custom/recipes/new.md",
    )


def test_default_unchanged_fails_on_a_moved_file_that_is_a_different_file_in_the_base(legacy_project):
    result, _state = _default_unchanged(legacy_project, worktree=False)
    _move_layout(legacy_project)
    (legacy_project / ".ccpr-custom" / "recipes" / "copy.md").write_text("my recipe\n")

    assert result().detail == "changed since the phase began: .ccpr-custom/recipes/copy.md"


def test_default_unchanged_passes_for_an_empty_recipes_placeholder_created_after_the_phase_began(project):
    result, _state = _default_unchanged(project, worktree=False)
    (project / EMPTY_PLACEHOLDER).parent.mkdir(parents=True)
    (project / EMPTY_PLACEHOLDER).write_text("")

    assert result().status == "pass"


def test_default_unchanged_fails_for_the_recipes_placeholder_with_content(project):
    result, _state = _default_unchanged(project, worktree=False)
    (project / EMPTY_PLACEHOLDER).parent.mkdir(parents=True)
    (project / EMPTY_PLACEHOLDER).write_text("not empty\n")

    assert result().detail == "changed since the phase began: .ccpr-custom/recipes/.gitkeep"


def test_default_unchanged_fails_for_an_empty_gitkeep_outside_the_recipes_directory(project):
    result, _state = _default_unchanged(project, worktree=False)
    (project / ".ccpr-custom" / "phases").mkdir()
    (project / ".ccpr-custom" / "phases" / ".gitkeep").write_text("")

    assert result().detail == "changed since the phase began: .ccpr-custom/phases/.gitkeep"


def test_default_unchanged_passes_when_the_run_worktree_moved_ccpr_local_to_ccpr_custom(legacy_project):
    result, state = _default_unchanged(legacy_project)
    _move_layout(_wt(legacy_project, state.run))

    outcome = result()

    assert (outcome.status, outcome.detail) == ("pass", "unchanged since the phase began")


def test_default_unchanged_fails_in_the_worktree_for_a_moved_file_edited_while_moving(legacy_project):
    result, state = _default_unchanged(legacy_project)
    _move_layout(_wt(legacy_project, state.run), edit="recipes/mine.md")

    outcome = result()

    assert outcome.status == "fail"
    assert outcome.detail == f"{WORKTREE}: changed since the phase began: .ccpr-custom/recipes/mine.md"
