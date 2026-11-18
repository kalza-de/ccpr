"""The run-file lifecycle: `.ccpr-state/runs/<run>.md` is the single source of
truth for one recipe run. YAML frontmatter is structured state (written only
here); the Markdown body is empty at start and carried over unchanged.

Every write commits the run file at once (`start()` and `update()` via
`gitops.commit_only()`; `close()` is an `update()` to `status: closed`, the
file stays as history), so git history is the audit trail and the run file is never dirty between commands;
the frontmatter stays authoritative and is never re-derived from history.
Reads warn about a file `HEAD` does not vouch for (`ccpr.engine.integrity`).
See docs/adr/0004-run-state-flow-and-gate-engine.md.
"""

from ..errors import EngineError
import contextlib
import dataclasses
import re
import secrets
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

from .. import paths as ccpr_paths
import yaml
from ..schema import document
from ..schema.criteria import (
    WorkItemsCriterion,
    workitems_check_requires_epic_work_item,
    workitems_check_requires_milestone,
)
from ..schema.frontmatter import FrontmatterError, extract_frontmatter
from ..schema.loader import dump_dataclass
from ..schema.run import EntryDeclaration, RunState
from ..schema.recipe import ID_PATTERN as RUN_ID_PATTERN  # a run id is `<recipe id>-<hex>`, so the same shape
from ..schema.workitem import TERMINAL_STATES as _CLOSED_WORK_ITEM_STATES
from ..schema.workitem import UNSTARTED_STATES as _UNSTARTED_WORK_ITEM_STATES
from .. import atomic
from .. import versioning
from . import bindings, gitops, inbox, integrity, itemflow, readonly, workitems, worktrees

RUNS_SUBDIR = Path(".ccpr-state") / "runs"
_RUNS_STATE_PART = "runs"  # the `parts` argument to ccpr_paths.verify_state_dir()

# RunState.work_item mirrors one way into the tracker: "in-progress" on start,
# "done"/"open" on close. A work item already terminal is not a legal target for
# a new run (`_CLOSED_WORK_ITEM_STATES` is the shared source of truth).
# The assignee follows the state: the acting person's login is set on start and
# stays on "done" and "open" -- see
# docs/adr/0002-work-items-and-conditional-gate-passes.md.


class RunNotFoundError(EngineError):
    """No run file exists for a given run id."""


class RunFileError(EngineError):
    """A run file exists but fails schema validation."""


class RecipeNotFoundError(EngineError):
    """The resolution has no recipe with the given id."""


class WorkItemModeError(EngineError):
    """A work item was given/omitted in violation of the recipe's `work_item.mode`."""


class MilestoneModeError(EngineError):
    """A milestone was given/omitted in violation of the recipe's `milestone.mode`."""


class InboxNotEmptyError(EngineError):
    """The recipe `requires: [inbox-empty]`, but an entry is open or a finding waits in `incoming/`."""


class WorkItemConfigMissingError(EngineError):
    """A work item or milestone was given but no provider is configured (no silent fallback)."""


class WorkItemUnavailableError(EngineError):
    """The configured work-item provider's `health_check()` reports it unusable."""


class WorkItemNotAllowedError(EngineError):
    """The work item's type is not one of the recipe's `work_item.types`."""


class WorkItemClosedError(EngineError):
    """The work item is already `done`/`wont-do`; no new run may start against it."""


class MilestoneNotFoundError(EngineError):
    """The referenced milestone does not exist in the configured provider."""


class WorkItemMirrorError(EngineError):
    """Mirroring a start/close into the work item's state failed after the run's
    own file/commit succeeded. Raised, not rolled back: the run is authoritative
    and must not depend on tracker availability.
    """


class SprintNotRecordedError(EngineError):
    """A sprint was created but writing it into the run file failed."""


class SprintNotAllowedError(EngineError):
    """`start_sprint()` on a run whose current phase does not repeat per sprint."""


class AbandonReasonRequiredError(EngineError):
    """`abandon()` was called without a reason."""


class CcprMismatchError(EngineError):
    """The installed ccpr cannot serve the command: it is older than the project's or the run's
    version, or it no longer has the recipe or phase of an open run.
    """


class RunNotOpenError(EngineError):
    """An operation that requires an open run was called on a closed one."""


class MidFlowEntryError(EngineError):
    """A mid-flow `start()` declaration is not a legal phase boundary."""


def _runs_dir(project_root):
    return Path(project_root) / RUNS_SUBDIR


def _run_path(project_root, run_id):
    """A run id is a recipe id plus a suffix, never a path: it can come from a
    session-binding file or a CLI argument, so anything else is "not found"
    instead of a walk out of the runs directory.
    """
    if not isinstance(run_id, str) or not RUN_ID_PATTERN.fullmatch(run_id):
        raise RunNotFoundError(f"{run_id!r} is not a valid run id")
    return _runs_dir(project_root) / f"{run_id}.md"


def _verify_runs_dir(project_root, *, create=False):
    """`ccpr_paths.verify_state_dir()` for the runs dir, with its error translated
    to `RunFileError` so a symlinked `.ccpr-state`/`runs` is handled like any
    other broken run store.
    """
    try:
        return ccpr_paths.verify_state_dir(project_root, _RUNS_STATE_PART, create=create)
    except ccpr_paths.UnsafeStatePathError as exc:
        raise RunFileError(str(exc)) from exc


def _relative_to_project(path, project_root):
    return str(Path(path).relative_to(Path(project_root))).replace("\\", "/")


_EITHER_OF_THE_TWO_VERSION_FIELDS = ("ccpr_version", "ccpr_ref")
_WORKTREE_BASE_FIELDS = ("worktree_iteration_content_base", "worktree_run_content_base")


def _frontmatter_yaml_text(run_state):
    """The frontmatter of `run_state`; of `ccpr_version` and `ccpr_ref` only the one that is set,
    and `worktree` and its content bases only for a run that builds in a worktree, and `sprint_worktree` only
    while it is set, and `accepted_changes` only while it is not empty (older loaders reject unknown fields).
    """
    data = dump_dataclass(run_state)
    for field in _EITHER_OF_THE_TWO_VERSION_FIELDS:
        if data[field] is None:
            del data[field]
    for field in ("worktree", "sprint_worktree"):
        if not data[field]:
            del data[field]
    for field in _WORKTREE_BASE_FIELDS:
        if data[field] is None:
            del data[field]
    if not data["accepted_changes"]:
        del data["accepted_changes"]
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False)


def _render(run_state, body):
    return f"---\n{_frontmatter_yaml_text(run_state)}---\n{body}"


def _validate(run_state):
    """Validate `run_state` as loading it from disk would, catching what a plain
    `dataclasses.replace()` can introduce before it is written.
    """
    _, issues = document.load_dataclass(dump_dataclass(run_state), RunState)
    if issues:
        details = "; ".join(f"{i.field_path}: {i.reason}" for i in issues)
        raise RunFileError(f"invalid run state: {details}")


