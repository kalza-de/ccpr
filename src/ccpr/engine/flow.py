"""Next-step computation: what happens next in a recipe run, and the
transitions that move a run between states.

`next_action()` is a pure function from a `ResolvedRecipe` and a `RunState`
to one `Action` (`RunSteps`, `RecordOutcome`, `GateDue`, `DecisionPending`,
`DodDue`); it never touches disk. `GateDue`/`DodDue` mean "due",
not "passed" -- judging is `ccpr.engine.gate`'s job.

The transition functions are the write side; each is one `runs.update()`
(one commit), except that `step_done()` first commits the step's declared
`outputs:` by explicit path and `gate_passed()` the phase's (manifest and steps)
that exist and changed. `step_done()` and `record_outcome()` accumulate facts,
`gate_passed()` and `apply_repeat_decision()` cross a phase boundary or
open/resolve a human decision.

Transitions only move `RunState.phase` to the immediately following recipe
phase, and only after its gate passed; nothing sets `phase` arbitrarily, so
skipping or going back is unreachable.
See docs/adr/0004-run-state-flow-and-gate-engine.md.
"""

from ..errors import EngineError
import dataclasses
import os
import posixpath
from dataclasses import dataclass
from pathlib import Path

from ..schema.run import Decision
from ..text_safety import sanitize_for_terminal
from . import artifact_paths, gitops, legacy_outputs, readonly, runs, worktrees

_REPEAT_OPTIONS = ("next-iteration", "phase-complete")
DISCARD_SPRINT = "discard-sprint"  # offered besides `_REPEAT_OPTIONS` while the run has a sprint branch


class IllegalStateError(EngineError):
    """The `RunState` names something its `ResolvedRecipe` doesn't have."""


class IllegalTransitionError(EngineError):
    """A transition was called from a run state it doesn't apply to."""


class SprintMergeRefusedError(EngineError):
    """The decision on a sprint was refused before anything was written: merging
    the sprint branch into its base branch (or checking the base branch out, for
    `discard-sprint`) would not be clean.
    """


class SprintMergeIncompleteError(EngineError):
    """The decision on a sprint was recorded, but checking out the base branch
    or merging the sprint branch into it failed. Nothing is undone.
    """


class SprintCloseIncompleteError(EngineError):
    """The run was closed on its sprint branch, but checking out the base branch or
    closing the run there failed. Nothing is undone.
    """


class BaseCopyUnloadableError(EngineError):
    """The run file on the base branch does not load, so it cannot be closed there."""


@dataclass(frozen=True)
class SprintClose:
    """What `close_leaving_the_sprint_branch()` did on the base branch, which is checked out
    now: the run file there was closed (`skipped` is `None`) or left alone (`skipped` says why).
    """

    branch: str
    base: str
    skipped: str | None = None


@dataclass(frozen=True)
class SprintDiscard:
    """What `discard_sprint()` did: the run state recorded on the sprint branch and
    the sprint's items the tracker already reads as `done`.
    """

    run_state: object  # RunState, as recorded on the sprint branch
    sprint: str
    branch: str
    base: str
    done_items: list  # provider `Item`s of the sprint whose state is `done`


@dataclass(frozen=True)
class RunSteps:
    """The not-yet-done steps of the current (parallel) group are ready to run."""

    phase: str  # phase id these steps belong to
    steps: list  # list[str] -- step ids ready to run (a group minus already-done ones)


@dataclass(frozen=True)
class RecordOutcome:
    """All steps are done and the phase declares outcomes; one must be recorded."""

    phase: str  # phase id
    options: list  # list[str] -- declared outcome names, in manifest order


@dataclass(frozen=True)
class GateDue:
    """Steps (and outcome, if declared) are recorded; the exit criteria are due."""

    phase: str  # phase id


@dataclass(frozen=True)
class DecisionPending:
    """A decision is open (a repeating phase's, or a failed gate's); a human must resolve it."""

    decision: Decision  # the open Decision waiting on a human choice


@dataclass(frozen=True)
class DodDue:
    """The last phase gate passed; the definition of done is due before closing."""

    recipe: str  # recipe id


@dataclass(frozen=True)
class RunFinished:
    """What `gate_passed()` returns when a non-`continue` outcome closed the run.
    `handoff` names a follow-up recipe to recommend, never started automatically.
    """

    result: str  # the end reason, or "handoff" when `handoff` is set
    handoff: str | None = None  # recipe id recommended as a follow-up, if any


def current_entry(resolved_recipe, run_state):
    entry = resolved_recipe.entry(run_state.phase)
    if entry is None:
        raise IllegalStateError(
            f"run is on phase {run_state.phase!r}, which recipe {resolved_recipe.recipe.id!r} does not have"
        )
    return entry


