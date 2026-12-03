"""Per-run state file schema.

Written only by the engine; the frontmatter below is the machine part,
the Markdown body is empty at start and carried over unchanged.
"""

from dataclasses import dataclass, field
from typing import Literal

from ..versioning import invalid_version_reason


@dataclass
class Decision:
    """An open question the engine or a human needs to resolve."""

    id: str  # decision id, unique within this run (see `RunState.new_decision_id()`)
    question: str  # the question being decided
    options: list[str]  # at least two choices
    state: Literal["open", "decided"]
    # What raised it: another iteration of a repeating phase, or a failed phase / DoD gate.
    kind: Literal["repeat", "phase-gate", "dod-gate"]
    choice: str | None = None  # required iff state == "decided"

    def validate(self):
        errors = []
        if len(self.options) < 2:
            errors.append("options: must have at least two entries")
        if self.state == "decided":
            if self.choice is None:
                errors.append("choice: required when state is 'decided'")
            elif self.choice not in self.options:
                errors.append(f"choice: {self.choice!r} is not one of 'options'")
        elif self.choice is not None:
            errors.append("choice: must not be set unless state is 'decided'")
        return errors


@dataclass
class EntryDeclaration:
    """A `start()` that begins later than the recipe's first phase.

    Always paired with a human-supplied reason -- the engine never
    infers *why* a run skips its earlier phases, it only records the
    declaration so the fact is visible in the run's history.
    """

    phase: str  # phase id this run starts at; must be a phase boundary in the recipe
    reason: str  # why this run does not start at the recipe's first phase/iteration
    declared_done: list[str]  # phase ids treated as already complete when this run began
    iteration: int = 0  # starting iteration, for a repeating phase (the counter continues from here)

    def validate(self):
        errors = []
        if not self.reason.strip():
            errors.append("reason: must not be empty")
        if self.iteration < 0:
            errors.append(f"iteration: must be >= 0, got {self.iteration}")
        return errors


@dataclass
class LastGate:
    """The most recent gate verdict recorded for this run, written only
    by `ccpr.engine.gate.record()`.
    """

    verdict: Literal["passed", "failed", "passed_with_conditions"]
    attempt: int  # the attempt number this verdict was reached on
    failed: list[str]  # criterion ids that failed or errored; empty when passed
    at: str  # ISO 8601 timestamp (with UTC offset) the verdict was recorded
    phase: str | None = None  # the phase the verdict was reached in; None in run files written before it was recorded
    iteration: int | None = None  # that phase's iteration; None likewise


@dataclass
class ReadOnlyBaseline:
    """Git state recorded when a `read_only` phase begins, so its gate
    can detect whether anything changed during the phase.

    Compares content, not commit identity: `tree` is a git tree object
    hash of the project's working tree outside `.ccpr-state/` (tracked
    + untracked files, ignored files excluded), not `HEAD`. A failed
    gate verdict commits the run file (touching only `.ccpr-state/`),
    which moves `HEAD` without the working tree changing; such a
    commit never changes this hash, so a retry after a legitimate
    failure is not rejected on a clean tree.
    """

    phase: str  # phase id this baseline was recorded for
    tree: str  # git tree hash of the project outside .ccpr-state/ at phase start

    _removed_fields = {
        "head": (
            "removed -- the read-only baseline now compares a content tree hash "
            "('tree') instead of a HEAD commit SHA, since HEAD can move (a gate-fail commit "
            "touching only .ccpr-state/) without the working tree actually changing"
        ),
        "status_hash": (
            "removed -- the read-only baseline now compares a single content tree "
            "hash ('tree') covering the whole working tree, instead of hashing 'git status' "
            "porcelain entries (which missed further edits to a file already modified when "
            "the phase began)"
        ),
    }


@dataclass
class CommandPass:
    """A command criterion that passed in one of this run's passed phase gates, recorded so a later
    definition-of-done run of the same command can be skipped (`skip_unchanged_commands`).
    """

    command: str  # the command line that ran
    tree: str  # git tree hash of the content the command ran on (see `ccpr.engine.commandskip`)
    commit: str  # the commit the command ran on
    phase: str  # the phase whose gate it passed in
    attempt: int  # the gate attempt it passed on


