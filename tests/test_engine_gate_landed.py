"""The `landed` gate criterion: a run in a worktree is ready to merge into the integration branch. Declared in a
phase's exit it is evaluated there; in the definition of done of a run in a worktree it is implicit."""

import shutil
from pathlib import Path

import pytest

from ccpr.engine import flow, gate, gitops, runs, worktrees
from ccpr.resolver import Resolution, ResolvedPhaseEntry, ResolvedRecipe, Source
from ccpr.schema.criteria import CommandCriterion, LandedCriterion
from ccpr.schema.config import ProjectConfig, WorkItemsConfig
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.recipe import MilestonePolicy, PhaseEntry, Recipe, WorkItemPolicy

from _engine_test_helpers import commit_all, evaluate_report, git, init_repo
from _run_worktree_test_helpers import run_named


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    (root / "ccpr.config.yml").write_text("version: 1\n")
    commit_all(root, "initial project state")
    return root


def _wt(project, run_id):
    return worktrees.run_worktree_path(project, run_id)


def _resolution(*, worktree=True, exit=(), dod=None):
    manifest = PhaseManifest(
        id="land", title="Land", tags=[], team=[], inputs=[], outputs=[], steps=[], exit=list(exit)
    )
    source = Source("ccpr", "ccpr", Path("/dev/null"))
    recipe = Recipe(
        id="pb",
        version=1,
        title="Pb",
        summary="test recipe",
        work_item=WorkItemPolicy(mode="none"),
        milestone=MilestonePolicy(mode="none"),
        phases=[PhaseEntry(use="land")],
        dod=dod,
        worktree=worktree,
    )
    entry = ResolvedPhaseEntry(
        use="land", manifest=manifest, steps=[], step_groups=[], team=[], gate_by=None, outcomes=None, repeat=None
    )
    resolved = ResolvedRecipe(recipe=recipe, source=source, path=Path("/dev/null"), phases=[entry])
    return Resolution(sources=[source], recipes={"pb": resolved}, errors=[], warnings=[])


def _config(**commands):
    return ProjectConfig(
        version=1, work_items=WorkItemsConfig(provider="files"), companion_level="phase", commands=commands
    )


def _landed_run(project, **kwargs):
    """A run whose phase exit is `landed`; returns `(landed result getter, run state)`."""
    resolution = _resolution(exit=[LandedCriterion(type="landed")], **kwargs)
    state = runs.start(resolution, "pb", project)
    return (lambda: _criterion(resolution, project, state.run, "exit[0]")), state


def _criterion(resolution, project, run_id, criterion_id):
    report = evaluate_report(resolution, project, run_id, None)
    return next(c for c in report.criteria if c.id == criterion_id)


def _commit(tree, name, text, message="change"):
    (tree / name).parent.mkdir(parents=True, exist_ok=True)
    (tree / name).write_text(text)
    git(tree, "add", "--", name)
    git(tree, "commit", "-q", "-m", message)


def test_landed_passes_for_a_fresh_run_whose_integration_branch_moved_only_in_the_engine_state(project):
    result, _state = _landed_run(project)

    assert result().status == "pass"
    assert git(project, "log", "-1", "--format=%s").startswith("chore(ccpr)")  # the start commit is not on the run


def test_landed_passes_when_the_integration_branch_is_merged_in(project):
    result, state = _landed_run(project)
    _commit(project, "other.txt", "other\n")
    git(_wt(project, state.run), "merge", "-q", "--no-ff", "-m", "land", "refs/heads/main")

    assert result().status == "pass"


def test_landed_fails_when_the_integration_branch_moved_in_code_and_names_ccpr_runs_land(project):
    result, state = _landed_run(project)
    _commit(project, "other.txt", "other\n")

    outcome = result()

    assert outcome.status == "fail"
    assert outcome.detail == (
        f"the integration branch main has changes the run branch run/{state.run} lacks -- run "
        "`ccpr runs land`, then the gate again"
    )


def test_landed_counts_a_commit_that_changes_code_and_state_together_as_moved(project):
    result, _state = _landed_run(project)
    _commit(project, ".ccpr-state/x.yml", "x\n")
    (project / "mixed.txt").write_text("mixed\n")
    (project / ".ccpr-state" / "y.yml").write_text("y\n")
    commit_all(project, "state and code")

    assert result().status == "fail"