def _read_only_baseline_for(project_root, entry):
    """A fresh `ReadOnlyBaseline` if `entry` is `read_only`, else `None`, so a
    stale baseline never lingers into a phase it doesn't apply to.
    """
    if entry.manifest.read_only:
        return readonly.compute_baseline(project_root, phase=entry.use)
    return None


def _next_entry(resolved_recipe, phase_id):
    ids = [entry.use for entry in resolved_recipe.phases]
    index = ids.index(phase_id)
    if index + 1 >= len(resolved_recipe.phases):
        return None
    return resolved_recipe.phases[index + 1]


def _all_step_ids(entry):
    return [step_id for group in entry.step_groups for step_id in group]


def _steps_complete(entry, run_state):
    return all(step_id in run_state.steps_done for step_id in _all_step_ids(entry))


def _ending_result_and_handoff(target):
    """`(result, handoff)` for a non-`continue` outcome `target`:
    `"end:<reason>"` -> `(reason, None)`, `"handoff:<recipe>"` ->
    `("handoff", recipe)`.
    """
    if target.startswith("end:"):
        return target.split(":", 1)[1], None
    return "handoff", target.split(":", 1)[1]


def _mirror_for_ending_outcome(handoff):
    """The `runs.close()` `mirror` value for an ending outcome.

    `end:<reason>` (`handoff` is None) mirrors a work item back to "open", like
    an abort. `handoff:<recipe>` mirrors nothing: the follow-up run picks the
    item up again. Keyed off `handoff`, never the close `result` text -- an
    author-chosen `end:done` must not be mistaken for a passed DoD.
    """
    return None if handoff else "open"


def _open_decision(run_state):
    # At most one decision is open at a time, whatever raised it.
    return next((d for d in run_state.decisions if d.state == "open"), None)


def next_action(resolved_recipe, run_state):
    """The single next thing to do for `run_state`. Pure: no I/O, no mutation."""
    entry = current_entry(resolved_recipe, run_state)

    decision = _open_decision(run_state)
    if decision is not None:
        return DecisionPending(decision=decision)

    if run_state.gate_passed:
        # `gate_passed()` leaves the bit set without advancing only on the last phase.
        return DodDue(recipe=resolved_recipe.recipe.id)

    for group in entry.step_groups:
        remaining = [step_id for step_id in group if step_id not in run_state.steps_done]
        if remaining:
            return RunSteps(phase=entry.use, steps=remaining)

    if entry.outcomes and run_state.outcome is None:
        return RecordOutcome(phase=entry.use, options=list(entry.outcomes))

    return GateDue(phase=entry.use)


def _load_open(resolution, project_root, run_id):
    run_state = runs.load_run(project_root, run_id)
    if run_state.status != "open":
        raise runs.RunNotOpenError(f"run {run_id!r} is not open")
    resolved = resolution.recipe(run_state.recipe)
    if resolved is None:
        raise IllegalStateError(f"unknown recipe {run_state.recipe!r} for run {run_id!r}")
    entry = current_entry(resolved, run_state)
    return resolved, entry, run_state


def step_done(resolution, project_root, run_id, step_id):
    """Mark `step_id` done in the current phase."""
    resolved, entry, run_state = _load_open(resolution, project_root, run_id)

    if run_state.gate_passed:
        raise IllegalTransitionError(
            f"phase {run_state.phase!r}'s gate has already passed; no more steps can be marked done"
        )
    if step_id not in _all_step_ids(entry):
        raise IllegalTransitionError(f"step {step_id!r} is not part of the current phase {run_state.phase!r}")
    if step_id in run_state.steps_done:
        raise IllegalTransitionError(f"step {step_id!r} is already done")

    _commit_step_outputs(entry, project_root, run_state, step_id, recipe_outputs(resolved, run_state))
    return runs.update(
        project_root, run_id, "step-done", f"step: {step_id}", steps_done=[*run_state.steps_done, step_id]
    )


def _expanded(declared, run_state):
    """`declared` output paths with the placeholders expanded, project-relative, each once."""
    expanded = (posixpath.normpath(artifact_paths.substitute_placeholders(out, run_state)) for out in declared)
    return list(dict.fromkeys(expanded))


def _declared_outputs(entry, run_state, step_id):
    """The step's own `outputs:`, expanded."""
    declared = next((step.outputs for step in entry.steps if step.id == step_id), None) or []
    return _expanded(declared, run_state)


def _entry_declared_outputs(entry):
    return [*entry.manifest.outputs, *(out for step in entry.steps for out in step.outputs or [])]


def phase_outputs(entry, run_state):
    """What the phase produces: its manifest's `outputs:` plus those of its
    steps (a phase document is often declared at only one of the two levels), expanded.
    """
    return _expanded(_entry_declared_outputs(entry), run_state)


def recipe_outputs(resolved, run_state):
    """What every phase of the recipe produces, expanded for the run's current phase."""
    return _expanded([out for entry in resolved.phases for out in _entry_declared_outputs(entry)], run_state)


