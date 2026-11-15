"""Tests for `ccpr.engine.flow`: the next-step computation.

`next_action()` is a pure function -- it takes a `ResolvedRecipe` and a
`RunState` and returns one of a closed set of `Action`s, never touching
disk. The transition functions (`step_done`, `record_outcome`,
`gate_passed`, `decide`) are the only things allowed to change what
`next_action()` will return next time: each rewrites the run file
through `ccpr.engine.runs.update`, which commits exactly the run file at once.
"""

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from ccpr.engine import flow, gate, gitops, readonly, runs, workitems
from ccpr.errors import EngineError
from ccpr.install.layout import STATE_GITIGNORE
from ccpr.resolver import resolve
from ccpr.schema.run import Decision

from _legacy_sprint import start_legacy_sprint
from _engine_test_helpers import (
    FILES_WORK_ITEMS_CONFIG,
    commit_all,
    decide_repeat,
    evaluate_report,
    git,
    init_repo,
    make_resolution,
    make_work_item,
)

FIXTURES = Path(__file__).parent / "fixtures" / "flow"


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


def _log(root):
    return git(root, "log", "--oneline").strip().splitlines()


# ---------------------------------------------------------------------------
# next_action(): purity
# ---------------------------------------------------------------------------


def test_next_action_is_pure_and_deterministic():
    resolution = make_resolution("bugfix", ["fix"], step_groups={"fix": [["implement"]]})
    resolved = resolution.recipe("bugfix")
    run_state = runs.RunState(
        run="bugfix-0000",
        status="open",
        recipe="bugfix",
        recipe_version=1,
        ccpr_ref="deadbeef",
        phase="fix",
        iteration=0,
        gate_attempts=0,
        decisions=[],
    )

    first = flow.next_action(resolved, run_state)
    second = flow.next_action(resolved, run_state)

    assert first == second == flow.RunSteps(phase="fix", steps=["implement"])
    # the input objects themselves are untouched
    assert run_state.steps_done == []
    assert run_state.phase == "fix"


# ---------------------------------------------------------------------------
# next_action(): the RunSteps / RecordOutcome / GateDue progression
# ---------------------------------------------------------------------------


def test_next_action_offers_the_first_undone_group_only():
    resolution = make_resolution(
        "build",
        ["build"],
        step_groups={"build": [["implement"], ["review-a", "review-b"]]},
    )
    resolved = resolution.recipe("build")
    run_state = runs.RunState(
        run="build-0000",
        status="open",
        recipe="build",
        recipe_version=1,
        ccpr_ref="deadbeef",
        phase="build",
        iteration=0,
        gate_attempts=0,
        decisions=[],
    )

    assert flow.next_action(resolved, run_state) == flow.RunSteps(phase="build", steps=["implement"])

    run_state = runs.dataclasses.replace(run_state, steps_done=["implement"])
    action = flow.next_action(resolved, run_state)
    assert isinstance(action, flow.RunSteps)
    assert action.phase == "build"
    assert set(action.steps) == {"review-a", "review-b"}

    # one of the two parallel steps finishing removes only that one
    run_state = runs.dataclasses.replace(run_state, steps_done=["implement", "review-a"])
    assert flow.next_action(resolved, run_state) == flow.RunSteps(phase="build", steps=["review-b"])


def test_next_action_is_gate_due_once_all_steps_of_a_no_outcome_phase_are_done():
    resolution = make_resolution("bugfix", ["fix"], step_groups={"fix": [["implement"]]})
    resolved = resolution.recipe("bugfix")
    run_state = runs.RunState(
        run="bugfix-0000",
        status="open",
        recipe="bugfix",
        recipe_version=1,
        ccpr_ref="deadbeef",
        phase="fix",
        iteration=0,
        gate_attempts=0,
        decisions=[],
        steps_done=["implement"],
    )

    assert flow.next_action(resolved, run_state) == flow.GateDue(phase="fix")


def test_next_action_requires_an_outcome_before_gate_due_when_the_phase_declares_one():
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue", "not_reproducible": "end:rejected"}},
    )
    resolved = resolution.recipe("bugfix")
    run_state = runs.RunState(
        run="bugfix-0000",
        status="open",
        recipe="bugfix",
        recipe_version=1,
        ccpr_ref="deadbeef",
        phase="triage",
        iteration=0,
        gate_attempts=0,
        decisions=[],
        steps_done=["investigate"],
    )

    action = flow.next_action(resolved, run_state)
    assert action == flow.RecordOutcome(phase="triage", options=["bug", "not_reproducible"])

    run_state = runs.dataclasses.replace(run_state, outcome="bug")
    assert flow.next_action(resolved, run_state) == flow.GateDue(phase="triage")


def test_next_action_is_dod_due_once_the_last_phase_gate_has_passed():
    resolution = make_resolution("tutor", ["explain"])
    resolved = resolution.recipe("tutor")
    run_state = runs.RunState(
        run="tutor-0000",
        status="open",
        recipe="tutor",
        recipe_version=1,
        ccpr_ref="deadbeef",
        phase="explain",
        iteration=0,
        gate_attempts=0,
        decisions=[],
        gate_passed=True,
    )

    assert flow.next_action(resolved, run_state) == flow.DodDue(recipe="tutor")


def test_next_action_is_decision_pending_when_a_repeat_decision_is_open():
    resolution = make_resolution("software-project", ["sprint"], repeats={"sprint": "per-sprint"})
    resolved = resolution.recipe("software-project")
    decision = Decision(
        id="decision-1",
        question="another iteration?",
        options=["next-iteration", "phase-complete"],
        state="open",
        kind="repeat",
    )
    run_state = runs.RunState(
        run="software-project-0000",
        status="open",
        recipe="software-project",
        recipe_version=1,
        ccpr_ref="deadbeef",
        phase="sprint",
        iteration=0,
        gate_attempts=0,
        decisions=[decision],
        gate_passed=True,
    )

    assert flow.next_action(resolved, run_state) == flow.DecisionPending(decision=decision)


def test_next_action_raises_for_a_phase_not_in_the_recipe():
    resolution = make_resolution("bugfix", ["fix"])
    resolved = resolution.recipe("bugfix")
    run_state = runs.RunState(
        run="bugfix-0000",
        status="open",
        recipe="bugfix",
        recipe_version=1,
        ccpr_ref="deadbeef",
        phase="no-such-phase",
        iteration=0,
        gate_attempts=0,
        decisions=[],
    )

    with pytest.raises(flow.IllegalStateError):
        flow.next_action(resolved, run_state)


# ---------------------------------------------------------------------------
# step_done()
# ---------------------------------------------------------------------------


def test_step_done_marks_a_step_and_commits_it(project, ccpr_root):
    resolution = make_resolution("bugfix", ["fix"], step_groups={"fix": [["implement"]]})
    state = runs.start(resolution, "bugfix", project)
    log_before = _log(project)

    updated = flow.step_done(resolution, project, state.run, "implement")

    assert updated.steps_done == ["implement"]
    assert len(_log(project)) == len(log_before) + 1
    assert git(project, "log", "-1", "--format=%s").strip() == f"chore(ccpr): {state.run} step-done"


def test_step_done_rejects_a_step_not_in_the_current_phase(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage", "fix"],
        step_groups={"triage": [["investigate"]], "fix": [["implement"]]},
    )
    state = runs.start(resolution, "bugfix", project)

    with pytest.raises(flow.IllegalTransitionError):
        flow.step_done(resolution, project, state.run, "implement")