def _conflict_message(raw, path):
    """ "resolve the merge conflict in <path>" if `raw` still holds the markers of an
    unresolved git merge (all three: `<<<<<<< `, `=======`, `>>>>>>> `), else `None`.
    """
    lines = raw.splitlines()
    if (
        any(line.startswith("<<<<<<< ") for line in lines)
        and "=======" in lines
        and any(line.startswith(">>>>>>> ") for line in lines)
    ):
        return f"resolve the merge conflict in {path}"
    return None


def _read(project_root, run_id):
    run_state, body, _raw = _read_with_text(project_root, run_id)
    return run_state, body


def _read_with_text(project_root, run_id):
    """Load `run_id`'s run file.

    `integrity.verify()` runs before schema validation and only warns. A file
    without well-formed frontmatter skips it and is reported by the schema
    loader as `RunFileError`.

    A symlinked `.ccpr-state`/`runs` is never followed, and the leaf read
    refuses a symlinked run file (e.g. one a hostile merge points at another
    project's run); `_scan_runs()` applies the same leaf refusal.
    """
    _verify_runs_dir(project_root)
    path = _run_path(project_root, run_id)
    if not path.is_file():
        raise RunNotFoundError(f"no run file at {path}")
    try:
        raw = document.read_text_no_follow(path)
    except document.DocumentReadError as exc:
        raise RunFileError(f"run file {path} could not be read: {exc}") from exc
    if (conflict := _conflict_message(raw, path)) is not None:
        raise RunFileError(f"{conflict}{integrity.abandon_hint(_relative_to_project(path, project_root))}")
    try:
        frontmatter_text = extract_frontmatter(raw).text
    except FrontmatterError:
        frontmatter_text = None
    if frontmatter_text is not None:
        integrity.verify(project_root, run_id, _relative_to_project(path, project_root), frontmatter_text)
    result = document.load_markdown_text(raw, RunState, file=str(path))
    if not result.ok:
        details = "; ".join(issue.format() for issue in result.issues)
        raise RunFileError(
            f"run file {path} is invalid: {details}{integrity.abandon_hint(_relative_to_project(path, project_root))}"
        )
    return result.document, result.body, raw


def _sprint_branch_copies(project_root, run_id):
    """`(branch, RunState)` for every `sprint/*` branch, sorted by name, whose copy of the
    run file of `run_id` loads. A sprint is recorded only after its branch was created, so
    the base branch's run file does not know the sprint or the decision that its gate
    opened; the branches are the only place that does.
    """
    path = _relative_to_project(_run_path(project_root, run_id), project_root)
    copies = []
    for branch in gitops.local_branches(project_root, gitops.SPRINT_BRANCH_PREFIX):
        raw = gitops.show_ref_content(project_root, f"refs/heads/{branch}", path)
        if raw is None:
            continue
        loaded = document.load_markdown_text(raw, RunState, file=f"{branch}:{path}")
        if loaded.ok and loaded.document.run == run_id:
            copies.append((branch, loaded.document))
    return copies


def sprint_branches_holding_open_decision(project_root, run_id, decision_id):
    """The `sprint/*` branches, sorted by name, whose copy of the run file records
    `decision_id` of `run_id` as open.
    """
    return [
        branch
        for branch, state in _sprint_branch_copies(project_root, run_id)
        if any(d.id == decision_id and d.state == "open" for d in state.decisions)
    ]


def sprint_branches_holding_open_run(project_root, run_id):
    """The `sprint/*` branches, sorted by name, whose copy of the run file of `run_id` is still open."""
    return [branch for branch, state in _sprint_branch_copies(project_root, run_id) if state.status == "open"]


def _write(project_root, run_id, run_state, body):
    _verify_runs_dir(project_root, create=True)
    path = _run_path(project_root, run_id)
    atomic.write_atomic(path, _render(run_state, body))


def load_run_from_branch(project_root, run_id, branch):
    """The copy of `run_id`'s run file on `branch` (without checking it out): its `RunState`,
    or `None` if the branch has no such file or the copy does not load. A git failure
    while reading it raises `gitops.GitError`.
    """
    path = _relative_to_project(_run_path(project_root, run_id), project_root)
    raw = gitops.read_ref_file(project_root, f"refs/heads/{branch}", path)
    if raw is None:
        return None
    loaded = document.load_markdown_text(raw, RunState, file=f"{branch}:{path}")
    return loaded.document if loaded.ok else None


def load_run(project_root, run_id):
    """Load and validate the run file for `run_id`.

    Raises `RunNotFoundError` or `RunFileError` (fails schema validation).
    """
    run_state, _body = _read(project_root, run_id)
    return run_state


def _nothing_to_undo():
    """The `undo` of a run id that needed no preparation."""


def _undo_without_hiding(error, undo):
    """Call `undo()` while `error` is being raised. If it fails, the error stays the primary one and
    gets what `undo` reports (what is left and how to remove it) appended; an error whose message
    cannot take that (an interrupt, an error with several arguments) gets it on stderr instead.
    """
    try:
        undo()
    except Exception as cleanup_error:
        left = str(cleanup_error)
        if len(error.args) == 1 and isinstance(error.args[0], str):
            error.args = (f"{error.args[0]}\n{left}",)
        else:
            print(left, file=sys.stderr)


def _create_run_file(runs_dir, recipe_id, build_state, max_attempts=50, *, prepare=None):
    """Pick a free `<recipe-id>-<4 lowercase hex>` run id, build the run state for
    it with `build_state(run_id)` and create its file with the full content in
    one step (`atomic.create_exclusive()`): no empty or partial run file can
    exist, and two concurrent `start()` calls can never claim the same id.
    Returns `(run_state, path)`.

    `prepare(run_id)`, when given, runs for the chosen id before the state is built and its file is
    created, and returns an `undo()`; so `build_state` can see what `prepare` made. `undo` is called
    when the state is invalid or the file could not be created (the id was taken meanwhile, or the
    creation raised; the error then stays the one raised).
    """
    for _ in range(max_attempts):
        run_id = f"{recipe_id}-{secrets.token_hex(2)}"
        path = runs_dir / f"{run_id}.md"
        if path.exists():
            continue
        undo = _nothing_to_undo if prepare is None else prepare(run_id)
        try:
            run_state = build_state(run_id)
            _validate(run_state)
            claimed = atomic.create_exclusive(path, _render(run_state, ""))
        except BaseException as error:
            _undo_without_hiding(error, undo)
            raise
        if claimed:
            return run_state, path
        undo()
    raise RunFileError(f"could not allocate a unique run id for recipe {recipe_id!r} after {max_attempts} attempts")


def _enforce_work_item_mode(mode, work_item):
    if mode == "required" and work_item is None:
        raise WorkItemModeError("this recipe requires a work item, but none was given")
    if mode == "none" and work_item is not None:
        raise WorkItemModeError("this recipe does not use work items, but one was given")