def _output_problem(project_root, output):
    """Why `output` cannot be committed as the step's document, or `None`. It
    must be one existing file inside the project, reached without a symlink and
    not ignored by git: a directory (or `.`) would commit whatever else lies in
    it, and an ignored file would be silently left out of the commit.
    """
    full, problem = artifact_paths.resolve_project_path(project_root, output)
    if problem is not None:
        return problem
    if not full.exists():
        return f"{output}: does not exist"
    if not full.is_file():
        return f"{output}: is not a file"
    if full != Path(project_root).resolve() / output:
        return f"{output}: lies behind a symlink"
    if gitops.is_ignored(project_root, output):
        return f"{output}: is ignored by git"
    return None


def _commit_step_outputs(entry, project_root, run_state, step_id, declared_in_recipe):
    """Commit the step's declared outputs (and nothing else the human has
    staged) before the step is recorded: the writers of these documents often
    have no shell, and no other command commits them. A missing output refuses
    the step. Committing first keeps a crash harmless: the step is then simply
    not recorded, and `step done` run again finds nothing left to commit.
    """
    legacy_outputs.refuse_legacy_outputs(project_root, declared_in_recipe)
    outputs = _declared_outputs(entry, run_state, step_id)
    problems = [problem for output in outputs if (problem := _output_problem(project_root, output))]
    if problems:
        raise IllegalTransitionError(
            f"step {step_id!r} cannot be done, declared output(s) not usable: " + "; ".join(problems)
        )

    gitops.commit_changes(project_root, outputs, f"docs(ccpr): {run_state.run} {step_id} outputs\n\nstep: {step_id}")


def _present_phase_outputs(entry, project_root, run_state):
    return [out for out in phase_outputs(entry, run_state) if os.path.lexists(Path(project_root) / out)]


def phase_output_problems(entry, project_root, run_state):
    """Why the phase's existing declared outputs cannot be committed at its gate
    pass (see `_commit_phase_outputs()`), one text each; `[]` if all are usable.
    Public so a caller that writes before it reaches `gate_passed()` can refuse first.
    """
    present = _present_phase_outputs(entry, project_root, run_state)
    return [problem for output in present if (problem := _output_problem(project_root, output))]


def require_usable_phase_outputs(entry, project_root, run_state, declared_in_recipe):
    """Raise `IllegalTransitionError` naming the unusable declared outputs, if any."""
    legacy_outputs.refuse_legacy_outputs(project_root, declared_in_recipe)
    problems = phase_output_problems(entry, project_root, run_state)
    if problems:
        raise IllegalTransitionError(
            f"gate of phase {run_state.phase!r} cannot pass, declared output(s) not usable: " + "; ".join(problems)
        )


def _commit_phase_outputs(entry, project_root, run_state, declared_in_recipe):
    """Commit the phase's declared outputs that exist (and nothing else the
    human has staged) before its gate pass is recorded: a document edited after
    the phase's last `step done` (evidence the human brought later, the holistic
    report, which no step declares) is otherwise committed by nobody. A missing
    output is skipped, not refused: the gate's artifact criteria already check
    existence, and some outputs belong to a sub-phase that only ran in some
    iterations. A directory, a symlink and an ignored path are refused, as at
    `step done`. Committing first keeps a crash from recording a pass without
    its documents: the gate is then simply not passed and can be run again. A
    gate with `fresh_head` is the exception: the documents commit then counts as
    a change after the review, so that retry needs a new review.
    """
    require_usable_phase_outputs(entry, project_root, run_state, declared_in_recipe)
    present = _present_phase_outputs(entry, project_root, run_state)

    gitops.commit_changes(
        project_root, present, f"docs(ccpr): {run_state.run} {run_state.phase} outputs\n\nphase: {run_state.phase}"
    )


def record_outcome(resolution, project_root, run_id, option):
    """Record `option` as the current phase's outcome; all steps must be done.

    Calling again before the gate passes overwrites the outcome (a change of
    mind).
    """
    _resolved, entry, run_state = _load_open(resolution, project_root, run_id)

    if not entry.outcomes:
        raise IllegalTransitionError(f"phase {run_state.phase!r} does not declare any outcomes")
    if run_state.gate_passed:
        raise IllegalTransitionError(f"phase {run_state.phase!r}'s gate has already passed")
    if not _steps_complete(entry, run_state):
        raise IllegalTransitionError(f"phase {run_state.phase!r} still has open steps")
    if option not in entry.outcomes:
        raise IllegalTransitionError(
            f"{option!r} is not a declared outcome of phase {run_state.phase!r}; "
            f"expected one of {sorted(entry.outcomes)}"
        )

    return runs.update(project_root, run_id, "outcome", f"outcome: {option}", outcome=option)


