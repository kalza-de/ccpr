"""Gate judging: evaluating a phase's exit criteria (or a recipe's definition
of done) and recording the verdict.

- `evaluate()` runs every machine-checkable criterion and reports the rest
  (`review`, `manual`, an artifact without `path`) as `pending`. It never writes.
- `record()` acts on that evaluation (a judgement can never override a
  machine result), requires a `(passed, note)` judgement for every pending criterion,
  writes `last_gate`, then advances the run (`flow.gate_passed()` for a phase,
  `runs.close(..., "done")` for a DoD) or records the failure. The third
  consecutive failure opens a `Decision` instead.
- `decide()` resolves any open decision (a gate decision here, a repeat
  decision via `flow.record_repeat_decision()`).

A run with an open gate decision refuses `evaluate()`
(`GateDecisionPendingError`), as it does for any open decision. See docs/adr/0004-run-state-flow-and-gate-engine.md
and docs/adr/0002-work-items-and-conditional-gate-passes.md.
"""

from ..errors import EngineError
import dataclasses
import posixpath
import re
import shlex
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .. import saferead
from ..atomic import write_atomic
from ..schema import document
from ..schema.criteria import (
    ArtifactCriterion,
    CommandCriterion,
    InboxCriterion,
    LandedCriterion,
    ManualCriterion,
    ReviewCriterion,
    SprintBranchCriterion,
    UnchangedCriterion,
    WorkItemsCriterion,
)
from ..resolver import LOCAL_SOURCE_DIR, shipped_agent_names
from ..schema.document import Issue
from ..schema.frontmatter import FrontmatterError, extract_frontmatter
from ..schema.recipe import ID_PATTERN
from ..schema.regulatory import RegulatoryPack
from ..schema.run import Decision, LastGate
from ..schema.workitem import OPEN_STATES as _OPEN_WORKITEM_STATES
from ..text_safety import sanitize_for_terminal
from . import (
    artifact_paths,
    commandskip,
    flow,
    gitops,
    inbox,
    landing,
    legacy_outputs,
    readonly,
    runs,
    workitems,
    worktrees,
)
from .commandrun import DEFAULT_COMMAND_TIMEOUT_SECONDS, CommandNotRunError, run_command_line

_MAX_ARTIFACT_READ_SIZE = 1024 * 1024  # 1 MiB
_GATE_DECISION_OPTIONS = ("retry", "pass-with-conditions", "abort")
FAILURE_STREAK_FOR_DECISION = 3
_FULL_SHA_RE = re.compile(r"[0-9a-f]{40}\Z")
_SHORT_SHA = 7

# A trailing '#' sequence closes the heading only after whitespace (CommonMark):
# "# C#" has text "C#", "# Auth #" has text "Auth".
_ATX_HEADING_RE = re.compile(r"^#{1,6}[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")
_FENCE_RE = re.compile(r"^(`{3,}|~{3,})")


class GateError(EngineError):
    """Base class for every error `ccpr.engine.gate` raises."""


class NotGateDueError(GateError):
    """No gate is due (`flow.next_action()` isn't `GateDue`/`DodDue`)."""


class MissingJudgementError(GateError):
    """A criterion is still pending after the machine checks and has no judgement."""


class UnknownRegulatoryPackError(GateError):
    """A `regulatory` pack named in `ccpr.config.yml` is missing or invalid."""


class GateDecisionPendingError(GateError):
    """The run has an open decision (a failed gate's, or a repeat decision); resolve it via `decide()` first."""


class WorkItemsUnavailableError(GateError):
    """A gate with a `workitems` criterion couldn't be evaluated because the
    provider is missing, misconfigured or unreachable.

    Raised out of `evaluate()` before anything is written: an
    unreachable tracker must never look like a failed attempt (no
    `gate_attempts` bump, no `last_gate`, no commit).
    """


class PassWithConditionsRequiresConditionsError(GateError):
    """`pass-with-conditions` needs at least one `--item`, else it
    would be indistinguishable from an ordinary pass.
    """


class PassWithConditionsClosesTheRunError(GateError):
    """`pass-with-conditions` on a phase whose recorded outcome targets
    `end:.../handoff:...` would close the run in the same call. Raised before
    anything is written; `abort` is the option for a run that is ending anyway.
    A DoD-scope `pass-with-conditions` always closes and is not guarded.
    """


class PassWithConditionsRunNotClosedError(GateError):
    """A DoD-scope `pass-with-conditions` committed its "gate-decision" commit
    (decision resolved, work items linked) but the following
    `runs.close()` failed (hook rejection, full disk, ...).

    The decision is `decided`, so this call can't be retried. The message names
    the items; recover with an ordinary gate retry and link them with `--item`
    if a new decision opens.
    """


class LinkedWorkItemNotOpenError(GateError):
    """A linked `--item` is in none of the open states (`OPEN_STATES`); a finished item
    would be misrepresented as outstanding follow-up work.
    """


@dataclass
class CriterionResult:
    """The outcome of judging one criterion, machine-checked or not."""

    id: str  # stable within the phase/dod scope, e.g. "exit[2]", "dod[0]", "regulatory:gdpr[1]", "read-only"
    type: str  # "artifact" | "command" | "review" | "manual" | "read-only" | "workitems" | "inbox" | "sprint-branch" | "unchanged" | "landed"
    status: str  # "pass" | "fail" | "error" | "pending"
    detail: str  # human-readable explanation (machine output, missing sections, a judge's note, ...)
    judge: str | None = None  # the agent (or None for "the human") expected to judge a pending criterion


@dataclass
class GateReport:
    """A gate's state: every criterion's result and the verdict (`None` while any
    is `pending`). JSON-serialisable via `dataclasses.asdict()`.
    """

    recipe: str
    phase: str  # the run's current phase id (also the scope for a DoD check -- the recipe's last phase)
    scope: str  # "phase" | "dod"
    attempt: int  # this gate's attempt number (1-based)
    criteria: list  # list[CriterionResult]
    verdict: str | None  # "passed" | "failed" | None (undetermined while any criterion is pending)
    inbox: dict  # ccpr.engine.inbox.counts()'s {"open": n, "high": n, "new": n, "incoming": n}, plus "unreadable", "invalid" and "stuck" when set
    # Whether this call closed the run (a passed DoD, or a passed phase gate with
    # an end:/handoff: outcome). Always False from evaluate().
    closed: bool = False
    result: str | None = None  # the close result ("done", an end: reason, or "handoff"), iff closed
    handoff: str | None = None  # the recommended follow-up recipe, iff closed by a handoff: outcome
    worktree_close: dict | None = None  # what closing did to the worktree and branch, iff a worktree run was closed


@dataclass
class DecideOutcome:
    """`decide()`'s result.

    `run_state` is the updated `RunState` for `retry` and a repeat decision, or
    `None` for `abort` and `pass-with-conditions` (the caller re-reads the run
    file to tell a closed run from an advanced phase).
    """

    run_state: object  # ccpr.schema.run.RunState | None
    discarded: object = None  # ccpr.engine.flow.SprintDiscard, iff the option was `discard-sprint`
    worktree_close: dict | None = (
        None  # as `GateReport.worktree_close`, iff `abort` or `pass-with-conditions` closed it
    )


# ---------------------------------------------------------------------------
# scope: what's due, and what this run's open gate decision (if any) is
# ---------------------------------------------------------------------------


def _scope(resolution, project_root, run_id):
    run_state = runs.load_run(project_root, run_id)
    if run_state.status != "open":
        raise runs.RunNotOpenError(f"run {run_id!r} is not open")
    resolved = resolution.recipe(run_state.recipe)
    if resolved is None:
        raise NotGateDueError(f"unknown recipe {run_state.recipe!r} for run {run_id!r}")

    action = flow.next_action(resolved, run_state)
    if isinstance(action, flow.DecisionPending):
        raise GateDecisionPendingError(
            f"run {run_id!r} has an open decision ({action.decision.id!r}); resolve it via `ccpr decide` first"
        )
    if isinstance(action, flow.GateDue):
        entry = resolved.entry(run_state.phase)
        return resolved, run_state, "phase", entry
    if isinstance(action, flow.DodDue):
        return resolved, run_state, "dod", None
    raise NotGateDueError(f"run {run_id!r} has no gate due right now (next action is {type(action).__name__})")


# ---------------------------------------------------------------------------
# per-criterion-type evaluation
# ---------------------------------------------------------------------------


def _extract_headings(text):
    headings = set()
    in_fence = False
    for line in text.split("\n"):
        if _FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = _ATX_HEADING_RE.match(line)
        if match:
            headings.add(match.group(1).strip().casefold())
    return headings


def _stale_paths(project_root, reviewed_head, report_path, target="HEAD"):
    """The paths changed in `reviewed_head..target` that do not keep a report
    fresh, or `None` if `reviewed_head` is not an ancestor of `target` (unknown
    commit included). Only engine state (`.ccpr-state/`) and the report file
    itself may change without invalidating the review.
    """
    if not gitops.is_ancestor(project_root, reviewed_head, target):
        return None
    report = posixpath.normpath(report_path)
    return [
        path
        for path in gitops.changed_paths(project_root, reviewed_head, target)
        if path != report and not path.startswith(".ccpr-state/")
    ]


def _fresh_head_target(run_state):
    """`(ref, label)` of what a report's `reviewed_head` must be current against: the project's HEAD,
    or for a run in a worktree the tip of its branch (`worktrees.run_branch`: the run branch, or the sprint
    branch while the sprint worktree exists), where the reviewed code lives.
    """
    branch = None if run_state is None else worktrees.run_branch(run_state)
    if branch is None:
        return "HEAD", "the project's HEAD"
    kind = "run" if run_state.worktree else "sprint"
    return f"refs/heads/{branch}", f"the {kind} branch {branch}"