def _enforce_requires(recipe, project_root):
    if "inbox-empty" not in (recipe.requires or []):
        return
    open_ids, waiting, unreadable, invalid, stuck = inbox.open_backlog(project_root)
    if unreadable:
        raise InboxNotEmptyError(
            f"recipe {recipe.id!r} starts only with an empty inbox, but cannot read "
            f"{', '.join(unreadable)} -- repair it, then start again"
        )
    if invalid:
        raise InboxNotEmptyError(
            f"recipe {recipe.id!r} starts only with an empty inbox, but found an "
            f"{inbox.invalid_problem(invalid)}, repair or delete it, then start again"
        )
    waiting_line = None
    if open_ids or waiting:
        waiting_line = (
            f"{len(open_ids)} open and {waiting} waiting in incoming/ -- "
            "work them off first with `ccpr runs start inbox-triage`"
        )
    if message := inbox.incoming_message(waiting_line, stuck):
        raise InboxNotEmptyError(f"recipe {recipe.id!r} starts only with an empty inbox, but {message}")


def _enforce_milestone_mode(mode, milestone):
    if mode == "required" and milestone is None:
        raise MilestoneModeError("this recipe requires a milestone, but none was given")
    if mode == "none" and milestone is not None:
        raise MilestoneModeError("this recipe does not use milestones, but one was given")


def _workitems_criteria(resolved, *, from_phase=None):
    """Every `WorkItemsCriterion` this run could still be judged against: the
    recipe's `dod` (always) plus the `exit` criteria of every phase from
    `from_phase` onward. `mode: optional` doesn't guarantee that what these need
    was supplied. Phases before `from_phase` (the phase a start actually
    resolved to) are never visited, so their criteria are ignored; an unknown
    `from_phase` falls back to all phases.
    """
    for criterion in resolved.recipe.dod or []:
        if isinstance(criterion, WorkItemsCriterion):
            yield criterion
    phases = resolved.phases
    if from_phase is not None:
        index = next((i for i, entry in enumerate(phases) if entry.use == from_phase), None)
        if index is not None:
            phases = phases[index:]
    for entry in phases:
        for criterion in entry.manifest.exit:
            if isinstance(criterion, WorkItemsCriterion):
                yield criterion


def _enforce_work_item_needed_by_criteria(resolved, work_item, *, from_phase=None):
    """Refuse starting without a work item when an epic-bound criterion
    (`epic-done`/`epic-planned`/`epic-bound`/`sprint-planned`/`sprint-done`) in the remaining phases could never pass without one. Not for
    `mode: later`: the item is bound during the run (`bind_work_item()`), and
    until then such a criterion fails with a clear detail.
    """
    if work_item is not None or resolved.recipe.work_item.mode == "later":
        return
    for criterion in _workitems_criteria(resolved, from_phase=from_phase):
        if workitems_check_requires_epic_work_item(criterion.check):
            raise WorkItemModeError(
                f"recipe {resolved.recipe.id!r} declares a {criterion.check!r} workitems criterion, "
                "which needs the run's own epic work item, but none was given"
            )


def _enforce_milestone_needed_by_criteria(resolved, milestone, *, from_phase=None):
    """Same guard for a `milestone-done` or `milestone-released` criterion and the milestone."""
    if milestone is not None:
        return
    for criterion in _workitems_criteria(resolved, from_phase=from_phase):
        if workitems_check_requires_milestone(criterion.check):
            raise MilestoneModeError(
                f"recipe {resolved.recipe.id!r} declares a {criterion.check!r} workitems criterion, "
                "which needs the run's own milestone, but none was given"
            )


def _work_items_provider(project_root, work_items_config, project_key=None):
    """The health-checked `WorkItemProvider` for `work_items_config`, translated
    into this module's exceptions: `WorkItemConfigMissingError` without a config,
    `WorkItemUnavailableError` for an incomplete or unreachable provider config.
    """
    if work_items_config is None:
        raise WorkItemConfigMissingError(
            "a work item or milestone was given, but no work_items configuration is available "
            "-- add a `work_items` section to ccpr.config.yml"
        )
    try:
        return workitems.get_checked_provider(project_root, work_items_config, project_key=project_key)
    except workitems.ProviderUnavailableError as exc:
        raise WorkItemUnavailableError(str(exc)) from exc


def _resolve_start_point(resolved, start_phase, start_iteration, reason):
    """Work out the (phase, iteration, entry declaration) a new run begins at.

    Without `start_phase`: the first phase, iteration 0, no declaration. A
    mid-flow start is only ever a phase boundary: `start_phase` must be a real
    phase, and `start_iteration` is legal only for a `repeat: per-sprint` phase
    (a non-zero value elsewhere would mean "inside the phase").
    """
    if start_phase is None:
        if reason is not None:
            raise MidFlowEntryError("reason was given without start_phase")
        if start_iteration is not None:
            raise MidFlowEntryError("start_iteration was given without start_phase")
        return resolved.phases[0].use, 0, None

    if not reason or not reason.strip():
        raise MidFlowEntryError("a mid-flow start() requires a non-empty reason")

    index = next((i for i, entry in enumerate(resolved.phases) if entry.use == start_phase), None)
    if index is None:
        raise MidFlowEntryError(f"unknown phase {start_phase!r} for recipe {resolved.recipe.id!r}")

    target = resolved.phases[index]
    if target.repeat == "per-sprint":
        if start_iteration is None:
            raise MidFlowEntryError(
                f"phase {start_phase!r} repeats per-sprint; a mid-flow start() into it requires start_iteration"
            )
        if start_iteration < 0:
            raise MidFlowEntryError(f"start_iteration must be >= 0, got {start_iteration}")
    elif start_iteration not in (None, 0):
        raise MidFlowEntryError(
            f"phase {start_phase!r} does not repeat; start_iteration must be omitted or 0, got {start_iteration}"
        )

    iteration = start_iteration if start_iteration is not None else 0
    declared_done = [entry.use for entry in resolved.phases[:index]]
    entry_declaration = EntryDeclaration(
        phase=start_phase, reason=reason, declared_done=declared_done, iteration=iteration
    )
    return start_phase, iteration, entry_declaration


def _project_head_or_none(project_root):
    """`HEAD`, or `None` for a repo with no commits yet (`start()` only requires a
    git repository); `iteration_base` fills in on the first phase transition.
    """
    try:
        return gitops.rev_parse_head(project_root)
    except gitops.GitError:
        return None


def _read_only_baseline_for(project_root, resolved, phase_id):
    """A fresh `ReadOnlyBaseline` if `phase_id` is `read_only`, else `None`, so a
    stale baseline never lingers into a phase it doesn't apply to.
    """
    entry = resolved.entry(phase_id)
    if entry is not None and entry.manifest.read_only:
        return readonly.compute_baseline(project_root, phase=phase_id)
    return None


_BIND_PURPOSE = "bind it to a run"


def _refuse_closed(item, work_item, purpose):
    if item.fields.state in _CLOSED_WORK_ITEM_STATES:
        raise WorkItemClosedError(f"work item {work_item!r} is already {item.fields.state!r} -- cannot {purpose}")