def _repeat_decision(run_state):
    has_sprint_branch = bool(run_state.sprint and run_state.sprint_base)
    return Decision(
        id=run_state.new_decision_id(),
        question=(
            f"Phase {run_state.phase!r}, iteration {run_state.iteration}: another iteration, or is the phase complete?"
        ),
        options=[*_REPEAT_OPTIONS, *([DISCARD_SPRINT] if has_sprint_branch else [])],
        state="open",
        kind="repeat",
    )


def _fresh_phase_state(project_root, run_state, entry, iteration):
    """The run-state fields that define a freshly entered phase iteration: no
    steps done, no outcome, no gate passed, a fresh attempt budget, and the
    baselines taken now (also the worktree's, for a run in one). The one place
    that says what "fresh" means, shared by advancing to the next phase and by
    starting the next iteration.
    """
    run_id = run_state.run
    read_only_baseline = _read_only_baseline_for(project_root, entry)
    content_base = read_only_baseline.tree if read_only_baseline else readonly.compute_content_base(project_root)
    worktree_base = None
    if run_state.worktree:
        worktree_base = readonly.compute_content_base(worktrees.run_worktree_path(project_root, run_id))
    readonly.pin(project_root, run_id, content_base)
    if worktree_base is not None:
        readonly.pin(project_root, run_id, worktree_base)
    return dict(
        iteration=iteration,
        sprint=None,
        sprint_base=None,
        sprint_worktree=False,
        gate_attempts=0,
        steps_done=[],
        outcome=None,
        gate_passed=False,
        read_only_baseline=read_only_baseline,
        iteration_base=gitops.rev_parse_head(project_root),
        iteration_content_base=content_base,
        worktree_iteration_content_base=worktree_base,
    )


def _accepted_changes_after(entry, project_root, run_state):
    """`run_state.accepted_changes` with what the passing phase changed within its `may_change` added:
    the protected paths (`readonly.DEFAULT_UNCHANGED_PATHS`) whose content differs from the phase's base
    and that the manifest allows to change, each with its current content id. `None` when nothing is
    to be added.
    """
    base = run_state.iteration_content_base or run_state.iteration_base
    may_change = entry.manifest.may_change
    if not may_change or not base:
        return None
    paths = readonly.DEFAULT_UNCHANGED_PATHS
    changed = readonly.changed_path_ids(project_root, base, paths)
    not_allowed = readonly.changed_path_ids(project_root, base, paths, excluding=may_change)
    accepted = {path: id_ for path, id_ in changed.items() if path not in not_allowed}
    if not accepted:
        return None
    merged = {path: list(ids) for path, ids in run_state.accepted_changes.items()}
    for path, id_ in accepted.items():
        ids = merged.setdefault(path, [])
        if id_ not in ids:
            ids.append(id_)
    return merged


def gate_passed(resolution, project_root, run_id, *, work_items_config=None, last_gate=None):
    """Record that the current phase/iteration's gate passed and commit it
    (one `gate-pass` commit), after committing the phase's declared outputs
    (`_commit_phase_outputs()`) on every path below, so a document edited after
    the last `step_done()` is not left uncommitted. What follows depends on the
    phase entry:

    - A declared outcome other than `continue` ends the run: `runs.close()` is
      the only write (one commit, whose body records the phase and the outcome)
      (carrying `last_gate`) and a `RunFinished` is returned. A failing close
      leaves the run exactly as it was. This is the only place a run closes on an end/handoff outcome, and
      only once the phase's exit criteria passed (`gate.decide()`'s
      `pass-with-conditions` is guarded against reaching it, see
      `gate.PassWithConditionsClosesTheRunError`). `work_items_config` and the
      `mirror` request go straight to `close()`.
    - `repeat: per-sprint` opens a human decision.
    - Otherwise advances to the next phase; on the last phase it only marks
      `gate_passed` and the next `next_action()` surfaces `DodDue`.

    `last_gate`, if given, is recorded in that same commit.

    Returns the updated `RunState`, or a `RunFinished` when the run was closed.
    """
    resolved, entry, run_state = _load_open(resolution, project_root, run_id)

    if run_state.gate_passed:
        raise IllegalTransitionError(f"phase {run_state.phase!r}'s gate has already passed")
    if not _steps_complete(entry, run_state):
        raise IllegalTransitionError(f"cannot pass the gate while phase {run_state.phase!r} has open steps")
    if entry.outcomes and run_state.outcome is None:
        raise IllegalTransitionError(f"phase {run_state.phase!r} declares outcomes; record one before passing the gate")

    _commit_phase_outputs(entry, project_root, run_state, recipe_outputs(resolved, run_state))
    accepted_changes = _accepted_changes_after(entry, project_root, run_state)

    target = entry.outcomes[run_state.outcome] if entry.outcomes else "continue"

    if target != "continue":
        result, handoff = _ending_result_and_handoff(target)
        runs.close(
            project_root,
            run_id,
            result=result,
            handoff=handoff,
            work_items_config=work_items_config,
            mirror=_mirror_for_ending_outcome(handoff),
            detail=f"phase: {run_state.phase}\noutcome: {run_state.outcome} -> {target}",
            last_gate=last_gate,
            accepted_changes=accepted_changes,
        )
        return RunFinished(result=result, handoff=handoff)

    recorded = {} if last_gate is None else {"last_gate": last_gate}
    if accepted_changes is not None:
        recorded["accepted_changes"] = accepted_changes

    if entry.repeat == "per-sprint":
        decision = _repeat_decision(run_state)
        return runs.update(
            project_root,
            run_id,
            "gate-pass",
            f"phase: {run_state.phase}\niteration: {run_state.iteration}\ndecision: {decision.id}",
            gate_passed=True,
            decisions=[*run_state.decisions, decision],
            **recorded,
        )

    next_entry = _next_entry(resolved, run_state.phase)
    if next_entry is None:
        # No phase is entered: the DoD gate reuses this run state (phase id and
        # gate_attempts), so only the attempt budget is renewed for it.
        return runs.update(
            project_root,
            run_id,
            "gate-pass",
            f"phase: {run_state.phase} (final)",
            gate_passed=True,
            gate_attempts=0,
            **recorded,
        )

    return runs.update(
        project_root,
        run_id,
        "gate-pass",
        f"phase: {run_state.phase} -> {next_entry.use}",
        phase=next_entry.use,
        **_fresh_phase_state(project_root, run_state, next_entry, 0),
        **recorded,
    )