def _check_fresh_head(text, project_root, report_path, run_state=None):
    """`None` if `text`'s frontmatter has a `reviewed_head` that is still
    current, else the reason it isn't. `reviewed_head` must be a full sha
    (`_FULL_SHA_RE` rejects an abbreviated value). It is current if it equals
    the target (`_fresh_head_target`: HEAD, or the branch of a run's worktree), or is
    an ancestor of it and every path changed since is under
    `.ccpr-state/` or is the report itself (`report_path`, repo-relative) --
    a failed gate attempt commits engine state, and the report may be
    committed after its review.
    """
    try:
        fm = extract_frontmatter(text)
    except FrontmatterError:
        return "fresh_head: true requires YAML frontmatter with a 'reviewed_head' field, but none was found"

    try:
        data = document.safe_load_yaml(fm.text)
    except document.YamlParseError as exc:
        return f"fresh_head: true requires valid YAML frontmatter: {exc}"

    reviewed_head = data.get("reviewed_head") if isinstance(data, dict) else None
    if not isinstance(reviewed_head, str) or not reviewed_head:
        return "fresh_head: true requires a 'reviewed_head' field in the artifact's frontmatter"

    if not _FULL_SHA_RE.fullmatch(reviewed_head):
        return (
            f"fresh_head: 'reviewed_head' ({reviewed_head!r}) must be the full 40-character commit sha, "
            "not a short/partial one"
        )

    target, label = _fresh_head_target(run_state)
    if target != "HEAD" and not gitops.branch_exists(project_root, target.removeprefix("refs/heads/")):
        return f"fresh_head: {label} does not exist, so the review cannot be compared with it"
    current_head = gitops.run(project_root, ["rev-parse", target])
    if reviewed_head == current_head:
        return None
    stale = _stale_paths(project_root, reviewed_head, report_path, target)
    if stale is None:
        return (
            f"stale review: reviewed_head {reviewed_head[:12]} is not a commit in the history of "
            f"{label} {current_head[:12]} -- re-review needed"
        )
    if stale:
        shown = ", ".join(sanitize_for_terminal(p) for p in stale[:5])
        return (
            f"stale review: reviewed_head is {reviewed_head[:12]}, but {label} is now "
            f"{current_head[:12]} and {shown} changed since -- re-review needed"
        )
    return None


def _evaluate_artifact(criterion_id, criterion, project_root, fallback_judge, run_state=None, recipe_outputs=()):
    if criterion.path is None:
        # No path: a free-form `check`, judged via the phase's gate_by.
        detail = criterion.check or "no path given; not machine-checkable"
        return CriterionResult(criterion_id, "artifact", "pending", detail=detail, judge=fallback_judge)

    display_path = artifact_paths.substitute_placeholders(criterion.path, run_state)

    legacy_message = legacy_outputs.legacy_outputs_message(project_root, [display_path, *recipe_outputs])
    if legacy_message is not None:
        return CriterionResult(criterion_id, "artifact", "error", detail=legacy_message)

    full_path, escape_issue = artifact_paths.resolve_project_path(project_root, display_path)
    if escape_issue:
        return CriterionResult(criterion_id, "artifact", "error", detail=escape_issue)

    read_content = bool(criterion.sections) or criterion.fresh_head
    try:
        if read_content:
            text = saferead.read_text(full_path, _MAX_ARTIFACT_READ_SIZE)
        else:
            saferead.ensure_regular_file(full_path)
            text = None
    except saferead.UnsafeFileReadError as exc:
        if exc.missing:
            return CriterionResult(criterion_id, "artifact", "fail", detail=f"{display_path}: file not found")
        return CriterionResult(criterion_id, "artifact", "error", detail=f"{display_path}: could not read: {exc}")

    if criterion.fresh_head:
        freshness_issue = _check_fresh_head(text, project_root, display_path, run_state)
        if freshness_issue is not None:
            return CriterionResult(criterion_id, "artifact", "fail", detail=f"{display_path}: {freshness_issue}")

    if not criterion.sections:
        return CriterionResult(criterion_id, "artifact", "pass", detail=f"{display_path}: exists")

    headings = _extract_headings(text)
    missing = [section for section in criterion.sections if section.strip().casefold() not in headings]
    if missing:
        return CriterionResult(
            criterion_id, "artifact", "fail", detail=f"{display_path}: missing section(s) {missing!r}"
        )
    return CriterionResult(criterion_id, "artifact", "pass", detail=f"{display_path}: all sections present")


def _command_root(project_root, run_state):
    """Where a command criterion runs: the run's worktree (its own, or its sprint's) for a run in one, else the
    project. The configuration is read from the main checkout either way.
    """
    checkout = None if run_state is None else worktrees.run_checkout(project_root, run_state)
    return project_root if checkout is None else checkout.path


_LOG_NAME_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def _keep_full_output(project_root, run_id, criterion_id, output):
    """Write `output` to the criterion's local-only log under the git common dir and return its path."""
    directory = gitops.common_dir(project_root) / "ccpr" / "gate"
    if run_id is not None:
        directory = directory / run_id
    path = directory / (_LOG_NAME_UNSAFE.sub("_", criterion_id) + ".log")
    write_atomic(path, output, mode=0o600)
    return path


def _evaluate_command(criterion_id, criterion, project_root, config, *, main_root=None, run_id=None):
    commands = (config.commands or {}) if config is not None else {}
    command_str = commands.get(criterion.run)
    if command_str is None:
        return CriterionResult(
            criterion_id,
            "command",
            "error",
            detail=f"unknown command {criterion.run!r} (no matching config entry)",
        )

    try:
        outcome = run_command_line(command_str, project_root, DEFAULT_COMMAND_TIMEOUT_SECONDS)
    except CommandNotRunError as exc:
        # No exit code (unparsable, empty, not startable, timed out): a check that didn't run, not a failure.
        return CriterionResult(criterion_id, "command", "error", detail=f"{criterion.run}: {exc}")

    status = "pass" if outcome.returncode == 0 else "fail"
    try:
        kept = f"full output: {_keep_full_output(main_root or project_root, run_id, criterion_id, outcome.output)}"
    except (OSError, gitops.GitError) as exc:
        kept = f"full output not kept: {exc}"
    detail = f"exit {outcome.returncode}\n{kept}" + (f"\n{outcome.output_tail}" if outcome.output_tail else "")
    return CriterionResult(criterion_id, "command", status, detail=detail)


def _evaluate_criterion(
    criterion_id,
    criterion,
    project_root,
    config,
    fallback_judge,
    team=None,
    run_state=None,
    workitems_provider=None,
    scope=None,
    entry=None,
    recipe_outputs=(),
):
    if isinstance(criterion, ArtifactCriterion):
        return _evaluate_artifact(
            criterion_id, criterion, project_root, fallback_judge, run_state=run_state, recipe_outputs=recipe_outputs
        )
    if isinstance(criterion, CommandCriterion):
        return _evaluate_command(
            criterion_id,
            criterion,
            _command_root(project_root, run_state),
            config,
            main_root=project_root,
            run_id=None if run_state is None else run_state.run,
        )
    if isinstance(criterion, WorkItemsCriterion):
        return _evaluate_workitems(criterion_id, criterion, run_state, workitems_provider, scope)
    if isinstance(criterion, InboxCriterion):
        return _evaluate_inbox(criterion_id, project_root)
    if isinstance(criterion, SprintBranchCriterion):
        return _evaluate_sprint_branch(criterion_id, project_root, run_state, entry)
    if isinstance(criterion, LandedCriterion):
        return _evaluate_landed(criterion_id, project_root, run_state)
    if isinstance(criterion, UnchangedCriterion):
        main_base, worktree_base = _unchanged_bases(run_state, scope)
        return _evaluate_unchanged_in_trees(
            run_state, criterion_id, "unchanged", main_base, worktree_base, criterion.paths, project_root
        )
    if isinstance(criterion, ReviewCriterion):
        if team is not None and not criterion.fresh and criterion.by in team:
            # The resolver's "judge not on the team it grades" check cannot see
            # regulatory pack criteria, so it is made here.
            detail = f"review judge {criterion.by!r} must not be a member of the effective team unless fresh: true"
            return CriterionResult(criterion_id, "review", "error", detail=detail)
        return CriterionResult(criterion_id, "review", "pending", detail=criterion.check, judge=criterion.by)
    if isinstance(criterion, ManualCriterion):
        return CriterionResult(criterion_id, "manual", "pending", detail=criterion.check, judge=fallback_judge)
    raise TypeError(f"unsupported criterion type: {criterion!r}")  # pragma: no cover -- exhaustive union


_MAX_CHANGED_PATHS_SHOWN = 10


def _accepted_by_other_runs(project_root, run_state):
    """`{path: content ids}` that other runs' passed phase gates accepted (`RunState.accepted_changes`),
    open and closed runs alike, the checking run's own file skipped. A run file that does not load
    contributes nothing, so what it accepted still counts as changed.
    """
    accepted = {}
    for other in runs._scan_runs(project_root).runs:
        if other.run == run_state.run:
            continue
        for path, ids in other.accepted_changes.items():
            accepted.setdefault(path, set()).update(ids)
    return accepted