def _validate_work_item(provider, resolved, work_item, from_phase, *, purpose="start a run against it"):
    """Check that `work_item` may back a run of `resolved` from `from_phase`
    on: it exists, is not closed, has an allowed type and, when a remaining
    criterion needs the run's own epic, is one. Shared by `start()` and
    `bind_work_item()`; writes nothing. Returns the item.
    """
    recipe_id = resolved.recipe.id
    item = provider.get_item(work_item)
    _refuse_closed(item, work_item, purpose)
    allowed_types = resolved.recipe.work_item.types
    if allowed_types is not None and item.fields.type not in allowed_types:
        raise WorkItemNotAllowedError(
            f"work item {work_item!r} has type {item.fields.type!r}, which recipe {recipe_id!r} "
            f"does not allow (allowed: {', '.join(allowed_types)})"
        )
    if item.fields.type != "epic" and any(
        workitems_check_requires_epic_work_item(c.check) for c in _workitems_criteria(resolved, from_phase=from_phase)
    ):
        # `work_item.types` may allow more than epic-done/epic-planned/epic-bound
        # need: they always need the run's own item to be an epic.
        raise WorkItemNotAllowedError(
            f"work item {work_item!r} has type {item.fields.type!r}, but recipe {recipe_id!r} "
            "declares a workitems criterion (epic-done/epic-planned/epic-bound) that needs the run's own "
            "work item to be an epic -- it could never pass"
        )
    return item


def _mirror_in_progress(provider, run_id, work_item, run_change):
    """Mark `work_item` `in-progress` after the run file already holds it and,
    if the acting login is known, assign it to that login.
    `run_change` says what happened to the run ("was created"/"was updated")
    for the error message. Raises `WorkItemMirrorError`.
    """
    try:
        provider.set_state(work_item, "in-progress")
        login = provider.acting_login()
        if login is not None:
            provider.set_assignee(work_item, login)
    except workitems.WorkItemError as exc:
        raise WorkItemMirrorError(
            f"run {run_id!r} {run_change}, but marking work item {work_item!r} in-progress and assigning it to you failed: "
            f"{exc} -- fix the tracker, then run `ccpr item set {work_item} --state in-progress` "
            "from the main session or a human terminal"
        ) from exc


def start(
    resolution,
    recipe_id,
    project_root,
    work_item=None,
    *,
    milestone=None,
    work_items_config=None,
    start_phase=None,
    start_iteration=None,
    reason=None,
    setup_command=None,
):
    """Start a new run of `recipe_id` and commit it as `start`.

    Pins `recipe_version` and records the installed ccpr version as `ccpr_version`, begins at the first phase (or at
    `start_phase` with a mandatory `reason`, recorded on `RunState.entry`; see
    `_resolve_start_point()`).

    Raises `RecipeNotFoundError`, `InboxNotEmptyError` (the recipe `requires: [inbox-empty]` and the
    inbox is not empty or cannot be read), `WorkItemModeError`/`MilestoneModeError`
    (violates the recipe's `mode`), `MidFlowEntryError` and `gitops.GitError`
    (not a git checkout). A given `work_item`/`milestone` is validated against
    the provider before anything is written, so these leave no run file:
    `WorkItemConfigMissingError`, `WorkItemUnavailableError`,
    `workitems.WorkItemNotFoundError`, `WorkItemNotAllowedError`,
    `WorkItemClosedError`, `MilestoneNotFoundError`.

    For a recipe with `worktree: true` the run's worktree and branch (`worktrees.create_run_worktree()`,
    which runs `setup_command` in it) are made before the run file is written. A refusal or failing setup
    raises `worktrees.WorktreeError` and leaves no run file, commit, worktree or branch of this call; a
    failure after the file was written removes the worktree with the run file.

    After the run is written and committed, a `work_item` is mirrored to
    `in-progress`. A failure there raises `WorkItemMirrorError` and leaves the
    run open for a human to reconcile (see `WorkItemMirrorError`).
    """
    project_root = Path(project_root)

    if not gitops.is_git_repo(project_root):
        raise gitops.GitError(f"project root is not a git repository: {project_root}")

    resolved = resolution.recipe(recipe_id)
    if resolved is None:
        raise RecipeNotFoundError(f"unknown recipe {recipe_id!r}")

    if not resolved.phases:
        raise RecipeNotFoundError(f"recipe {recipe_id!r} resolves to zero phases")

    # Resolved first: the actual starting phase decides which `exit` criteria
    # `_workitems_criteria()` must consider.
    phase, iteration, entry_declaration = _resolve_start_point(resolved, start_phase, start_iteration, reason)

    _enforce_requires(resolved.recipe, project_root)
    _enforce_work_item_mode(resolved.recipe.work_item.mode, work_item)
    _enforce_milestone_mode(resolved.recipe.milestone.mode, milestone)
    _enforce_work_item_needed_by_criteria(resolved, work_item, from_phase=phase)
    _enforce_milestone_needed_by_criteria(resolved, milestone, from_phase=phase)

    provider = None
    if work_item is not None or milestone is not None:
        provider = _work_items_provider(project_root, work_items_config)

    if work_item is not None:
        _validate_work_item(provider, resolved, work_item, phase)
        provider.acting_login()  # before the first write, so a broken credentials file fails cleanly

    if milestone is not None:
        milestone_names = {m.name for m in provider.list_milestones()}
        if milestone not in milestone_names:
            raise MilestoneNotFoundError(f"unknown milestone {milestone!r}")

    ccpr_version = versioning.installed_version()
    iteration_base = _project_head_or_none(project_root)
    read_only_baseline = _read_only_baseline_for(project_root, resolved, phase)
    content_base = read_only_baseline.tree if read_only_baseline else readonly.compute_content_base(project_root)

    runs_dir = _verify_runs_dir(project_root, create=True)

    created_worktree = None
    worktree_base = None

    def build_state(run_id):
        return RunState(
            run=run_id,
            status="open",
            recipe=recipe_id,
            recipe_version=resolved.recipe.version,
            ccpr_version=ccpr_version,
            phase=phase,
            iteration=iteration,
            gate_attempts=0,
            decisions=[],
            work_item=work_item,
            milestone=milestone,
            entry=entry_declaration,
            iteration_base=iteration_base,
            run_base=iteration_base,
            read_only_baseline=read_only_baseline,
            iteration_content_base=content_base,
            run_content_base=content_base,
            worktree=resolved.recipe.worktree,
            worktree_iteration_content_base=worktree_base,
            worktree_run_content_base=worktree_base,
        )

    # A run in a worktree gets it before its run file is written: the file is the commitment, so a
    # refusal or a failing setup leaves no run behind, and the run id (chosen by
    # `_create_run_file`) names the worktree and its branch.
    def prepare_worktree(run_id):
        nonlocal created_worktree, worktree_base
        created = worktrees.create_run_worktree(project_root, run_id, setup_command)
        created_worktree = created

        def undo():
            worktrees.remove_run_worktree(project_root, created)

        try:
            # After the setup, so what the setup made is not a change a gate later finds.
            worktree_base = readonly.compute_content_base(created.worktree)
        except BaseException as error:
            _undo_without_hiding(error, undo)
            raise
        return undo

    run_state, path = _create_run_file(
        runs_dir, recipe_id, build_state, prepare=prepare_worktree if resolved.recipe.worktree else None
    )
    run_id = run_state.run
    try:
        for tree in (content_base, worktree_base):
            if tree is not None:
                readonly.pin(project_root, run_id, tree)
        relative_path = _relative_to_project(path, project_root)
        gitops.commit_only(project_root, relative_path, f"chore(ccpr): {run_id} start")
    except BaseException as error:  # incl. an interrupt: a run that was never committed must not linger
        with contextlib.suppress(Exception):
            readonly.release(project_root, run_id)
        if gitops.show_head_content(project_root, _relative_to_project(path, project_root)) is None:
            path.unlink(missing_ok=True)
            if created_worktree is not None:
                _undo_without_hiding(error, lambda: worktrees.remove_run_worktree(project_root, created_worktree))
        raise

    if work_item is not None:
        _mirror_in_progress(provider, run_id, work_item, "was created")

    return run_state