def apply_repeat_decision(resolution, project_root, run_id, decision, option):
    """Apply a human's choice on an open `repeat` decision and commit it (one
    `decision` commit). The caller (`gate.decide()`) has already validated the
    decision and the option.

    `next-iteration` restarts the phase's steps at `iteration + 1`;
    `phase-complete` advances (on the last phase it only records the choice and
    `next_action()` surfaces `DodDue`). `discard-sprint` is applied by
    `discard_sprint()` instead.

    A sprint that has a base branch (`sprint_base`) must be decided on its sprint
    branch and is then merged into the base branch (`--no-ff`); the base is checked
    out. Another checkout, and everything that would make that merge unclean, is refused first
    (`SprintMergeRefusedError`, nothing written); a failure after the decision was
    recorded raises `SprintMergeIncompleteError`, nothing is undone.
    """
    if option == DISCARD_SPRINT:
        raise IllegalTransitionError(f"{DISCARD_SPRINT} is applied by discard_sprint(), not apply_repeat_decision()")
    resolved, _entry, run_state = _load_open(resolution, project_root, run_id)
    merge = _sprint_merge_into_base(project_root, run_state)
    recorded = _record_repeat_decision(resolved, project_root, run_id, run_state, decision, option)
    if merge is not None:
        _merge_sprint_into_base(project_root, run_id, decision.id, *merge)
    return recorded


def _sprint_merge_into_base(project_root, run_state):
    """`(sprint branch, base branch, sprint name)` for a run that recorded its
    base; `None` for a run without one. Refuses (`SprintMergeRefusedError`, or
    git's own busy-state error) unless the checkout is on the sprint branch and
    the merge cannot conflict: a clean checkout and the base merged into it.
    """
    if not run_state.sprint or not run_state.sprint_base:
        return None
    branch = gitops.sprint_branch(run_state.sprint)
    base = run_state.sprint_base
    _require_checkout_ready_to_leave_sprint_branch(
        project_root, run_state, branch, base, f"deciding merges {branch} into {base!r}"
    )
    if not gitops.is_ancestor(project_root, f"refs/heads/{base}", "HEAD"):
        raise SprintMergeRefusedError(
            f"the base branch {base!r} is not merged into {branch} -- merge it first (git merge --no-ff refs/heads/{base}), "
            "then decide again"
        )
    return branch, base, run_state.sprint


def _require_checkout_ready_to_leave_sprint_branch(
    project_root, run_state, branch, base, consequence, *, base_missing_way_out=None
):
    """Refuses (`SprintMergeRefusedError`, or git's own busy-state error) unless the
    checkout is on the sprint branch, clean, and `base` exists to be checked out.
    `consequence` ends each message: what the decision does. `base_missing_way_out()`,
    if given, supplies the text that tells how to get a missing `base` back.
    """
    checked_out = gitops.current_branch(project_root)
    if checked_out != branch:
        where = "detached HEAD" if checked_out is None else f"the checkout is on {checked_out!r}"
        raise SprintMergeRefusedError(
            f"{where}, not on the sprint branch {branch} -- check out {branch} (git checkout {branch}), "
            f"then decide again; {consequence}"
        )
    gitops.ensure_git_idle(project_root)
    if gitops.has_uncommitted_changes(project_root):
        raise SprintMergeRefusedError(
            f"the checkout has uncommitted changes -- commit or stash them first; {consequence}"
        )
    memory_changes = gitops.agent_memory_changes(project_root)
    if memory_changes:
        shown = ", ".join(sanitize_for_terminal(path) for path in memory_changes[:5])
        more = f" and {len(memory_changes) - 5} more" if len(memory_changes) > 5 else ""
        raise SprintMergeRefusedError(
            f"the agent memory has uncommitted changes ({shown}{more}) -- commit or stash them first; "
            f"checking out {base!r} would fail over them; {consequence}"
        )
    if not gitops.branch_exists(project_root, base):
        way_out = f" -- {base_missing_way_out()}" if base_missing_way_out else ""
        raise SprintMergeRefusedError(
            f"the base branch {base!r} of sprint {run_state.sprint!r} no longer exists{way_out}"
        )