def _evaluate_unchanged(
    criterion_id, criterion_type, base, paths, project_root, excluding=(), merged_from=None, accepted_by_others=None
):
    """Pass when nothing under `paths` differs from `base`, a commit or tree
    hash, other than what equals `merged_from` (see `readonly.changed_paths`); `fail` names the changed
    paths; `error` when there is no base or git cannot do the comparison.

    For an `unchanged` criterion `ccpr.config.yml` does not count when it differs only in `ccpr_version`
    (see `readonly.config_pin_only_ids`).

    `accepted_by_others`, if given, is a function returning what other runs accepted (see
    `_accepted_by_other_runs()`); a changed path whose current content id is one of those does not count.
    """
    if not base:
        return CriterionResult(
            criterion_id, criterion_type, "error", detail="no base recorded for this phase to compare against"
        )
    try:
        changed = readonly.changed_path_ids(project_root, base, paths, excluding=excluding, merged_from=merged_from)
        if changed and criterion_type == "unchanged":
            pinned = readonly.config_pin_only_ids(project_root, base, changed)
            changed = {path: id_ for path, id_ in changed.items() if path not in pinned}
        if changed and accepted_by_others is not None:
            accepted = accepted_by_others()
            changed = {path: id_ for path, id_ in changed.items() if id_ not in accepted.get(path, ())}
        changed = sorted(changed)
    except Exception as exc:  # any failure to compute the paths must fail closed, never pass
        detail = "cannot compare against the phase's base: " + sanitize_for_terminal(str(exc))
        return CriterionResult(criterion_id, criterion_type, "error", detail=detail)
    if not changed:
        return CriterionResult(criterion_id, criterion_type, "pass", detail="unchanged since the phase began")
    shown = [sanitize_for_terminal(path) for path in changed[:_MAX_CHANGED_PATHS_SHOWN]]
    more = len(changed) - len(shown)
    detail = "changed since the phase began: " + ", ".join(shown) + (f" (and {more} more)" if more else "")
    return CriterionResult(criterion_id, criterion_type, "fail", detail=detail)


_DEFAULT_UNCHANGED_ID = "unchanged"
DEFAULT_UNCHANGED_PATHS = readonly.DEFAULT_UNCHANGED_PATHS


def _unchanged_bases(run_state, scope):
    """What an `unchanged` check compares against, as `(main checkout, worktree)`: the content tree
    recorded when the phase (or, for the DoD, the run) began, so an edit already in the working tree
    then does not count. A run file written before the content bases existed falls back to the
    commit base for the main checkout; the worktree has no such fallback (`None`: no base).
    """
    if scope == "dod":
        return run_state.run_content_base or run_state.run_base, run_state.worktree_run_content_base
    return run_state.iteration_content_base or run_state.iteration_base, run_state.worktree_iteration_content_base


_MAIN_CHECKOUT = "main checkout"
_RUN_WORKTREE = "worktree"


def _evaluate_unchanged_in_trees(
    run_state,
    criterion_id,
    criterion_type,
    main_base,
    worktree_base,
    paths,
    project_root,
    excluding=(),
    worktree_merged_from=None,
    use_accepted_changes=True,
):
    """`_evaluate_unchanged()` for the main checkout and, for a run in a worktree, the worktree as
    well (each against its own base), as one result: `pass` when both pass, `error` when either
    could not be compared, else `fail`. A run in a worktree names the tree in front of each
    detail that is not a pass; a run without one gets the main checkout's result as it is.
    What other runs' passed gates accepted does not count as changed (`use_accepted_changes`), in both trees.
    """

    def accepted_by_others():
        return _accepted_by_other_runs(project_root, run_state)

    accepted = accepted_by_others if use_accepted_changes else None
    in_main = _evaluate_unchanged(
        criterion_id, criterion_type, main_base, paths, project_root, excluding, accepted_by_others=accepted
    )
    checkout = worktrees.run_checkout(project_root, run_state)
    if checkout is None:
        return in_main
    in_worktree = _evaluate_unchanged(
        criterion_id,
        criterion_type,
        worktree_base,
        paths,
        checkout.path,
        excluding,
        worktree_merged_from,
        accepted_by_others=accepted,
    )
    not_passed = [
        (tree, r) for tree, r in ((_MAIN_CHECKOUT, in_main), (_RUN_WORKTREE, in_worktree)) if r.status != "pass"
    ]
    if not not_passed:
        return in_main
    status = "error" if any(r.status == "error" for _tree, r in not_passed) else "fail"
    detail = "; ".join(f"{tree}: {r.detail}" for tree, r in not_passed)
    return CriterionResult(criterion_id, criterion_type, status, detail=detail)


def _evaluate_default_unchanged(run_state, entry, project_root):
    """The default `unchanged` check. In the worktree a protected path whose content is the integration branch's
    is not a change once the run branch has all the integration branch's changes: that is what the landing
    merge brings in, and a change of the run's own is refused by `landed`.
    """
    main_base, worktree_base = _unchanged_bases(run_state, "phase")
    in_a_worktree = worktrees.run_checkout(project_root, run_state) is not None
    merged_from = landing.brought_in_integration(project_root, run_state) if in_a_worktree else None
    return _evaluate_unchanged_in_trees(
        run_state,
        _DEFAULT_UNCHANGED_ID,
        "unchanged",
        main_base,
        worktree_base,
        DEFAULT_UNCHANGED_PATHS,
        project_root,
        excluding=entry.manifest.may_change,
        worktree_merged_from=merged_from,
    )


def _evaluate_read_only(run_state, project_root):
    baseline = run_state.read_only_baseline
    if baseline is None or baseline.phase != run_state.phase:
        return CriterionResult(
            "read-only", "read-only", "error", detail="no read-only baseline recorded for this phase"
        )
    return _evaluate_unchanged_in_trees(
        run_state,
        "read-only",
        "read-only",
        baseline.tree,
        run_state.worktree_iteration_content_base,
        ["."],
        project_root,
        use_accepted_changes=False,
    )


# ---------------------------------------------------------------------------
# inbox criterion
# ---------------------------------------------------------------------------


def _evaluate_inbox(criterion_id, project_root):
    open_ids, incoming, unreadable, invalid, stuck = inbox.open_backlog(project_root)
    problems = []
    if unreadable:
        problems.append(f"cannot read {', '.join(unreadable)} -- repair it")
    if invalid:
        problems.append(f"{inbox.invalid_problem(invalid)}, then repair or delete it")
    if open_ids:
        problems.append(f"{len(open_ids)} open: {', '.join(open_ids)}")
    waiting_line = f"{incoming} waiting in incoming/ -- run `ccpr inbox ingest`" if incoming else None
    if message := inbox.incoming_message(waiting_line, stuck):
        problems.append(message)
    if problems:
        return CriterionResult(criterion_id, "inbox", "fail", detail="; ".join(problems))
    return CriterionResult(criterion_id, "inbox", "pass", detail="no open inbox entry, nothing waiting in incoming/")


def _evaluate_sprint_branch(criterion_id, project_root, run_state, entry=None):
    """Pass when the run's sprint is ready to go: for a sprint in its worktree, the worktree is on the sprint
    branch with no merge in progress and nothing uncommitted, and the base branch has no change outside
    `.ccpr-state/` and the paths the phase commits on it itself (`_phase_paths_on_the_base_branch`) that the
    sprint branch lacks. A sprint without a worktree (started in the main checkout) always fails. `fail` names
    what is wrong and the way out.
    """

    def fail(detail):
        return CriterionResult(criterion_id, "sprint-branch", "fail", detail=detail)

    if run_state.sprint is None:
        return fail("the run has no sprint for this iteration -- start one with `ccpr sprint start`")
    if run_state.sprint_worktree:
        return _evaluate_landed_sprint(criterion_id, project_root, run_state, entry)
    return fail(
        "the sprint was started in the main checkout, which ccpr no longer finishes -- "
        "end the run with `ccpr runs abandon`"
    )


def phase_paths_on_the_base_branch(entry, run_state):
    """The pathspecs a phase commits on the base branch itself while its sprint is built in a worktree: the
    documents it declares as `outputs` (`{run}`, `{phase}` and `{iteration}` expanded), what its manifest
    `may_change` and the agents' memory (`gitops.AGENT_MEMORY_DIR`, which a step commits there). A change there
    is not the base having moved in code (`landing.not_landed_reason`).
    """
    if entry is None:
        return ()
    declared = [*flow.phase_outputs(entry, run_state), *entry.manifest.may_change, gitops.AGENT_MEMORY_DIR]
    return tuple(dict.fromkeys(declared))


def _evaluate_landed_sprint(criterion_id, project_root, run_state, entry):
    """The `sprint-branch` result of a sprint in its worktree: `landing.not_landed_reason` with the phase's own
    paths left out; `error` when git cannot tell.
    """
    try:
        reason = landing.not_landed_reason(project_root, run_state, phase_paths_on_the_base_branch(entry, run_state))
    except Exception as exc:  # any failure to tell must fail closed, never pass
        detail = "cannot tell whether the sprint is landed: " + sanitize_for_terminal(str(exc))
        return CriterionResult(criterion_id, "sprint-branch", "error", detail=detail)
    if reason:
        return CriterionResult(criterion_id, "sprint-branch", "fail", detail=sanitize_for_terminal(reason))
    path = worktrees.run_worktree_path(project_root, run_state.run)
    branch = worktrees.run_branch(run_state)
    return CriterionResult(
        criterion_id,
        "sprint-branch",
        "pass",
        detail=(
            f"the sprint worktree {sanitize_for_terminal(str(path))} is on {sanitize_for_terminal(branch)}, it has "
            f"everything the base branch {sanitize_for_terminal(repr(run_state.sprint_base))} changed in code, no "
            "merge is in progress, nothing is uncommitted"
        ),
    )


def _evaluate_landed(criterion_id, project_root, run_state):
    """Pass when the run is ready to merge into the integration branch (`landing.not_landed_reason`);
    `fail` names what is not and the way out, `error` when git cannot tell. A run without a worktree has
    nothing to land and passes.
    """
    if not run_state.worktree:
        return CriterionResult(criterion_id, "landed", "pass", detail=landing.nothing_to_land_reason(run_state))
    try:
        reason = landing.not_landed_reason(project_root, run_state)
    except Exception as exc:  # any failure to tell must fail closed, never pass
        detail = "cannot tell whether the run is landed: " + sanitize_for_terminal(str(exc))
        return CriterionResult(criterion_id, "landed", "error", detail=detail)
    if reason:
        return CriterionResult(criterion_id, "landed", "fail", detail=sanitize_for_terminal(reason))
    return CriterionResult(
        criterion_id,
        "landed",
        "pass",
        detail="the integration branch is brought in, no merge is in progress, no protected path is changed",
    )


