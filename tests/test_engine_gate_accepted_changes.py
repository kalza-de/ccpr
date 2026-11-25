"""A protected path that a passed phase gate accepted (a change within the phase's `may_change`) does
not count as changed for the `unchanged` check of any other run; the record lives in the accepting
run's own file, other runs only read it.
"""

import dataclasses
from pathlib import Path

import pytest

from ccpr.engine import flow, runs
from ccpr.resolver import Resolution, ResolvedPhaseEntry, ResolvedRecipe, Source
from ccpr.schema.criteria import UnchangedCriterion
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.recipe import MilestonePolicy, PhaseEntry, Recipe, WorkItemPolicy

from _engine_test_helpers import commit_all, evaluate_report, init_repo

RULE = ".claude/rules/constitution.md"


def _recipe(recipe_id, *, worktree, may_change=(), exit=(), read_only=False):
    manifest = PhaseManifest(
        id=f"{recipe_id}-phase",
        title="Phase",
        tags=[],
        team=["senior-developer"],
        inputs=[],
        outputs=[],
        steps=[],
        exit=list(exit),
        read_only=read_only,
        may_change=list(may_change),
    )
    source = Source("ccpr", "ccpr", Path("/dev/null"))
    recipe = Recipe(
        id=recipe_id,
        version=1,
        title=recipe_id,
        summary="test recipe",
        work_item=WorkItemPolicy(mode="none"),
        milestone=MilestonePolicy(mode="none"),
        phases=[PhaseEntry(use=manifest.id)],
        worktree=worktree,
    )
    entry = ResolvedPhaseEntry(
        use=manifest.id,
        manifest=manifest,
        steps=[],
        step_groups=[],
        team=["senior-developer"],
        gate_by=None,
        outcomes=None,
        repeat=None,
    )
    return ResolvedRecipe(recipe=recipe, source=source, path=Path("/dev/null"), phases=[entry])


def _resolution(*, worktree, other_may_change=(), other_exit=(), other_read_only=False, retro_outcomes=None):
    retro = _recipe("retro", worktree=worktree, may_change=[".claude/rules/**"])
    if retro_outcomes:
        retro.phases[0] = dataclasses.replace(retro.phases[0], outcomes=retro_outcomes)
        retro.recipe.phases[0] = dataclasses.replace(retro.recipe.phases[0], outcomes=retro_outcomes)
    other = _recipe("other", worktree=worktree, may_change=other_may_change, exit=other_exit, read_only=other_read_only)
    source = Source("ccpr", "ccpr", Path("/dev/null"))
    return Resolution(sources=[source], recipes={"retro": retro, "other": other}, errors=[], warnings=[])


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / ".claude" / "rules").mkdir(parents=True)
    (root / RULE).write_text("one\n")
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture(params=[False, True], ids=["main-checkout", "worktree"])
def worktree(request):
    return request.param


def _criterion(resolution, project, run_id, criterion_id="unchanged"):
    report = evaluate_report(resolution, project, run_id, None)
    return next(c for c in report.criteria if c.id == criterion_id)


def _two_runs(project, worktree, **kwargs):
    resolution = _resolution(worktree=worktree, **kwargs)
    retro = runs.start(resolution, "retro", project)
    other = runs.start(resolution, "other", project)
    return resolution, retro.run, other.run


def _edit_and_commit_rule(project, text="two\n"):
    (project / RULE).write_text(text)
    commit_all(project, "rules: an instinct")


def test_another_runs_unchanged_fails_until_the_accepting_gate_passed(project, worktree):
    resolution, retro, other = _two_runs(project, worktree)
    _edit_and_commit_rule(project)

    before = _criterion(resolution, project, other)

    assert before.status == "fail"
    assert RULE in before.detail


def test_another_runs_unchanged_passes_after_the_accepting_gate_passed(project, worktree):
    resolution, retro, other = _two_runs(project, worktree)
    _edit_and_commit_rule(project)

    flow.gate_passed(resolution, project, retro)

    assert _criterion(resolution, project, other).status == "pass"


def test_the_accepting_run_records_the_content_in_its_own_file_only(project, worktree):
    resolution, retro, other = _two_runs(project, worktree)
    other_file_before = runs.load_run(project, other)
    _edit_and_commit_rule(project)

    flow.gate_passed(resolution, project, retro)

    assert list(runs.load_run(project, retro).accepted_changes) == [RULE]
    assert runs.load_run(project, other) == other_file_before


def test_a_later_edit_differing_from_the_accepted_content_still_fails(project, worktree):
    resolution, retro, other = _two_runs(project, worktree)
    _edit_and_commit_rule(project)
    flow.gate_passed(resolution, project, retro)
    _edit_and_commit_rule(project, "three\n")

    assert _criterion(resolution, project, other).status == "fail"


def test_a_hand_edit_no_gate_accepted_still_fails(project, worktree):
    resolution, retro, other = _two_runs(project, worktree)
    _edit_and_commit_rule(project)
    flow.gate_passed(resolution, project, retro)
    (project / "ccpr.config.yml").write_text("version: 1\n")

    outcome = _criterion(resolution, project, other)

    assert outcome.status == "fail"
    assert "ccpr.config.yml" in outcome.detail
    assert RULE not in outcome.detail