def bind_work_item(resolution, project_root, run_id, work_item, *, work_items_config=None):
    """Bind `work_item` to the open run `run_id` of a `work_item.mode: later`
    recipe and commit it as `bind`.

    One-time: a run that already has a work item is refused (no rebind, no
    unbind). Validated exactly like `start()` (`_validate_work_item()`, against
    the criteria still ahead of the run's current phase) before anything is
    written (so is the acting login read); the item is then mirrored to
    `in-progress` and assigned like in `start()`, and a failure there raises
    `WorkItemMirrorError` with the binding kept. Binding the same item again
    only finishes a mirror that has not happened yet.

    Raises `RunNotFoundError`, `RunNotOpenError`, `RecipeNotFoundError`,
    `WorkItemModeError` (recipe mode is not `later`, or already bound) and
    everything `start()` raises for a given work item.
    """
    project_root = Path(project_root)
    run_state, _body = _read(project_root, run_id)
    if run_state.status != "open":
        raise RunNotOpenError(f"run {run_id!r} is {run_state.status!r}, not open")

    resolved = resolution.recipe(run_state.recipe)
    if resolved is None:
        raise RecipeNotFoundError(f"unknown recipe {run_state.recipe!r}")
    mode = resolved.recipe.work_item.mode
    if mode != "later":
        raise WorkItemModeError(
            f"recipe {run_state.recipe!r} has work_item.mode {mode!r}; "
            "only a recipe with mode 'later' can take a work item after the start"
        )
    if run_state.work_item is not None and run_state.work_item != work_item:
        raise WorkItemModeError(
            f"run {run_id!r} already has work item {run_state.work_item!r}; it is bound once and stays"
        )

    provider = _work_items_provider(project_root, work_items_config)
    provider.acting_login()  # before the first write, so a broken credentials file fails cleanly
    first_bind = run_state.work_item is None
    if first_bind:
        _validate_work_item(provider, resolved, work_item, run_state.phase, purpose=_BIND_PURPOSE)
        run_state = update(project_root, run_id, "bind", f"work item: {work_item}", work_item=work_item)
    else:
        # Same item already bound: a retry after a failed mirror. It may have
        # been closed since; finish the mirror only if not.
        _refuse_closed(provider.get_item(work_item), work_item, _BIND_PURPOSE)

    if first_bind or provider.get_item(work_item).fields.state in _UNSTARTED_WORK_ITEM_STATES:
        _mirror_in_progress(provider, run_id, work_item, "was updated")
    return run_state


def start_sprint(resolution, project_root, run_id, *, work_items_config=None, project_key=None, setup_command=None):
    """Create the next sprint of the project and record it in the open run
    `run_id` for its current iteration, committed as `sprint` on the branch the main
    checkout stays on.

    The sprint's branch `sprint/<name>` is made in a new worktree `<project>.worktrees/<run id>`
    (`worktrees.create_sprint_worktree`, which runs `setup_command` in it), started from the branch
    checked out in the main checkout (recorded as `sprint_base`); the run records `sprint_worktree` and
    the worktree's content base.

    Only a run whose current phase entry has `repeat: per-sprint` may do this.
    An iteration has at most one sprint: when it already has one, that run
    state is returned and nothing is created, even after the gate passed or
    while a decision is open. Creating a new sprint is refused in those two cases, and for a
    run that builds in a worktree of its own (the sprint's worktree would be at its path).
    The sprint is reset when a new iteration or phase begins
    (`ccpr.engine.flow`).

    Raises `RunNotFoundError`, `RunNotOpenError`, `RecipeNotFoundError`,
    `SprintNotAllowedError`, `SprintNotRecordedError` (the sprint exists but its worktree could not be made or
    recorded; what was made is removed again), `WorkItemConfigMissingError`,
    `WorkItemUnavailableError` and `RunFileError`.
    """
    project_root = Path(project_root)
    run_state, _body = _read(project_root, run_id)
    if run_state.status != "open":
        raise RunNotOpenError(f"run {run_id!r} is {run_state.status!r}, not open")

    resolved = resolution.recipe(run_state.recipe)
    if resolved is None:
        raise RecipeNotFoundError(f"unknown recipe {run_state.recipe!r}")
    # flow imports this module, so it is imported here rather than at the top.
    from . import flow

    if flow.current_entry(resolved, run_state).repeat != "per-sprint":
        raise SprintNotAllowedError(
            f"phase {run_state.phase!r} of run {run_id!r} is not a 'repeat: per-sprint' phase -- "
            "only such a phase has sprints"
        )
    # A recorded sprint is only handed back, so it stays readable after the gate
    # passed or while a decision is open; only creating a new one is refused.
    if run_state.sprint is None:
        if run_state.gate_passed:
            raise SprintNotAllowedError(
                f"the gate of phase {run_state.phase!r} (iteration {run_state.iteration}) has already passed -- "
                "decide on the next iteration before starting a sprint"
            )
        if any(d.state == "open" for d in run_state.decisions):
            raise SprintNotAllowedError(f"run {run_id!r} has an open decision -- resolve it before starting a sprint")
        if run_state.worktree:
            raise SprintNotAllowedError(
                f"run {run_id!r} builds in a worktree of its own, where the sprint's worktree would have to be -- "
                "a run in a worktree has no sprints"
            )
        base = _require_checkout_for_sprint_branch(project_root)
        provider = _work_items_provider(project_root, work_items_config, project_key=project_key)
        sprint = provider.create_next_sprint()
        branch = gitops.sprint_branch(sprint.name)
        way_out = (
            f"the run has no sprint yet and another `ccpr sprint start` would create the next one; remove "
            f"{sprint.name!r} from the sprint list first if it should not stay"
        )
        try:
            created = worktrees.create_sprint_worktree(project_root, run_id, sprint.name, setup_command)
        except EngineError as exc:
            raise SprintNotRecordedError(
                f"sprint {sprint.name!r} was created, but its worktree on branch {branch!r} could not be made: "
                f"{exc} -- {way_out}"
            ) from exc
        try:
            worktree_base = readonly.compute_content_base(created.worktree)
            readonly.pin(project_root, run_id, worktree_base)
            run_state = update(
                project_root,
                run_id,
                "sprint",
                f"sprint: {sprint.name}",
                sprint=sprint.name,
                sprint_base=base,
                sprint_worktree=True,
                worktree_iteration_content_base=worktree_base,
            )
        except (EngineError, OSError) as exc:
            leftover = _remove_unused_sprint_worktree(project_root, created)
            raise SprintNotRecordedError(
                f"sprint {sprint.name!r} was created, but recording it in run {run_id!r} failed: {exc} -- "
                f"{leftover}; {way_out}"
            ) from exc
        except BaseException:  # an interrupt: the unused worktree and branch go, the interrupt goes on
            _remove_unused_sprint_worktree(project_root, created)
            raise
    return run_state