def discard_sprint(resolution, project_root, run_id, decision, done_items_of):
    """Apply `discard-sprint` on an open `repeat` decision: record it in one
    `decision` commit on the sprint branch, then check out the base branch. The
    base branch gets no commit and the sprint branch is kept.

    Refused before anything is written: a run without a sprint and a base branch
    (`IllegalTransitionError`), and every state the merge path refuses
    except that the base need not be merged into the sprint branch
    (`SprintMergeRefusedError`, or git's own busy-state error). A failure of the
    checkout after the decision was recorded raises `SprintMergeIncompleteError`,
    nothing is undone.

    `done_items_of(sprint)` lists the sprint's items the tracker reads as `done`;
    it runs before the write, so an unreachable tracker refuses the discard.
    """
    resolved, _entry, run_state = _load_open(resolution, project_root, run_id)
    if not run_state.sprint or not run_state.sprint_base:
        raise IllegalTransitionError(
            f"{DISCARD_SPRINT} needs a sprint with a base branch; run {run_id!r} has "
            f"{'none recorded' if not run_state.sprint else 'no base branch recorded for sprint ' + repr(run_state.sprint)}"
        )
    branch = gitops.sprint_branch(run_state.sprint)
    base = run_state.sprint_base
    _require_checkout_ready_to_leave_sprint_branch(
        project_root, run_state, branch, base, f"discarding checks out {base!r}"
    )
    done_items = done_items_of(run_state.sprint)
    recorded = _record_repeat_decision(resolved, project_root, run_id, run_state, decision, DISCARD_SPRINT)
    try:
        gitops.check_out(project_root, base)
    except EngineError as exc:
        now = gitops.current_branch(project_root)
        raise SprintMergeIncompleteError(
            f"decision {decision.id} is recorded on {branch}, but checking out {base!r} failed: {exc} -- "
            f"checked out now: {now!r}. Finish by hand: `git checkout {base}`. "
            "The decision stays recorded, nothing was undone."
        ) from exc
    return SprintDiscard(run_state=recorded, sprint=run_state.sprint, branch=branch, base=base, done_items=done_items)


SKIPPED_ALREADY_CLOSED = "its copy of the run file is already closed"
SKIPPED_NO_RUN_FILE = "it has no run file for this run"


def sprint_exit(project_root, run_state):
    """`(sprint branch, base branch)` if the main checkout is on the sprint branch of a
    run that recorded a sprint and its base; `None` otherwise (nothing to leave).
    """
    if not run_state.sprint or not run_state.sprint_base:
        return None
    branch = gitops.sprint_branch(run_state.sprint)
    if gitops.current_branch(project_root) != branch:
        return None
    return branch, run_state.sprint_base