def test_a_run_file_that_does_not_load_accepts_nothing(project, worktree):
    resolution, retro, other = _two_runs(project, worktree)
    _edit_and_commit_rule(project)
    flow.gate_passed(resolution, project, retro)
    retro_file = project / ".ccpr-state" / "runs" / f"{retro}.md"
    retro_file.write_text("---\nnot: [valid\n---\n")

    assert _criterion(resolution, project, other).status == "fail"


def test_the_record_of_a_closed_run_still_counts(project, worktree):
    resolution, retro, other = _two_runs(project, worktree)
    _edit_and_commit_rule(project)
    flow.gate_passed(resolution, project, retro)
    runs.close(project, retro, result="done")

    assert _criterion(resolution, project, other).status == "pass"


def test_a_run_that_closes_on_an_ending_outcome_keeps_its_record(project, worktree):
    resolution, retro, other = _two_runs(project, worktree, retro_outcomes={"stop": "end:done"})
    runs.update(project, retro, "test", outcome="stop")
    _edit_and_commit_rule(project)

    flow.gate_passed(resolution, project, retro)

    closed = runs.load_run(project, retro)
    assert closed.status == "closed"
    assert list(closed.accepted_changes) == [RULE]
    assert _criterion(resolution, project, other).status == "pass"


def test_a_deleted_protected_file_is_accepted_the_same_way(project, worktree):
    resolution, retro, other = _two_runs(project, worktree)
    (project / RULE).unlink()
    commit_all(project, "rules: drop a rule")

    flow.gate_passed(resolution, project, retro)

    assert _criterion(resolution, project, other).status == "pass"


def test_the_runs_own_change_outside_its_may_change_still_fails(project, worktree):
    resolution, retro, other = _two_runs(project, worktree, other_may_change=["ccpr.config.yml"])
    _edit_and_commit_rule(project)
    flow.gate_passed(resolution, project, retro)
    (project / ".ccpr-custom").mkdir()
    (project / ".ccpr-custom" / "new.md").write_text("mine\n")

    outcome = _criterion(resolution, project, other)

    assert outcome.status == "fail"
    assert ".ccpr-custom/new.md" in outcome.detail


def test_a_change_outside_the_accepting_phases_may_change_is_never_recorded(project, worktree):
    resolution, retro, other = _two_runs(project, worktree)
    (project / "ccpr.config.yml").write_text("version: 1\n")
    _edit_and_commit_rule(project)

    flow.gate_passed(resolution, project, retro)

    assert list(runs.load_run(project, retro).accepted_changes) == [RULE]
    assert _criterion(resolution, project, other).status == "fail"


def test_the_accepting_runs_own_record_is_not_read_back_for_its_own_check(project, worktree):
    resolution, retro, other = _two_runs(project, worktree)
    _edit_and_commit_rule(project)
    flow.gate_passed(resolution, project, retro)
    runs.update(project, retro, "test", gate_passed=False)
    (project / "ccpr.config.yml").write_text("version: 1\n")
    # retro may change only the rules, so a config change is its own and fails
    assert _criterion(resolution, project, retro).status == "fail"


def test_an_explicit_unchanged_criterion_uses_the_record_too(project, worktree):
    explicit = [UnchangedCriterion(type="unchanged", paths=[".claude/rules/**"])]
    resolution, retro, other = _two_runs(project, worktree, other_exit=explicit)
    _edit_and_commit_rule(project)
    flow.gate_passed(resolution, project, retro)

    report = evaluate_report(resolution, project, other, None)

    assert [c.status for c in report.criteria if c.type == "unchanged"] == ["pass", "pass"]


def test_read_only_ignores_the_record(project, worktree):
    resolution, retro, other = _two_runs(project, worktree, other_read_only=True)
    _edit_and_commit_rule(project)
    flow.gate_passed(resolution, project, retro)

    outcome = _criterion(resolution, project, other, "read-only")

    assert outcome.status == "fail"
    assert RULE in outcome.detail


def test_a_run_file_with_no_accepted_changes_has_no_such_key(project):
    resolution, retro, other = _two_runs(project, False)

    text = (project / ".ccpr-state" / "runs" / f"{retro}.md").read_text()

    assert "accepted_changes" not in text


def test_an_accepted_change_round_trips_through_the_run_file(project):
    resolution, retro, other = _two_runs(project, False)
    _edit_and_commit_rule(project)
    flow.gate_passed(resolution, project, retro)

    text = (project / ".ccpr-state" / "runs" / f"{retro}.md").read_text()

    assert "accepted_changes" in text
    assert runs.load_run(project, retro).accepted_changes[RULE]


def test_a_run_file_written_before_the_field_loads_with_it_empty(project):
    resolution, retro, other = _two_runs(project, False)

    assert runs.load_run(project, retro).accepted_changes == {}