@dataclass
class RunState:
    """Where a run currently stands within its recipe."""

    run: str  # run id
    status: Literal["open", "closed"]  # whether this run is still active
    recipe: str  # recipe id this run follows
    recipe_version: int  # recipe version this run was started under
    phase: str  # current phase id
    iteration: int  # 0-based iteration count within the current phase
    gate_attempts: int  # number of gate attempts made in the current phase
    decisions: list[Decision]  # open/decided questions for this run
    ccpr_version: str | None = None  # PEP 440 ccpr version the run was started under
    ccpr_ref: str | None = None  # legacy: ccpr git ref a run file written before `ccpr_version` carries
    work_item: str | None = None  # external work-item reference, if any
    milestone: str | None = None  # external milestone reference, if any
    # Name of the sprint started for the current iteration of a `repeat: per-sprint`
    # phase (`ccpr sprint start`); reset when a new iteration or phase begins.
    sprint: str | None = None
    # The branch that was checked out when `ccpr sprint start` created the sprint
    # branch `sprint/<sprint>`; reset together with `sprint`.
    sprint_base: str | None = None
    # True while the sprint branch `sprint/<sprint>` lives in the run's own sprint worktree (the main checkout
    # stays on the base branch); reset together with `sprint` and left out of the run file while False, since
    # older loaders reject unknown fields. A run with `sprint_base` and without it keeps its sprint branch
    # checked out in the main checkout.
    sprint_worktree: bool = False
    # Work-item ids recorded by `pass-with-conditions` decisions: every id
    # linked with `--item`. The item's own tracker state is what "done" means; the
    # gate never re-checks them. See docs/adr/0002-work-items-and-conditional-gate-passes.md.
    deferred_items: list[str] = field(default_factory=list)
    steps_done: list[str] = field(default_factory=list)  # step ids completed in the current phase/iteration
    outcome: str | None = None  # outcome name recorded for the current phase/iteration, if it declares any
    gate_passed: bool = False  # whether the current phase/iteration's gate has passed
    entry: EntryDeclaration | None = None  # mid-flow start declaration, if this run didn't begin at phase 1
    last_gate: LastGate | None = None  # the most recent gate verdict recorded for this run
    read_only_baseline: ReadOnlyBaseline | None = None  # git baseline for the current read_only phase, if any
    # Project git HEAD sha recorded when the current phase/iteration began
    # (runs.start(), or a flow.py transition into a new phase/iteration):
    # the last commit before the commit that enters the phase, which can be
    # an older engine write such as a bind; a review scoped to "this
    # iteration" diffs from here to HEAD.
    iteration_base: str | None = None
    # Project git HEAD sha recorded once, when the run started (never
    # reset, unlike iteration_base); a run-wide review diffs from here.
    # None for a run started in a repo with no commits yet.
    run_base: str | None = None
    # Git tree hash of the project's working tree (same content tree as the
    # read-only baseline) recorded at the same moments as `iteration_base` /
    # `run_base`. `unchanged` criteria compare against it, so an edit that was
    # already in the working tree when the phase or run began does not count as
    # a change made during it. None in a run file written before they existed:
    # the check then falls back to the commit base.
    iteration_content_base: str | None = None
    run_content_base: str | None = None
    # True when the run builds in its own git worktree (`worktree: true` in its recipe); the
    # field is left out of the run file while False, since older loaders reject unknown fields.
    worktree: bool = False
    # For a run in a worktree: the content tree hash of the worktree (same kind as the two content
    # bases above) recorded at the same moments. `unchanged` and `read-only` compare the worktree
    # against them; None for a run without a worktree and in a run file written before they existed,
    # which fails those checks closed. Left out of the run file while None.
    worktree_iteration_content_base: str | None = None
    worktree_run_content_base: str | None = None
    # Protected path -> the content ids (blob id, or `deleted`) that this run's passed phase gates accepted
    # as changes within `may_change`; other runs' `unchanged` checks do not count those contents as changed.
    # Left out of the run file while empty, since older loaders reject unknown fields.
    accepted_changes: dict[str, list[str]] = field(default_factory=dict)
    # Command name -> the latest pass of that command in a passed phase gate of this run. Left out of the
    # run file and of the JSON views while empty, since older loaders reject unknown fields.
    command_passes: dict[str, CommandPass] = field(default_factory=dict)

    # The old text/due `conditions` list is rejected hard, no migration
    # shim: `deferred_items` replaces it and the shapes don't convert.
    _removed_fields = {
        "step": "removed -- it was never set; a run file written before must be started again",
        "playbook": "renamed to 'recipe' -- a run file written before the rename must be started again",
        "playbook_version": "renamed to 'recipe_version' -- a run file written before the rename must be started again",
        "conditions": (
            "removed -- pass-with-conditions now records work-item ids "
            "(linked via --item) in 'deferred_items' instead of "
            "tracking text/due conditions on the run"
        ),
    }

    def validate(self):
        errors = []
        if self.ccpr_version is None and self.ccpr_ref is None:
            errors.append("ccpr_version: required (a run file written before it carries 'ccpr_ref' instead)")
        elif self.ccpr_version is not None and (reason := invalid_version_reason(self.ccpr_version)):
            errors.append(f"ccpr_version: {reason}")
        if self.iteration < 0:
            errors.append(f"iteration: must be >= 0, got {self.iteration}")
        if self.gate_attempts < 0:
            errors.append(f"gate_attempts: must be >= 0, got {self.gate_attempts}")
        ids = [decision.id for decision in self.decisions]
        for decision_id in sorted({i for i in ids if ids.count(i) > 1}):
            errors.append(f"decisions: id {decision_id!r} is not unique within the run")
        return errors

    def new_decision_id(self):
        """The id for the next decision. Decisions are only ever appended, so
        the running count is unique."""
        return f"decision-{len(self.decisions) + 1}"