def test_step_done_rejects_marking_the_same_step_done_twice(project, ccpr_root):
    resolution = make_resolution("bugfix", ["fix"], step_groups={"fix": [["implement"]]})
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "implement")

    with pytest.raises(flow.IllegalTransitionError):
        flow.step_done(resolution, project, state.run, "implement")


def test_step_done_rejects_a_step_after_the_gate_has_passed(project, ccpr_root):
    resolution = make_resolution("tutor", ["explain"], step_groups={"explain": [["explain-step"]]})
    state = runs.start(resolution, "tutor", project)
    flow.step_done(resolution, project, state.run, "explain-step")
    flow.gate_passed(resolution, project, state.run)

    with pytest.raises(flow.IllegalTransitionError):
        flow.step_done(resolution, project, state.run, "explain-step")


# ---------------------------------------------------------------------------
# record_outcome()
# ---------------------------------------------------------------------------


def test_record_outcome_requires_all_steps_done(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue"}},
    )
    state = runs.start(resolution, "bugfix", project)

    with pytest.raises(flow.IllegalTransitionError):
        flow.record_outcome(resolution, project, state.run, "bug")


def test_record_outcome_rejects_an_undeclared_outcome(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue"}},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "investigate")

    with pytest.raises(flow.IllegalTransitionError):
        flow.record_outcome(resolution, project, state.run, "not-a-declared-outcome")


def test_record_outcome_rejects_a_phase_with_no_declared_outcomes(project, ccpr_root):
    resolution = make_resolution("bugfix", ["fix"], step_groups={"fix": [["implement"]]})
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "implement")

    with pytest.raises(flow.IllegalTransitionError):
        flow.record_outcome(resolution, project, state.run, "anything")