# ---------------------------------------------------------------------------
# workitems criterion
# ---------------------------------------------------------------------------
#
# `_OPEN_WORKITEM_STATES` is `ccpr.schema.workitem.OPEN_STATES`.


def _workitems_provider(project_root, config):
    """The health-checked provider a `workitems` criterion evaluates against.

    A missing config, an incomplete provider config or an unreachable one all mean
    "can't tell whether the criterion holds", so none may be recorded as a pass
    or fail: all raise `WorkItemsUnavailableError` (unlike
    `runs._work_items_provider()`, which keeps them as separate types).
    """
    if config is None:
        raise WorkItemsUnavailableError(
            "a 'workitems' criterion needs work_items configured in ccpr.config.yml, but no config was given"
        )
    try:
        return workitems.get_checked_provider(project_root, config.work_items)
    except workitems.ProviderUnavailableError as exc:
        raise WorkItemsUnavailableError(str(exc)) from exc


def _workitems_provider_if_needed(project_root, config, criteria):
    """`_workitems_provider()`, only when `criteria` has a `workitems` criterion,
    so other gates work with no provider configured.
    """
    if not any(isinstance(c, WorkItemsCriterion) for c in criteria):
        return None
    return _workitems_provider(project_root, config)


def _format_workitems(items):
    # Titles are tracker text: escaped here, so a detail row can never be
    # forged by a newline in one (see `ccpr.commands.render.criterion_line`).
    return ", ".join(
        f"{sanitize_for_terminal(item.fields.id)} ({sanitize_for_terminal(item.fields.title)})" for item in items
    )


def _resolve_epic(run_state, provider):
    """`(epic_item, None)` for the run's `work_item` (which must be an epic), or
    `(None, detail)`. A missing, unknown or non-epic item is a configuration
    problem, reported as an ordinary criterion failure rather than raised.
    """
    epic_id = run_state.work_item
    if epic_id is None:
        return None, "the run has no work item; this criterion requires the run's work_item to be an epic"
    try:
        item = provider.get_item(epic_id)
    except workitems.WorkItemNotFoundError:
        return None, f"work item {epic_id!r} not found"
    if item.fields.type != "epic":
        return None, f"work item {epic_id!r} is a {item.fields.type}, not an epic"
    return item, None


def _lookup_milestone(run_state, provider):
    """`(milestone, None)` for the run's milestone as the tracker lists it, or
    `(None, detail)`; one `list_milestones()` call.
    """
    name = run_state.milestone
    if not name:
        return None, "the run has no milestone; this criterion requires the run's milestone to be set"
    milestone = next((m for m in provider.list_milestones() if m.name == name), None)
    if milestone is None:
        return None, f"milestone {name!r} not found"
    return milestone, None


def _resolve_milestone(run_state, provider):
    """`(milestone_name, None)` for the run's milestone, or `(None, detail)`;
    same shape and reasoning as `_resolve_epic()`.
    """
    milestone, detail = _lookup_milestone(run_state, provider)
    if detail is not None:
        return None, detail
    return milestone.name, None


def _check_epic_done(criterion_id, run_state, provider, scope):  # noqa: ARG001 -- uniform _WORKITEMS_CHECKS signature
    epic, detail = _resolve_epic(run_state, provider)
    if detail is not None:
        return CriterionResult(criterion_id, "workitems", "fail", detail=detail)

    open_items = [i for i in provider.list_items(epic=epic.fields.id) if i.fields.state in _OPEN_WORKITEM_STATES]
    if open_items:
        return CriterionResult(
            criterion_id,
            "workitems",
            "fail",
            detail=f"epic {epic.fields.id}: still open: {_format_workitems(open_items)}",
        )
    return CriterionResult(criterion_id, "workitems", "pass", detail=f"epic {epic.fields.id}: no open items")


def _check_milestone_done(criterion_id, run_state, provider, scope):
    """`pass` iff no *other* item under the run's milestone is still open.

    At DoD scope the run's own `work_item` is excluded: `runs.start()` mirrored
    it to `in-progress`, and this DoD's own passed-verdict mirror is what closes
    it -- after this criterion, so without the exclusion a `milestone-done` DoD
    on the run's own item could never pass. A phase-scope criterion gets no
    exclusion: a phase gate passing never closes the item.
    """
    milestone, detail = _resolve_milestone(run_state, provider)
    if detail is not None:
        return CriterionResult(criterion_id, "workitems", "fail", detail=detail)

    exclude = run_state.work_item if scope == "dod" else None
    open_items = [
        i
        for i in provider.list_items(milestone=milestone)
        if i.fields.state in _OPEN_WORKITEM_STATES and i.fields.id != exclude
    ]
    if open_items:
        return CriterionResult(
            criterion_id,
            "workitems",
            "fail",
            detail=f"milestone {milestone!r}: still open: {_format_workitems(open_items)}",
        )
    return CriterionResult(criterion_id, "workitems", "pass", detail=f"milestone {milestone!r}: no open items")


def _check_milestone_released(criterion_id, run_state, provider, scope):  # noqa: ARG001 -- uniform _WORKITEMS_CHECKS signature
    """`pass` iff the run's milestone is marked released in the tracker."""
    milestone, detail = _lookup_milestone(run_state, provider)
    if detail is not None:
        return CriterionResult(criterion_id, "workitems", "fail", detail=detail)

    if not milestone.released:
        return CriterionResult(
            criterion_id, "workitems", "fail", detail=f"milestone {milestone.name!r}: not released yet"
        )
    return CriterionResult(criterion_id, "workitems", "pass", detail=f"milestone {milestone.name!r}: released")


def _check_milestone_exists(criterion_id, run_state, provider, scope):  # noqa: ARG001 -- uniform _WORKITEMS_CHECKS signature
    milestones = provider.list_milestones()
    if not milestones:
        return CriterionResult(criterion_id, "workitems", "fail", detail="no milestones exist yet")
    return CriterionResult(criterion_id, "workitems", "pass", detail=f"{len(milestones)} milestone(s) exist")


def _check_epic_planned(criterion_id, run_state, provider, scope):  # noqa: ARG001 -- uniform _WORKITEMS_CHECKS signature
    epic, detail = _resolve_epic(run_state, provider)
    if detail is not None:
        return CriterionResult(criterion_id, "workitems", "fail", detail=detail)

    items = provider.list_items(epic=epic.fields.id)
    if not items:
        # An empty epic has had no planning: fail rather than pass vacuously.
        return CriterionResult(
            criterion_id, "workitems", "fail", detail=f"epic {epic.fields.id}: nothing planned (no items yet)"
        )

    # A `wont-do` child needs no milestone; a `done` one still does (it was planned).
    plannable = [i for i in items if i.fields.state != "wont-do"]
    unplanned = [i for i in plannable if i.fields.milestone is None]
    if unplanned:
        return CriterionResult(
            criterion_id,
            "workitems",
            "fail",
            detail=f"epic {epic.fields.id}: missing a milestone: {_format_workitems(unplanned)}",
        )
    return CriterionResult(
        criterion_id,
        "workitems",
        "pass",
        detail=f"epic {epic.fields.id}: all {len(plannable)} plannable item(s) have a milestone",
    )


def _check_epic_bound(criterion_id, run_state, provider, scope):  # noqa: ARG001 -- uniform _WORKITEMS_CHECKS signature
    epic, detail = _resolve_epic(run_state, provider)
    if epic is None:
        return CriterionResult(criterion_id, "workitems", "fail", detail=detail)
    return CriterionResult(criterion_id, "workitems", "pass", detail=f"epic {epic.fields.id} is bound to the run")


def _resolve_sprint(run_state):
    """`(sprint_name, None)` for the sprint recorded for the run's current
    iteration, or `(None, detail)`; same shape and reasoning as `_resolve_epic()`.
    """
    if run_state.sprint is None:
        return None, "the run has no sprint for this iteration -- start one with `ccpr sprint start`"
    return run_state.sprint, None


def _sprint_context(run_state, provider):
    """`((epic, sprint), None)` or `(None, failed_result_detail)`."""
    epic, detail = _resolve_epic(run_state, provider)
    if detail is not None:
        return None, detail
    sprint, detail = _resolve_sprint(run_state)
    if detail is not None:
        return None, detail
    return (epic, sprint), None


def _check_sprint_planned(criterion_id, run_state, provider, scope):  # noqa: ARG001 -- uniform signature
    context, detail = _sprint_context(run_state, provider)
    if detail is not None:
        return CriterionResult(criterion_id, "workitems", "fail", detail=detail)
    epic, sprint = context
    sprint_label = sanitize_for_terminal(sprint)

    # Any state: this gate also runs at the end of the sprint, when every item
    # is finished; "planned" means the sprint was given content, not that it
    # still has open work.
    planned = provider.list_items(epic=epic.fields.id, sprint=sprint)
    if not planned:
        return CriterionResult(
            criterion_id,
            "workitems",
            "fail",
            detail=f"sprint {sprint_label}: nothing planned -- no item of epic {epic.fields.id} carries it",
        )
    return CriterionResult(
        criterion_id,
        "workitems",
        "pass",
        detail=f"sprint {sprint_label}: {len(planned)} item(s) of epic {epic.fields.id} planned",
    )