def close_leaving_the_sprint_branch(project_root, run_state, **close_kwargs):
    """`runs.close(project_root, run_state.run, **close_kwargs)`, and, when the checkout is on
    the sprint branch of the run (`sprint_exit()`), the same close on the base branch.

    On the sprint branch, everything that would make leaving it fail is refused first,
    with nothing written (`SprintMergeRefusedError`, or git's own busy-state error): the
    checks `discard_sprint()` makes, except that the base need not be merged into the
    sprint branch. Then the run is closed there without a tracker mirror, the base branch
    is checked out and its copy of the run file, the one from before the sprint, is closed
    in one more commit, also without a mirror; that commit records `mirror: open` (the sprint-branch
    one does so only when the base copy is skipped), so a crash before the reset can be read from `git log`. A copy that is already closed or missing is
    left alone. Last, on the base branch, the work item is mirrored once
    (`runs.mirror_closed_run()`); with the files provider that is one more commit there. The
    sprint branch is kept. A failure after the first commit raises `SprintCloseIncompleteError`,
    nothing is undone and no mirror has happened; a tracker failure of the mirror is raised
    last (`WorkItemMirrorError`, which also says both branches are closed and the base is checked out).

    Returns a `SprintClose`, or `None` when the checkout was not on the sprint branch.
    """
    run_id = run_state.run
    target = sprint_exit(project_root, run_state)
    if target is None:
        runs.close(project_root, run_id, **close_kwargs)
        return None
    branch, base = target
    _require_checkout_ready_to_leave_sprint_branch(
        project_root,
        run_state,
        branch,
        base,
        f"closing the run checks out {base!r}",
        base_missing_way_out=lambda: _recreate_base_hint(project_root, run_state, base),
    )
    mirror = close_kwargs.get("mirror")
    provider = runs.mirror_provider(project_root, run_state, mirror, close_kwargs.get("work_items_config"))
    without_mirror = {**close_kwargs, "mirror": None}
    base_copy = runs.load_run_from_branch(project_root, run_id, base)
    base_close_follows = base_copy is not None and base_copy.status == "open"
    runs.close(project_root, run_id, **without_mirror, record_mirror=None if base_close_follows else mirror)
    closed = SprintClose(branch=branch, base=base)
    action = f"checking out {base!r}"
    try:
        gitops.check_out(project_root, base)
        action = f"closing the run on {base!r}"
        closed = _close_on_base(project_root, run_id, closed, {**without_mirror, "record_mirror": mirror})
    except EngineError as exc:
        now = gitops.current_branch(project_root)
        raise SprintCloseIncompleteError(
            f"run {run_id} is closed on {branch}, but {action} failed: {exc} -- "
            f"checked out now: {now!r}. {_incomplete_way_out(run_state, base, exc)} Nothing was undone."
        ) from exc
    try:
        note = runs.close_note_for(run_id, close_kwargs["result"], mirror, close_kwargs.get("close_note"))
        runs.mirror_closed_run(provider, run_state, mirror, note, close_kwargs.get("tick_acceptance", False))
    except runs.WorkItemMirrorError as exc:
        raise runs.WorkItemMirrorError(
            f"{exc}. The run is closed on {branch} and {base!r}, and {base!r} is checked out now."
        ) from exc
    return closed


def _incomplete_way_out(run_state, base, failure):
    if isinstance(failure, BaseCopyUnloadableError):
        return _unloadable_base_copy_way_out(run_state, base)
    finish = f"Finish by hand: `git checkout {base}` (if not already there), then `ccpr runs abandon {run_state.run} --reason <why>` on {base!r}"
    if run_state.work_item is None:
        return f"{finish}; nothing more is needed if its copy of the run file is already closed."
    return (
        f"The work item {run_state.work_item} is not reset yet. {finish}, which also resets the work item; "
        f"if its copy of the run file is already closed, run `ccpr item set {run_state.work_item} --state open` "
        "instead (only if the item is still in-progress)."
    )


def _unloadable_base_copy_way_out(run_state, base):
    start = f"The run file on {base!r} does not load. Finish by hand: `git checkout {base}` (if not already there), "
    abandon = f"`ccpr runs abandon {run_state.run} --reason <why>` on {base!r} (removes the broken copy)"
    if run_state.work_item is None:
        return f"{start}then {abandon}."
    return f"{start}{abandon}, then `ccpr item set {run_state.work_item} --state open` (only if the item is still in-progress)."


def _close_on_base(project_root, run_id, closed, close_kwargs):
    try:
        on_base = runs.load_run(project_root, run_id)
    except runs.RunNotFoundError:
        return dataclasses.replace(closed, skipped=SKIPPED_NO_RUN_FILE)
    except runs.RunFileError as exc:
        raise BaseCopyUnloadableError(str(exc)) from exc
    if on_base.status != "open":
        return dataclasses.replace(closed, skipped=SKIPPED_ALREADY_CLOSED)
    runs.close(project_root, run_id, **close_kwargs)
    return closed


def _recreate_base_hint(project_root, run_state, base):
    """How to get a missing `base` back: where the sprint started if the sprint branch's history
    or the creation entry of its own reflog still shows it; otherwise where to look in that reflog.
    """
    branch = gitops.sprint_branch(run_state.sprint)
    start = _sprint_start_parent(project_root, run_state) or _sprint_start_from_reflog(project_root, branch)
    if start is None:
        return (
            f"recreate it from the reflog of the sprint branch: run `git reflog show {branch}`, "
            f"find the line '{_CREATION_ENTRY_SUBJECT}', then `git branch {base} <sha of that line>`, "
            "then run this again; if that line is gone, see the handbook, ending-a-run 3.2.3"
        )
    return f"recreate it where the sprint started (git branch {base} {start}), then run this again"


_CREATION_ENTRY_SUBJECT = "branch: Created from HEAD"


def _sprint_start_from_reflog(project_root, branch):
    """The tip of the base branch when `sprint start` created `branch`, from the creation entry
    of the branch's own reflog, or `None` if that entry is gone or the reflog cannot be read.
    Only the exact subject `git checkout -b` writes counts: a branch recreated by hand at a sha
    writes `branch: Created from <sha>`, which would name the sprint tip. A later switch or
    squash cannot change the sha of the creation entry. A branch recreated by hand with
    `git checkout -b` carries the same line with whatever HEAD was then.
    """
    try:
        reflog = gitops.run(project_root, ["reflog", "show", "--format=%H%x1f%gs", f"refs/heads/{branch}"])
    except EngineError:
        return None
    shas = [
        sha
        for sha, _, entry in (line.partition("\x1f") for line in reflog.splitlines())
        if entry == _CREATION_ENTRY_SUBJECT
    ]
    return shas[-1] if shas else None