def test_record_outcome_commits_the_outcome(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue"}},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "investigate")
    log_before = _log(project)

    updated = flow.record_outcome(resolution, project, state.run, "bug")

    assert updated.outcome == "bug"
    assert len(_log(project)) == len(log_before) + 1
    assert git(project, "log", "-1", "--format=%s").strip() == f"chore(ccpr): {state.run} outcome"


def test_record_outcome_allows_overwriting_before_the_gate_passes(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue", "not_reproducible": "end:rejected"}},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "investigate")
    flow.record_outcome(resolution, project, state.run, "bug")

    updated = flow.record_outcome(resolution, project, state.run, "not_reproducible")

    assert updated.outcome == "not_reproducible"


# ---------------------------------------------------------------------------
# gate_passed()
# ---------------------------------------------------------------------------


def test_gate_passed_rejects_open_steps(project, ccpr_root):
    resolution = make_resolution("bugfix", ["fix"], step_groups={"fix": [["implement"]]})
    state = runs.start(resolution, "bugfix", project)

    with pytest.raises(flow.IllegalTransitionError):
        flow.gate_passed(resolution, project, state.run)


def test_gate_passed_rejects_a_missing_outcome(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue"}},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "investigate")

    with pytest.raises(flow.IllegalTransitionError):
        flow.gate_passed(resolution, project, state.run)


def test_gate_passed_rejects_a_second_call_for_the_same_phase(project, ccpr_root):
    resolution = make_resolution("tutor", ["explain"], step_groups={"explain": [["explain-step"]]})
    state = runs.start(resolution, "tutor", project)
    flow.step_done(resolution, project, state.run, "explain-step")
    flow.gate_passed(resolution, project, state.run)

    with pytest.raises(flow.IllegalTransitionError):
        flow.gate_passed(resolution, project, state.run)


def test_gate_passed_advances_to_the_next_phase_and_commits_once(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["fix", "review"],
        step_groups={"fix": [["implement"]], "review": [["code-review"]]},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "implement")
    log_before = _log(project)

    updated = flow.gate_passed(resolution, project, state.run)

    assert updated.phase == "review"
    assert updated.iteration == 0
    assert updated.steps_done == []
    assert updated.outcome is None
    assert updated.gate_passed is False
    log_after = _log(project)
    assert len(log_after) == len(log_before) + 1
    assert f"{state.run} gate-pass" in log_after[0]


def test_gate_passed_advancing_to_the_next_phase_records_a_fresh_iteration_base(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["fix", "review"],
        step_groups={"fix": [["implement"]], "review": [["code-review"]]},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "implement")

    (project / "CHANGE.md").write_text("more work happened during the fix phase\n")
    commit_all(project, "fix phase work")
    new_head = gitops.rev_parse_head(project)
    assert new_head != state.iteration_base

    updated = flow.gate_passed(resolution, project, state.run)

    assert updated.iteration_base == new_head


def test_gate_passed_advancing_to_the_next_phase_records_a_fresh_iteration_content_base(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["fix", "review"],
        step_groups={"fix": [["implement"]], "review": [["code-review"]]},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "implement")
    (project / "CHANGE.md").write_text("uncommitted work from the fix phase\n")
    tree_now = readonly.compute_baseline(project).tree
    assert tree_now != state.iteration_content_base

    updated = flow.gate_passed(resolution, project, state.run)

    assert updated.iteration_content_base == tree_now
    assert updated.run_content_base == state.run_content_base


def test_the_new_phases_content_base_survives_a_pruning_gc(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["fix", "review"],
        step_groups={"fix": [["implement"]], "review": [["code-review"]]},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "implement")
    (project / "CHANGE.md").write_text("uncommitted work from the fix phase\n")
    updated = flow.gate_passed(resolution, project, state.run)

    git(project, "gc", "--prune=now", "-q")

    assert git(project, "cat-file", "-t", updated.iteration_content_base).strip() == "tree"


def test_gate_passed_advancing_to_the_next_phase_clears_the_sprint(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["fix", "review"],
        step_groups={"fix": [["implement"]], "review": [["code-review"]]},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "implement")
    runs.update(project, state.run, "test", sprint="Sprint 1")

    updated = flow.gate_passed(resolution, project, state.run)

    assert updated.sprint is None


def test_gate_passed_advancing_to_the_next_phase_clears_the_sprint_base(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["fix", "review"],
        step_groups={"fix": [["implement"]], "review": [["code-review"]]},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "implement")
    runs.update(project, state.run, "test", sprint="Sprint 1", sprint_base="main")

    updated = flow.gate_passed(resolution, project, state.run)

    assert updated.sprint_base is None


def test_decide_next_iteration_clears_the_sprint_and_its_base(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)

    updated = decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert (updated.sprint, updated.sprint_base) == (None, None)


def test_decide_phase_complete_on_the_final_phase_clears_the_sprint_and_its_base(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)

    updated = decide_repeat(resolution, project, run_id, decision_id, "phase-complete")

    assert (updated.sprint, updated.sprint_base) == (None, None)


def test_gate_passed_advancing_to_the_next_phase_leaves_run_base_unchanged(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["fix", "review"],
        step_groups={"fix": [["implement"]], "review": [["code-review"]]},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "implement")

    (project / "CHANGE.md").write_text("more work happened during the fix phase\n")
    commit_all(project, "fix phase work")

    updated = flow.gate_passed(resolution, project, state.run)

    # run_base is set once at runs.start() and never touched again --
    # unlike iteration_base, which the same transition just refreshed.
    assert updated.run_base == state.run_base


def test_gate_passed_on_the_last_phase_marks_it_terminal_for_dod(project, ccpr_root):
    resolution = make_resolution("tutor", ["explain"], step_groups={"explain": [["explain-step"]]})
    state = runs.start(resolution, "tutor", project)
    flow.step_done(resolution, project, state.run, "explain-step")

    updated = flow.gate_passed(resolution, project, state.run)

    assert updated.phase == "explain"
    assert updated.gate_passed is True
    assert flow.next_action(resolution.recipe("tutor"), updated) == flow.DodDue(recipe="tutor")


def test_gate_passed_with_an_end_outcome_closes_the_run(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage", "fix"],
        step_groups={"triage": [["investigate"]], "fix": [["implement"]]},
        outcomes={"triage": {"bug": "continue", "not_reproducible": "end:rejected"}},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "investigate")
    flow.record_outcome(resolution, project, state.run, "not_reproducible")

    result = flow.gate_passed(resolution, project, state.run)

    # An ending outcome doesn't just mark the phase gate passed -- the
    # phase's exit criteria have already been judged by the time
    # gate_passed() is ever called (see ccpr.engine.gate.record()'s
    # _advance()), so acting on the outcome right here doesn't skip
    # anything the phase itself required. gate_passed() returns the
    # RunFinished it would otherwise have only reported, since the run
    # backing the RunState it might have returned no longer exists.
    assert result == flow.RunFinished(result="rejected", handoff=None)
    assert runs.load_run(project, state.run).status == "closed"


def test_gate_passed_with_an_end_outcome_closes_the_run_in_one_commit_that_records_phase_and_outcome(
    project, ccpr_root
):
    resolution = make_resolution(
        "bugfix",
        ["triage", "fix"],
        step_groups={"triage": [["investigate"]], "fix": [["implement"]]},
        outcomes={"triage": {"bug": "continue", "not_reproducible": "end:rejected"}},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "investigate")
    flow.record_outcome(resolution, project, state.run, "not_reproducible")
    log_before = _log(project)

    flow.gate_passed(resolution, project, state.run)

    log_after = _log(project)
    assert len(log_after) == len(log_before) + 1
    assert f"{state.run} close" in log_after[0]
    close_message = git(project, "log", "-1", "--format=%B")
    assert state.run in close_message
    assert "bugfix" in close_message
    assert "rejected" in close_message
    assert "phase: triage" in close_message
    assert "outcome: not_reproducible -> end:rejected" in close_message


def test_a_failing_close_leaves_the_run_open_and_the_gate_re_runnable(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue", "not_reproducible": "end:rejected"}},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "investigate")
    flow.record_outcome(resolution, project, state.run, "not_reproducible")
    log_before = _log(project)
    hook = project / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    with pytest.raises(gitops.GitError):
        flow.gate_passed(resolution, project, state.run)

    # Nothing was committed or staged, and the run file still describes the open phase.
    assert _log(project) == log_before
    assert git(project, "diff", "--cached", "--name-only") == ""
    reloaded = runs.load_run(project, state.run)
    assert (reloaded.status, reloaded.phase, reloaded.gate_passed) == ("open", "triage", False)
    assert isinstance(flow.next_action(resolution.recipe("bugfix"), reloaded), flow.GateDue)

    hook.unlink()
    assert flow.gate_passed(resolution, project, state.run) == flow.RunFinished(result="rejected", handoff=None)
    assert runs.load_run(project, state.run).status == "closed"


def test_gate_passed_with_a_handoff_outcome_closes_the_run_and_records_the_target(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue", "escalate": "handoff:incident-response"}},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "investigate")
    flow.record_outcome(resolution, project, state.run, "escalate")

    result = flow.gate_passed(resolution, project, state.run)

    assert result == flow.RunFinished(result="handoff", handoff="incident-response")
    assert runs.load_run(project, state.run).status == "closed"
    close_message = git(project, "log", "-1", "--format=%B")
    assert "handoff" in close_message
    assert "incident-response" in close_message


# -- work-item mirroring on an ending outcome (IC-17) -----------------------


def test_gate_passed_with_an_end_outcome_named_done_still_mirrors_to_open_not_done(project, ccpr_root):
    """Regression: `runs.close()`'s mirror decision must come from an
    explicit request the caller makes, never be inferred from the
    literal `result` text. A recipe outcome target `end:done`
    produces `result="done"` -- textually identical to a passed DoD's
    own `result="done"` -- even though this is an *end* outcome, which
    mirrors to "open" (the same rule as abort), not "done". Before this
    fix, `gate_passed()` had no `work_items_config` parameter at all
    (it could never reach `runs.close()`'s mirror, regardless of a
    perfectly valid config existing elsewhere) and the literal-string
    match would have picked the wrong mirror target besides.
    """
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue", "already_fixed": "end:done"}},
        work_item_mode="optional",
    )
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    flow.step_done(resolution, project, state.run, "investigate")
    flow.record_outcome(resolution, project, state.run, "already_fixed")

    result = flow.gate_passed(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert result == flow.RunFinished(result="done", handoff=None)
    provider = workitems.FilesWorkItemProvider(project)
    assert provider.get_item(item_id).fields.state == "open"


def test_gate_passed_with_an_end_outcome_mirrors_the_work_item_to_open(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue", "not_reproducible": "end:rejected"}},
        work_item_mode="optional",
    )
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    flow.step_done(resolution, project, state.run, "investigate")
    flow.record_outcome(resolution, project, state.run, "not_reproducible")

    flow.gate_passed(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG)

    provider = workitems.FilesWorkItemProvider(project)
    assert provider.get_item(item_id).fields.state == "open"


def test_gate_passed_with_a_handoff_outcome_does_not_mirror_the_work_item(project, ccpr_root):
    """The follow-up run a handoff recommends continues working the
    same item -- mirroring it back to "open" here would be wrong (see
    ccpr.engine.runs.close()'s docstring).
    """
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue", "escalate": "handoff:incident-response"}},
        work_item_mode="optional",
    )
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    flow.step_done(resolution, project, state.run, "investigate")
    flow.record_outcome(resolution, project, state.run, "escalate")

    flow.gate_passed(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG)

    provider = workitems.FilesWorkItemProvider(project)
    assert provider.get_item(item_id).fields.state == "in-progress"


def _corrupt_workitems_store(project_root):
    """Break `health_check()` for the `files` provider by dropping an
    unparseable item file into the store -- `FilesWorkItemProvider.
    _load_universe()` validates the *whole* store on every read (see
    its module docstring), so this makes every subsequent provider
    call (including `health_check()`) fail, regardless of which item
    it's actually about.
    """
    workitems_dir = project_root / ".ccpr-state" / "workitems"
    workitems_dir.mkdir(parents=True, exist_ok=True)
    (workitems_dir / "wi-badbad.md").write_text("---\nid: wi-badbad\ntitle: broken\n---\n", encoding="utf-8")


def test_gate_passed_with_an_end_outcome_leaves_the_run_untouched_when_the_mirror_preflight_fails(project, ccpr_root):
    """`runs.close()` resolves and health-checks the mirror provider before it
    touches the run file, so a provider failure leaves the run exactly as it
    was -- still open, gate not passed, no commit -- ready for an ordinary
    retry once the tracker is fixed.
    """
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue", "not_reproducible": "end:rejected"}},
        work_item_mode="optional",
    )
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    flow.step_done(resolution, project, state.run, "investigate")
    flow.record_outcome(resolution, project, state.run, "not_reproducible")
    log_before = _log(project)

    _corrupt_workitems_store(project)
    with pytest.raises(runs.WorkItemUnavailableError):
        flow.gate_passed(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG)

    # No boundary commit happened, and the run is untouched -- not
    # gate_passed, still open, still there to retry.
    assert _log(project) == log_before
    reloaded = runs.load_run(project, state.run)
    assert reloaded.gate_passed is False
    assert reloaded.status == "open"

    # Repair the store and retry: the run finishes closing normally.
    (project / ".ccpr-state" / "workitems" / "wi-badbad.md").unlink()
    result = flow.gate_passed(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert result == flow.RunFinished(result="rejected", handoff=None)
    assert runs.load_run(project, state.run).status == "closed"
    provider = workitems.FilesWorkItemProvider(project)
    assert provider.get_item(item_id).fields.state == "open"


def test_gate_passed_with_an_end_outcome_removes_the_run_from_the_open_list(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage"],
        step_groups={"triage": [["investigate"]]},
        outcomes={"triage": {"bug": "continue", "not_reproducible": "end:rejected"}},
    )
    state = runs.start(resolution, "bugfix", project)
    flow.step_done(resolution, project, state.run, "investigate")
    flow.record_outcome(resolution, project, state.run, "not_reproducible")

    flow.gate_passed(resolution, project, state.run)

    open_ids = [r.run for r in runs.list_open(project).runs]
    assert state.run not in open_ids


def test_gate_passed_on_a_repeating_phase_opens_a_decision_and_commits_once(project, ccpr_root):
    resolution = make_resolution(
        "software-project", ["sprint"], step_groups={"sprint": [["iterate"]]}, repeats={"sprint": "per-sprint"}
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    log_before = _log(project)

    updated = flow.gate_passed(resolution, project, state.run)

    assert updated.gate_passed is True
    assert updated.phase == "sprint"
    assert updated.iteration == 0
    assert len(updated.decisions) == 1
    decision = updated.decisions[0]
    assert decision.state == "open"
    assert set(decision.options) == {"next-iteration", "phase-complete"}
    log_after = _log(project)
    assert len(log_after) == len(log_before) + 1


def test_gate_passed_prefers_an_ending_outcome_over_opening_a_repeat_decision(project, ccpr_root):
    """A phase can declare both `repeat: per-sprint` and outcomes (e.g.
    a sprint phase that can also be aborted). The outcome is checked
    first in `gate_passed()`, so a non-`continue` outcome ends the run
    outright instead of opening a next-iteration/phase-complete decision
    nobody will ever see.
    """
    resolution = make_resolution(
        "software-project",
        ["sprint"],
        step_groups={"sprint": [["iterate"]]},
        repeats={"sprint": "per-sprint"},
        outcomes={"sprint": {"on-track": "continue", "abort": "end:aborted"}},
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.record_outcome(resolution, project, state.run, "abort")

    result = flow.gate_passed(resolution, project, state.run)

    # No decision was ever opened -- the run closed outright instead
    # (nothing is left to check that would show it, since the run file
    # itself is gone once gate_passed() closes it).
    assert result == flow.RunFinished(result="aborted", handoff=None)
    assert runs.load_run(project, state.run).status == "closed"


# ---------------------------------------------------------------------------
# decide()
# ---------------------------------------------------------------------------


def test_decide_next_iteration_restarts_steps_and_bumps_the_counter(project, ccpr_root):
    resolution = make_resolution(
        "software-project", ["sprint"], step_groups={"sprint": [["iterate"]]}, repeats={"sprint": "per-sprint"}
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id
    log_before = _log(project)

    updated = decide_repeat(resolution, project, state.run, decision_id, "next-iteration")

    assert updated.iteration == 1
    assert updated.steps_done == []
    assert updated.gate_passed is False
    assert updated.phase == "sprint"
    decided = next(d for d in updated.decisions if d.id == decision_id)
    assert decided.state == "decided"
    assert decided.choice == "next-iteration"
    log_after = _log(project)
    assert len(log_after) == len(log_before) + 1


def test_decide_phase_complete_advances_to_the_next_phase(project, ccpr_root):
    resolution = make_resolution(
        "software-project",
        ["sprint", "p-final"],
        step_groups={"sprint": [["iterate"]], "p-final": [["wrap-up"]]},
        repeats={"sprint": "per-sprint"},
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id

    updated = decide_repeat(resolution, project, state.run, decision_id, "phase-complete")

    assert updated.phase == "p-final"
    assert updated.iteration == 0
    assert updated.steps_done == []


def test_decide_next_iteration_records_a_fresh_iteration_base(project, ccpr_root):
    resolution = make_resolution(
        "software-project", ["sprint"], step_groups={"sprint": [["iterate"]]}, repeats={"sprint": "per-sprint"}
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id

    (project / "SPRINT-1.md").write_text("sprint 1 work\n")
    commit_all(project, "sprint 1 work")
    new_head = gitops.rev_parse_head(project)
    assert new_head != state.iteration_base

    updated = decide_repeat(resolution, project, state.run, decision_id, "next-iteration")

    assert updated.iteration_base == new_head


def test_decide_next_iteration_records_a_fresh_iteration_content_base(project, ccpr_root):
    resolution = make_resolution(
        "software-project", ["sprint"], step_groups={"sprint": [["iterate"]]}, repeats={"sprint": "per-sprint"}
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id
    (project / "SPRINT-1.md").write_text("uncommitted sprint 1 work\n")
    tree_now = readonly.compute_baseline(project).tree

    updated = decide_repeat(resolution, project, state.run, decision_id, "next-iteration")

    assert updated.iteration_content_base == tree_now
    assert updated.run_content_base == state.run_content_base


def test_decide_next_iteration_leaves_run_base_unchanged(project, ccpr_root):
    resolution = make_resolution(
        "software-project", ["sprint"], step_groups={"sprint": [["iterate"]]}, repeats={"sprint": "per-sprint"}
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id

    (project / "SPRINT-1.md").write_text("sprint 1 work\n")
    commit_all(project, "sprint 1 work")

    updated = decide_repeat(resolution, project, state.run, decision_id, "next-iteration")

    assert updated.run_base == state.run_base


def test_decide_phase_complete_records_a_fresh_iteration_base(project, ccpr_root):
    resolution = make_resolution(
        "software-project",
        ["sprint", "p-final"],
        step_groups={"sprint": [["iterate"]], "p-final": [["wrap-up"]]},
        repeats={"sprint": "per-sprint"},
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id

    (project / "SPRINT-1.md").write_text("sprint 1 work\n")
    commit_all(project, "sprint 1 work")
    new_head = gitops.rev_parse_head(project)

    updated = decide_repeat(resolution, project, state.run, decision_id, "phase-complete")

    assert updated.iteration_base == new_head


def test_decide_rejects_an_unknown_decision(project, ccpr_root):
    resolution = make_resolution(
        "software-project", ["sprint"], step_groups={"sprint": [["iterate"]]}, repeats={"sprint": "per-sprint"}
    )
    state = runs.start(resolution, "software-project", project)

    with pytest.raises(gate.GateError):
        decide_repeat(resolution, project, state.run, "no-such-decision", "next-iteration")


def test_decide_rejects_an_unknown_option(project, ccpr_root):
    resolution = make_resolution(
        "software-project", ["sprint"], step_groups={"sprint": [["iterate"]]}, repeats={"sprint": "per-sprint"}
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id

    with pytest.raises(gate.GateError):
        decide_repeat(resolution, project, state.run, decision_id, "not-an-option")


def test_decide_rejects_deciding_an_already_decided_decision(project, ccpr_root):
    resolution = make_resolution(
        "software-project", ["sprint"], step_groups={"sprint": [["iterate"]]}, repeats={"sprint": "per-sprint"}
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id
    decide_repeat(resolution, project, state.run, decision_id, "next-iteration")

    with pytest.raises(gate.GateError):
        decide_repeat(resolution, project, state.run, decision_id, "phase-complete")


# ---------------------------------------------------------------------------
# Full walks through fixture recipes shaped like the real v1 recipes
# ---------------------------------------------------------------------------


def test_tutor_walk_to_dod_due(project):
    resolution = resolve(FIXTURES, project_root=project)
    assert resolution.errors == []
    resolved = resolution.recipe("tutor")

    state = runs.start(resolution, "tutor", project)
    assert flow.next_action(resolved, state) == flow.RunSteps(phase="explain", steps=["explain-step"])

    state = flow.step_done(resolution, project, state.run, "explain-step")
    assert flow.next_action(resolved, state) == flow.GateDue(phase="explain")

    state = flow.gate_passed(resolution, project, state.run)
    assert flow.next_action(resolved, state) == flow.DodDue(recipe="tutor")


def test_bugfix_walk_happy_path_through_every_phase(project):
    resolution = resolve(FIXTURES, project_root=project)
    assert resolution.errors == []
    resolved = resolution.recipe("bugfix")

    state = runs.start(resolution, "bugfix", project)

    state = flow.step_done(resolution, project, state.run, "investigate")
    assert flow.next_action(resolved, state) == flow.RecordOutcome(
        phase="triage", options=["bug", "change_request", "not_reproducible", "needs_feature"]
    )
    state = flow.record_outcome(resolution, project, state.run, "bug")
    state = flow.gate_passed(resolution, project, state.run)
    assert state.phase == "fix"

    state = flow.step_done(resolution, project, state.run, "implement")
    state = flow.gate_passed(resolution, project, state.run)
    assert state.phase == "review"

    state = flow.step_done(resolution, project, state.run, "code-review")
    state = flow.gate_passed(resolution, project, state.run)
    assert state.phase == "retro"

    state = flow.step_done(resolution, project, state.run, "write-retro")
    state = flow.gate_passed(resolution, project, state.run)
    assert flow.next_action(resolved, state) == flow.DodDue(recipe="bugfix")


def test_bugfix_walk_change_request_outcome_ends_the_run(project):
    resolution = resolve(FIXTURES, project_root=project)

    state = runs.start(resolution, "bugfix", project)
    state = flow.step_done(resolution, project, state.run, "investigate")
    state = flow.record_outcome(resolution, project, state.run, "change_request")
    result = flow.gate_passed(resolution, project, state.run)

    assert result == flow.RunFinished(result="change-request", handoff=None)
    assert runs.load_run(project, state.run).status == "closed"


def test_bugfix_walk_not_reproducible_outcome_ends_the_run(project):
    resolution = resolve(FIXTURES, project_root=project)

    state = runs.start(resolution, "bugfix", project)
    state = flow.step_done(resolution, project, state.run, "investigate")
    state = flow.record_outcome(resolution, project, state.run, "not_reproducible")
    result = flow.gate_passed(resolution, project, state.run)

    assert result == flow.RunFinished(result="rejected", handoff=None)


def test_bugfix_walk_needs_feature_outcome_recommends_a_handoff(project):
    resolution = resolve(FIXTURES, project_root=project)
    assert resolution.recipe("feature-request") is not None  # handoff target exists

    state = runs.start(resolution, "bugfix", project)
    state = flow.step_done(resolution, project, state.run, "investigate")
    state = flow.record_outcome(resolution, project, state.run, "needs_feature")
    result = flow.gate_passed(resolution, project, state.run)

    assert result == flow.RunFinished(result="handoff", handoff="feature-request")


def test_software_project_walk_two_sprints_then_phase_complete(project):
    resolution = resolve(FIXTURES, project_root=project)
    assert resolution.errors == []
    resolved = resolution.recipe("software-project")

    state = runs.start(resolution, "software-project", project)
    assert state.phase == "p0"

    state = flow.step_done(resolution, project, state.run, "kickoff")
    state = flow.gate_passed(resolution, project, state.run)
    assert state.phase == "p1"

    assert flow.next_action(resolved, state) == flow.RunSteps(phase="p1", steps=["spec"])
    state = flow.step_done(resolution, project, state.run, "spec")
    action = flow.next_action(resolved, state)
    assert isinstance(action, flow.RunSteps)
    assert set(action.steps) == {"build-a", "build-b"}
    state = flow.step_done(resolution, project, state.run, "build-a")
    state = flow.step_done(resolution, project, state.run, "build-b")
    state = flow.gate_passed(resolution, project, state.run)
    assert state.phase == "sprint"
    assert state.iteration == 0

    # sprint 1
    state = flow.step_done(resolution, project, state.run, "iterate")
    state = flow.gate_passed(resolution, project, state.run)
    decision_id = state.decisions[-1].id
    state = decide_repeat(resolution, project, state.run, decision_id, "next-iteration")
    assert state.iteration == 1
    assert state.phase == "sprint"

    # sprint 2, then declare the phase complete
    state = flow.step_done(resolution, project, state.run, "iterate")
    state = flow.gate_passed(resolution, project, state.run)
    decision_id = state.decisions[-1].id
    state = decide_repeat(resolution, project, state.run, decision_id, "phase-complete")
    assert state.phase == "p-final"
    assert state.iteration == 0

    state = flow.step_done(resolution, project, state.run, "wrap-up")
    state = flow.gate_passed(resolution, project, state.run)
    assert flow.next_action(resolved, state) == flow.DodDue(recipe="software-project")


def test_software_project_mid_flow_entry_into_the_repeating_phase_continues_the_counter(project):
    resolution = resolve(FIXTURES, project_root=project)

    state = runs.start(
        resolution,
        "software-project",
        project,
        start_phase="sprint",
        start_iteration=7,
        reason="ccpr started tracking this project mid-sprint",
    )

    assert state.phase == "sprint"
    assert state.iteration == 7
    assert state.entry.declared_done == ["p0", "p1"]


def test_software_project_mid_flow_entry_inside_a_non_repeating_phase_is_rejected(project):
    resolution = resolve(FIXTURES, project_root=project)

    with pytest.raises(runs.MidFlowEntryError):
        runs.start(
            resolution,
            "software-project",
            project,
            start_phase="p1",
            start_iteration=1,
            reason="not a valid boundary",
        )


def test_software_project_mid_flow_entry_without_a_reason_is_rejected(project):
    resolution = resolve(FIXTURES, project_root=project)

    with pytest.raises(runs.MidFlowEntryError):
        runs.start(resolution, "software-project", project, start_phase="p-final")


# ---------------------------------------------------------------------------
# the sprint of an iteration
# ---------------------------------------------------------------------------


def _ignore_state_locks(project):
    """What `ccpr init` does: the work item store's lock file is never part of a checkout."""
    state = project / ".ccpr-state"
    state.mkdir(exist_ok=True)
    (state / ".gitignore").write_text(STATE_GITIGNORE)
    commit_all(project, "ignore state locks")


def _sprint_run_with_a_started_sprint(project, ccpr_root, phase_ids=("sprint",)):
    _ignore_state_locks(project)
    resolution = make_resolution(
        "software-project",
        list(phase_ids),
        step_groups={"sprint": [["iterate"]]},
        repeats={"sprint": "per-sprint"},
    )
    state = runs.start(resolution, "software-project", project)
    start_legacy_sprint(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP")
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id
    return resolution, state.run, decision_id


def test_a_passed_gate_keeps_the_sprint_until_the_human_decides(project, ccpr_root):
    _resolution, run_id, _decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)

    assert runs.load_run(project, run_id).sprint == "APP Sprint 1"


def test_next_iteration_clears_the_sprint_so_the_next_iteration_gets_a_new_one(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)

    updated = decide_repeat(resolution, project, run_id, decision_id, "next-iteration")
    second = runs.start_sprint(
        resolution, project, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP"
    )

    assert updated.sprint is None
    assert second.sprint == "APP Sprint 2"


def _commit_on(project, branch, name):
    git(project, "checkout", "-q", branch)
    (project / name).write_text(f"{name}\n")
    commit_all(project, f"add {name}")


def _parents(project, ref):
    return git(project, "rev-list", "--parents", "-n", "1", ref, "--").split()[1:]


@pytest.mark.parametrize("option", ["next-iteration", "phase-complete"])
def test_deciding_a_sprint_merges_the_sprint_branch_into_the_base_with_a_merge_commit(project, ccpr_root, option):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root, ("sprint", "p-final"))
    sprint_branch = "sprint/APP-Sprint-1"
    _commit_on(project, sprint_branch, "built-in-the-sprint.md")
    git(project, "commit", "-q", "--allow-empty", "-m", "more work")

    updated = decide_repeat(resolution, project, run_id, decision_id, option)

    assert gitops.current_branch(project) == base
    tip = git(project, "rev-parse", base).strip()
    assert len(_parents(project, base)) == 2
    assert git(project, "rev-parse", f"{base}^2").strip() == git(project, "rev-parse", sprint_branch).strip()
    assert (project / "built-in-the-sprint.md").is_file()
    assert gitops.branch_exists(project, sprint_branch)
    assert runs.load_run(project, run_id).decisions[0].choice == option
    assert updated.sprint is None and updated.sprint_base is None
    message = git(project, "log", "-1", "--format=%B", tip, "--")
    assert run_id in message.splitlines()[0] and "sprint: APP Sprint 1" in message


@pytest.mark.parametrize("option", ["next-iteration", "phase-complete"])
def test_a_tag_on_an_older_commit_named_like_the_sprint_branch_does_not_stand_in_for_it_in_the_merge(
    project, ccpr_root, option
):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root, ("sprint", "p-final"))
    sprint_branch = "sprint/APP-Sprint-1"
    git(project, "tag", sprint_branch, base)

    decide_repeat(resolution, project, run_id, decision_id, option)

    assert gitops.is_ancestor(project, f"refs/heads/{sprint_branch}", f"refs/heads/{base}")
    subject = git(project, "log", "-1", "--format=%s", f"refs/heads/{base}", "--").strip()
    assert subject == f"chore(ccpr): {run_id} merge {sprint_branch}"


def test_deciding_a_sprint_records_the_decision_as_its_own_commit_on_the_sprint_branch(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)

    decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert (
        git(project, "log", "-1", "--format=%s", "sprint/APP-Sprint-1", "--").strip()
        == f"chore(ccpr): {run_id} decision"
    )


def _refusal_leaves_everything_as_it_was(project, run_id, head, branch):
    assert gitops.rev_parse_head(project) == head
    assert gitops.current_branch(project) == branch
    assert [d.state for d in runs.load_run(project, run_id).decisions] == ["open"]


def test_deciding_a_sprint_is_refused_with_uncommitted_changes(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    (project / "README.md").write_text("edited\n")
    head, branch = gitops.rev_parse_head(project), gitops.current_branch(project)

    with pytest.raises(flow.SprintMergeRefusedError, match="uncommitted changes"):
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    _refusal_leaves_everything_as_it_was(project, run_id, head, branch)


def _memory_file_committed_on_both_sides_with_different_content(project):
    """The base and the sprint branch (which has the base merged) hold the same
    memory file with different content; the checkout is on the sprint branch."""
    base = gitops.current_branch(project)
    memory = project / ".claude" / "agent-memory" / "senior-developer" / "notes.md"
    memory.parent.mkdir(parents=True)
    git(project, "checkout", "-q", base)
    memory.write_text("base\n")
    commit_all(project, "memory on the base")
    git(project, "checkout", "-q", "sprint/APP-Sprint-1")
    git(project, "merge", "-q", "--no-edit", base)
    memory.write_text("sprint\n")
    commit_all(project, "memory on the sprint branch")
    return memory


def test_deciding_a_sprint_is_refused_with_a_modified_agent_memory_file_and_writes_nothing(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    memory = _memory_file_committed_on_both_sides_with_different_content(project)
    memory.write_text("edited after the commit\n")
    run_file = runs._run_path(project, run_id)
    run_file_before = run_file.read_bytes()
    head, branch = gitops.rev_parse_head(project), gitops.current_branch(project)
    refs_before = git(project, "for-each-ref")

    with pytest.raises(flow.SprintMergeRefusedError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert ".claude/agent-memory/senior-developer/notes.md" in str(caught.value)
    assert "commit or stash" in str(caught.value)
    assert run_file.read_bytes() == run_file_before
    assert git(project, "for-each-ref") == refs_before
    _refusal_leaves_everything_as_it_was(project, run_id, head, branch)


def test_deciding_a_sprint_is_refused_with_an_untracked_agent_memory_file(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    memory = project / ".claude" / "agent-memory" / "qa" / "new.md"
    memory.parent.mkdir(parents=True)
    memory.write_text("new\n")
    head, branch = gitops.rev_parse_head(project), gitops.current_branch(project)

    with pytest.raises(flow.SprintMergeRefusedError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert ".claude/agent-memory/qa/new.md" in str(caught.value)
    _refusal_leaves_everything_as_it_was(project, run_id, head, branch)


def test_deciding_a_sprint_is_refused_while_the_base_is_not_merged_into_the_sprint_branch(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    _commit_on(project, base, "moved-on-the-base.md")
    git(project, "checkout", "-q", "sprint/APP-Sprint-1")
    head, branch = gitops.rev_parse_head(project), gitops.current_branch(project)

    with pytest.raises(flow.SprintMergeRefusedError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "phase-complete")

    assert f"base branch {base!r} is not merged into sprint/APP-Sprint-1" in str(caught.value)
    assert f"git merge --no-ff refs/heads/{base}" in str(caught.value)
    _refusal_leaves_everything_as_it_was(project, run_id, head, branch)


def test_a_tag_named_like_the_base_branch_does_not_stand_in_for_the_base_when_deciding_a_sprint(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    _commit_on(project, base, "moved-on-the-base.md")
    git(project, "checkout", "-q", "sprint/APP-Sprint-1")
    git(project, "tag", base, "HEAD")
    head, branch = gitops.rev_parse_head(project), gitops.current_branch(project)

    with pytest.raises(flow.SprintMergeRefusedError, match="is not merged into"):
        decide_repeat(resolution, project, run_id, decision_id, "phase-complete")

    _refusal_leaves_everything_as_it_was(project, run_id, head, branch)


def test_deciding_a_sprint_is_refused_when_the_base_branch_no_longer_exists_and_writes_nothing(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "branch", "-D", base)
    run_file = runs._run_path(project, run_id)
    run_file_before = run_file.read_bytes()
    head, branch = gitops.rev_parse_head(project), gitops.current_branch(project)
    refs_before = git(project, "for-each-ref")

    with pytest.raises(flow.SprintMergeRefusedError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert f"the base branch {base!r} of sprint 'APP Sprint 1' no longer exists" in str(caught.value)
    assert run_file.read_bytes() == run_file_before
    assert git(project, "for-each-ref") == refs_before
    _refusal_leaves_everything_as_it_was(project, run_id, head, branch)


def test_deciding_a_sprint_is_refused_while_a_git_operation_is_in_progress(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    (project / "CLASH.md").write_text("sprint side\n")
    commit_all(project, "clash on the sprint branch")
    git(project, "checkout", "-q", "-b", "other", base)
    (project / "CLASH.md").write_text("other side\n")
    commit_all(project, "clash on another branch")
    git(project, "checkout", "-q", "sprint/APP-Sprint-1")
    subprocess.run(["git", "-C", str(project), "merge", "other"], capture_output=True, text=True)
    head = gitops.rev_parse_head(project)

    with pytest.raises(EngineError, match="merge is in progress"):
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert gitops.rev_parse_head(project) == head
    assert [d.state for d in runs.load_run(project, run_id).decisions] == ["open"]


def test_a_run_without_a_sprint_base_is_decided_as_before_with_no_branch_change(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    runs.update(project, run_id, "test", sprint_base=None)

    updated = decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert gitops.current_branch(project) == "sprint/APP-Sprint-1"
    assert updated.iteration == 1
    assert len(_parents(project, "sprint/APP-Sprint-1")) == 1


def _check_out_scratch(project, base):
    git(project, "checkout", "-q", "-b", "scratch")


def _detach_head(project, base):
    git(project, "checkout", "-q", "--detach")


@pytest.mark.parametrize(
    ("leave_the_sprint_branch", "named"),
    [
        (_check_out_scratch, "'scratch'"),
        (_detach_head, "detached HEAD"),
    ],
    ids=["other-branch", "detached-head"],
)
def test_a_decision_taken_off_the_sprint_branch_is_refused_and_writes_nothing(
    project, ccpr_root, leave_the_sprint_branch, named
):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    leave_the_sprint_branch(project, base)
    run_file = runs._run_path(project, run_id)
    run_file_before = run_file.read_bytes() if run_file.exists() else None
    head_before = git(project, "rev-parse", "HEAD")
    branch_before = gitops.current_branch(project)
    refs_before = git(project, "for-each-ref")

    with pytest.raises(flow.SprintMergeRefusedError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    message = str(caught.value)
    assert named.format(base=base) in message
    assert "sprint/APP-Sprint-1" in message
    assert "git checkout sprint/APP-Sprint-1" in message
    assert f"deciding merges sprint/APP-Sprint-1 into {base!r}" in message
    assert run_file.read_bytes() == run_file_before
    assert git(project, "rev-parse", "HEAD") == head_before
    assert gitops.current_branch(project) == branch_before
    assert git(project, "for-each-ref") == refs_before


def test_a_decision_taken_on_the_base_branch_is_refused_because_the_base_does_not_know_it(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "checkout", "-q", base)
    head_before = git(project, "rev-parse", "HEAD")
    refs_before = git(project, "for-each-ref")

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    message = str(caught.value)
    assert f"unknown decision {decision_id!r}" in message
    assert "recorded on the sprint branch sprint/APP-Sprint-1 of this run" in message
    assert "git checkout sprint/APP-Sprint-1" in message
    assert git(project, "rev-parse", "HEAD") == head_before
    assert git(project, "for-each-ref") == refs_before
    assert git(project, "status", "--porcelain") == ""


def test_an_unknown_decision_without_a_sprint_branch_of_the_run_stays_a_plain_unknown_decision(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "checkout", "-q", base)
    git(project, "branch", "-D", "sprint/APP-Sprint-1")

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == f"unknown decision {decision_id!r}"


def test_a_sprint_branch_that_does_not_hold_the_decision_is_not_named(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "checkout", "-q", base)

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, "decision-99", "next-iteration")

    assert str(caught.value) == "unknown decision 'decision-99'"


def test_several_sprint_branches_holding_the_decision_are_all_named_in_sorted_order(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "branch", "sprint/ZZ-copy", "sprint/APP-Sprint-1")
    git(project, "branch", "sprint/AA-copy", "sprint/APP-Sprint-1")
    git(project, "checkout", "-q", base)

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == (
        f"unknown decision {decision_id!r} on this checkout: it is recorded as open on several sprint "
        "branches of this run: sprint/AA-copy, sprint/APP-Sprint-1, sprint/ZZ-copy -- check out the one "
        "this sprint runs on (git checkout <branch>), then decide again"
    )


def test_one_sprint_branch_holding_the_decision_is_named_with_the_single_branch_message(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "checkout", "-q", base)

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == (
        f"unknown decision {decision_id!r} on this checkout: it is recorded on the sprint branch "
        "sprint/APP-Sprint-1 of this run -- check it out first (git checkout sprint/APP-Sprint-1), "
        "then decide again"
    )


def test_a_sprint_branch_forked_from_the_base_without_the_decision_is_not_named(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "checkout", "-q", base)
    git(project, "branch", "sprint/unrelated", base)
    git(project, "branch", "-D", "sprint/APP-Sprint-1")

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == f"unknown decision {decision_id!r}"


def _commit_run_file_on_new_sprint_branch(project, run_id, branch, source, rewrite):
    """A branch `branch` cut from `source` whose run file content is `rewrite(content)`."""
    run_file = runs._run_path(project, run_id)
    git(project, "checkout", "-q", "-b", branch, source)
    run_file.write_text(rewrite(run_file.read_text()))
    commit_all(project, f"rewrite the run file on {branch}")


def test_a_sprint_branch_without_the_runs_file_is_skipped(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "checkout", "-q", base)
    git(project, "checkout", "-q", "-b", "sprint/no-run-file", "sprint/APP-Sprint-1")
    git(project, "rm", "-q", str(runs._run_path(project, run_id)))
    commit_all(project, "drop the run file")
    git(project, "checkout", "-q", base)
    git(project, "branch", "-D", "sprint/APP-Sprint-1")

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == f"unknown decision {decision_id!r}"


def test_a_sprint_branch_whose_run_file_does_not_parse_is_skipped(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    _commit_run_file_on_new_sprint_branch(
        project, run_id, "sprint/broken", "sprint/APP-Sprint-1", lambda _content: "not a run file\n"
    )
    git(project, "checkout", "-q", base)
    git(project, "branch", "-D", "sprint/APP-Sprint-1")

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == f"unknown decision {decision_id!r}"


def _commit_non_utf8_run_file_on_new_sprint_branch(project, run_id, branch, source):
    run_file = runs._run_path(project, run_id)
    git(project, "checkout", "-q", "-b", branch, source)
    run_file.write_bytes(run_file.read_bytes() + b"\xff\xfe\n")
    commit_all(project, f"damage the run file on {branch}")


def test_a_sprint_branch_whose_run_file_is_not_utf8_is_skipped(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    _commit_non_utf8_run_file_on_new_sprint_branch(project, run_id, "sprint/binary", "sprint/APP-Sprint-1")
    git(project, "checkout", "-q", base)
    git(project, "branch", "-D", "sprint/APP-Sprint-1")

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == f"unknown decision {decision_id!r}"


def test_a_sprint_branch_whose_run_file_is_not_utf8_does_not_hide_another_matching_branch(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    _commit_non_utf8_run_file_on_new_sprint_branch(project, run_id, "sprint/binary", "sprint/APP-Sprint-1")
    git(project, "checkout", "-q", base)

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == (
        f"unknown decision {decision_id!r} on this checkout: it is recorded on the sprint branch "
        "sprint/APP-Sprint-1 of this run -- check it out first (git checkout sprint/APP-Sprint-1), "
        "then decide again"
    )


def test_a_failing_branch_lookup_leaves_the_plain_unknown_decision_message(project, ccpr_root, monkeypatch):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "checkout", "-q", base)

    def failing_lookup(*_args):
        raise gitops.GitError("git for-each-ref failed: simulated")

    monkeypatch.setattr(runs, "sprint_branches_holding_open_decision", failing_lookup)

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == f"unknown decision {decision_id!r}"


def test_a_tag_named_like_the_sprint_branch_does_not_change_the_branch_name_shown(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "tag", "sprint/APP-Sprint-1", "sprint/APP-Sprint-1")
    git(project, "checkout", "-q", base)

    assert gitops.local_branches(project, gitops.SPRINT_BRANCH_PREFIX) == ["sprint/APP-Sprint-1"]
    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == (
        f"unknown decision {decision_id!r} on this checkout: it is recorded on the sprint branch "
        "sprint/APP-Sprint-1 of this run -- check it out first (git checkout sprint/APP-Sprint-1), "
        "then decide again"
    )


def test_a_tag_on_another_commit_named_like_the_sprint_branch_does_not_hide_the_branch_name(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    git(project, "tag", "sprint/APP-Sprint-1", base)
    git(project, "checkout", "-q", base)

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == (
        f"unknown decision {decision_id!r} on this checkout: it is recorded on the sprint branch "
        "sprint/APP-Sprint-1 of this run -- check it out first (git checkout sprint/APP-Sprint-1), "
        "then decide again"
    )


def test_a_sprint_branch_whose_run_file_records_another_run_is_not_named_for_this_runs_decision(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    _commit_run_file_on_new_sprint_branch(
        project,
        run_id,
        "sprint/other-run",
        "sprint/APP-Sprint-1",
        lambda content: content.replace(f"run: {run_id}", "run: software-project-ffff", 1),
    )
    git(project, "checkout", "-q", base)
    git(project, "branch", "-D", "sprint/APP-Sprint-1")

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == f"unknown decision {decision_id!r}"


def test_a_decision_already_decided_on_the_sprint_branch_is_not_pointed_to(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    gate.decide(
        resolution,
        project,
        run_id,
        decision_id,
        "discard-sprint",
        config=SimpleNamespace(work_items=FILES_WORK_ITEMS_CONFIG),
    )
    assert gitops.current_branch(project) == base

    with pytest.raises(gate.GateError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    assert str(caught.value) == f"unknown decision {decision_id!r}"


def test_a_failed_checkout_after_the_decision_was_recorded_says_what_state_the_repo_is_in(
    project, ccpr_root, monkeypatch
):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    real_run = gitops.run

    def run(repo_root, args, **kwargs):
        if args[:1] == ["checkout"]:
            raise gitops.GitError("git checkout failed: simulated")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", run)

    with pytest.raises(flow.SprintMergeIncompleteError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "next-iteration")

    message = str(caught.value)
    assert f"decision {decision_id} is recorded on sprint/APP-Sprint-1" in message
    assert "checking out" in message and "simulated" in message
    assert "checked out now: 'sprint/APP-Sprint-1'" in message
    assert f"git checkout {base}" in message and "git merge --no-ff refs/heads/sprint/APP-Sprint-1" in message
    assert "nothing was undone" in message
    assert gitops.current_branch(project) == "sprint/APP-Sprint-1"
    assert runs.load_run(project, run_id).decisions[0].state == "decided"


def test_a_failed_merge_after_the_decision_was_recorded_says_what_state_the_repo_is_in(project, ccpr_root, monkeypatch):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    real_run = gitops.run

    def run(repo_root, args, **kwargs):
        if args[:1] == ["merge"]:
            raise gitops.GitError("git merge failed: simulated")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", run)

    with pytest.raises(flow.SprintMergeIncompleteError) as caught:
        decide_repeat(resolution, project, run_id, decision_id, "phase-complete")

    message = str(caught.value)
    assert "merging" in message and "simulated" in message
    assert f"checked out now: {base!r}" in message
    assert "git merge --no-ff refs/heads/sprint/APP-Sprint-1" in message and "git merge --abort" in message
    assert gitops.branch_exists(project, "sprint/APP-Sprint-1")


def test_phase_complete_clears_the_sprint(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root, ("sprint", "p-final"))

    updated = decide_repeat(resolution, project, run_id, decision_id, "phase-complete")

    assert updated.phase == "p-final"
    assert updated.sprint is None


def test_phase_complete_on_the_last_phase_clears_the_sprint(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)

    updated = decide_repeat(resolution, project, run_id, decision_id, "phase-complete")

    assert updated.sprint is None


def test_the_sprint_checks_fail_with_no_sprint_after_the_next_iteration_began(project, ccpr_root):
    from ccpr.schema.config import ProjectConfig, WorkItemsConfig
    from ccpr.schema.criteria import WorkItemsCriterion

    epic_id = make_work_item(project, type="epic")
    commit_all(project, "the epic")
    resolution = make_resolution(
        "software-project",
        ["sprint"],
        work_item_mode="optional",
        step_groups={"sprint": [["iterate"]]},
        repeats={"sprint": "per-sprint"},
        exit_criteria={
            "sprint": [
                WorkItemsCriterion(type="workitems", check="sprint-planned"),
                WorkItemsCriterion(type="workitems", check="sprint-done"),
            ]
        },
    )
    state = runs.start(
        resolution, "software-project", project, work_item=epic_id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    start_legacy_sprint(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP")
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision_id = runs.load_run(project, state.run).decisions[0].id
    decide_repeat(resolution, project, state.run, decision_id, "next-iteration")
    flow.step_done(resolution, project, state.run, "iterate")
    config = ProjectConfig(version=1, work_items=WorkItemsConfig(provider="files"), companion_level="phase")

    report = evaluate_report(resolution, project, state.run, config)

    assert [c.status for c in report.criteria] == ["fail", "fail"]
    assert all("no sprint" in c.detail for c in report.criteria)