def _require_checkout_for_sprint_branch(project_root):
    """The branch the sprint branch will start from: the main checkout must be on a
    branch, clean, with no git operation in progress, and neither on an `item/*` nor
    on a `sprint/*` branch. Raises before anything was created.
    """
    # sprintrun imports this module, so it is imported here rather than at the top.
    from . import sprintrun

    base = sprintrun.check_main_checkout(project_root)
    if base.startswith(gitops.SPRINT_BRANCH_PREFIX):
        raise SprintNotAllowedError(
            f"the main checkout is on the sprint branch {base!r} -- check out the branch the new sprint should "
            "start from first"
        )
    return base


def _remove_unused_sprint_worktree(project_root, created):
    """Remove the still unrecorded sprint worktree and its branch; says what became of them."""
    try:
        worktrees.remove_run_worktree(project_root, created)
    except worktrees.WorktreeError as exc:
        return str(exc)
    return f"its worktree and branch were removed again ({created.branch})"


def update(project_root, run_id, event, detail=None, **changes):
    """Rewrite `run_id`'s fields and commit exactly the run file as
    `chore(ccpr): <run id> <event>`, with `detail` as the body.

    A closed run is refused (`RunNotOpenError`). An invalid resulting state
    raises `RunFileError` and leaves the file untouched. The Markdown body is carried over unchanged. If the commit fails
    (or is interrupted) the previous file content is written back and the error
    re-raised: nothing has happened. A failing restore never hides that error.
    """
    gitops.ensure_git_idle(project_root)  # before the write: a busy git is refused with nothing to undo
    run_state, body, original = _read_with_text(project_root, run_id)
    if run_state.status != "open":
        raise RunNotOpenError(f"run {run_id!r} is {run_state.status!r}, not open")

    new_state = dataclasses.replace(run_state, **changes)
    _validate(new_state)
    _write(project_root, run_id, new_state, body)

    message = f"chore(ccpr): {run_id} {event}"
    if detail:
        message = f"{message}\n\n{detail}"
    path = _run_path(project_root, run_id)
    try:
        gitops.commit_only(project_root, _relative_to_project(path, project_root), message)
    except BaseException:  # incl. an interrupt
        with contextlib.suppress(Exception):
            atomic.write_atomic(path, original)
        raise
    return new_state


def _run_version_text(run_state):
    return run_state.ccpr_version or "an unrecorded version"


def abandon_command(run_id):
    """The command that ends `run_id` without completing it (human-only)."""
    return f"ccpr runs abandon {run_id} --reason <why>"


def restart_command(run_state, *, recipe_gone=False):
    """The command that starts the run's recipe again at a phase, on the run's work item if it has one.
    A recipe that no longer exists is not named: a start on it would fail again.
    """
    recipe = "<recipe>" if recipe_gone else run_state.recipe
    work_item = f" --work-item {run_state.work_item}" if run_state.work_item else ""
    return f"ccpr runs start {recipe}{work_item} --at-phase <phase> --reason <why>"


def recipe_or_phase_gone(resolution, run_state):
    """Why the installed ccpr cannot continue the open `run_state` (its recipe or its
    current phase is not there), or `None` when it can or the run is closed.
    """
    if run_state.status != "open":
        return None
    resolved = resolution.recipe(run_state.recipe)
    what = None
    recipe_gone = resolved is None
    if recipe_gone:
        what = f"recipe {run_state.recipe!r}"
    elif resolved.entry(run_state.phase) is None:
        what = f"phase {run_state.phase!r} of recipe {run_state.recipe!r}"
    if what is None:
        return None
    return (
        f"the installed ccpr {versioning.installed_version()} no longer has the {what} that run {run_state.run!r} "
        f"needs (started under ccpr {_run_version_text(run_state)}); a human ends it with "
        f"`{abandon_command(run_state.run)}` and continues with "
        f"`{restart_command(run_state, recipe_gone=recipe_gone)}`"
    )


def refuse_when_run_cannot_continue(resolution, project_root, run_id):
    """Raise `CcprMismatchError` if the open run `run_id` cannot be acted on: the installed
    ccpr is older than the version the run was started under, or its recipe or phase is gone.
    A run file with only `ccpr_ref` skips the version check. Called at the entry of a command
    that acts on the run, before it writes or commits anything.
    """
    run_state = load_run(project_root, run_id)
    if run_state.status != "open":
        return
    installed = versioning.installed_version()
    if run_state.ccpr_version and versioning.classify(installed, run_state.ccpr_version) == versioning.OLDER:
        raise CcprMismatchError(
            versioning.older_than_run_refusal(
                run_state.run, run_state.ccpr_version, installed, abandon_command(run_state.run)
            )
        )
    if (reason := recipe_or_phase_gone(resolution, run_state)) is not None:
        raise CcprMismatchError(reason)


def ended_note(run_id, result):
    """The close note of a run that ended without a passed gate."""
    return f"Run {run_id} ended: {result}."


def close_note_for(run_id, result, mirror, close_note):
    """The note a close writes into its work item: `close_note` as given, else for `mirror="open"`
    the `ended_note()`, else none.
    """
    if close_note is None and mirror == "open":
        return ended_note(run_id, result)
    return close_note


def _mirror_close(provider, run_state, mirror, note=None, tick_acceptance=False):
    """Mirror a just-closed run into its work item, one way, as `mirror` requests.

    `"done"` sets the item `done` (passed DoD) and leaves the assignee. `"open"`
    (abort, `end:<reason>`) resets an `in-progress` item to `open`, whoever is
    assigned and whatever other runs reference it; the assignee stays.

    `note` and `tick_acceptance` are what the close writes into the body afterwards; they only
    shape the way out the error names, since a failed state mirror skips that write.

    Raises `WorkItemMirrorError` on tracker failure or a failed commit of the item state.
    """
    work_item = run_state.work_item
    try:
        if mirror == "done":
            provider.set_state(work_item, "done")
        elif mirror == "open" and provider.get_item(work_item).fields.state == "in-progress":
            provider.set_state(work_item, "open")
    except (workitems.WorkItemError, gitops.GitError) as exc:  # GitError: the files provider's item commit
        raise _mirror_failure(run_state, mirror, exc, note, tick_acceptance) from exc


def _write_close_note(provider, run_state, note, tick_acceptance):
    """After `_mirror_close()`: the work item body gets `note` as `itemflow.with_note()` places it, in one
    write; with `tick_acceptance` the open acceptance boxes are ticked in that same write. The item is
    read again before the write, and a body that changed is rebuilt from the fresh text (boxes added
    meanwhile are ticked too). No `note` writes nothing.

    Raises `WorkItemMirrorError` on tracker failure or a failed commit of the item body.
    """
    if note is None:
        return
    work_item = run_state.work_item
    try:

        def build(body):
            return {"body": itemflow.with_note(itemflow.with_ticked_boxes(body) if tick_acceptance else body, note)}

        itemflow.write_from_fresh_body(provider, provider.get_item(work_item), work_item, build, retry_hint=None)
    except (workitems.WorkItemError, gitops.GitError) as exc:
        raise _note_failure(run_state, note, tick_acceptance, exc) from exc