def test_landed_fails_for_a_protected_path_in_the_branch_diff_naming_commit_and_path(project):
    result, state = _landed_run(project)
    _commit(_wt(project, state.run), ".ccpr-custom/recipes/x.md", "x\n", "touch it")
    sha = git(_wt(project, state.run), "rev-parse", "HEAD").strip()

    outcome = result()

    assert outcome.status == "fail"
    assert f"{sha[:7]} .ccpr-custom/recipes/x.md" in outcome.detail
    assert "only a human changes" in outcome.detail


def _merge_that_changes_the_config(project, run_id):
    """Merge main into the run branch and change `ccpr.config.yml` in the merge commit; returns that commit."""
    tree = _wt(project, run_id)
    _commit(project, "other.txt", "other\n", "main moves")
    git(tree, "merge", "-q", "--no-commit", "--no-ff", "main")
    (tree / "ccpr.config.yml").write_text("version: 1\nextra: 1\n")
    git(tree, "add", "ccpr.config.yml")
    git(tree, "commit", "-q", "--no-edit")
    return git(tree, "rev-parse", "HEAD").strip()


def test_landed_names_reset_keep_for_a_merge_that_touches_a_protected_path_and_the_way_out_clears_it(project):
    result, state = _landed_run(project)
    merge = _merge_that_changes_the_config(project, state.run)

    refused = result()

    assert refused.status == "fail"
    assert f"{merge[:7]} ccpr.config.yml" in refused.detail
    assert (
        f"; if the merge commit {merge[:7]} is the tip of run/{state.run}, it is undone with "
        f"`git -C {_wt(project, state.run)} reset --keep {merge}^1`, to resolve the conflict again without them"
    ) in refused.detail
    assert "reset --hard" not in refused.detail
    assert run_named(refused.detail, "reset --keep").returncode == 0
    assert git(_wt(project, state.run), "rev-parse", "HEAD").strip() == git(project, "rev-parse", f"{merge}^1").strip()
    assert "only a human changes" not in (result().detail or "")


def test_the_reset_keep_way_out_refuses_and_keeps_an_uncommitted_change_to_a_file_it_would_touch(project):
    result, state = _landed_run(project)
    tree = _wt(project, state.run)
    merge = _merge_that_changes_the_config(project, state.run)
    detail = result().detail
    (tree / "ccpr.config.yml").write_text("version: 1\nuncommitted: 1\n")

    refused = run_named(detail, "reset --keep")

    assert refused.returncode != 0
    assert (tree / "ccpr.config.yml").read_text() == "version: 1\nuncommitted: 1\n"
    assert git(tree, "rev-parse", "HEAD").strip() == merge


def test_landed_fails_while_a_merge_is_in_progress_in_the_worktree(project):
    result, state = _landed_run(project)
    _commit(_wt(project, state.run), "shared.txt", "run side\n")
    _commit(project, "shared.txt", "main side\n")
    merge = gitops.run_git(
        ["git", "-C", str(_wt(project, state.run)), "merge", "--no-ff", "refs/heads/main"], capture_output=True
    )
    assert merge.returncode != 0
    git(_wt(project, state.run), "checkout", "--ours", "shared.txt")  # a half-done resolution; the merge stays open

    outcome = result()

    assert outcome.status == "fail"
    assert "a merge is in progress in" in outcome.detail
    assert "commit --no-edit" in outcome.detail


@pytest.mark.parametrize("checked_out", ["detached", "other-branch"])
def test_landed_fails_when_the_worktree_does_not_have_the_run_branch_checked_out_and_the_way_out_works(
    project, checked_out
):
    result, state = _landed_run(project)
    worktree = _wt(project, state.run)
    git(worktree, "switch", "-q", "--detach") if checked_out == "detached" else git(
        worktree, "switch", "-q", "-c", "scratch"
    )

    outcome = result()

    assert outcome.status == "fail"
    expected = "a detached HEAD" if checked_out == "detached" else "the branch scratch"
    assert f"the worktree {worktree} has {expected} checked out, not run/{state.run}" in outcome.detail
    assert run_named(outcome.detail, "switch run/").returncode == 0
    assert result().status == "pass"