def _check_sprint_done(criterion_id, run_state, provider, scope):  # noqa: ARG001 -- uniform signature
    """`pass` iff every item of the run's epic carrying the current iteration's
    sprint is finished. The detail is the verdict per story: a header, then one
    row per item of the sprint (finished or not).
    """
    context, detail = _sprint_context(run_state, provider)
    if detail is not None:
        return CriterionResult(criterion_id, "workitems", "fail", detail=detail)
    epic, sprint = context
    sprint_label = sanitize_for_terminal(sprint)

    items = provider.list_items(epic=epic.fields.id, sprint=sprint)
    if not items:
        return CriterionResult(
            criterion_id,
            "workitems",
            "pass",
            detail=f"sprint {sprint_label}: no item of epic {epic.fields.id} carries it",
        )

    open_items = [i for i in items if i.fields.state in _OPEN_WORKITEM_STATES]
    rows = [
        f"- {sanitize_for_terminal(i.fields.id)} [{sanitize_for_terminal(i.fields.state)}] "
        f"{sanitize_for_terminal(i.fields.title)}"
        for i in items
    ]
    if open_items:
        header = f"sprint {sprint_label}: still open: {_format_workitems(open_items)}"
        status = "fail"
    else:
        header = f"sprint {sprint_label}: all {len(items)} item(s) of epic {epic.fields.id} finished"
        status = "pass"
    return CriterionResult(criterion_id, "workitems", status, detail="\n".join([header, *rows]))


_WORKITEMS_CHECKS = {
    "epic-done": _check_epic_done,
    "milestone-done": _check_milestone_done,
    "milestone-released": _check_milestone_released,
    "milestone-exists": _check_milestone_exists,
    "epic-planned": _check_epic_planned,
    "epic-bound": _check_epic_bound,
    "sprint-planned": _check_sprint_planned,
    "sprint-done": _check_sprint_done,
}


def _evaluate_workitems(criterion_id, criterion, run_state, provider, scope):
    try:
        return _WORKITEMS_CHECKS[criterion.check](criterion_id, run_state, provider, scope)
    except workitems.WorkItemError as exc:
        # Provider trouble after the up-front health check, not a criterion result.
        raise WorkItemsUnavailableError(f"{criterion.check}: {exc}") from exc


# ---------------------------------------------------------------------------
# regulatory packs
# ---------------------------------------------------------------------------


def _data_root(resolution):
    source = next((s for s in resolution.sources if s.kind == "ccpr"), None)
    return source.root if source is not None else None


def _custom_root(resolution):
    source = next((s for s in resolution.sources if s.kind == "local"), None)
    return source.root if source is not None else None


def _pack_path(root, pack_name):
    return Path(root) / "regulatory" / f"{pack_name}.md"


def _pack_id_issues(path, stem, pack):
    if pack.id == stem:
        return []
    return [Issue(str(path), "id", f"pack id {pack.id!r} must equal the file name {stem!r}")]


def _pack_judge_issues(path, pack, agent_names):
    return [
        Issue(str(path), "criteria", f"review judge {entry.criterion.by!r} is not a shipped agent")
        for entry in pack.criteria
        if isinstance(entry.criterion, ReviewCriterion) and entry.criterion.by not in agent_names
    ]


def _clash_issue(project_path, shipped_path):
    return Issue(
        str(project_path),
        "id",
        f"clashes with the shipped pack {shipped_path}: rename the project pack, a shipped pack is never shadowed",
    )


def _pack_file_problems(path, stem, *, project_agent_names=None):
    """`(pack, issues)` for the pack file `path`; `pack` is None when it has
    issues. `project_agent_names` is set only for a project pack: its review
    judges must be among them, and the file is never read through a symlink.
    """
    is_project = project_agent_names is not None
    result = document.load_markdown_document(path, RegulatoryPack, no_follow_symlink=is_project)
    if not result.ok:
        return None, list(result.issues)
    issues = _pack_id_issues(path, stem, result.document)
    if is_project:
        issues += _pack_judge_issues(path, result.document, project_agent_names)
    return (None if issues else result.document), issues


def _load_pack_file(path, stem, *, project_agent_names=None):
    """The `RegulatoryPack` in `path`, or raise `UnknownRegulatoryPackError`
    carrying every problem with the file path.
    """
    pack, issues = _pack_file_problems(path, stem, project_agent_names=project_agent_names)
    if issues:
        details = "; ".join(issue.format() for issue in issues)
        raise UnknownRegulatoryPackError(f"regulatory pack {stem!r} is invalid: {details}")
    return pack


def check_project_regulatory_packs(data_root, project_root):
    """`Issue`s of every `<project>/.ccpr-custom/regulatory/*.md`, sorted by
    file, whether or not `ccpr.config.yml` names it: the rules of
    `load_regulatory_pack()` for a project pack (schema, id equal to the file
    name, no shipped pack of that name, review judges among the shipped agents).
    """
    pack_dir = Path(project_root) / LOCAL_SOURCE_DIR / "regulatory"
    if not pack_dir.is_dir():
        return []
    agent_names = shipped_agent_names(data_root)
    issues = []
    for path in sorted(pack_dir.glob("*.md")):
        shipped_path = _pack_path(data_root, path.stem)
        if shipped_path.is_file():
            issues.append(_clash_issue(path, shipped_path))
        issues.extend(_pack_file_problems(path, path.stem, project_agent_names=agent_names)[1])
    return issues


def load_regulatory_pack(data_root, pack_name, custom_root=None):
    """Load and validate the pack `pack_name`: `<data_root>/regulatory/<name>.md`
    (shipped) or `<custom_root>/regulatory/<name>.md` (the project's own), or
    raise `UnknownRegulatoryPackError`. Public because `ccpr.commands.config_cmd`
    pre-checks a `regulatory` answer with the same resolution.

    A name in both places is an error, never a shadow or a merge. A project
    pack may name only shipped agents as review judges. Every pack's `id` must
    equal its file name.

    `pack_name` is config-supplied and must be a plain kebab-case id before any
    filesystem join: an absolute-looking name would discard the root
    (pathlib `/`), a traversal segment could escape `regulatory/`.
    """
    if not ID_PATTERN.match(pack_name):
        raise UnknownRegulatoryPackError(f"unknown regulatory pack {pack_name!r}")

    shipped_path = _pack_path(data_root, pack_name) if data_root is not None else None
    project_path = _pack_path(custom_root, pack_name) if custom_root is not None else None
    has_shipped = shipped_path is not None and shipped_path.is_file()
    has_project = project_path is not None and (project_path.is_file() or project_path.is_symlink())

    if has_shipped and has_project:
        raise UnknownRegulatoryPackError(
            f"regulatory pack {pack_name!r} is invalid: {_clash_issue(project_path, shipped_path).format()}"
        )
    if has_shipped:
        return _load_pack_file(shipped_path, pack_name)
    if has_project:
        agent_names = shipped_agent_names(data_root) if data_root is not None else []
        return _load_pack_file(project_path, pack_name, project_agent_names=agent_names)

    searched = [str(path) for path in (shipped_path, project_path) if path is not None]
    if not searched:
        raise UnknownRegulatoryPackError(f"unknown regulatory pack {pack_name!r}")
    raise UnknownRegulatoryPackError(f"unknown regulatory pack {pack_name!r}: no such file {' or '.join(searched)}")


def invalid_regulatory_packs(data_root, regulatory, custom_root=None):
    """`[(pack_name, reason), ...]` for each `regulatory` entry that
    `load_regulatory_pack()` can't resolve, among the shipped
    packs and those in `custom_root/regulatory/`.

    Reuses that function (not a file-exists check) so `write` never accepts a
    pack the gate would later reject on name, presence or parse.
    """
    if not regulatory:
        return []
    invalid = []
    for name in regulatory:
        try:
            load_regulatory_pack(data_root, name, custom_root)
        except UnknownRegulatoryPackError as exc:
            invalid.append((name, str(exc)))
    return invalid


def invalid_regulatory_packs_of(resolution, regulatory):
    """`invalid_regulatory_packs()` with the roots the gate itself uses for `resolution`."""
    return invalid_regulatory_packs(_data_root(resolution), regulatory, _custom_root(resolution))


def _regulatory_criteria(resolution, config, phase_tags):
    """`[(criterion_id, Criterion), ...]` for every criterion of the packs in
    `config.regulatory` whose tags intersect `phase_tags`.
    """
    if config is None or not config.regulatory:
        return []

    data_root = _data_root(resolution)
    custom_root = _custom_root(resolution)
    phase_tag_set = set(phase_tags)
    entries = []
    for pack_name in config.regulatory:
        pack = load_regulatory_pack(data_root, pack_name, custom_root)
        for i, criterion_entry in enumerate(pack.criteria):
            if phase_tag_set & set(criterion_entry.tags):
                entries.append((f"regulatory:{pack.id}[{i}]", criterion_entry.criterion))
    return entries


# ---------------------------------------------------------------------------
# assembling and running the full criteria set for the current gate
# ---------------------------------------------------------------------------


_READ_ONLY_ID = "read-only"


def phase_criteria(resolution, entry, config):
    """`[(criterion_id, criterion, team), ...]` of the gate of the phase `entry`: its manifest `exit`
    criteria, then the criteria of the regulatory packs in `config` whose tags match the phase. The one
    place these ids are built, shared by the gate and the team guard (who may judge the phase); `team` is
    set only for regulatory pack criteria, whose judge the resolver could not check up front. Raises
    `UnknownRegulatoryPackError` for a pack that is unknown or invalid.
    """
    criteria = [(f"exit[{i}]", criterion, None) for i, criterion in enumerate(entry.manifest.exit)]
    regulatory = _regulatory_criteria(resolution, config, entry.manifest.tags)
    criteria.extend((criterion_id, criterion, entry.team) for criterion_id, criterion in regulatory)
    return criteria