def _note_failure(run_state, note, tick_acceptance, failure):
    work_item = run_state.work_item
    ticking = (
        f"; then tick the acceptance boxes in its body by hand (no command ticks them: edit the body and run "
        f"`ccpr item set {work_item} --body-file <file>`)"
        if tick_acceptance
        else ""
    )
    command = f"`ccpr item note {work_item} {shlex.quote(note)}`"
    if isinstance(failure, workitems.WorkItemKeptChangingError):
        way_out = f"someone edited the item at the same time; run {command} again"
    else:
        way_out = f"fix the cause, then run {command}"
    return WorkItemMirrorError(
        f"run {run_state.run!r} closed, but writing the close note into work item {work_item!r} failed: "
        f"{failure} -- {way_out} from the main session or a human terminal{ticking}"
    )


def _mirror_failure(run_state, mirror, failure, note=None, tick_acceptance=False):
    work_item = run_state.work_item
    if isinstance(failure, gitops.GitError):
        what = f"the commit of work item {work_item!r} failed"
        cause = "fix that cause"
    else:
        what = f"updating work item {work_item!r} to {mirror!r} failed"
        cause = "fix the tracker"
    way_out = f"`ccpr item set {work_item} --state {mirror}`"
    if note is not None:
        way_out += f", then `ccpr item note {work_item} {shlex.quote(note)}`"
    ticking = (
        f"; then tick the acceptance boxes in its body by hand (no command ticks them: edit the body and run "
        f"`ccpr item set {work_item} --body-file <file>`)"
        if tick_acceptance
        else ""
    )
    return WorkItemMirrorError(
        f"run {run_state.run!r} closed, but {what}: {failure} -- {cause}, then run "
        f"{way_out} from the main session or a human terminal{ticking}"
    )


def mirror_provider(project_root, run_state, mirror, work_items_config):
    """The health-checked provider `close()` would resolve for `mirror`, or `None` when nothing
    is to be mirrored (no `mirror` requested, or the run has no work item). Lets a caller that
    closes without a mirror refuse an unusable tracker before it writes anything.
    """
    if run_state.work_item is None or mirror is None:
        return None
    return _work_items_provider(project_root, work_items_config)


def mirror_closed_run(provider, run_state, mirror, note=None, tick_acceptance=False):
    """The tracker mirror of a run closed earlier without one (see `_mirror_close()`); a
    `None` provider mirrors nothing.
    """
    if provider is None:
        return
    _mirror_close(provider, run_state, mirror, note, tick_acceptance)
    _write_close_note(provider, run_state, note, tick_acceptance)


def close(
    project_root,
    run_id,
    result,
    *,
    handoff=None,
    work_items_config=None,
    mirror=None,
    provider=None,
    detail=None,
    last_gate=None,
    accepted_changes=None,
    event="close",
    record_mirror=None,
    close_note=None,
    tick_acceptance=False,
):
    """Close a run: one `update()` to `status: closed` (event `close`); the file
    stays as history. The commit body records recipe, result, `handoff` (nothing
    starts the follow-up recipe automatically), the work item and the requested
    mirror (so a mirror lost to a crash can be read from `git log`), and `detail`
    as given. `last_gate` and `accepted_changes`, if given, are recorded in that same commit. If the
    commit fails the run file is back as it was and the run stays open.

    `mirror` (`"done"` | `"open"` | `None`) is the caller's explicit request for
    how to mirror `work_item` (see `_mirror_close()`); it is never inferred from
    `result`, which is free text (an author may declare `end:done`, which must
    not look like a passed DoD). `None` mirrors nothing and needs no config.

    If a mirror is requested for a run with a `work_item`, the provider is
    resolved and health-checked before the run file is touched
    (`WorkItemConfigMissingError`/`WorkItemUnavailableError`). The mirror call
    itself happens after the commit, so a flaky tracker never leaves a
    finished run stuck open; its failure raises `WorkItemMirrorError`.

    `provider`, if given, is used as-is (the caller already resolved and health-checked it).

    `record_mirror` (`"done"` | `"open"` | `None`) writes the `mirror:` line into the
    commit body without mirroring anything: for a close whose mirror a later step makes.
    `mirror`, if given, wins.

    `close_note` is the text written into the work item body after the state mirror (see
    `_mirror_close()`); with `mirror="open"` and none given it is the `ended_note()`.
    `tick_acceptance` also ticks the open acceptance boxes in that write. Without a `mirror`
    the body is never touched.
    """
    run_state, _body = _read(project_root, run_id)
    if run_state.status != "open":
        raise RunNotOpenError(f"run {run_id!r} is {run_state.status!r}, not open")

    needs_mirror = run_state.work_item is not None and mirror is not None
    if provider is None:
        provider = _work_items_provider(project_root, work_items_config) if needs_mirror else None

    lines = [f"recipe: {run_state.recipe}", f"result: {result}"]
    if handoff:
        lines.append(f"handoff: {handoff}")
    if run_state.work_item is not None:
        lines.append(f"work-item: {run_state.work_item}")
        recorded = mirror if mirror is not None else record_mirror
        if recorded is not None:
            lines.append(f"mirror: {recorded}")
    if detail:
        lines.append(detail)
    changes = {"status": "closed"}
    if last_gate is not None:
        changes["last_gate"] = last_gate
    if accepted_changes is not None:
        changes["accepted_changes"] = accepted_changes
    update(project_root, run_id, event, "\n".join(lines), **changes)

    with contextlib.suppress(Exception):  # best effort, like the unbind below: only disk space is at stake
        readonly.release(project_root, run_id)
    with contextlib.suppress(Exception):  # best effort: local cleanup must never keep the tracker mirror from running
        bindings.unbind_run(project_root, run_id)

    # Gate on `needs_mirror`, not `provider is not None`: a caller may pass a
    # provider it resolved for other reasons (pass-with-conditions work items).
    if needs_mirror:
        note = close_note_for(run_id, result, mirror, close_note)
        _mirror_close(provider, run_state, mirror, note, tick_acceptance)
        _write_close_note(provider, run_state, note, tick_acceptance)


@dataclass
class AbandonOutcome:
    """What `abandon()` did: `closed` (the run file loaded and was closed) or deleted
    (it did not load). `work_item` is the item a deleted file named, if
    its text still showed one: nothing was mirrored for it.
    """

    closed: bool
    work_item: str | None = None
    sprint_close: object = None  # flow.SprintClose, iff the run was closed on its sprint branch
    sprint_branches_open: list = dataclasses.field(default_factory=list)  # sprint branches still showing the run open
    sprint_branches_error: str | None = None  # why the sprint branches could not be checked
    worktree_close: dict | None = None  # `landing.abandon_worktree()`'s result, iff the run was in a worktree