def test_landed_checks_the_checked_out_branch_before_it_looks_at_the_integration_branch(project):
    result, state = _landed_run(project)
    _commit(project, "other.txt", "other\n")
    git(_wt(project, state.run), "switch", "-q", "--detach")

    outcome = result()

    assert "checked out, not run/" in outcome.detail
    assert "has changes the run branch" not in outcome.detail


def test_landed_fails_on_uncommitted_changes_in_the_worktree_naming_the_paths_and_committing_is_the_way_out(project):
    result, state = _landed_run(project)
    worktree = _wt(project, state.run)
    (worktree / "scratch.txt").write_text("loose\n")

    outcome = result()

    assert outcome.status == "fail"
    assert f"the worktree {worktree} has uncommitted changes: scratch.txt -- commit them" in outcome.detail
    assert "then run the gate again" in outcome.detail
    assert "ccpr runs land" not in outcome.detail
    assert run_named(outcome.detail, "add <paths>", paths="scratch.txt").returncode == 0
    assert run_named(outcome.detail, "commit -m", message="scratch").returncode == 0
    assert result().status == "pass"


def test_landed_names_an_uncommitted_path_without_terminal_escapes(project):
    result, state = _landed_run(project)
    (_wt(project, state.run) / "bad\x1b[31mname.txt").write_text("loose\n")

    outcome = result()

    assert "\x1b" not in outcome.detail
    assert "bad" in outcome.detail


def test_landed_ignores_a_change_under_the_agent_memory_in_the_worktree(project):
    result, state = _landed_run(project)
    memory = _wt(project, state.run) / ".claude" / "agent-memory" / "senior-developer"
    memory.mkdir(parents=True)
    (memory / "MEMORY.md").write_text("note\n")

    assert result().status == "pass"


def test_landed_looks_at_uncommitted_changes_before_the_integration_branch(project):
    result, state = _landed_run(project)
    _commit(project, "other.txt", "other\n")
    (_wt(project, state.run) / "scratch.txt").write_text("loose\n")

    outcome = result()

    assert "has uncommitted changes: scratch.txt" in outcome.detail
    assert "has changes the run branch" not in outcome.detail


def test_landed_passes_for_a_run_without_a_worktree_and_says_there_is_nothing_to_land(project):
    resolution = _resolution(worktree=False, exit=[LandedCriterion(type="landed")])
    state = runs.start(resolution, "pb", project)

    outcome = _criterion(resolution, project, state.run, "exit[0]")

    assert outcome.status == "pass"
    assert outcome.detail == f"run {state.run} has no worktree, so there is nothing to land"


def test_landed_fails_when_the_range_cannot_be_determined(project):
    result, _state = _landed_run(project)
    git(project, "checkout", "-q", "--detach")

    outcome = result()

    assert outcome.status == "fail"
    assert "detached HEAD" in outcome.detail


def test_landed_fails_when_the_run_branch_is_missing(project):
    result, state = _landed_run(project)
    shutil.rmtree(_wt(project, state.run))
    git(project, "worktree", "prune")
    git(project, "branch", "-D", f"run/{state.run}")

    outcome = result()

    assert outcome.status == "fail"
    assert f"the branch run/{state.run} of run {state.run} does not exist" in outcome.detail


def test_landed_fails_when_the_worktree_directory_is_missing(project):
    result, state = _landed_run(project)
    shutil.rmtree(_wt(project, state.run))

    outcome = result()

    assert outcome.status == "fail"
    assert f"the worktree {_wt(project, state.run)} of run {state.run} is missing" in outcome.detail