def _scoped_criteria(resolution, resolved, scope, entry, config):
    """`[(criterion_id, criterion, team), ...]` of the gate in evaluation order, see `phase_criteria()`."""
    if scope == "phase":
        return phase_criteria(resolution, entry, config)
    return [(f"dod[{i}]", criterion, None) for i, criterion in enumerate(resolved.recipe.dod or [])]


_LANDED_ID = "landed"


def _implicit_criterion_id(scope, entry, run_state):
    """The id of the criterion a gate adds to its declared ones, or `None`; its type is its id: for a
    phase gate `read-only` or the default `unchanged` (after them), for the definition of done of a run in a
    worktree `landed` (before them).
    """
    if scope == "dod":
        return _LANDED_ID if run_state.worktree else None
    if entry.manifest.read_only:
        return _READ_ONLY_ID
    if entry.team:
        return _DEFAULT_UNCHANGED_ID
    return None


def _not_run_after_landed(criterion_id):
    detail = (
        "not run: `landed` did not pass, so the suite would run on a tree that is not ready to merge"
        " -- fix what `landed` reports, then run the gate again"
    )
    return CriterionResult(criterion_id, "command", "fail", detail=detail)


def _listed_for_skipping(criterion, config):
    return config is not None and criterion.run in (config.skip_unchanged_commands or ())


def _candidate_pass(criterion, scope, run_state, project_root, config):
    """`(command name, CommandPass)` a listed command criterion of a phase gate records if it passes, taken
    before the command runs so that what the command leaves behind is not part of the tree; `None` when it is
    not listed, not a phase gate, or the tree cannot be taken (the gate goes on).
    """
    if scope != "phase" or not _listed_for_skipping(criterion, config):
        return None
    command_line = (config.commands or {}).get(criterion.run)  # unknown: the criterion errors, nothing is recorded
    root = _command_root(project_root, run_state)
    try:
        tree = commandskip.tree_before(root)
        record = commandskip.pass_record(root, command_line, tree, run_state.phase, run_state.gate_attempts + 1)
    except Exception:  # noqa: BLE001 -- nothing is recorded; the criterion itself is judged as usual
        return None
    return criterion.run, record


def _skipped_command(criterion_id, criterion, scope, run_state, project_root, config, force_full):
    """The passing result of a command criterion of the definition of done that already passed in this run on
    the tree it would run on again (`config.skip_unchanged_commands`, `commandskip.earlier_pass`), else `None`;
    always `None` with `force_full`.
    """
    if force_full or scope != "dod" or not _listed_for_skipping(criterion, config):
        return None
    command_line = (config.commands or {}).get(criterion.run)  # unknown: no record has it, the command errors
    earlier = commandskip.earlier_pass(run_state, criterion.run, command_line, _command_root(project_root, run_state))
    if earlier is None:
        return None
    detail = (
        f"skipped: `{criterion.run}` already passed on this tree in phase {earlier.phase}, "
        f"gate attempt {earlier.attempt}, commit {earlier.commit[:_SHORT_SHA]}; "
        "run `ccpr gate --full` to run it anyway"
    )
    return CriterionResult(criterion_id, "command", "pass", detail=detail)


def _run_criteria(resolution, resolved, run_state, scope, entry, project_root, config, force_full):
    scoped = _scoped_criteria(resolution, resolved, scope, entry, config)
    fallback_judge = entry.manifest.gate_by if scope == "phase" else None
    workitems_provider = _workitems_provider_if_needed(project_root, config, [c for _, c, _ in scoped])

    implicit = _implicit_criterion_id(scope, entry, run_state)
    results = []
    candidates = {}
    listed = {}
    landed = None
    if implicit == _LANDED_ID:
        landed = _evaluate_landed(_LANDED_ID, project_root, run_state)
        results.append(landed)
    for criterion_id, criterion, team in scoped:
        if landed is not None and landed.status != "pass" and isinstance(criterion, CommandCriterion):
            results.append(_not_run_after_landed(criterion_id))
            continue
        if isinstance(criterion, CommandCriterion):
            skipped = _skipped_command(criterion_id, criterion, scope, run_state, project_root, config, force_full)
            if skipped is not None:
                results.append(skipped)
                continue
            if _listed_for_skipping(criterion, config):
                listed[criterion_id] = criterion.run
            candidate = _candidate_pass(criterion, scope, run_state, project_root, config)
            if candidate is not None:
                candidates[criterion_id] = candidate
        results.append(
            _evaluate_criterion(
                criterion_id,
                criterion,
                project_root,
                config,
                fallback_judge,
                team=team,
                run_state=run_state,
                workitems_provider=workitems_provider,
                scope=scope,
                entry=entry,
                recipe_outputs=flow.recipe_outputs(resolved, run_state),
            )
        )
    if landed is not None and landed.status == "pass":
        results[0] = _evaluate_landed(_LANDED_ID, project_root, run_state)  # the suite may have left output behind
    if implicit == _READ_ONLY_ID:
        results.append(_evaluate_read_only(run_state, project_root))
    elif implicit == _DEFAULT_UNCHANGED_ID:
        results.append(_evaluate_default_unchanged(run_state, entry, project_root))
    return results, candidates, listed


def _compute_verdict(criteria):
    if any(c.status == "pending" for c in criteria):
        return None
    if any(c.status in ("fail", "error") for c in criteria):
        return "failed"
    return "passed"


def _inbox_counts(project_root):
    return inbox.counts(project_root)


# ---------------------------------------------------------------------------
# public API: evaluate() / record()
# ---------------------------------------------------------------------------


@dataclass
class Evaluation:
    """One evaluation of the due gate: what `record()` needs, so the criteria
    are run exactly once however the caller proceeds. `report` is the
    unrecorded `GateReport` (verdict `None` while any criterion is pending).
    """

    resolution: object
    project_root: object
    run_state: object
    scope: str  # "phase" | "dod"
    criteria: list  # list[CriterionResult], machine results as computed now
    report: GateReport
    # criterion id -> (command name, CommandPass) of each listed command criterion of a phase gate, taken before it ran
    command_candidates: dict = field(default_factory=dict)
    # criterion id -> command name of each listed command criterion that was run (not skipped) at either scope
    listed_commands: dict = field(default_factory=dict)


def evaluate(resolution, project_root, run_id, config, *, force_full=False):
    """Run every machine-checkable criterion of the gate that is due (phase exit
    or DoD) once. Never writes. Raises `NotGateDueError`, `GateDecisionPendingError`
    or `UnknownRegulatoryPackError`. `force_full` runs every command criterion, skipping none
    (`skip_unchanged_commands`).
    """
    resolved, run_state, scope, entry = _scope(resolution, project_root, run_id)
    criteria, candidates, listed = _run_criteria(
        resolution, resolved, run_state, scope, entry, project_root, config, force_full
    )
    report = GateReport(
        recipe=run_state.recipe,
        phase=run_state.phase,
        scope=scope,
        attempt=run_state.gate_attempts + 1,
        criteria=criteria,
        verdict=_compute_verdict(criteria),
        inbox=_inbox_counts(project_root),
    )
    return Evaluation(resolution, project_root, run_state, scope, criteria, report, candidates, listed)


@dataclass
class CriterionRef:
    """A criterion of the due gate as it is known without running it."""

    id: str
    type: str


def list_criteria(resolution, project_root, run_id, config):
    """The criteria of the gate that is due, in `evaluate()`'s order, as
    `CriterionRef`s; runs none of them and writes nothing. Raises what
    `evaluate()` raises for a gate that is not due.
    """
    resolved, run_state, scope, entry = _scope(resolution, project_root, run_id)
    refs = [
        CriterionRef(criterion_id, criterion.type)
        for criterion_id, criterion, _ in _scoped_criteria(resolution, resolved, scope, entry, config)
    ]
    implicit = _implicit_criterion_id(scope, entry, run_state)
    if implicit is None:
        return refs
    implicit_ref = CriterionRef(implicit, implicit)
    return [implicit_ref, *refs] if implicit == _LANDED_ID else [*refs, implicit_ref]


def _last_gate(run_state, verdict, attempt, failed_ids):
    """The verdict as recorded, with the phase and iteration it was reached in so a
    later read cannot mistake an earlier phase's verdict for the current phase's.
    """
    return LastGate(
        verdict=verdict,
        attempt=attempt,
        failed=failed_ids,
        at=datetime.now(timezone.utc).isoformat(),
        phase=run_state.phase,
        iteration=run_state.iteration,
    )


def _gate_decision(run_state, scope, attempt):
    phase = run_state.phase
    return Decision(
        id=run_state.new_decision_id(),
        question=(
            f"{'Phase ' + repr(phase) if scope == 'phase' else 'The definition of done'}'s gate has failed "
            f"{attempt} times in a row -- how should this run proceed?"
        ),
        options=list(_GATE_DECISION_OPTIONS),
        state="open",
        kind=f"{scope}-gate",
    )


def _record_failure(project_root, run_id, run_state, scope, attempt, last_gate, command_passes=None):
    """Record a failed gate; `command_passes`, if given, replaces the run's record of passed commands."""
    detail = f"phase: {run_state.phase}\nattempt: {attempt}"
    recorded = {} if command_passes is None else {"command_passes": command_passes}
    if attempt >= FAILURE_STREAK_FOR_DECISION:
        decision = _gate_decision(run_state, scope, attempt)
        runs.update(
            project_root,
            run_id,
            "gate-fail",
            f"{detail}\ndecision: {decision.id}",
            last_gate=last_gate,
            gate_attempts=attempt,
            decisions=[*run_state.decisions, decision],
            **recorded,
        )
    else:
        runs.update(project_root, run_id, "gate-fail", detail, last_gate=last_gate, gate_attempts=attempt, **recorded)