def _sprint_start_parent(project_root, run_state):
    """The commit `sprint start` branched the sprint branch from, or `None` if the
    sprint branch no longer shows the commit that recorded the sprint.
    """
    subject = f"chore(ccpr): {run_state.run} sprint"
    try:
        log = gitops.run(
            project_root, ["log", "--first-parent", "-F", f"--grep={subject}", "--format=%H%x1f%B%x1e", "HEAD"]
        )
        for entry in log.split("\x1e"):
            sha, _, message = entry.strip().partition("\x1f")
            lines = message.splitlines()
            if lines[:1] == [subject] and f"sprint: {run_state.sprint}" in lines:
                return gitops.run(project_root, ["rev-parse", f"{sha}^"])
    except EngineError:
        return None
    return None


def _merge_sprint_into_base(project_root, run_id, decision_id, branch, base, sprint):
    """Check out `base` and merge `branch` into it (`--no-ff`). A failure says what
    state the repo is in and how to finish by hand; nothing is undone.
    """
    message = f"chore(ccpr): {run_id} merge {branch}\n\nsprint: {sprint}\ninto: {base}"
    action = "checking out"
    try:
        gitops.check_out(project_root, base)
        action = "merging"
        gitops.merge_no_ff(project_root, branch, message)
    except EngineError as exc:
        now = gitops.current_branch(project_root)
        raise SprintMergeIncompleteError(
            f"decision {decision_id} is recorded on {branch}, but {action} {base!r} failed: {exc} -- "
            f"checked out now: {now!r}. Finish by hand: `git checkout {base}` (if not already there), then "
            f"`git merge --no-ff refs/heads/{branch}`; if a merge is in progress, `git merge --abort` first and repeat it. "
            "The decision stays recorded, nothing was undone."
        ) from exc


def record_repeat_decision(resolution, project_root, run_id, decision, option):
    """Record the human's choice on an open `repeat` decision in one `decision` commit and return the updated
    `RunState`; the merge, if any, is the caller's (`gate.decide()` for a sprint in its worktree).
    `discard-sprint` of a sprint in its worktree starts the same iteration again (`_fresh_phase_state`): the
    sprint's steps and gate are thrown away with it.
    """
    resolved, _entry, run_state = _load_open(resolution, project_root, run_id)
    return _record_repeat_decision(resolved, project_root, run_id, run_state, decision, option)


def _record_repeat_decision(resolved, project_root, run_id, run_state, decision, option):
    decision_id = decision.id
    decided = dataclasses.replace(decision, state="decided", choice=option)
    new_decisions = [decided if d.id == decision_id else d for d in run_state.decisions]

    if option == DISCARD_SPRINT and run_state.sprint_worktree:
        entry = current_entry(resolved, run_state)
        return runs.update(
            project_root,
            run_id,
            "decision",
            f"decision: {decision_id} -> {option}\niteration: {run_state.iteration}",
            decisions=new_decisions,
            **_fresh_phase_state(project_root, run_state, entry, run_state.iteration),
        )

    if option == DISCARD_SPRINT:
        return runs.update(
            project_root, run_id, "decision", f"decision: {decision_id} -> {option}", decisions=new_decisions
        )

    if option == "next-iteration":
        next_iteration = run_state.iteration + 1
        entry = current_entry(resolved, run_state)
        return runs.update(
            project_root,
            run_id,
            "decision",
            f"decision: {decision_id} -> {option}\niteration: {next_iteration}",
            decisions=new_decisions,
            **_fresh_phase_state(project_root, run_state, entry, next_iteration),
        )

    # Only `phase-complete` is left: `discard-sprint` and `next-iteration` returned above.
    next_entry = _next_entry(resolved, run_state.phase)
    if next_entry is None:
        # Final phase: renew the attempt budget for the DoD gate, as in `gate_passed()`.
        return runs.update(
            project_root,
            run_id,
            "decision",
            f"decision: {decision_id} -> {option} (final phase)",
            decisions=new_decisions,
            gate_attempts=0,
            sprint=None,
            sprint_base=None,
            sprint_worktree=False,
            worktree_iteration_content_base=None,
        )

    return runs.update(
        project_root,
        run_id,
        "decision",
        f"decision: {decision_id} -> {option}\nphase: {run_state.phase} -> {next_entry.use}",
        decisions=new_decisions,
        phase=next_entry.use,
        **_fresh_phase_state(project_root, run_state, next_entry, 0),
    )