def test_landed_is_an_error_never_a_pass_when_git_fails(project, monkeypatch):
    result, _state = _landed_run(project)
    real = gitops.run

    def fail_the_comparison(repo_root, args, **kwargs):
        if args[:1] == ["merge-base"]:
            raise gitops.GitError("git merge-base failed")
        return real(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", fail_the_comparison)

    outcome = result()

    assert outcome.status == "error"
    assert "cannot tell whether the run is landed: git merge-base failed" in outcome.detail


# -- implicit in the definition of done of a run in a worktree ---------------------------------------------------


def _dod_run(project, *, worktree=True, dod=None):
    resolution = _resolution(worktree=worktree, dod=dod)
    state = runs.start(resolution, "pb", project)
    flow.gate_passed(resolution, project, state.run)
    return resolution, state


def test_the_dod_of_a_run_in_a_worktree_gets_landed_before_its_declared_criteria(project):
    resolution, state = _dod_run(project, dod=[CommandCriterion(type="command", run="tests")])

    report = gate.evaluate(resolution, project, state.run, _config(tests="true")).report

    assert [(c.id, c.type) for c in report.criteria] == [("landed", "landed"), ("dod[0]", "command")]
    assert [c.status for c in report.criteria] == ["pass", "pass"]


def test_the_dod_of_a_run_in_a_worktree_without_declared_criteria_has_landed_alone(project):
    resolution, state = _dod_run(project)

    report = gate.evaluate(resolution, project, state.run, None).report

    assert [(c.id, c.status) for c in report.criteria] == [("landed", "pass")]


def test_the_dod_of_a_run_without_a_worktree_has_no_landed_criterion(project):
    resolution, state = _dod_run(project, worktree=False, dod=[CommandCriterion(type="command", run="tests")])

    report = gate.evaluate(resolution, project, state.run, _config(tests="true")).report

    assert [c.id for c in report.criteria] == ["dod[0]"]


def test_the_dod_fails_when_the_integration_branch_moved_after_the_landing(project):
    resolution, state = _dod_run(project)
    _commit(project, "other.txt", "other\n")

    report = gate.evaluate(resolution, project, state.run, None).report

    assert report.verdict == "failed"
    assert [c.id for c in report.criteria if c.status == "fail"] == ["landed"]


def test_list_criteria_names_landed_for_the_dod_of_a_run_in_a_worktree_only(project, tmp_path):
    resolution, state = _dod_run(project, dod=[CommandCriterion(type="command", run="tests")])

    listed = gate.list_criteria(resolution, project, state.run, _config(tests="true"))

    assert [(c.id, c.type) for c in listed] == [("landed", "landed"), ("dod[0]", "command")]


def test_list_criteria_agrees_with_what_evaluate_reports_for_the_dod_of_a_run_in_a_worktree(project):
    resolution, state = _dod_run(project, dod=[CommandCriterion(type="command", run="tests")])
    config = _config(tests="true")

    listed = gate.list_criteria(resolution, project, state.run, config)
    report = gate.evaluate(resolution, project, state.run, config).report

    assert [(c.id, c.type) for c in listed] == [(c.id, c.type) for c in report.criteria]


def test_landed_detail_is_free_of_terminal_escapes_whether_it_fails_or_errors(project, monkeypatch):
    getter, _state = _landed_run(project)
    monkeypatch.setattr("ccpr.engine.landing.not_landed_reason", lambda root, run: "not landed\x1b[31m")
    failed = getter()

    def git_fails(root, run):
        raise gitops.GitError("git said\x1b[32m")

    monkeypatch.setattr("ccpr.engine.landing.not_landed_reason", git_fails)
    errored = getter()

    assert (failed.status, errored.status) == ("fail", "error")
    assert "not landed" in failed.detail and "git said" in errored.detail
    assert "\x1b" not in failed.detail + errored.detail


def test_landed_lists_no_agent_memory_path_among_the_uncommitted_ones(project):
    result, state = _landed_run(project)
    worktree = _wt(project, state.run)
    memory = worktree / ".claude" / "agent-memory" / "senior-developer"
    memory.mkdir(parents=True)
    (memory / "MEMORY.md").write_text("note\n")
    (worktree / "scratch.txt").write_text("loose\n")

    outcome = result()

    assert f"the worktree {worktree} has uncommitted changes: scratch.txt -- commit them" in outcome.detail
    assert "agent-memory" not in outcome.detail


def test_landed_checks_the_checked_out_branch_before_a_merge_in_progress(project):
    result, state = _landed_run(project)
    worktree = _wt(project, state.run)
    git(worktree, "switch", "-q", "--detach")
    merge_head = Path(git(worktree, "rev-parse", "--git-path", "MERGE_HEAD").strip())
    merge_head = merge_head if merge_head.is_absolute() else worktree / merge_head
    merge_head.write_text(git(worktree, "rev-parse", "HEAD"))

    outcome = result()

    assert "checked out, not run/" in outcome.detail
    assert "merge" not in outcome.detail.split(" -- ")[0]


def test_landed_fails_for_a_rename_out_of_a_protected_directory_naming_the_old_path(project):
    _commit(project, ".claude/agents/a.md", "kept\n", "a rule")
    result, state = _landed_run(project)
    tree = _wt(project, state.run)
    (tree / "docs").mkdir()
    git(tree, "mv", ".claude/agents/a.md", "docs/a.md")
    git(tree, "commit", "-q", "-m", "move it out")
    sha = git(tree, "rev-parse", "HEAD").strip()

    assert f"{sha[:7]} .claude/agents/a.md" in result().detail


def test_landed_fails_for_a_rename_into_a_protected_directory_naming_the_new_path(project):
    _commit(project, "docs/a.md", "kept\n", "a doc")
    result, state = _landed_run(project)
    tree = _wt(project, state.run)
    (tree / ".claude" / "agents").mkdir(parents=True)
    git(tree, "mv", "docs/a.md", ".claude/agents/a.md")
    git(tree, "commit", "-q", "-m", "move it in")
    sha = git(tree, "rev-parse", "HEAD").strip()

    assert f"{sha[:7]} .claude/agents/a.md" in result().detail


def test_landed_fails_for_a_change_under_the_runs_directory_of_the_state_and_ignores_an_ignored_settings_local_file(
    project,
):
    result, state = _landed_run(project)
    tree = _wt(project, state.run)
    _commit(tree, ".gitignore", ".claude/settings.local.json\n", "ignore the local settings")
    (tree / ".claude").mkdir(exist_ok=True)
    (tree / ".claude" / "settings.local.json").write_text("{}\n")
    assert result().status == "pass"  # the ignored file is not part of the check

    _commit(tree, ".ccpr-state/runs/bugfix-0000.md", "x\n", "touch the run state")
    sha = git(tree, "rev-parse", "HEAD").strip()

    assert f"{sha[:7]} .ccpr-state/runs/bugfix-0000.md" in result().detail


def test_landed_fails_for_a_commit_with_an_engine_subject_on_the_run_branch(project):
    result, state = _landed_run(project)
    _commit(_wt(project, state.run), "ccpr.config.yml", "x\n", "chore(ccpr): x")
    sha = git(_wt(project, state.run), "rev-parse", "HEAD").strip()

    outcome = result()

    assert outcome.status == "fail"
    assert f"{sha[:7]} ccpr.config.yml" in outcome.detail


# -- commits of other runs' outputs on the integration branch do not count as moved in code --------------------


@pytest.mark.parametrize(
    "path",
    [
        ".ccpr-docs/reviews/other-run-review.md",
        ".ccpr-docs/bugfix/other-run-triage.md",
        ".ccpr-docs/retros/other-run-retro-0.md",
        ".ccpr-docs/retros/other-run-retro-1.md",
        ".ccpr-docs/retros/bugfix-ab12-retro-0.md",
        ".ccpr-docs/retros/other-run-reflect-0.md",
        ".ccpr-docs/test-env/other-run-test-env.md",
        ".claude/agent-memory/senior-developer/note.md",
    ],
)
def test_landed_ignores_a_commit_on_the_integration_branch_that_changes_only_an_output_of_ccpr(project, path):
    result, _state = _landed_run(project)
    _commit(project, path, "output\n")

    assert result().status == "pass"


@pytest.mark.parametrize(
    "path",
    [
        "docs/handbook/x.md",
        ".ccpr-docs/reviews/notes.md",
        ".ccpr-docs/bugfix/other-run-notes.md",
        ".ccpr-docs/retros/notes-draft.md",
        ".ccpr-docs/retros/x-notes.md",
        ".ccpr-docs/retros/nested/deep-retro-0.md",
        ".ccpr-docs/test-env/notes.md",
        "src/code.py",
    ],
)
def test_landed_still_fails_for_a_commit_that_changes_a_path_outside_the_list_of_outputs(project, path):
    result, _state = _landed_run(project)
    _commit(project, path, "x\n")

    assert result().status == "fail"


def test_landed_fails_for_a_commit_that_changes_an_output_and_a_code_file_together(project):
    result, _state = _landed_run(project)
    (project / ".ccpr-docs" / "reviews").mkdir(parents=True)
    (project / ".ccpr-docs" / "reviews" / "other-run-review.md").write_text("report\n")
    (project / "code.py").write_text("x = 1\n")
    commit_all(project, "report and code")

    assert result().status == "fail"


def test_landed_fails_for_a_code_commit_after_an_output_commit(project):
    result, _state = _landed_run(project)
    _commit(project, ".ccpr-docs/reviews/other-run-review.md", "report\n")
    _commit(project, "code.py", "x = 1\n")

    assert result().status == "fail"


def _command_that_commits_on_main(project, tmp_path, name, text):
    script = tmp_path / "commit_on_main.sh"
    script.write_text(
        f"#!/bin/sh\nset -e\nmkdir -p \"$(dirname '{project / name}')\"\nprintf '{text}' > '{project / name}'\n"
        f"git -C '{project}' add -- '{name}'\ngit -C '{project}' commit -q -m 'other run'\n"
    )
    script.chmod(0o755)
    return str(script)


def test_the_dod_passes_when_another_run_commits_its_review_report_on_main_while_the_suite_runs(project, tmp_path):
    resolution, state = _dod_run(project, dod=[CommandCriterion(type="command", run="tests")])
    script = _command_that_commits_on_main(project, tmp_path, ".ccpr-docs/reviews/other-run-review.md", "report")

    # landed is looked at before the suite, so the commit made by the suite is not seen by it
    report = gate.evaluate(resolution, project, state.run, _config(tests=script)).report

    assert report.verdict == "passed"
    assert git(project, "log", "-1", "--format=%s").strip() == "other run"


def test_a_failing_landed_comes_first_and_the_command_criteria_are_recorded_without_running(project, tmp_path):
    resolution, state = _dod_run(project, dod=[CommandCriterion(type="command", run="tests")])
    _commit(project, "other.txt", "other\n")
    marker = tmp_path / "suite-ran"

    report = gate.evaluate(resolution, project, state.run, _config(tests=f"touch {marker}")).report

    assert [(c.id, c.status) for c in report.criteria] == [("landed", "fail"), ("dod[0]", "fail")]
    assert report.verdict == "failed"
    assert report.criteria[1].detail == (
        "not run: `landed` did not pass, so the suite would run on a tree that is not ready to merge"
        " -- fix what `landed` reports, then run the gate again"
    )
    assert not marker.exists()


def test_the_not_run_detail_does_not_send_a_dirty_worktree_to_ccpr_runs_land(project, tmp_path):
    resolution, state = _dod_run(project, dod=[CommandCriterion(type="command", run="tests")])
    worktree = _wt(project, state.run)
    (worktree / "scratch.txt").write_text("loose\n")

    report = gate.evaluate(resolution, project, state.run, _config(tests="true")).report

    landed, not_run = report.criteria
    assert "has uncommitted changes: scratch.txt -- commit them" in landed.detail
    assert "ccpr runs land" not in not_run.detail
    assert "fix what `landed` reports" in not_run.detail


def test_the_not_run_detail_does_not_send_a_wrong_checkout_to_ccpr_runs_land(project, tmp_path):
    resolution, state = _dod_run(project, dod=[CommandCriterion(type="command", run="tests")])
    git(_wt(project, state.run), "switch", "-q", "--detach")

    report = gate.evaluate(resolution, project, state.run, _config(tests="true")).report

    landed, not_run = report.criteria
    assert "a detached HEAD checked out, not run/" in landed.detail
    assert "ccpr runs land" not in not_run.detail
    assert "fix what `landed` reports" in not_run.detail


def test_a_failing_landed_does_not_stop_a_declared_criterion_that_is_no_command(project):
    resolution, state = _dod_run(project, dod=[LandedCriterion(type="landed")])
    _commit(project, "other.txt", "other\n")

    report = gate.evaluate(resolution, project, state.run, None).report

    assert [(c.id, c.status) for c in report.criteria] == [("landed", "fail"), ("dod[0]", "fail")]
    assert "not run" not in report.criteria[1].detail


def test_landed_is_checked_again_after_the_suite_and_fails_for_a_code_commit_made_while_it_ran(project, tmp_path):
    resolution, state = _dod_run(project, dod=[CommandCriterion(type="command", run="tests")])
    script = _command_that_commits_on_main(project, tmp_path, "code.py", "x = 1")

    report = gate.evaluate(resolution, project, state.run, _config(tests=script)).report

    assert [(c.id, c.status) for c in report.criteria] == [("landed", "fail"), ("dod[0]", "pass")]