def _dod_close_note(project_root, run_id, conditions):
    """The note a DoD close writes into the work item: how the run closed, and for a pass the review report if it exists."""
    if conditions:
        return f"Closed by run {run_id}: pass-with-conditions; items {', '.join(conditions)}."
    report = f".ccpr-docs/reviews/{run_id}-review.md"
    clause = f"; review report {report}" if (project_root / report).is_file() else ""
    return f"Closed by run {run_id}: definition of done passed{clause}."


def _close_dod(project_root, run_id, work_items_config, *, provider, last_gate, conditions=None):
    """Close the run of a passed definition of done; returns the `landing.RunClosure` for a run in a
    worktree, else `None`.

    The tracker provider is resolved and health-checked first, so an unusable tracker leaves everything as it
    is. A run in a worktree is then merged into the integration branch (`landing.merge_run_branch`: a failure
    leaves the run open and nothing recorded); then the run closes, then its worktree and branch go
    (`landing.close_worktree`: a failure is named, never undone).

    The item body gets the close note; a pass without `conditions` also ticks its acceptance boxes.
    """
    run_state = runs.load_run(project_root, run_id)
    if provider is None:  # resolved and health-checked before the merge, as `_decide_gate` does before its writes
        provider = runs.mirror_provider(project_root, run_state, "done", work_items_config)
    merged = landing.merge_run_branch(project_root, run_state) if run_state.worktree else None
    mirror_failure = None
    try:
        runs.close(
            project_root,
            run_id,
            result="done",
            work_items_config=work_items_config,
            mirror="done",
            provider=provider,
            last_gate=last_gate,
            close_note=_dod_close_note(project_root, run_id, conditions),
            tick_acceptance=not conditions,
        )
    except runs.WorkItemMirrorError as exc:  # the run is closed; only the tracker mirror failed
        if merged is None:
            raise
        mirror_failure = exc
    except (EngineError, OSError) as exc:
        if not (merged and merged[1]):
            raise
        raise landing.LandingError(
            f"{exc} -- run {run_id} is merged into {merged[0]} ({merged[1]}) but not closed; the merge stays: "
            "fix the cause, then run `ccpr gate` again"
        ) from exc
    closure = landing.close_worktree(project_root, run_state, *merged) if merged else None
    if mirror_failure is not None:
        raise runs.WorkItemMirrorError(
            f"{mirror_failure}. Its branch and worktree: {'; '.join(closure.lines())}"
        ) from mirror_failure
    return closure


def _abandon_worktree_of(project_root, run_state):
    """What `landing.abandon_worktree` did for a run just closed without a passed DoD, as data; `None` for a
    run without a worktree. Takes the state read before the close.
    """
    return landing.abandon_worktree(project_root, run_state) if worktrees.run_branch(run_state) else None


def _advance(
    resolution,
    project_root,
    run_id,
    scope,
    config,
    *,
    provider=None,
    last_gate=None,
    conditions=None,
    command_passes=None,
):
    """Act on a passed verdict; returns `(closed, result, handoff, worktree_close)`.

    A passed DoD always closes (`result="done"`, `mirror="done"`); see `_close_dod` for a run in a worktree,
    whose `worktree_close` is what it did to the branch and worktree as data, `None` otherwise. A passed phase
    gate closes only if `flow.gate_passed()` returns `RunFinished`, else it
    advances the run; an ending outcome closes a run in a worktree like an abandon
    (`landing.abandon_worktree`). `config` supplies `work_items_config` for the mirror (see
    `runs.close()`).

    `last_gate`, if given, is recorded by the commit of the transition or close.

    `provider`, if given, is forwarded to the DoD-scope `close()` (the caller
    already resolved and health-checked it). Ignored for phase scope, where
    `flow.gate_passed()` resolves its own and can't reach an ending outcome from
    `pass-with-conditions` anyway.

    `conditions`, the linked item ids of a `pass-with-conditions`, make a DoD close note them and tick no
    box; ignored for phase scope.

    `command_passes`, if given, is recorded in the commit of a phase gate's transition; ignored for the DoD.
    """
    work_items_config = config.work_items if config else None

    if scope == "dod":
        closure = _close_dod(
            project_root, run_id, work_items_config, provider=provider, last_gate=last_gate, conditions=conditions
        )
        return True, "done", None, closure.to_dict() if closure else None

    run_state = runs.load_run(project_root, run_id)  # before the close: after it the checkout may lack the file
    try:
        outcome = flow.gate_passed(
            resolution,
            project_root,
            run_id,
            work_items_config=work_items_config,
            last_gate=last_gate,
            command_passes=command_passes,
        )
    except runs.WorkItemMirrorError as exc:  # the run is closed; only the tracker mirror failed
        raise landing.mirror_failure_after_cleanup(project_root, run_state, exc) from exc
    if isinstance(outcome, flow.RunFinished):
        return True, outcome.result, outcome.handoff, _abandon_worktree_of(project_root, run_state)
    return False, None, None, None


def _passed_commands(evaluation):
    """The run's `command_passes` with the candidates of this passed gate added, the latest pass of a command
    replacing the earlier one; `None` when there is nothing to add. Every command criterion of a passed gate
    passed, so each candidate counts.
    """
    added = dict(evaluation.command_candidates.values())
    return {**evaluation.run_state.command_passes, **added} if added else None


def _surviving_commands(evaluation, final_criteria):
    """The run's `command_passes` without the commands that failed in this evaluation, so that a seen failure is
    never overruled by an older pass; `None` when no recorded command failed.
    """
    failed = {c.id for c in final_criteria if c.status in ("fail", "error")}
    dropped = {evaluation.listed_commands[i] for i in failed if i in evaluation.listed_commands}
    recorded = evaluation.run_state.command_passes
    if not dropped & recorded.keys():
        return None
    return {name: kept for name, kept in recorded.items() if name not in dropped}


def record(evaluation, config, judgements=None):
    """Act on `evaluation`: merge `judgements` (`{criterion_id: (passed, note)}`)
    into the criteria it reports `pending`, then advance the run or record the
    failure, `last_gate` included in that one commit.

    The machine results are the ones `evaluate()` just computed, and a
    judgement is consulted only for a criterion pending in that evaluation, so
    it can't override a machine result. Raises `NotGateDueError` if the run
    changed since the evaluation (another session gated it, a decision was
    added; nothing written) and `MissingJudgementError` (nothing written).
    """
    judgements = judgements or {}
    resolution, project_root, run_state = evaluation.resolution, evaluation.project_root, evaluation.run_state
    scope, criteria, run_id = evaluation.scope, evaluation.criteria, run_state.run
    if runs.load_run(project_root, run_id) != run_state:
        raise NotGateDueError(f"run {run_id!r} changed since the gate was evaluated; run the gate again")

    final_criteria = []
    for result in criteria:
        if result.status != "pending":
            final_criteria.append(result)
            continue
        if result.id not in judgements:
            raise MissingJudgementError(f"criterion {result.id!r} is pending and needs a judgement")
        passed, note = judgements[result.id]
        final_criteria.append(dataclasses.replace(result, status="pass" if passed else "fail", detail=note))

    verdict = _compute_verdict(final_criteria)
    attempt = evaluation.report.attempt
    failed_ids = [c.id for c in final_criteria if c.status in ("fail", "error")]

    last_gate = _last_gate(run_state, verdict, attempt, failed_ids)

    closed, close_result, handoff, worktree_close = False, None, None, None
    if verdict == "passed":
        closed, close_result, handoff, worktree_close = _advance(
            resolution,
            project_root,
            run_id,
            scope,
            config,
            last_gate=last_gate,
            command_passes=_passed_commands(evaluation),
        )
    else:
        _record_failure(
            project_root, run_id, run_state, scope, attempt, last_gate, _surviving_commands(evaluation, final_criteria)
        )

    return dataclasses.replace(
        evaluation.report,
        criteria=final_criteria,
        verdict=verdict,
        closed=closed,
        result=close_result,
        handoff=handoff,
        worktree_close=worktree_close,
    )


# ---------------------------------------------------------------------------
# resolving a gate decision opened after three consecutive failures
# ---------------------------------------------------------------------------


def _validate_linked_items(provider, item_ids):
    """Every `--item` id must exist and be in an open state (`OPEN_STATES`); linking only records
    the id and never modifies the item.
    """
    for item_id in item_ids:
        item = provider.get_item(item_id)  # raises WorkItemNotFoundError
        if item.fields.state not in _OPEN_WORKITEM_STATES:
            raise LinkedWorkItemNotOpenError(
                f"linked work item {item_id!r} is {item.fields.state!r}, not one of {'/'.join(_OPEN_WORKITEM_STATES)}"
            )


def decide(resolution, project_root, run_id, decision_id, option, *, items=None, config=None):
    """Apply a human's choice on an open decision; the one entry for every kind.

    The decision, its state and the option are validated here once (`GateError`),
    then a `repeat` decision goes to `flow.record_repeat_decision()` and a gate
    decision (`phase-gate`/`dod-gate`) to `_decide_gate()`. Returns a `DecideOutcome`.
    """
    run_state = runs.load_run(project_root, run_id)
    if run_state.status != "open":
        raise runs.RunNotOpenError(f"run {run_id!r} is not open")

    decision = next((d for d in run_state.decisions if d.id == decision_id), None)
    if decision is None:
        raise GateError(f"unknown decision {decision_id!r}")
    if decision.state != "open":
        raise GateError(f"decision {decision_id!r} is not open")
    if option not in decision.options:
        raise GateError(f"{option!r} is not one of decision {decision_id!r}'s options {decision.options}")

    if decision.kind == "repeat" and run_state.sprint_worktree:
        return _decide_repeat_in_sprint_worktree(
            resolution, project_root, run_state, decision, option, _done_items_of_sprint(project_root, config)
        )
    if decision.kind == "repeat":
        return DecideOutcome(run_state=flow.record_repeat_decision(resolution, project_root, run_id, decision, option))
    return _decide_gate(
        resolution,
        project_root,
        run_id,
        run_state,
        decision,
        option,
        items=items,
        config=config,
    )