_RAW_WORK_ITEM_RE = re.compile(r"^work_item:[ \t]*(.*)$", re.MULTILINE)
_WORK_ITEM_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def _raw_work_item(text):
    """The work item id the `work_item:` line of a run file's raw text names, or `None`: a YAML
    null, bool, number, empty or unparsable value names none.
    """
    match = _RAW_WORK_ITEM_RE.search(text)
    if match is None:
        return None
    try:
        value = yaml.safe_load(match.group(1))
    except Exception:
        # Broad on purpose: safe_load also raises ValueError (an invalid date) and RecursionError
        # (deep nesting), and this function must be total on the way out for a broken run file.
        return None
    if isinstance(value, str) and _WORK_ITEM_ID_RE.fullmatch(value):
        return value
    return None


def abandon(project_root, run_id, reason, *, work_items_config=None):
    """End `run_id` without completing it (human-only, `ccpr runs abandon`).

    Never goes through `_read()`, so a run file that no longer loads can be ended
    too. A run file that loads and is open is
    closed like an abort: `close()` with event `abandon`, the work item mirrored
    back to `open` under `_mirror_close()`'s rules. Already closed is refused.
    Any other file (old format, schema error, conflict markers) is deleted: one
    commit `chore(ccpr): <run> abandon` for a tracked path, a plain removal for
    an untracked one; no tracker mirror, its fields cannot be trusted. Every session binding to the run goes.
    A file gone from the working tree but still in `HEAD` is a tracked deletion
    too. If the deletion's commit fails the file's bytes are put back -- not a
    symlink and not its file mode, and the index entry for that path goes back to
    `HEAD`, dropping anything the human had staged for it (`gitops`' failure path).

    A run in a worktree, or with its sprint in one, then has its worktree removed without force
    (`landing.abandon_worktree`): one with uncommitted work stays and is named; its branch always stays.
    The sprint branches are searched for an open copy of the run only for a sprint checked out in the main
    checkout: the copy on the branch of a sprint worktree is only the one from before the sprint.

    Raises `AbandonReasonRequiredError`, `RunNotFoundError` (also for a string
    that is no run id), `RunNotOpenError`, plus `close()`'s errors.
    """
    project_root = Path(project_root)
    if not isinstance(reason, str) or not reason.strip():
        raise AbandonReasonRequiredError("a reason is required to abandon a run")
    path = _run_path(project_root, run_id)
    gitops.ensure_git_idle(project_root)
    _verify_runs_dir(project_root)
    present = path.is_file() or path.is_symlink()
    if not present and gitops.show_head_content(project_root, _relative_to_project(path, project_root)) is None:
        raise RunNotFoundError(f"no run file at {path}")

    run_state = None
    if present:
        try:
            run_state = load_run(project_root, run_id)
        except RunFileError:
            pass
    if run_state is not None:
        if run_state.status != "open":
            raise RunNotOpenError(f"run {run_id!r} is already closed")
        # flow and landing import this module (landing through sprintrun), so they are imported here.
        from . import flow, landing

        try:
            sprint_close = flow.close_leaving_the_sprint_branch(
                project_root,
                run_state,
                result="abandoned",
                work_items_config=work_items_config,
                mirror="open",
                detail=f"reason: {reason.strip()}",
                event="abandon",
            )
        except WorkItemMirrorError as exc:  # the run is closed; only the tracker mirror failed
            raise landing.mirror_failure_after_cleanup(project_root, run_state, exc) from exc
        outcome = AbandonOutcome(closed=True, sprint_close=sprint_close)
        if worktrees.run_checkout(project_root, run_state) is not None:
            outcome.worktree_close = landing.abandon_worktree(project_root, run_state)
        if sprint_close is None and not run_state.sprint_worktree:
            try:
                outcome.sprint_branches_open = sprint_branches_holding_open_run(project_root, run_id)
            except EngineError as error:
                outcome.sprint_branches_error = str(error)
        return outcome
    return _delete_run_file(project_root, run_id, path, reason.strip())


def _delete_run_file(project_root, run_id, path, reason):
    relative_path = _relative_to_project(path, project_root)
    present = path.is_file() or path.is_symlink()
    original = path.read_bytes() if present and not path.is_symlink() else None
    work_item = _raw_work_item(original.decode("utf-8", errors="replace")) if original is not None else None

    path.unlink(missing_ok=True)
    if gitops.show_head_content(project_root, relative_path) is None:
        # a staged file
        gitops.run_literal(project_root, ["rm", "--cached", "-q", "--ignore-unmatch", "--", relative_path])
    else:
        try:
            gitops.commit_only(project_root, relative_path, f"chore(ccpr): {run_id} abandon\n\nreason: {reason}")
        except BaseException:  # incl. an interrupt: nothing has happened
            if original is not None:
                with contextlib.suppress(Exception):
                    atomic.write_atomic(path, original)
            raise
    with contextlib.suppress(Exception):  # best effort, like `close()`
        bindings.unbind_run(project_root, run_id)
    with contextlib.suppress(Exception):
        readonly.release(project_root, run_id)
    return AbandonOutcome(closed=False, work_item=work_item)


@dataclass
class RunQueryResult:
    """Every run file that loaded, plus an `Issue` per one that didn't (never skipped silently)."""

    runs: list  # list[RunState]
    issues: list  # list[document.Issue]


def _conflict_issues(path):
    """The one issue "resolve the merge conflict in <path>" if the file at `path`
    holds unresolved merge markers, else an empty list.
    """
    try:
        message = _conflict_message(document.read_text_no_follow(path), path)
    except document.DocumentReadError:
        return []
    return [document.Issue(str(path), "<kind>", message)] if message else []


def _scan_runs(project_root):
    try:
        runs_dir = ccpr_paths.verify_state_dir(project_root, _RUNS_STATE_PART)
    except ccpr_paths.UnsafeStatePathError as exc:
        # Reported as an issue, never traversed or raised: a scan collects problems.
        return RunQueryResult(runs=[], issues=[document.Issue(str(exc.path), "<kind>", exc.reason)])
    if not runs_dir.is_dir():
        return RunQueryResult(runs=[], issues=[])

    loaded = []
    issues = []
    for path in sorted(runs_dir.glob("*.md")):
        # A symlinked run file is reported as an issue, never dereferenced.
        result = document.load_markdown_document(path, RunState, no_follow_symlink=True)
        if result.ok:
            loaded.append(result.document)
        else:
            issues.extend(_conflict_issues(path) or result.issues)
    return RunQueryResult(runs=loaded, issues=issues)


def sprint_checked_out_for_an_open_run(project_root):
    """Whether an open run started its sprint in the main checkout (the old layout: a sprint without the
    `sprint_worktree` record) and its sprint branch is the branch checked out there: the run finishes the old way.
    """
    branch = gitops.current_branch(project_root)
    return any(
        run.sprint and not run.sprint_worktree and gitops.sprint_branch(run.sprint) == branch
        for run in list_open(project_root).runs
    )


def list_open(project_root):
    """Every run with `status: open`; run files that do not load come back as issues."""
    result = _scan_runs(project_root)
    return RunQueryResult(runs=[r for r in result.runs if r.status == "open"], issues=result.issues)