def _decide_repeat_in_sprint_worktree(resolution, project_root, run_state, decision, option, done_items_of):
    """The human's choice on a `repeat` decision of a sprint built in its worktree.

    `next-iteration` and `phase-complete`: everything that would make the merge unclean is refused first, with
    nothing written (`flow.SprintMergeRefusedError`, or git's own busy-state error); then `sprint/<name>` is
    merged into the base branch in the main checkout with a merge commit (`landing.merge_run_branch`: a failure
    leaves the run as it was), the decision is recorded there, and the worktree is removed without force and the
    merged branch deleted (`landing.close_worktree`). A failure after the merge never undoes it: recording the
    decision raises `flow.SprintMergeIncompleteError`, deciding again goes on from there; a worktree or branch
    that stays is named in the result.

    `discard-sprint` merges nothing: with git idle and the main checkout on the base branch (else
    `flow.SprintMergeRefusedError` or git's busy-state error, nothing written; uncommitted work in either checkout
    does not matter) it records the decision on the base branch (the iteration starts again), removes the
    worktree without force and keeps the branch (`landing.abandon_worktree`).
    """
    branch = worktrees.run_branch(run_state)
    if option == flow.DISCARD_SPRINT:
        _refuse_main_checkout_off_the_base(
            project_root, run_state.sprint_base, f"deciding records the decision on {run_state.sprint_base!r}"
        )
        done_items = done_items_of(run_state.sprint)
        recorded = flow.record_repeat_decision(resolution, project_root, run_state.run, decision, option)
        closure = landing.abandon_worktree(project_root, run_state)
        discarded = flow.SprintDiscard(
            run_state=recorded,
            sprint=run_state.sprint,
            branch=branch,
            base=run_state.sprint_base,
            done_items=done_items,
        )
        return DecideOutcome(run_state=recorded, discarded=discarded, worktree_close=closure)
    _refuse_unclean_sprint_decision(project_root, run_state, branch)
    integration, merge_commit = landing.merge_run_branch(project_root, run_state)
    try:
        recorded = flow.record_repeat_decision(resolution, project_root, run_state.run, decision, option)
    except (EngineError, OSError) as exc:
        merged = f"merged into {integration} ({merge_commit})" if merge_commit else f"already in {integration}"
        raise flow.SprintMergeIncompleteError(
            f"decision {decision.id} could not be recorded: {exc} -- {branch} is {merged} and the merge stays; "
            "fix the cause, then decide again"
        ) from exc
    closure = landing.close_worktree(project_root, run_state, integration, merge_commit)
    return DecideOutcome(run_state=recorded, worktree_close=closure.to_dict())


def _refuse_main_checkout_off_the_base(project_root, base, consequence):
    """`flow.SprintMergeRefusedError` (or git's busy-state error), nothing written, unless git is idle and the
    main checkout is on the branch the sprint started from.
    """
    gitops.ensure_git_idle(project_root)
    checked_out = gitops.current_branch(project_root)
    if checked_out != base:
        where = "detached HEAD" if checked_out is None else f"the main checkout is on {checked_out!r}"
        raise flow.SprintMergeRefusedError(
            f"{where}, not on {base!r}, the branch the sprint started from -- check it out with "
            f"`git -C {shlex.quote(str(project_root))} checkout {base}`, then decide again; {consequence}"
        )


def _refuse_unclean_sprint_decision(project_root, run_state, branch):
    """`flow.SprintMergeRefusedError` (or git's busy-state error), nothing written, unless the main checkout is idle,
    clean and on the branch the sprint started from, and the sprint worktree is ready to merge from.
    """
    base = run_state.sprint_base
    consequence = f"deciding merges {branch} into {base!r}"
    _refuse_main_checkout_off_the_base(project_root, base, consequence)
    if gitops.has_uncommitted_changes(project_root):
        raise flow.SprintMergeRefusedError(
            f"the main checkout has uncommitted changes -- commit or stash them first, then decide again; {consequence}"
        )
    not_ready = landing.worktree_not_ready_reason(project_root, run_state, "decide again")
    if not_ready:
        raise flow.SprintMergeRefusedError(f"{not_ready}; {consequence}")


def _done_items_of_sprint(project_root, config):
    """The lister `decide()` uses for `discard-sprint`: the items of a sprint whose state is `done`,
    read from the configured work-item provider.
    """

    def done_items_of(sprint):
        if config is None:
            raise WorkItemsUnavailableError(
                "discard-sprint lists the sprint's finished items and needs work_items configured "
                "in ccpr.config.yml, but no config was given"
            )
        provider = _workitems_provider(project_root, config)
        return provider.list_items(sprint=sprint, state="done")

    return done_items_of


def _decide_gate(resolution, project_root, run_id, run_state, decision, option, *, items, config):
    """Apply a human's choice on a gate decision opened by `record()`'s
    third consecutive failure.

    `config` supplies `work_items_config` for the close mirror (`abort` mirrors
    the work item back to "open", a DoD `pass-with-conditions` to "done").

    `retry` clears the decision and resets `gate_attempts` to 0. `abort` closes
    the run (`result="aborted"`).

    `pass-with-conditions` needs at least one `items` id (an existing, open work
    item, linked only and never modified; the caller creates it first).
    Everything is validated before anything is written, so an unreachable
    tracker or bad id leaves the decision open (`WorkItemsUnavailableError`,
    `LinkedWorkItemNotOpenError`, `workitems.WorkItemNotFoundError`). A phase
    scope also checks that the phase's declared outputs are committable at the
    pass. The ids go to `RunState.deferred_items`, a `passed_with_conditions`
    verdict is recorded, then the call proceeds like an ordinary pass, except a
    phase scope with an ending outcome raises `PassWithConditionsClosesTheRunError`.
    See docs/adr/0002-work-items-and-conditional-gate-passes.md.
    """
    decision_id = decision.id

    if option == "abort":
        # Nothing is written before the close: `runs.close()` resolves and
        # health-checks the mirror provider first and restores the run file if
        # its commit fails, so a failed abort leaves the decision open. The
        # choice is recorded in the close commit.
        try:
            runs.close(
                project_root,
                run_id,
                "aborted",
                work_items_config=config.work_items if config else None,
                mirror="open",
                detail=f"decision: {decision_id} -> abort",
            )
        except runs.WorkItemMirrorError as exc:  # the run is closed; only the tracker mirror failed
            raise landing.mirror_failure_after_cleanup(project_root, run_state, exc) from exc
        return DecideOutcome(run_state=None, worktree_close=_abandon_worktree_of(project_root, run_state))

    decided = dataclasses.replace(decision, state="decided", choice=option)
    new_decisions = [decided if d.id == decision_id else d for d in run_state.decisions]

    if option == "retry":
        runs.update(
            project_root,
            run_id,
            "gate-decision",
            f"decision: {decision_id} -> {option}",
            decisions=new_decisions,
            gate_attempts=0,
        )
        return DecideOutcome(run_state=runs.load_run(project_root, run_id))

    items = items or []
    if not items:
        raise PassWithConditionsRequiresConditionsError("pass-with-conditions requires at least one --item")

    # Checked before any write and without `_scope()`: while the decision is still
    # open `flow.next_action()` reports `DecisionPending`, so `_scope()` would
    # raise.
    is_phase_scope = decision.kind == "phase-gate"
    if is_phase_scope:
        resolved_recipe = resolution.recipe(run_state.recipe)
        entry = resolved_recipe.entry(run_state.phase) if resolved_recipe else None
        if entry is not None and entry.outcomes and run_state.outcome is not None:
            target = entry.outcomes[run_state.outcome]
            if target != "continue":
                raise PassWithConditionsClosesTheRunError(
                    f"phase {run_state.phase!r}'s recorded outcome {run_state.outcome!r} ends the run "
                    f"({target!r}) -- pass-with-conditions would close it in this same call; use "
                    "'abort' instead, or 'retry' to keep working the phase toward a "
                    "continuing outcome"
                )
        if entry is not None:
            # `flow.gate_passed()` refuses these after the decision is written.
            flow.require_usable_phase_outputs(
                entry, project_root, run_state, flow.recipe_outputs(resolved_recipe, run_state)
            )

    # Resolved and health-checked once, before any write.
    provider = _workitems_provider(project_root, config)

    _validate_linked_items(provider, items)

    last_gate = _last_gate(run_state, "passed_with_conditions", run_state.gate_attempts, [])
    runs.update(
        project_root,
        run_id,
        "gate-decision",
        f"decision: {decision_id} -> pass-with-conditions",
        decisions=new_decisions,
        deferred_items=[*run_state.deferred_items, *items],
        last_gate=last_gate,
    )

    _resolved, _run_state, scope, _entry = _scope(resolution, project_root, run_id)
    try:
        _closed, _result, _handoff, closure = _advance(
            resolution, project_root, run_id, scope, config, provider=provider, conditions=items
        )
    except runs.WorkItemMirrorError:  # the run is closed; only the tracker mirror failed
        raise
    except (EngineError, OSError) as exc:
        # The gate-decision commit above is in; see `PassWithConditionsRunNotClosedError`.
        raise PassWithConditionsRunNotClosedError(
            f"pass-with-conditions for decision {decision_id!r} was recorded (work item(s) {items} "
            f"linked), but closing the run failed: {exc} -- retry with an ordinary gate call once the "
            "problem is fixed (link the item(s) above with --item if a new gate decision opens in the meantime)"
        ) from exc
    return DecideOutcome(run_state=None, worktree_close=closure)
